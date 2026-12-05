"""On-demand AiiDA inspection and app discovery. Never retain ORM instances."""

import configparser
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from .app_feedback import feedback_repository
from .tools import object_schema


def profile_name():
    from aiida import load_profile
    from aiida.manage import get_manager

    profile = get_manager().get_profile() or load_profile()
    return profile.name


def search_processes(query="", state="", limit=20, offset=0, scope="all"):
    from aiida import orm

    profile_name()
    filters = {}
    if scope == "qe_app":
        from .qe import QE_PROCESS_TYPE

        filters["process_type"] = QE_PROCESS_TYPE
    if query:
        filters["or"] = [
            {"label": {"ilike": f"%{query}%"}},
            {"description": {"ilike": f"%{query}%"}},
        ]
    if state == "paused" and scope == "qe_app":
        from aiida.common.links import LinkType
        from aiida.tools.graph.graph_traversers import traverse_graph

        paused = (
            orm.QueryBuilder()
            .append(orm.ProcessNode, filters={"attributes.paused": True}, project="id")
            .all(flat=True)
        )
        if paused:
            ancestors = traverse_graph(
                paused, links_backward=[LinkType.CALL_CALC, LinkType.CALL_WORK]
            )["nodes"]
            filters["id"] = {"in": list(ancestors)}
        else:
            filters["attributes.paused"] = True
    elif state == "paused":
        filters["attributes.paused"] = True
    elif state == "failed":
        from .diagnostics import FAILED_STATES

        filters["and"] = [{"or": FAILED_STATES}]
    elif state:
        filters["attributes.process_state"] = state
    qb = orm.QueryBuilder().append(
        orm.ProcessNode,
        filters=filters,
        tag="p",
        project=[
            "id",
            "uuid",
            "label",
            "process_type",
            "attributes.process_state",
            "attributes.paused",
            "attributes.exit_status",
            "ctime",
        ],
    )
    total = qb.count()
    rows = qb.order_by({"p": {"ctime": "desc"}}).offset(offset).limit(limit).all()
    keys = [
        "pk",
        "uuid",
        "label",
        "process_type",
        "state",
        "paused",
        "exit_status",
        "created",
    ]
    items = [
        dict(
            zip(
                keys,
                [str(v) if isinstance(v, datetime) else v for v in row],
                strict=True,
            )
        )
        for row in rows
    ]
    return {
        "profile": profile_name(),
        "scope": scope,
        "total": total,
        "offset": offset,
        "items": items,
        "next_offset": offset + len(items) if offset + len(items) < total else None,
        "observed_at": datetime.now(timezone.utc).isoformat(),
    }


# Inspection families have exact subcommands; unrestricted `verdi run`/shell
# would bypass action review. Extend this declarative catalog as integrations grow.
READ_COMMANDS = {
    ("status",),
    ("--version",),
    ("process", "list"),
    ("process", "show"),
    ("process", "status"),
    ("process", "report"),
    ("node", "show"),
    ("node", "attributes"),
    ("node", "extras"),
    ("node", "repo", "ls"),
    ("node", "repo", "cat"),
    ("code", "list"),
    ("code", "show"),
    ("computer", "list"),
    ("computer", "show"),
    ("group", "list"),
    ("group", "show"),
    ("daemon", "status"),
    ("calcjob", "outputcat"),
    ("calcjob", "inputcat"),
}


def run_verdi(arguments):
    if not arguments or len(arguments) > 60 or any("\x00" in a for a in arguments):
        raise ValueError(
            "Provide verdi arguments as a JSON array, without the executable."
        )
    # Help is permitted only on a known command/group, without other arguments.
    command = tuple(arguments)
    prefixes = {
        prefix[:n] for prefix in READ_COMMANDS for n in range(1, len(prefix) + 1)
    }
    is_help = arguments[-1] == "--help" and command[:-1] in prefixes | {()}
    if not is_help and not any(command[: len(p)] == p for p in READ_COMMANDS):
        raise ValueError(
            (
                "This command is not an inspection command. Use "
                "control_process for play/pause/kill."
            )
        )
    if any(
        a in {"--output", "-o", "--profile", "-p"}
        or a.startswith(("--output=", "--profile="))
        for a in arguments
    ):
        raise ValueError(
            (
                "Output files and profile overrides are not accepted by "
                "this inspection tool."
            )
        )
    return _run_verdi(arguments)


def _run_verdi(arguments):
    profile = profile_name()
    completed = subprocess.run(
        ["verdi", "-p", profile, *arguments],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=45,
    )
    output = completed.stdout + completed.stderr
    return {
        "command": ["verdi", "-p", profile, *arguments],
        "returncode": completed.returncode,
        "output": output[-24000:],
        "truncated": len(output) > 24000,
        "observed_at": datetime.now(timezone.utc).isoformat(),
    }


