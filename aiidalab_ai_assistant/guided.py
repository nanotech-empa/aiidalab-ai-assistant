"""Bind explicitly declared form sections and buttons, never notebook globals.

Hosts choose the roots. Traversal stays inside those widget subtrees, excludes
credentials, uploads and live objects, and resolves rebuilt sections each time.
"""

import hashlib
import html
import json
import re

import ipywidgets as ipw

from .forms import FormAdapter, plain
from .tools import object_schema


def form_controls(roots):
    """Return supported editable controls and draft buttons under host-owned roots."""
    fields, buttons, seen = {}, {}, set()
    scalar_types = (
        ipw.Text,
        ipw.Textarea,
        ipw.Checkbox,
        ipw.ToggleButton,
        ipw.Dropdown,
        ipw.RadioButtons,
        ipw.ToggleButtons,
        ipw.Select,
        ipw.SelectMultiple,
        ipw.IntText,
        ipw.FloatText,
        ipw.BoundedIntText,
        ipw.BoundedFloatText,
        ipw.Combobox,
        ipw.IntSlider,
        ipw.FloatSlider,
        ipw.IntRangeSlider,
        ipw.FloatRangeSlider,
        ipw.SelectionSlider,
        ipw.ColorPicker,
    )

    def visit(path, widget):
        if id(widget) in seen or isinstance(widget, (ipw.Password, ipw.FileUpload)):
            return
        widget = getattr(widget, "code_select_dropdown", widget)
        if id(widget) in seen:
            return
        seen.add(id(widget))
        if isinstance(widget, scalar_types):
            try:
                plain(widget.value)
                if hasattr(widget, "_options_values"):
                    plain(list(widget._options_values))
            except (TypeError, ValueError):
                return  # ORM-valued dropdowns require their app's UUID tools.
            fields[path] = widget
        elif isinstance(widget, ipw.Button):
            buttons[path] = widget
        else:
            for i, child in enumerate(getattr(widget, "children", ())):
                visit(f"{path}.{i}", child)

    for name, root in roots.items():
        visit(name, root)
    return fields, buttons


def messages(roots):
    """Bounded user-facing diagnostics; no arbitrary object or Output serialization."""
    result, seen = [], set()

    def visit(widget):
        if id(widget) in seen:
            return
        seen.add(id(widget))
        layout = getattr(widget, "layout", None)
        if layout and (
            layout.display == "none" or layout.visibility in ("hidden", "collapse")
        ):
            return
        if isinstance(widget, ipw.HTML):
            value = html.unescape(re.sub(r"<[^>]+>", " ", widget.value)).strip()
            if value:
                result.append(value[:1500])
        elif isinstance(widget, ipw.Output):
            for output in widget.outputs[-10:]:
                if output.get("output_type") == "stream":
                    result.append(str(output.get("text", ""))[:2000])
                elif output.get("output_type") == "error":
                    result.append(
                        (
                            str(output.get("ename", "Error"))
                            + ": "
                            + str(output.get("evalue", ""))
                        )[:2000]
                    )
        for child in getattr(widget, "children", ()):
            visit(child)

    for root in roots:
        visit(root)
    return result[-30:]


class GuidedFormAdapter(FormAdapter):
    def __init__(
        self,
        *args,
        draft_buttons=None,
        execution_buttons=None,
        structure_tools=None,
        **kwargs,
    ):
        self.draft_buttons = draft_buttons or (lambda: {})
        self.execution_buttons = execution_buttons or (lambda: {})
        self.structure_tools = structure_tools
        super().__init__(*args, **kwargs)

    @staticmethod
    def click(button):
        if button.disabled:
            raise ValueError(
                "This control is disabled. Inspect the form's validation messages."
            )
        button.click()
        return {
            "status": "button_callback_returned",
            "message": (
                "Inspect form messages and results; "
                "this alone does not establish success."
            ),
        }

    def _state(self):
        buttons = self.execution_buttons()
        self._actions = {
            name: (lambda button=button: self.click(button))
            for name, button in buttons.items()
        }
        state = super()._state()
        for key, controls in (
            ("draft_actions", self.draft_buttons()),
            ("execution_actions", buttons),
        ):
            state[key] = {
                name: {"label": button.description, "enabled": not button.disabled}
                for name, button in controls.items()
            }
        del state["revision"]
        state["revision"] = hashlib.sha256(
            json.dumps(state, sort_keys=True).encode()
        ).hexdigest()
        return state

    def prepare_action(self, action, expected_revision):
        self._require_revision(expected_revision)
        buttons = self.draft_buttons()
        if action not in buttons:
            raise ValueError("Choose an available draft action from app_get_state.")
        if any(
            buttons[action] is button for button in self.execution_buttons().values()
        ):
            raise ValueError(
                "Execution requires review and the user's execution button."
            )
        self._review = None
        result = self.click(buttons[action])
        return {**result, "state": self._state()}

    def execute(self, action, expected_revision):
        def process_ids(state):
            context = state["context"]
            return set(context.get("submitted_processes", {}).values()) | {
                context.get("submitted_process_uuid")
            }

        before = process_ids(self._state())
        result = super().execute(action, expected_revision)
        result["new_process_uuids"] = sorted(
            process_ids(result["state"]) - before - {None}
        )
        return result

    def register(self, registry):
        # Keep dynamic execution actions callable even when a model starts with
        # no available action. The handler checks the current action map again.
        self._state()
        super().register(registry)
        string = {"type": "string"}
        schema = object_schema(
            {"action": string, "expected_revision": string},
            ["action", "expected_revision"],
        )
        # Static enum snapshots would exclude actions appearing after a model switch.
        for name in ("app_review_action", "app_execute_action"):
            if name in registry.tools:
                registry.tools[name].schema = schema
            else:
                handler = self.review if name == "app_review_action" else self.execute
                registry.add(
                    name,
                    "Review/execute an action from the current app_get_state. "
                    "Execution requires the user action button.",
                    schema,
                    lambda _handler=handler, **args: self.dispatch(
                        lambda: _handler(**args)
                    ),
                    action=name == "app_execute_action",
                )
        registry.add(
            "app_prepare_action",
            "Use a declared draft/edit/apply control from app_get_state. "
            "Does not invoke execution actions. Read back state and messages.",
            schema,
            lambda **args: self.dispatch(lambda: self.prepare_action(**args)),
        )
        if self.structure_tools:
            self.structure_tools.register(registry, self)
