"""Read openBIS evidence and route changes to the installed application GUIs.

Credentials belong to the ELN connector configuration, never to tool arguments.
pyBIS 6.9.1 prints authenticated payloads on some errors, so its transport is
replaced locally with a bounded, silent transport. Only reviewed result and
draft actions can request a scoped create operation.
"""

import hashlib
import json
import re
from datetime import datetime, timezone
from functools import wraps
from pathlib import Path
from urllib.parse import (
    quote,
    unquote,
    unquote_plus,
    urlencode,
    urljoin,
    urlsplit,
    urlunsplit,
)

from .tools import object_schema

CONFIG = Path.home() / ".aiidalab/aiidalab-eln-config.json"
APP = Path.home() / "apps/aiidalab-openbis"
GUIDE = Path(__file__).parent / "knowledge/openbis-workflows.md"
MAX_ACTIVITY = 2000
KINDS = {
    "objects": "get_objects",
    "collections": "get_experiments",
    "datasets": "get_datasets",
}
RECORD_VIEWS = {
    "spaces": "showSpacePageFromIdentifier",
    "projects": "showProjectPageFromIdentifier",
    "objects": "showViewSamplePageFromPermId",
    "collections": "showExperimentPageFromIdentifier",
    "datasets": "showViewDataSetPageFromPermId",
}
ROUTES = {
    "create_sample": ("1_sample_preparation.ipynb", "Create new sample"),
    "register_preparation": ("1_sample_preparation.ipynb", "Register preparation"),
    "process_template": ("1_sample_preparation.ipynb", "Save process template"),
    "measurements": ("2_sample_measurement.ipynb", ""),
    "import_simulations": ("3_import_export_simulations.ipynb", "Import simulations"),
    "export_simulations": ("3_import_export_simulations.ipynb", "Export simulations"),
    "create_molecule": (
        "3_import_export_simulations.ipynb",
        "Import simulations → Add molecule",
    ),
    "create_experiment": (
        "3_import_export_simulations.ipynb",
        "Export simulations → Select project and existing collection",
    ),
}
DOCS = {
    "workflows": GUIDE,
    "schema": APP / "docs/openBIS_schema_documentation.md",
    "molecular_search": APP / "docs/chemical_structure_search.md",
    "simulations": APP / "docs/simulation_object_types.md",
}


def _configuration():
    config = json.loads(CONFIG.read_text())
    url = config["default"]
    entry = config[url]
    parsed = urlsplit(url)
    if (
        entry.get("eln_type") != "openbis"
        or parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or not entry.get("token")
    ):
        raise ValueError("Configure a default HTTPS openBIS connection in the ELN app.")
    return url, entry["token"]


def connect(*, creation_type=None):
    """One client per operation; no global client, token cache or session files."""
    import requests
    from pybis import Openbis
    from pybis.utils import assign_jackson_ids

    if creation_type not in {None, "RESULT", "DRAFT"}:
        raise ValueError("Unsupported assistant creation type.")
    url, token = _configuration()
    origin = urlsplit(url)

    class AssistantClient(Openbis):
        def _post_request_full_url(self, full_url, request):
            target = urlsplit(full_url)
            method = request["method"]
            if (target.scheme, target.netloc) != (origin.scheme, origin.netloc):
                raise ValueError("openBIS read destination differs from configuration.")
            if not method.startswith(("get", "search")) and method != "isSessionActive":
                if not (
                    creation_type
                    and method == "createSamples"
                    and full_url == urljoin(self.url, self.as_v3)
                    and len(request["params"]) == 2
                    and len(request["params"][1]) == 1
                    and request["params"][1][0].get("typeId", {}).get("permId")
                    == creation_type
                ):
                    raise ValueError(
                        "This operation is outside the assistant connection scope."
                    )
            payload = dict(request, id="assistant", jsonrpc="2.0")
            for param in payload["params"]:
                assign_jackson_ids(param)
            response = requests.post(
                full_url,
                json=payload,
                timeout=(5, 25),
                verify=True,
                allow_redirects=False,
            )
            if response.status_code != 200:
                raise RuntimeError(f"openBIS HTTP status {response.status_code}")
            result = response.json()
            if "error" in result or "result" not in result:
                # Server messages may include credentials or authenticated requests.
                raise RuntimeError("openBIS could not complete this request.")
            return result["result"]

    return AssistantClient(url, token=token, use_cache=False)


