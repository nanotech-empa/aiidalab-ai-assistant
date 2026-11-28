"""Versioned user guidance. Source paths and Git remotes are host-controlled."""

import contextlib
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from graphlib import TopologicalSorter
from importlib.resources import files
from pathlib import Path, PurePosixPath

import yaml

REPOS = {"empa": "nanotech-empa/aiida-aiidalab-dev", "qiskit": "Qiskit/skills"}
INITIAL = "3d9b78b8d34df92f2608c55388ecd6a38121e449"
DRAFT = "feature/assistant-skill-catalog"
OID = re.compile("[0-9a-f]{40}")
SLUG = re.compile("[a-z0-9][a-z0-9-]{0,79}")


def checked_path(name):
    path = PurePosixPath(name)
    if path.is_absolute() or not path.parts or ".." in path.parts or str(path) != name:
        raise ValueError("Invalid package path")
    return path


class Source:
    def __init__(self, source, cache):
        self.repository = REPOS[source]
        mirror = os.getenv(f"AIIDALAB_ASSISTANT_{source.upper()}_SKILLS_REPO")
        self.local = bool(mirror)
        self.path = Path(mirror) if mirror else cache / (source + ".git")
        if not self.local and not self.path.is_dir():
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.git("init", "--bare", str(self.path), cwd=self.path.parent)
            self.git(
                "remote", "add", "origin", f"https://github.com/{self.repository}.git"
            )
            self.git("config", "remote.origin.promisor", "true")
            self.git("config", "remote.origin.partialclonefilter", "tree:0")

    def git(self, *args, cwd=None):
        try:
            return subprocess.run(
                ["git", *args],
                cwd=cwd or self.path,
                check=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=40,
                env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
            ).stdout
        except (OSError, subprocess.SubprocessError):
            raise ValueError(
                f"Cannot read {self.repository}. Check repository access and revision."
            ) from None

    def resolve(self, ref):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_./-]*", ref) or ".." in ref:
            raise ValueError("Invalid catalog revision")
        if not self.local:
            self.git(
                "fetch", "--no-tags", "--depth=1", "--filter=tree:0", "origin", ref
            )
            ref = "FETCH_HEAD"
        rev = self.git("rev-parse", "--verify", ref + "^{commit}").decode().strip()
        if not OID.fullmatch(rev):
            raise ValueError("Invalid Git commit")
        return rev

    def entries(self, tree, recursive=False):
        output = self.git("ls-tree", "-rz" if recursive else "-z", tree)
        for line in output.split(b"\0"):
            if line:
                header, path = line.decode().split("\t", 1)
                mode, kind, oid = header.split()
                yield path, kind, oid, mode

    def blob(self, oid):
        data = self.git("cat-file", "blob", oid)
        if (
            hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
            != oid
        ):
            raise ValueError("Downloaded package content differs from the Git object")
        return data


def resolve_catalog(sources, ref, previous=None):
    revision = sources["empa"].resolve(ref)
    raw = json.loads(sources["empa"].git("show", revision + ":catalog.json"))
    if raw["schema_version"] != 1 or set(raw["sources"]) != set(REPOS):
        raise ValueError("Unsupported skill catalog")
    pins, directories = {}, {}
    for key, owner in REPOS.items():
        record = raw["sources"][key]
        if record["repository"] != owner:
            raise ValueError("Unrecognised skill repository")
        pin = record["revision"]
        if key == "empa":
            if pin != "catalog-commit":
                raise ValueError("EMPA skills must use the selected catalog commit")
            pin = revision
        elif not OID.fullmatch(pin):
            raise ValueError("External skill revisions must be immutable commits")
        # Reuse immutable tree identifiers when the upstream pin is unchanged.
        # An EMPA-only check then needs no connection to the Qiskit repository.
        known = {
            v["id"]: v["tree"]
            for v in (previous or {}).get("skills", {}).values()
            if v["repository"] == owner and v["revision"] == pin
        }
        wanted = {v["id"] for v in raw["skills"] if v["source"] == key}
        if key != "empa" and wanted <= known.keys():
            pins[key], directories[key] = pin, known
            continue
        pins[key] = pin if key == "empa" else sources[key].resolve(pin)
        directories[key] = {
            p: h
            for p, k, h, _ in sources[key].entries(pins[key] + ":skills")
            if k == "tree"
        }
    entries = {}
    for entry in raw["skills"]:
        name, key = entry["id"], entry["source"]
        if (
            not SLUG.fullmatch(name)
            or name in entries
            or entry["path"] != "skills/" + name
        ):
            raise ValueError("Invalid skill ID or source path")
        entries[name] = dict(
            entry,
            repository=REPOS[key],
            revision=pins[key],
            tree=directories[key][name],
        )
    for item in entries.values():
        if (
            not set(item["requires_skills"] + item.get("optional_skills", []))
            <= entries.keys()
        ):
            raise ValueError("Unknown skill dependency")
    list(
        TopologicalSorter(
            {k: v["requires_skills"] for k, v in entries.items()}
        ).static_order()
    )
    return {"revision": revision, "skills": entries}


def atomic_json(path, value):
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as f:
        json.dump(value, f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, path)


def fingerprint(path):
    result = {}
    for f in path.rglob("*"):
        if f.is_symlink():
            raise ValueError("Unexpected symbolic link in installed skill")
        if f.is_file():
            result[f.relative_to(path).as_posix()] = [
                hashlib.sha256(f.read_bytes()).hexdigest(),
                bool(f.stat().st_mode & 0o111),
            ]
    return result


