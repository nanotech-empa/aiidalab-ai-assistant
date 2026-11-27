"""Diagnostic evidence uses independent AiiDA storage and never controls jobs."""

import json
import subprocess
from types import SimpleNamespace

import pytest
from aiida import orm
from aiida.common.links import LinkType
from aiida.tools.pytest_fixtures.configuration import (  # noqa: F401
    aiida_config_factory,
    aiida_profile_factory,
)
from plumpy import ProcessState

from aiidalab_ai_assistant import connection_probe, diagnostics
from aiidalab_ai_assistant.operations import search_processes
from aiidalab_ai_assistant.qe import QE_PROCESS_TYPE, qe_link


@pytest.fixture(scope="module")
def profile(aiida_config_factory, aiida_profile_factory, tmp_path_factory):  # noqa: F811
    with aiida_config_factory(tmp_path_factory.mktemp("chat-diagnostics")) as config:
        with aiida_profile_factory(config) as loaded:
            yield loaded


@pytest.fixture
def computer(profile):
    import uuid

    node = orm.Computer(
        label="diagnostic-" + uuid.uuid4().hex,
        hostname="localhost",
        transport_type="core.local",
        scheduler_type="core.direct",
    ).store()
    node.configure()
    return node


def calculation(computer, parent=None):
    node = orm.CalcJobNode(
        computer=computer, process_type="aiida.calculations:core.arithmetic.add"
    )
    if parent:
        node.base.links.add_incoming(
            parent,
            link_type=LinkType.CALL_CALC,
            link_label="step_" + node.uuid.replace("-", ""),
        )
    node.store()
    node.set_process_state(ProcessState.WAITING)
    return node


def test_paused_child_and_finished_history_are_distinguished(computer):
    parent = orm.WorkChainNode(process_type="test.workflow").store()
    parent.set_process_state(ProcessState.WAITING)
    child = calculation(computer, parent)
    child.pause()
    child.set_process_status(
        "Pausing after failed transport task: upload_calculation failed 5 times"
    )
    child.set_checkpoint("private-checkpoint-content")
    child.logger.error(
        "paramiko.ssh_exception.AuthenticationException: Authentication failed."
    )
    before = child.base.attributes.all
    result = diagnostics.inspect_process(parent.uuid)
    json.dumps(result)
    assert result["root_uuid"] == parent.uuid
    state = result["processes"][1]
    assert state["paused"] and state["caller_uuid"] == parent.uuid
    assert state["computer"]["hostname"] == "localhost"
    assert state["checkpoint_available"]
    assert state["observed_error_families"] == ["ssh_authentication"]
    assert not state["transport"]["scheduler_checked_now"]
    assert "private-checkpoint-content" not in json.dumps(result)
    assert orm.load_node(child.uuid).base.attributes.all == before
    child.unpause()
    child.set_process_state(ProcessState.FINISHED)
    child.set_exit_status(0)
    refreshed = diagnostics.inspect_process(child.uuid)["processes"][0]
    assert refreshed["finished_ok"] and not refreshed["paused"]
    assert refreshed["observed_error_families"] == ["ssh_authentication"]
    assert refreshed["recent_logs"][0]["time"]


def test_node_budget_prioritizes_unfinished_children_and_reports_limits(computer):
    parent = orm.WorkChainNode(process_type="test.workflow").store()
    parent.set_process_state(ProcessState.WAITING)
    blocked = calculation(computer, parent)
    blocked.pause()
    for _ in range(4):
        done = calculation(computer, parent)
        done.set_process_state(ProcessState.FINISHED)
        done.set_exit_status(0)
    result = diagnostics.inspect_process(parent.uuid, max_nodes=2)
    assert len(result["processes"]) == 2
    assert result["processes"][1]["uuid"] == blocked.uuid
    assert result["truncated"]
    assert result["processes"][0]["child_count"] == 5
    with pytest.raises(ValueError, match="data node"):
        diagnostics.inspect_process(orm.Int(2).store().uuid)
    with pytest.raises(ValueError):
        diagnostics.inspect_process(parent.uuid, max_nodes=0)


