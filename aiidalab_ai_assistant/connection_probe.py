"""Bounded child-process entry point for a configured, read-only transport check."""

import json
import sys
import uuid


def probe(profile, computer_uuid):
    from aiida import load_profile, orm

    computer_uuid = str(uuid.UUID(computer_uuid))
    load_profile(profile)
    computer = orm.load_computer(computer_uuid)
    result = {
        "computer_uuid": computer.uuid,
        "computer_label": computer.label,
        "hostname": computer.hostname,
        "transport_type": computer.transport_type,
        "scheduler_type": computer.scheduler_type,
        "connected": False,
        "scheduler_checked": False,
        "file_transfer_checked": False,
    }
    try:
        authinfo = computer.get_authinfo(orm.User.collection.get_default())
        if not authinfo.enabled:
            raise ValueError("This computer is disabled for the current AiiDA user.")
        # Use only the existing configured AiiDA transport. No alternate keys,
        # agent/config changes, remote commands, writes or scheduler queries.
        with authinfo.get_transport() as transport:
            result["connected"] = bool(transport.is_open)
    except Exception as exc:
        result.update(error_type=type(exc).__name__, error=str(exc)[-2000:])
    return result


if __name__ == "__main__":
    try:
        result = probe(*sys.argv[1:])
    except Exception as exc:
        result = {
            "connected": False,
            "error_type": type(exc).__name__,
            "error": str(exc)[-2000:],
        }
    print(json.dumps(result))
