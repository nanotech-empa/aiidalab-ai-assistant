import copy
import io
import json
import threading
from pathlib import Path

import pytest

from aiidalab_ai_assistant.client import AIServiceError
from aiidalab_ai_assistant.cscs import ENDPOINT, GEMMA, KIMI, CSCSProvider
from aiidalab_ai_assistant.panel import AssistantPanel
from aiidalab_ai_assistant.service import AssistantService
from aiidalab_ai_assistant.sessions import SessionStore
from aiidalab_ai_assistant.tools import ToolRegistry, object_schema


def completion(text="Done", *, calls=None, model=GEMMA, finish=None, usage=True):
    result = {
        "model": model,
        "choices": [
            {
                "finish_reason": finish or ("tool_calls" if calls else "stop"),
                "message": {
                    "role": "assistant",
                    "content": text,
                    "tool_calls": calls or [],
                },
            }
        ],
    }
    if usage:
        result["usage"] = {
            "prompt_tokens": 100,
            "completion_tokens": 30,
            "total_tokens": 130,
            "completion_tokens_details": {"reasoning_tokens": 20},
        }
    return result


def call(name="probe", args="{}", id="c1"):
    return {"id": id, "type": "function", "function": {"name": name, "arguments": args}}


def test_catalog_uses_bearer_auth_and_never_invents_account_models(monkeypatch):
    def urlopen(request, timeout):
        assert request.full_url == ENDPOINT + "/models"
        assert request.get_header("Authorization") == "Bearer synthetic-key"
        assert timeout == 180
        assert request.data is None
        return io.BytesIO(
            json.dumps({"data": [{"id": KIMI}, {"id": "future/model"}]}).encode()
        )

    monkeypatch.setattr("urllib.request.urlopen", urlopen)
    rows = CSCSProvider("synthetic-key").models()
    assert [r["id"] for r in rows] == [KIMI, "future/model"]
    assert rows[0]["default"] and rows[0]["capabilities"]["vision"]
    assert rows[1]["capabilities"]["vision"] is None


@pytest.mark.parametrize(
    "effort,expected", [("default", None), ("enabled", True), ("disabled", False)]
)
def test_native_image_tool_loop_reasoning_and_usage(effort, expected, monkeypatch):
    registry = ToolRegistry()
    ran = []
    registry.add(
        "probe",
        "Read app",
        object_schema(),
        lambda: ran.append(True) or {"ready": True},
    )
    requests = []
    provider = CSCSProvider("synthetic-key")

    def request(path, payload):
        requests.append(copy.deepcopy(payload))
        assert path == "/chat/completions"
        assert payload["model"] == GEMMA
        assert payload["messages"][0] == {
            "role": "system",
            "content": "App state and Git guidance",
        }
        content = payload["messages"][1]["content"]
        assert content[0] == {
            "type": "image_url",
            "image_url": {"url": "data:image/png;base64,test"},
        }
        assert content[1]["text"] == "Inspect this molecule"
        assert payload["tools"][0]["function"]["name"] == "probe"
        assert payload.get("chat_template_kwargs") == (
            None if expected is None else {"enable_thinking": expected}
        )
        if len(requests) == 1:
            reply = completion(None, calls=[call()])
            reply["choices"][0]["message"]["reasoning"] = (
                "private intermediate reasoning"
            )
            return reply
        assert payload["messages"][-2]["reasoning"] == "private intermediate reasoning"
        assert payload["messages"][-1] == {
            "role": "tool",
            "tool_call_id": "c1",
            "content": '{"ready": true}',
        }
        return completion()

    monkeypatch.setattr(provider, "request", request)
    result = provider.answer(
        "App state and Git guidance",
        [
            {
                "role": "user",
                "content": "Inspect this molecule",
                "images": [{"data_url": "data:image/png;base64,test"}],
            }
        ],
        registry,
        GEMMA,
        effort,
    )
    assert ran == [True]
    assert result["usage"] == {
        "input_tokens": 200,
        "output_tokens": 60,
        "total_tokens": 260,
        "requests": 2,
        "reported_requests": 2,
        "complete": True,
    }
    assert "reasoning" not in json.dumps(result)


