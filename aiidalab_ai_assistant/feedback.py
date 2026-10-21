"""Reviewed, permission-gated contributions to the shared support memory."""

import difflib
import json
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .client import AIServiceError
from .codex_client import CodexAppServer

REPO = "nanotech-empa/aiida-aiidalab-dev"
REMOTE = f"https://github.com/{REPO}.git"
LOCAL_REPO = Path("/home/jovyan/opt/aiida-aiidalab-dev")
MEMORY = LOCAL_REPO / "aiidalab-user-support/memory"
ALLOWED_PERMISSIONS = {"WRITE", "MAINTAIN", "ADMIN"}


@dataclass
class MemoryDraft:
    topic: str
    original: str
    revised: str
    summary: str

    @property
    def diff(self):
        return "".join(
            difflib.unified_diff(
                self.original.splitlines(keepends=True),
                self.revised.splitlines(keepends=True),
                fromfile=f"a/{self.topic}",
                tofile=f"b/{self.topic}",
            )
        )


def _run(args, cwd=None, timeout=120):
    # Notebook kernels set FORCE_COLOR/CLICOLOR_FORCE even for captured pipes.
    # gh then adds ANSI escapes to --json output. Keep the override local to
    # these subprocesses; never change the notebook's own environment.
    env = os.environ.copy()
    env.update(NO_COLOR="1", CLICOLOR_FORCE="0", FORCE_COLOR="0")
    env.pop("GH_FORCE_TTY", None)
    result = subprocess.run(
        args, cwd=cwd, text=True, capture_output=True, timeout=timeout, env=env
    )
    if result.returncode:
        raise AIServiceError((result.stderr or result.stdout).strip()[:2000])
    return result.stdout.strip()


def github_permission():
    gh = shutil.which("gh") or "/opt/conda/bin/gh"
    if not Path(gh).exists():
        return None, "GitHub CLI is not installed."
    try:
        _run([gh, "auth", "status"], timeout=30)
        data = json.loads(
            _run(
                [gh, "repo", "view", REPO, "--json", "viewerPermission,nameWithOwner"],
                timeout=30,
            )
        )
    except json.JSONDecodeError:
        return None, "GitHub returned unreadable permission data. Try the check again."
    except AIServiceError as exc:
        return None, f"GitHub authentication check failed: {exc}"
    if not isinstance(data, dict) or data.get("nameWithOwner") != REPO:
        return (
            None,
            "GitHub did not return permissions for the shared memory repository.",
        )
    permission = data.get("viewerPermission")
    if permission not in ALLOWED_PERMISSIONS:
        return (
            permission,
            "You do not have permission to update the shared support memory.",
        )
    return permission, f"Authorized with {permission} permission."


def _topics():
    return sorted((MEMORY / "topics").glob("*.md"))


def prepare_draft(question, answer, correction, evidence, generate=None):
    permission, message = github_permission()
    if permission not in ALLOWED_PERMISSIONS:
        raise PermissionError(message)
    topics = _topics()
    corpus = "\n\n".join(
        f"FILE: aiidalab-user-support/memory/topics/{path.name}\n{path.read_text()}"
        for path in topics
    )
    prompt = f"""Curate a user correction into the existing AiiDAlab support memory.
Return JSON only with keys topic, revised, summary, needs_new_topic.
Choose exactly one existing FILE. Preserve useful history; mark superseded guidance
instead of silently deleting it. Add only durable, generalizable knowledge supported by
the correction/evidence. Distinguish verified facts, hypotheses, and time-sensitive
claims. Anonymize identities and private paths. Never include credentials, account IDs,
local AiiDA PKs, or chat transcript prose. If no existing file fits, set
needs_new_topic=true and do not invent a topic.

Original question: {question}
Original answer: {answer}
User correction: {correction}
Evidence/source: {evidence or "User-provided correction; independently unverified"}

Existing topics:
{corpus}
"""
    if generate is not None:
        raw = generate(prompt)
    else:
        client = CodexAppServer()
        try:
            raw = client.ask(prompt)
        finally:
            client.close()
    match = re.search(r"\{.*\}", raw, re.DOTALL)
    if not match:
        raise AIServiceError("The curator did not return a structured memory proposal.")
    data = json.loads(match.group())
    if data.get("needs_new_topic"):
        raise AIServiceError(
            "This correction needs a new memory topic and maintainer approval."
        )
    topic = data.get("topic", "")
    if topic.startswith("aiidalab-user-support/"):
        relative = topic
    else:
        relative = f"aiidalab-user-support/memory/topics/{Path(topic).name}"
    path = LOCAL_REPO / relative
    allowed = {path.resolve() for path in topics}
    if path.resolve() not in allowed:
        raise AIServiceError("The curator selected a non-existing topic.")
    revised = data.get("revised", "")
    if not revised.strip() or revised == path.read_text():
        raise AIServiceError("The proposal contains no memory change.")
    forbidden = re.compile(
        r"(sk-[A-Za-z0-9_-]{10,}|BEGIN .*PRIVATE KEY|\bPK\s*[:#]?\s*\d+)", re.I
    )
    if forbidden.search(revised):
        raise AIServiceError(
            "The proposed memory contains a credential or local PK and was blocked."
        )
    return MemoryDraft(
        relative,
        path.read_text(),
        revised,
        data.get("summary", "Curate support correction"),
    )


def publish_draft(draft):
    permission, message = github_permission()
    if permission not in ALLOWED_PERMISSIONS:
        raise PermissionError(message)
    gh = shutil.which("gh") or "/opt/conda/bin/gh"
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    branch = f"docs/memory-user-correction-{stamp}"
    with tempfile.TemporaryDirectory(prefix="aiidalab-memory-") as tmp:
        root = Path(tmp) / "repo"
        _run(["git", "clone", "--quiet", REMOTE, str(root)], timeout=180)
        _run(["git", "switch", "-c", branch], cwd=root)
        target = root / draft.topic
        if target.read_text() != draft.original:
            raise AIServiceError(
                "Shared memory changed since this proposal. Prepare a fresh diff."
            )
        target.write_text(draft.revised)
        _run(["git", "diff", "--check"], cwd=root)
        _run(["git", "add", draft.topic], cwd=root)
        _run(["git", "commit", "-m", "Curate AiiDAlab support correction"], cwd=root)
        _run(["git", "push", "-u", "origin", branch], cwd=root, timeout=180)
        body = (
            f"## Summary\n\n{draft.summary}\n\n"
            "## Review notes\n\n"
            "- Proposed through the AiiDAlab AI Support correction form.\n"
            "- User reviewed the generated memory diff before publication.\n"
            "- The selected AI provider assisted with curation and anonymization.\n"
        )
        body_file = Path(tmp) / "pr-body.md"
        body_file.write_text(body)
        url = _run(
            [
                gh,
                "pr",
                "create",
                "--repo",
                REPO,
                "--draft",
                "--title",
                "Curate AiiDAlab support correction",
                "--body-file",
                str(body_file),
                "--head",
                branch,
                "--base",
                "main",
            ],
            cwd=root,
            timeout=120,
        )
        _run(
            [gh, "pr", "view", url, "--json", "url,body,headRefName,baseRefName"],
            cwd=root,
        )
    return url
