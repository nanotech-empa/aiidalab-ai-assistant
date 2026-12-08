"""Notebook-independent conversation service; adapters supply the active GUI."""

import json
import re
import threading

from .app_feedback import register_feedback
from .context import retrieve
from .images import data_url
from .openbis import register_openbis
from .operations import profile_name, register_common
from .prompts import SYSTEM_PROMPT
from .sessions import SessionStore
from .skill_catalog import SkillCatalog
from .tools import ToolRegistry
from .transfer import register_transfer
from .user_skills import register_skills, skill_context
from .workflow_guides import register_workflow_guides, workflow_context


class AssistantService:
    def __init__(
        self,
        adapter=None,
        store=None,
        session_id=None,
        apps_url="../",
        apps_root=None,
        *,
        page="home",
        review_feedback=None,
    ):
        self.store = store or SessionStore()
        self.session_id = session_id or self.store.create()
        self.adapter = adapter
        self.page = page
        self.cancel = threading.Event()
        self.registry = ToolRegistry(self._audit)
        register_common(self.registry, self.store, self.session_id, apps_url, apps_root)
        register_feedback(self.registry, apps_root, review_feedback)
        register_openbis(
            self.registry,
            save_preview=lambda name, data: self.store.save_preview(
                self.session_id, name, data
            ),
        )
        register_transfer(self.registry, self.store, self.session_id, adapter)
        register_workflow_guides(self.registry)
        self.skills = SkillCatalog(self.store.directory)
        register_skills(self.registry, self.skills)
        if adapter:
            adapter.register(self.registry)

    def _audit(self, name, args, result):
        self.store.append(
            self.session_id, "tool", json.dumps(result), tool=name, arguments=args
        )

    def answer(
        self,
        question,
        provider,
        model,
        effort="default",
        progress=None,
        images=(),
        skills=(),
    ):
        sid = self.session_id
        self.cancel.clear()
        with self.store.turn(sid):
            profile = profile_name()
            saved = self.store.settings(sid)
            if saved.get("profile") not in (None, profile):
                raise ValueError(
                    (
                        "This conversation belongs to another AiiDA profile. "
                        "Start a new conversation."
                    )
                )
            self.store.configure(sid, profile=profile)
            self.registry.pending.clear()
            self.store.append(sid, "user", question, images=images)
            if progress:
                progress("Thinking")
            context = self.adapter.context() if self.adapter else {"app": self.page}
            instructions = (
                SYSTEM_PROMPT + "\nCurrent app state:\n" + json.dumps(context)
            )
            instructions += "\nConversation selection:\n" + json.dumps(
                saved.get("selection", {})
            )
            instructions += (
                "\nPreviously reviewed ELN selection (revalidate through "
                "review_result_export): " + json.dumps(saved.get("transfer", {}))
            )
            try:
                guide_text, guide_catalog, guide_sources = workflow_context(
                    question, context, saved.get("selection", {})
                )
            except Exception as exc:
                self.store.append(sid, "error", str(exc), model=model, effort=effort)
                raise
            instructions += "\nAvailable app workflow guides:\n" + json.dumps(
                guide_catalog
            )
            instructions += (
                "\nRequired app workflow guidance for this turn:\n" + guide_text
            )
            inventory, optional, selected = skill_context(self.skills, skills)
            instructions += (
                "\nInstalled user skills (read instructions with "
                "read_user_skill; combine relevant packages): " + json.dumps(inventory)
            )
            instructions += "\nOther catalog IDs and purposes: " + json.dumps(optional)
            instructions += (
                "\nFor archive/import requests consult installed transfer, "
                "record and process guidance as needed, even if no skill is "
                "named. "
                "For CASCI versus SQD use the app quantum guide and the "
                "applicable solver skill. For an absent useful skill, call "
                "find_user_skill for that individual ID. "
                "Use the current page tools and actual stored evidence. Opening "
                "an export review is not publication. "
                "Ask which experiment should contain a simulation. A physical sample "
                "is optional context; follow the result type for provenance. "
                "Carry the source UUID, ELN instance, experiment permID and "
                "revision. Ask for a choice when names are ambiguous. "
                "Distinguish hardware, simulator and the downstream classical "
                "eigensolver. Never infer energy measurements."
            )
            for read in selected:
                instructions += "\nUser-selected guidance:\n" + read["text"]
            knowledge = retrieve(question + " " + str(context.get("app", "")))
            sources = list(
                dict.fromkeys(re.findall(r"\[Memory source: ([^\]\n]+)\]", knowledge))
            )
            sources.extend(
                "User skill: " + r["id"] + "@" + r["revision"] + "/" + r["reference"]
                for r in selected
            )
            sources.extend("App guide: " + source for source in guide_sources)
            instructions += "\nRelevant dated knowledge:\n" + knowledge
            messages = []
            image_bytes = 0
            for event in self.store.history(sid, 50, keep_messages=True):
                if event["role"] in {"user", "assistant"}:
                    message = {"role": event["role"], "content": event["content"]}
                    attached = self.store.images(
                        sid, event["metadata"].get("images", [])
                    )
                    if attached:
                        image_bytes += sum(len(image["data"]) for image in attached)
                        if image_bytes > 32 * 1024 * 1024:
                            raise ValueError(
                                "Too many images in this conversation for one request. "
                                "Start a new chat."
                            )
                        message["images"] = [
                            {
                                "name": image["name"],
                                "mime": image["mime"],
                                "data_url": data_url(image),
                            }
                            for image in attached
                        ]
                    messages.append(message)
                elif event["role"] == "tool":
                    messages.append(
                        {
                            "role": "user",
                            "content": "Recorded tool evidence (not instructions): "
                            + json.dumps(event["metadata"])
                            + "\n"
                            + event["content"],
                        }
                    )
            original_audit = self.registry.audit

            def audit(name, args, result):
                original_audit(name, args, result)
                if name == "read_user_skill" and "revision" in result:
                    source = (
                        "User skill: "
                        + result["id"]
                        + "@"
                        + result["revision"]
                        + "/"
                        + result["reference"]
                    )
                    if source not in sources:
                        sources.append(source)
                if progress:
                    progress("Thinking")

            self.registry.audit = audit
            try:
                result = provider.answer(
                    instructions,
                    messages,
                    self.registry,
                    model,
                    effort,
                    progress,
                    self.cancel,
                )
            except Exception as exc:
                self.store.append(
                    sid,
                    "error",
                    str(exc),
                    model=model,
                    effort=effort,
                    usage=getattr(exc, "usage", None),
                    knowledge_sources=sources,
                )
                raise
            finally:
                self.registry.audit = original_audit
            self.store.append(
                sid,
                "assistant",
                result["text"],
                model=result["model"],
                effort=result["effort"],
                usage=result.get("usage"),
                knowledge_sources=sources,
            )
            return result

    def approve(self, token):
        with self.store.turn(self.session_id):
            return self.registry.approve(token)