def test_tool_argument_errors_can_be_corrected_but_actions_still_need_review(
    monkeypatch,
):
    provider = CSCSProvider("synthetic-key")
    registry = ToolRegistry()
    registry.add(
        "submit",
        "Submit",
        object_schema(),
        lambda: pytest.fail("Not approved"),
        action=True,
    )
    requests = []

    def request(path, payload):
        requests.append(copy.deepcopy(payload))
        if len(requests) == 1:
            return completion(None, calls=[call("submit", "bad json")])
        if len(requests) == 2:
            assert "JSON object" in payload["messages"][-1]["content"]
            return completion(None, calls=[call("submit", "{}", "c2")])
        assert "awaiting_confirmation" in payload["messages"][-1]["content"]
        return completion("Ready for review")

    monkeypatch.setattr(provider, "request", request)
    assert (
        provider.answer("Instructions", [], registry, GEMMA)["text"]
        == "Ready for review"
    )
    assert len(registry.pending) == 1


@pytest.mark.parametrize(
    "reply,error",
    [
        (completion(calls=[call()], finish="length"), "did not complete"),
        (completion(calls=[call()], model=KIMI), "different model"),
        ({"choices": []}, "no completion"),
        (completion(None), "no answer text"),
    ],
)
def test_incomplete_or_wrong_model_responses_do_not_execute_tools(
    reply, error, monkeypatch
):
    provider = CSCSProvider("synthetic-key")
    registry = ToolRegistry()
    registry.add(
        "probe", "Read", object_schema(), lambda: pytest.fail("Must not execute")
    )
    monkeypatch.setattr(provider, "request", lambda *a: reply)
    with pytest.raises(AIServiceError, match=error):
        provider.answer("Instructions", [], registry, GEMMA)


def test_chat_only_apertus_keeps_context_and_omits_tools(monkeypatch):
    provider = CSCSProvider("synthetic-key")
    registry = ToolRegistry()
    registry.add("probe", "Read", object_schema(), lambda: pytest.fail("No tools"))
    model = "swiss-ai/Apertus-v1.5-70B-thinking"

    def request(path, payload):
        assert "tools" not in payload and "tool_choice" not in payload
        assert "Current app: ORCA" in payload["messages"][0]["content"]
        assert "No application tools" in payload["messages"][0]["content"]
        return completion("I can explain the supplied state", model=model)

    monkeypatch.setattr(provider, "request", request)
    assert provider.answer("Current app: ORCA", [], registry, model)["text"]


def test_partial_usage_and_cancel_are_not_reported_as_full_success(monkeypatch):
    provider = CSCSProvider("synthetic-key")
    registry = ToolRegistry()
    registry.add("probe", "Read", object_schema(), lambda: {})
    responses = iter([completion(calls=[call()]), completion(usage=False)])
    monkeypatch.setattr(provider, "request", lambda *a: next(responses))
    result = provider.answer("Test", [], registry, GEMMA)
    assert not result["usage"]["complete"] and result["usage"]["total_tokens"] == 130
    cancel = threading.Event()
    cancel.set()
    monkeypatch.setattr(provider, "request", lambda *a: pytest.fail("Cancelled"))
    with pytest.raises(AIServiceError, match="Stopped"):
        provider.answer("Test", [], registry, GEMMA, cancel=cancel)