def test_recent_logs_are_bounded_and_banner_is_not_authentication(computer):
    node = calculation(computer)
    for i in range(5):
        node.logger.error("long " * 500 + str(i) + " Error reading SSH protocol banner")
    result = diagnostics.inspect_process(str(node.pk), log_limit=2)["processes"][0]
    assert result["observed_error_families"] == ["ssh_connection"]
    assert result["logs_truncated"] and len(result["recent_logs"]) == 2
    assert all(
        x["truncated"] and len(x["message_tail"]) == 1600 for x in result["recent_logs"]
    )
    assert diagnostics._error_signals("Could not resolve hostname daint") == [
        "hostname_resolution"
    ]


def test_no_paused_qe(aiida_config_factory, aiida_profile_factory, tmp_path):  # noqa: F811
    with aiida_config_factory(tmp_path) as config, aiida_profile_factory(config):
        assert search_processes(state="paused", scope="qe_app")["items"] == []


def test_qe_search_and_gui_link_follow_callers_of_paused_calculation(computer):
    root = orm.WorkChainNode(process_type=QE_PROCESS_TYPE).store()
    root.set_process_state(ProcessState.WAITING)
    sub = orm.WorkChainNode(process_type="test.property")
    sub.base.links.add_incoming(root, link_type=LinkType.CALL_WORK, link_label="bands")
    sub.store()
    child = calculation(computer, sub)
    child.pause()
    unrelated = calculation(computer)
    unrelated.pause()
    listing = search_processes(state="paused", scope="qe_app")
    assert [p["pk"] for p in listing["items"]] == [root.pk]
    assert listing["items"][0]["state"] == "waiting"
    assert not listing["items"][0]["paused"]
    app = {"id": "qe", "workflow_pages": {"wizard": {"notebook": "qe.ipynb"}}}
    for key in (root.uuid, child.uuid, str(child.pk)):
        assert (
            qe_link(app, "../", identifier=key)["url"] == f"../qe/qe.ipynb?pk={root.pk}"
        )
    with pytest.raises(ValueError, match="no calling QE"):
        qe_link(app, "../", identifier=str(unrelated.pk))
    child.unpause()
    assert search_processes(state="paused", scope="qe_app")["total"] == 0


def test_qe_failure_links_parent_exit_to_earlier_excepted_child(computer):
    root = orm.WorkChainNode(process_type=QE_PROCESS_TYPE, label="failure test").store()
    root.set_process_state(ProcessState.FINISHED)
    root.set_exit_status(409)
    child = calculation(computer, root)
    child.set_process_state(ProcessState.EXCEPTED)
    child.set_exception("Required BXSF output was missing")
    later = calculation(computer, root)
    later.set_process_state(ProcessState.FINISHED)
    later.set_exit_status(0)
    result = diagnostics.inspect_process(root.uuid, max_nodes=2)
    assert [p["pk"] for p in result["processes"]] == [root.pk, child.pk]
    assert result["processes"][1]["exception_tail"] == child.exception
    items = search_processes(query="failure test", state="failed", scope="qe_app")
    assert [p["pk"] for p in items["items"]] == [root.pk]
    assert child.pk in [p["pk"] for p in search_processes(state="failed")["items"]]


def test_probe_opens_only_configured_transport_and_closes_it(
    computer, profile, monkeypatch
):
    calls = []

    class Transport:
        is_open = True

        def __enter__(self):
            calls.append("open")
            return self

        def __exit__(self, *args):
            calls.append("close")

    monkeypatch.setattr(orm.AuthInfo, "get_transport", lambda _: Transport())
    result = connection_probe.probe(profile.name, computer.uuid)
    assert result["connected"]
    assert calls == ["open", "close"]
    assert not result["scheduler_checked"] and not result["file_transfer_checked"]
    authinfo = computer.get_authinfo(orm.User.collection.get_default())
    authinfo.enabled = False
    disabled = connection_probe.probe(profile.name, computer.uuid)
    assert not disabled["connected"] and calls == ["open", "close"]


