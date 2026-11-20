"""Read CP2K launch evidence from the configured Code and Computer, without SSH."""

import re
from importlib.resources import files
from pathlib import PurePosixPath

from .operations import profile_name
from .tools import object_schema


def omp_settings(text, cpus):
    """Recognize simple assignments only. Never evaluate site-provided shell."""
    rules = []
    for line in text.splitlines():
        match = re.fullmatch(r"\s*(?:export\s+)?OMP_NUM_THREADS=(.*?)\s*(?:#.*)?", line)
        if match:
            rules.append(match[1].strip().strip('"'))
        elif "OMP_NUM_THREADS=" in line.partition("#")[0]:
            return {"rule": "unknown", "threads_per_rank": None}
    if len(set(rules)) != 1:
        return {"rule": "unknown", "threads_per_rank": None}
    expression = re.sub(r"\s+", "", rules[0])
    known = {
        "$((SLURM_CPUS_PER_TASK-1))": ("cpus_per_task - 1", cpus - 1),
        "$((SLURM_CPUS_PER_TASK>1?SLURM_CPUS_PER_TASK-1:1))": (
            "max(1, cpus_per_task - 1)",
            max(1, cpus - 1),
        ),
        "$SLURM_CPUS_PER_TASK": ("cpus_per_task", cpus),
        "${SLURM_CPUS_PER_TASK}": ("cpus_per_task", cpus),
    }
    if re.fullmatch(r"[1-9]\d{0,3}", expression):
        return {"rule": "fixed", "threads_per_rank": int(expression)}
    rule, count = known.get(expression, ("unknown", None))
    return {"rule": rule, "threads_per_rank": count}


def inspect_cp2k_resources(code=None, cpus_per_rank=8):
    from aiida import orm

    profile_name()
    guide = (
        files("aiidalab_ai_assistant").joinpath("knowledge/daint-cp2k.md").read_text()
    )
    if code is None:
        computers = (
            orm.QueryBuilder()
            .append(
                orm.Computer, filters={"hostname": "daint.alps.cscs.ch"}, tag="computer"
            )
            .append(
                orm.InstalledCode,
                with_computer="computer",
                filters={"attributes.input_plugin": "cp2k"},
            )
        )
        return {
            "daint_reference": guide,
            "configured_daint_codes": [
                {"uuid": str(c.uuid), "label": c.full_label} for (c,) in computers.all()
            ],
        }
    code = orm.load_code(int(code) if str(code).isdecimal() else code)
    if (
        not isinstance(code, orm.InstalledCode)
        or code.default_calc_job_plugin != "cp2k"
    ):
        raise ValueError("Select an installed CP2K Code by PK, UUID or full label.")
    computer = code.computer
    prepend = "\n".join([computer.get_prepend_text(), code.prepend_text])
    launcher = computer.get_mpirun_command()
    names = {PurePosixPath(token).name for token in launcher}
    result = {
        "code": code.full_label,
        "code_uuid": str(code.uuid),
        "host": computer.hostname,
        "scheduler": computer.scheduler_type,
        "transport": computer.transport_type,
        "executable": PurePosixPath(code.filepath_executable).name,
        "requested_cpus_per_rank": cpus_per_rank,
        "configured_openmp": omp_settings(prepend, cpus_per_rank),
        "launcher_mentions_srun": "srun" in names,
        "launcher_uses_mps_wrapper": "mps-wrapper.sh" in names,
        "socket_binding": "--cpu-bind=socket" in launcher,
        "gpu_aware_mpi_setting": bool(
            re.search(
                r"(?m)^\s*(?:export )?MPICH_GPU_SUPPORT_ENABLED=1\s*(?:#.*)?$", prepend
            )
        ),
        "uenv_directives": re.findall(
            r"(?m)^\s*#SBATCH\s+--uenv[= ]([\w./:@+-]+)", prepend
        ),
        "evidence": (
            "Static Code and Computer declarations. Job-level overrides and external "
            "wrappers can change runtime behavior."
        ),
    }
    if computer.hostname.lower().rstrip(".") == "daint.alps.cscs.ch":
        result["daint_reference"] = guide
    elif computer.transport_type == "core.local":
        result["guidance"] = (
            "Check the local CPU and memory allocation against the form's nodes, MPI "
            "ranks, CPUs per rank and per-process HFX memory before submission."
        )
    return result


def register_resource_advice(registry):
    registry.add(
        "inspect_cp2k_resources",
        "Read CP2K Code/Computer launch settings (no SSH) and the CSCS Daint reference "
        "when applicable. Omit code to list Daint choices. Pass the selected Code PK, "
        "UUID or full label and proposed cpus_per_rank to interpret its OpenMP rule.",
        object_schema(
            {
                "code": {"type": ["integer", "string"]},
                "cpus_per_rank": {"type": "integer", "minimum": 1, "maximum": 4096},
            }
        ),
        inspect_cp2k_resources,
    )
