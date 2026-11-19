import ipywidgets as ipw
import pytest

from aiidalab_ai_assistant.forms import FormAdapter
from aiidalab_ai_assistant.tools import ToolRegistry


def test_draft_edits_reject_stale_or_invalid_fields_before_changing_widgets():
    count = ipw.BoundedIntText(value=4, min=1, max=10)
    label = ipw.Text(value="initial")
    adapter = FormAdapter("test", lambda: {"count": count, "label": label})
    revision = adapter.context()["revision"]
    with pytest.raises(ValueError, match="limits"):
        adapter.update(revision, {"label": "changed", "count": 99})
    assert label.value == "initial" and count.value == 4
    count.value = 5
    with pytest.raises(ValueError, match="changed"):
        adapter.update(revision, {"label": "stale"})
    result = adapter.update(adapter.context()["revision"], {"count": 6})
    assert result["status"] == "draft_updated" and count.value == 6
    label.disabled = True
    with pytest.raises(ValueError, match="disabled"):
        adapter.update(adapter.context()["revision"], {"label": "no"})


def test_execution_requires_review_user_action_and_unchanged_state():
    value = ipw.IntText(value=1)
    executed = []
    adapter = FormAdapter(
        "test",
        lambda: {"value": value},
        actions={"solve": lambda: executed.append(value.value)},
    )
    registry = ToolRegistry()
    adapter.register(registry)
    args = {"action": "solve", "expected_revision": adapter.context()["revision"]}
    adapter.review(**args)
    pending = registry.call("app_execute_action", args)
    assert pending["status"] == "awaiting_confirmation" and not executed
    value.value = 2
    assert "error" in registry.approve(pending["action_id"])
    assert not executed
    args["expected_revision"] = adapter.context()["revision"]
    adapter.review(**args)
    pending = registry.call("app_execute_action", args)
    assert registry.approve(pending["action_id"])["status"] == "app_callback_returned"
    assert executed == [2]
    with pytest.raises(KeyError):
        registry.approve(pending["action_id"])
    assert "error" in registry.call("app_execute_action", args, approved=True)
    assert executed == [2]


def test_context_rejects_live_objects_and_nonfinite_values():
    with pytest.raises(TypeError):
        FormAdapter("test", lambda: {}, context=lambda: {"node": object()}).context()
    with pytest.raises(ValueError):
        FormAdapter(
            "test", lambda: {}, context=lambda: {"energy": float("nan")}
        ).context()



def test_unbounded_widget_limits_do_not_prevent_chat_initialization():
    import json
    import math

    import ipywidgets as ipw

    field = ipw.BoundedFloatText(value=1.0, min=-math.inf, max=math.inf)
    adapter = FormAdapter("test", lambda: {"unbounded": field})
    state = adapter.context()
    assert "min" not in state["controls"]["unbounded"]
    assert "max" not in state["controls"]["unbounded"]
    json.dumps(state, allow_nan=False)
    adapter.update(state["revision"], {"unbounded": 2.0})
    assert field.value == 2.0
    with pytest.raises(ValueError, match="finite"):
        adapter.update(adapter.context()["revision"], {"unbounded": math.inf})
    assert field.value == 2.0
