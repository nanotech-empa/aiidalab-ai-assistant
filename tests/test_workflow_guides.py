from hashlib import sha256
from types import SimpleNamespace

import pytest

from aiidalab_ai_assistant.service import AssistantService
from aiidalab_ai_assistant.sessions import SessionStore
from aiidalab_ai_assistant.workflow_guides import workflow_context


@pytest.fixture
def guide_file(tmp_path, monkeypatch):
    monkeypatch.setenv("AIIDALAB_ASSISTANT_APPS", str(tmp_path))
    path = tmp_path / "casci-kondo.md"
    path.write_text("Use exact common orbitals. Reject explicit CI nonconvergence.")

    def read():
        return [
            {
                "id": "orca.casci-kondo",
                "title": "ORCA validation",
                "source": "aiidalab_orca/knowledge/casci-kondo.md",
                "topics": ["casci", "dyson", "kondo", "qro", "uno"],
                "text": path.read_text(),
            }
        ]

    entry = SimpleNamespace(name="orca", load=lambda: read)
    monkeypatch.setattr(
        "aiidalab_ai_assistant.workflow_guides.entry_points", lambda **kwargs: [entry]
    )
    monkeypatch.setattr("aiidalab_ai_assistant.service.profile_name", lambda: "test")
    monkeypatch.setattr("aiidalab_ai_assistant.service.retrieve", lambda query: "")
    return path


@pytest.mark.parametrize(
    "context,selection,question",
    [
        ({"app": "orca"}, {}, "What should I do next?"),
        ({"app": "home"}, {"app": "orca"}, "Recover this calculation"),
        ({"app": "home"}, {}, "Can we compute Dyson orbitals?"),
    ],
)
def test_service_supplies_guide_before_provider_and_audits_version(
    tmp_path, guide_file, context, selection, question
):
    adapter = SimpleNamespace(context=lambda: context, register=lambda registry: None)
    store = SessionStore(tmp_path / "sessions")
    service = AssistantService(adapter=adapter, store=store, apps_root=tmp_path)
    store.configure(service.session_id, selection=selection)
    supplied = []

    def answer(instructions, *args):
        supplied.append(instructions)
        assert guide_file.read_text() in instructions
        assert "Consult the app-owned workflow guidance" in instructions
        return {"text": "Review the CI result", "model": "test", "effort": "default"}

    provider = SimpleNamespace(answer=answer)
    service.answer(question, provider, "test")
    first_sha = sha256(guide_file.read_bytes()).hexdigest()
    assert "orca.casci-kondo@" + first_sha in supplied[0]
    event = store.history(service.session_id)[-1]
    assert event["metadata"]["knowledge_sources"] == [
        "App guide: orca.casci-kondo@" + first_sha
    ]
    guide_file.write_text("Changed guide: inspect the source checkpoint checksum.")
    read = service.registry.call(
        "read_workflow_guide", {"guide_id": "orca.casci-kondo"}
    )
    assert read["text"] == guide_file.read_text() and read["sha256"] != first_sha
    service.answer(question, provider, "test")
    assert supplied[0] != supplied[1]
    assert not service.registry.pending


def test_unreadable_relevant_guide_stops_before_provider(tmp_path, guide_file):
    guide_file.unlink()
    service = AssistantService(
        adapter=SimpleNamespace(
            context=lambda: {"app": "orca"}, register=lambda r: None
        ),
        store=SessionStore(tmp_path / "sessions"),
        apps_root=tmp_path,
    )
    provider = SimpleNamespace(
        answer=lambda *a: pytest.fail("Provider must not invent missing guidance")
    )
    with pytest.raises(ValueError, match="Cannot load orca workflow guide"):
        service.answer("Review CASCI", provider, "test")
    assert service.store.history(service.session_id)[-1]["role"] == "error"
    assert "error" in service.registry.call(
        "read_workflow_guide", {"guide_id": "orca.casci-kondo"}
    )


def test_unrelated_turn_has_catalog_without_full_guide(guide_file):
    text, catalog, sources = workflow_context("What is a bond?", {"app": "home"}, {})
    assert text == "" and sources == []
    assert catalog[0]["id"] == "orca.casci-kondo"
