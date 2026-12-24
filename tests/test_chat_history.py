import json
from html.parser import HTMLParser
from types import SimpleNamespace

import ipywidgets as ipw
import pytest

from aiidalab_ai_assistant.panel import AssistantPanel
from aiidalab_ai_assistant.service import AssistantService
from aiidalab_ai_assistant.sessions import SessionStore
from aiidalab_ai_assistant.tools import object_schema


def saved_chat(store, title="Saved question"):
    sid = store.create()
    store.configure(sid, provider="codex", model="chosen", effort="high")
    store.append(sid, "user", title)
    store.append(sid, "tool", "Private tool evidence", tool="lookup")
    store.append(sid, "assistant", "Saved answer")
    return sid


def confirm_delete(panel, all_chats=False):
    (panel.delete_all if all_chats else panel.delete_this).click()
    panel.delete_confirmation.children[1].children[0].click()


def text_outside_details(markup):
    class TranscriptText(HTMLParser):
        def __init__(self):
            super().__init__()
            self.depth = 0
            self.text = []

        def handle_starttag(self, tag, attrs):
            if tag == "details":
                assert "open" not in dict(attrs)
                self.depth += 1

        def handle_endtag(self, tag):
            if tag == "details":
                self.depth -= 1

        def handle_data(self, data):
            if not self.depth:
                self.text.append(data)

    parser = TranscriptText()
    parser.feed(markup)
    return "".join(parser.text)


@pytest.mark.parametrize("finished", [False, True])
def test_intermediate_tool_errors_are_folded_during_work_and_after_reload(
    tmp_path, finished
):
    store = SessionStore(tmp_path)
    sid = store.create()
    store.append(sid, "user", "Check the NEB continuations")
    error = "This command is not an inspection command."
    commands = [
        ["node", "description", "--help"],
        ["node", "label", "--help"],
        ["node", "graph", "generate", "--help"],
        ["node", "list", "--help"],
    ]
    for command in commands:
        store.append(
            sid,
            "tool",
            json.dumps({"error": error, "error_type": "ValueError"}),
            tool="run_verdi",
            arguments={"arguments": command},
        )
    store.append(
        sid,
        "tool",
        '{"returncode": 0, "output": "Verified restart inputs"}',
        tool="run_verdi",
        arguments={"arguments": ["process", "show", "123"]},
    )
    answer = "There are two separate continuations of the same NEB."
    if finished:
        store.append(sid, "assistant", answer)
    original_history = store.history(sid, limit=-1)

    for _ in range(2):
        panel = AssistantPanel(store=store, session_id=sid, autoconnect=False)
        panel.refresh.click()
        markup = panel.transcript.value
        visible = text_outside_details(markup)
        assert "Action failed" not in visible and error not in visible
        assert (answer in visible) == finished
        assert markup.count('class="assistant-tool-diagnostics"') == 1
        assert markup.count(error) == len(commands)
        assert "description" in markup and "generate" in markup
        panel.verbose.value = True
        assert error in panel.transcript.value
        assert 'class="assistant-tool-diagnostics"' not in panel.transcript.value
        panel.close()
    assert store.history(sid, limit=-1) == original_history


def test_conversation_and_confirmed_action_failures_remain_visible(tmp_path):
    store = SessionStore(tmp_path)
    panel = AssistantPanel(store=store, autoconnect=False)
    sid = panel.service.session_id
    store.append(sid, "user", "Resume the process")
    store.append(
        sid,
        "tool",
        '{"error": "Intermediate lookup failed"}',
        tool="run_verdi",
        arguments={"arguments": ["process", "show", "123"]},
    )
    store.append(
        sid,
        "tool",
        json.dumps(
            {
                "confirmed_action_id": "approved-action",
                "result": {"returncode": 1, "output": "The daemon is unavailable"},
            }
        ),
        tool="control_process",
        arguments={"identifier": "process-uuid", "action": "play"},
    )
    store.append(sid, "error", "The provider connection was interrupted")
    panel._render()
    visible = text_outside_details(panel.transcript.value)
    assert "Intermediate lookup failed" not in visible
    assert "Action failed" in visible and "The daemon is unavailable" in visible
    assert "The provider connection was interrupted" in visible
    assert panel.transcript.value.index('class="assistant-tool-diagnostics"') < (
        panel.transcript.value.index('class="assistant-action-result"')
    )
    panel.close()


def test_tool_diagnostics_are_escaped_and_separate_between_turns(tmp_path):
    store = SessionStore(tmp_path)
    panel = AssistantPanel(store=store, autoconnect=False)
    sid = panel.service.session_id
    for number in (1, 2):
        store.append(sid, "user", f"Question {number}")
        store.append(
            sid,
            "tool",
            json.dumps({"error": f"<script>failure {number}</script>"}),
            tool="<unsafe-tool>",
            arguments={"query": "<img src=x onerror=alert(1)>"},
        )
        store.append(sid, "assistant", f"Answer {number}")
    panel._render()
    markup = panel.transcript.value
    assert markup.count('class="assistant-tool-diagnostics"') == 2
    assert "<script>" not in markup and "<unsafe-tool>" not in markup
    assert "<img src=x" not in markup
    assert "&lt;script&gt;failure 1&lt;/script&gt;" in markup
    assert "failure" not in text_outside_details(markup)
    assert markup.index("failure 1") < markup.index("Answer 1")
    assert markup.index("Answer 1") < markup.index("failure 2")
    assert markup.index("failure 2") < markup.index("Answer 2")
    panel.close()


