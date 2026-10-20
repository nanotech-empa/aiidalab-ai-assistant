import base64
import io
import json

import pytest
from PIL import Image
from test_connection import disconnected_client

from aiidalab_ai_assistant.image_drop import ImageDrop
from aiidalab_ai_assistant.images import data_url, validate_image, validate_images
from aiidalab_ai_assistant.panel import AssistantPanel
from aiidalab_ai_assistant.providers import APIProvider
from aiidalab_ai_assistant.service import AssistantService
from aiidalab_ai_assistant.sessions import SessionStore
from aiidalab_ai_assistant.tools import ToolRegistry


def drawing(format="PNG"):
    output = io.BytesIO()
    Image.new("RGB", (64, 40), "white").save(output, format=format)
    return {"name": "drawing.png", "data": output.getvalue()}


def upload(widget, image=None, revision=None):
    image = image or drawing()
    widget._message(
        None,
        {
            "event": "upload",
            "revision": widget.revision if revision is None else revision,
            "files": [
                {
                    "name": image["name"],
                    "data": base64.b64encode(image["data"]).decode(),
                }
            ],
        },
        [],
    )


@pytest.mark.parametrize(
    "format,mime",
    [("PNG", "image/png"), ("JPEG", "image/jpeg"), ("WEBP", "image/webp")],
)
def test_image_type_is_detected_from_actual_bytes(format, mime):
    original = drawing(format)
    image = validate_image("../../drawing.png", original["data"])
    assert image["name"] == "drawing.png"
    assert image["mime"] == mime
    assert (image["width"], image["height"]) == (64, 40)
    assert image["data"] == original["data"]  # Do not alter the user's drawing.


def test_reject_corrupt_unsupported_animated_and_excess_images(monkeypatch):
    for data in (b"<svg/>", b"\x89PNG\r\n\x1a\nbroken"):
        with pytest.raises(ValueError):
            validate_image("fake.png", data)
    animation = io.BytesIO()
    Image.new("RGB", (16, 16), "white").save(
        animation,
        format="PNG",
        save_all=True,
        append_images=[Image.new("RGB", (16, 16), "black")],
        duration=100,
        loop=0,
    )
    with pytest.raises(ValueError, match="animation"):
        validate_image("animated.png", animation.getvalue())
    with pytest.raises(ValueError, match="four"):
        validate_images([drawing()] * 5)
    image = drawing()
    monkeypatch.setattr("aiidalab_ai_assistant.images.MAX_IMAGE_BYTES", 10)
    with pytest.raises(ValueError, match="8 MiB"):
        validate_image(**image)
    monkeypatch.setattr("aiidalab_ai_assistant.images.MAX_IMAGE_BYTES", 8 * 1024 * 1024)
    monkeypatch.setattr("aiidalab_ai_assistant.images.MAX_PIXELS", 10)
    with pytest.raises(ValueError, match="pixels"):
        validate_image(**image)


def test_draft_drop_remove_reject_and_late_upload_do_not_cross_chats():
    widget = ImageDrop()
    upload(widget)
    assert len(widget.images) == len(widget.previews) == 1
    upload(widget, {"name": "bad.png", "data": b"bad"})
    assert widget.error and len(widget.images) == 1
    widget._message(
        None,
        {"event": "remove", "id": widget.images[0]["id"], "revision": widget.revision},
        [],
    )
    assert not widget.images
    old_revision = widget.revision
    widget.clear()
    upload(widget, revision=old_revision)
    assert not widget.images
    widget.disabled = True
    upload(widget)
    assert not widget.images
    widget.close()


def test_images_survive_reopen_are_session_scoped_and_delete_with_chat(tmp_path):
    store = SessionStore(tmp_path)
    one, two = store.create(), store.create()
    for sid in (one, two):
        store.append(sid, "user", "A drawing", images=[drawing()])
    reopened = SessionStore(tmp_path)
    records = reopened.history(one)[0]["metadata"]["images"]
    assert "data" not in records[0]
    assert reopened.images(one, records)[0]["data"] == drawing()["data"]
    with pytest.raises(ValueError):
        reopened.images(two, records)
    reopened.delete(one)
    with reopened.connect() as db:
        assert db.execute("SELECT count(*) FROM images").fetchone()[0] == 1
    reopened.delete_all()
    with reopened.connect() as db:
        assert db.execute("SELECT count(*) FROM images").fetchone()[0] == 0
    with pytest.raises(ValueError):
        store.append(one, "user", "late", images=[drawing()])
    with store.connect() as db:
        assert db.execute("SELECT count(*) FROM images").fetchone()[0] == 0


def test_older_open_tab_deleting_history_also_deletes_new_image_data(tmp_path):
    store = SessionStore(tmp_path)
    sid = store.create()
    store.append(sid, "user", "A drawing", images=[drawing()])
    # Earlier kernels only know about sessions/events, not the images table.
    with store.connect() as db:
        db.execute("DELETE FROM events WHERE session=?", (sid,))
        db.execute("DELETE FROM sessions WHERE id=?", (sid,))
        assert db.execute("SELECT count(*) FROM images").fetchone()[0] == 0


