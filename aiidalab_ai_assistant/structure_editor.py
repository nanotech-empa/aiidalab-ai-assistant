"""Shared, revision-checked draft edits using the installed structure editor.

Hosts supply explicit ASE/widget callbacks. Pending edits contain serialized
ASE data, never ORM objects or live widgets. Chemistry choices remain explicit.
"""

import hashlib
import json
import uuid

from .forms import atoms_context
from .tools import object_schema


def read_structure_editor_guide():
    from importlib.resources import files

    text = (
        files("aiidalab_ai_assistant")
        .joinpath("knowledge/structure-editor.md")
        .read_text()
    )
    return {
        "text": text,
        "sha256": hashlib.sha256(text.encode()).hexdigest(),
        "source": "aiidalab_ai_assistant/knowledge/structure-editor.md",
    }


def _indices(indices, count):
    if (
        not indices
        or len(indices) != len(set(indices))
        or any(type(i) is not int or not 1 <= i <= count for i in indices)
    ):
        raise ValueError("Choose unique one-based indices in the current structure.")
    return [i - 1 for i in indices]


def _vector(value, name, nonzero=False):
    import numpy as np

    vec = np.asarray(value, dtype=float)
    if vec.shape != (3,) or not np.isfinite(vec).all():
        raise ValueError(f"{name} needs three finite Cartesian components.")
    if nonzero and np.linalg.norm(vec) < 1e-8:
        raise ValueError(f"{name} must be nonzero.")
    return vec


def _neighbors(atoms):
    from ase.neighborlist import natural_cutoffs, neighbor_list

    # Diagnostic distance heuristic, explicitly not a chemical bond-order graph.
    i, j, distance, displacement, shifts = neighbor_list(
        "ijdDS", atoms, natural_cutoffs(atoms, mult=1.2), self_interaction=False
    )
    rows = [[] for _ in atoms]
    for a, b, d, v, shift in zip(i, j, distance, displacement, shifts, strict=True):
        rows[a].append(
            {
                "index": int(b) + 1,
                "element": atoms[b].symbol,
                "distance_angstrom": float(d),
                "vector_angstrom": v.tolist(),
                "cell_shift": shift.tolist(),
            }
        )
    return rows


def _geometry(atoms, indices):
    neighbors = _neighbors(atoms)
    return [
        {
            "index": i + 1,
            "element": atoms[i].symbol,
            "position_angstrom": atoms.positions[i].tolist(),
            "neighbors": neighbors[i][:24],
            "neighbors_truncated": len(neighbors[i]) > 24,
        }
        for i in indices
    ]


def _contacts(atoms):
    from ase.data import covalent_radii
    from ase.neighborlist import neighbor_list

    i, j, d, shifts = neighbor_list(
        "ijdS", atoms, covalent_radii[atoms.numbers] * 0.65, self_interaction=False
    )
    return {
        (int(a), int(b), tuple(int(x) for x in shift)): float(distance)
        for a, b, distance, shift in zip(i, j, d, shifts, strict=True)
    }


