import io
import json
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock

import pandas as pd
import pytest
from PIL import Image

from aiidalab_ai_assistant import openbis as bridge
from aiidalab_ai_assistant import openbis_preview
from aiidalab_ai_assistant.sessions import SessionStore
from aiidalab_ai_assistant.tools import ToolRegistry


def test_preview_download_is_scoped_and_checks_file_length(monkeypatch):
    origin = "https://example.invalid"
    client = SimpleNamespace(url=origin + "/openbis", token="test-session")
    files = pd.DataFrame(
        [{"path": "original/diagram 1.png", "directory": False, "fileLength": 3}]
    )
    dataset = SimpleNamespace(
        permId="123-2",
        _get_download_url=lambda: origin,
        get_dataset_files=lambda **kwargs: SimpleNamespace(totalCount=1, df=files),
    )
    response = SimpleNamespace(status_code=200, iter_content=lambda n: [b"png"])
    request = Mock(return_value=nullcontext(response))
    monkeypatch.setattr(openbis_preview.requests, "get", request)
    assert openbis_preview.read_preview(client, dataset) == ("diagram 1.png", b"png")
    assert request.call_args.args == (
        origin + "/datastore_server/123-2/original/diagram%201.png",
    )
    assert request.call_args.kwargs["allow_redirects"] is False
    assert request.call_args.kwargs["params"] == {"sessionID": client.token}
    response.iter_content = lambda n: [b"longer"]
    with pytest.raises(openbis_preview.PreviewUnavailable, match="declared file size"):
        openbis_preview.read_preview(client, dataset)
    dataset._get_download_url = lambda: "https://other.invalid"
    with pytest.raises(openbis_preview.PreviewUnavailable, match="origin"):
        openbis_preview.read_preview(client, dataset)
    assert request.call_count == 2


def test_profile_exposes_optional_current_account_fields_only_on_request(monkeypatch):
    monkeypatch.setattr(
        bridge, "connect", lambda: SimpleNamespace(url="https://test.invalid")
    )
    monkeypatch.setattr(
        bridge,
        "_session_info",
        lambda client: {
            "userName": "tester",
            "person": {
                "email": "tester@example.invalid",
                "space": {"code": "TEST"},
                "registrationDate": 1000,
            },
            "sessionToken": "sentinel",
        },
    )
    assert "user_details" not in bridge.status()
    report = bridge.status(include_user_details=True)
    assert report["home_space"] == "TEST"
    assert report["user_details"] == {
        "email": "tester@example.invalid",
        "registrationDate": "1970-01-01T00:00:01+00:00",
    }
    assert "sentinel" not in json.dumps(report)


def test_schema_section_uses_document_and_paginates(tmp_path, monkeypatch):
    path = tmp_path / "schema.md"
    path.write_text(
        "Introduction\n### Sample\n* **Code:** `SAMPLE`\n"
        "#### Parents\nLinked parent\n### Dataset\nAnother type\n"
    )
    monkeypatch.setitem(bridge.DOCS, "schema", path)
    first = bridge.guide("schema", section="SAMPLE", length=18)
    rest = bridge.guide("schema", section="sample", start=first["next_start"])
    assert "#### Parents\nLinked parent" in first["text"] + rest["text"]
    assert "Another type" not in rest["text"]
    assert "error" in bridge.guide("schema", section="unknown")


def test_directory_follows_filtered_pages_and_produces_space_link(monkeypatch):
    data = pd.DataFrame([{"code": "TEST", "description": "Laboratory"}])
    monkeypatch.setattr(
        bridge,
        "connect",
        lambda: SimpleNamespace(
            url="https://test.invalid/openbis",
            get_spaces=lambda **kw: SimpleNamespace(df=data, totalCount=3),
        ),
    )
    page = bridge.directory("spaces", query="other", limit=1)
    assert page["items"] == [] and page["next_offset"] == 1
    found = bridge.directory("spaces", query="lab", limit=1)["items"][0]
    assert (
        found["identifier"] == "/TEST" and "showSpacePageFromIdentifier" in found["url"]
    )


def test_my_projects_requires_a_reported_or_visible_personal_space(monkeypatch):
    spaces = Mock(
        return_value=SimpleNamespace(df=pd.DataFrame([{"code": "LAB205_TESTER"}]))
    )
    projects = Mock(return_value=SimpleNamespace(df=pd.DataFrame(), totalCount=0))
    client = SimpleNamespace(
        url="https://test.invalid", get_spaces=spaces, get_projects=projects
    )
    monkeypatch.setattr(bridge, "connect", lambda: client)
    session = {"userName": "tester"}
    monkeypatch.setattr(bridge, "_session_info", lambda client: session)
    result = bridge.directory("my_projects")
    assert result["space"] == "LAB205_TESTER" and "convention" in result["space_source"]
    projects.assert_called_once_with(space="LAB205_TESTER", count=20, start_with=0)
    spaces.return_value.df = pd.DataFrame([{"code": "LAB205_TESTER_2"}])
    assert bridge.directory("my_projects")["home_space"] is None
    assert projects.call_count == 1
    session["homeGroupCode"] = "PERSONAL"
    assert bridge.directory("my_projects")["space"] == "PERSONAL"
    assert spaces.call_count == 2


def test_preview_only_saves_verified_dataset_to_own_conversation(monkeypatch, tmp_path):
    store = SessionStore(tmp_path)
    sid, other = store.create(), store.create()
    mol = "123-1"
    ds = {"permId": "123-2", "sample": "/LAB/MOLS/A", "type": "ELN_PREVIEW"}
    molecule = {"permId": mol, "identifier": "/LAB/MOLS/A", "type": "MOLECULE"}
    monkeypatch.setattr(
        bridge,
        "connect",
        lambda: SimpleNamespace(
            url="https://test.invalid", get_dataset=lambda pid: object()
        ),
    )
    monkeypatch.setattr(
        bridge,
        "_search",
        lambda client, kind, **kwargs: {
            "items": [molecule if kind == "objects" else ds],
            "total": 1,
        },
    )
    image = io.BytesIO()
    Image.new("RGB", (5, 4)).save(image, format="PNG")
    read = Mock(return_value=("structure.png", image.getvalue()))
    monkeypatch.setattr(openbis_preview, "read_preview", read)
    registry = ToolRegistry()
    bridge.register_openbis(
        registry, save_preview=lambda name, data: store.save_preview(sid, name, data)
    )
    result = registry.call("openbis_molecule_preview", {"molecule_permid": mol})
    assert result["preview"]["width"] == 5 and result["dataset_permid"] == "123-2"
    assert "base64" not in json.dumps(result)
    assert store.images(sid, [result["preview"]])[0]["data"] == image.getvalue()
    with pytest.raises(ValueError):
        store.images(other, [result["preview"]])
    ds["sample"] = "/LAB/MOLS/B"
    assert "error" in registry.call(
        "openbis_molecule_preview", {"molecule_permid": mol}
    )
    assert read.call_count == 1
