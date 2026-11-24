"""Resolve app-owned destinations without guessing from a source calculation."""

import re
from pathlib import Path


def workflow_destination(app, directory, workflow):
    pages = app.get("workflow_pages", {})
    if not pages and app.get("notebook"):
        pages = {"main": {"notebook": app["notebook"]}}
    choices = {
        name: {
            "notebook": route.get("notebook"),
            "title": route.get("title", name),
            "aliases": route.get("aliases", []),
        }
        for name, route in pages.items()
    }

    def error(message):
        return {"error": message, "app": app["id"], "workflows": choices}

    if not workflow and app.get("workflow_pages"):
        return error(
            "Choose the requested workflow explicitly. A selected calculation "
            "is a source, not the destination of a new task."
        )

    def normalize(value):
        return re.sub(r"[\s-]+", "_", value.strip().casefold())

    requested = normalize(workflow or "main")
    matches = [
        name
        for name, route in pages.items()
        if requested
        in {normalize(name), *(normalize(a) for a in route.get("aliases", []))}
    ]
    if len(matches) != 1:
        return error("Choose one of the declared workflows; no page was selected.")
    key = matches[0]
    route = pages[key]
    notebook = route.get("notebook")
    root = Path(directory).resolve()
    if (
        not isinstance(notebook, str)
        or "/" in notebook
        or "\\" in notebook
        or not notebook.endswith(".ipynb")
        or not (root / notebook).resolve().is_relative_to(root)
        or not (root / notebook).is_file()
    ):
        return error("The declared destination notebook is unavailable in this app.")
    return {
        "workflow": key,
        "notebook": notebook,
        "title": route.get("title", key),
        "embedded": route.get("assistant", app.get("assistant", {})).get(
            "embedded", True
        ),
    }