class StructureEditorTools:
    """One implementation for every host with a real, editable structure draft."""

    def __init__(self, adapter, get_atoms, set_atoms, get_selection=lambda: ()):
        self.adapter = adapter
        self.get_atoms = get_atoms
        self.set_atoms = set_atoms
        self.get_selection = get_selection
        self._pending = None
        self._undo = None

    def _atoms(self):
        import numpy as np

        atoms = self.get_atoms()
        if atoms is None or not len(atoms):
            raise ValueError("Load a structure into this editor first.")
        if (
            len(atoms) > 10000
            or not np.isfinite(atoms.positions).all()
            or not np.isfinite(atoms.cell.array).all()
        ):
            raise ValueError("Use a finite structure with at most 10000 atoms.")
        return atoms.copy()

    def _revision(self):
        from ase.io.jsonio import encode

        return hashlib.sha256(
            json.dumps(
                {
                    "host": self.adapter._state()["revision"],
                    "structure": encode(self.get_atoms()),
                    "selection": list(self.get_selection()),
                },
                sort_keys=True,
            ).encode()
        ).hexdigest()

    def _require(self, revision):
        if revision != self._revision():
            raise ValueError(
                "The structure or form changed. Inspect it and prepare a fresh preview."
            )

    def inspect(self, indices=None, offset=0, limit=80):
        from aiidalab_widgets_base.data import FUNCTIONAL_GROUPS

        atoms = self._atoms()
        rows = (
            _indices(indices, len(atoms))
            if indices
            else list(range(offset, min(len(atoms), offset + limit)))
        )
        return {
            **atoms_context(atoms),
            "revision": self._revision(),
            "cell_angstrom": atoms.cell.array.tolist(),
            "selected_atoms_one_based": [i + 1 for i in self.get_selection()],
            "atoms": _geometry(atoms, rows),
            "next_offset": offset + limit
            if not indices and offset + limit < len(atoms)
            else None,
            "groups": [name for name, value in FUNCTIONAL_GROUPS.items() if value != 0],
            "operations": ["rotate", "replace_element", "add", "remove"],
            "neighbor_model": (
                "1.2 times covalent radii; distances and periodic images, "
                "not bond orders, hybridization, charge or spin"
            ),
            "units": "Cartesian angstrom, rotation degrees; one-based atom indices",
        }

    def preview(
        self,
        operation,
        indices,
        expected_revision,
        direction=None,
        origin=None,
        angle_degrees=None,
        element=None,
        group=None,
        bond_length_angstrom=None,
        torsion_degrees=0,
        hydrogen_pair_direction=None,
        orient_hydrogen_pair=True,
    ):
        import numpy as np
        from aiidalab_widgets_base import BasicStructureEditor
        from aiidalab_widgets_base.data import FUNCTIONAL_GROUPS
        from ase.data import chemical_symbols
        from ase.io.jsonio import encode

        self._require(expected_revision)
        before = self._atoms()
        selected = _indices(indices, len(before))
        if any(before.constraints) and operation in {"add", "remove"}:
            raise ValueError(
                (
                    "Review/remove atom-indexed constraints in the host before "
                    "changing atom count."
                )
            )
        if element is not None and element not in chemical_symbols[1:]:
            raise ValueError("Choose a chemical element symbol.")
        if operation not in {"rotate", "replace_element", "add", "remove"}:
            raise ValueError("Choose a supported editor operation.")
        if operation in {"add", "replace_element"} and (bool(element) == bool(group)):
            raise ValueError("Choose exactly one element or functional group.")
        if group and (group not in FUNCTIONAL_GROUPS or FUNCTIONAL_GROUPS[group] == 0):
            raise ValueError(
                "Choose an exact group name from structure_editor_inspect."
            )
        if operation == "replace_element" and group:
            raise ValueError(
                (
                    "Replace elements only; add a group explicitly to preserve "
                    "the attachment atom."
                )
            )
        if operation == "add" and len(selected) != 1:
            raise ValueError(
                (
                    "Add to one explicit attachment atom at a time; inspect its"
                    " neighbors first."
                )
            )
        if operation in {"rotate", "add"}:
            axis = _vector(direction, "direction", nonzero=True)
        if operation == "rotate":
            center = _vector(origin, "origin")
            if angle_degrees is None or not np.isfinite(angle_degrees):
                raise ValueError("Supply a finite rotation angle in degrees.")
        if operation == "add":
            if bond_length_angstrom is not None and (
                not np.isfinite(bond_length_angstrom)
                or not 0.4 <= bond_length_angstrom <= 4
            ):
                raise ValueError(
                    "An explicit bond length must be finite and within 0.4–4 angstrom."
                )
        if not np.isfinite(torsion_degrees):
            raise ValueError("Supply a finite torsion angle in degrees.")

        # Work on an unattached native editor. Its existing callbacks perform all
        # coordinate transforms; only a validated result reaches the host.
        class PreviewEditor(BasicStructureEditor):
            def vec2str(self, vector):
                # The native UI rounds displayed axis components to two digits.
                # Tool arguments already contain the requested precise axis;
                # keep those digits when the native callback reads it back.
                return " ".join(format(float(value), ".17g") for value in vector)

        orientation = {"source": "native template", "alignment_degrees": 0.0}
        editor = PreviewEditor()
        owned = set()

        def own(widget):
            owned.add(widget)
            for child in getattr(widget, "children", ()):
                own(child)

        own(editor)
        try:
            editor.structure = before.copy()
            editor.selection = selected
            if operation == "rotate":
                editor.axis_p1.value = "0 0 0"
                editor.axis_p2.value = " ".join(map(str, axis))
                editor.point.value = " ".join(map(str, center))
                editor.phi.value = angle_degrees
                editor.rotate()
            elif operation == "replace_element":
                editor.element.value = element
                editor.mod_element()
            elif operation == "remove":
                if len(selected) == len(before):
                    raise ValueError("Keep at least one atom in the structure.")
                editor.remove()
            else:
                editor.axis_p1.value = "0 0 0"
                editor.axis_p2.value = " ".join(map(str, axis))
                if bond_length_angstrom is not None:
                    editor.bond_length.disabled = False
                    editor.bond_length.value = bond_length_angstrom
                if group:
                    editor.ligand.value = FUNCTIONAL_GROUPS[group]
                else:
                    editor.element.value = element
                editor.add()
                # Fix the otherwise arbitrary azimuth of a two-H group with a
                # rigid native-editor rotation. Keep all template distances and
                # angles. For a sheet in XY the H-H direction follows its Z normal.
                angle = 0.0
                added = editor.structure
                hydrogen_indices = [
                    i for i in range(len(before), len(added)) if added[i].symbol == "H"
                ]
                target = None
                if hydrogen_pair_direction is not None:
                    if len(hydrogen_indices) != 2 or not orient_hydrogen_pair:
                        raise ValueError(
                            (
                                "A hydrogen-pair direction needs a group with "
                                "exactly two H and orientation enabled."
                            )
                        )
                    target = _vector(
                        hydrogen_pair_direction, "hydrogen_pair_direction", nonzero=True
                    )
                    orientation["source"] = "explicit hydrogen-pair direction"
                elif orient_hydrogen_pair and group and len(hydrogen_indices) == 2:
                    neighbors = _neighbors(before)[selected[0]]
                    heavy = [
                        np.array(row["vector_angstrom"])
                        for row in neighbors
                        if row["element"] != "H"
                    ]
                    if len(heavy) >= 2:
                        normal = np.cross(heavy[0], heavy[1])
                        if np.linalg.norm(normal) > 1e-8:
                            normal /= np.linalg.norm(normal)
                            if all(
                                abs(np.dot(normal, v)) < 1e-3 * np.linalg.norm(v)
                                for v in heavy
                            ):
                                target = normal
                                orientation["source"] = "local heavy-atom plane normal"
                if target is not None:
                    unit_axis = axis / np.linalg.norm(axis)
                    pair = (
                        added.positions[hydrogen_indices[1]]
                        - added.positions[hydrogen_indices[0]]
                    )
                    pair -= np.dot(pair, unit_axis) * unit_axis
                    target = target - np.dot(target, unit_axis) * unit_axis
                    if np.linalg.norm(pair) < 1e-8 or np.linalg.norm(target) < 1e-8:
                        raise ValueError(
                            (
                                "The hydrogen-pair direction must have a component "
                                "perpendicular to the attachment bond."
                            )
                        )
                    pair /= np.linalg.norm(pair)
                    target /= np.linalg.norm(target)
                    angle = float(
                        np.degrees(
                            np.arctan2(
                                np.dot(unit_axis, np.cross(pair, target)),
                                np.dot(pair, target),
                            )
                        )
                    )
                    orientation.update(
                        alignment_degrees=angle,
                        projected_pair_direction=target.tolist(),
                    )
                if angle or torsion_degrees:
                    editor.selection = list(range(len(before), len(editor.structure)))
                    editor.point.value = " ".join(
                        map(str, before.positions[selected[0]])
                    )
                    editor.phi.value = angle + torsion_degrees
                    editor.rotate()
            after = editor.structure.copy()
        finally:
            for widget in owned:
                widget.close()

        if not np.isfinite(after.positions).all():
            raise ValueError(
                (
                    "The native editor produced nonfinite coordinates; the "
                    "draft is unchanged."
                )
            )
        if not np.array_equal(
            after.cell.array, before.cell.array
        ) or not np.array_equal(after.pbc, before.pbc):
            raise ValueError(
                (
                    "The edit unexpectedly changed cell/periodicity; the draft "
                    "is unchanged."
                )
            )
        if operation != "remove":
            new_contacts = set(_contacts(after)) - set(_contacts(before))
            if new_contacts:
                a, b, _ = sorted(new_contacts)[0]
                raise ValueError(
                    "The proposed geometry has an unusually close contact "
                    f"between atoms {a + 1} and {b + 1}. "
                    "Change direction/length/torsion; the draft is unchanged."
                )
        if atoms_context(before) == atoms_context(after):
            raise ValueError("This operation did not change the geometry.")
        affected = (
            selected
            if operation in {"rotate", "replace_element"}
            else list(range(len(before), len(after)))
        )
        preview_id = str(uuid.uuid4())
        self._pending = {
            "id": preview_id,
            "revision": expected_revision,
            "before": encode(before),
            "after": encode(after),
        }
        return {
            "status": "preview_ready",
            "preview_id": preview_id,
            "revision": expected_revision,
            "operation": operation,
            "before": atoms_context(before),
            "after": atoms_context(after),
            "affected_atoms": _geometry(after, affected[:120]),
            "affected_atoms_truncated": len(affected) > 120,
            "removed_atoms_one_based": indices if operation == "remove" else [],
            "bond_length_angstrom": bond_length_angstrom,
            "bond_length_source": "native covalent radii"
            if bond_length_angstrom is None
            else "explicit override",
            "group_geometry": "unmodified native editor template" if group else None,
            "group_orientation": {
                **orientation,
                "extra_torsion_degrees": torsion_degrees,
            },
            "attachment_distance_angstrom": float(
                np.linalg.norm(
                    after.positions[len(before)] - before.positions[selected[0]]
                )
            )
            if operation == "add"
            else None,
            "warnings": [
                (
                    "Starting geometry only. Check bond order, valence, charge "
                    "and spin; no optimization or electronic-state assignment "
                    "was performed."
                )
            ],
            "draft_changed": False,
            "calculation_run": False,
        }

    def apply(self, preview_id, expected_revision):
        from ase.io.jsonio import decode

        self._require(expected_revision)
        pending = self._pending
        if (
            pending is None
            or pending["id"] != preview_id
            or pending["revision"] != expected_revision
        ):
            raise ValueError(
                "Prepare a fresh preview for this unchanged structure first."
            )
        self._pending = None
        self.set_atoms(decode(pending["after"]))
        self.adapter._review = None
        self._undo = {"before": pending["before"], "revision": self._revision()}
        return {
            "status": "structure_edited",
            "revision": self._revision(),
            **atoms_context(self.get_atoms()),
            "calculation_run": False,
            "message": (
                "Visible editor draft updated; inspect the edited atoms and"
                " review charge/spin before calculation review."
            ),
        }

    def undo(self, expected_revision):
        from ase.io.jsonio import decode

        self._require(expected_revision)
        if self._undo is None or self._undo["revision"] != expected_revision:
            raise ValueError("Undo is unavailable after another form/geometry edit.")
        before = self._undo["before"]
        self._pending = self._undo = None
        self.set_atoms(decode(before))
        self.adapter._review = None
        return {
            "status": "structure_restored",
            "revision": self._revision(),
            **atoms_context(self.get_atoms()),
            "calculation_run": False,
        }

    def register(self, registry):
        number = {"type": "number"}
        vector = {"type": "array", "items": number, "minItems": 3, "maxItems": 3}
        indices = {
            "type": "array",
            "items": {"type": "integer", "minimum": 1},
            "uniqueItems": True,
            "minItems": 1,
            "maxItems": 120,
        }
        revision = {"expected_revision": {"type": "string"}}
        specs = [
            (
                "structure_editor_inspect",
                (
                    "Read one-based atoms, coordinates, selected atoms and "
                    "distance-based neighbors, including periodic image shifts."
                    " Read this before editing; use its revision for editor "
                    "tools. Neighbors do not establish bond order or spin."
                ),
                {
                    "indices": indices,
                    "offset": {"type": "integer", "minimum": 0},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 120},
                },
                [],
                self.inspect,
            ),
            (
                "structure_editor_preview",
                (
                    "Preview a native structure-editor operation without "
                    "changing the draft. Require explicit atom indices; rotate "
                    "needs Cartesian direction/origin and degrees. Add needs "
                    "one anchor, an element OR exact group, a deliberate "
                    "direction. Uses native covalent radii and rigid, "
                    "unmodified group templates. Two-H groups align their H-H "
                    "direction with the local heavy-atom plane normal when "
                    "defined (GNR in XY: Z). hydrogen_pair_direction overrides "
                    "that reference; torsion_degrees adds rotation after "
                    "alignment. Set orient_hydrogen_pair=false for raw native "
                    "azimuth. Bond length is an explicit override. Clarify "
                    "ambiguous CH2 versus =CH2, valence and site with the user;"
                    " inspect output before applying."
                ),
                {
                    **revision,
                    "operation": {
                        "enum": ["rotate", "replace_element", "add", "remove"]
                    },
                    "indices": indices,
                    "direction": vector,
                    "origin": vector,
                    "angle_degrees": number,
                    "element": {"type": "string"},
                    "group": {"type": "string"},
                    "bond_length_angstrom": number,
                    "torsion_degrees": number,
                    "hydrogen_pair_direction": vector,
                    "orient_hydrogen_pair": {"type": "boolean"},
                },
                ["operation", "indices", "expected_revision"],
                self.preview,
            ),
            (
                "structure_editor_apply",
                (
                    "Apply the inspected preview to the visible draft after "
                    "resolving material chemistry/site ambiguity with the user."
                    " Rejects stale previews. Does not store/submit/optimize or"
                    " change charge/spin."
                ),
                {**revision, "preview_id": {"type": "string"}},
                ["preview_id", "expected_revision"],
                self.apply,
            ),
            (
                "structure_editor_undo",
                (
                    "Undo the last chat geometry edit only while its "
                    "form/geometry is unchanged."
                ),
                revision,
                ["expected_revision"],
                self.undo,
            ),
        ]
        for name, description, properties, required, handler in specs:
            registry.add(
                name,
                description,
                object_schema(properties, required),
                lambda _handler=handler, **args: self.adapter.dispatch(
                    lambda: _handler(**args)
                ),
            )