def test_explicit_site_reference_context_and_usage_survive_reopening(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.delenv("AIIDALAB_ASSISTANT_MEMORY", raising=False)
    monkeypatch.setattr(
        "aiidalab_ai_assistant.service.profile_name", lambda: "test-profile"
    )
    reference = (
        tmp_path / "opt/aiida-aiidalab-dev/aiida-aiidalab-dev/references/test.md"
    )
    reference.parent.mkdir(parents=True)
    monkeypatch.setenv("AIIDALAB_ASSISTANT_MEMORY", str(reference.parent))
    reference.write_text(
        "# Quartzprobe operation\nQuartzprobe follows procedure ALPHA."
    )

    class Adapter:
        app_id = "orca"

        def context(self):
            return {
                "app": "orca",
                "revision": "test-revision",
                "label": "Visible draft",
            }

        def register(self, registry):
            registry.add("orca_probe", "Read the app", object_schema(), self.context)

    store = SessionStore(tmp_path / "history")
    service = AssistantService(adapter=Adapter(), store=store, apps_root=tmp_path)
    provider = CSCSProvider("synthetic-key")
    requests = []

    def request(path, payload):
        requests.append(copy.deepcopy(payload))
        text = payload["messages"][0]["content"]
        assert "Visible draft" in text and "test-revision" in text
        assert ("ALPHA" if len(requests) == 1 else "BETA") in text
        assert any(t["function"]["name"] == "orca_probe" for t in payload["tools"])
        return completion("Guidance received")

    monkeypatch.setattr(provider, "request", request)
    service.answer("Explain quartzprobe", provider, GEMMA)
    reference.write_text("# Quartzprobe operation\nQuartzprobe follows procedure BETA.")
    service.answer("Explain quartzprobe again", provider, GEMMA)
    history = SessionStore(tmp_path / "history").history(service.session_id)
    answers = [e for e in history if e["role"] == "assistant"]
    assert all(a["metadata"]["usage"]["total_tokens"] == 130 for a in answers)
    assert (
        answers[0]["metadata"]["knowledge_sources"]
        != answers[1]["metadata"]["knowledge_sources"]
    )
    assert "synthetic-key" not in json.dumps(history)
    assert "Guidance received" in json.dumps(requests[-1]["messages"])


def test_panel_cscs_setup_model_switch_and_fresh_page_preferences(tmp_path):
    store = SessionStore(tmp_path)
    panel = AssistantPanel(store=store, autoconnect=False)
    panel.provider.value = "cscs"
    assert panel.endpoint.value == ENDPOINT
    assert panel.connection.selected_index == 0
    panel.api_key.value = "synthetic-key"
    assert isinstance(panel._client(), CSCSProvider)
    panel.model.value = GEMMA
    panel.effort.value = "enabled"
    assert "Image input supported" in panel.model_note.value
    panel.model.value = "swiss-ai/Apertus-v1.5-70B-thinking"
    assert panel.effort.value == "default" and "Chat only" in panel.model_note.value
    panel.model.value = GEMMA
    panel.effort.value = "disabled"
    panel.close()
    reopened = AssistantPanel(store=store, autoconnect=False)
    assert reopened.provider.value == "cscs" and reopened.model.value == GEMMA
    assert reopened.effort.value == "disabled" and not reopened.transcript.value
    assert not reopened.api_key.value
    reopened.api_key.value = "synthetic-key"
    reopened.provider.value = "openai"
    assert not reopened.api_key.value
    assert reopened.endpoint.value == "https://api.openai.com/v1"
    reopened.close()


def test_unsupported_vision_or_effort_fails_before_request(monkeypatch):
    provider = CSCSProvider("synthetic-key")
    monkeypatch.setattr(provider, "request", lambda *a: pytest.fail("Unsupported"))
    with pytest.raises(ValueError, match="text only"):
        provider.answer(
            "Test",
            [{"role": "user", "content": "Picture", "images": [{}]}],
            ToolRegistry(),
            "zai-org/GLM-5.2",
        )
    with pytest.raises(ValueError, match="thinking setting"):
        provider.answer("Test", [], ToolRegistry(), GEMMA, "high")


def test_transport_failure_keeps_reported_usage_without_exposing_key(monkeypatch):
    provider = CSCSProvider("synthetic-secret")
    registry = ToolRegistry()
    registry.add("probe", "Read", object_schema(), lambda: {})
    requests = []

    def urlopen(request, timeout):
        import urllib.error

        requests.append(request)
        assert request.full_url == ENDPOINT + "/chat/completions"
        assert request.get_header("Authorization") == "Bearer synthetic-secret"
        if len(requests) == 1:
            return io.BytesIO(json.dumps(completion(calls=[call()])).encode())
        raise urllib.error.HTTPError(
            request.full_url, 429, "Limit", {}, io.BytesIO(b"synthetic-secret")
        )

    monkeypatch.setattr("urllib.request.urlopen", urlopen)
    with pytest.raises(AIServiceError, match="HTTP 429") as caught:
        provider.answer("Test", [], registry, GEMMA)
    assert "synthetic-secret" not in str(caught.value)
    assert caught.value.usage["total_tokens"] == 130
    assert not caught.value.usage["complete"] and caught.value.usage["requests"] == 2


@pytest.mark.parametrize(
    "wire_text", ["list_apps{}<tool_call|>", "<|tool_call>call:list_apps{}<tool_call|>"]
)
def test_leaked_call_is_corrected_without_executing_text(wire_text, monkeypatch):
    provider = CSCSProvider("synthetic-key")
    registry = ToolRegistry()
    ran, requests, stages = [], [], []
    registry.add(
        "list_apps", "List apps", object_schema(), lambda: ran.append(True) or ["ORCA"]
    )

    def request(path, payload):
        requests.append(copy.deepcopy(payload))
        assert payload["model"] == GEMMA
        assert payload["chat_template_kwargs"] == {"enable_thinking": False}
        assert payload["messages"][0]["content"] == "Same shared guidance"
        if len(requests) == 1:
            return completion(wire_text)
        if len(requests) == 2:
            assert not ran
            assert payload["messages"][-2]["content"] == wire_text
            assert (
                "No tool from that reply was executed"
                in payload["messages"][-1]["content"]
            )
            return completion(None, calls=[call("list_apps")])
        assert ran == [True]
        assert payload["messages"][-1]["content"] == '["ORCA"]'
        return completion("ORCA is available.")

    monkeypatch.setattr(provider, "request", request)
    result = provider.answer(
        "Same shared guidance", [], registry, GEMMA, "disabled", stages.append
    )
    assert result["text"] == "ORCA is available."
    assert result["usage"]["total_tokens"] == 390
    assert result["usage"]["requests"] == 3
    assert stages == [
        "Waiting for CSCS (request 1)",
        "Requesting a corrected tool call",
        "Waiting for CSCS (request 2)",
        "list_apps",
        "Waiting for CSCS (request 3)",
    ]


def test_failed_protocol_repair_is_bounded_and_preserves_usage(monkeypatch):
    provider = CSCSProvider("synthetic-key")
    registry = ToolRegistry()
    registry.add(
        "list_apps", "List apps", object_schema(), lambda: pytest.fail("Raw text")
    )
    requests = []

    def request(*args):
        requests.append(True)
        return completion("list_apps{}<tool_call|>")

    monkeypatch.setattr(provider, "request", request)
    with pytest.raises(AIServiceError, match="No tool from that reply ran") as caught:
        provider.answer("Shared instructions", [], registry, GEMMA)
    assert len(requests) == 2
    assert caught.value.usage["total_tokens"] == 260
    assert caught.value.usage["complete"]


def test_corrected_tool_calls_still_require_action_review(monkeypatch):
    provider = CSCSProvider("synthetic-key")
    registry = ToolRegistry()
    registry.add(
        "submit",
        "Submit",
        object_schema(),
        lambda: pytest.fail("Not reviewed"),
        action=True,
    )
    responses = iter(
        [
            completion("submit{}<tool_call|>"),
            completion(None, calls=[call("submit")]),
            completion("The submission is ready for your review."),
        ]
    )
    monkeypatch.setattr(provider, "request", lambda *args: next(responses))
    result = provider.answer("Test", [], registry, GEMMA)
    assert "review" in result["text"]
    assert len(registry.pending) == 1


@pytest.mark.parametrize("finish,model", [("length", GEMMA), ("stop", KIMI)])
def test_invalid_response_cannot_enter_protocol_repair(finish, model, monkeypatch):
    provider = CSCSProvider("synthetic-key")
    registry = ToolRegistry()
    registry.add("probe", "Read", object_schema(), lambda: pytest.fail("Invalid"))
    requests = []

    def request(*args):
        requests.append(True)
        return completion("probe{}<tool_call|>", finish=finish, model=model)

    monkeypatch.setattr(provider, "request", request)
    with pytest.raises(AIServiceError):
        provider.answer("Test", [], registry, GEMMA)
    assert len(requests) == 1


def test_plain_tool_explanation_is_not_executed_or_retried(monkeypatch):
    provider = CSCSProvider("synthetic-key")
    text = "The list_apps tool lists installed applications; I have not called it."
    monkeypatch.setattr(provider, "request", lambda *args: completion(text))
    result = provider.answer("Explain list_apps", [], ToolRegistry(), GEMMA)
    assert result["text"] == text and result["usage"]["requests"] == 1


def test_protocol_repair_cancel_keeps_known_usage(monkeypatch):
    provider = CSCSProvider("synthetic-key")
    registry = ToolRegistry()
    registry.add("probe", "Read", object_schema(), lambda: pytest.fail("Cancelled"))
    cancel = threading.Event()

    def request(*args):
        cancel.set()
        return completion("probe{}<tool_call|>")

    monkeypatch.setattr(provider, "request", request)
    with pytest.raises(AIServiceError, match="Stopped") as caught:
        provider.answer("Test", [], registry, GEMMA, cancel=cancel)
    assert caught.value.usage["requests"] == 1
