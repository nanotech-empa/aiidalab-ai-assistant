import json
from types import SimpleNamespace

import pytest

from aiidalab_ai_assistant.operations import discover_apps, register_common, run_verdi
from aiidalab_ai_assistant.panel import AssistantPanel, render_text
from aiidalab_ai_assistant.providers import APIProvider, check_endpoint
from aiidalab_ai_assistant.sessions import SessionStore
from aiidalab_ai_assistant.tools import ToolRegistry, object_schema


def test_conversation_survives_new_kernel_and_settings_are_private(tmp_path):
    a = SessionStore(tmp_path)
    sid = a.create()
    a.configure(sid, provider="codex", model="chosen-model", effort="high")
    a.append(sid, "user", "Find CoPc")
    b = SessionStore(tmp_path)
    assert b.active() == sid
    assert b.history(sid)[0]["content"] == "Find CoPc"
    assert b.settings(sid)["effort"] == "high"
    assert a.path.stat().st_mode & 0o777 == 0o600
    with pytest.raises(ValueError):
        b.configure(sid, api_key="must-not-persist")
    with a.turn(sid), pytest.raises(RuntimeError):
        with b.turn(sid):
            pass
    with b.turn(sid):
        pass


def test_action_review_consumed_once_and_schema_enforced():
    calls = []
    r = ToolRegistry()
    r.add(
        "submit",
        "Submit",
        object_schema({"count": {"type": "integer"}}, ["count"]),
        lambda count: calls.append(count) or {"submitted": count},
        action=True,
    )
    assert "error" in r.call("submit", {"count": "two"})
    assert not calls
    result = r.call("submit", {"count": 2})
    assert result["status"] == "awaiting_confirmation" and not calls
    assert r.approve(result["action_id"]) == {"submitted": 2}
    with pytest.raises(KeyError):
        r.approve(result["action_id"])
    assert calls == [2]


def test_invalid_diagnostic_limit_is_concise_and_does_not_execute():
    registry = ToolRegistry()
    registry.add(
        "inspect",
        "Inspect",
        object_schema({"max_nodes": {"type": "integer", "maximum": 16}}),
        lambda **kwargs: pytest.fail("Invalid tool arguments must not execute"),
    )
    result = registry.call("inspect", {"max_nodes": 30})
    assert result["error"] == "inspect: max_nodes: 30 is greater than the maximum of 16"
    assert result["error_type"] == "ValidationError"
    assert not registry.pending


@pytest.mark.parametrize(
    "args",
    [
        ["run", "script.py"],
        ["shell"],
        ["process", "kill", "1"],
        ["node", "delete", "1"],
        ["calcjob", "gotocomputer", "1"],
        ["node", "show", "1", "--profile=other"],
    ],
)
def test_verdi_cannot_bypass_action_boundary(args, monkeypatch):
    monkeypatch.setattr(
        "subprocess.run", lambda *a, **k: pytest.fail("Unexpected execution")
    )
    with pytest.raises(ValueError):
        run_verdi(args)


def test_verdi_is_argv_not_shell_and_retains_exit_status(monkeypatch):
    monkeypatch.setattr("aiidalab_ai_assistant.operations.profile_name", lambda: "test")

    def run(args, **kwargs):
        assert args == ["verdi", "-p", "test", "process", "report", "123"]
        assert kwargs.get("shell", False) is False
        return SimpleNamespace(returncode=1, stdout="", stderr="Process missing")

    monkeypatch.setattr("subprocess.run", run)
    assert run_verdi(["process", "report", "123"])["returncode"] == 1


@pytest.mark.parametrize(
    "url",
    ["http://localhost.attacker/v1", "https://name:secret@host/v1", "file:///tmp/x"],
)
def test_provider_endpoints(url):
    with pytest.raises(ValueError):
        check_endpoint(url)


