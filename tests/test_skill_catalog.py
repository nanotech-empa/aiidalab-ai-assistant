import hashlib
import json
import subprocess

import pytest

from aiidalab_ai_assistant.providers import APIProvider
from aiidalab_ai_assistant.service import AssistantService
from aiidalab_ai_assistant.sessions import SessionStore
from aiidalab_ai_assistant.skill_catalog import SkillCatalog


def git(repo, *args):
    return subprocess.check_output(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.email=test@localhost",
            "-c",
            "user.name=Catalog test",
            *args,
        ],
        text=True,
    ).strip()


def commit(repo):
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "Fixture revision")
    return git(repo, "rev-parse", "HEAD")


@pytest.fixture
def catalog(tmp_path, monkeypatch):
    manager = SkillCatalog(tmp_path / "user")
    seed = manager.snapshot()
    repos = {}
    for key in ("empa", "qiskit"):
        repo = tmp_path / key
        repo.mkdir()
        git(repo, "init", "-qb", "main")
        repos[key] = repo
        monkeypatch.setenv(
            "AIIDALAB_ASSISTANT_" + key.upper() + "_SKILLS_REPO", str(repo)
        )
        (repo / "LICENSE").write_text("Test notice")
        for name, item in seed["skills"].items():
            if item["source"] != key:
                continue
            path = repo / item["path"]
            (path / "references").mkdir(parents=True)
            (path / "SKILL.md").write_text(
                f"---\nname: {name}\ndescription: Test instructions\n---\n"
                "Read the references."
            )
            (path / "references" / "guide.md").write_text("Version one")
    qiskit = commit(repos["qiskit"])
    entries = [
        {k: v for k, v in item.items() if k not in ("revision", "tree", "repository")}
        for item in seed["skills"].values()
    ]
    (repos["empa"] / "catalog.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "sources": {
                    "empa": {
                        "repository": "nanotech-empa/aiida-aiidalab-dev",
                        "revision": "catalog-commit",
                    },
                    "qiskit": {"repository": "Qiskit/skills", "revision": qiskit},
                },
                "skills": entries,
            }
        )
    )
    commit(repos["empa"])
    return manager, repos, manager.refresh()


def test_dependency_update_atomicity_and_provenance(catalog):
    m, repos, c = catalog
    assert m.changes(c, {"openbis.export-aiida"}) == (
        ["aiida-openbis-transfer"],
        [],
        [],
    )
    assert set(m.apply(["aiida-openbis-transfer"], c)) == {
        "aiida-openbis-transfer",
        "openbis-records",
        "aiida-process-results",
        "aiidalab-app-workflows",
    }
    old = m.installed()
    before = (m.root / "installed.json").read_bytes()
    (repos["empa"] / "README.md").write_text("unrelated")
    commit(repos["empa"])
    c2 = m.refresh()
    assert m.changes(c2, set()) == ([], [], [])
    assert m.apply(["aiida-openbis-transfer"], c2)
    assert (m.root / "installed.json").read_bytes() == before
    file = repos["empa"] / "skills/openbis-records/references/guide.md"
    file.write_text("Updated")
    revision = commit(repos["empa"])
    updated = m.refresh()
    assert m.changes(updated, set()) == ([], ["openbis-records"], [])
    with pytest.raises(ValueError, match="another page"):
        m.apply(["openbis-records"], c2)
    m.apply(["openbis-records"], updated)
    assert m.read("openbis-records", "references/guide.md")["text"] == "Updated"
    info = m.installed()["openbis-records"]
    assert info["revision"] == revision and info["tree"] == git(
        repos["empa"], "rev-parse", revision + ":skills/openbis-records"
    )
    assert (
        m.root / info["folder"] / ".source-notices/LICENSE"
    ).read_text() == "Test notice"
    assert m.installed()["aiida-openbis-transfer"] == old["aiida-openbis-transfer"]
    with pytest.raises(ValueError):
        m.read("openbis-records", "../catalog.json")
    (m.root / info["folder"] / "SKILL.md").write_text("User edits")
    assert m.changes(updated, set())[2] == ["openbis-records"]
    with pytest.raises(ValueError, match="modified"):
        m.apply(["aiida-openbis-transfer"], updated)
    with pytest.raises(ValueError, match="modified"):
        m.read("openbis-records")