def test_completed_action_replaces_confirmation_and_survives_reload(
    tmp_path, monkeypatch
):
    store = SessionStore(tmp_path)
    panel = AssistantPanel(store=store, autoconnect=False)
    sid = panel.service.session_id
    calls = []
    tool = panel.service.registry.tools["control_process"]
    tool.describe = lambda **_: {"pk": 123, "label": "Test"}
    tool.handler = lambda **kw: calls.append(kw) or {
        "pk": 123,
        "returncode": 0,
        "process_state": "killed",
    }
    args = {"identifier": "3ec477ca-f579-455e-8af8-d721e1acc78a", "action": "kill"}
    panel.service.registry.call("control_process", args)
    store.append(sid, "assistant", "Please confirm the stop request.")
    panel._show_actions()
    monkeypatch.setattr(panel, "_background", lambda callback: callback())
    button = panel.actions.children[-1]
    assert button.description == "Stop process 123"
    button.click()
    button.click()
    assert calls == [args] and not panel.actions.children
    assert "Process 123 stopped" in panel.transcript.value
    restored = AssistantPanel(store=store, session_id=sid, autoconnect=False)
    restored.refresh.click()
    assert "Original confirmation request</summary>" in restored.transcript.value
    assert "Process 123 stopped" in restored.transcript.value
    assert not restored.actions.children
    restored.close()
    panel.close()


def test_corrected_form_request_keeps_only_unresolved_errors_visible(tmp_path):
    import json

    store = SessionStore(tmp_path)
    panel = AssistantPanel(store=store, autoconnect=False)
    sid = panel.service.session_id
    missing = "'expected_revision' is a required property"
    for identifier in ("first", "second"):
        store.append(
            sid,
            "tool",
            json.dumps(
                {
                    "error": f"{identifier}: {missing}",
                    "error_type": "ValidationError",
                }
            ),
            tool="app_load_structure",
            arguments={"identifier": identifier},
        )
    store.append(
        sid,
        "tool",
        '{"status":"structure_loaded"}',
        tool="app_load_structure",
        arguments={"identifier": "second", "expected_revision": "rev"},
    )
    panel._render()
    assert (
        "first:" in panel.transcript.value and "second:" not in panel.transcript.value
    )
    panel.verbose.value = True
    panel._render()
    assert "second:" in panel.transcript.value
    panel.close()


def test_reload_starts_empty_and_continue_uses_selected_chat(tmp_path, monkeypatch):
    store = SessionStore(tmp_path)
    saved = saved_chat(store)
    store.configure(saved, selection={"app": "orca"}, profile="old-profile")
    monkeypatch.setattr(
        "IPython.get_ipython",
        lambda: SimpleNamespace(
            user_ns={"jupyter_notebook_url": f"/app.ipynb?assistant_session={saved}"}
        ),
    )
    panel = AssistantPanel(store=store, autoconnect=False)
    assert panel.service.session_id != saved
    assert panel.sessions.value == saved
    assert panel.transcript.value == ""
    assert panel.model.value == "chosen" and panel.effort.value == "high"
    assert "selection" not in store.settings(panel.service.session_id)
    assert "profile" not in store.settings(panel.service.session_id)
    # A different tab changing the global selection must not redirect Continue.
    other = saved_chat(store, "Another question")
    store.select(other)
    monkeypatch.setattr(
        "aiidalab_ai_assistant.operations.profile_name", lambda: "old-profile"
    )
    panel.refresh.click()
    assert panel.service.session_id == saved
    assert "Saved question" in panel.transcript.value
    panel.sessions.value = other
    assert panel.service.session_id == saved
    panel.refresh.click()
    assert panel.service.session_id == other
    panel.close()
    reloaded = AssistantPanel(store=store, autoconnect=False)
    assert reloaded.transcript.value == ""
    assert reloaded.service.session_id not in (saved, other)
    reloaded.close()


def test_delete_selected_chat_cancel_and_reset(tmp_path):
    store = SessionStore(tmp_path)
    deleted = saved_chat(store)
    kept = saved_chat(store, "Keep this")
    panel = AssistantPanel(store=store, session_id=deleted, autoconnect=False)
    panel.refresh.click()
    panel.delete_this.click()
    panel.delete_confirmation.children[1].children[1].click()  # Cancel
    assert store.history(deleted)
    panel.question.value = "Unsent question"
    panel.correction_output.children = [ipw.HTML("Old correction")]
    panel.actions.children = [ipw.Button(description="Old pending action")]
    confirm_delete(panel)
    assert deleted not in dict(store.list())
    assert store.history(deleted) == []
    assert store.history(kept)
    assert panel.transcript.value == panel.question.value == ""
    assert not panel.actions.children and not panel.correction_output.children
    assert panel.service.session_id not in (deleted, kept)
    panel.close()


