"""Geometry tools for an explicitly supplied structure manager and its importers."""

import hashlib
from pathlib import PurePath

from .forms import atoms_context
from .tools import object_schema

TEXT_STRUCTURE_SUFFIXES = (".xyz", ".extxyz", ".cif", ".pdb", ".mol", ".sdf", ".cdxml")


def search_structures(query="", limit=20, offset=0):
    """Read bounded structure metadata, without returning or retaining ORM nodes."""
    from aiida import orm

    from aiidalab_ai_assistant.operations import profile_name

    profile = profile_name()
    filters = {}
    if query:
        filters["or"] = [
            {"label": {"ilike": f"%{query}%"}},
            {"description": {"ilike": f"%{query}%"}},
        ]
    qb = orm.QueryBuilder().append(
        (orm.StructureData, orm.CifData),
        filters=filters,
        tag="s",
        project=["uuid", "id", "label", "node_type", "ctime"],
    )
    total = qb.count()
    rows = (
        qb.order_by({"s": {"ctime": "desc", "id": "desc"}})
        .offset(offset)
        .limit(limit)
        .all()
    )
    return {
        "profile": profile,
        "total": total,
        "items": [
            dict(
                zip(
                    ("uuid", "pk", "label", "node_type", "created"),
                    [*row[:-1], row[-1].isoformat()],
                    strict=True,
                )
            )
            for row in rows
        ],
        "next_offset": offset + len(rows) if offset + len(rows) < total else None,
    }


