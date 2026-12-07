import html
import json
import re
import subprocess
from urllib.parse import parse_qs, urlsplit

import pytest

from aiidalab_ai_assistant import app_feedback, issue_form
from aiidalab_ai_assistant.panel import AssistantPanel
from aiidalab_ai_assistant.sessions import SessionStore


@pytest.fixture
def apps(tmp_path):
    root = tmp_path / "apps"
    for name, cfg in {
        "orca": "[metadata]\nname = aiidalab-orca\n",
        "openbis": "[metadata]\nname = aiidalab-openbis\n",
        "model-hamiltonians": "[metadata]\nname = aiidalab-itensor-spectra\n",
        "surfaces": (
            "[metadata]\nurl = https://github.com/other/old\nproject_urls =\n"
            "    Bug Tracker = https://github.com/nanotech-empa/aiidalab-empa-surfaces/issues\n"
        ),
        "other": (
            "[metadata]\nurl = https://github.com/some/repo\nproject_urls =\n"
            "    Issues = https://elsewhere.invalid/issues\n"
        ),
    }.items():
        path = root / name
        path.mkdir(parents=True)
        (path / "setup.cfg").write_text(cfg)
    (root / "orca/pyproject.toml").write_text(
        '[project.urls]\nHome = "https://github.com/nanotech-empa/aiidalab-orca"'
    )
    return root


def test_installed_app_routing(apps):
    targets = app_feedback.feedback_targets(apps)
    assert {key: value[1] for key, value in targets.items()} == {
        "orca": "nanotech-empa/aiidalab-orca",
        "openbis": "nanotech-empa/aiidalab-openbis",
        "surfaces": "nanotech-empa/aiidalab-empa-surfaces",
        "model-hamiltonians": "nanotech-empa/aiidalab-itensor-spectra",
        app_feedback.ASSISTANT_ID: app_feedback.ASSISTANT_REPO,
    }


def test_chat_and_manual_feedback_use_the_same_editable_form(
    apps, tmp_path, monkeypatch
):
    monkeypatch.setattr(issue_form.shutil, "which", lambda _: None)
    panel = AssistantPanel(
        store=SessionStore(tmp_path / "store"),
        apps_root=apps,
        standalone=True,
        autoconnect=False,
    )
    try:
        panel.feedback_button.click()
        (form,) = panel.feedback_output.children
        assert form.app.value == app_feedback.ASSISTANT_ID
        form.title.value = "Export a spectrum"
        form.body.value = "Please add CSV."
        assert form.kind.value == ""
        assert not form.browser.value and form.publish.layout.display == "none"
        assert form.publish.disabled
        args = dict(
            app_id="surfaces",
            kind="feature",
            title="Export a spectrum",
            body="Please add CSV & units.",
        )
        tool = panel.service.registry
        assert tool.call("prepare_app_feedback", dict(args, app_id="someone/else")).get(
            "error"
        )
        assert panel.feedback_output.children == (form,)
        result = tool.call("prepare_app_feedback", args)
        assert result["status"] == "draft" and not tool.pending
        (form,) = panel.feedback_output.children
        assert form.body.value == args["body"]
        assert form.kind.label == "Feature request"
        url = html.unescape(re.search(r'href="([^"]+)"', form.browser.value)[1])
        assert parse_qs(urlsplit(url).query)["title"] == [
            "[Feature request] Export a spectrum"
        ]
        form.app.value = "orca"
        form.kind.value = "bug"
        form.title.value = "Crash #1"
        form.body.value = "A & B\nMüller"
        url = html.unescape(re.search(r'href="([^"]+)"', form.browser.value)[1])
        assert urlsplit(url).path == "/nanotech-empa/aiidalab-orca/issues/new"
        assert parse_qs(urlsplit(url).query) == {
            "title": ["[Bug report] Crash #1"],
            "body": ["A & B\nMüller"],
        }
        form.cancel.click()
        assert not form.children
    finally:
        panel.close()