def test_invalid_second_package_cannot_partially_replace_first(catalog):
    m, repos, c = catalog
    m.apply(["openbis-records"], c)
    old = m.installed()
    path = repos["empa"] / "skills/openbis-records/references/guide.md"
    path.write_text("Changed")
    (repos["empa"] / "skills/aiidalab-app-workflows/SKILL.md").write_text("Broken")
    commit(repos["empa"])
    updated = m.refresh()
    with pytest.raises(ValueError, match="metadata"):
        m.apply(["openbis-records", "aiidalab-app-workflows"], updated)
    assert (
        m.installed() == old
        and m.read("openbis-records", "references/guide.md")["text"] == "Version one"
    )


def test_upstream_optional_pack_only_and_failed_refresh(catalog, monkeypatch, tmp_path):
    m, repos, c = catalog
    name = "select-sqd-eigensolver"
    assert m.changes(c, set(), [name])[0] == [name]
    m.apply([name], c)
    info = m.installed()[name]
    assert list(m.installed()) == [name]
    for path in ("references/guide.md", "SKILL.md"):
        assert (
            info["files"][path][0]
            == hashlib.sha256(
                (repos["qiskit"] / "skills" / name / path).read_bytes()
            ).hexdigest()
        )
    monkeypatch.setenv(
        "AIIDALAB_ASSISTANT_EMPA_SKILLS_REPO", str(tmp_path / "unavailable")
    )
    with pytest.raises(ValueError, match="Cannot read"):
        m.refresh()
    assert m.snapshot() == c and m.read(name)["revision"] == git(
        repos["qiskit"], "rev-parse", "HEAD"
    )


@pytest.mark.parametrize("kind", ["openai", "anthropic"])
def test_two_provider_protocols_use_actual_registry_and_store(
    catalog, tmp_path, monkeypatch, kind
):
    manager, _, snapshot = catalog
    manager.apply(["aiida-openbis-transfer", "select-sqd-eigensolver"], snapshot)
    monkeypatch.setattr(
        "aiidalab_ai_assistant.service.profile_name", lambda: "isolated"
    )
    svc = AssistantService(store=SessionStore(tmp_path / "user"), apps_root=tmp_path)
    provider = APIProvider(kind, "fixture", "http://localhost")
    calls = []

    # Exercise both providers' actual tool-call and result-message formats.
    # The transport is deterministic and carries no scientific or ELN records.
    def request(path, payload):
        calls.append(path)
        instructions = payload.get("system", payload.get("instructions"))
        assert "openbis-records" in instructions
        assert any(t["name"] == "read_user_skill" for t in payload["tools"])
        if len(calls) == 1:
            args = {"skill_id": "openbis-records", "reference": "references/guide.md"}
            if kind == "openai":
                return {
                    "output": [
                        {
                            "type": "function_call",
                            "name": "read_user_skill",
                            "call_id": "1",
                            "arguments": json.dumps(args),
                        }
                    ]
                }
            return {
                "content": [
                    {
                        "type": "tool_use",
                        "id": "1",
                        "name": "read_user_skill",
                        "input": args,
                    }
                ]
            }
        assert "Version one" in json.dumps(payload)
        return (
            {"output_text": "Read"}
            if kind == "openai"
            else {"content": [{"type": "text", "text": "Read"}]}
        )

    monkeypatch.setattr(provider, "request", request)
    svc.answer(
        "Archivia questo risultato ORCA nel campione selezionato",
        provider,
        "fixture",
        skills=("aiida-openbis-transfer", "aiida-process-results"),
    )
    assert len(calls) == 2
    assert (
        sum(
            s.startswith("User skill:")
            for s in svc.store.history(svc.session_id)[-1]["metadata"][
                "knowledge_sources"
            ]
        )
        == 3
    )


def test_panel_offers_only_relevant_missing_solver_then_rescans(
    catalog, tmp_path, monkeypatch
):
    from aiidalab_ai_assistant.panel import AssistantPanel

    manager, _, snapshot = catalog
    panel = AssistantPanel(
        store=SessionStore(tmp_path / "user"), apps_root=tmp_path, autoconnect=False
    )
    manager.apply(["openbis-records"], snapshot)
    try:
        panel.skills_panel.offer("select-sqd-eigensolver")
        assert [value for _, value in panel.skills_panel.new.options] == [
            "select-sqd-eigensolver"
        ]
        assert panel.skills_panel.new.value == ("select-sqd-eigensolver",)
        assert list(manager.installed()) == ["openbis-records"]
        monkeypatch.setattr(panel, "_background", lambda fn: fn())
        panel.skills_panel.run(True)
        assert not panel.skills_panel.requested
    finally:
        panel.close()
