"""Public launcher and shared controls used by the standalone notebook."""

import json
import runpy
from pathlib import Path

import nbformat

from aiidalab_ai_assistant.panel import AssistantPanel
from aiidalab_ai_assistant.sessions import SessionStore


def descendants(widget):
    yield widget
    for child in getattr(widget, "children", ()):
        yield from descendants(child)


def test_standard_home_card_opens_the_declared_notebook():
    root = Path(__file__).resolve().parents[1]
    launch = runpy.run_path(str(root / "start.py"))["get_start_widget"]
    card = launch("../aiidalab-ai-assistant", "../../..", "../../../notebooks/apps")
    notebook = json.loads((root / "assistant.json").read_text())["notebook"]
    assert f'href="../aiidalab-ai-assistant/{notebook}"' in card.value
    assert f'href="../aiidalab-ai-assistant/{notebook}?feedback=1"' in card.value
    asset = "aiidalab_ai_assistant/logo.png"
    assert f'src="../../../files/apps/aiidalab-ai-assistant/{asset}"' in card.value
    assert (root / asset).read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    nb = nbformat.read(root / notebook, as_version=4)
    nbformat.validate(nb)
    assert "AssistantPanel(standalone=True)" in nb.cells[0].source


def test_tabs_share_session_turn_and_provider(tmp_path):
    panel = AssistantPanel(
        store=SessionStore(tmp_path), standalone=True, autoconnect=False
    )
    try:
        sid = panel.service.session_id
        tabs = panel.tabs
        assert tabs.titles == ("Chat", "Settings") and tabs.selected_index == 0
        chat, settings = [set(descendants(page)) for page in tabs.children]
        assert {
            panel.question,
            panel.image_drop,
            panel.actions,
            panel.skills_panel.turn,
        } <= chat
        assert {
            panel.model,
            panel.provider,
            panel.sign_in,
            panel.skills_panel.check,
        } <= settings
        assert panel.provider not in chat and panel.skills_panel.turn not in settings
        tabs.selected_index = 1
        panel.provider.value = "anthropic"
        panel.model.value = "fixture-model"
        tabs.selected_index = 0
        assert panel.store.settings(sid)["model"] == "fixture-model"
        assert panel.service.session_id == sid
        panel._new_chat()
        assert panel.service.page == "aiidalab-ai-assistant"
        assert panel.service.session_id != sid and panel.model.value == "fixture-model"
    finally:
        panel.close()
