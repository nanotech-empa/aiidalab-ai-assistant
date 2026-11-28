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
            type="SAMPLE",
            NAME="Silver",
            identifier="/a/b/" + x,
            permId=x,
            modificationDate="1",
        )
        for x in ("1-1", "2-2")
    ]
    instance = ["https://fixture.local"]

    def search(**args):
        rows = [
            r
            for r in records
            if not args["identifier"] or r["permId"] == args["identifier"]
        ]
        return dict(instance=instance[0], items=rows)

    monkeypatch.setattr("aiidalab_ai_assistant.openbis.search", search)
    assert (
        registry.call("select_export_sample", {"name": "Silver"})["status"]
        == "choose_sample"
    )
    assert store.settings(sid)["transfer"] == {}
    assert (
        registry.call("select_export_sample", {"permid": "2-2"})["status"] == "selected"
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
    records[1]["modificationDate"] = "2"
    assert "error" in registry.call("review_result_export", args)
