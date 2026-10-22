"""Fresh, app-owned workflow guidance shared by every chat provider."""

import hashlib
import re
from importlib.metadata import entry_points

from .tools import object_schema

GROUP = "aiidalab_assistant.workflow_guides"


def installed_guides():
    """Read plain resources on demand; never retain app/ORM state."""
    guides = []
    for entry in entry_points(group=GROUP):
        try:
            items = entry.load()()
            for item in items:
                if not all(
                    isinstance(item.get(k), str) and item[k].strip()
                    for k in ("id", "title", "source", "text")
                ):
                    raise ValueError("Guide needs id, title, source and text")
                topics = item.get("topics", [])
                if not isinstance(topics, list) or not all(
                    isinstance(t, str) for t in topics
                ):
                    raise ValueError("Guide topics must be strings")
                guides.append(
                    dict(
                        item,
                        app=entry.name,
                        sha256=hashlib.sha256(item["text"].encode()).hexdigest(),
                    )
                )
        except Exception as exc:
            guides.append(
                dict(
                    app=entry.name,
                    error=f"Cannot load {entry.name} workflow guide: {exc}",
                )
            )
    ids = [g["id"] for g in guides if "id" in g]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate installed workflow guide IDs")
    return guides


def read_workflow_guide(guide_id):
    for guide in installed_guides():
        if guide.get("id") == guide_id:
            return guide
    raise ValueError(f"Workflow guide unavailable: {guide_id}")


def register_workflow_guides(registry):
    registry.add(
        "read_workflow_guide",
        "Read the current app-owned operating guide and its content hash.",
        object_schema({"guide_id": {"type": "string"}}, ["guide_id"]),
        read_workflow_guide,
    )


def workflow_context(question, context, selection):
    """Select guides independently of provider, with full content and an audit ID."""
    words = set(re.findall(r"[a-z0-9]+", question.lower()))
    apps = {context.get("app"), selection.get("app")}
    selected = []
    catalog = []
    for guide in installed_guides():
        relevant = guide["app"] in apps or guide["app"].lower() in words
        if "error" in guide:
            if relevant:
                raise ValueError(
                    guide["error"] + "; specialized workflow guidance is unavailable."
                )
            continue
        catalog.append(
            {k: guide[k] for k in ("id", "app", "title", "source", "sha256")}
        )
        if relevant or words.intersection(t.lower() for t in guide.get("topics", [])):
            selected.append(guide)
    text = "\n".join(
        f"[App guide: {g['id']}@{g['sha256']}]\nSource: {g['source']}\n{g['text']}"
        for g in selected
    )
    return text, catalog, [g["id"] + "@" + g["sha256"] for g in selected]
