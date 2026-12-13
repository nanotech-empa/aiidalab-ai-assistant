"""Reusable chat panel for the standalone app and scientific applications."""

import asyncio
import html
import json
import threading
import time
from concurrent.futures import Future
from contextlib import suppress
from urllib.parse import parse_qs, urlparse

import ipywidgets as ipw

from .activity import ChatActivity
from .app_feedback import feedback_targets
from .client import AIServiceError
from .codex_client import CodexAppServer, ProviderNotice, find_codex
from .connections import ConnectionStore
from .cscs import ENDPOINT as CSCS_ENDPOINT
from .cscs import CSCSProvider, capabilities, model_note
from .image_drop import ImageDrop
from .images import data_url
from .issue_form import IssueForm
from .openbis import repair_record_url
from .providers import APIProvider
from .rendering import action_history, action_receipt, action_title, render_text
from .service import AssistantService
from .sessions import SessionStore


def openbis_record_links(event):
    """Expose returned record URLs even when a model omits them from its prose."""
    if event["metadata"].get("tool") not in {
        "openbis_search",
        "openbis_recent_activity",
        "openbis_search_materials",
        "openbis_relationships",
        "openbis_directory",
        "openbis_lab_detail",
        "openbis_experiment_overview",
        "openbis_equipment_at",
        "openbis_molecule_preview",
    }:
        return []
    try:
        result = json.loads(event["content"])
    except (TypeError, ValueError):
        return []
    links = []
    if not isinstance(result, dict):
        return []
    rows = list(result.get("items", []))
    if event["metadata"].get("tool") == "openbis_experiment_overview":
        if result.get("experiment"):
            rows.insert(0, result["experiment"])
        rows.extend(result.get("measurement_parents", []))
    for row in rows:
        url = row.get("url", "")
        if not isinstance(url, str) or urlparse(url).scheme != "https":
            continue
        url = repair_record_url(url)
        identifier = row.get("permId") or row.get("identifier") or row.get("code", "")
        name = (
            row.get("NAME")
            or row.get("$NAME")
            or row.get("$name")
            or row.get("name")
            or row.get("code")
        )
        label = f"{name} · {identifier}" if name and name != identifier else identifier
        record_type = row.get("type")
        if isinstance(record_type, str) and record_type:
            label = f"{label or 'Open record'} · {record_type}"
        item = (
            f'<li><a href="{html.escape(url, quote=True)}" target="_blank" '
            f'rel="noopener noreferrer">'
            f"{html.escape(str(label or 'Open record'))}</a></li>"
        )
        links.append((str(row.get("permId") or ""), url, item))
    return links


