import json

import pytest

from aiidalab_ai_assistant import workflow_guides as guides


def manifest(tmp_path, monkeypatch, path="guide.md"):
    app = tmp_path / "test-app"
    app.mkdir()
    (app / "guide.md").write_text("# Current app\nUse Review then Submit.")
    (app / "assistant.json").write_text(
        json.dumps(
            {
                "workflow_guides": [
                    {"id": "test.workflow", "title": "Test guide", "path": path}
                ]
            }
        )
    )
    monkeypatch.setenv("AIIDALAB_ASSISTANT_APPS", str(tmp_path))
    monkeypatch.setattr(guides, "entry_points", lambda **kw: [])
    return app


def test_manifest_is_reread_hashed_and_delivered_for_active_app(tmp_path, monkeypatch):
    app = manifest(tmp_path, monkeypatch)
    text, catalog, sources = guides.workflow_context(
        "come procedo?", {"app": "test-app"}, {}
    )
    assert "Use Review" in text and len(catalog) == len(sources) == 1
    old_hash = catalog[0]["sha256"]
    (app / "guide.md").write_text("# Updated guide\nInspect the stored UUID.")
    assert guides.read_workflow_guide("test.workflow")["sha256"] != old_hash


def test_escaping_or_missing_manifest_resource_blocks_relevant_advice(
    tmp_path, monkeypatch
):
    manifest(tmp_path, monkeypatch, "../outside.md")
    (tmp_path / "outside.md").write_text("outside")
    with pytest.raises(ValueError, match="unavailable"):
        guides.workflow_context("help", {"app": "test-app"}, {})
    assert guides.workflow_context("help", {"app": "another"}, {}) == ("", [], [])
