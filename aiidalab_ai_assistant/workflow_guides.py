"""Fresh, app-owned workflow guidance shared by every chat provider."""

import hashlib
import json
import os
import re
from importlib.metadata import entry_points
from pathlib import Path

from .tools import object_schema

GROUP = "aiidalab_assistant.workflow_guides"


def manifest_guides(apps_root=None):
    """Read declared resources in notebook apps without importing their code."""
    from aiidalab.config import AIIDALAB_APPS

    root = Path(apps_root or os.environ.get("AIIDALAB_ASSISTANT_APPS", AIIDALAB_APPS))
    if not root.is_dir():
        return []
    guides = []
    for manifest in sorted(root.glob("*/assistant.json")):
        app = manifest.parent.name
        try:
            declarations = json.loads(manifest.read_text()).get("workflow_guides", [])
            if not isinstance(declarations, list) or len(declarations) > 10:
                raise ValueError("Invalid workflow guide manifest")
            for item in declarations:
                path = (manifest.parent / item["path"]).resolve()
                if (
                    not path.is_relative_to(manifest.parent.resolve())
                    or path.suffix != ".md"
                ):
                    raise ValueError("Guide must be a Markdown resource inside its app")
                if path.stat().st_size > 100000:
                    raise ValueError("Guide exceeds the resource size limit")
                content = path.read_text()
                if not content.strip() or not item.get("id") or not item.get("title"):
                    raise ValueError("Guide needs nonempty id, title and text")
                topics = item.get("topics", [])
                if not isinstance(topics, list) or not all(
                    isinstance(t, str) for t in topics
                ):
                    raise ValueError("Guide topics must be strings")
                guides.append(
                    {
                        "id": item["id"],
                        "title": item["title"],
                        "topics": topics,
                        "app": app,
                        "source": f"{app}/{item['path']}",
                        "text": content,
                        "sha256": hashlib.sha256(content.encode()).hexdigest(),
                    }
                )
        except (OSError, ValueError, KeyError, TypeError):
            guides.append(
                {"app": app, "error": f"Cannot load {app} workflow guide manifest"}
            )
    return guides


def installed_guides(apps_root=None):
    """Read plain resources on demand; never retain app/ORM state."""
    guides = manifest_guides() if apps_root is None else manifest_guides(apps_root)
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
