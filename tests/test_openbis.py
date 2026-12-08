import html
import json
import re
from types import SimpleNamespace
from urllib.parse import parse_qs, unquote, urlencode, urlsplit

import pandas as pd
import pytest

from aiidalab_ai_assistant import openbis
from aiidalab_ai_assistant.panel import AssistantPanel, render_text
from aiidalab_ai_assistant.sessions import SessionStore
from aiidalab_ai_assistant.tools import ToolRegistry


def frontend_view_data(url):
    # ELN-LIMS Util.queryString keeps raw values; MainController then uses
    # JSON.parse(decodeURIComponent(value)). parse_qs would conceal the bug.
    fields = dict(field.split("=", 1) for field in urlsplit(url).query.split("&"))
    return json.loads(unquote(fields["viewData"]))


def test_openbis_import_link_keeps_simulation_and_validates_archive(
    monkeypatch, tmp_path
):
    monkeypatch.setattr(openbis, "APP", tmp_path)
    (tmp_path / "3_import_export_simulations.ipynb").touch()
    client = SimpleNamespace(url="https://example.org/openbis/")
    monkeypatch.setattr(openbis, "connect", lambda: client)
    simulation, archive = "20261126131236981-4292", "20261126131229794-4287"
    records = {
        simulation: {
            "permId": simulation,
            "type": "SPM_SIMULATION",
            "AIIDA_NODE": archive,
        },
        archive: {"permId": archive, "type": "AIIDA_NODE"},
    }
    calls = []

    def search(connection, kind, *, identifier, type_code=""):
        assert connection is client and kind == "objects"
        calls.append((identifier, type_code))
        return {"items": [records[identifier]] if identifier in records else []}

    monkeypatch.setattr(openbis, "_search", search)
    registry = ToolRegistry()
    openbis.register_openbis(registry)
    args = {"workflow": "import_simulations", "simulation_permid": simulation}
    result = registry.call("openbis_open_gui", args)
    url = urlsplit(result["url"])
    assert url.path == "/apps/apps/aiidalab-openbis/3_import_export_simulations.ipynb"
    assert parse_qs(url.query) == {
        "simulation_permid": [simulation],
        "openbis_instance": ["https://example.org/openbis"],
    }
    assert calls == [(simulation, ""), (archive, "AIIDA_NODE")]
    assert result["archive_permid"] == archive and result["prefilled"]
    assert "error" in registry.call(
        "openbis_open_gui", args | {"simulation_permid": archive}
    )
    assert "error" in registry.call(
        "openbis_open_gui", args | {"workflow": "export_simulations"}
    )
    del records[archive]
    assert "error" in registry.call("openbis_open_gui", args)


@pytest.mark.parametrize("legacy", [False, True])
def test_record_links_visible_even_if_assistant_omits_them(tmp_path, legacy):
    store = SessionStore(tmp_path)
    panel = AssistantPanel(store=store, autoconnect=False)
    sid = panel.service.session_id
    store.append(sid, "user", "Find benzene")
    rows = openbis._links(
        SimpleNamespace(url="https://example.org/openbis"),
        [{"permId": "record-1", "NAME": "Benzene <example>", "type": "MOLECULE"}],
        "objects",
    )
    if legacy:
        rows[0]["url"] = (
            rows[0]["url"].split("?")[0]
            + "?"
            + urlencode(
                {
                    "viewName": "showViewSamplePageFromPermId",
                    "viewData": json.dumps({"permIdOrIdentifier": "record-1"}),
                }
            )
        )
        with pytest.raises(ValueError):
            frontend_view_data(rows[0]["url"])
    rows.append({"permId": "bad", "url": "javascript:alert(1)"})
    store.append(sid, "tool", json.dumps({"items": rows}), tool="openbis_search")
    store.append(sid, "assistant", "I found benzene.")
    saved_events = store.history(sid)
    panel._render()
    after_answer = panel.transcript.value.split("I found benzene.")[1]
    assert 'class="assistant-record-links"' in after_answer
    assert "Benzene &lt;example&gt; · record-1 · MOLECULE" in after_answer
    assert 'href="https://example.org/openbis/webapp/eln-lims/' in after_answer
    assert 'href="javascript:' not in panel.transcript.value
    assert 'target="_blank" rel="noopener noreferrer"' in after_answer
    displayed_url = html.unescape(re.search(r'href="([^"]+)"', after_answer)[1])
    assert frontend_view_data(displayed_url) == {"permIdOrIdentifier": "record-1"}
    assert store.history(sid) == saved_events
    panel.close()


