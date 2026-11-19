import copy

import numpy as np
import pytest
from ase import Atoms
from ase.build import molecule

from aiidalab_ai_assistant.forms import FormAdapter
from aiidalab_ai_assistant.structure_editor import StructureEditorTools
from aiidalab_ai_assistant.tools import ToolRegistry


@pytest.fixture
def draft():
    state = {"atoms": molecule("CH4"), "selection": []}
    adapter = FormAdapter(
        "test", lambda: {}, context=lambda: {"label": state.get("label", "")}
    )
    tools = StructureEditorTools(
        adapter,
        lambda: state["atoms"],
        lambda atoms: state.update(atoms=atoms),
        lambda: state["selection"],
    )
    return state, adapter, tools


def preview(tools, operation, indices, **kwargs):
    return tools.preview(operation, indices, tools.inspect()["revision"], **kwargs)


def apply(tools, result):
    return tools.apply(result["preview_id"], result["revision"])


def test_inspect_indexing_neighbors_and_periodic_images(draft):
    state, _, tools = draft
    info = tools.inspect(indices=[1])
    assert info["atom_count"] == 5 and len(info["atoms"][0]["neighbors"]) == 4
    assert "not bond orders" in info["neighbor_model"]
    state["atoms"] = Atoms(
        "CC",
        positions=[[0, 0, 0], [2.6, 0, 0]],
        cell=[4, 8, 8],
        pbc=[True, False, False],
    )
    neighbor = tools.inspect(indices=[1])["atoms"][0]["neighbors"][0]
    assert neighbor["index"] == 2 and neighbor["cell_shift"] == [-1, 0, 0]
    assert neighbor["distance_angstrom"] == pytest.approx(1.4)
    assert tools.inspect(limit=1)["next_offset"] == 1


def test_rotate_preserves_rest_cell_and_bond_lengths(draft):
    state, _, tools = draft
    before = state["atoms"].copy()
    result = preview(
        tools,
        "rotate",
        [2, 3, 4, 5],
        direction=[0, 0, 1],
        origin=[0, 0, 0],
        angle_degrees=90,
    )
    assert np.array_equal(state["atoms"].positions, before.positions)
    apply(tools, result)
    after = state["atoms"]
    assert np.allclose(after.positions[0], before.positions[0])
    assert np.allclose(after.get_all_distances(), before.get_all_distances())
    assert np.allclose(
        after.positions[1],
        [-before.positions[1, 1], before.positions[1, 0], before.positions[1, 2]],
    )
    assert np.array_equal(after.cell.array, before.cell.array)


def test_replace_and_undo_preserve_metadata(draft):
    state, adapter, tools = draft
    state["atoms"].set_tags([3, 1, 1, 1, 1])
    state["atoms"].info["source"] = "synthetic source"
    before = state["atoms"].copy()
    result = preview(tools, "replace_element", [2], element="F")
    adapter._review = ("run", "old")
    apply(tools, result)
    assert adapter._review is None and state["atoms"][1].symbol == "F"
    assert state["atoms"].info == before.info
    tools.undo(tools.inspect()["revision"])
    assert np.array_equal(state["atoms"].numbers, before.numbers)
    assert np.array_equal(state["atoms"].get_tags(), before.get_tags())


def test_ch_termination_to_ch2_adds_only_one_hydrogen(draft):
    state, _, tools = draft
    state["atoms"] = Atoms(
        "CCH", positions=[[0, 0, 0], [1.34, 0, 0], [1.885, 0.94396769, 0]]
    )
    before = state["atoms"].copy()
    result = preview(
        tools, "add", [2], element="H", direction=[0.5, -np.sqrt(3) / 2, 0]
    )
    apply(tools, result)
    assert state["atoms"].get_chemical_formula() == "C2H2"
    assert np.array_equal(state["atoms"].positions[:3], before.positions)
    assert state["atoms"].get_distance(1, 3) == pytest.approx(
        1.07
    )  # Native C/H covalent radii.
    assert state["atoms"].get_angle(0, 1, 3) == pytest.approx(120)


@pytest.mark.parametrize(
    "group", ["Methylene =CH2", "Methyl -CH3", "Hydroxy -OH", "Amine -NH2"]
)
def test_groups_keep_exact_native_internal_geometry(draft, group):
    from aiidalab_widgets_base.data import FUNCTIONAL_GROUPS

    state, _, tools = draft
    state["atoms"] = Atoms("C", positions=[[0, 0, 0]])
    template = copy.deepcopy(FUNCTIONAL_GROUPS[group])
    native = Atoms(
        [row[0] for row in template], positions=[row[1:] for row in template]
    )
    result = preview(
        tools, "add", [1], group=group, direction=[1, 0, 0], torsion_degrees=37
    )
    apply(tools, result)
    after = state["atoms"]
    assert np.allclose(after[1:].get_all_distances(), native.get_all_distances())
    assert np.allclose(after.positions[1, 1:], 0)
    assert template == FUNCTIONAL_GROUPS[group]
    assert result["group_geometry"] == "unmodified native editor template"


def test_close_contact_rejected_without_mutating_draft(draft):
    state, _, tools = draft
    before = state["atoms"].positions.copy()
    direction = state["atoms"].positions[1]
    with pytest.raises(ValueError, match="close contact"):
        preview(tools, "add", [1], element="H", direction=direction)
    assert len(state["atoms"]) == 5 and np.array_equal(before, state["atoms"].positions)


