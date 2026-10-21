import json
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pandas as pd
import pytest

from aiidalab_ai_assistant import openbis
from aiidalab_ai_assistant.panel import AssistantPanel
from aiidalab_ai_assistant.sessions import SessionStore
from aiidalab_ai_assistant.tools import ToolRegistry


def test_record_links_visible_even_if_assistant_omits_them(tmp_path):
    store = SessionStore(tmp_path)
    panel = AssistantPanel(store=store, autoconnect=False)
    sid = panel.service.session_id
    store.append(sid, "user", "Find benzene")
    rows = openbis._links(
        SimpleNamespace(url="https://example.org/openbis"),
        [{"permId": "record-1", "NAME": "Benzene <example>"}],
        "objects",
    )
    rows.append({"permId": "bad", "url": "javascript:alert(1)"})
    store.append(sid, "tool", json.dumps({"items": rows}), tool="openbis_search")
    store.append(sid, "assistant", "I found benzene.")
    panel._render()
    after_answer = panel.transcript.value.split("I found benzene.")[1]
    assert 'class="assistant-record-links"' in after_answer
    assert "Benzene &lt;example&gt; · record-1" in after_answer
    assert 'href="https://example.org/openbis/webapp/eln-lims/' in after_answer
    assert 'href="javascript:' not in panel.transcript.value
    assert 'target="_blank" rel="noopener noreferrer"' in after_answer
    panel.close()


@pytest.fixture(autouse=True)
def private_config(tmp_path, monkeypatch):
    config = tmp_path / "eln.json"
    url = "https://example.org/openbis"
    config.write_text(
        json.dumps(
            {
                "default": url,
                url: {"eln_type": "openbis", "token": "test-private-token"},
            }
        )
    )
    monkeypatch.setattr(openbis, "CONFIG", config)


def things(rows, total=None):
    class FrameOnly:
        def __iter__(self):
            pytest.fail("Do not iterate lazy remote objects")

    value = FrameOnly()
    value.df = pd.DataFrame(rows)
    value.totalCount = len(rows) if total is None else total
    return value


def test_transport_has_deadline_and_never_echoes_remote_errors(monkeypatch, capsys):
    calls = []

    def post(url, **kwargs):
        calls.append((url, kwargs))
        assert kwargs["verify"] is True
        assert kwargs["allow_redirects"] is False
        assert kwargs["timeout"] == (5, 25)
        assert kwargs["json"]["params"] == ["test-private-token"]
        return SimpleNamespace(
            status_code=200,
            json=lambda: {
                "error": {"message": "Server echoed test-private-token"},
            },
        )

    monkeypatch.setattr("requests.post", post)
    result = openbis.status()
    assert result["error_type"] == "RuntimeError"
    assert "test-private-token" not in json.dumps(result)
    assert capsys.readouterr() == ("", "")
    assert len(calls) == 1


def test_transport_rejects_writes_and_cross_origin(monkeypatch):
    calls = []

    def post(url, **kwargs):
        calls.append(url)
        return SimpleNamespace(status_code=200, json=lambda: {"result": True})

    monkeypatch.setattr("requests.post", post)
    client = openbis.connect()
    for url, method in [
        ("https://example.org/openbis", "createSamples"),
        ("https://other.example.org/openbis", "searchSamples"),
    ]:
        with pytest.raises(ValueError):
            client._post_request_full_url(url, {"method": method, "params": []})
    assert len(calls) == 1


def test_server_filters_pagination_plain_data_and_redaction(monkeypatch):
    calls = []

    def get_objects(**kwargs):
        calls.append(kwargs)
        return things(
            [
                {
                    "permId": "record-1",
                    "NAME": "Benzene",
                    "token": "should never be returned",
                    "COMMENTS": "test-private-token $pat-test-credential",
                    "parents": ["/SPACE/PROJECT/MOL1"],
                }
            ],
            total=12,
        )

    monkeypatch.setattr(
        openbis,
        "connect",
        lambda: SimpleNamespace(
            url="https://example.org/openbis",
            get_objects=get_objects,
        ),
    )
    result = openbis.search(
        type_code="MOLECULE",
        where={"NAME": "*benzene*"},
        offset=10,
        limit=1,
    )
    assert calls[0]["where"] == {"NAME": "*benzene*"}
    assert calls[0]["type"] == "MOLECULE"
    assert calls[0]["start_with"] == 10
    assert result["next_offset"] == 11
    assert result["total"] == 12
    assert "token" not in result["items"][0]
    assert "test-private-token" not in json.dumps(result)
    assert "$pat-" not in json.dumps(result)
    assert result["items"][0]["parents"] == ["/SPACE/PROJECT/MOL1"]
    link = urlsplit(result["items"][0]["url"])
    assert link.path == "/openbis/webapp/eln-lims/"
    assert json.loads(parse_qs(link.query)["viewData"][0]) == {
        "permIdOrIdentifier": "record-1",
    }


def test_recent_activity_reads_all_pages_before_ranking(monkeypatch):
    calls = []

    def experiments(**kwargs):
        offset = kwargs["start_with"]
        calls.append(offset)
        if offset == 0:
            return things(
                [
                    {
                        "permId": f"old-{i}",
                        "identifier": f"/S/P/E{i}",
                        "modificationDate": "2026-01-01 00:00:00",
                        "modifier": "colleague",
                    }
                    for i in range(200)
                ],
                total=201,
            )
        return things(
            [
                {
                    "permId": "latest",
                    "identifier": "/S/P/LATEST",
                    "modificationDate": "2026-10-20 10:00:00",
                    "modifier": "colleague",
                }
            ],
            total=201,
        )

    monkeypatch.setattr(
        openbis,
        "connect",
        lambda: SimpleNamespace(
            url="https://example.org/openbis",
            get_experiments=experiments,
        ),
    )
    result = openbis.recent_activity(limit=1)
    assert calls == [0, 200]
    assert result["complete"] is True
    assert result["items"][0]["permId"] == "latest"


def test_incomplete_inventory_does_not_claim_latest(monkeypatch):
    monkeypatch.setattr(openbis, "MAX_ACTIVITY", 2)
    monkeypatch.setattr(
        openbis,
        "connect",
        lambda: SimpleNamespace(
            url="https://example.org/openbis",
            get_experiments=lambda **kwargs: things(
                [
                    {"permId": "1", "identifier": "/S/P/E1"},
                    {"permId": "2", "identifier": "/S/P/E2"},
                ],
                total=5000,
            ),
        ),
    )
    result = openbis.recent_activity()
    assert result["complete"] is False
    assert "items" not in result


def test_guides_can_be_read_without_gaps_or_credentials():
    chunks, start = [], 0
    while True:
        result = openbis.guide(length=7000, start=start)
        chunks.append(result["text"])
        start = result["next_start"]
        if start is None:
            break
    assert "".join(chunks) == openbis.GUIDE.read_text()


def test_gui_route_never_creates_records_or_claims_prefill(tmp_path, monkeypatch):
    monkeypatch.setattr(openbis, "APP", tmp_path)
    (tmp_path / "3_import_export_simulations.ipynb").touch()
    registry = ToolRegistry()
    openbis.register_openbis(registry)
    assert not any(tool.action for tool in registry.tools.values())
    result = registry.call("openbis_open_gui", {"workflow": "export_simulations"})
    assert result["url"].endswith("/3_import_export_simulations.ipynb")
    assert result["tab"] == "Export simulations"
    assert result["prefilled"] is False
    assert "error" in registry.call("openbis_open_gui", {"workflow": "../../bad"})
    assert "error" in registry.call("openbis_search", {"limit": 100000})