@pytest.mark.parametrize("kind", ["openai", "anthropic"])
def test_provider_tool_loop_and_exact_model_effort(kind, monkeypatch):
    provider = APIProvider(kind, "secret", "https://example.org/v1")
    registry = ToolRegistry()
    registry.add("lookup", "Look up", object_schema(), lambda: {"state": "paused"})
    requests = []

    def request(path, body):
        requests.append(json.loads(json.dumps(body)))
        assert body["model"] == "selected-model"
        if len(requests) == 1:
            if kind == "openai":
                return {
                    "output": [
                        {
                            "type": "function_call",
                            "name": "lookup",
                            "arguments": "{}",
                            "call_id": "c",
                        }
                    ]
                }
            return {
                "content": [
                    {"type": "thinking", "thinking": "private", "signature": "signed"},
                    {"type": "tool_use", "name": "lookup", "input": {}, "id": "c"},
                ]
            }
        if kind == "openai":
            assert "paused" in body["input"][-1]["output"]
            assert body["reasoning"] == {"effort": "high"}
            return {"model": "selected-model", "output_text": "Paused"}
        assert body["messages"][-2]["content"][0]["signature"] == "signed"
        assert "paused" in body["messages"][-1]["content"][0]["content"]
        assert body["output_config"] == {"effort": "high"}
        return {
            "model": "selected-model",
            "content": [{"type": "text", "text": "Paused"}],
            "stop_reason": "end_turn",
        }

    monkeypatch.setattr(provider, "request", request)
    result = provider.answer(
        "instruction",
        [{"role": "user", "content": "Status?"}],
        registry,
        "selected-model",
        "high",
    )
    assert result == {"text": "Paused", "model": "selected-model", "effort": "high"}


def test_panel_model_capabilities_and_explicit_continue(tmp_path):
    store = SessionStore(tmp_path)
    first = store.create("First")
    store.create("Second")
    panel = AssistantPanel(store=store, session_id=first, autoconnect=False)
    assert panel.service.session_id != first
    panel.refresh.click()
    panel._catalog = [
        {"id": "model-a", "efforts": ["low", "high"]},
        {"id": "model-b", "efforts": ["low", "max"]},
    ]
    panel.model.value = "model-a"
    panel.effort.value = "high"
    assert store.settings(first)["effort"] == "high"
    panel._refresh_sessions()
    assert panel.service.session_id == first
    panel.model.value = "model-b"
    assert panel.effort.value == "default"
    assert "max" in dict(panel.effort.options).values()
    panel.effort.value = "max"
    panel.close()
    next_panel = AssistantPanel(store=store, session_id=first, autoconnect=False)
    assert next_panel.service.session_id != first
    assert next_panel.model.value == "model-b" and next_panel.effort.value == "max"
    next_panel._new_chat()
    assert next_panel.service.session_id != first
    assert next_panel.model.value == "model-b" and next_panel.effort.value == "max"
    next_panel.close()


@pytest.mark.parametrize("embedded", [True, False])
def test_app_handoff_is_persistent_and_link_is_relative(tmp_path, embedded):
    apps = tmp_path / "apps"
    (apps / "orca").mkdir(parents=True)
    (apps / "orca/orca.ipynb").touch()
    (apps / "orca/assistant.json").write_text(
        json.dumps(
            {
                "notebook": "orca.ipynb",
                "capabilities": ["IR"],
                "assistant": {"embedded": embedded},
            }
        )
    )
    assert discover_apps(apps)[0]["capabilities"] == ["IR"]
    store = SessionStore(tmp_path / "state")
    sid = store.active()
    r = ToolRegistry()
    register_common(r, store, sid, apps_root=apps)
    result = r.call("open_app", {"app_id": "orca", "process_uuid": sid})
    assert result["url"] == f"../orca/orca.ipynb?assistant_session={sid}"
    if embedded:
        assert "Continue in the destination chat" in result["message"]
    else:
        assert "return to this chat" in result["message"]
        assert "Continue in the destination chat" not in result["message"]
    assert (
        SessionStore(tmp_path / "state").settings(sid)["selection"]["process_uuid"]
        == sid
    )