@pytest.mark.parametrize(
    "kind,label", [("suggestion", "Suggestion"), ("feature", "Feature request")]
)
def test_confirmed_publication_sends_only_reviewed_fields_once(
    monkeypatch, kind, label
):
    posts = []

    def gh(command, **kwargs):
        if "POST" in command:
            posts.append((command, json.loads(kwargs["input"])))
            return subprocess.CompletedProcess(command, 0, '{"number":17}', "")
        return subprocess.CompletedProcess(command, 0, "viewer\n", "")

    monkeypatch.setattr(app_feedback.subprocess, "run", gh)
    monkeypatch.setattr(issue_form.shutil, "which", lambda _: "/bin/gh")

    def immediate(callback):
        return callback()

    form = issue_form.IssueForm(
        {"orca": ("ORCA", "nanotech-empa/aiidalab-orca")},
        dict(app_id="orca", kind=kind, title="Export", body="First draft"),
        immediate,
        immediate,
    )
    form.publish.click()
    assert form.publish.description == "Publish as viewer" and not posts
    form.body.value = "Please export CSV."
    form.publish.click()
    form.publish.click()
    assert len(posts) == 1
    assert "repos/nanotech-empa/aiidalab-orca/issues" in posts[0][0]
    assert posts[0][1] == {"title": f"[{label}] Export", "body": "Please export CSV."}
    assert (
        "https://github.com/nanotech-empa/aiidalab-orca/issues/17" in form.status.value
    )


def test_account_change_aborts_publication(monkeypatch):
    monkeypatch.setattr(app_feedback, "github_login", lambda: "different")
    with pytest.raises(ValueError, match="account changed"):
        app_feedback.publish_issue(
            "nanotech-empa/aiidalab-orca", "Title", "Body", "viewer"
        )


def test_long_browser_draft_remains_available_to_copy():
    title = "[Feature request] Export"
    url, label = app_feedback.browser_link(
        "nanotech-empa/aiidalab-tb", title, "ö" * 2400
    )
    assert urlsplit(url).path.endswith("/issues/new")
    assert parse_qs(urlsplit(url).query) == {"title": [title]}
    assert "copy the description" in label


def test_home_feedback_link_opens_unselected_form_without_a_model(
    apps, tmp_path, monkeypatch
):
    from types import SimpleNamespace

    import IPython

    shell = SimpleNamespace(user_ns={"jupyter_notebook_url": "/start.ipynb?feedback=1"})
    monkeypatch.setattr(IPython, "get_ipython", lambda: shell)
    panel = AssistantPanel(
        store=SessionStore(tmp_path / "history"),
        apps_root=apps,
        standalone=True,
        autoconnect=False,
    )
    try:
        (form,) = panel.feedback_output.children
        assert not form.app.value
        assert not form.title.value and not form.body.value
    finally:
        panel.close()


def test_github_failure_keeps_edited_draft_and_browser_fallback(
    apps, tmp_path, monkeypatch
):
    monkeypatch.setattr(issue_form.shutil, "which", lambda _: "/bin/gh")
    monkeypatch.setattr(issue_form, "github_login", lambda: "viewer")

    def fail(*args):
        raise RuntimeError("Issue tracker disabled")

    monkeypatch.setattr(issue_form, "publish_issue", fail)
    panel = AssistantPanel(
        store=SessionStore(tmp_path / "history"), apps_root=apps, autoconnect=False
    )
    panel._background = lambda callback: callback()
    try:
        panel._review_feedback(
            dict(app_id="orca", kind="bug", title="Crash", body="Steps")
        )
        (form,) = panel.feedback_output.children
        form.publish.click()
        form.publish.click()
        assert "Issue tracker disabled" in form.status.value
        assert form.body.value == "Steps" and "issues/new?" in form.browser.value
        assert form.publish.layout.display == "none"

        monkeypatch.setattr(
            issue_form,
            "publish_issue",
            lambda *args: "https://github.com/nanotech-empa/aiidalab-orca/issues/3",
        )
        panel._review_feedback(
            dict(app_id="orca", kind="bug", title="Crash", body="Steps")
        )
        (retry,) = panel.feedback_output.children
        retry.publish.click()
        retry.publish.click()
        panel._render()
        assert "aiidalab-orca/issues/3" in panel.transcript.value
    finally:
        panel.close()