def test_bare_permids_link_to_evidence_in_the_same_answer(tmp_path):
    store = SessionStore(tmp_path)
    panel = AssistantPanel(store=store, autoconnect=False)
    sid = panel.service.session_id
    pid = "20000101000000000-42"
    rows = openbis._links(
        SimpleNamespace(url="https://example.org/openbis"),
        [{"permId": pid, "code": "TEST"}],
        "objects",
    )
    store.append(sid, "user", pid)
    store.append(sid, "tool", json.dumps({"items": rows}), tool="openbis_search")
    store.append(
        sid, "assistant", f"The sample is **`{pid}`**. Unknown: 20000101000000000-99."
    )
    store.append(sid, "user", "Again?")
    store.append(sid, "assistant", pid)
    panel._render()
    sections = panel.transcript.value.split('<div class="assistant-message-body">')[1:]
    bodies = [part.split("</div>")[0] for part in sections]
    assert "<a " not in bodies[0] and "<a " not in bodies[3]
    assert bodies[1].count("<a ") == 1 and f"<code>{pid}</code></a>" in bodies[1]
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


def test_write_connection_allows_one_reviewed_type_only(monkeypatch):
    from urllib.parse import urljoin

    posted = []

    def post(url, **kwargs):
        posted.append(kwargs["json"]["method"])
        return SimpleNamespace(status_code=200, json=lambda: {"result": True})

    monkeypatch.setattr("requests.post", post)
    client = openbis.connect(creation_type="RESULT")
    endpoint = urljoin(client.url, client.as_v3)
    baseline = len(posted)
    for method, type_code, count in (
        ("createSamples", "DRAFT", 1),
        ("createSamples", "RESULT", 2),
        ("updateSampleTypes", "RESULT", 1),
    ):
        with pytest.raises(ValueError):
            client._post_request_full_url(
                endpoint,
                {
                    "method": method,
                    "params": [
                        client.token,
                        [{"typeId": {"permId": type_code}} for _ in range(count)],
                    ],
                },
            )
    assert len(posted) == baseline
    state = client._post_request_full_url(
        endpoint,
        {
            "method": "createSamples",
            "params": [client.token, [{"typeId": {"permId": "RESULT"}}]],
        },
    )
    assert state is True and posted[-1] == "createSamples"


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
    assert frontend_view_data(result["items"][0]["url"]) == {
        "permIdOrIdentifier": "record-1",
    }


def test_follow_substance_parent_returned_as_full_identifier(monkeypatch):
    parent = "/SPACE/PROJECT/MOLE1"
    calls = []

    def get_objects(**kwargs):
        calls.append(kwargs)
        if kwargs.get("permId") == "substance-1":
            return things(
                [{"permId": "substance-1", "type": "SUBSTANCE", "parents": [parent]}]
            )
        if kwargs.get("identifier") == parent:
            return things(
                [{"permId": "concept-1", "identifier": parent, "type": "MOLECULE"}]
            )
        return things([])

    monkeypatch.setattr(
        openbis,
        "connect",
        lambda: SimpleNamespace(
            url="https://example.org/openbis", get_objects=get_objects
        ),
    )
    substance = openbis.search(identifier="substance-1")["items"][0]
    concept = openbis.search(identifier=substance["parents"][0])["items"][0]
    assert concept["type"] == "MOLECULE"
    assert concept["permId"] == "concept-1"
    assert "parents" in calls[1]["attrs"]
    assert frontend_view_data(concept["url"]) == {"permIdOrIdentifier": "concept-1"}


@pytest.mark.parametrize(
    "kind,row,expected",
    [
        ("objects", {"permId": "record-1"}, {"permIdOrIdentifier": "record-1"}),
        ("datasets", {"code": "data-1"}, {"permIdOrIdentifier": "data-1"}),
        (
            "collections",
            {"permId": "experiment-1", "identifier": "/SPACE/PROJECT/EXPERIMENT"},
            ["/SPACE/PROJECT/EXPERIMENT", False],
        ),
        (
            "objects",
            {"permId": "example + space & percent% / ü"},
            {"permIdOrIdentifier": "example + space & percent% / ü"},
        ),
    ],
)
def test_record_links_use_frontend_compatible_encoding(kind, row, expected):
    result = openbis._links(
        SimpleNamespace(url="https://example.org/openbis"), [row], kind
    )
    url = result[0]["url"]
    assert frontend_view_data(url) == expected
    assert "+" not in url
    assert openbis.repair_record_url(url) == url

    legacy = (
        url.split("?")[0]
        + "?"
        + urlencode(
            {"viewName": openbis.RECORD_VIEWS[kind], "viewData": json.dumps(expected)}
        )
    )
    repaired = openbis.repair_record_url(legacy)
    assert frontend_view_data(repaired) == expected
    # Saved Markdown links and the automatic record list both get repaired.
    rendered = render_text(f"[Record]({legacy})")
    assert html.escape(repaired, quote=True) in rendered


