"""Regression coverage for overlapping device login and chat notifications."""

import io
import json
import queue
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from aiidalab_ai_assistant import codex_client
from aiidalab_ai_assistant.client import AIServiceError
from aiidalab_ai_assistant.codex_client import CodexAppServer, ProviderNotice
from aiidalab_ai_assistant.panel import AssistantPanel
from aiidalab_ai_assistant.service import AssistantService
from aiidalab_ai_assistant.sessions import SessionStore
from aiidalab_ai_assistant.tools import ToolRegistry, object_schema


def test_resolve_user_cli_when_kernel_path_lacks_local_bin(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(codex_client.shutil, "which", lambda _: None)
    local = tmp_path / ".local/bin/codex"
    local.parent.mkdir(parents=True)
    local.touch()
    with pytest.raises(AIServiceError, match="not installed"):
        codex_client.find_codex()
    local.chmod(0o755)
    monkeypatch.setattr(
        codex_client.subprocess,
        "check_output",
        lambda *args, **kwargs: "codex-cli 0.170.0",
    )
    assert codex_client.find_codex() == str(local)
    preferred = tmp_path / "preferred" / "codex"
    preferred.parent.mkdir()
    preferred.touch(mode=0o755)
    monkeypatch.setattr(codex_client.shutil, "which", lambda _: str(preferred))
    assert codex_client.find_codex() == str(preferred)


def test_incomplete_runtime_is_detected_before_app_server_start(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    binary_dir = tmp_path / "bundle/bin"
    binary_dir.mkdir(parents=True)
    cli = binary_dir / "codex"
    cli.touch(mode=0o755)
    link = tmp_path / "codex"
    link.symlink_to(cli)
    monkeypatch.setattr(codex_client.shutil, "which", lambda _: str(link))
    monkeypatch.setattr(
        codex_client.subprocess,
        "check_output",
        lambda *args, **kwargs: "codex-cli 0.171.0-alpha.13.2",
    )
    with pytest.raises(AIServiceError, match="codex-code-mode-host"):
        codex_client.find_codex()
    with pytest.raises(AIServiceError, match="codex-code-mode-host"):
        CodexAppServer(executable=str(link))
    host = binary_dir / "codex-code-mode-host"
    host.touch()
    with pytest.raises(AIServiceError, match="not executable"):
        codex_client.find_codex()
    host.chmod(0o755)
    assert codex_client.find_codex() == str(link)


@pytest.mark.parametrize("arch, alias", [("aarch64", "arm64"), ("x86_64", "x64")])
def test_npm_cli_checks_its_resolved_linux_package(tmp_path, monkeypatch, arch, alias):
    launcher = tmp_path / "codex/bin/codex.js"
    launcher.parent.mkdir(parents=True)
    launcher.touch(mode=0o755)
    package = tmp_path / f"node_modules/@openai/codex-linux-{alias}"
    binary_dir = package / "vendor" / f"{arch}-unknown-linux-musl" / "bin"
    binary_dir.mkdir(parents=True)
    monkeypatch.setattr(codex_client.platform, "system", lambda: "Linux")
    monkeypatch.setattr(codex_client.platform, "machine", lambda: arch)

    def check_output(command, **kwargs):
        if command == [str(launcher), "--version"]:
            return "codex-cli 0.171.0-alpha.13"
        assert command[:2] == ["node", "-p"]
        assert command[-2:] == [
            f"@openai/codex-linux-{alias}/package.json",
            str(launcher.parent),
        ]
        return str(package / "package.json")

    monkeypatch.setattr(codex_client.subprocess, "check_output", check_output)
    with pytest.raises(AIServiceError, match="codex-code-mode-host"):
        codex_client.validate_codex(str(launcher))
    (binary_dir / "codex-code-mode-host").touch(mode=0o755)
    assert codex_client.validate_codex(str(launcher)) == "codex-cli 0.171.0-alpha.13"


@pytest.mark.parametrize(
    "saved,present,expected",
    [
        (None, False, "openai"),
        (None, True, "codex"),
        ("anthropic", True, "anthropic"),
        ("codex", False, "codex"),
        ("cscs", False, "cscs"),
    ],
)
def test_first_run_and_saved_provider(tmp_path, monkeypatch, saved, present, expected):
    def cli():
        if present:
            return "/cli/codex"
        raise AIServiceError("missing")

    monkeypatch.setattr("aiidalab_ai_assistant.panel.find_codex", cli)
    store = SessionStore(tmp_path)
    if saved:
        store.configure(store.active(), provider=saved)
    panel = AssistantPanel(store=store, autoconnect=False)
    try:
        assert panel.provider.value == expected
        if saved is None and not present:
            assert panel.connection.selected_index == 0
            assert panel.api_key.layout.display != "none"
            assert "--with-codex" in panel.connection_note.value
    finally:
        panel.close()


def disconnected_client():
    client = CodexAppServer.__new__(CodexAppServer)
    client._notifications = queue.Queue()
    client._login_notifications = queue.Queue()
    client._closed = threading.Event()
    client._pending = {}
    return client


def test_first_capacity_retry_is_visible_and_clears_when_the_model_responds():
    client = disconnected_client()
    fields = {
        "turn_id": "turn",
        "sampling_error": "Selected model is at capacity.",
        "message": (
            "stream disconnected - retrying sampling request (1/5 in 327.9998s)..."
        ),
    }
    target = "codex_core::responses_retry"
    records = [
        {"target": "unrelated", "fields": fields},
        {"target": target, "fields": {**fields, "turn_id": "old"}},
        {"target": target, "fields": fields},
    ]
    client._process = SimpleNamespace(
        stderr=io.StringIO(
            "unstructured output\n" + "\n".join(json.dumps(row) for row in records)
        )
    )
    client._read_retries()
    # A later protocol notification may repeat the warning without the delay.
    client._route(
        {
            "method": "error",
            "params": {
                "threadId": "thread",
                "turnId": "turn",
                "willRetry": True,
                "error": {
                    "codexErrorInfo": "serverOverloaded",
                    "message": "Reconnecting",
                },
            },
        }
    )
    client._route(
        {
            "method": "item/agentMessage/delta",
            "params": {
                "threadId": "thread",
                "turnId": "turn",
                "delta": "Ready",
            },
        }
    )
    client._route(
        {
            "method": "turn/completed",
            "params": {
                "threadId": "thread",
                "turn": {"id": "turn", "status": "completed"},
            },
        }
    )
    client.request = lambda method, params: (
        {"thread": {"id": "thread"}, "model": "selected-model"}
        if method == "thread/start"
        else {"turn": {"id": "turn"}}
    )
    stages = []
    result = client.answer(
        "", [], ToolRegistry(), "selected-model", progress=stages.append
    )
    assert result["text"] == "Ready"
    notice, resumed = stages
    assert isinstance(notice, ProviderNotice)
    assert "selected-model is at capacity" in notice and "328 seconds" in notice
    assert "Stop" in notice and resumed == "Thinking"


def test_protocol_retry_without_a_delay_does_not_invent_a_cause_or_wait_time():
    notice = ProviderNotice.retry(
        "selected-model", {"error": {"message": "Reconnecting"}}
    )
    assert "retrying the request" in notice and "Stop" in notice
    assert "capacity" not in notice and "seconds" not in notice


def test_login_cannot_consume_tool_calls_or_final_answer():
    client = disconnected_client()
    rpc = queue.Queue()
    client._pending[7] = rpc
    client._route({"id": 7, "result": {"received": True}})
    client._route(
        {
            "id": 7,
            "method": "item/tool/call",
            "params": {"threadId": "thread", "tool": "probe", "arguments": {}},
        }
    )
    client._route(
        {
            "method": "item/completed",
            "params": {
                "threadId": "thread",
                "item": {
                    "type": "agentMessage",
                    "phase": "final_answer",
                    "text": "Probe completed",
                },
            },
        }
    )
    client._route(
        {
            "method": "turn/completed",
            "params": {
                "threadId": "thread",
                "turn": {"id": "turn", "status": "completed"},
            },
        }
    )
    client._route(
        {
            "method": "account/login/completed",
            "params": {"loginId": "login", "success": True},
        }
    )
    client.wait_for_login("login", timeout=0.1)
    assert rpc.get_nowait()["result"] == {"received": True}
    replies, calls = [], []
    client._send = replies.append
    client.request = lambda method, params: (
        {"thread": {"id": "thread"}, "model": params["model"]}
        if method == "thread/start"
        else {"turn": {"id": "turn"}}
    )
    registry = ToolRegistry()
    registry.add(
        "probe", "Probe", object_schema(), lambda: calls.append(1) or {"ok": True}
    )
    answer = client.answer("Test", [], registry, "selected-model", "high")
    assert calls == [1]
    assert replies[0]["id"] == 7 and replies[0]["result"]["success"]
    assert answer == {
        "text": "Probe completed",
        "model": "selected-model",
        "effort": "high",
    }


def test_login_timeout_and_closed_service():
    client = disconnected_client()
    client._route({"method": "account/login/completed", "params": {"loginId": "other"}})
    with pytest.raises(AIServiceError, match="timed out"):
        client.wait_for_login("mine", timeout=0.01)
    client._closed.set()
    with pytest.raises(AIServiceError, match="closed"):
        client.wait_for_login("mine")


def test_native_web_search_is_scoped_and_audited_without_an_import():
    client = disconnected_client()
    requests, audit, progress = [], [], []

    def request(method, params):
        requests.append((method, params))
        if method == "thread/start":
            return {"thread": {"id": "thread"}, "model": params["model"]}
        return {"turn": {"id": "turn"}}

    client.request = request
    client._send = lambda _: pytest.fail("Native web search is not a dynamic app call")
    item = {
        "id": "search1",
        "type": "webSearch",
        "query": "Clar goblet coordinates",
        "action": {"type": "search", "query": "Clar goblet coordinates"},
    }
    # Only this turn's search belongs in its audit/progress.
    for method, thread in [
        ("item/completed", "other-thread"),
        ("item/started", "thread"),
        ("item/completed", "thread"),
    ]:
        client._route({"method": method, "params": {"threadId": thread, "item": item}})
    client._route(
        {
            "method": "item/completed",
            "params": {
                "threadId": "thread",
                "item": {
                    "type": "agentMessage",
                    "phase": "final_answer",
                    "text": "Found a source. No geometry has been imported.",
                },
            },
        }
    )
    client._route(
        {
            "method": "turn/completed",
            "params": {
                "threadId": "thread",
                "turn": {"id": "turn", "status": "completed"},
            },
        }
    )
    registry = ToolRegistry(lambda *args: audit.append(args))
    result = client.answer(
        "App instructions", [], registry, "selected-model", progress=progress.append
    )
    options = requests[0][1]
    assert options["config"]["web_search"] == "live"
    assert options["config"]["features.multi_agent"] is False
    assert options["environments"] == []
    assert options["sandbox"] == "read-only"
    assert options["approvalPolicy"] == "never"
    assert options["allowProviderModelFallback"] is False
    assert len(audit) == 1 and audit[0][0] == "web_search"
    assert audit[0][1]["query"] == "Clar goblet coordinates"
    assert audit[0][2]["status"] == "completed"
    assert progress == ["Searching the web"]
    assert "No geometry has been imported" in result["text"]


def test_existing_login_is_reused_and_api_fields_are_hidden(tmp_path, monkeypatch):
    store = SessionStore(tmp_path)
    store.configure(store.active(), provider="codex")
    panel = AssistantPanel(store=store, autoconnect=False)
    client = disconnected_client()
    client.account = lambda: {"type": "chatgpt"}
    client.models = lambda: [{"id": "chosen-model", "efforts": ["high"]}]
    client.start_device_login = lambda: pytest.fail("Already signed in")
    client.close = lambda: None
    panel._codex = client
    monkeypatch.setattr(panel, "_background", lambda callback: callback())
    panel._start_login()
    assert panel.account_status.value == "Signed in"
    assert panel.sign_in.disabled and panel.sign_in.description == "ChatGPT connected"
    assert panel.endpoint.layout.display == panel.api_key.layout.display == "none"
    assert not panel.send.disabled and not panel._busy
    panel.provider.value = "openai"
    assert panel.api_key.layout.display == ""
    panel.close()


def test_signin_blocks_send_until_completion(tmp_path, monkeypatch):
    panel = AssistantPanel(store=SessionStore(tmp_path), autoconnect=False)
    queued = []
    monkeypatch.setattr(panel, "_background", queued.append)
    panel._start_login()
    panel.question.value = "Test question"
    panel._send_question(None)
    panel._start_login()
    assert len(queued) == 1
    assert panel.send.disabled and panel.sign_in.disabled
    assert panel.question.value == "Test question"
    assert not panel.store.history(panel.service.session_id)
    panel.close()


def test_signed_out_codex_keeps_the_draft_and_prompts_for_login(tmp_path, monkeypatch):
    panel = AssistantPanel(store=SessionStore(tmp_path), autoconnect=False)
    panel.provider.value = "codex"
    client = disconnected_client()
    client.account = lambda: {}
    client.close = lambda: None
    panel._codex = client
    panel._connected = True  # The session can expire after displaying Signed in.
    panel.connection.selected_index = None
    panel.model.options = ["chosen-model"]
    panel.model.value = "chosen-model"
    panel.question.value = "Keep this question"
    attachment = {"name": "fixture.png"}
    panel.image_drop.images.append(attachment)
    monkeypatch.setattr(
        panel, "_background", lambda callback: pytest.fail("Send started a turn")
    )

    panel._send_question(None)

    assert panel.connection.selected_index == 0
    assert not panel.sign_in.disabled
    assert "Sign in with ChatGPT" in panel.status.value
    assert panel.question.value == "Keep this question"
    assert panel.image_drop.images == [attachment]
    assert not panel.store.history(panel.service.session_id)
    panel.close()


@pytest.mark.parametrize("provider_name", ["codex", "openai", "anthropic", "cscs"])
def test_ready_provider_still_queues_send(provider_name, tmp_path, monkeypatch):
    panel = AssistantPanel(store=SessionStore(tmp_path), autoconnect=False)
    panel.provider.value = provider_name
    if provider_name == "codex":
        client = disconnected_client()
        client.account = lambda: {"type": "chatgpt"}
        client.close = lambda: None
        panel._codex = client
    else:
        monkeypatch.setattr(panel, "_client", object)
    panel.model.options = ["chosen-model"]
    panel.model.value = "chosen-model"
    panel.question.value = "Send this question"
    queued = []
    monkeypatch.setattr(panel, "_background", queued.append)

    panel._send_question(None)

    assert len(queued) == 1
    assert panel.question.value == ""
    panel.close()


def test_user_and_tool_evidence_are_visible_before_provider_finishes(
    tmp_path, monkeypatch
):
    monkeypatch.setattr("aiidalab_ai_assistant.service.profile_name", lambda: "test")
    monkeypatch.setattr("aiidalab_ai_assistant.service.retrieve", lambda text: "")
    service = AssistantService(store=SessionStore(tmp_path), apps_root=tmp_path)
    service.registry.add("probe", "Probe", object_schema(), lambda: {"running": 0})
    seen = []

    def progress(stage):
        seen.append(
            [event["role"] for event in service.store.history(service.session_id)]
        )

    class Provider:
        def answer(
            self, instructions, messages, registry, model, effort, progress, cancel
        ):
            assert seen == [["user"]]
            registry.call("probe", {})
            assert seen[-1] == ["user", "tool"]
            return {"text": "Done", "model": model, "effort": effort}

    service.answer("Status?", Provider(), "chosen", "high", progress)
    assert service.store.history(service.session_id)[-1]["role"] == "assistant"