def _clean(value):
    """Only ordinary JSON data crosses the tool boundary."""
    if isinstance(value, dict):
        return {
            str(k): _clean(v)
            for k, v in value.items()
            if not re.search(r"token|password|secret|api.?key", str(k), re.I)
        }
    if isinstance(value, list):
        return [_clean(v) for v in value]
    if isinstance(value, str):
        return re.sub(r"\$pat-[A-Za-z0-9_.@-]+", "[redacted]", value)
    return value


def _records(things):
    # Do not iterate lazy pyBIS entities: that can issue one request per cell.
    if isinstance(things, dict) and "objects" in things:
        # Mixed object types can make pyBIS 7's DataFrame construction fail on
        # list-valued properties. Select plain fields from the fetched response
        # without traversing lazy entities or retaining its reference graph.
        rows = []
        for obj in things["objects"]:
            row = dict(obj.get("properties", {}))
            for key in (
                "permId",
                "identifier",
                "code",
                "type",
                "registrationDate",
                "modificationDate",
            ):
                value = obj.get(key)
                if isinstance(value, dict):
                    value = value.get("code" if key == "type" else key)
                if value is not None:
                    if key.endswith("Date") and isinstance(value, (int, float)):
                        value = datetime.fromtimestamp(
                            value / 1000, timezone.utc
                        ).isoformat()
                    row[key] = value
            for key in ("registrator", "modifier"):
                person = obj.get(key) or {}
                if isinstance(person, dict) and person.get("userId"):
                    row[key] = person["userId"]
            for key in ("experiment", "project", "space"):
                linked = obj.get(key) or {}
                if isinstance(linked, dict):
                    value = linked.get("identifier") or linked.get("code")
                    if isinstance(value, dict):
                        value = value.get("identifier")
                    if value:
                        row[key] = value
            for key in ("parents", "children"):
                row[key] = []
                for related in obj.get(key) or []:
                    value = related.get("identifier") or related.get("permId")
                    if isinstance(value, dict):
                        value = value.get("identifier") or value.get("permId")
                    if value:
                        row[key].append(value)
            rows.append(row)
        rows = _clean(rows)
    else:
        rows = _clean(
            json.loads(things.df.to_json(orient="records", date_format="iso"))
        )
    for row in rows:
        for key, value in row.items():
            if isinstance(value, str) and len(value) > 6000:
                row[key] = value[:6000] + " [truncated]"
    return rows


def _guard(function):
    @wraps(function)
    def call(*args, **kwargs):
        try:
            result = function(*args, **kwargs)
            result = _clean(result)
            # Also protect non-PAT session tokens if this connector uses one later.
            try:
                _, token = _configuration()
                result = json.loads(json.dumps(result).replace(token, "[redacted]"))
            except (OSError, ValueError, KeyError):
                pass
            return result
        except Exception as exc:
            # Never use str(exc) here: pyBIS and requests may carry request data.
            return {
                "error": (
                    "openBIS inspection could not complete. Check the ELN connection "
                    "and the requested type/identifier. No records were changed."
                ),
                "error_type": type(exc).__name__,
            }

    return call


def _evidence(client, **values):
    return {
        "instance": client.url,
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "scope": "Records visible to the configured openBIS account.",
        **values,
    }


def _links(client, rows, kind):
    view = RECORD_VIEWS[kind]
    parts = urlsplit(client.url)
    path = parts.path.rstrip("/")
    if "/webapp/eln-lims" not in path:
        if not path.endswith("/openbis"):
            path += "/openbis"
        path += "/webapp/eln-lims"
    base = urlunsplit(parts._replace(path=path + "/", query="", fragment=""))
    for row in rows:
        identifier = row.get("permId") or row.get("code")
        if identifier:
            data = (
                [row["identifier"], False]
                if kind in {"collections", "spaces", "projects"}
                else {"permIdOrIdentifier": str(identifier)}
            )
            row["url"] = (
                base
                + "?"
                + urlencode(
                    {
                        "viewName": view,
                        "viewData": json.dumps(data, separators=(",", ":")),
                    },
                    # ELN-LIMS uses decodeURIComponent, not form decoding: a
                    # literal '+' for whitespace makes its JSON parse fail.
                    quote_via=quote,
                )
            )
    return rows


