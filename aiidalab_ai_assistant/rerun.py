"""Prepare and submit a new AiiDA process from its recorded inputs."""

from uuid import uuid4

from .diagnostics import validate_identifier
from .operations import profile_name
from .tools import object_schema


def load_identifier(identifier):
    from aiida import orm

    identifier = validate_identifier(str(identifier))
    return orm.load_node(int(identifier) if identifier.isdecimal() else identifier)


def node_ref(node):
    return {"pk": node.pk, "uuid": str(node.uuid)}


def replace_inputs(builder, links, replacements):
    """Resolve stored data at existing ports, including dynamic namespaces."""
    from aiida import orm

    changes, resolved = {}, {}
    for port, identifier in replacements.items():
        if port not in links:
            raise ValueError(f"No recorded input at {port}. Review the input ports.")
        old, new = links[port], load_identifier(identifier)
        if not isinstance(new, orm.Data):
            raise ValueError(f"{port} requires a stored data node.")
        if isinstance(old, (orm.StructureData, orm.CifData)) and not isinstance(
            new, (orm.StructureData, orm.CifData)
        ):
            raise ValueError(
                "The replacement must be a stored StructureData or CifData."
            )
        namespace = builder
        *path, key = port.split(".")
        for part in path:
            namespace = namespace[part]
        namespace[key] = new  # Use the process port's native serializer/validator.
        resolved[port] = new
        if old.uuid != new.uuid:
            changes[port] = {"from": node_ref(old), "to": node_ref(new)}
    return changes, resolved


def update_orca(builder, links, orca_basis, changes):
    from aiida import orm

    if orca_basis is not None:
        values = builder.settings.get_dict()
        if values.get("basis") != orca_basis:
            changes["settings.basis"] = {"from": values.get("basis"), "to": orca_basis}
            builder.settings = orm.Dict(dict={**values, "basis": orca_basis})
    if {"settings", "settings.basis", "structure", "code"} & changes.keys():
        from aiida_empa_orca.settings import normalize_settings, validate_molecule

        validate_molecule(
            builder.structure, normalize_settings(builder.settings.get_dict())
        )
        if any(p == "reuse_source" or p.startswith("reuse.") for p in changes):
            raise ValueError("Choose new electronic inputs or explicit reused results.")
        # Explicit ORCA reuse ports identify results computed with the OLD inputs.
        # The workflow's ordinary compute path is selected by omitting these links.
        for port in ("reuse_source", "reuse"):
            if port in links or any(p.startswith(port + ".") for p in links):
                for p, node in links.items():
                    if p == port or p.startswith(port + "."):
                        changes[p] = {"from": node_ref(node), "to": None}
                del builder[port]


def rebuild(
    source,
    structure=None,
    structure_port=None,
    orca_basis=None,
    input_nodes=None,
    *,
    submit=False,
):
    from aiida import orm
    from aiida.common.links import LinkType
    from aiida.engine import submit as submit_process
    from aiida.manage import get_manager

    from .neb import NEB_TYPES, band_options, is_band

    profile_name()
    parent = load_identifier(source)
    if not isinstance(parent, (orm.WorkChainNode, orm.CalcJobNode)):
        raise ValueError("Choose the PK or UUID of a WorkChain or CalcJob.")
    builder = parent.get_builder_restart()
    if parent.process_type in NEB_TYPES and not builder.options:
        bands = [child for child in parent.called if is_band(child)]
        if len(bands) != 1:
            raise ValueError("Cannot recover unambiguous NEB scheduler options.")
        builder.options = band_options(bands[0])
    links = {
        link.link_label.replace("__", "."): link.node
        for link in parent.base.links.get_incoming(
            link_type=(LinkType.INPUT_CALC, LinkType.INPUT_WORK)
        ).all()
    }
    structures = {
        port: node_ref(node)
        for port, node in links.items()
        if isinstance(node, (orm.StructureData, orm.CifData))
    }
    replacements = dict(input_nodes or {})
    if structure_port and structure is None:
        raise ValueError("Supply the replacement structure for this port.")
    if structure is not None:
        if not structure_port and len(structures) == 1:
            structure_port = next(iter(structures))
        if structure_port not in structures:
            raise ValueError(f"Choose a stored structure input port from {structures}.")
        if structure_port in replacements:
            raise ValueError(f"Supply the new {structure_port} only once.")
        new_structure = load_identifier(structure)
        if not isinstance(new_structure, (orm.StructureData, orm.CifData)):
            raise ValueError(
                "The replacement must be a stored StructureData or CifData."
            )
        replacements[structure_port] = str(new_structure.uuid)
    if orca_basis is not None and "settings" in replacements:
        raise ValueError("Choose a stored settings input or a basis override.")
    changes, resolved = replace_inputs(builder, links, replacements)
    if isinstance(parent, orm.CalcJobNode) and parent.computer is not None:
        # The execution computer is not a provenance input port (e.g. portable Codes).
        computer = getattr(resolved.get("code"), "computer", None) or parent.computer
        builder.metadata.computer = computer
        if computer.uuid != parent.computer.uuid:
            changes["metadata.computer"] = {
                "from": node_ref(parent.computer),
                "to": node_ref(computer),
            }

    orca = parent.process_type in (
        "aiida.workflows:empa_orca.reference",
        "aiida.workflows:empa_orca.geometry",
    )
    if orca:
        update_orca(builder, links, orca_basis, changes)
    elif orca_basis is not None:
        raise ValueError("Basis overrides require an EMPA ORCA molecular workflow.")

    error = builder.process_class.spec().inputs.validate(builder._inputs(prune=True))
    if error:
        raise ValueError(str(error))
    if submit:
        result = submit_process(builder)
        return {
            "status": "submitted",
            "source": node_ref(parent),
            "process": node_ref(result),
        }

    effective_inputs = links | resolved
    codes = {
        p: n.full_label
        for p, n in effective_inputs.items()
        if isinstance(n, orm.AbstractCode)
    }
    result = {
        "source": node_ref(parent),
        "process_type": parent.process_type,
        "structure_inputs": structures,
        "input_ports": {
            p: {"pk": n.pk, "type": type(n).__name__} for p, n in links.items()
        },
        "codes": codes,
        "changes": changes,
        "recorded_input_count": len(links),
        "profile_uuid": str(get_manager().get_profile().uuid),
        "cache_policy": (
            "New process with recorded cache settings. Cached results may be reused."
        ),
    }
    if isinstance(parent, orm.CalcJobNode) or parent.process_type in NEB_TYPES:
        options = (
            parent.get_options()
            if isinstance(parent, orm.CalcJobNode)
            else builder.options
        )
        result["scheduler_options"] = {
            key: options[key]
            for key in (
                "resources",
                "max_wallclock_seconds",
                "max_memory_kb",
                "queue_name",
                "account",
            )
            if key in options
        }
    if changes:
        result["retained_remote_inputs"] = [
            p
            for p, n in links.items()
            if isinstance(n, orm.RemoteData) and p not in changes
        ]
    if orca:
        settings = builder.settings.get_dict()
        result["settings"] = {
            k: settings[k]
            for k in (
                "basis",
                "method",
                "charge",
                "multiplicity",
                "nprocs",
                "memory_mb",
                "wallclock_seconds",
            )
            if k in settings
        }
        result["options"] = {
            k: effective_inputs[k].value
            for k in (
                "character_enabled",
                "force_recompute",
                "bypass_cache",
                "optimize",
            )
            if k in links
        }
    return result, dict(
        source=str(parent.uuid),
        input_nodes={port: str(node.uuid) for port, node in resolved.items()},
        orca_basis=orca_basis,
    )


