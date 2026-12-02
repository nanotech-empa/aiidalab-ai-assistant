"""One consent-based skill manager for standalone and embedded app panels."""

from html import escape

import ipywidgets as ipw

from .user_skills import capabilities


class SkillPanel(ipw.Accordion):
    def __init__(self, host, *, show_turn=True):
        self.host = host
        self.requested = set()
        self.note = ipw.HTML()
        self.details = ipw.HTML()
        self.check = ipw.Button(
            description="Check skills update", layout=ipw.Layout(width="auto")
        )
        self.apply = ipw.Button(
            description="Apply selected skills", layout=ipw.Layout(width="auto")
        )
        self.new = ipw.SelectMultiple(
            description="To install", rows=4, layout=ipw.Layout(width="98%")
        )
        self.updates = ipw.SelectMultiple(
            description="To update", rows=2, layout=ipw.Layout(width="98%")
        )
        self.required = ipw.HTML()
        self.turn = ipw.SelectMultiple(
            description="For this turn", rows=3, layout=ipw.Layout(width="98%")
        )
        box = ipw.VBox(
            [
                self.note,
                self.check,
                self.new,
                self.updates,
                self.required,
                self.apply,
                *([self.turn] if show_turn else []),
                self.details,
            ]
        )
        super().__init__(children=[box], titles=("Skills",), selected_index=None)
        self.check.on_click(lambda _: self.run(True))
        self.apply.on_click(lambda _: self.run(False))
        self.new.observe(self.selection, names="value")
        self.updates.observe(self.selection, names="value")
        self.busy = False
        self.catalog = self.manager.snapshot()
        self.render()
        if self.new.options and not self.manager.installed():
            self.selected_index = 0

    @property
    def manager(self):
        return self.host.service.skills

    def render(self):
        current = self.manager.installed()
        caps = capabilities(self.host.service.registry, self.host._apps_root)
        add, update, conflicts = self.manager.changes(
            self.catalog, caps, self.requested
        )
        if self.requested:
            add = [name for name in add if name in self.requested]
        entries = self.catalog["skills"]

        def label(name):
            row = entries[name]
            old = current.get(name)
            revisions = (old["revision"][:10] + " → " if old else "") + row["revision"][
                :10
            ]
            return f"{row['title']} · {row['repository']} @ {revisions}"

        self.new.options = [(label(n), n) for n in add]
        self.updates.options = [(label(n), n) for n in update]
        selected = self.turn.value
        self.turn.options = [
            (v["title"], k) for k, v in current.items() if k not in conflicts
        ]
        self.turn.value = tuple(
            n for n in selected if n in current and n not in conflicts
        )
        self.note.value = escape(
            f"{len(current)} installed · {len(add)} to install · "
            f"{len(update)} to update"
        )
        if conflicts:
            self.note.value += "<br>Locally modified; preserved: " + escape(
                ", ".join(conflicts)
            )
        self.details.value = "<br>".join(
            escape(
                f"{n} · {v['repository']} @ {v['revision']} · "
                f"{v['path']} · tree {v['tree']}"
            )
            for n, v in current.items()
        )
        self.selection()

    def selection(self, *_):
        names = list(self.new.value + self.updates.value)
        required = self.manager.dependencies(names, self.catalog)
        self.required.value = (
            ("Apply together: " + escape(", ".join(required))) if names else ""
        )
        self.apply.disabled = self.busy or not names

    def offer(self, name):
        self.requested = {name}
        self.catalog = self.manager.snapshot()
        self.render()
        if name in [value for _, value in self.new.options]:
            self.new.value = (name,)
            self.selected_index = 0

    def run(self, refresh):
        if self.busy:
            return
        manager = self.manager
        snapshot = self.catalog
        choices = self.new.value + self.updates.value
        if not refresh and not choices:
            return
        self.busy = True
        self.check.disabled = self.apply.disabled = True
        self.note.value = (
            "Checking source revisions…"
            if refresh
            else "Installing the selected packages…"
        )

        def work():
            error = ""
            try:
                if refresh:
                    manager.refresh()
                else:
                    manager.apply(choices, snapshot)
            except Exception as exc:
                action = "check updates" if refresh else "apply selection"
                error = f"Could not {action}: {exc}"

            def finish():
                self.busy = False
                self.check.disabled = False
                if not error:
                    self.requested.clear()
                self.catalog = manager.snapshot()
                self.render()
                if error:
                    self.note.value = escape(error) + "<br>" + self.note.value

            self.host._dispatch(finish)

        self.host._background(work)