def repair_record_url(url):
    """Repair old form-encoded links at display time, preserving saved evidence.

    Only repair known ELN-LIMS routes whose JSON fails the frontend's percent
    decoding but succeeds with the old encoder's plus-to-space decoding. Valid
    URLs (including literal plus signs), origins and other parameters stay put.
    """
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.path.rstrip("/").endswith(
        "/webapp/eln-lims"
    ):
        return url
    fields = [field.partition("=") for field in parts.query.split("&")]
    values = {key: value for key, _, value in fields}
    if values.get("viewName") not in RECORD_VIEWS.values() or "viewData" not in values:
        return url
    raw = values["viewData"]
    try:
        json.loads(unquote(raw))
        return url
    except ValueError:
        pass
    try:
        data = json.loads(unquote_plus(raw))
    except ValueError:
        return url
    encoded = quote(json.dumps(data, separators=(",", ":")), safe="")
    query = "&".join(
        key + separator + (encoded if key == "viewData" else value)
        for key, separator, value in fields
    )
    return urlunsplit(parts._replace(query=query))


def _session_info(client):
    return client._post_request(
        client.as_v3, {"method": "getSessionInformation", "params": [client.token]}
    )


def session_user(client):
    return _session_info(client)["userName"]


@_guard
def status(include_user_details=False):
    client = connect()
    info = _session_info(client)
    person = info.get("person") or {}
    details = {}
    if include_user_details:
        details = {
            key: person[key]
            for key in ("firstName", "lastName", "email", "registrationDate")
            if person.get(key) is not None
        }
        if isinstance(details.get("registrationDate"), (int, float)):
            details["registrationDate"] = datetime.fromtimestamp(
                details["registrationDate"] / 1000, timezone.utc
            ).isoformat()
    return _evidence(
        client,
        connected=True,
        user_name=info["userName"],
        home_space=info.get("homeGroupCode") or (person.get("space") or {}).get("code"),
        operations="Inspection, application links and explicitly reviewed actions.",
        app_installed=(APP / "3_import_export_simulations.ipynb").is_file(),
        **({"user_details": details} if include_user_details else {}),
    )


@_guard
def directory(kind, space="", query="", offset=0, limit=20):
    client = connect()
    scope = {}
    if kind == "my_projects":
        if space:
            raise ValueError(
                "A personal project query takes its space from the session."
            )
        info = _session_info(client)
        user = info["userName"]
        space = info.get("homeGroupCode") or (
            (info.get("person") or {}).get("space") or {}
        ).get("code")
        source = "session home space"
        if not space:
            candidate = "LAB205_" + user.upper()
            matches = _records(
                client.get_spaces(code=candidate, count=1, use_cache=False)
            )
            if not any(row.get("code") == candidate for row in matches):
                return _evidence(
                    client,
                    user_name=user,
                    items=[],
                    home_space=None,
                    message=(
                        "No home space was reported and no matching EMPA personal "
                        "space was visible. Ask which space to use."
                    ),
                )
            space, source = (
                candidate,
                "visible space matching the EMPA personal-space convention",
            )
        scope = {"user_name": user, "space": space, "space_source": source}
        kind = "projects"
    if kind == "projects":
        page = client.get_projects(space=space or None, count=limit, start_with=offset)
    else:
        page = client.get_spaces(count=limit, start_with=offset, use_cache=False)
    rows = _records(page)
    end = offset + len(rows)
    for row in rows:
        if kind == "spaces":
            row["identifier"] = "/" + row["code"]
    term = query.casefold()
    hits = [
        row
        for row in rows
        if any(
            term in str(row.get(key) or "").casefold()
            for key in ("code", "identifier", "description")
        )
    ]
    return _evidence(
        client,
        items=_links(client, hits, kind),
        **scope,
        candidate_total=page.totalCount,
        next_offset=end if rows and end < page.totalCount else None,
    )