def test_delete_all_preserves_preferences_and_other_files(tmp_path):
    store = SessionStore(tmp_path)
    saved_chat(store)
    saved_chat(store, "Second question")
    untouched = tmp_path / "other-app-data"
    untouched.write_text("keep")
    panel = AssistantPanel(store=store, autoconnect=False)
    panel.api_key.value = "in-memory-only"
    confirm_delete(panel, all_chats=True)
    assert store.list() == [(panel.service.session_id, "New conversation")]
    with store.connect() as db:
        assert db.execute("SELECT count(*) FROM events").fetchone()[0] == 0
    assert untouched.read_text() == "keep"
    assert panel.api_key.value == "in-memory-only"
    assert panel.transcript.value == ""
    panel.close()
    reloaded = AssistantPanel(store=SessionStore(tmp_path), autoconnect=False)
    assert reloaded.model.value == "chosen" and reloaded.effort.value == "high"
    assert reloaded.api_key.value == ""
    assert len(reloaded.sessions.options) == 1  # No list of empty page-load chats.
    reloaded.close()


def test_delete_busy_chats_is_atomic_and_does_not_restore_deleted_data(tmp_path):
    store, other = SessionStore(tmp_path), SessionStore(tmp_path)
    first, second = saved_chat(store), saved_chat(store, "Second")
    with store.turn(first):
        with pytest.raises(RuntimeError):
            other.delete(first)
        with pytest.raises(RuntimeError):
            other.delete_all()
        assert store.history(second)
    # Legacy notebook kernels may hold only the original per-conversation lock.
    with store._turn_lock(first), pytest.raises(RuntimeError):
        other.delete_all()
    assert len(store.list()) == 2
    other.delete_all()
    for sid in (first, second):
        with pytest.raises(ValueError):
            store.append(sid, "assistant", "late response")
        with pytest.raises(ValueError):
            store.configure(sid, model="stale")
    assert store.list() == []
    with store.connect() as db:
        assert db.execute("SELECT count(*) FROM events").fetchone()[0] == 0


def test_deleted_chat_cannot_execute_an_old_pending_action(tmp_path):
    store = SessionStore(tmp_path)
    service = AssistantService(store=store, apps_root=tmp_path)
    calls = []
    service.registry.add(
        "submit", "Submit", object_schema(), lambda: calls.append(True), action=True
    )
    token = service.registry.call("submit", {})["action_id"]
    store.delete(service.session_id)
    with pytest.raises(ValueError):
        service.approve(token)
    assert calls == []


def test_stale_panel_recovers_without_sending_or_losing_question(tmp_path):
    store = SessionStore(tmp_path)
    panel = AssistantPanel(store=store, autoconnect=False)
    deleted = panel.service.session_id
    SessionStore(tmp_path).delete_all()
    panel.question.value = "My next question"
    panel._send_question(None)
    assert panel.question.value == "My next question"
    assert panel.transcript.value == ""
    assert panel.service.session_id != deleted
    assert "Press Send again" in panel.status.value
    assert store.history(panel.service.session_id) == []
    panel.close()


def test_preferences_migrate_from_old_database_without_conversation_context(tmp_path):
    store = SessionStore(tmp_path)
    old = saved_chat(store)
    store.configure(old, selection={"app": "orca"}, profile="private-profile")
    with store.connect() as db:
        db.execute("DELETE FROM state WHERE key='preferences'")
    new = SessionStore(tmp_path).create()
    assert store.settings(new) == {
        "provider": "codex",
        "model": "chosen",
        "effort": "high",
    }


def test_tool_heavy_conversation_retains_messages_and_limits_model_evidence(tmp_path):
    store = SessionStore(tmp_path)
    panel = AssistantPanel(store=store, autoconnect=False)
    sid = panel.service.session_id
    other = store.create()
    store.append(other, "user", "Another researcher's question")
    store.append(sid, "user", "Which project?")
    store.append(sid, "assistant", "The selected project is ALPHA.")
    for index in range(55):
        store.append(sid, "tool", str(index), tool="lookup", arguments={})
    store.append(sid, "user", "Which experiments are there?")

    messages = store.history(sid, 50, keep_messages=True)
    assert [e["content"] for e in messages if e["role"] != "tool"] == [
        "Which project?",
        "The selected project is ALPHA.",
        "Which experiments are there?",
    ]
    assert [e["content"] for e in messages if e["role"] == "tool"] == [
        str(index) for index in range(6, 55)
    ]
    panel._render()
    assert (
        panel.transcript.value.count('class="assistant-message assistant-message-user"')
        == 2
    )
    assert '<div class="assistant-speaker">You</div>' in panel.transcript.value
    assert '<div class="assistant-speaker">Assistant</div>' in panel.transcript.value
    assert "Which project?" in panel.transcript.value
    assert "Another researcher" not in panel.transcript.value
    panel.close()
