from types import SimpleNamespace

import numpy as np
import pytest
from aiida import engine, orm
from aiida.tools.pytest_fixtures.configuration import (  # noqa: F401
    aiida_config_factory,
    aiida_profile_factory,
)
from aiidalab_widgets_base import StructureBrowserWidget, StructureManagerWidget
from ase import Atoms

from aiidalab_ai_assistant.forms import FormAdapter
from aiidalab_ai_assistant.structures import StructureTools


@pytest.fixture(scope="module")
def profile(aiida_config_factory, aiida_profile_factory, tmp_path_factory):  # noqa: F811
    with aiida_config_factory(tmp_path_factory.mktemp("structure-loading")) as config:
        with aiida_profile_factory(config) as loaded:
            yield loaded


@pytest.fixture
def source(profile):
    @engine.calcfunction
    def calculated_structure(structure):
        return structure.clone()

    atoms = Atoms("HH", positions=[[0, 0, 0], [0, 0, 0.75]], cell=[8, 9, 10])
    atoms.set_tags([0, 1])
    return calculated_structure(orm.StructureData(ase=atoms)).uuid


@pytest.fixture
def draft(profile):
    browser = StructureBrowserWidget(title="AiiDA database")
    selector = StructureManagerWidget(
        importers=[browser], editors=[], storable=False, node_class="StructureData"
    )
    selector.assistant_importers = {"database": browser}
    tools = StructureTools(selector)
    tools.adapter = FormAdapter("test", lambda: {}, context=tools.context)
    yield tools, selector, browser
    for widget in (selector.viewer, selector, browser):
        widget.close()


@pytest.mark.parametrize("identifier_kind", ["uuid", "pk"])
def test_database_load_keeps_original_node_and_creator(source, draft, identifier_kind):
    tools, selector, browser = draft
    original = orm.load_node(source)
    identifier = source if identifier_kind == "uuid" else str(original.pk)
    count = orm.QueryBuilder().append(orm.Node).count()
    tools.adapter._review = ("submit", "previous revision")

    result = tools.load_structure(identifier, tools._state()["revision"])

    assert selector.structure_node.is_stored
    assert selector.structure_node.uuid == source
    assert selector.structure_node.creator.uuid == original.creator.uuid
    assert browser.pk_input.value == str(original.pk)
    assert browser.results.value.uuid == source
    assert np.array_equal(selector.structure.positions, original.get_ase().positions)
    assert np.array_equal(selector.structure.get_tags(), original.get_ase().get_tags())
    assert orm.QueryBuilder().append(orm.Node).count() == count
    assert tools.adapter._review is None
    assert result["source_uuid"] == source and not result["calculation_run"]


def test_reloading_same_pk_discards_draft_edits_and_restores_provenance(source, draft):
    tools, selector, browser = draft
    identifier = str(orm.load_node(source).pk)
    tools.load_structure(identifier, tools._state()["revision"])
    edited = selector.structure.copy()
    edited.positions[0, 0] += 1.0
    selector.structure = edited
    assert not selector.structure_node.is_stored

    tools.load_structure(identifier, tools._state()["revision"])

    assert selector.structure_node.uuid == source
    assert selector.structure_node.creator is not None
    assert selector.structure.positions[0, 0] == 0.0
    assert browser.structure.uuid == source


def test_stale_load_cannot_replace_current_structure(source, draft):
    tools, selector, browser = draft
    revision = tools._state()["revision"]
    tools.load_structure(source, revision)
    with pytest.raises(ValueError, match="changed"):
        tools.load_structure(source, revision)
    assert selector.structure_node.uuid == source


def test_missing_database_importer_does_not_fall_back_to_ase_copy(source):
    selector = SimpleNamespace(assistant_importers={})
    tools = StructureTools(selector)
    tools.adapter = FormAdapter("test", lambda: {})
    with pytest.raises(ValueError, match="database.*unavailable"):
        tools.load_structure(source, tools._state()["revision"])
    assert not hasattr(selector, "input_structure")


def test_load_requires_successful_native_callback(source, draft, monkeypatch):
    tools, selector, browser = draft
    monkeypatch.setattr(browser.load_button, "click", lambda: None)
    with pytest.raises(ValueError, match="not loaded"):
        tools.load_structure(source, tools._state()["revision"])
    assert selector.structure_node is None


def test_invalid_node_does_not_change_selection(source, draft):
    tools, selector, browser = draft
    tools.load_structure(source, tools._state()["revision"])
    invalid = orm.Int(1).store().uuid
    with pytest.raises(ValueError, match="StructureData or CifData"):
        tools.load_structure(invalid, tools._state()["revision"])
    assert selector.structure_node.uuid == source
