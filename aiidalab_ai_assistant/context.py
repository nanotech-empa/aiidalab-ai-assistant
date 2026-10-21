"""Provider-independent retrieval from local Git guidance and dated memory."""

from __future__ import annotations

import hashlib
import os
import re
from importlib.resources import files
from pathlib import Path

TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9_.-]{2,}")
STOP_WORDS = set(
    """the and that this with from for have has had can could would
should please what which when where why how does doing did are was were will you
your our its it's let's just also about into then than now all any some use using
want need help tell know give get set make work works done yes not""".split()
)


def knowledge_roots():
    """Read the checked-out agent repository, with no fetch or script execution."""
    configured = os.environ.get("AIIDALAB_ASSISTANT_MEMORY")
    if configured:
        roots = [Path(p).expanduser() for p in configured.split(os.pathsep) if p]
    else:
        repo = Path.home() / "opt/aiida-aiidalab-dev"
        roots = [
            repo / skill / section
            for skill in ("aiidalab-user-support", "aiida-aiidalab-dev")
            for section in ("memory/topics", "references")
        ]
    roots = [p for p in roots if p.is_dir()]
    roots.append(files("aiidalab_ai_assistant").joinpath("knowledge"))
    return roots


def _chunks(text: str, source: str) -> list[tuple[str, str]]:
    sections = re.split(r"(?=^#{1,3} )", text, flags=re.MULTILINE)
    return [(source, section.strip()) for section in sections if section.strip()]


def retrieve(query: str, limit: int = 5) -> str:
    if limit <= 0:
        return ""
    terms = set(TOKEN_RE.findall(query.lower())) - STOP_WORDS
    ranked = []
    for root in knowledge_roots():
        for entry in root.iterdir():
            if not entry.name.endswith(".md") or not entry.is_file():
                continue
            text = entry.read_text()
            source = (
                root.name
                + "/"
                + entry.name
                + "@"
                + hashlib.sha256(text.encode()).hexdigest()[:12]
            )
            for chunk_source, chunk in _chunks(text, source):
                words = set(TOKEN_RE.findall(chunk.lower()))
                heading = set(TOKEN_RE.findall(chunk.splitlines()[0].lower()))
                filename = set(re.split(r"[^a-z0-9]+", entry.name.lower()))
                score = (
                    3 * len(words & terms)
                    + 4 * len(heading & terms)
                    + 2 * len(filename & terms)
                )
                if score:
                    score += (
                        2
                        if root.name == "knowledge"
                        else 1
                        if root.name == "references"
                        else 0
                    )
                    ranked.append((score, chunk_source, chunk))
    selected, per_source = [], {}
    for item in sorted(ranked, reverse=True):
        source = item[1]
        if per_source.get(source, 0) >= 2:
            continue
        selected.append(item)
        per_source[source] = per_source.get(source, 0) + 1
        if len(selected) >= limit:
            break
    return "\n\n".join(
        f"[Memory source: {source}]\n{chunk[:4000]}" for _, source, chunk in selected
    )[:18000]
