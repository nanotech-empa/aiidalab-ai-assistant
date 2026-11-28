from uuid import uuid4

from aiidalab_ai_assistant.sessions import SessionStore
from aiidalab_ai_assistant.tools import ToolRegistry
from aiidalab_ai_assistant.transfer import register_transfer


def test_duplicate_names_revision_and_instance(tmp_path, monkeypatch):
    store = SessionStore(tmp_path)
    sid = store.create()
    source = str(uuid4())

    class Adapter:
        def open_result_export(self, uid, revision, dest):
            if (uid, revision) != (source, "A"):
                raise ValueError("Selection changed")
            return {"status": "export_form_open"}

    registry = ToolRegistry()
    register_transfer(registry, store, sid, Adapter())
    records = [
        dict(
            type="EXPERIMENT",
            NAME="Study",
            identifier="/a/b/" + x,
            permId=x,
            modificationDate="1",
        )
        for x in ("1-1", "2-2")
    ]
    instance = ["https://fixture.local"]

    def search(**args):
        assert args["kind"] == "collections" and args["type_code"] == "EXPERIMENT"
        rows = [
            r
            for r in records
            if not args["identifier"] or r["permId"] == args["identifier"]
        ]
        return dict(instance=instance[0], items=rows)

    monkeypatch.setattr("aiidalab_ai_assistant.openbis.search", search)
    assert (
        registry.call("select_export_experiment", {"name": "Study"})["status"]
        == "choose_experiment"
    )
    assert store.settings(sid)["transfer"] == {}
    assert (
        registry.call("select_export_experiment", {"permid": "2-2"})["status"]
        == "selected"
    )
    args = {"source_uuid": source, "expected_revision": "A"}
    result = registry.call("review_result_export", args)
    assert result["published"] is False and result["destination"]["permid"] == "2-2"
    reopened = SessionStore(tmp_path)
    assert reopened.settings(sid)["transfer"]["source_uuid"] == source
    assert not reopened.settings(reopened.create()).get("transfer")
    assert "error" in registry.call(
        "review_result_export", {**args, "expected_revision": "B"}
    )
    instance[0] = "https://another.local"
    assert "error" in registry.call("review_result_export", args)
    instance[0] = "https://fixture.local"
    registry.call("select_export_experiment", {"permid": "2-2"})
    records[1]["modificationDate"] = "2"
    assert "error" in registry.call("review_result_export", args)


def test_review_without_experiment_and_legacy_sample(tmp_path, monkeypatch):
    from urllib.parse import parse_qs, urlsplit

    store = SessionStore(tmp_path)
    sid = store.create()
    source = str(uuid4())

    class Page:
        def context(self):
            return {"process_uuid": source, "revision": "A"}

    registry = ToolRegistry()
    register_transfer(registry, store, sid, Page())
    monkeypatch.setattr(
        "aiidalab_ai_assistant.openbis.open_gui",
        lambda _: {"url": "/export.ipynb", "prefilled": False},
    )
    for previous in ({}, {"destination": {"permid": "12-4", "type": "SAMPLE"}}):
        store.configure(sid, transfer=previous)
        result = registry.call(
            "review_result_export", {"source_uuid": source, "expected_revision": "A"}
        )
        assert result["destination"] is None and result["published"] is False
        assert parse_qs(urlsplit(result["url"]).query) == {"export_uuid": [source]}