@_guard
def schema(kind="objects", type_code="", limit=100, offset=0):
    client = connect()
    plural, singular = {
        "objects": ("get_object_types", "get_object_type"),
        "collections": ("get_experiment_types", "get_experiment_type"),
        "datasets": ("get_dataset_types", "get_dataset_type"),
    }[kind]
    if type_code:
        entity = getattr(client, singular)(type_code)
        assignments = _records(entity.get_property_assignments())
        # The type data includes vocabulary/link targets, absent from the frame.
        data = entity.data
        return _evidence(
            client,
            kind=kind,
            type=type_code,
            description=data.get("description", ""),
            metadata=data.get("metaData", {}),
            assignments=assignments,
            property_definitions=[
                {
                    key: a.get("propertyType", {}).get(key)
                    for key in (
                        "code",
                        "label",
                        "description",
                        "dataType",
                        "multiValue",
                        "vocabulary",
                        "sampleType",
                        "metaData",
                    )
                }
                for a in entity.__dict__.get("_propertyAssignments", [])
            ],
        )
    things = getattr(client, plural)(start_with=offset, count=limit)
    rows = _records(things)
    total = things.totalCount
    return _evidence(
        client,
        kind=kind,
        items=rows,
        total=total,
        next_offset=offset + len(rows)
        if total and offset + len(rows) < total
        else None,
    )


def _search(
    client,
    kind,
    type_code="",
    space="",
    project="",
    collection="",
    where=None,
    limit=20,
    offset=0,
    identifier="",
    related_to="",
):
    arguments = {"start_with": offset, "count": limit, "props": ["*"]}
    for key, value in (
        ("type", type_code),
        ("space", space),
        ("project", project),
        ("where", where),
    ):
        if value:
            arguments[key] = value
    if collection:
        if kind == "collections":
            raise ValueError("Collections cannot be filtered by collection.")
        arguments["collection"] = collection
    if identifier:
        # pyBIS returns parents/children as full object identifiers. Let the
        # assistant follow those links without mistaking them for permIDs.
        key = (
            "identifier"
            if kind == "objects" and identifier.startswith("/")
            else "permId"
        )
        if kind == "collections" and identifier.startswith("/"):
            parent, _, code = identifier.rpartition("/")
            if project and project != parent:
                raise ValueError("Experiment identifier and project disagree.")
            arguments.update(project=parent, code=code)
        else:
            arguments[key] = identifier
    if related_to:
        if kind == "objects":
            arguments["withParents"] = related_to
        elif kind == "datasets":
            arguments["sample"] = related_to
        else:
            raise ValueError("Use objects or datasets for related records.")
    if kind == "objects":
        arguments["attrs"] = [
            "experiment",
            "parents",
            "children",
            "registrator",
            "modifier",
        ]
        arguments["raw_response"] = True
    things = getattr(client, KINDS[kind])(**arguments)
    rows = _links(client, _records(things), kind)
    total = things["totalCount"] if isinstance(things, dict) else things.totalCount
    return {
        "kind": kind,
        "items": rows,
        "total": total,
        "offset": offset,
        "next_offset": offset + len(rows)
        if total and offset + len(rows) < total
        else None,
    }


@_guard
def search(
    kind="objects",
    type_code="",
    space="",
    project="",
    collection="",
    where=None,
    limit=20,
    offset=0,
    identifier="",
    related_to="",
):
    client = connect()
    return _evidence(
        client,
        **_search(
            client,
            kind,
            type_code,
            space,
            project,
            collection,
            where,
            limit,
            offset,
            identifier,
            related_to,
        ),
    )


@_guard
def recent_activity(
    kind="collections",
    type_code="EXPERIMENT",
    space="",
    project="",
    limit=10,
    exclude_person="",
    date_field="modificationDate",
    offset=0,
):
    """Rank a bounded *complete* inventory; never mislabel a first page as latest."""
    if date_field not in {"registrationDate", "modificationDate"}:
        raise ValueError("Select registrationDate or modificationDate.")
    client = connect()
    rows = []
    total = None
    while len(rows) < MAX_ACTIVITY:
        page = _search(
            client, kind, type_code, space, project, limit=200, offset=len(rows)
        )
        total = page["total"]
        rows.extend(page["items"])
        if not page["items"] or page["next_offset"] is None:
            break
    if total is None or len(rows) < total:
        return _evidence(
            client,
            complete=False,
            scanned=len(rows),
            total=total,
            message=(
                "Narrow the space/project/type before asking for the latest activity."
            ),
        )
    if exclude_person:
        rows = [
            row
            for row in rows
            if exclude_person.casefold() != str(row.get("modifier", "")).casefold()
        ]
    rows.sort(key=lambda row: str(row.get(date_field) or ""), reverse=True)
    end = offset + limit
    return _evidence(
        client,
        complete=True,
        scanned=total,
        order_by=f"{date_field} descending",
        undated=sum(not row.get(date_field) for row in rows),
        next_offset=end if end < len(rows) else None,
        excluded_modifier=exclude_person,
        interpretation=(
            "Ordered by entry registration. Physical performance dates require "
            "separate evidence."
            if date_field == "registrationDate"
            else "Latest recorded edits do not establish current activity. "
            "Modification of a contained record may not update its collection."
        ),
        items=_links(client, rows[offset:end], kind),
    )