def describe_process_control(identifier, action):
    from aiida import orm

    profile_name()
    node = orm.load_node(identifier)
    if not isinstance(node, orm.ProcessNode):
        raise ValueError("Select a process.")
    return {"action": action, "pk": node.pk, "label": node.process_label}


def control_process(identifier, action):
    import uuid

    identifier = str(uuid.UUID(identifier))
    if action not in {"play", "pause", "kill"}:
        raise ValueError("Unsupported process action")
    from aiida import orm

    profile_name()
    node = orm.load_node(identifier)
    if not isinstance(node, orm.ProcessNode) or node.is_terminated:
        raise ValueError("Select a non-terminated process")
    pk = node.pk
    del node
    result = _run_verdi(["process", action, identifier])
    result["pk"] = pk
    if result["returncode"] == 0:
        try:
            result["process_state"] = orm.load_node(identifier).process_state.value
        except (AttributeError, LookupError):
            pass
    return result


def discover_apps(apps_root=None):
    if apps_root is None:
        from aiidalab.config import AIIDALAB_APPS

        apps_root = os.environ.get("AIIDALAB_ASSISTANT_APPS", AIIDALAB_APPS)
    result = []
    for directory in sorted(Path(apps_root).iterdir()):
        if not directory.is_dir() or directory.name.startswith((".", "__")):
            continue
        item = {"id": directory.name, "installed": True, "title": directory.name}
        cfg = configparser.ConfigParser(interpolation=None)
        cfg.read(directory / "setup.cfg")
        for key in ("title", "description"):
            item[key] = cfg.get("aiidalab", key, fallback=item.get(key, ""))
        manifest = directory / "assistant.json"
        if manifest.is_file():
            try:
                item.update(json.loads(manifest.read_text()))
            except (ValueError, OSError):
                item["capability_error"] = "Assistant manifest could not be read"
        item["id"] = directory.name
        item["feedback_repository"] = feedback_repository(directory, cfg)
        package = cfg.get("metadata", "name", fallback="").lower().replace("_", "-")
        if package == "aiidalab-qe":
            from .qe import qe_pages

            item.update(
                external_qe=True,
                assistant={"embedded": False},
                workflow_pages=qe_pages(directory),
            )
        result.append(item)
    return result


