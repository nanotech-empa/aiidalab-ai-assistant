"""Single-chat interface for the support assistant."""

import html
import threading

import ipywidgets as ipw

from .client import AIServiceError, ResponsesClient, ServiceConfig
from .codex_client import CodexAppServer
from .context import retrieve
from .feedback import github_permission, prepare_draft, publish_draft
from .diagnostics import collect_process_evidence, extract_process_identifier
from .local_context import collect_local_context
from .prompts import SYSTEM_PROMPT


class SupportAssistantApp(ipw.VBox):
    def __init__(self):
        self._codex = None
        self._history = []
        self.sign_in = ipw.Button(description="Sign in with ChatGPT", button_style="primary")
        self.auth_status = ipw.HTML("<small>Checking Codex sign-in…</small>")
        self.device_login = ipw.HTML()
        self.use_api = ipw.Checkbox(description="Use API/custom service instead", value=False)
        self.api_key = ipw.Password(description="API key", placeholder="Not stored")
        self.model = ipw.Text(description="Model", value="gpt-5")
        self.base_url = ipw.Text(description="API URL", value="https://api.openai.com/v1")
        self.question = ipw.Textarea(
            description="Message",
            placeholder="Ask how an app works, request parameter guidance, or describe a failed or paused calculation…",
            layout=ipw.Layout(width="100%", height="120px"),
            style={"description_width": "80px"},
        )
        self.ask_button = ipw.Button(description="Send", button_style="primary", disabled=True)
        self.clear_button = ipw.Button(description="New conversation")
        self.status = ipw.HTML()
        self.answer = ipw.HTML()
        self.correct_button = ipw.Button(description="Suggest a correction", disabled=True)
        self.correction = ipw.Textarea(description="Correction", layout=ipw.Layout(width="100%", height="90px"))
        self.correction_evidence = ipw.Textarea(description="Evidence", placeholder="Documentation link or reproducible observation", layout=ipw.Layout(width="100%", height="70px"))
        self.prepare_correction = ipw.Button(description="Prepare memory diff", button_style="info")
        self.publish_correction = ipw.Button(description="Open draft PR", button_style="success", disabled=True)
        self.correction_status = ipw.HTML()
        self.correction_diff = ipw.Textarea(description="Diff", disabled=True, layout=ipw.Layout(width="100%", height="260px"))
        self._memory_draft = None
        self.sign_in.on_click(self._start_sign_in)
        self.ask_button.on_click(self._ask)
        self.clear_button.on_click(self._clear)
        self.correct_button.on_click(self._show_correction)
        self.prepare_correction.on_click(self._prepare_correction)
        self.publish_correction.on_click(self._publish_correction)
        self.use_api.observe(self._connection_changed, names="value")
        advanced = ipw.Accordion(
            children=[ipw.VBox([self.use_api, self.api_key, self.model, self.base_url])],
            titles=("Advanced: API key or custom AI service",), selected_index=None,
        )
        self.correction_panel = ipw.Accordion(children=[ipw.VBox([self.correction, self.correction_evidence, ipw.HBox([self.prepare_correction, self.publish_correction]), self.correction_status, self.correction_diff])], titles=("Teach the shared support memory",), selected_index=None)
        super().__init__([
            ipw.HTML("<h2>AiiDAlab AI Support <small>prototype</small></h2>"),
            ipw.HTML("<p>Ask naturally about apps, parameters, or calculations. Process diagnosis is read-only and detected from your message.</p>"),
            ipw.HBox([self.sign_in, self.auth_status]), self.device_login, advanced,
            self.question, ipw.HBox([self.ask_button, self.clear_button]),
            self.status, self.answer, self.correct_button, self.correction_panel,
        ])
        threading.Thread(target=self._initialize_codex, daemon=True).start()

    def _initialize_codex(self):
        try:
            self._codex = CodexAppServer()
            self._show_account(self._codex.account())
        except (AIServiceError, OSError) as exc:
            self.auth_status.value = f"<span style='color:#b00'>{html.escape(str(exc))}</span>"

    def _show_account(self, account):
        if account:
            plan = account.get("planType") or account.get("type") or "ChatGPT"
            self.auth_status.value = f"<span style='color:#176b2c'>Signed in ({html.escape(str(plan))})</span>"
            self.sign_in.description = "Signed in"
            self.sign_in.disabled = True
            self.device_login.value = ""
            self.ask_button.disabled = False
        else:
            self.auth_status.value = "<small>Not signed in</small>"
            self.sign_in.disabled = False
            self.ask_button.disabled = not self.use_api.value

    def _start_sign_in(self, _):
        if not self._codex:
            self.auth_status.value = "<span style='color:#b00'>Codex is still starting.</span>"
            return
        self.sign_in.disabled = True
        try:
            login = self._codex.start_device_login()
            url = html.escape(login["verificationUrl"], quote=True)
            code = html.escape(login["userCode"])
            self.device_login.value = (
                "<div style='padding:1em;border:1px solid #bbb'>"
                f"Open <a href='{url}' target='_blank' rel='noopener'><strong>{url}</strong></a> "
                f"and enter code <code style='font-size:1.2em'>{code}</code>.</div>"
            )
            self.auth_status.value = "<em>Waiting for browser confirmation…</em>"
            threading.Thread(target=self._finish_sign_in, args=(login["loginId"],), daemon=True).start()
        except (AIServiceError, KeyError) as exc:
            self.auth_status.value = f"<span style='color:#b00'>{html.escape(str(exc))}</span>"
            self.sign_in.disabled = False

    def _finish_sign_in(self, login_id):
        try:
            self._codex.wait_for_login(login_id)
            self._show_account(self._codex.account())
        except AIServiceError as exc:
            self.auth_status.value = f"<span style='color:#b00'>{html.escape(str(exc))}</span>"
            self.sign_in.disabled = False

    def _connection_changed(self, change):
        self.ask_button.disabled = not change["new"] and (
            not self._codex or not self._codex.account()
        )

    def _ask(self, _):
        question = self.question.value.strip()
        if not question:
            self.status.value = "<span style='color:#b00'>Please enter a message.</span>"
            return
        self.ask_button.disabled = True
        threading.Thread(target=self._answer, args=(question,), daemon=True).start()

    def _answer(self, question):
        try:
            evidence = ""
            if identifier := extract_process_identifier(question):
                self.status.value = f"<em>Reading process {html.escape(identifier)}…</em>"
                evidence = collect_process_evidence(identifier)
            host_context = collect_local_context(question)
            if host_context:
                evidence = f"{evidence}\n\n{host_context}".strip()
            memory = retrieve(f"{question}\n{evidence}")
            prompt = (
                f"{SYSTEM_PROMPT}\n\nThere are no UI modes: infer the intent from the message. "
                "The host supplied any safe local evidence it could collect. Do not invoke shell "
                "tools; answer from that evidence, general knowledge, and memory.\n\n"
                f"User message:\n{question}\n\n"
                f"Local read-only evidence:\n{evidence or 'None collected.'}\n\n"
                f"Relevant curated memory:\n{memory}"
            )
            self.status.value = "<em>Asking the assistant…</em>"
            if self.use_api.value:
                response = ResponsesClient(ServiceConfig(
                    self.api_key.value, self.model.value, self.base_url.value
                )).ask(SYSTEM_PROMPT, prompt)
            else:
                if not self._codex:
                    raise AIServiceError("Codex is not ready.")
                response = self._codex.ask(prompt)
            self._history.append((question, response))
            self.correct_button.disabled = False
            self.answer.value = self._render_history()
            self.question.value = ""
            self.status.value = "<small>Answer grounded in read-only AiiDA evidence and support memory.</small>"
        except (AIServiceError, OSError, ValueError) as exc:
            self.status.value = f"<span style='color:#b00'>{html.escape(str(exc))}</span>"
        finally:
            self.ask_button.disabled = False

    def _render_history(self):
        return "".join(
            "<div style='margin:1em 0;padding:1em;border-left:4px solid #1976d2'>"
            f"<strong>You:</strong> {html.escape(question)}<hr>"
            f"<div style='white-space:pre-wrap'>{html.escape(answer)}</div></div>"
            for question, answer in self._history
        )

    def _show_correction(self, _):
        permission, message = github_permission()
        self.correction_panel.selected_index = 0
        color = "#176b2c" if permission in {"WRITE", "MAINTAIN", "ADMIN"} else "#b00"
        self.correction_status.value = f"<span style='color:{color}'>{html.escape(message)}</span>"
        self.prepare_correction.disabled = permission not in {"WRITE", "MAINTAIN", "ADMIN"}

    def _prepare_correction(self, _):
        if not self._history or not self.correction.value.strip():
            self.correction_status.value = "<span style='color:#b00'>Enter the correction first.</span>"
            return
        self.prepare_correction.disabled = True
        self.correction_status.value = "<em>Curating the appropriate memory topic…</em>"
        threading.Thread(target=self._prepare_correction_worker, daemon=True).start()

    def _prepare_correction_worker(self):
        try:
            question, answer = self._history[-1]
            self._memory_draft = prepare_draft(
                question, answer, self.correction.value, self.correction_evidence.value
            )
            self.correction_diff.value = self._memory_draft.diff
            self.publish_correction.disabled = False
            self.correction_status.value = (
                f"<span style='color:#176b2c'>Proposed update to "
                f"{html.escape(self._memory_draft.topic)}. Review the diff before publishing.</span>"
            )
        except (AIServiceError, PermissionError, ValueError) as exc:
            self.correction_status.value = f"<span style='color:#b00'>{html.escape(str(exc))}</span>"
        finally:
            self.prepare_correction.disabled = False

    def _publish_correction(self, _):
        if not self._memory_draft:
            return
        self.publish_correction.disabled = True
        self.correction_status.value = "<em>Creating branch and draft pull request…</em>"
        threading.Thread(target=self._publish_correction_worker, daemon=True).start()

    def _publish_correction_worker(self):
        try:
            url = publish_draft(self._memory_draft)
            safe = html.escape(url, quote=True)
            self.correction_status.value = (
                f"<span style='color:#176b2c'>Draft PR created: "
                f"<a href='{safe}' target='_blank'>{safe}</a></span>"
            )
        except (AIServiceError, PermissionError, OSError) as exc:
            self.correction_status.value = f"<span style='color:#b00'>{html.escape(str(exc))}</span>"
            self.publish_correction.disabled = False

    def _clear(self, _):
        self._history.clear()
        self.question.value = ""
        self.answer.value = ""
        self.status.value = ""
        if self._codex:
            self._codex.new_conversation()
