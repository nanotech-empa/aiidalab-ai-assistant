"""Editable feedback form shared by manual reports and assistant drafts."""

import html
import shutil
import subprocess

import ipywidgets as ipw

from .app_feedback import KINDS, browser_link, github_login, publish_issue


class IssueForm(ipw.VBox):
    def __init__(self, targets, draft, background, dispatch, on_published=None):
        width = ipw.Layout(width="100%")
        self.app = ipw.Dropdown(
            description="App",
            options=[("Choose an app", "")]
            + [
                (f"{name} ({key})" if name != key else name, key)
                for key, (name, _) in targets.items()
            ],
            value=draft.get("app_id") if draft.get("app_id") in targets else "",
        )
        self.kind = ipw.Dropdown(
            description="Issue type",
            options=[("Choose an issue type", "")]
            + [(label, key) for key, label in KINDS.items()],
            value=draft.get("kind", ""),
        )
        self.title = ipw.Text(
            description="Title", value=draft.get("title", ""), layout=width
        )
        self.body = ipw.Textarea(
            description="Description",
            value=draft.get("body", ""),
            layout=ipw.Layout(width="100%", height="130px"),
        )
        self.destination = ipw.HTML()
        self.browser = ipw.HTML()
        self.status = ipw.HTML()
        self.publish = ipw.Button(
            description="Use notebook GitHub login", layout=ipw.Layout(width="auto")
        )
        self.cancel = ipw.Button(description="Close")
        self.account = ""
        self.working = False
        self.closed = False
        self.targets = targets
        self.background = background
        self.dispatch = dispatch
        self.on_published = on_published
        self.has_cli = bool(shutil.which("gh"))
        super().__init__(
            [
                self.app,
                self.kind,
                self.title,
                self.body,
                self.destination,
                self.browser,
                ipw.HBox([self.publish, self.cancel]),
                self.status,
            ]
        )
        self.cancel.on_click(self._close_form)
        self.publish.on_click(self._submit)
        for widget in (self.app, self.kind, self.title, self.body):
            widget.observe(self._update, names="value")
        self._update()

    def _close_form(self, _):
        self.closed = True
        self.children = ()

    def _payload(self):
        return (
            f"[{KINDS[self.kind.value]}] {self.title.value.strip()}",
            self.body.value.strip(),
        )

    def _update(self, _=None):
        repo = self.targets.get(self.app.value, ("", ""))[1]
        self.destination.value = (
            f"GitHub repository: <b>{html.escape(repo)}</b>" if repo else ""
        )
        body = self.body.value.strip()
        valid = (
            bool(repo and self.kind.value and self.title.value.strip() and body)
            and len(self.title.value.strip()) <= 200
            and len(body) <= 60000
        )
        self.publish.layout.display = "" if self.has_cli else "none"
        self.publish.disabled = not valid or self.working or self.closed
        self.browser.value = ""
        if self.working or self.closed:
            return
        if len(self.title.value.strip()) > 200 or len(body) > 60000:
            self.browser.value = (
                "Title limit: 200 characters. Description limit: 60,000 characters."
            )
        elif valid:
            url, label = browser_link(repo, *self._payload())
            self.browser.value = (
                f'<a target="_blank" rel="noopener noreferrer" '
                f'href="{html.escape(url, quote=True)}">{label}</a>'
            )

    def _submit(self, _):
        if self.publish.disabled or self.closed or self.working:
            return
        self.working = True
        repo = self.targets[self.app.value][1]
        title, body = self._payload()
        author = self.account
        for widget in (self.app, self.kind, self.title, self.body, self.cancel):
            widget.disabled = True
        self._update()
        self.status.value = "Publishing…" if author else "Checking GitHub login…"

        def work():
            url = login = error = ""
            try:
                if author:
                    url = publish_issue(repo, title, body, author)
                else:
                    login = github_login()
            except (
                OSError,
                subprocess.SubprocessError,
                ValueError,
                KeyError,
                RuntimeError,
            ) as exc:
                error = str(exc)

            def finish():
                self.working = False
                if url:
                    self.closed = True
                    self.status.value = (
                        f'Created <a target="_blank" rel="noopener noreferrer" '
                        f'href="{html.escape(url, quote=True)}">{html.escape(url)}</a>'
                    )
                    self.children = (self.status,)
                    if self.on_published:
                        self.on_published(url)
                    return
                if error and author:
                    self.has_cli = False
                    self.status.value = (
                        f"GitHub did not confirm publication. Check "
                        f'<a target="_blank" rel="noopener noreferrer" '
                        f'href="https://github.com/{repo}/issues">existing issues</a> '
                        f"before retrying. {html.escape(error)}"
                    )
                elif error:
                    self.has_cli = False
                    self.status.value = (
                        "Notebook GitHub login unavailable. Use the browser link."
                    )
                else:
                    self.account = login
                    self.publish.description = f"Publish as {login}"
                    self.status.value = ""
                for widget in (self.app, self.kind, self.title, self.body, self.cancel):
                    widget.disabled = False
                self._update()

            self.dispatch(finish)

        self.background(work)