def test_open_declared_workflow_without_a_source(tmp_path):
    app = tmp_path / "surfaces"
    app.mkdir()
    (app / "submit_neb.ipynb").touch()
    (app / "assistant.json").write_text(
        json.dumps(
            {
                "notebook": "submit_geometry_optimization.ipynb",
                "workflow_pages": {"neb": {"notebook": "submit_neb.ipynb"}},
            }
        )
    )
    store = SessionStore(tmp_path / "chat")
    sid = store.active()
    registry = ToolRegistry()
    register_common(registry, store, sid, apps_root=tmp_path)
    result = registry.call("open_app", {"app_id": "surfaces", "workflow": "neb"})
    assert result["url"] == f"../surfaces/submit_neb.ipynb?assistant_session={sid}"
    invalid = registry.call("open_app", {"app_id": "surfaces", "workflow": "unknown"})
    assert "error" in invalid


def test_chat_html_cannot_execute_report_content():
    text = render_text(
        "<script>alert(1)</script> [click](javascript:alert) [ORCA](../orca/orca.ipynb)"
    )
    assert "<script>" not in text and 'href="javascript:' not in text
    assert 'href="../orca/orca.ipynb"' in text


def test_switching_provider_session_clears_ephemeral_credentials(tmp_path):
    store = SessionStore(tmp_path)
    first = store.create()
    store.configure(first, provider="openai", endpoint="https://api.openai.com/v1")
    second = store.create()
    store.configure(
        second, provider="anthropic", endpoint="https://api.anthropic.com/v1"
    )
    panel = AssistantPanel(store=store, session_id=first, autoconnect=False)
    panel.refresh.click()
    panel.api_key.value = "test-key"
    panel._select(second)
    assert panel.provider.value == "anthropic"
    assert panel.api_key.value == ""
    panel.close()


def test_handoff_does_not_open_process_in_another_profile(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "aiidalab_ai_assistant.operations.profile_name", lambda: "current"
    )
    store = SessionStore(tmp_path)
    sid = store.create()
    store.configure(
        sid, profile="other", selection={"app": "orca", "process_uuid": sid}
    )
    adapter = SimpleNamespace(
        app_id="orca",
        register=lambda registry: None,
        select_process=lambda uuid: pytest.fail(
            "Must not open a different profile's selection"
        ),
    )
    panel = AssistantPanel(
        adapter=adapter, store=store, session_id=sid, autoconnect=False
    )
    assert not panel.status.value
    panel.refresh.click()
    assert "another AiiDA profile" in panel.status.value
    panel.close()


def test_completion_guidance_uses_allowed_dict_read_and_keeps_verdi_guard(
    tmp_path, monkeypatch
):
    from aiidalab_ai_assistant.prompts import SYSTEM_PROMPT

    calls = []

    def run(argv):
        calls.append(argv)
        return {"returncode": 0, "output": "stored Dict attributes"}

    monkeypatch.setattr("aiidalab_ai_assistant.operations._run_verdi", run)
    store = SessionStore(tmp_path / "chat")
    registry = ToolRegistry()
    register_common(registry, store, store.create(), apps_root=tmp_path)
    assert "start with inspect_process" in SYSTEM_PROMPT
    assert '["node", "attributes", "<PK or UUID>"]' in SYSTEM_PROMPT
    assert "8 MiB" in registry.tools["inspect_result_array"].description
    assert "form setup" in registry.tools["inspect_result_array"].description

    rejected = registry.call("run_verdi", {"arguments": ["data", "dict", "show", "42"]})
    assert "not an inspection command" in rejected["error"]
    assert calls == []
    allowed = registry.call("run_verdi", {"arguments": ["node", "attributes", "42"]})
    assert allowed["returncode"] == 0
    assert calls == [["node", "attributes", "42"]]