@pytest.mark.parametrize("kind", ["openai", "anthropic"])
def test_api_providers_send_native_image_content(kind, monkeypatch):
    image = validate_image(**drawing())
    provider = APIProvider(kind, "test", "https://example.org/v1")
    messages = [
        {
            "role": "user",
            "content": "Interpret this drawing",
            "images": [
                {
                    "name": image["name"],
                    "mime": image["mime"],
                    "data_url": data_url(image),
                },
            ],
        }
    ]

    def request(path, payload):
        assert payload["model"] == "selected-model"
        blocks = payload["input" if kind == "openai" else "messages"][0]["content"]
        if kind == "openai":
            assert blocks[0] == {"type": "input_text", "text": "Interpret this drawing"}
            assert blocks[1]["image_url"] == data_url(image)
            assert blocks[1]["type"] == "input_image"
            return {"output_text": "Interpretation", "model": "selected-model"}
        assert blocks[0]["type"] == "image"
        assert base64.b64decode(blocks[0]["source"]["data"]) == image["data"]
        assert blocks[0]["source"]["media_type"] == "image/png"
        return {"content": [{"type": "text", "text": "Interpretation"}]}

    monkeypatch.setattr(provider, "request", request)
    assert (
        provider.answer("Test", messages, ToolRegistry(), "selected-model", "high")[
            "text"
        ]
        == "Interpretation"
    )


def test_codex_receives_native_image_not_base64_embedded_in_text():
    client = disconnected_client()
    image = validate_image(**drawing())
    requests = []

    def request(method, params):
        requests.append((method, params))
        return (
            {"thread": {"id": "thread"}, "model": params["model"]}
            if method == "thread/start"
            else {"turn": {"id": "turn"}}
        )

    client.request = request
    client._route(
        {
            "method": "item/completed",
            "params": {
                "threadId": "thread",
                "item": {
                    "type": "agentMessage",
                    "phase": "final_answer",
                    "text": "Interpreted",
                },
            },
        }
    )
    client._route(
        {
            "method": "turn/completed",
            "params": {
                "threadId": "thread",
                "turn": {"id": "turn", "status": "completed"},
            },
        }
    )
    client.answer(
        "Test",
        [
            {
                "role": "user",
                "content": "Inspect",
                "images": [
                    {"name": image["name"], "data_url": data_url(image)},
                ],
            }
        ],
        ToolRegistry(),
        "selected-model",
        "high",
    )
    turn = next(params for method, params in requests if method == "turn/start")
    assert {"type": "image", "url": data_url(image), "detail": "high"} in turn["input"]
    assert all(
        "base64" not in item["text"] for item in turn["input"] if item["type"] == "text"
    )


def test_service_keeps_images_on_followup_without_resending_from_composer(
    tmp_path, monkeypatch
):
    monkeypatch.setattr("aiidalab_ai_assistant.service.profile_name", lambda: "test")
    monkeypatch.setattr("aiidalab_ai_assistant.service.retrieve", lambda _: "")
    store = SessionStore(tmp_path)
    service = AssistantService(store=store, apps_root=tmp_path)
    seen = []

    class Provider:
        def answer(self, instructions, messages, registry, model, effort, *args):
            seen.append(messages)
            return {"text": "Interpreted", "model": model, "effort": effort}

    service.answer("Brand new molecule", Provider(), "chosen", images=[drawing()])
    service.answer("What charge?", Provider(), "chosen")
    assert seen[0][0]["images"] == seen[1][0]["images"]
    assert "images" not in seen[1][-1]
    assert "base64" not in json.dumps(store.history(service.session_id))


def test_panel_image_only_send_and_new_chat_reset(tmp_path, monkeypatch):
    monkeypatch.setattr("aiidalab_ai_assistant.service.profile_name", lambda: "test")
    monkeypatch.setattr("aiidalab_ai_assistant.service.retrieve", lambda _: "")
    panel = AssistantPanel(
        store=SessionStore(tmp_path), autoconnect=False, apps_root=tmp_path
    )
    panel.model.value = "chosen"

    class Provider:
        def answer(self, instructions, messages, registry, model, effort, *args):
            assert messages[-1]["images"]
            return {"text": "Image received", "model": model, "effort": effort}

    monkeypatch.setattr(panel, "_client", Provider)
    monkeypatch.setattr(panel, "_background", lambda callback: callback())
    upload(panel.image_drop)
    panel._send_question(None)
    assert "Image received" in panel.transcript.value
    assert "data:image/png;base64," in panel.transcript.value
    assert not panel.image_drop.images
    upload(panel.image_drop)
    panel._new_chat()
    assert panel.transcript.value == ""
    assert not panel.image_drop.images
    panel.close()