class StructureTools:
    def __init__(self, selector):
        self.selector = selector
        self.importers = getattr(selector, "assistant_importers", {})
        self.cdxml = self.importers.get("cdxml")

    def _state(self):
        return self.adapter._state()

    def _require_revision(self, revision):
        self.adapter._require_revision(revision)

    def fields(self):
        cdxml = self.cdxml
        result = {}
        if cdxml is not None and cdxml._cdxml_content is not None:
            for name in (
                "structure_selector",
                "nunits",
                "use_clever_hydrogenation",
                "symmetrize_geometry",
                "resolve_steric_collisions",
                "steric_mode",
                "steric_margin_percent",
            ):
                result["cdxml." + name] = getattr(cdxml, name)
            result.update(
                {
                    "cdxml.minimum_" + "".join(pair): widget
                    for pair, widget in cdxml.minimum_contact_distances.items()
                }
            )
            if cdxml.equivalence_controls.layout.display != "none":
                result.update(
                    zip(
                        ("cdxml.atom_a", "cdxml.atom_b"),
                        cdxml.equivalent_atoms,
                        strict=True,
                    )
                )
            result.update(
                {
                    "cdxml.bracket_" + side: widget
                    for side, widget in cdxml.bracket_shifts.items()
                }
            )
        return result

    def context(self):
        atoms = self.selector.structure
        result = {
            **atoms_context(atoms),
            "structure_imports": list(self.importers),
            "cell_angstrom": atoms.cell.array.tolist() if atoms is not None else None,
        }
        result["selected_atoms_one_based"] = [
            index + 1 for index in getattr(self.selector.viewer, "selection", ())
        ]
        cdxml = self.cdxml
        if cdxml is not None:
            content = cdxml._cdxml_content
            result["cdxml"] = {
                "uploaded": content is not None,
                "filename": getattr(cdxml, "_cdxml_filename", None),
                "sha256": hashlib.sha256(content).hexdigest()
                if content is not None
                else None,
                "choices": list(cdxml.structure_selector.options),
                "atom_pair_needs_apply": cdxml._pair_dirty,
                "applied_atom_ids": cdxml._equivalent_atom_ids,
                "can_create_model": not cdxml.create_button.disabled,
                "message": cdxml.output_message.value,
                "preview_message": cdxml.preview_message.value,
            }
        return result

    def select_atoms(self, indices, expected_revision):
        self._require_revision(expected_revision)
        atoms = self.selector.structure
        if atoms is None or any(index < 1 or index > len(atoms) for index in indices):
            raise ValueError(
                "Select valid one-based atom indices in the current structure."
            )
        self.adapter._review = None
        self.selector.viewer.input_selection = [index - 1 for index in indices]
        return {"status": "selection_updated", "state": self._state()}

    def load_structure(self, identifier, expected_revision):
        from aiida import orm

        from aiidalab_ai_assistant.operations import profile_name

        self._require_revision(expected_revision)
        profile_name()
        database = self.importers.get("database")
        if database is None:
            raise ValueError("The AiiDA database importer is unavailable in this view.")
        node = orm.load_node(int(identifier) if identifier.isdecimal() else identifier)
        try:
            if not isinstance(node, (orm.StructureData, orm.CifData)):
                raise ValueError("Choose an AiiDA StructureData or CifData node.")
            source_pk, source_uuid = node.pk, str(node.uuid)
        finally:
            del node
        self.adapter._review = None
        database.pk_input.value = str(source_pk)
        # Reload through the native GUI, including when this PK was edited before.
        # An ASE copy loses the source node and its calculation/WFN provenance.
        database.structure = None
        database.load_button.click()
        loaded = database.structure
        try:
            if loaded is None or str(loaded.uuid) != source_uuid:
                raise ValueError("The structure was not loaded by the database importer.")
        finally:
            del loaded
        return {
            "status": "structure_loaded",
            "source_uuid": source_uuid,
            "state": self._state(),
            "calculation_run": False,
        }

    def import_structure(self, filename, content, expected_revision):
        cdxml, importers = self.cdxml, self.importers
        self._require_revision(expected_revision)
        suffix = PurePath(filename).suffix.lower()
        if (
            PurePath(filename).name != filename
            or "\\" in filename
            or suffix not in TEXT_STRUCTURE_SUFFIXES
        ):
            raise ValueError(
                "Use a filename with one of: " + ", ".join(TEXT_STRUCTURE_SUFFIXES)
            )
        data = content.encode("utf-8")
        if not data or len(data) > 2 * 1024 * 1024:
            raise ValueError("Supply a nonempty text structure file of at most 2 MiB.")
        if suffix == ".cdxml":
            if cdxml is None:
                raise ValueError("The CDXML importer is unavailable in this view.")
            from datetime import datetime, timezone

            self.adapter._review = None
            cdxml.file_upload.value = (
                {
                    "name": filename,
                    "type": "application/xml",
                    "size": len(data),
                    "content": memoryview(data),
                    "last_modified": datetime.now(timezone.utc),
                },
            )
            return {
                "status": "cdxml_uploaded",
                "state": self._state(),
                "message": "Inspect CDXML messages and choices, then create the model.",
                "calculation_run": False,
            }
        importer = importers.get("file")
        if importer is None:
            raise ValueError("The standard file importer is unavailable in this view.")
        structure = importer._read_structure(filename, data)
        if structure is None:
            raise ValueError(
                "The file could not be imported. " + importer._status_message.message
            )
        try:
            atoms = structure.get_ase() if hasattr(structure, "get_ase") else structure
            atoms = atoms.copy()
        finally:
            del structure
        self.adapter._review = None
        importer.structure = atoms
        return {
            "status": "structure_loaded",
            "state": self._state(),
            "calculation_run": False,
        }

    def cdxml_action(self, action, expected_revision):
        cdxml = self.cdxml
        self._require_revision(expected_revision)
        if cdxml is None or cdxml._cdxml_content is None:
            raise ValueError("Upload a CDXML file in the structure selector first.")
        self.adapter._review = None
        if action == "create_model":
            cdxml.structure = None
            cdxml._on_button_click()
            if cdxml.structure is None:
                raise ValueError(
                    "CDXML model was not created. " + cdxml.output_message.value
                )
        elif action == "apply_atom_pair":
            cdxml._apply_periodic_atom_pair()
        elif action == "reset_atom_pair":
            cdxml._reset_periodic_atom_pair()
        else:
            raise ValueError("Unknown CDXML action.")
        return {
            "status": "cdxml_action_returned",
            "state": self._state(),
            "calculation_run": False,
        }

    def register(self, registry, adapter):
        cdxml, importers = self.cdxml, self.importers
        self.adapter = adapter
        from .structure_editor import StructureEditorTools

        self.editor_tools = StructureEditorTools(
            adapter,
            lambda: self.selector.structure,
            lambda atoms: setattr(self.selector, "structure", atoms),
            lambda: getattr(self.selector.viewer, "selection", ()),
        )
        self.editor_tools.register(registry)
        revision = {"expected_revision": {"type": "string"}}

        def add(name, description, properties, required, handler):
            registry.add(
                name,
                description,
                object_schema(properties, required),
                lambda **args: self.adapter.dispatch(lambda: handler(**args)),
            )

        add(
            "app_select_atoms",
            "Select one-based atom indices for the existing structure editor. "
            "Empty list clears selection.",
            {
                **revision,
                "indices": {
                    "type": "array",
                    "maxItems": 10000,
                    "uniqueItems": True,
                    "items": {"type": "integer", "minimum": 1},
                },
            },
            ["indices", "expected_revision"],
            self.select_atoms,
        )

        add(
            "app_search_structures",
            "Search the AiiDA structure database by label/description "
            "(empty query lists newest). Returns StructureData/CifData UUIDs; "
            "does not change the form.",
            {
                "query": {"type": "string", "maxLength": 200},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50},
                "offset": {"type": "integer", "minimum": 0},
            },
            [],
            search_structures,
        )
        add(
            "app_load_structure",
            "Load an AiiDA StructureData/CifData UUID or local PK into the "
            "visible AiiDA database importer using its PK/load controls, "
            "preserving the original node and calculation history. "
            "Pass expected_revision from the current app_get_state, then inspect "
            "the returned form state. Does not modify the source or run "
            "a calculation.",
            {**revision, "identifier": {"type": "string", "maxLength": 100}},
            ["identifier", "expected_revision"],
            self.load_structure,
        )
        if importers:
            add(
                "app_import_structure",
                "Import supplied text file content through the app's existing CDXML "
                "or standard file reader (XYZ/extXYZ/CIF/PDB/MOL/SDF). CDXML still "
                "requires inspecting the selection and creating its model. "
                "No filesystem paths or SMILES.",
                {
                    **revision,
                    "filename": {"type": "string", "maxLength": 255},
                    "content": {"type": "string", "maxLength": 2 * 1024 * 1024},
                },
                ["filename", "content", "expected_revision"],
                self.import_structure,
            )
        if cdxml is not None:
            add(
                "app_cdxml_action",
                "Use the existing CDXML Create model, Use atom pair, or automatic "
                "matching control on the current upload and settings. "
                "Inspect returned messages; no calculation is run.",
                {
                    **revision,
                    "action": {
                        "enum": ["create_model", "apply_atom_pair", "reset_atom_pair"]
                    },
                },
                ["action", "expected_revision"],
                self.cdxml_action,
            )
