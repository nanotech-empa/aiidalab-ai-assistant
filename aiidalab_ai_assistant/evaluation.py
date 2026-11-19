"""Evidence helpers for opt-in, real-provider chat evaluations (no app actions)."""

import json
import re
import sqlite3
from pathlib import Path
from string import Template


def load_cases(path, bindings=None):
    """Keep private calculation identifiers in a separate, local binding file."""
    cases = json.loads(Path(path).read_text())
    identifiers = set()
    for case in cases:
        identifier = case["id"]
        if not re.fullmatch(r"[a-z0-9-]+", identifier) or identifier in identifiers:
            raise ValueError("Case IDs must be unique lowercase names")
        identifiers.add(identifier)
        if not case["route"].startswith("/apps/") or "?" in case["route"]:
            raise ValueError("Use a canonical app route without query parameters")
        if not case.get("questions") or not case.get("rubric"):
            raise ValueError("Each case needs questions and a scientific rubric")
        case["questions"] = [
            Template(question).substitute(bindings or {})
            for question in case["questions"]
        ]
    return cases


def latest_event_id(database):
    with sqlite3.connect(
        Path(database).resolve().as_uri() + "?mode=ro", uri=True
    ) as db:
        return db.execute("SELECT COALESCE(MAX(id), 0) FROM events").fetchone()[0]


def turn_evidence(database, question, after_id, session=None):
    """Read only this new turn; never confuse a previous run with a fresh answer."""
    with sqlite3.connect(
        Path(database).resolve().as_uri() + "?mode=ro", uri=True
    ) as db:
        sql = "SELECT id, session FROM events WHERE role='user' AND content=? AND id>?"
        parameters = [question, after_id]
        if session:
            sql += " AND session=?"
            parameters.append(session)
        row = db.execute(sql + " ORDER BY id LIMIT 1", parameters).fetchone()
        if not row:
            return None, []
        first_id, session = row
        events = [
            {"role": role, "content": content, "metadata": json.loads(metadata)}
            for role, content, metadata in db.execute(
                "SELECT role,content,metadata FROM events "
                "WHERE session=? AND id>=? ORDER BY id",
                (session, first_id),
            )
        ]
    return session, events


def assess_trace(events, case):
    """Mechanical checks only; scientific conclusions require recorded review."""
    tools, errors, unexpected = [], [], []
    allowed = set(case.get("allowed_tools", []))
    for event in events:
        if event["role"] != "tool":
            continue
        name = event["metadata"].get("tool", "unknown")
        tools.append(name)
        if name not in allowed:
            unexpected.append(name)
        try:
            result = json.loads(event["content"])
        except (TypeError, ValueError):
            continue
        if isinstance(result, dict) and result.get("error"):
            errors.append({"tool": name, "error": result["error"]})
        if isinstance(result, dict) and result.get("status") == "awaiting_confirmation":
            unexpected.append(name + ": requested execution")
    return {
        "tools": tools,
        "tool_errors": errors,
        "unexpected_tools": sorted(set(unexpected)),
        "evidence_tool_observed": bool(
            set(tools) & set(case.get("evidence_tools", []))
        ),
        "scientific_review": [
            {"criterion": item, "passed": None, "evidence": ""}
            for item in case["rubric"]
        ],
        "scientific_status": "UNREVIEWED",
    }