def register_rerun(registry):
    from aiida.manage import get_manager

    current = {}

    def review(**kwargs):
        result, arguments = rebuild(**kwargs)
        # A revised draft supersedes only the same source and operation.
        return remember(result, arguments, "rerun")

    def remember(result, arguments, kind):
        for key, (saved, _, operation) in list(current.items()):
            if operation == kind and saved["source"] == result["source"]:
                del current[key]
        review_id = str(uuid4())
        current[review_id] = (result, arguments, kind)
        return {**result, "review_id": review_id}

    def review_neb(source):
        from .neb import continuation

        result = continuation(source)
        return remember(result, {"source": result["source"]["uuid"]}, "continue_neb")

    def describe(review_id):
        if review_id not in current:
            raise ValueError("This review expired or was used. Review the rerun again.")
        result, _, _ = current[review_id]
        return {
            k: v for k, v in result.items() if k not in ("profile_uuid", "input_ports")
        }

    def execute(review_id):
        prepared = current.pop(review_id, None)
        if prepared is None:
            raise ValueError("This review expired or was used. Review the rerun again.")
        profile_name()
        result, arguments, kind = prepared
        if str(get_manager().get_profile().uuid) != result["profile_uuid"]:
            raise ValueError("This review belongs to another AiiDA profile.")
        if kind == "continue_neb":
            from .neb import continuation

            return continuation(**arguments, reviewed=result)
        return rebuild(**arguments, submit=True)

    identifier = {"type": ["integer", "string"]}
    registry.add(
        "review_neb_continuation",
        "Prepare a native EMPA CP2K NEB continuation from the final saved band. "
        "Use once per source even when several continuations are requested. Returns "
        "the replica grouping, allocation and review_id for submit_aiida_rerun.",
        object_schema({"source": identifier}, ["source"]),
        review_neb,
    )
    registry.add(
        "review_aiida_rerun",
        "Rebuild a WorkChain or CalcJob directly in AiiDA from its PK/UUID. "
        "Omit overrides to copy exactly or inspect ports. Supply structure (PK/UUID), "
        "structure_port if ambiguous, an EMPA ORCA basis or input_nodes mapping other "
        "recorded port paths to replacement data PKs/UUIDs. Returns changes "
        "and a review_id. No GUI, storage writes or submission.",
        object_schema(
            {
                "source": identifier,
                "structure": identifier,
                "structure_port": {"type": "string"},
                "orca_basis": {"type": "string"},
                "input_nodes": {"type": "object", "additionalProperties": identifier},
            },
            ["source"],
        ),
        review,
    )
    registry.add(
        "submit_aiida_rerun",
        "Offer the reviewed native AiiDA submission for the user's "
        "confirmation. Return the new PK/UUID after execution.",
        object_schema({"review_id": {"type": "string"}}, ["review_id"]),
        execute,
        action=True,
        describe=describe,
    )
