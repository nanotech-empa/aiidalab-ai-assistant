"""A source calculation must never select the destination of a new task."""

import json

import pytest

from aiidalab_ai_assistant.operations import register_common
from aiidalab_ai_assistant.sessions import SessionStore
from aiidalab_ai_assistant.tools import ToolRegistry


@pytest.fixture
def navigation(tmp_path):
    apps = tmp_path / "apps"
    apps.mkdir()
    store = SessionStore(tmp_path / "chat")
    sid = store.create()
    registry = ToolRegistry()
    register_common(registry, store, sid, apps_root=apps)

    def app(app_id, manifest):
        root = apps / app_id
        root.mkdir()
        (root / "assistant.json").write_text(json.dumps(manifest))
        notebooks = [manifest.get("notebook")]
        notebooks += [
            p["notebook"] for p in manifest.get("workflow_pages", {}).values()
        ]
        for name in notebooks:
            if name and "/" not in name and "\\" not in name:
                (root / name).touch()
        return root

    return registry, store, sid, app


@pytest.mark.parametrize("app_id", ["surfaces", "nanoribbons", "model-app", "openbis"])
@pytest.mark.parametrize("workflow", ["neb", "pdos", "stm"])
def test_requested_workflow_overrides_source_type_and_default(
    navigation, monkeypatch, app_id, workflow
):
    registry, store, sid, app = navigation
    pages = {
        name: {"notebook": "submit_" + name + ".ipynb"}
        for name in ["neb", "pdos", "stm"]
    }
    # This is an arbitrary source UUID, not the destination workflow's type.
    # No ORM/profile lookup is needed to carry it to any requested form.
    monkeypatch.setattr(
        "aiidalab_ai_assistant.operations.profile_name",
        lambda: pytest.fail("Do not infer a destination from the source process"),
    )
    app(
        app_id,
        {"notebook": "submit_geometry_optimization.ipynb", "workflow_pages": pages},
    )
    result = registry.call(
        "open_app", {"app_id": app_id, "workflow": workflow, "process_uuid": sid}
    )
    assert (
        result["url"] == f"../{app_id}/submit_{workflow}.ipynb?assistant_session={sid}"
    )
    assert result["notebook"] == "submit_" + workflow + ".ipynb"
    assert SessionStore(store.path.parent).settings(sid)["selection"] == {
        "app": app_id,
        "process_uuid": sid,
        "workflow": workflow,
        "notebook": result["notebook"],
    }
    assert not registry.pending


@pytest.mark.parametrize("workflow", ["", "not-declared"])
def test_missing_or_unknown_workflow_has_choices_no_link_and_no_selection_change(
    navigation, workflow
):
    registry, store, sid, app = navigation
    app(
        "surfaces",
        {
            "notebook": "wrong_default.ipynb",
            "workflow_pages": {"stm": {"notebook": "submit_spm.ipynb"}},
        },
    )
    store.configure(sid, selection={"app": "orca", "process_uuid": sid})
    result = registry.call(
        "open_app", {"app_id": "surfaces", "workflow": workflow, "process_uuid": sid}
    )
    assert "error" in result and "url" not in result
    assert result["workflows"]["stm"]["notebook"] == "submit_spm.ipynb"
    assert store.settings(sid)["selection"] == {"app": "orca", "process_uuid": sid}


@pytest.mark.parametrize(
    "app_id,notebook", [("orca", "orca.ipynb"), ("pythtb", "tb.ipynb")]
)
def test_single_workspace_keeps_its_normal_entry_point(navigation, app_id, notebook):
    registry, store, sid, app = navigation
    app(app_id, {"notebook": notebook})
    result = registry.call("open_app", {"app_id": app_id})
    assert result["url"] == f"../{app_id}/{notebook}?assistant_session={sid}"
    assert result["workflow"] == "main"


def test_declared_alias_and_case_preserve_real_destination(navigation):
    registry, store, sid, app = navigation
    app(
        "surface lab",
        {
            "workflow_pages": {
                "stm": {"notebook": "submit_spm.ipynb", "aliases": ["SPM"]}
            }
        },
    )
    result = registry.call("open_app", {"app_id": "surface lab", "workflow": " spm "})
    assert result["workflow"] == "stm"
    assert result["url"] == f"../surface%20lab/submit_spm.ipynb?assistant_session={sid}"


def test_route_without_embedded_chat_does_not_promise_continue(navigation):
    registry, store, sid, app = navigation
    app(
        "openbis",
        {
            "assistant": {"embedded": True},
            "workflow_pages": {
                "samples": {
                    "notebook": "1_sample_preparation.ipynb",
                    "assistant": {"embedded": False},
                }
            },
        },
    )
    result = registry.call("open_app", {"app_id": "openbis", "workflow": "samples"})
    assert "return to this chat" in result["message"]
    assert "Continue" not in result["message"]


@pytest.mark.parametrize("kind", ["missing", "outside", "traversal", "ambiguous"])
def test_unavailable_or_ambiguous_route_does_not_return_an_unrelated_page(
    navigation, tmp_path, kind
):
    registry, store, sid, app = navigation
    pages = {"stm": {"notebook": "submit_spm.ipynb"}}
    if kind == "traversal":
        pages["stm"]["notebook"] = "../elsewhere.ipynb"
    if kind == "ambiguous":
        pages["other"] = {"notebook": "other.ipynb", "aliases": ["stm"]}
    root = app("surfaces", {"notebook": "geometry.ipynb", "workflow_pages": pages})
    if kind in {"missing", "outside"}:
        (root / "submit_spm.ipynb").unlink()
    if kind == "outside":
        external = tmp_path / "external.ipynb"
        external.touch()
        (root / "submit_spm.ipynb").symlink_to(external)
    result = registry.call("open_app", {"app_id": "surfaces", "workflow": "stm"})
    assert "error" in result and "url" not in result
    assert not store.settings(sid).get("selection")