@_guard
def guide(topic="workflows", start=0, length=12000, section=""):
    path = DOCS[topic]
    content = path.read_text()
    digest = hashlib.sha256(content.encode()).hexdigest()
    if section:
        if topic != "schema":
            raise ValueError("Sections are available for the schema guide.")
        term = section.casefold().strip()
        sections = re.split(r"(?=^### [^#])", content, flags=re.M)
        matches = []
        for block in sections:
            heading = re.match(r"### ([^\n]+)", block)
            code = re.search(r"^\* \*\*Code:\*\* `([^`]+)`", block, re.M)
            if heading and (
                heading[1].strip().casefold() == term
                or (code and code[1].casefold() == term)
            ):
                matches.append(block)
        if not matches:
            return {
                "source": path.name,
                "sha256": digest,
                "section": section,
                "error": "No matching schema heading or code. Read the schema index.",
            }
        content = "\n".join(matches)
    return {
        "topic": topic,
        "source": path.name,
        "sha256": digest,
        "text": content[start : start + length],
        "next_start": start + length if start + length < len(content) else None,
        "note": (
            "Versioned workflow knowledge; inspect the server for its current state."
        ),
    }


@_guard
def open_gui(workflow, simulation_permid=""):
    notebook, tab = ROUTES[workflow]
    if not (APP / notebook).is_file():
        return {"error": "The openBIS application is not installed."}
    url = "/apps/apps/aiidalab-openbis/" + notebook
    if simulation_permid:
        if workflow != "import_simulations":
            return {"error": "A simulation selection is only supported for import."}
        if not re.fullmatch(r"[0-9]+-[0-9]+", simulation_permid):
            return {"error": "Use the exact simulation permID returned by openBIS."}
        client = connect()
        simulations = _search(client, "objects", identifier=simulation_permid)["items"]
        if len(simulations) != 1 or simulations[0].get("permId") != simulation_permid:
            return {
                "error": (
                    "This simulation is not visible on the active openBIS connection."
                )
            }
        record = simulations[0]
        archive_id = record.get("AIIDA_NODE")
        if not isinstance(archive_id, str) or not re.fullmatch(
            r"[0-9]+-[0-9]+", archive_id
        ):
            return {"error": "This record has no linked AiiDA archive."}
        archives = _search(
            client, "objects", type_code="AIIDA_NODE", identifier=archive_id
        )["items"]
        if len(archives) != 1 or archives[0].get("permId") != archive_id:
            return {
                "error": (
                    "The linked AiiDA archive is not visible on the active openBIS "
                    "connection."
                )
            }
        selection = {
            "simulation_permid": simulation_permid,
            "openbis_instance": client.url.rstrip("/"),
        }
        return {
            "url": url + "?" + urlencode(selection),
            "label": "Open Import simulations",
            "workflow": workflow,
            "tab": tab,
            "prefilled": True,
            "simulation_permid": simulation_permid,
            "archive_permid": archive_id,
            "message": (
                "The existing Import simulations form selects this record. "
                "Click Import into AiiDA. Then open the result link shown there."
            ),
        }
    return {
        "url": url,
        "workflow": workflow,
        "tab": tab,
        "prefilled": False,
        "message": (
            "Create the destination collection in the openBIS laboratory GUI, "
            "then select it in this export form. No records were changed."
            if workflow == "create_experiment"
            else "Open the existing GUI and select the indicated tab. "
            "No records were changed. This version does not prefill its fields."
        ),
    }


