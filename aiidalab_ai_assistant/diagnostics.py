"""Read-only process evidence collection."""

from __future__ import annotations

import re
import subprocess

IDENTIFIER = re.compile(r"(?:\d+|[0-9a-fA-F-]{32,36})\Z")
UUID_IN_TEXT = re.compile(
    r"(?<![0-9a-f])([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})(?![0-9a-f])",
    re.IGNORECASE,
)
NAMED_PK_IN_TEXT = re.compile(
    r"\b(?:process|calculation|workflow|workchain|node)\s+(?:pk\s*)?#?\s*(\d+)\b",
    re.IGNORECASE,
)
FAILED_STATES = [
    {"attributes.process_state": "excepted"},
    {
        "attributes.process_state": "finished",
        "attributes.exit_status": {"or": [{">": 0}, {"<": 0}]},
    },
]


def validate_identifier(value: str) -> str:
    value = value.strip()
    if not IDENTIFIER.fullmatch(value):
        raise ValueError("Enter an AiiDA PK or UUID (UUID is preferred).")
    return value


def extract_process_identifier(text: str) -> str | None:
    """Extract UUIDs or explicitly labelled PKs, not ordinary numeric parameters."""
    if match := UUID_IN_TEXT.search(text):
        return match.group(1)
    if match := NAMED_PK_IN_TEXT.search(text):
        return match.group(1)
    return None


