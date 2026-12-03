import sys
from types import SimpleNamespace

from aiidalab_ai_assistant import qe
from aiidalab_ai_assistant.service import AssistantService
from aiidalab_ai_assistant.sessions import SessionStore


def test_home_routes_to_installed_qe_pages_without_a_chat_handoff(
    tmp_path, monkeypatch
):
    root = tmp_path / "apps"
    root.mkdir()
    service = AssistantService(store=SessionStore(tmp_path / "chat"), apps_root=root)
    call = service.registry.call
    assert not call("qe_app_guide", {})["pages"]
    app = root / "QE local"
    app.mkdir()
    (app / "setup.cfg").write_text("[metadata]\nname = aiidalab_qe\n")
    (app / "qe.ipynb").touch()
    (app / "calculation_history.ipynb").touch()
    monkeypatch.setattr(qe, "plugin_inventory", lambda: {"registered": []})
    guide = call("qe_app_guide", {})
    assert guide["pages"] == {
        "wizard": "../QE%20local/qe.ipynb",
        "history": "../QE%20local/calculation_history.ipynb",
    }
    assert "Customize" in guide["guide"]
    assert call("open_app", {"app_id": app.name})["url"] == guide["pages"]["wizard"]
    assert "error" in call("open_app", {"app_id": app.name, "workflow": "plugins"})
    (app / "plugin_manager.ipynb").touch()
    link = call("open_app", {"app_id": app.name, "workflow": "plugins"})
    assert link["url"] == "../QE%20local/plugin_manager.ipynb"
    assert "return to this chat" in link["message"]
    assert not service.registry.pending


def test_registered_properties_and_store_only_packages_are_distinct(monkeypatch):
    ids = ["xps", "xas"]
    package = SimpleNamespace(name="aiida-qe-xspec", version="1")
    entries = [SimpleNamespace(name=name, dist=package) for name in ids]
    monkeypatch.setattr(qe.metadata, "entry_points", lambda *, group: entries)
    muon = SimpleNamespace(title="Muon", description="Muon sites", documentation=None)

    def status(name, plugin, *, check_runtime):
        assert name == "muon" and plugin is muon and not check_runtime
        return SimpleNamespace(
            installed_version=None, app_compatible=True, plugin_compatible=False
        )

    registry = SimpleNamespace(
        get_plugin_registry=lambda: SimpleNamespace(
            plugins={"muon": muon}, config_error=None
        ),
        get_plugin_status=status,
    )
    monkeypatch.setitem(sys.modules, "aiidalab_qe.plugins.registry", registry)
    result = qe.plugin_inventory()
    assert [item["id"] for item in result["registered"]] == sorted(ids)
    assert result["store"][0]["installed_version"] is None
    monkeypatch.setitem(sys.modules, "aiidalab_qe.plugins.registry", None)
    assert qe.plugin_inventory()["registered"] == result["registered"]
