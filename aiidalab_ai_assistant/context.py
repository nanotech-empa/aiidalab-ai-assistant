"""Local retrieval over the curated support-memory snapshot."""

from __future__ import annotations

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
    live = Path("/home/jovyan/opt/aiida-aiidalab-dev/aiidalab-user-support/memory/topics")
    knowledge = live if live.is_dir() else files("aiidalab_ai_assistant").joinpath("knowledge")
    for entry in knowledge.iterdir():
        if entry.name.endswith(".md"):
            for source, chunk in _chunks(entry.read_text(), entry.name):
                words = TOKEN_RE.findall(chunk.lower())
                score = sum(3 if word in terms else 0 for word in set(words))
                score += sum(1 for term in terms if term in chunk.lower())
                ranked.append((score, source, chunk))
    selected = sorted(ranked, reverse=True)[:limit]
    return "\n\n".join(
        f"[Memory source: {source}]\n{chunk}" for _, source, chunk in selected
    )