class AssistantPanel(ipw.VBox):
    def __init__(
        self,
        adapter=None,
        store=None,
        session_id=None,
        apps_url="../",
        apps_root=None,
        autoconnect=True,
        standalone=False,
    ):
        self._owner = threading.get_ident()
        try:
            self._loop = asyncio.get_running_loop()
        except RuntimeError:
            self._loop = None
        self._adapter, self._apps_url, self._apps_root = adapter, apps_url, apps_root
        self._page = "aiidalab-ai-assistant" if standalone else "home"
        if adapter:
            adapter.dispatch = self._dispatch
        self.store = store or SessionStore()
        feedback_landing = False
        if session_id is None:
            from IPython import get_ipython

            shell = get_ipython()
            url = shell.user_ns.get("jupyter_notebook_url", "") if shell else ""
            query = parse_qs(urlparse(url).query)
            session_id = query.get("assistant_session", [None])[0]
            feedback_landing = standalone and query.get("feedback") == ["1"]
        self.service = AssistantService(
            adapter,
            self.store,
            None,
            apps_url,
            apps_root,
            page=self._page,
            review_feedback=self._review_feedback,
        )
        self._codex = None
        self._catalog = []
        self._autoconnect = autoconnect
        self._busy = False
        self._authenticating = False
        self._connected = False
        self._loading = True
        self.provider = ipw.Dropdown(
            description="Provider",
            options=[
                ("ChatGPT / Codex", "codex"),
                ("OpenAI API", "openai"),
                ("Anthropic API", "anthropic"),
                ("CSCS Inference", "cscs"),
            ],
        )
        self.model = ipw.Combobox(
            description="Model", ensure_option=False, layout=ipw.Layout(width="360px")
        )
        self.effort = ipw.Dropdown(
            description="Thinking", options=[("Provider default", "default")]
        )
        self.model.add_class("assistant-model")
        self.effort.add_class("assistant-thinking")
        self.refresh_models = ipw.Button(description="Refresh models", icon="refresh")
        self.model_note = ipw.HTML()
        self.usage = ipw.HTML()
        self.verbose = ipw.Checkbox(
            value=False,
            description="Verbose",
            indent=False,
            tooltip="Show tool details, guidance sources, and model/token metadata",
        )
        from .skill_panel import SkillPanel

        self.skills_panel = SkillPanel(self, show_turn=not standalone)
        self.guidance_note = ipw.HTML(
            "<small>Uses this page’s tools and relevant workflow guides.</small>"
        )
        self.endpoint = ipw.Text(
            description="API URL",
            value="https://api.openai.com/v1",
            layout=ipw.Layout(width="95%"),
        )
        self.api_key = ipw.Password(
            description="API key", placeholder="Enter a key to save this connection"
        )
        self.forget_connection = ipw.Button(description="Forget connection")
        self.connection_note = ipw.HTML()
        self.sign_in = ipw.Button(description="Sign in with ChatGPT")
        self.account_status = ipw.HTML()
        self.connection = ipw.Accordion(
            children=[
                ipw.VBox(
                    [
                        self.sign_in,
                        self.account_status,
                        self.endpoint,
                        self.api_key,
                        self.connection_note,
                        self.forget_connection,
                    ]
                )
            ],
            titles=("Connection",),
            selected_index=None,
        )
        self.sessions = ipw.Dropdown(
            description="Conversation", layout=ipw.Layout(width="65%")
        )
        self.refresh = ipw.Button(
            description="Continue",
            tooltip="Open the selected saved conversation",
        )
        self.new = ipw.Button(description="New chat")
        self.delete_this = ipw.Button(
            description="Delete this chat",
            tooltip="Delete the conversation selected in the list",
            layout=ipw.Layout(width="auto"),
        )
        self.delete_all = ipw.Button(
            description="Delete all chats", layout=ipw.Layout(width="auto")
        )
        self.delete_confirmation = ipw.VBox()
        self.question = ipw.Textarea(
            placeholder="Ask about calculations, apps, or the settings in this view…",
            layout=ipw.Layout(width="100%", height="85px"),
        )
        self.send = ipw.Button(description="Send", button_style="primary")
        self.stop = ipw.Button(description="Stop", disabled=True)
        self.status = ChatActivity()
        self.settings_status = ipw.HTML() if standalone else self.status
        self.transcript = ipw.HTML(
            layout=ipw.Layout(max_height="420px", overflow="auto")
        )
        self.transcript.add_class("assistant-transcript")
        self.image_drop = ImageDrop()
        self.actions = ipw.VBox()
        self.correction_button = ipw.Button(
            description="Suggest a memory correction", layout=ipw.Layout(width="auto")
        )
        self.correction_output = ipw.VBox()
        self.feedback_button = ipw.Button(description="Give app feedback")
        self.feedback_output = ipw.VBox()
        history = ipw.HBox(
            [self.sessions, self.refresh, self.new],
            layout=ipw.Layout(flex_flow="row wrap"),
        )
        delete = ipw.HBox([self.delete_this, self.delete_all])
        settings = [
            ipw.HBox(
                [self.provider, self.model, self.effort, self.refresh_models],
                layout=ipw.Layout(flex_flow="row wrap"),
            ),
            self.connection,
            self.model_note,
            self.verbose,
            self.guidance_note,
            self.skills_panel,
        ]
        chat = [
            self.usage,
            self.transcript,
            self.actions,
            self.status,
            self.image_drop,
            self.question,
            ipw.HBox([self.send, self.stop]),
            ipw.HBox(
                [self.feedback_button, self.correction_button],
                layout=ipw.Layout(flex_flow="row wrap"),
            ),
            self.feedback_output,
            self.correction_output,
        ]
        self.tabs = None
        if standalone:
            turn_skills = ipw.Accordion(
                children=[self.skills_panel.turn],
                titles=("Skills for this turn",),
                selected_index=None,
            )
            self.tabs = ipw.Tab(
                children=[
                    ipw.VBox([history, turn_skills, *chat]),
                    ipw.VBox(
                        [
                            *settings,
                            self.settings_status,
                            delete,
                            self.delete_confirmation,
                        ]
                    ),
                ],
                titles=("Chat", "Settings"),
                selected_index=0,
            )
            children = [ipw.HTML("<h2>AI Assistant</h2>"), self.tabs]
        else:
            children = [
                ipw.HTML("<h3>AiiDAlab assistant</h3>"),
                history,
                delete,
                self.delete_confirmation,
                *settings,
                *chat,
            ]
        super().__init__(children)
        self.add_class("aiidalab-assistant")
        self._load_settings()
        self._refresh_sessions(preferred=session_id)
        self._render()
        self._loading = False
        self.send.on_click(self._send_question)
        self.stop.on_click(self._stop_request)
        self.refresh.on_click(lambda _: self._select(self.sessions.value))
        self.new.on_click(self._new_chat)
        self.delete_this.on_click(lambda _: self._request_delete(all_chats=False))
        self.delete_all.on_click(lambda _: self._request_delete(all_chats=True))
        self.sessions.observe(self._session_changed, names="value")
        self.verbose.observe(lambda _: self._render(), names="value")
        self.provider.observe(self._provider_changed, names="value")
        self.model.observe(self._model_changed, names="value")
        self.effort.observe(self._save_settings, names="value")
        self.endpoint.observe(self._save_settings, names="value")
        self.endpoint.observe(self._endpoint_changed, names="value")
        self.forget_connection.on_click(self._forget_connection)
        self.refresh_models.on_click(lambda _: self._background(self._fetch_models))
        self.sign_in.on_click(self._start_login)
        self.correction_button.on_click(self._correction)
        self.feedback_button.on_click(self._open_feedback)
        self._attach_selection()
        if feedback_landing:
            self._review_feedback({})
        if autoconnect and self._loop is not None and self.provider.value == "codex":
            self._background(self._fetch_models)

    def _dispatch(self, callback):
        if threading.get_ident() == self._owner:
            return callback()
        if self._loop is None:
            raise RuntimeError("GUI operations need a running notebook event loop")
        future = Future()

        async def execute():
            if future.set_running_or_notify_cancel():
                try:
                    import plumpy

                    # Widget callbacks need their own task/portal: the portal
                    # opened for a notebook cell does not cover call_soon.
                    # Older supported AiiDA/plumpy uses its previous loop bridge.
                    run_with_portal = getattr(plumpy, "run_with_portal", None)
                    result = (
                        await run_with_portal(callback)
                        if run_with_portal is not None
                        else callback()
                    )
                    future.set_result(result)
                except BaseException as exc:
                    future.set_exception(exc)

        self._loop.call_soon_threadsafe(lambda: self._loop.create_task(execute()))
        try:
            return future.result(timeout=60)
        except TimeoutError:
            future.cancel()
            raise

    def _background(self, callback):
        output = (
            self.settings_status
            if callback in (self._fetch_models, self._login)
            else self.status
        )

        def run():
            try:
                callback()
            except Exception as exc:
                error = f"<p>{html.escape(str(exc))}</p>"
                self._dispatch(lambda: setattr(output, "value", error))

        threading.Thread(target=run, daemon=True).start()

    def _client(self):
        if self.provider.value == "codex":
            if self._codex is None:
                self._codex = CodexAppServer()
            return self._codex
        provider, endpoint, key = self._dispatch(self._connection_key)
        if provider == "cscs":
            return CSCSProvider(key, endpoint)
        return APIProvider(provider, key, endpoint)

    def _connection_key(self):
        provider, endpoint = self.provider.value, self.endpoint.value
        connections = ConnectionStore(self.store.directory)
        key = self.api_key.value.strip()
        if key:
            connections.save(provider, endpoint, key)
            self.api_key.value = ""
        else:
            # Read each time: forgetting in another app also affects this panel.
            key = connections.get(provider, endpoint)
        self._update_connection()
        return provider, endpoint, key

    def _endpoint_changed(self, _):
        if not self._loading:
            self.api_key.value = ""
            self._update_connection()

    def _forget_connection(self, _=None):
        if self._busy or self.provider.value == "codex":
            return
        ConnectionStore(self.store.directory).forget(
            self.provider.value, self.endpoint.value
        )
        self.api_key.value = ""
        self._update_connection()
        self.settings_status.value = (
            "Connection forgotten for all apps in this instance."
        )

    def _default_endpoint(self):
        return {
            "anthropic": "https://api.anthropic.com/v1",
            "cscs": CSCS_ENDPOINT,
        }.get(self.provider.value, "https://api.openai.com/v1")

    def _load_settings(self):
        settings = self.store.settings(self.service.session_id)
        provider = settings.get("provider")
        if provider is None:
            try:
                find_codex()
            except AIServiceError:
                provider = "openai"
                self.connection.selected_index = 0
            else:
                provider = "codex"
        self.provider.value = provider
        self.model.value = settings.get("model", "")
        self.endpoint.value = settings.get(
            "endpoint",
            self._default_endpoint(),
        )
        effort = settings.get("effort", "default")
        levels = (
            capabilities(self.model.value)["efforts"]
            if self.provider.value == "cscs"
            else ([effort] if effort != "default" else [])
        )
        self.effort.options = [("Provider default", "default")] + [
            (self._effort_label(e), e) for e in levels
        ]
        if effort not in ["default", *levels]:
            effort = "default"
        self.effort.value = effort
        self._update_model_note()
        self._update_connection()

    @staticmethod
    def _effort_label(value):
        return {"enabled": "Thinking on", "disabled": "Thinking off"}.get(value, value)

    def _update_model_note(self):
        self.model_note.value = (
            "<small>" + html.escape(model_note(self.model.value)) + "</small>"
            if self.provider.value == "cscs" and self.model.value
            else ""
        )

    def _update_connection(self):
        codex = self.provider.value == "codex"
        saved = False
        if not codex:
            try:
                saved = bool(
                    ConnectionStore(self.store.directory).get(
                        self.provider.value, self.endpoint.value
                    )
                )
            except ValueError:
                pass  # The user may be editing an incomplete API URL.
        self.endpoint.layout.display = "none" if codex else ""
        self.api_key.layout.display = "none" if codex else ""
        self.sign_in.layout.display = "" if codex else "none"
        self.account_status.layout.display = "" if codex else "none"
        self.forget_connection.layout.display = "none" if codex else ""
        self.forget_connection.disabled = self._busy
        self.connection_note.layout.display = "none" if codex else ""
        self.api_key.placeholder = (
            "Saved key available; enter one to replace it"
            if saved
            else "Enter a key to save this connection"
        )
        self.connection_note.value = (
            "<small>Key saved locally for this provider and API address. "
            "Other apps on this instance reuse it.</small>"
            if saved
            else "<small>Enter this provider's API key, then click Refresh models. "
            "The key is saved outside chat history for use across apps. "
            "For ChatGPT / Codex, run "
            "<code>python install-empa-apps.py --with-codex</code>.</small>"
        )
        self.sign_in.disabled = self._busy or self._authenticating or self._connected
        self.sign_in.description = (
            "ChatGPT connected" if self._connected else "Sign in with ChatGPT"
        )
        self.connection.set_title(
            0,
            "Connection · signed in"
            if codex and self._connected
            else "Connection · saved"
            if saved
            else "Connection",
        )

    def _save_settings(self, _=None):
        if not self._loading:
            choices = {
                "provider": self.provider.value,
                "model": self.model.value,
                "effort": self.effort.value,
                "endpoint": self.endpoint.value,
            }
            self._ensure_session()
            self.store.configure(self.service.session_id, **choices)

    def _provider_changed(self, _):
        if self._loading:
            return
        self._catalog = []
        self._connected = False
        self.account_status.value = ""
        self.api_key.value = ""
        self.model.options = []
        self.model.value = ""
        self.endpoint.value = self._default_endpoint()
        if self.provider.value != "codex":
            self.connection.selected_index = 0
        self._model_changed()
        self._update_connection()
        self._save_settings()

    def _model_changed(self, _=None):
        if self._loading:
            return
        current = self.effort.value
        entry = next((m for m in self._catalog if m["id"] == self.model.value), None)
        levels = entry["efforts"] if entry else []
        if self.provider.value == "cscs":
            levels = capabilities(self.model.value)["efforts"]
        if self.provider.value == "openai" and not levels:
            # The OpenAI /models catalog does not advertise effort support.
            # Send the user's exact selection and surface rejection; never downgrade.
            levels = [
                "none",
                "minimal",
                "low",
                "medium",
                "high",
                "xhigh",
                "max",
                "ultra",
            ]
        self.effort.options = [("Provider default", "default")] + [
            (self._effort_label(e), e) for e in levels
        ]
        self.effort.value = current if current in ["default", *levels] else "default"
        if current != self.effort.value:
            self.settings_status.value = (
                f"<small>{html.escape(current)} is unavailable for this model. "
                "Thinking is set to provider default.</small>"
            )
        self._update_model_note()
        self._save_settings()

    def _fetch_models(self):
        provider = self._dispatch(self._client)
        connection = self._dispatch(lambda: (self.provider.value, self.endpoint.value))
        catalog = provider.models()
        account = (
            bool(provider.account()) if isinstance(provider, CodexAppServer) else None
        )

        def apply():
            if connection != (self.provider.value, self.endpoint.value):
                return
            previous_effort = self.effort.value
            self._catalog = catalog
            self.model.options = [m["id"] for m in catalog]
            if not self.model.value and catalog:
                self.model.value = next(
                    (m["id"] for m in catalog if m.get("default")), catalog[0]["id"]
                )
            self._model_changed()
            if account is not None:
                self._connected = account
                self.account_status.value = (
                    "Signed in" if account else "Sign in to use ChatGPT"
                )
                self._update_connection()
            if previous_effort == self.effort.value:
                self.settings_status.value = (
                    "<small>Model catalog refreshed. Account access is checked "
                    "when a request runs.</small>"
                )

        self._dispatch(apply)

    def _start_login(self, _=None):
        if self._busy or self._authenticating:
            return
        self._authenticating = True
        self._set_busy(True)
        self.stop.disabled = True
        self._background(self._login)

    def _login(self):
        try:
            client = self._dispatch(self._client)
            if not isinstance(client, CodexAppServer):
                raise ValueError("Choose ChatGPT / Codex for browser sign-in")
            if not client.account():
                login = client.start_device_login()
                login_url = html.escape(login["verificationUrl"], quote=True)
                self._dispatch(
                    lambda: setattr(
                        self.account_status,
                        "value",
                        f'<a href="{login_url}" '
                        f'target="_blank">Complete ChatGPT sign-in</a> · '
                        f"code {html.escape(login['userCode'])}",
                    )
                )
                client.wait_for_login(login["loginId"])
            self._fetch_models()
        finally:

            def finished():
                self._authenticating = False
                self._set_busy(False)

            self._dispatch(finished)

    def _refresh_sessions(self, preferred=None):
        loading = self._loading
        self._loading = True
        try:
            rows = dict(self.store.list(include_empty=False))
            current = self.service.session_id
            rows.setdefault(current, "New conversation")
            if preferred and preferred not in rows:
                title = dict(self.store.list()).get(preferred)
                if title is not None:
                    rows[preferred] = title
            selected = preferred or self.sessions.value
            self.sessions.options = [(title, sid) for sid, title in rows.items()]
            self.sessions.value = selected if selected in rows else current
        finally:
            self._loading = loading

    def _session_changed(self, change):
        if not self._loading:
            self.delete_confirmation.children = []
            if change["new"] != self.service.session_id:
                self.status.value = "Press Continue to open the selected conversation."
            else:
                self.status.value = ""

    def _ensure_session(self):
        try:
            self.store.settings(self.service.session_id)
        except ValueError:
            question = self.question.value
            images = list(self.image_drop.images)
            self._new_chat()
            self.question.value = question
            self.image_drop.images = images
            self.image_drop._update()
            self.status.value = (
                "This chat was deleted in another page. A new chat is ready."
            )
            return False
        return True

    def _new_chat(self, _=None):
        if self._busy:
            return
        sid = self.store.create()
        self.store.configure(
            sid,
            provider=self.provider.value,
            model=self.model.value,
            effort=self.effort.value,
            endpoint=self.endpoint.value,
        )
        self._select(sid)

    def _select(self, sid):
        if self._busy or not sid:
            return
        try:
            self.store.select(sid)
        except ValueError:
            self._ensure_session()
            self._refresh_sessions()
            self.status.value = "That conversation was deleted. Choose another chat."
            return
        previous_connection = (self.provider.value, self.endpoint.value)
        self._loading = True
        try:
            self.service = AssistantService(
                self._adapter,
                self.store,
                sid,
                self._apps_url,
                self._apps_root,
                page=self._page,
                review_feedback=self._review_feedback,
            )
            self.skills_panel.turn.value = ()
            self.skills_panel.requested.clear()
            self.skills_panel.catalog = self.service.skills.snapshot()
            self.skills_panel.render()
            self._load_settings()
            if previous_connection != (self.provider.value, self.endpoint.value):
                self.api_key.value = ""
                self._connected = False
                self.account_status.value = ""
                self._catalog = []
                self.model.options = []
                self._update_connection()
            self._refresh_sessions(preferred=sid)
            self.question.value = ""
            self.image_drop.clear()
            self.status.value = ""
            self.actions.children = []
            self.feedback_output.children = []
            self.correction_output.children = []
            self.delete_confirmation.children = []
            self._render()
            self.status.follow += 1
        finally:
            self._loading = False
        if self._catalog:
            self._model_changed()
        self._attach_selection()
        if (
            self._autoconnect
            and self._loop is not None
            and self.provider.value == "codex"
        ):
            self._background(self._fetch_models)

    def _request_delete(self, all_chats):
        if self._busy:
            return
        sid = self.sessions.value
        title = dict(self.store.list()).get(sid, "New conversation")
        scope = (
            "all saved chats in this AiiDAlab instance" if all_chats else f"“{title}”"
        )
        confirm = ipw.Button(description="Delete", button_style="danger")
        cancel = ipw.Button(description="Cancel")

        def remove(_):
            if self._busy:
                return
            try:
                if all_chats:
                    self.store.delete_all()
                else:
                    self.store.delete(sid)
            except (ValueError, RuntimeError) as exc:
                self.status.value = html.escape(str(exc))
                self.delete_confirmation.children = []
                self._refresh_sessions()
                return
            self.delete_confirmation.children = []
            if all_chats or sid == self.service.session_id:
                self._new_chat()
            else:
                self._refresh_sessions(preferred=self.service.session_id)
            self.status.value = "All chats deleted." if all_chats else "Chat deleted."

        confirm.on_click(remove)
        cancel.on_click(lambda _: setattr(self.delete_confirmation, "children", []))
        self.delete_confirmation.children = [
            ipw.HTML(f"Permanently delete {html.escape(scope)}?"),
            ipw.HBox([confirm, cancel]),
        ]

    def _attach_selection(self):
        from .operations import profile_name

        settings = self.store.settings(self.service.session_id)
        if settings.get("profile") and settings["profile"] != profile_name():
            self.status.value = (
                "This conversation belongs to another AiiDA profile. "
                "Start a new chat for this profile."
            )
            return
        selection = settings.get("selection", {})
        if (
            self._adapter
            and selection.get("app") == self._adapter.app_id
            and selection.get("process_uuid")
        ):
            try:
                self._adapter.select_process(selection["process_uuid"])
            except Exception as exc:
                self.status.value = html.escape(str(exc))

    def _render(self):
        chunks = []
        record_links = []
        tool_diagnostics = []
        verbose = self.verbose.value
        self.guidance_note.layout.display = "" if verbose else "none"
        self.usage.layout.display = "" if verbose else "none"

        def show_tool_diagnostics():
            if tool_diagnostics:
                chunks.append(
                    '<details class="assistant-tool-diagnostics">'
                    "<summary>Technical details</summary>"
                    + "".join(tool_diagnostics)
                    + "</details>"
                )
                tool_diagnostics.clear()

        def show_record_links():
            if record_links:
                links = list(dict.fromkeys(item for _, _, item in record_links))
                listing = "<ul>" + "".join(links) + "</ul>"
                if len(links) > 5:
                    listing = (
                        f"<details><summary>Open in openBIS ({len(links)} records)"
                        "</summary>" + listing + "</details>"
                    )
                else:
                    listing = "<b>Open in openBIS</b>" + listing
                chunks.append(
                    '<div class="assistant-record-links">' + listing + "</div>"
                )
                record_links.clear()

        history = self.store.history(self.service.session_id, limit=-1)
        evidence, completed = action_history(history)
        pending_in_turn = []
        for index, event in enumerate(history):
            if event["role"] == "tool":
                value = evidence.get(index, {})
                if event["metadata"].get("tool") == "published_app_feedback":
                    show_tool_diagnostics()
                    chunks.append(
                        render_text(f"[Created GitHub issue]({value['url']})")
                    )
                    continue
                if value.get("confirmed_action_id"):
                    show_tool_diagnostics()
                    chunks.append(
                        action_receipt(
                            event["metadata"]["tool"],
                            event["metadata"]["arguments"],
                            value["result"],
                        )
                    )
                    continue
                if value.get("status") == "awaiting_confirmation":
                    pending_in_turn.append(value.get("action_id"))
                record_links.extend(openbis_record_links(event))
                if event["metadata"].get(
                    "tool"
                ) == "openbis_molecule_preview" and value.get("preview"):
                    (image,) = self.store.images(
                        self.service.session_id, [value["preview"]]
                    )
                    label = html.escape(
                        f"openBIS molecular preview · {value['dataset_permid']}"
                    )
                    chunks.append(
                        f'<figure><img src="{data_url(image)}" alt="{label}" '
                        f'style="max-width:100%;max-height:320px"><figcaption>{label}</figcaption></figure>'
                    )
                if verbose:
                    chunks.append(
                        "<details><summary>"
                        + html.escape(event["metadata"].get("tool", "Action"))
                        + "</summary><pre>"
                        + html.escape(event["content"])
                        + "</pre></details>"
                    )
                else:
                    if value.get("error") and not value.get("corrected_in_turn"):
                        tool_diagnostics.append(
                            "<p><b>"
                            + html.escape(event["metadata"].get("tool", "Tool"))
                            + "</b></p><div>"
                            + render_text(str(value["error"]))
                            + '</div><pre style="white-space:pre-wrap">'
                            + html.escape(
                                json.dumps(
                                    event["metadata"].get("arguments", {}),
                                    indent=2,
                                    ensure_ascii=False,
                                )
                            )
                            + "</pre>"
                        )
            else:
                show_tool_diagnostics()
                if event["role"] == "user":
                    show_record_links()
                    pending_in_turn.clear()
                meta = event["metadata"]
                role = event["role"]
                label = "You" if role == "user" else role.capitalize()
                style = role if role in {"user", "assistant", "error"} else "notice"
                chunks.append(
                    f'<article class="assistant-message assistant-message-{style}">'
                )
                if verbose and meta.get("model"):
                    label += (
                        f" · {meta['model']} · thinking: "
                        f"{meta.get('effort', 'default')}"
                    )
                record_urls = {}
                if role == "assistant":
                    for permid, url, _ in record_links:
                        if permid:
                            previous = record_urls.setdefault(permid, url)
                            if previous != url:
                                record_urls[permid] = None
                message = (
                    f'<div class="assistant-speaker">{html.escape(label)}</div>'
                    f'<div class="assistant-message-body">'
                    f"{render_text(event['content'], record_urls)}</div>"
                )
                if (
                    event["role"] == "assistant"
                    and pending_in_turn
                    and all(token in completed for token in pending_in_turn)
                ):
                    message = (
                        "<details><summary>Original confirmation request</summary>"
                        + message
                        + "</details>"
                    )
                    pending_in_turn.clear()
                chunks.append(message)
                if event["role"] in {"assistant", "error"}:
                    show_record_links()
                if verbose and meta.get("usage"):
                    chunks.append(
                        "<p><small>"
                        + html.escape(self._usage_text(meta["usage"]))
                        + "</small></p>"
                    )
                if verbose and meta.get("knowledge_sources"):
                    sources = "\n".join(meta["knowledge_sources"])
                    chunks.append(
                        "<details><summary>Git guidance used</summary><pre>"
                        + html.escape(sources)
                        + "</pre></details>"
                    )
                for image in self.store.images(
                    self.service.session_id, event["metadata"].get("images", [])
                ):
                    name = html.escape(image["name"], quote=True)
                    chunks.append(
                        f'<figure style="display:inline-block;margin:8px">'
                        f'<a href="{data_url(image)}" download="{name}" '
                        'title="Download original image">'
                        f'<img src="{data_url(image)}" alt="{name}" '
                        'style="max-width:260px;max-height:200px;object-fit:contain"></a>'
                        f"<figcaption>{name}</figcaption></figure>"
                    )
                chunks.append("</article>")
        show_tool_diagnostics()
        show_record_links()
        self.transcript.value = "".join(chunks)
        recorded = [
            event["metadata"]["usage"]
            for event in history
            if event["metadata"].get("usage")
        ]
        total = sum(u["total_tokens"] for u in recorded)
        self.usage.value = (
            f"<small>Recorded usage in this chat: {total:,} tokens "
            f"({total / 1_000_000:.4f} M). "
            "Only requests with saved usage are included.</small>"
            if recorded
            else ""
        )

    @staticmethod
    def _usage_text(usage):
        partial = " (partial reporting)" if not usage.get("complete") else ""
        return (
            f"Usage{partial}: {usage['input_tokens']:,} input + "
            f"{usage['output_tokens']:,} output = {usage['total_tokens']:,} tokens "
            f"({usage['total_tokens'] / 1_000_000:.4f} M)"
        )

    def _set_busy(self, busy):
        self._busy = busy
        if busy:
            self.status.started_at = time.time()
            self.status.follow += 1
        self.status.busy = busy
        for widget in [
            self.send,
            self.new,
            self.delete_this,
            self.delete_all,
            self.refresh,
            self.sessions,
            self.provider,
            self.model,
            self.effort,
            self.endpoint,
            self.api_key,
            self.refresh_models,
            self.sign_in,
            self.correction_button,
            self.feedback_button,
            self.image_drop,
        ]:
            widget.disabled = busy
        self.stop.disabled = not busy
        self._update_connection()

    def _stop_request(self, _=None):
        self.service.cancel.set()
        self.status.value = (
            "Stop requested. Waiting for the current operation to finish."
        )

    def _send_question(self, _):
        question = self.question.value.strip()
        images = list(self.image_drop.images)
        if (not question and not images) or self._busy:
            return
        if not self._ensure_session():
            self.status.value += " Press Send again to send your message."
            return
        question = question or "Please inspect the attached image."
        try:
            provider = self._client()
            if isinstance(provider, CodexAppServer) and not provider.account():
                self._connected = False
                self.account_status.value = "Sign in to use ChatGPT"
                self.connection.selected_index = 0
                self._update_connection()
                self.status.value = (
                    "Sign in with ChatGPT in Settings → Connection, then retry."
                    if self.tabs is not None
                    else "Sign in with ChatGPT in Connection, then press Send again."
                )
                return
            model, effort = self.model.value, self.effort.value
            if not model:
                raise ValueError("Select a model first")
            if isinstance(provider, CSCSProvider):
                previous_images = any(
                    e["metadata"].get("images")
                    for e in self.store.history(self.service.session_id)
                )
                provider.validate(model, effort, bool(images) or previous_images)
        except Exception as exc:
            self.status.value = html.escape(str(exc))
            return
        self._save_settings()
        self._set_busy(True)
        self.question.value = ""
        self.actions.children = []
        self.status.value = "Thinking…"

        selected_skills = tuple(self.skills_panel.turn.value)

        def answer():
            recorded = False

            def progress(stage):
                def show():
                    nonlocal recorded
                    if not recorded:
                        recorded = True
                        self.image_drop.clear()
                    self._render()
                    self._refresh_sessions()
                    if isinstance(stage, ProviderNotice):
                        label = stage
                    else:
                        label = (stage if self.verbose.value else "Working") + "…"
                    self.status.value = "<small>" + html.escape(label) + "</small>"

                self._dispatch(show)

            try:
                self.service.answer(
                    question,
                    provider,
                    model,
                    effort,
                    progress,
                    images=images,
                    **({"skills": selected_skills} if selected_skills else {}),
                )

                def after_answer():
                    self.status.value = ""
                    self.skills_panel.turn.value = ()
                    for event in reversed(self.store.history(self.service.session_id)):
                        if event["role"] == "user":
                            break
                        if event["metadata"].get("tool") == "find_user_skill":
                            row = json.loads(event["content"])
                            if row.get("installed") is False:
                                self.skills_panel.offer(row["id"])
                                if self.tabs is not None:
                                    self.tabs.selected_index = 1
                                break

                self._dispatch(after_answer)
            finally:

                def finished():
                    if not recorded:
                        self.question.value = question
                    self._set_busy(False)
                    self._render()
                    self._refresh_sessions()
                    self._show_actions()

                self._dispatch(finished)

        self._background(answer)

    def _show_actions(self):
        widgets = []
        service = self.service
        for token, (name, args) in service.registry.pending.items():
            tool = service.registry.tools[name]
            try:
                details = tool.describe(**args) if tool.describe else args
            except Exception as exc:
                widgets.append(ipw.HTML(html.escape(str(exc))))
                continue
            button = ipw.Button(
                description=action_title(name, args, details),
                button_style="danger"
                if name == "control_process" and args.get("action") == "kill"
                else "primary",
                layout=ipw.Layout(width="auto"),
            )

            def execute(_, token=token, button=button):
                if button.disabled or self._busy or self.service is not service:
                    return
                button.disabled = True
                self._set_busy(True)
                self.stop.disabled = True
                self.status.value = "Applying the confirmed action…"

                def work():
                    message = ""
                    try:
                        service.approve(token)
                    except Exception as exc:
                        message = html.escape(str(exc))

                    def finished():
                        self._set_busy(False)
                        self.status.value = message
                        self._render()
                        self._show_actions()

                    self._dispatch(finished)

                self._background(work)

            button.on_click(execute)
            widgets.extend(
                [
                    ipw.HTML(
                        "<details><summary>Review details</summary>"
                        "<pre style='white-space:pre-wrap'>"
                        + html.escape(json.dumps(details, indent=2))
                        + "</pre></details>"
                    ),
                    button,
                ]
            )
        self.actions.children = widgets

    def _open_feedback(self, _):
        app_id = getattr(self._adapter, "app_id", self._page)
        self._review_feedback({"app_id": app_id})

    def _review_feedback(self, draft):
        def show():
            sid = self.service.session_id

            def record(url):
                # Another page may have deleted this conversation during publication.
                with suppress(ValueError):
                    self.store.append(
                        sid,
                        "tool",
                        json.dumps({"url": url}),
                        tool="published_app_feedback",
                    )

            form = IssueForm(
                feedback_targets(self._apps_root),
                draft,
                self._background,
                self._dispatch,
                record,
            )
            self.feedback_output.children = (form,)

        self._dispatch(show)

    def _correction(self, _):
        from .feedback import prepare_draft, publish_draft
        from .tools import ToolRegistry

        correction = ipw.Textarea(
            description="Correction",
            layout=ipw.Layout(width="100%", height="140px"),
            style={"description_width": "90px"},
        )
        evidence = ipw.Textarea(
            description="Evidence",
            layout=ipw.Layout(width="100%", height="110px"),
            style={"description_width": "90px"},
        )
        preview = ipw.Textarea(
            disabled=True, layout=ipw.Layout(width="100%", height="230px")
        )
        prepare = ipw.Button(description="Prepare memory diff")
        publish = ipw.Button(description="Open draft PR", disabled=True)
        status = ipw.HTML()
        draft = {}

        def prepare_clicked(_):
            events = self.store.history(self.service.session_id)
            questions = [e["content"] for e in events if e["role"] == "user"]
            answers = [e["content"] for e in events if e["role"] == "assistant"]
            if not questions or not answers or not correction.value.strip():
                status.value = "Ask a question first, then enter a correction."
                return
            provider = self._client()
            model, effort = self.model.value, self.effort.value
            corrected, source = correction.value, evidence.value
            prepare.disabled = publish.disabled = True
            draft.clear()
            preview.value = ""
            status.value = "Checking GitHub access and preparing the memory proposal…"
            self._set_busy(True)

            def work():
                try:

                    def generate(prompt):
                        return provider.answer(
                            "Curate the supplied correction. Return JSON only.",
                            [{"role": "user", "content": prompt}],
                            ToolRegistry(),
                            model,
                            effort,
                        )["text"]

                    result = prepare_draft(
                        questions[-1],
                        answers[-1],
                        corrected,
                        source,
                        generate=generate,
                    )
                    draft["value"] = result

                    def show():
                        preview.value = result.diff
                        publish.disabled = False
                        status.value = "Review this diff before opening its draft PR."

                    self._dispatch(show)
                except Exception as exc:
                    message = html.escape(str(exc))
                    self._dispatch(lambda: setattr(status, "value", message))
                finally:
                    self._dispatch(lambda: setattr(prepare, "disabled", False))
                    self._dispatch(lambda: self._set_busy(False))

            self._background(work)

        def publish_clicked(_):
            publish.disabled = True

            def work():
                url = publish_draft(draft["value"])
                self._dispatch(
                    lambda: setattr(status, "value", render_text(f"[Draft PR]({url})"))
                )

            self._background(work)

        prepare.on_click(prepare_clicked)
        publish.on_click(publish_clicked)
        self.correction_output.children = [
            correction,
            evidence,
            prepare,
            preview,
            publish,
            status,
        ]

    def close(self):
        if hasattr(self, "service"):
            self.service.cancel.set()
        if getattr(self, "_codex", None):
            self._codex.close()
        if hasattr(self, "image_drop"):
            self.image_drop.close()
        if hasattr(self, "status"):
            self.status.close()
        super().close()
