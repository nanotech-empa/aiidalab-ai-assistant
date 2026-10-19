"""Local retrieval over the curated support-memory snapshot."""

from __future__ import annotations

import hashlib
import os
import re
from importlib.resources import files
from pathlib import Path

TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9_.-]{2,}")


def _chunks(text: str, source: str) -> list[tuple[str, str]]:
    sections = re.split(r"(?=^#{1,3} )", text, flags=re.MULTILINE)
    return [(source, section.strip()) for section in sections if section.strip()]


def retrieve(query: str, limit: int = 5) -> str:
    terms = set(TOKEN_RE.findall(query.lower()))
    ranked = []
    configured = os.environ.get("AIIDALAB_ASSISTANT_MEMORY")
    roots = (
        [Path(p) for p in configured.split(os.pathsep)]
        if configured
        else [
            Path.home() / "opt/aiida-aiidalab-dev/aiidalab-user-support/memory/topics",
            Path.home() / "opt/aiida-aiidalab-dev/aiida-aiidalab-dev/memory/topics",
        ]
    )
    roots = [p for p in roots if p.is_dir()]
    roots.append(files("aiidalab_ai_assistant").joinpath("knowledge"))
    for root in roots:
        for entry in root.iterdir():
            if not entry.name.endswith(".md"):
                continue
            text = entry.read_text()
            source = entry.name + "@" + hashlib.sha256(text.encode()).hexdigest()[:12]
            for chunk_source, chunk in _chunks(text, source):
                words = TOKEN_RE.findall(chunk.lower())
                score = sum(3 if word in terms else 0 for word in set(words))
                score += sum(1 for term in terms if term in chunk.lower())
                if score:
                    ranked.append((score, chunk_source, chunk))
    selected = sorted(ranked, reverse=True)[:limit]
    return "\n\n".join(
        f"[Memory source: {source}]\n{chunk}" for _, source, chunk in selected
    )[:18000]
