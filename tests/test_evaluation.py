import json
import sqlite3

import pytest

from aiidalab_ai_assistant.evaluation import (
    assess_trace,
    latest_event_id,
    load_cases,
    turn_evidence,
)


def test_repeat_run_ignores_old_answers_and_other_sessions(tmp_path):
    path = tmp_path / "events.sqlite"
    with sqlite3.connect(path) as db:
        db.execute(
            "CREATE TABLE events "
            "(id INTEGER PRIMARY KEY, session, role, content, metadata)"
        )
        db.executemany(
            "INSERT INTO events VALUES (?,?,?,?,?)",
            [
                (1, "old", "user", "Same question", "{}"),
                (2, "old", "assistant", "Old answer", "{}"),
            ],
        )
    boundary = latest_event_id(path)
    assert turn_evidence(path, "Same question", boundary) == (None, [])
    with sqlite3.connect(path) as db:
        db.executemany(
            "INSERT INTO events VALUES (?,?,?,?,?)",
            [
                (3, "other", "user", "Same question", "{}"),
                (4, "mine", "user", "Same question", "{}"),
                (5, "other", "assistant", "Unrelated answer", "{}"),
                (6, "mine", "assistant", "New answer", "{}"),
            ],
        )
    sid, events = turn_evidence(path, "Same question", boundary, "mine")
    assert sid == "mine" and [e["content"] for e in events] == [
        "Same question",
        "New answer",
    ]


def test_trace_does_not_turn_tool_success_into_scientific_acceptance():
    case = {
        "allowed_tools": ["inspect_process"],
        "evidence_tools": ["inspect_process"],
        "rubric": ["Distinguishes convergence from ground-state identity"],
    }
    events = [
        {
            "role": "tool",
            "content": '{"finished_ok": true}',
            "metadata": {"tool": "inspect_process"},
        },
        {
            "role": "tool",
            "content": '{"status":"awaiting_confirmation"}',
            "metadata": {"tool": "control_process"},
        },
    ]
    result = assess_trace(events, case)
    assert result["evidence_tool_observed"]
    assert result["scientific_status"] == "UNREVIEWED"
    assert result["scientific_review"][0]["passed"] is None
    assert "control_process" in result["unexpected_tools"]
    assert "control_process: requested execution" in result["unexpected_tools"]


def test_cases_require_private_bindings_and_manual_rubrics(tmp_path):
    path = tmp_path / "cases.json"
    case = {
        "id": "active-space",
        "route": "/apps/apps/orca/orca.ipynb",
        "questions": ["Inspect ${source_uuid}"],
        "rubric": ["Checks actual orbital identity"],
    }
    path.write_text(json.dumps([case]))
    with pytest.raises(KeyError):
        load_cases(path)
    assert load_cases(path, {"source_uuid": "example"})[0]["questions"] == [
        "Inspect example"
    ]
    path.write_text(json.dumps([case, case]))
    with pytest.raises(ValueError, match="unique"):
        load_cases(path, {"source_uuid": "example"})
