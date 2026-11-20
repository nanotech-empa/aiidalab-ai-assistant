import json

import pytest
from aiida import engine, orm
from aiida.engine import WorkChain
from aiida.tools.pytest_fixtures.configuration import (  # noqa: F401
    aiida_config_factory,
    aiida_profile_factory,
)

from aiidalab_ai_assistant.rerun import register_rerun
from aiidalab_ai_assistant.resources import inspect_cp2k_resources, omp_settings
from aiidalab_ai_assistant.tools import ToolRegistry


class TwoStructures(WorkChain):
    @classmethod
    def define(cls, spec):
        super().define(spec)
        spec.input("structure", valid_type=orm.StructureData)
        spec.input("image.final", valid_type=orm.StructureData)
        spec.input("sampling", valid_type=orm.Int)
        spec.outline(cls.check_inputs)

    def check_inputs(self):
        assert self.inputs.sampling.value == 42


def test_two_neb_continuations_have_independent_single_use_reviews(
    profile, monkeypatch
):
    from aiida.manage import get_manager

    submitted = []

    def continuation(source, *, reviewed=None):
        parent = orm.load_node(source)
        if reviewed is None:
            return {
                "source": {"pk": parent.pk, "uuid": str(parent.uuid)},
                "profile_uuid": str(get_manager().get_profile().uuid),
                "operation": "continue_neb",
            }
        assert reviewed["source"]["pk"] == parent.pk
        submitted.append(parent.pk)
        return {"status": "submitted"}

    monkeypatch.setattr("aiidalab_ai_assistant.neb.continuation", continuation)
    parents = [orm.Int(i).store().pk for i in (1, 2)]
    registry = ToolRegistry()
    register_rerun(registry)
    reviews = [
        registry.call("review_neb_continuation", {"source": pk}) for pk in parents
    ]
    actions = [
        registry.call("submit_aiida_rerun", {"review_id": r["review_id"]})
        for r in reviews
    ]
    assert not submitted
    for action in actions:
        assert registry.approve(action["action_id"])["status"] == "submitted"
        with pytest.raises(KeyError):
            registry.approve(action["action_id"])
    assert submitted == parents


@pytest.fixture(scope="module")
def profile(aiida_config_factory, aiida_profile_factory, tmp_path_factory):  # noqa: F811
    with aiida_config_factory(tmp_path_factory.mktemp("native-rerun")) as config:
        with aiida_profile_factory(config) as loaded:
            yield loaded


def test_rerun_preserves_nested_inputs_and_requires_current_review(
    profile, monkeypatch
):
    first, last, replacement = [
        orm.StructureData(cell=[[2, 0, 0], [0, 2, 0], [0, 0, 2]]).store()
        for _ in range(3)
    ]
    _, source = engine.run_get_node(
        TwoStructures,
        structure=first,
        image={"final": last},
        sampling=orm.Int(42),
        metadata={"label": "original label"},
    )
    registry = ToolRegistry()
    register_rerun(registry)
    args = {"source": source.pk, "structure": str(replacement.pk)}
    ambiguous = registry.call("review_aiida_rerun", args)
    assert "image.final" in ambiguous["error"] and not registry.pending
    review = registry.call(
        "review_aiida_rerun", {**args, "structure_port": "image.final"}
    )
    assert review["changes"]["image.final"]["from"]["uuid"] == last.uuid
    assert review["changes"]["image.final"]["to"]["uuid"] == replacement.uuid
    assert not registry.pending
    assert review["input_ports"]["sampling"]["pk"] == source.inputs.sampling.pk
    pending = registry.call("submit_aiida_rerun", {"review_id": review["review_id"]})
    registry.call("review_aiida_rerun", {"source": str(source.uuid)})
    assert "expired" in registry.approve(pending["action_id"])["error"]

    review = registry.call(
        "review_aiida_rerun", {**args, "structure_port": "image.final"}
    )
    request = {"review_id": review["review_id"]}
    pending = registry.call("submit_aiida_rerun", request)
    assert pending["status"] == "awaiting_confirmation"
    assert pending["review"]["changes"] == review["changes"]
    monkeypatch.setattr(engine, "submit", lambda b: engine.run_get_node(b).node)
    child = orm.load_node(registry.approve(pending["action_id"])["process"]["uuid"])
    assert child.is_finished_ok and child.uuid != source.uuid
    assert child.label == source.label == "original label"
    assert child.inputs.structure.uuid == first.uuid
    assert child.inputs.image.final.uuid == replacement.uuid
    assert child.inputs.sampling.uuid == source.inputs.sampling.uuid
    assert orm.load_node(source.uuid).inputs.image.final.uuid == last.uuid
    assert (
        "expired"
        in registry.call("submit_aiida_rerun", request, approved=True)["error"]
    )
    sampling = orm.Int(24).store()
    changed = registry.call(
        "review_aiida_rerun",
        {
            "source": source.pk,
            "input_nodes": {"sampling": sampling.pk},
        },
    )
    assert list(changed["changes"]) == ["sampling"]
    invalid = registry.call(
        "review_aiida_rerun",
        {
            "source": source.pk,
            "input_nodes": {"sampling": first.pk},
        },
    )
    assert "error" in invalid
    wrong = registry.call(
        "review_aiida_rerun",
        {
            **args,
            "structure": source.inputs.sampling.pk,
            "structure_port": "image.final",
        },
    )
    assert "StructureData" in wrong["error"]


def test_daint_reference_and_configured_rule_are_distinct(profile):
    computer = orm.Computer(
        label="resource-test",
        hostname="daint.alps.cscs.ch",
        scheduler_type="core.slurm",
        transport_type="core.ssh",
    ).store()
    computer.set_mpirun_command(["srun", "--cpu-bind=socket", "/site/mps-wrapper.sh"])
    code = orm.InstalledCode(
        label="cp2k",
        computer=computer,
        filepath_executable="/bin/cp2k",
        default_calc_job_plugin="cp2k",
    )
    code.prepend_text = (
        "#SBATCH --uenv=cp2k/2024.3:v2\nexport OMP_NUM_THREADS=3\n"
        "export PRIVATE=unrelated"
    )
    code.store()
    result = inspect_cp2k_resources(code.pk)
    assert result["configured_openmp"]["threads_per_rank"] == 3
    assert result["uenv_directives"] == ["cp2k/2024.3:v2"]
    assert result["socket_binding"] and result["launcher_uses_mps_wrapper"]
    assert "7 OpenMP threads" in result[
        "daint_reference"
    ] and "PRIVATE" not in json.dumps(result)
    assert str(code.uuid) in {
        x["uuid"] for x in inspect_cp2k_resources()["configured_daint_codes"]
    }
    assert (
        omp_settings("export OMP_NUM_THREADS=$((SLURM_CPUS_PER_TASK-1))", 8)[
            "threads_per_rank"
        ]
        == 7
    )
    assert (
        omp_settings("export OMP_NUM_THREADS=$(custom_wrapper)", 8)["threads_per_rank"]
        is None
    )