def test_stale_previews_cannot_overwrite_manual_changes_or_be_replayed(draft):
    state, _, tools = draft
    result = preview(tools, "replace_element", [2], element="F")
    state["label"] = "newer edit"
    with pytest.raises(ValueError, match="changed"):
        apply(tools, result)
    result = preview(tools, "replace_element", [2], element="F")
    apply(tools, result)
    with pytest.raises(ValueError):
        apply(tools, result)
    state["atoms"].positions[0, 0] += 0.1
    with pytest.raises(ValueError):
        tools.undo(tools.inspect()["revision"])


@pytest.mark.parametrize("indices", [[0], [6], [True], [1, 1], []])
def test_invalid_indices_preserve_draft(draft, indices):
    state, _, tools = draft
    with pytest.raises(ValueError):
        preview(tools, "remove", indices)
    assert len(state["atoms"]) == 5


def test_registry_dispatch_and_invalid_axis(draft):
    _, adapter, tools = draft
    dispatched = []
    adapter.dispatch = lambda callback: (dispatched.append(True), callback())[1]
    registry = ToolRegistry()
    tools.register(registry)
    info = registry.call("structure_editor_inspect", {})
    result = registry.call(
        "structure_editor_preview",
        {
            "operation": "rotate",
            "indices": [2],
            "direction": [0, 0, 0],
            "origin": [0, 0, 0],
            "angle_degrees": 10,
            "expected_revision": info["revision"],
        },
    )
    assert "error" in result and dispatched == [True, True]


def test_removed_indices_and_constraints_are_explicit(draft):
    from ase.constraints import FixAtoms

    state, _, tools = draft
    state["atoms"].set_constraint(FixAtoms(indices=[0]))
    with pytest.raises(ValueError, match="constraints"):
        preview(tools, "remove", [2])
    state["atoms"].set_constraint()
    result = preview(tools, "remove", [2])
    assert result["removed_atoms_one_based"] == [2]
    apply(tools, result)
    assert len(state["atoms"]) == 4


def test_gnr_ch2_hydrogens_follow_surface_normal_without_distorting_template(draft):
    from aiidalab_widgets_base.data import FUNCTIONAL_GROUPS

    state, _, tools = draft
    fragment = Atoms("CCC", positions=[[0, 0, 0], [-0.7, 1.21, 0], [-0.7, -1.21, 0]])
    template = FUNCTIONAL_GROUPS["Methylene =CH2"]
    native = Atoms(
        [row[0] for row in template], positions=[row[1:] for row in template]
    )
    for tilt in [0, 47]:
        sheet = fragment.copy()
        sheet.rotate(tilt, [1, 2, 3])
        normal_frame = Atoms("HH", positions=[[0, 0, 0], [0, 0, 1]])
        normal_frame.rotate(tilt, [1, 2, 3])
        normal = normal_frame.positions[1]
        direction_frame = Atoms("HH", positions=[[0, 0, 0], [1, 0, 0]])
        direction_frame.rotate(tilt, [1, 2, 3])
        state["atoms"] = sheet
        result = preview(
            tools,
            "add",
            [1],
            group="Methylene =CH2",
            direction=direction_frame.positions[1].tolist(),
        )
        assert result["group_orientation"]["source"] == "local heavy-atom plane normal"
        apply(tools, result)
        after = state["atoms"]
        pair = after.positions[-1] - after.positions[-2]
        assert abs(np.dot(pair / np.linalg.norm(pair), normal)) == pytest.approx(1)
        assert np.allclose(after[-3:].get_all_distances(), native.get_all_distances())
        assert np.array_equal(after.positions[:3], sheet.positions)


def test_explicit_pair_direction_and_raw_native_option(draft):
    state, _, tools = draft
    state["atoms"] = Atoms("C", positions=[[0, 0, 0]])
    result = preview(
        tools,
        "add",
        [1],
        group="Methylene =CH2",
        direction=[1, 0, 0],
        hydrogen_pair_direction=[0, 0, 1],
    )
    apply(tools, result)
    pair = state["atoms"].positions[-1] - state["atoms"].positions[-2]
    # The stored template has a tiny H-H component along its attachment axis.
    # A rigid azimuth change preserves that asymmetry and aligns its projection.
    assert abs(pair[1]) < 1e-10
    from aiidalab_widgets_base.data import FUNCTIONAL_GROUPS

    rows = FUNCTIONAL_GROUPS["Methylene =CH2"]
    axial = np.dot(
        np.array(rows[2][1:]) - np.array(rows[1][1:]), np.ones(3) / np.sqrt(3)
    )
    assert pair[0] == pytest.approx(axial, abs=1e-12)
    tools.undo(tools.inspect()["revision"])
    result = preview(
        tools,
        "add",
        [1],
        group="Methylene =CH2",
        direction=[1, 0, 0],
        orient_hydrogen_pair=False,
    )
    assert result["group_orientation"]["source"] == "native template"


@pytest.mark.parametrize("stage", ["apply", "undo"])
@pytest.mark.parametrize("field", ["constraints", "magmoms", "info"])
def test_newer_structure_metadata_survives_stale_edit(draft, stage, field):
    from ase.constraints import FixAtoms
    from ase.io.jsonio import encode

    state, _, tools = draft
    result = preview(tools, "replace_element", [2], element="F")
    if stage == "undo":
        apply(tools, result)
    atoms = state["atoms"]
    if field == "constraints":
        atoms.set_constraint(FixAtoms(indices=[0]))
    elif field == "magmoms":
        atoms.set_initial_magnetic_moments([1, 0, 0, 0, 0])
    else:
        atoms.info["note"] = "manual edit"
    current = encode(atoms)
    with pytest.raises(ValueError):
        if stage == "apply":
            apply(tools, result)
        else:
            tools.undo(tools.inspect()["revision"])
    assert encode(state["atoms"]) == current