def test_connection_check_timeout_and_argument_boundary(monkeypatch):
    identifier = "550e8400-e29b-41d4-a716-446655440000"
    monkeypatch.setattr("aiidalab_ai_assistant.operations.profile_name", lambda: "test")
    calls = []

    def run(args, **kwargs):
        calls.append(args)
        assert args[-2:] == ["test", identifier]
        assert kwargs["timeout"] == 45 and kwargs["stdin"] == subprocess.DEVNULL
        raise subprocess.TimeoutExpired(args, 45)

    monkeypatch.setattr(subprocess, "run", run)
    result = diagnostics.check_computer_connection(identifier)
    assert not result["connected"] and result["error_type"] == "TimeoutExpired"
    with pytest.raises(ValueError):
        diagnostics.check_computer_connection("localhost; unsafe")
    assert len(calls) == 1
    monkeypatch.setattr(
        subprocess, "run", lambda *a, **k: SimpleNamespace(stdout='{"connected":true}')
    )
    assert diagnostics.check_computer_connection(identifier)["connected"]


@pytest.mark.parametrize("transport_type", ["core.ssh", "core.ssh_async"])
def test_ssh_diagnosis_follows_child_computer_and_configured_transport(
    profile, computer, monkeypatch, transport_type
):
    import uuid

    remote = orm.Computer(
        label="lab-cluster-" + uuid.uuid4().hex,
        hostname="login.research.example",
        transport_type=transport_type,
        scheduler_type="core.slurm",
    ).store()
    remote.configure()
    parent = orm.WorkChainNode(process_type="test.workflow").store()
    parent.set_process_state(ProcessState.WAITING)
    local = calculation(computer, parent)
    local.set_process_state(ProcessState.FINISHED)
    local.set_exit_status(0)
    blocked = calculation(remote, parent)
    blocked.pause()
    blocked.logger.error("PermissionDenied: Permission denied for user researcher")
    before = blocked.base.attributes.all
    state = diagnostics.inspect_process(parent.uuid)["processes"]
    affected = next(p for p in state if p["uuid"] == blocked.uuid)
    assert affected["computer"] == {
        "uuid": remote.uuid,
        "label": remote.label,
        "hostname": remote.hostname,
        "transport_type": transport_type,
        "scheduler_type": "core.slurm",
    }
    assert affected["observed_error_families"] == ["ssh_authentication"]
    opened = []

    class Transport:
        is_open = True

        def __enter__(self):
            opened.append("open")
            return self

        def __exit__(self, *args):
            opened.append("close")

    def configured(authinfo):
        assert authinfo.computer.uuid == remote.uuid
        assert authinfo.computer.transport_type == transport_type
        return Transport()

    monkeypatch.setattr(orm.AuthInfo, "get_transport", configured)
    checked = connection_probe.probe(profile.name, affected["computer"]["uuid"])
    assert checked["connected"] and checked["transport_type"] == transport_type
    assert checked["scheduler_type"] == "core.slurm"
    assert opened == ["open", "close"]
    assert orm.load_node(blocked.uuid).base.attributes.all == before


@pytest.mark.parametrize(
    "message,expected",
    [
        ("PermissionDenied: access rejected", ["ssh_authentication"]),
        ("Permission denied for user researcher", ["ssh_authentication"]),
        ("HostKeyNotVerifiable: unknown host", ["ssh_host_key"]),
        ("REMOTE HOST IDENTIFICATION HAS CHANGED", ["ssh_host_key"]),
        ("Permission denied: /scratch/results.dat", []),
        ("Error reading SSH protocol banner", ["ssh_connection"]),
    ],
)
def test_ssh_error_families_do_not_depend_on_site(message, expected):
    assert diagnostics._error_signals(message) == expected