def register_openbis(registry, *, save_preview=None):
    # Optional app-owned domain services. Importing them never connects or loads
    # the legacy chatbot stack; tools use the same bounded read-only transport.
    try:
        from aiida_openbis.assistant_queries import register_tools
    except ModuleNotFoundError as exc:
        if exc.name not in {"aiida_openbis", "aiida_openbis.assistant_queries"}:
            raise
    else:
        register_tools(registry)
    try:
        from aiida_openbis.assistant_actions import register_actions
    except ModuleNotFoundError as exc:
        if exc.name not in {"aiida_openbis", "aiida_openbis.assistant_actions"}:
            raise
    else:
        register_actions(registry)
    string = {"type": "string", "maxLength": 500}
    if save_preview is not None:
        from .openbis_preview import register_preview

        register_preview(registry, save_preview)
    kind = {"enum": list(KINDS)}
    paging = {
        "limit": {"type": "integer", "minimum": 1, "maximum": 100},
        "offset": {"type": "integer", "minimum": 0},
    }
    registry.add(
        "openbis_directory",
        "For 'my projects' use kind=my_projects to resolve the user's personal space. "
        "List visible spaces or projects using the other kinds. "
        "Query matches codes and descriptions on each page. candidate_total is the "
        "unfiltered total. Follow next_offset.",
        object_schema(
            {
                "kind": {"enum": ["spaces", "projects", "my_projects"]},
                "query": string,
                "space": string,
                **paging,
            },
            ["kind"],
        ),
        directory,
    )
    registry.add(
        "openbis_status",
        "Check the active openBIS identity and its reported home space. Request "
        "include_user_details only for questions about the user's account details.",
        object_schema({"include_user_details": {"type": "boolean"}}),
        status,
    )
    registry.add(
        "openbis_schema",
        "Inspect live object/collection/dataset types. Supply type_code for required "
        "properties, vocabulary and relationship definitions. No schema changes.",
        object_schema({"kind": kind, "type_code": string, **paging}),
        schema,
    )
    registry.add(
        "openbis_search",
        "Search live openBIS records. Inspect schema first; where maps property "
        "codes to values (use *text* for contains). identifier accepts a permID "
        "or a full object identifier from parents/children. Follow parents to "
        "resolve a substance/crystal's ideal concept. related_to finds children "
        "of an object or its datasets. For saved STM/STS simulations use "
        "type_code=SPM_SIMULATION and check SPM_MODES, names and linked materials. "
        "AIIDA_NODE is the archive record; retain the simulation permID for import. "
        "Follow pagination.",
        object_schema(
            {
                "kind": kind,
                "type_code": string,
                "space": string,
                "project": string,
                "collection": string,
                "identifier": string,
                "related_to": string,
                "where": {
                    "type": "object",
                    "maxProperties": 12,
                    "additionalProperties": {"type": "string", "maxLength": 1000},
                },
                **paging,
            }
        ),
        search,
    )
    registry.add(
        "openbis_recent_activity",
        "Rank a complete visible inventory by registrationDate or modificationDate. "
        "Use registrationDate for the most recently recorded preparation. "
        "Defaults to EXPERIMENT collections. Narrow space/project/type for large "
        "inventories. exclude_person is an exact modifier ID; do not infer colleagues.",
        object_schema(
            {
                "kind": kind,
                "type_code": string,
                "space": string,
                "project": string,
                "limit": paging["limit"],
                "exclude_person": string,
                "date_field": {"enum": ["registrationDate", "modificationDate"]},
                "offset": paging["offset"],
            }
        ),
        recent_activity,
    )
    registry.add(
        "openbis_guide",
        "Read app documentation. For the normative schema use topic=schema and "
        "optionally section=exact type code or heading. Page with next_start.",
        object_schema(
            {
                "topic": {"enum": list(DOCS)},
                "start": paging["offset"],
                "section": string,
                "length": {"type": "integer", "minimum": 100, "maximum": 18000},
            }
        ),
        guide,
    )
    registry.add(
        "openbis_open_gui",
        "Return a link to the EXISTING GUI for creation, sample preparation, "
        "measurement upload, or simulation import/export. For import_simulations, "
        "pass the exact selected openBIS simulation_permid from the search, "
        "not the archive permID or source AiiDA PK. This preselects the simulation "
        "and leaves the import button to the user.",
        object_schema(
            {"workflow": {"enum": list(ROUTES)}, "simulation_permid": string},
            ["workflow"],
        ),
        open_gui,
    )
