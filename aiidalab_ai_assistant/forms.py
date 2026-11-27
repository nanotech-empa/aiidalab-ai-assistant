"""Small, explicit bindings to a host's existing widgets and callbacks.

The host owns the field allowlist, scientific validation and execution. No
widget discovery, Python evaluation or ORM objects enter the tool protocol.
"""

import hashlib
import json
import math

from ipywidgets import SelectMultiple

from .tools import object_schema


def plain(value):
    """Reject live objects and nonfinite values at the app boundary."""
    return json.loads(json.dumps(value, allow_nan=False))


def atoms_context(atoms):
    if atoms is None:
        return {"structure": None}
    data = {
        "numbers": atoms.numbers.tolist(),
        "positions": atoms.positions.tolist(),
        "cell": atoms.cell.array.tolist(),
        "pbc": atoms.pbc.tolist(),
        "tags": atoms.get_tags().tolist(),
    }
    return {
        "formula": atoms.get_chemical_formula(),
        "atom_count": len(atoms),
        "periodic": data["pbc"],
        "structure_digest": hashlib.sha256(
            json.dumps(data, sort_keys=True).encode()
        ).hexdigest(),
    }


class FormAdapter:
    def __init__(
        self, app_id, fields, *, context=None, actions=None, prepare_export=None
    ):
        self.app_id = app_id
        self._fields = fields
        self._context = context or (lambda: {})
        self._actions = actions or {}
        self._prepare_export = prepare_export
        self.dispatch = lambda callback: callback()
        self._review = None
        self.selected_process_uuid = None

    def select_process(self, process_uuid):
        import uuid

        self.selected_process_uuid = str(uuid.UUID(process_uuid))
        return {
            "selected_process_uuid": self.selected_process_uuid,
            "message": (
                "Selected for chat inspection; use the app result controls to open it."
            ),
        }

    def _state(self):
        fields = self._fields()
        values, controls = {}, {}
        for name, widget in fields.items():
            values[name] = plain(widget.value)
            controls[name] = {"editable": not getattr(widget, "disabled", False)}
            controls[name]["label"] = getattr(widget, "description", "")
            if hasattr(widget, "_options_labels"):
                controls[name]["option_labels"] = list(widget._options_labels)
            for key in ("min", "max"):
                if hasattr(widget, key):
                    bound = getattr(widget, key)
                    # Widgets use +/-inf to mean no numeric bound. Those are
                    # control metadata, not nonfinite scientific input values.
                    if isinstance(bound, (int, float)) and not math.isfinite(bound):
                        continue
                    controls[name][key] = plain(bound)
            if hasattr(widget, "_options_values"):
                controls[name]["options"] = plain(list(widget._options_values))
        state = plain(
            {
                "app": self.app_id,
                "fields": values,
                "controls": controls,
                "context": self._context(),
                "actions": list(self._actions),
                "selected_process_uuid": self.selected_process_uuid,
            }
        )
        state["revision"] = hashlib.sha256(
            json.dumps(state, sort_keys=True).encode()
        ).hexdigest()
        return state

    def context(self):
        return self.dispatch(self._state)

    def _require_revision(self, revision):
        if revision != self._state()["revision"]:
            raise ValueError(
                "The visible form changed. Read it again and preserve the newer edits."
            )

    def update(self, expected_revision, fields):
        self._require_revision(expected_revision)
        widgets = self._fields()
        if not fields or set(fields) - set(widgets):
            raise ValueError("Choose fields from the current app_get_state result.")
        # Validate the whole edit before allowing traitlets to clamp any value.
        for name, value in fields.items():
            widget = widgets[name]
            current = widget.value
            if getattr(widget, "disabled", False):
                raise ValueError(f"{name} is disabled in the current form.")
            if hasattr(widget, "_options_values"):
                if isinstance(widget, SelectMultiple):
                    if not isinstance(value, list) or any(
                        v not in widget._options_values for v in value
                    ):
                        raise ValueError(f"Choose available options for {name}.")
                elif value not in widget._options_values:
                    raise ValueError(f"Choose an available option for {name}.")
            elif isinstance(current, bool):
                if not isinstance(value, bool):
                    raise ValueError(f"{name} must be boolean.")
            elif isinstance(current, (int, float)):
                if (
                    isinstance(value, bool)
                    or not isinstance(value, (int, float))
                    or not math.isfinite(value)
                ):
                    raise ValueError(f"{name} must be a finite number.")
                if isinstance(current, int) and not isinstance(value, int):
                    raise ValueError(f"{name} must be an integer.")
                if value < getattr(widget, "min", -math.inf) or value > getattr(
                    widget, "max", math.inf
                ):
                    raise ValueError(f"{name} is outside the form's limits.")
            elif isinstance(current, str):
                if not isinstance(value, str) or len(value) > 20000:
                    raise ValueError(f"{name} must be bounded text.")
            elif (
                isinstance(current, tuple)
                and len(current) == 2
                and all(isinstance(v, (int, float)) for v in current)
            ):
                if (
                    not isinstance(value, list)
                    or len(value) != 2
                    or any(
                        isinstance(v, bool)
                        or not isinstance(v, (int, float))
                        or not math.isfinite(v)
                        for v in value
                    )
                    or value[0] > value[1]
                    or value[0] < getattr(widget, "min", -math.inf)
                    or value[1] > getattr(widget, "max", math.inf)
                    or (
                        all(type(v) is int for v in current)
                        and any(type(v) is not int for v in value)
                    )
                ):
                    raise ValueError(
                        f"{name} needs two ordered values within its limits."
                    )
            else:
                raise ValueError(f"{name} needs its app-specific editor.")
        before = {name: widget.value for name, widget in widgets.items()}
        self._review = None
        try:
            for name, value in fields.items():
                # Mode changes can replace the current controls. Require a fresh
                # inspection before editing the newly selected model.
                current = self._fields()
                if name not in current or current[name] is not widgets[name]:
                    raise ValueError(
                        "The model changed its controls. Read the form again."
                    )
                current[name].value = (
                    tuple(value) if isinstance(current[name], SelectMultiple) else value
                )
        except Exception:
            for name in fields:
                if self._fields().get(name) is widgets[name]:
                    widgets[name].value = before[name]
            raise
        return {
            "status": "draft_updated",
            "state": self._state(),
            "message": (
                "Visible fields updated. No calculation submitted; the app "
                "validates them when running/reviewing."
            ),
        }

    def review(self, action, expected_revision):
        self._require_revision(expected_revision)
        if action not in self._actions:
            raise ValueError("This action is unavailable in the active app.")
        self._review = (action, expected_revision)
        return {
            "status": "review_ready",
            "action": action,
            "state": self._state(),
            "message": (
                "Review these exact fields and the app's scientific controls. "
                "Execution has not started."
            ),
        }

    def execute(self, action, expected_revision):
        self._require_revision(expected_revision)
        if self._review != (action, expected_revision):
            raise ValueError("Review the current action and fields first.")
        self._review = None
        result = self._actions[action]()
        return {
            "status": "app_callback_returned",
            "result": plain(result),
            "state": self._state(),
            "message": (
                "Inspect the returned app state/status for completion; callback "
                "return alone does not establish success."
            ),
        }

    def prepare_export(self, expected_revision):
        self._require_revision(expected_revision)
        return plain(self._prepare_export())

    def register(self, registry):
        string = {"type": "string"}
        revision = {"expected_revision": string}

        def add(name, description, schema, handler, action=False):
            registry.add(
                name,
                description,
                schema,
                lambda **args: self.dispatch(lambda: handler(**args)),
                action=action,
            )

        add(
            "app_get_state",
            (
                "Inspect the active app's visible fields, allowed values, "
                "context and revision."
            ),
            object_schema(),
            self._state,
        )
        add(
            "app_update_draft",
            (
                "Edit visible draft fields using the latest expected_revision. "
                "Change a layout control such as UKS or a model by itself. "
                "Read the rebuilt form and use its revision for dependent fields. "
                "Does not submit or certify scientific validity."
            ),
            object_schema(
                {**revision, "fields": {"type": "object"}},
                ["expected_revision", "fields"],
            ),
            self.update,
        )
        if self._actions:
            schema = object_schema(
                {**revision, "action": {"enum": list(self._actions)}},
                ["action", "expected_revision"],
            )
            add(
                "app_review_action",
                "Show current fields for one app-owned action without executing it.",
                schema,
                self.review,
            )
            add(
                "app_execute_action",
                (
                    "Execute the reviewed app action once. Requires the user's "
                    "action button and unchanged fields."
                ),
                schema,
                self.execute,
                action=True,
            )
        if self._prepare_export:
            add(
                "app_prepare_export",
                (
                    "Prepare stored results in the existing openBIS review form. "
                    "May record an AiiDA snapshot; never clicks Export or "
                    "publishes."
                ),
                object_schema(revision, ["expected_revision"]),
                self.prepare_export,
            )


def panel(adapter):
    """Use the common provider/history panel, collapsed in normal page flow."""
    import ipywidgets as ipw

    from .panel import AssistantPanel

    chat = AssistantPanel(adapter=adapter)

    class ChatAccordion(ipw.Accordion):
        def close(self):
            if not getattr(self, "_chat_closed", False):
                self._chat_closed = True
                for child in getattr(self, "children", ()):
                    child.close()
            super().close()

    box = ChatAccordion(children=[chat], selected_index=None)
    box.set_title(0, "AI assistant")
    return box
