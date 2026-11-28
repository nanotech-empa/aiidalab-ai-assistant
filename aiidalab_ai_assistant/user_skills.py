"""Capability discovery and provider-neutral tools for catalogued user skills."""

import os
from pathlib import Path

from .operations import discover_apps
from .tools import object_schema
from .workflow_guides import installed_guides


def capabilities(registry, apps_root=None):
    from aiida.common.exceptions import ConfigurationError
    from aiida.manage.configuration import get_config
    from aiidalab.config import AIIDALAB_APPS

    root = Path(apps_root or os.getenv("AIIDALAB_ASSISTANT_APPS", AIIDALAB_APPS))
    apps = discover_apps(root) if root.is_dir() else []
    caps = set()
    if apps and "list_apps" in registry.tools:
        caps.add("aiidalab.apps")
    try:
        if "inspect_process" in registry.tools and get_config().default_profile_name:
            caps.add("aiida.inspect")
    except ConfigurationError:
        pass
    for app in apps:
        for cap in app.get("skill_capabilities", []):
            if isinstance(cap, str):
                caps.add(cap)
        if app["id"] == "aiidalab-openbis" and "openbis_search" in registry.tools:
            for page in app.get("workflow_pages", {}).values():
                if not (root / app["id"] / page["notebook"]).is_file():
                    continue
                caps.add("openbis.records")
                for direction in ("import", "export"):
                    if (
                        direction in page.get("aliases", [])
                        and "openbis_open_gui" in registry.tools
                    ):
                        caps.add(f"openbis.{direction}-aiida")
    ids = {app["id"] for app in apps}
    for guide in installed_guides(apps_root=root):
        if guide.get("app") in ids and guide.get("id") == "orca.quantum-energy":
            caps.add("quantum.app-energy")
            if (
                "selected subspace" in guide["text"].lower()
                or "sqd" in guide["text"].lower()
            ):
                caps.add("quantum.sqd")
    return caps


def register_skills(registry, manager):
    def lookup(skill_id):
        item = manager.snapshot()["skills"].get(skill_id)
        if not item:
            raise ValueError("Unknown catalog ID")
        installed = manager.installed().get(skill_id)
        return dict(
            id=skill_id,
            title=item["title"],
            source=item["repository"],
            revision=(installed or item)["revision"],
            installed=bool(installed),
            message="Read this skill on demand."
            if installed
            else "Select this skill in the Skills panel to install it.",
        )

    registry.add(
        "find_user_skill",
        "Look up one specific catalog skill for this task. A missing skill is "
        "offered to the user.",
        object_schema({"skill_id": {"type": "string"}}, ["skill_id"]),
        lookup,
    )
    registry.add(
        "read_user_skill",
        "Read instructions or a package-local Markdown reference. Multiple "
        "skills can be consulted in a turn.",
        object_schema(
            {
                "skill_id": {"type": "string"},
                "reference": {"type": "string"},
                "start": {"type": "integer", "minimum": 0},
                "length": {"type": "integer", "minimum": 1, "maximum": 20000},
            },
            ["skill_id"],
        ),
        manager.read,
    )


def skill_context(manager, choices):
    catalog = manager.snapshot()["skills"]
    installed = manager.installed()
    inventory = [
        dict(
            id=name,
            description=row["description"],
            repository=row["repository"],
            revision=row["revision"],
            tree=row["tree"],
        )
        for name, row in installed.items()
    ]
    optional = {
        name: row["title"] for name, row in catalog.items() if name not in installed
    }
    selected = [manager.read(name) for name in dict.fromkeys(choices)]
    return inventory, optional, selected