def metadata(text, name):
    parts = text.split("---", 2)
    if len(parts) != 3 or parts[0].strip():
        raise ValueError(f"Missing skill metadata for {name}")
    front = yaml.safe_load(parts[1])
    if front["name"] != name or not isinstance(front["description"], str):
        raise ValueError(f"Invalid skill description for {name}")
    return front["description"].strip()


class SkillCatalog:
    def __init__(self, state):
        self.root = Path(state) / "user-skills"

    def snapshot(self):
        saved = self.root / "catalog.json"
        source = (
            saved if saved.is_file() else files(__package__).joinpath("skill-seed.json")
        )
        return json.loads(source.read_text())

    def installed(self):
        index = self.root / "installed.json"
        return json.loads(index.read_text()) if index.exists() else {}

    @contextlib.contextmanager
    def lock(self):
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        with (self.root / "lock").open("a") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            yield

    def refresh(self):
        with self.lock():
            sources = {k: Source(k, self.root / "sources") for k in REPOS}
            ref = os.getenv("AIIDALAB_ASSISTANT_SKILLS_REF")
            if ref:
                current = resolve_catalog(sources, ref, self.snapshot())
            else:
                # During pilot the reviewed catalog lives on PR 78. Prefer main
                # as soon as it supplies a catalog; never silently downgrade it.
                main = sources["empa"].resolve("main")
                has_catalog = any(
                    p == "catalog.json" for p, *_ in sources["empa"].entries(main)
                )
                current = resolve_catalog(
                    sources, main if has_catalog else DRAFT, self.snapshot()
                )
            atomic_json(self.root / "catalog.json", current)
            return current

    def changes(self, catalog, capabilities, requested=()):
        installed = self.installed()
        todo, updates, conflicts = [], [], []
        for name, item in catalog["skills"].items():
            old = installed.get(name)
            if old:
                try:
                    intact = fingerprint(self.root / old["folder"]) == old["files"]
                except (OSError, ValueError):
                    intact = False
                if not intact:
                    conflicts.append(name)
                elif any(old[k] != item[k] for k in ("repository", "path", "tree")):
                    updates.append(name)
            elif name in requested or any(
                set(group) <= capabilities for group in item["recommend_when"]
            ):
                todo.append(name)
        return todo, updates, conflicts

    def dependencies(self, names, catalog):
        order = {}

        def visit(name):
            if name not in order:
                for dep in catalog["skills"][name]["requires_skills"]:
                    visit(dep)
                order[name] = None

        for name in names:
            visit(name)
        return list(order)

    def apply(self, names, catalog):
        order = self.dependencies(names, catalog)
        with self.lock():
            if self.snapshot() != catalog:
                raise ValueError(
                    "The catalog was refreshed in another page. Check skills "
                    "update before applying."
                )
            index = self.installed()
            sources = {}
            staged = []
            try:
                for name in order:
                    item = catalog["skills"][name]
                    old = index.get(name)
                    if old:
                        if fingerprint(self.root / old["folder"]) != old["files"]:
                            raise ValueError(
                                f"Restore locally modified files in {name} first."
                            )
                        if all(
                            old[k] == item[k] for k in ("repository", "tree", "path")
                        ):
                            continue
                    key = item["source"]
                    if key not in sources:
                        sources[key] = Source(key, self.root / "sources")
                    src = sources[key]
                    rev = src.resolve(item["revision"])
                    tree = (
                        src.git("rev-parse", rev + ":" + item["path"]).decode().strip()
                    )
                    if tree != item["tree"]:
                        raise ValueError(f"The reviewed tree for {name} changed")
                    folder = Path(tempfile.mkdtemp(prefix=name + "-", dir=self.root))
                    staged.append(folder)
                    members = list(src.entries(tree, True))
                    # Root notices accompany a complete, byte-identical package.
                    for path, kind, oid, mode in src.entries(rev):
                        if kind == "blob" and re.fullmatch(
                            r"(LICENSE|LICENCE|NOTICE|COPYING)(\..*)?", path, re.I
                        ):
                            members.append((".source-notices/" + path, kind, oid, mode))
                    for path, kind, oid, mode in members:
                        if kind != "blob" or mode not in ("100644", "100755"):
                            raise ValueError(f"Unsupported entry in {name}")
                        dest = folder / checked_path(path)
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        dest.write_bytes(src.blob(oid))
                        dest.chmod(0o755 if mode == "100755" else 0o644)
                    desc = metadata((folder / "SKILL.md").read_text(), name)
                    index[name] = dict(
                        item,
                        folder=folder.name,
                        description=desc,
                        files=fingerprint(folder),
                    )
                if staged:
                    atomic_json(self.root / "installed.json", index)
            except BaseException:
                for folder in staged:
                    shutil.rmtree(folder)
                raise
            return order

    def read(self, skill_id, reference="SKILL.md", start=0, length=16000):
        item = self.installed().get(skill_id)
        if not item:
            raise ValueError(
                "Skill is not installed. Offer its individual installation in Skills."
            )
        path = checked_path(reference)
        if path.suffix.lower() != ".md" or reference not in item["files"]:
            raise ValueError("Select a Markdown reference listed for this package")
        base = self.root / item["folder"]
        doc = base / path
        if not doc.resolve().is_relative_to(base.resolve()) or doc.is_symlink():
            raise ValueError("Reference is outside its package")
        data = doc.read_bytes()
        if hashlib.sha256(data).hexdigest() != item["files"][reference][0]:
            raise ValueError("Installed reference was modified locally")
        text = data.decode()
        return dict(
            id=skill_id,
            repository=item["repository"],
            revision=item["revision"],
            tree=item["tree"],
            reference=reference,
            text=text[start : start + length],
            next_start=start + length if start + length < len(text) else None,
            references=[
                k
                for k in item["files"]
                if k.endswith(".md") and not k.startswith(".source-notices/")
            ],
        )
