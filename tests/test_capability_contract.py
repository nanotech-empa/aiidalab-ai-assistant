"""Every host receives the same common tools and current app guidance."""

from types import SimpleNamespace

import ipywidgets as ipw
import pytest

from aiidalab_ai_assistant.forms import FormAdapter
from aiidalab_ai_assistant.service import AssistantService
from aiidalab_ai_assistant.sessions import SessionStore


@pytest.mark.parametrize(
    "app",
    [
        "home",
        "orca",
        "pythtb",
        "surfaces",
        "nanoribbons",
        "model-hamiltonians",
        "aiidalab-openbis",
        "qe-postprocess",
    ],
)
def test_common_search_and_guidance_survive_host_switches(tmp_path, monkeypatch, app):
    monkeypatch.setattr("aiidalab_ai_assistant.service.profile_name", lambda: "test")
    monkeypatch.setattr("aiidalab_ai_assistant.service.retrieve", lambda query: "")
    monkeypatch.setattr(
        "aiidalab_ai_assistant.service.workflow_context",
        lambda *args: (
            "Current guidance for " + app,
            [],
            [app + "@version"],
        ),
    )
    queries = []
    monkeypatch.setattr(
        "aiidalab_ai_assistant.structures.search_structures",
        lambda **args: queries.append(args)
        or {"items": [{"uuid": "structure-uuid"}], "next_offset": 20},
    )
    field = ipw.Text(value="original")
    adapter = FormAdapter(app, lambda: {"label": field})
    service = AssistantService(
        adapter=adapter, store=SessionStore(tmp_path / "chat"), apps_root=tmp_path
    )

    def answer(instructions, messages, registry, *args):
        assert "Current guidance for " + app in instructions
        assert {
            "search_structures",
            "search_calculations",
            "run_verdi",
            "inspect_process",
            "inspect_result_array",
            "check_computer_connection",
            "list_apps",
            "open_app",
            "openbis_search",
            "openbis_schema",
            "openbis_guide",
            "read_workflow_guide",
        } <= registry.tools.keys()
        found = registry.call(
            "search_structures", {"query": "goblet", "offset": 20, "limit": 20}
        )
        assert found["items"][0]["uuid"] == "structure-uuid"
        assert found["next_offset"] == 20
        assert "error" in registry.call("search_structures", {"limit": 51})
        state = registry.call("app_get_state", {})
        assert "error" not in registry.call(
            "app_update_draft",
            {
                "expected_revision": state["revision"],
                "fields": {"label": "prepared"},
            },
        )
        assert field.value == "prepared"
        return {
            "text": "Found input and prepared the form",
            "model": "test",
            "effort": "default",
        }

    service.answer("Prepare the input", SimpleNamespace(answer=answer), "test")
    assert queries == [{"query": "goblet", "offset": 20, "limit": 20}]
    assert not service.registry.pending
