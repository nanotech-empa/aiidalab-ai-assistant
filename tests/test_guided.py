import ipywidgets as ipw
import pytest

from aiidalab_ai_assistant.guided import GuidedFormAdapter, form_controls
from aiidalab_ai_assistant.tools import ToolRegistry


def test_declared_sections_rebuild_and_exclude_credentials_and_live_objects():
    count = ipw.BoundedIntText(value=4, min=1, max=10, description="Sites")
    root = ipw.VBox([count, ipw.Password(value="private"), ipw.HTML("Output")])
    fields, buttons = form_controls({"physics": root})
    assert list(fields) == ["physics.0"]
    assert not buttons
    root.children = (ipw.Dropdown(options=[("Live node", object())]),)
    assert form_controls({"physics": root}) == ({}, {})


def test_draft_and_execution_buttons_have_distinct_revision_checked_paths():
    text = ipw.Text(value="old")
    apply = ipw.Button(description="Apply text")
    solve = ipw.Button(description="Solve model")
    called = []
    apply.on_click(lambda _: called.append("apply"))
    solve.on_click(lambda _: called.append("solve"))
    mode = ipw.Checkbox(value=False)
    adapter = GuidedFormAdapter(
        "test",
        lambda: {"text": text, "mode": mode},
        draft_buttons=lambda: {"apply": apply},
        execution_buttons=lambda: {"solve": solve} if mode.value else {},
    )
    registry = ToolRegistry()
    adapter.register(registry)
    state = adapter.context()
    assert "error" in registry.call(
        "app_prepare_action",
        {"action": "solve", "expected_revision": state["revision"]},
    )
    registry.call(
        "app_prepare_action",
        {"action": "apply", "expected_revision": state["revision"]},
    )
    assert called == ["apply"]
    mode.value = True
    args = {"action": "solve", "expected_revision": adapter.context()["revision"]}
    assert "error" not in registry.call("app_review_action", args)
    pending = registry.call("app_execute_action", args)
    assert called == ["apply"] and pending["status"] == "awaiting_confirmation"
    text.value = "newer user edit"
    assert "error" in registry.approve(pending["action_id"])
    args["expected_revision"] = adapter.context()["revision"]
    registry.call("app_review_action", args)
    pending = registry.call("app_execute_action", args)
    registry.approve(pending["action_id"])
    assert called == ["apply", "solve"]
    with pytest.raises(KeyError):
        registry.approve(pending["action_id"])


def test_numeric_range_edits_reject_clamping_or_fractional_integer_values():
    value = ipw.IntRangeSlider(value=(1, 4), min=0, max=10)
    adapter = GuidedFormAdapter("test", lambda: {"range": value})
    for invalid in [[5, 1], [-1, 4], [1, 11], [1.5, 4], [True, 4]]:
        with pytest.raises(ValueError):
            adapter.update(adapter.context()["revision"], {"range": invalid})
        assert value.value == (1, 4)
    adapter.update(adapter.context()["revision"], {"range": [2, 5]})
    assert value.value == (2, 5)


def test_submission_receipt_identifies_new_uuid_and_cannot_use_draft_alias():
    button = ipw.Button(description="Submit")
    ids = {"submit": "old-uuid"}
    button.on_click(lambda _: ids.update(submit="new-uuid"))
    adapter = GuidedFormAdapter(
        "test",
        lambda: {},
        context=lambda: {"submitted_processes": dict(ids)},
        draft_buttons=lambda: {"accidental_alias": button},
        execution_buttons=lambda: {"submit": button},
    )
    registry = ToolRegistry()
    adapter.register(registry)
    assert "error" in registry.call(
        "app_prepare_action",
        {
            "action": "accidental_alias",
            "expected_revision": adapter.context()["revision"],
        },
    )
    args = {"action": "submit", "expected_revision": adapter.context()["revision"]}
    registry.call("app_review_action", args)
    pending = registry.call("app_execute_action", args)
    result = registry.approve(pending["action_id"])
    assert result["new_process_uuids"] == ["new-uuid"]


def test_messages_only_reports_visible_diagnostics():
    from aiidalab_ai_assistant.guided import messages

    error = ipw.HTML("wrong syntax")
    group = ipw.VBox([error])
    error.layout.visibility = "hidden"
    assert messages([group]) == []
    error.layout.visibility = "visible"
    assert messages([group]) == ["wrong syntax"]
    group.layout.display = "none"
    assert messages([group]) == []