def _verdi(*args: str) -> str:
    completed = subprocess.run(
        ["verdi", *args],
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    output = (completed.stdout + "\n" + completed.stderr).strip()
    return output[-12000:] or f"Command exited with status {completed.returncode}."


def collect_process_evidence(identifier: str) -> str:
    """Collect status and report only; never mutate the process."""
    identifier = validate_identifier(identifier)
    status = _verdi("process", "status", identifier)
    report = _verdi("process", "report", identifier)
    return (
        f"Read-only AiiDA evidence for {identifier}\n\n"
        f"--- process status ---\n{status}\n\n"
        f"--- process report ---\n{report}"
    )


def _error_signals(text):
    """Name observed error families, without claiming their underlying cause."""
    text = text.lower()
    patterns = {
        "ssh_authentication": (
            "authenticationexception",
            "permissiondenied",
            "authentication failed",
            "permission denied for user",
            "permission denied (publickey",
            "no authentication methods available",
            "certificate has expired",
            "certificate invalid: expired",
        ),
        "ssh_connection": (
            "error reading ssh protocol banner",
            "no existing session",
            "connection timed out",
            "connection refused",
            "connection reset",
        ),
        "hostname_resolution": (
            "could not resolve hostname",
            "name or service not known",
            "temporary failure in name resolution",
        ),
        "ssh_host_key": (
            "hostkeynotverifiable",
            "host key verification failed",
            "remote host identification has changed",
        ),
    }
    return [
        name for name, needles in patterns.items() if any(n in text for n in needles)
    ]


def _process_snapshot(identifier, child_limit, log_limit):
    from aiida import orm
    from aiida.common.links import LinkType

    node = orm.load_node(int(identifier) if identifier.isdecimal() else identifier)
    if not isinstance(node, orm.ProcessNode):
        raise ValueError("Select an AiiDA calculation or workflow, not a data node.")
    state = node.process_state
    computer = getattr(node, "computer", None)
    caller = node.caller
    result = {
        "pk": node.pk,
        "uuid": node.uuid,
        "label": node.label,
        "process_label": node.process_label,
        "process_type": node.process_type,
        "state": state.value if state else None,
        "paused": bool(node.paused),
        "process_status": node.process_status,
        "exit_status": node.exit_status,
        "exit_message": node.exit_message,
        "finished_ok": node.is_finished_ok,
        "terminated": node.is_terminated,
        "created_at": node.ctime.isoformat(),
        "modified_at": node.mtime.isoformat(),
        "checkpoint_available": bool(node.checkpoint),
        "caller_uuid": caller.uuid if caller else None,
        "computer": (
            {
                "uuid": computer.uuid,
                "label": computer.label,
                "hostname": computer.hostname,
                "transport_type": computer.transport_type,
                "scheduler_type": computer.scheduler_type,
            }
            if computer
            else None
        ),
    }
    if node.is_excepted and node.exception:
        result["exception_tail"] = node.exception[-1600:]
    if isinstance(node, orm.CalcJobNode):
        calc_state = node.get_state()
        scheduler_state = node.get_scheduler_state()
        checked = node.get_scheduler_lastchecktime()
        result["transport"] = {
            "calculation_state": getattr(calc_state, "value", calc_state),
            "scheduler_job_id": node.get_job_id(),
            "stored_scheduler_state": getattr(
                scheduler_state, "value", scheduler_state
            ),
            "scheduler_last_checked_at": checked.isoformat() if checked else None,
            "scheduler_checked_now": False,
        }
    logs = (
        orm.QueryBuilder()
        .append(
            orm.Log,
            filters={"dbnode_id": node.pk},
            tag="log",
            project=["time", "levelname", "message"],
        )
        .order_by({"log": {"time": "desc"}})
        .limit(log_limit + 1)
        .all()
    )
    result["logs_truncated"] = len(logs) > log_limit
    result["recent_logs"] = []
    signals = set(_error_signals(node.process_status or ""))
    for timestamp, level, message in logs[:log_limit]:
        signals.update(_error_signals(message))
        result["recent_logs"].append(
            {
                "time": timestamp.isoformat(),
                "level": level,
                "message_tail": message[-1600:],
                "truncated": len(message) > 1600,
            }
        )
    result["observed_error_families"] = sorted(signals)

    def children(filters):
        return (
            orm.QueryBuilder()
            .append(
                orm.ProcessNode,
                filters={"uuid": node.uuid},
                tag="parent",
            )
            .append(
                orm.ProcessNode,
                with_incoming="parent",
                tag="child",
                filters=filters,
                edge_filters={
                    "type": {"in": [LinkType.CALL_CALC.value, LinkType.CALL_WORK.value]}
                },
                project="uuid",
            )
            .order_by({"child": {"ctime": "desc"}})
        )

    all_children = children({})
    total = all_children.count()
    ids = []
    active = {"attributes.process_state": {"in": ["created", "waiting", "running"]}}
    abnormal = {"or": [*FAILED_STATES, {"attributes.process_state": "killed"}]}
    priorities = (abnormal, active) if node.is_terminated else (active, abnormal)
    for group in ({"attributes.paused": True}, *priorities, {}):
        if len(ids) >= min(total, child_limit):
            break
        candidates = dict(group, uuid={"!in": ids}) if ids else group
        ids.extend(children(candidates).limit(child_limit - len(ids)).all(flat=True))
    result["child_uuids"] = ids
    result["child_count"] = total
    result["children_truncated"] = total > len(ids)
    return result


def inspect_process(identifier, max_nodes=8, log_limit=3):
    """Bounded, fresh database evidence. No SSH, scheduler query or process action."""
    from datetime import datetime, timezone

    from .operations import profile_name

    identifier = validate_identifier(identifier)
    if not 1 <= max_nodes <= 16 or not 1 <= log_limit <= 8:
        raise ValueError("Use 1–16 processes and 1–8 recent log entries per process.")
    profile = profile_name()
    queue, seen, processes = [identifier], set(), []
    while queue and len(processes) < max_nodes:
        current = queue.pop(0)
        if current in seen:
            continue
        item = _process_snapshot(current, max_nodes, log_limit)
        seen.add(current)
        seen.add(item["uuid"])
        processes.append(item)
        queue.extend(u for u in item["child_uuids"] if u not in seen and u not in queue)
    return {
        "profile": profile,
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "root_uuid": processes[0]["uuid"],
        "processes": processes,
        "pending_process_uuids": queue,
        "truncated": bool(queue) or any(p["children_truncated"] for p in processes),
        "scope": (
            "Fresh AiiDA database snapshot; logs/scheduler states are historical. "
            "No live SSH/scheduler probe, no credentials read, no process changed."
        ),
    }


def check_computer_connection(computer_uuid):
    """Try the existing AiiDA transport once, without running remote commands."""
    import json
    import sys
    import uuid
    from datetime import datetime, timezone

    from .operations import profile_name

    computer_uuid = str(uuid.UUID(computer_uuid))
    observed = datetime.now(timezone.utc).isoformat()
    try:
        completed = subprocess.run(
            [
                sys.executable,
                "-m",
                "aiidalab_ai_assistant.connection_probe",
                profile_name(),
                computer_uuid,
            ],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=45,
        )
        result = json.loads(completed.stdout.strip().splitlines()[-1])
    except subprocess.TimeoutExpired:
        result = {
            "connected": False,
            "error_type": "TimeoutExpired",
            "error": "Configured connection did not open within 45 seconds.",
        }
    except (ValueError, IndexError):
        result = {
            "connected": False,
            "error_type": "ProbeError",
            "error": "The connection probe returned no valid result.",
        }
    result.update(
        computer_uuid=computer_uuid,
        observed_at=observed,
        observed_error_families=_error_signals(
            result.get("error_type", "") + ": " + result.get("error", "")
        ),
        scope="One connection using the current AiiDA user's configured transport. "
        "No remote commands, scheduler queries, file writes or process actions. "
        "Success verifies connection/authentication only, not job readiness.",
    )
    return result