def register_common(registry, store, sid, apps_url="../", apps_root=None):
    from .diagnostics import check_computer_connection, inspect_process
    from .qe import qe_app_guide, qe_link
    from .rerun import register_rerun
    from .resources import register_resource_advice
    from .result_arrays import inspect_result_array
    from .structure_editor import read_structure_editor_guide
    from .structures import search_structures

    register_rerun(registry)
    register_resource_advice(registry)

    registry.add(
        "structure_editor_guide",
        (
            "Read the shared native structure-editor guide: rotation, "
            "elements, CH2/CH3 and hydrogenation, orientation, previews"
            " and undo."
        ),
        object_schema(),
        read_structure_editor_guide,
    )

    registry.add(
        "inspect_result_array",
        "Read stored numeric NPZ/NPY result arrays when values are needed. "
        "File limit 8 MiB, uncompressed limit 32 MiB. Use saved input metadata "
        "for form setup. Select a FolderData/SinglefileData UUID from process "
        "outputs. Use its relative repository filename. "
        "First omit array_name for names/shapes/dtypes, "
        "then read one named array in C-order slices. Default limit 50, maximum "
        "200 values; follow next_offset. Read units and scientific meaning from "
        "linked metadata. Never use text repo cat on binary arrays.",
        object_schema(
            {
                "identifier": {"type": "string"},
                "filename": {"type": "string"},
                "array_name": {"type": "string"},
                "offset": {"type": "integer", "minimum": 0},
                "limit": {"type": "integer", "minimum": 1, "maximum": 200},
            },
            ["identifier"],
        ),
        inspect_result_array,
    )

    registry.add(
        "inspect_process",
        "Inspect a calculation/workflow and bounded child processes: current "
        "pause/state, computer, stored scheduler job/state, checkpoints and recent "
        "dated errors. Read-only database evidence, no live SSH/scheduler probe. "
        "Start here for paused, stuck or failed calculations. Omit optional limits "
        "initially (defaults: 8 processes, 3 logs each). Allowed maxima are 16 "
        "processes and 8 logs; follow truncation by inspecting individual children.",
        object_schema(
            {
                "identifier": {"type": "string"},
                "max_nodes": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 16,
                    "description": "Processes to inspect: 1–16; omit for default 8.",
                },
                "log_limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 8,
                    "description": "Recent logs per process: 1–8; omit for default 3.",
                },
            },
            ["identifier"],
        ),
        inspect_process,
    )

    registry.add(
        "check_computer_connection",
        "Verify the existing configured AiiDA computer connection once (45-second "
        "timeout), for current diagnosis or after the user renews credentials. "
        "No remote commands, files or process changes. Do not use for a hypothetical "
        "case, retry a known expired credential, or claim it checks the scheduler.",
        object_schema({"computer_uuid": {"type": "string"}}, ["computer_uuid"]),
        check_computer_connection,
    )

    string = {"type": "string"}
    registry.add(
        "search_structures",
        "Search AiiDA StructureData/CifData by label/description in any app. "
        "Paginated UUID results; empty query lists newest. This is not a chemical "
        "identity search. Use the destination app's importer to load a result.",
        object_schema(
            {
                "query": {"type": "string", "maxLength": 200},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50},
                "offset": {"type": "integer", "minimum": 0},
            }
        ),
        search_structures,
    )
    registry.add(
        "search_calculations",
        (
            "Search current AiiDA processes by label/description and"
            " state. Failed includes excepted and finished with nonzero exit. "
            "Scope qe_app returns QE app workflows, including waiting roots "
            "with paused descendants when searching for paused runs."
        ),
        object_schema(
            {
                "query": string,
                "state": {
                    "enum": [
                        "",
                        "created",
                        "running",
                        "waiting",
                        "finished",
                        "excepted",
                        "killed",
                        "paused",
                        "failed",
                    ]
                },
                "scope": {"enum": ["all", "qe_app"]},
                "limit": {"type": "integer", "minimum": 1, "maximum": 100},
                "offset": {"type": "integer", "minimum": 0},
            }
        ),
        search_processes,
    )
    registry.add(
        "run_verdi",
        (
            "Inspect AiiDA using verdi arguments (no shell). "
            "Supports process/node/code/computer/group/daemon "
            "inspection and --help. Use ['node', 'attributes', '<PK or UUID>'] "
            "to read the stored values of an AiiDA Dict."
        ),
        object_schema({"arguments": {"type": "array", "items": string}}, ["arguments"]),
        run_verdi,
    )
    registry.add(
        "control_process",
        (
            "Request play, pause, or kill of one process by UUID. "
            "Execution is shown to the user for confirmation."
        ),
        object_schema(
            {"identifier": string, "action": {"enum": ["play", "pause", "kill"]}},
            ["identifier", "action"],
        ),
        control_process,
        action=True,
        describe=describe_process_control,
    )
    registry.add(
        "list_apps",
        (
            "List installed applications and their declared "
            "capabilities. Unlisted capabilities are unknown."
        ),
        object_schema(),
        lambda: discover_apps(apps_root),
    )

    registry.add(
        "qe_app_guide",
        "Guide users through the Quantum ESPRESSO wizard and plugins. "
        "Return installed page links, registered extensions and store metadata. "
        "Pass an AiiDA process PK or UUID to link to its containing QE app workflow.",
        object_schema({"identifier": string}),
        lambda identifier="": qe_app_guide(
            discover_apps(apps_root), apps_url, identifier
        ),
    )

    def open_app(app_id, process_uuid="", workflow=""):
        import uuid

        from .navigation import workflow_destination

        apps = {app["id"]: app for app in discover_apps(apps_root)}
        app = apps[app_id]
        if app.get("external_qe"):
            return qe_link(app, apps_url, workflow or "wizard", process_uuid)
        if process_uuid:
            process_uuid = str(uuid.UUID(process_uuid))
        from aiidalab.config import AIIDALAB_APPS

        root = apps_root or os.environ.get("AIIDALAB_ASSISTANT_APPS", AIIDALAB_APPS)
        destination = workflow_destination(app, Path(root) / app_id, workflow)
        if "error" in destination:
            return destination
        notebook = destination["notebook"]
        store.configure(
            sid,
            selection={
                "app": app_id,
                "process_uuid": process_uuid,
                "workflow": destination["workflow"],
                "notebook": notebook,
            },
        )
        from urllib.parse import quote

        if destination["embedded"] is False:
            message = (
                "Open this link to use the existing GUI. This notebook has no "
                "embedded assistant; return to this chat to continue."
            )
        else:
            message = (
                "Open this link, then Continue in the destination chat "
                "to attach this conversation."
            )
        return {
            "url": (
                f"{apps_url.rstrip('/')}/{quote(app_id)}/{quote(notebook)}"
                f"?assistant_session={sid}"
            ),
            "session": sid,
            "workflow": destination["workflow"],
            "notebook": notebook,
            "selection": store.settings(sid)["selection"],
            "message": message,
        }

    registry.add(
        "open_app",
        (
            "Prepare an app link carrying this conversation and "
            "optional source calculation. Read list_apps and choose the requested "
            "declared workflow (e.g. neb, pdos, stm), required for multi-page apps. "
            "Never infer the destination from the source calculation's type. "
            "Use only the returned URL; the user opens it."
        ),
        object_schema(
            {"app_id": string, "process_uuid": string, "workflow": string}, ["app_id"]
        ),
        open_app,
    )
