"""Memory proposals must work in notebook environments without publishing."""

import json
import os
import sys
from types import SimpleNamespace

import pytest

from aiidalab_ai_assistant import feedback
from aiidalab_ai_assistant.panel import AssistantPanel
from aiidalab_ai_assistant.sessions import SessionStore


def test_permission_check_disables_notebook_colors_only_for_child(monkeypatch):
    monkeypatch.setenv("CLICOLOR", "1")
    monkeypatch.setenv("CLICOLOR_FORCE", "1")
    monkeypatch.setenv("FORCE_COLOR", "1")
    monkeypatch.setenv("GH_FORCE_TTY", "120")
    monkeypatch.delenv("NO_COLOR", raising=False)
    inherited = dict(os.environ)
    calls = []
    monkeypatch.setattr(feedback.shutil, "which", lambda _: sys.executable)

    def run(args, **kwargs):
        calls.append(args)
        env = kwargs["env"]
        assert env["NO_COLOR"] == "1"
        assert env["CLICOLOR_FORCE"] == env["FORCE_COLOR"] == "0"
        assert "GH_FORCE_TTY" not in env
        data = json.dumps({"viewerPermission": "ADMIN", "nameWithOwner": feedback.REPO})
        # Model gh's output under the observed notebook environment.
        output = data if env["NO_COLOR"] else "\x1b[1m" + data + "\x1b[0m"
        return SimpleNamespace(returncode=0, stdout=output, stderr="")

    monkeypatch.setattr(feedback.subprocess, "run", run)
    permission, _ = feedback.github_permission()
    assert permission == "ADMIN"
    assert [args[1:3] for args in calls] == [["auth", "status"], ["repo", "view"]]
    assert dict(os.environ) == inherited


@pytest.mark.parametrize(
    "output, expected",
    [
        ("", "unreadable permission data"),
        ("\x1b[1m{}\x1b[0m", "unreadable permission data"),
        ("[]", "did not return permissions"),
        (
            '{"viewerPermission":"ADMIN","nameWithOwner":"other/repo"}',
            "did not return permissions",
        ),
        (
            json.dumps({"viewerPermission": "READ", "nameWithOwner": feedback.REPO}),
            "do not have permission",
        ),
    ],
)
def test_bad_permission_output_is_not_mislabeled_as_auth_failure(
    monkeypatch, output, expected
):
    monkeypatch.setattr(feedback.shutil, "which", lambda _: sys.executable)
    monkeypatch.setattr(feedback, "_run", lambda *args, **kwargs: output)
    permission, message = feedback.github_permission()
    assert permission not in feedback.ALLOWED_PERMISSIONS
    assert expected in message


def test_correction_form_reports_failure_and_preserves_input(tmp_path, monkeypatch):
    panel = AssistantPanel(store=SessionStore(tmp_path), autoconnect=False)
    try:
        panel.store.append(
            panel.service.session_id, "user", "What is a revision conflict?"
        )
        panel.store.append(
            panel.service.session_id, "assistant", "A manual edit occurred."
        )
        monkeypatch.setattr(panel, "_client", lambda: object())
        monkeypatch.setattr(panel, "_background", lambda callback: callback())

        def fail(*args, **kwargs):
            raise PermissionError("GitHub returned unreadable permission data.")

        monkeypatch.setattr(feedback, "prepare_draft", fail)
        panel._correction(None)
        correction, evidence, prepare, preview, publish, status = (
            panel.correction_output.children
        )
        correction.value = "Assistant operations can also change the revision."
        evidence.value = "The app hashes its current settings."
        assert correction.layout.width == evidence.layout.width == "100%"
        prepare.click()
        assert "unreadable permission data" in status.value
        assert correction.value == "Assistant operations can also change the revision."
        assert evidence.value == "The app hashes its current settings."
        assert not prepare.disabled
        assert publish.disabled and not preview.value
        assert not panel._busy
    finally:
        panel.close()


def test_prepare_uses_selected_model_without_publishing_and_invalidates_old_draft(
    tmp_path, monkeypatch
):
    from aiidalab_ai_assistant.cscs import KIMI

    repo = tmp_path / "memory-repo"
    memory = repo / "aiidalab-user-support/memory"
    topic = memory / "topics/support.md"
    topic.parent.mkdir(parents=True)
    topic.write_text("# Support\n\nRead current app state.\n")
    monkeypatch.setattr(feedback, "LOCAL_REPO", repo)
    monkeypatch.setattr(feedback, "MEMORY", memory)
    monkeypatch.setattr(feedback, "github_permission", lambda: ("WRITE", "Authorized"))
    monkeypatch.setattr(
        feedback, "publish_draft", lambda _: pytest.fail("Preparation must not publish")
    )
    calls = []

    class Provider:
        def answer(self, instructions, messages, registry, model, effort):
            calls.append((model, effort))
            assert not registry.tools
            if len(calls) > 1:
                raise RuntimeError("Simulated provider failure")
            return {
                "text": json.dumps(
                    {
                        "topic": "aiidalab-user-support/memory/topics/support.md",
                        "revised": topic.read_text()
                        + "\nBoth GUI and assistant edits change revisions.\n",
                        "summary": "Clarify revision conflicts",
                        "needs_new_topic": False,
                    }
                )
            }

    panel = AssistantPanel(store=SessionStore(tmp_path / "chats"), autoconnect=False)
    try:
        panel.provider.value = "cscs"
        panel.model.value = KIMI
        panel.effort.value = "default"
        panel.store.append(panel.service.session_id, "user", "What changed?")
        panel.store.append(panel.service.session_id, "assistant", "A manual edit.")
        monkeypatch.setattr(panel, "_client", lambda: Provider())
        monkeypatch.setattr(panel, "_background", lambda callback: callback())
        panel._correction(None)
        correction, evidence, prepare, preview, publish, status = (
            panel.correction_output.children
        )
        correction.value = "An assistant edit can also change the revision."
        evidence.value = "Verified in the adapter."
        prepare.click()
        assert calls == [(KIMI, "default")]
        assert "+Both GUI and assistant edits" in preview.value
        assert not publish.disabled
        assert topic.read_text() == "# Support\n\nRead current app state.\n"
        prepare.click()
        assert not preview.value and publish.disabled
        assert "Simulated provider failure" in status.value
        assert correction.value == "An assistant edit can also change the revision."
        assert not panel._busy
    finally:
        panel.close()
