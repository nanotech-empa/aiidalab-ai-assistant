"""Review a continuation using the EMPA NEB workflow's native restart port."""

import json

from .operations import profile_name
from .rerun import load_identifier, node_ref

NEB_TYPES = {
    "aiida.workflows:nanotech_empa.cp2k.neb",
    "aiida_nanotech_empa.workflows.cp2k.neb_workchain.Cp2kNebWorkChain",
}


def band_options(band):
    options = band.get_options()
    # The workflow generates wavefunction staging commands for the selected band.
    options.pop("prepend_text", None)
    options.pop("parser_name", None)
    return options


def is_band(node):
    from aiida import orm

    return (
        isinstance(node, orm.CalcJobNode)
        and "parameters" in node.inputs
        and node.inputs.parameters.get_dict().get("GLOBAL", {}).get("RUN_TYPE")
        == "BAND"
    )


def continuation(source, *, reviewed=None):
    from aiida import engine, orm
    from aiida.manage import get_manager

    profile_name()
    parent = load_identifier(source)
    if (
        not isinstance(parent, orm.WorkChainNode)
        or parent.process_type not in NEB_TYPES
    ):
        raise ValueError("Choose an EMPA CP2K NEB WorkChain.")
    if not parent.is_terminated:
        raise ValueError("The selected NEB is still active.")
    params = parent.inputs.neb_params.get_dict()
    count = params["number_of_replica"]
    ranks = params.get("nproc_rep")
    outputs = parent.outputs
    if count < 2:
        raise ValueError("At least two saved replicas are required.")
    replicas = []
    for i in range(count):
        label = f"opt_replica_{i:03d}"
        image = outputs[label] if label in outputs else None
        if not isinstance(image, orm.StructureData):
            raise ValueError(f"Missing saved replica {label} from NEB {parent.pk}.")
        replicas.append(image)
    band = replicas[0].creator
    if (
        not is_band(band)
        or band.caller != parent
        or any(image.creator != band for image in replicas)
    ):
        raise ValueError(
            "The saved replicas must come from the parent's CP2K BAND calculation."
        )
    options = band_options(band)
    resources = options["resources"]
    total = (
        band.computer.get_scheduler()
        .create_job_resource(**resources)
        .get_tot_num_mpiprocs()
    )
    if not ranks or ranks < 1 or total % ranks:
        raise ValueError(
            "The BAND allocation does not divide into the saved NPROC_REP."
        )
    groups = total // ranks
    builder = parent.get_builder_restart()
    for key in ("replicas", "wfn_cp_commands"):
        if key in builder:
            del builder[key]
    builder.restart_from = orm.Str(str(parent.uuid))
    builder.options = options
    error = builder.process_class.spec().inputs.validate(builder._inputs(prune=True))
    if error:
        raise ValueError(str(error))
    # The small input dictionaries normally fit in the review. Large site
    # lists stay accessible by their recorded node identifiers.
    settings = {}
    for port in ("neb_params", "sys_params", "dft_params"):
        node = parent.inputs[port]
        values = node.get_dict()
        entry = node_ref(node)
        if len(json.dumps(values)) <= 4096:
            entry["values"] = values
        else:
            entry["read_with"] = ["node", "attributes", str(node.pk)]
        settings[port] = entry
    result = {
        "operation": "continue_neb",
        "source": node_ref(parent),
        "profile_uuid": str(get_manager().get_profile().uuid),
        "band_calculation": node_ref(band),
        "replicas": [node_ref(image) for image in replicas],
        "code": parent.inputs.code.full_label,
        "code_uuid": str(parent.inputs.code.uuid),
        "settings": settings,
        "resources": resources,
        "structure": node_ref(parent.inputs.structure),
        "protocol": parent.inputs.protocol.value,
        "wallclock_seconds": options["max_wallclock_seconds"],
        "mpi_ranks": total,
        "nproc_rep": ranks,
        "parallel_groups": groups,
        "replicas_per_group": (count + groups - 1) // groups,
    }
    if reviewed is None:
        return result
    if result != reviewed:
        raise ValueError("The continuation has changed. Review it again.")
    child = engine.submit(builder)
    return {
        "status": "submitted",
        "source": node_ref(parent),
        "process": node_ref(child),
    }