def test_link_repair_preserves_valid_and_unrelated_urls():
    base = "https://example.org/openbis/webapp/eln-lims/"
    valid = (
        base
        + '?viewName=showViewSamplePageFromPermId&viewData={"permIdOrIdentifier":"A+B"}'
    )
    assert openbis.repair_record_url(valid) == valid
    unrelated = "https://example.org/search?query=A+B"
    assert openbis.repair_record_url(unrelated) == unrelated
    malformed = base + "?viewName=showViewSamplePageFromPermId&viewData=not+JSON"
    assert openbis.repair_record_url(malformed) == malformed
    legacy = (
        base
        + "?"
        + urlencode(
            {
                "viewName": "showViewSamplePageFromPermId",
                "viewData": '{"permIdOrIdentifier": "A+B"}',
            }
        )
        + "&hideMenu=true#section"
    )
    repaired = openbis.repair_record_url(legacy)
    assert frontend_view_data(repaired) == {"permIdOrIdentifier": "A+B"}
    assert urlsplit(repaired).netloc == "example.org"
    assert repaired.endswith("&hideMenu=true#section")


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


def test_most_recent_registration_can_precede_latest_edit(monkeypatch):
    records = [
        {
            "permId": "older",
            "identifier": "/S/P/A",
            "registrationDate": "2020-01-01",
            "modificationDate": "2020-04-01",
        },
        {
            "permId": "newer",
            "identifier": "/S/P/B",
            "registrationDate": "2020-03-01",
            "modificationDate": "2020-03-01",
        },
        {"permId": "undated", "identifier": "/S/P/C"},
    ]
    monkeypatch.setattr(
        openbis,
        "connect",
        lambda: SimpleNamespace(
            url="https://example.org/openbis",
            get_experiments=lambda **kw: things(records),
        ),
    )
    assert openbis.recent_activity(limit=1)["items"][0]["permId"] == "older"
    result = openbis.recent_activity(limit=1, date_field="registrationDate")
    assert result["items"][0]["permId"] == "newer"
    assert result["next_offset"] == 1 and result["undated"] == 1
    page = openbis.recent_activity(limit=1, date_field="registrationDate", offset=1)
    assert page["items"][0]["permId"] == "older"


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
    assert not registry.tools["openbis_open_gui"].action
    assert {tool.name for tool in registry.tools.values() if tool.action} <= {
        "openbis_create_stm_result",
        "openbis_create_publication_draft",
    }
    result = registry.call("openbis_open_gui", {"workflow": "export_simulations"})
    assert result["url"].endswith("/3_import_export_simulations.ipynb")
    assert result["tab"] == "Export simulations"
    assert result["prefilled"] is False
    assert "error" in registry.call("openbis_open_gui", {"workflow": "../../bad"})
    assert "error" in registry.call("openbis_search", {"limit": 100000})


def test_raw_mixed_records_keep_multivalues_without_dataframe():
    from aiidalab_ai_assistant.openbis import _records

    raw = {
        "objects": [
            {
                "permId": {"permId": "one"},
                "identifier": {"identifier": "/S/ONE"},
                "type": {"code": "SUBSTANCE"},
                "properties": {"MOLECULES": ["m1", "m2"]},
                "parents": [{"identifier": {"identifier": "/S/PARENT"}}],
            },
            {
                "permId": {"permId": "two"},
                "type": {"code": "CHARGE_ANALYSIS"},
                "properties": {"METHOD_FAMILY": "DMRG", "API_TOKEN": "secret"},
            },
        ]
    }
    rows = _records(raw)
    assert rows[0]["MOLECULES"] == ["m1", "m2"]
    assert rows[0]["parents"] == ["/S/PARENT"]
    assert rows[1]["type"] == "CHARGE_ANALYSIS" and "API_TOKEN" not in rows[1]


def test_raw_record_activity_metadata_is_preserved():
    from aiidalab_ai_assistant.openbis import _records

    row = _records(
        {
            "objects": [
                {
                    "permId": {"permId": "test"},
                    "modifier": {"userId": "test-person"},
                    "modificationDate": 0,
                }
            ]
        }
    )[0]
    assert row["modifier"] == "test-person"
    assert row["modificationDate"] == "1970-01-01T00:00:00+00:00"
