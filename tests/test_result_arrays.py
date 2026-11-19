import io
import json
import zipfile

import numpy as np
import pytest
from aiida import orm
from aiida.tools.pytest_fixtures.configuration import (  # noqa: F401
    aiida_config_factory,
    aiida_profile_factory,
)

from aiidalab_ai_assistant import result_arrays


@pytest.fixture(scope="module")
def profile(aiida_config_factory, aiida_profile_factory, tmp_path_factory):  # noqa: F811
    with aiida_config_factory(tmp_path_factory.mktemp("array-inspection")) as config:
        with aiida_profile_factory(config) as loaded:
            yield loaded


def stored(content, filename="arrays.npz"):
    node = orm.FolderData()
    node.base.repository.put_object_from_filelike(io.BytesIO(content), filename)
    return node.store().uuid


def test_inventory_pages_preserve_shape_values_and_bytes(profile):
    stream = io.BytesIO()
    levels = np.array([[-2.7, -1e-15, 2e-15], [2.7, 5.4, 8.1]])
    np.savez_compressed(stream, levels=levels, weights=np.asfortranarray(np.eye(3)))
    original = stream.getvalue()
    uid = stored(original)
    inventory = result_arrays.inspect_result_array(uid, "arrays.npz")
    assert inventory["arrays"]["levels"]["shape"] == [2, 3]
    assert inventory["arrays"]["weights"]["storage_order"] == "F"
    first = result_arrays.inspect_result_array(uid, "arrays.npz", "levels", limit=2)
    second = result_arrays.inspect_result_array(uid, "arrays.npz", "levels", offset=2)
    assert first["values"] + second["values"] == levels.ravel().tolist()
    assert first["next_offset"] == 2 and second["next_offset"] is None
    content = orm.load_node(uid).base.repository.get_object_content(
        "arrays.npz", mode="rb"
    )
    assert content == original


def test_complex_and_nonfinite_are_explicit(profile):
    stream = io.BytesIO()
    np.save(
        stream, np.array([1 + 2j, complex(float("nan"), 3), complex(4, float("inf"))])
    )
    node = orm.SinglefileData(
        file=io.BytesIO(stream.getvalue()), filename="orbital.npy"
    ).store()
    result = result_arrays.inspect_result_array(node.uuid, array_name="array")
    assert result["values"] == [
        {"real": 1, "imag": 2},
        {"real": None, "imag": 3},
        {"real": 4, "imag": None},
    ]
    assert result["nonfinite_in_slice"] == 2
    json.dumps(result, allow_nan=False)


def test_pickle_paths_and_unbounded_arguments_rejected(profile):
    stream = io.BytesIO()
    np.savez(stream, unsafe=np.array([{"x": "not executable"}], dtype=object))
    uid = stored(stream.getvalue())
    inventory = result_arrays.inspect_result_array(uid, "arrays.npz")
    assert not inventory["arrays"]["unsafe"]["readable"]
    with pytest.raises(ValueError, match="object/pickle"):
        result_arrays.inspect_result_array(uid, "arrays.npz", "unsafe")
    for filename in [
        "/tmp/arrays.npz",
        "../arrays.npz",
        "x/../../arrays.npz",
        "text.txt",
    ]:
        with pytest.raises(ValueError):
            result_arrays.inspect_result_array(uid, filename)
    for kwargs in [{"offset": -1}, {"limit": 201}, {"limit": 0}]:
        with pytest.raises(ValueError):
            result_arrays.inspect_result_array(uid, "arrays.npz", **kwargs)
    with pytest.raises(ValueError, match="FolderData"):
        result_arrays.inspect_result_array(orm.Dict(dict={"x": 1}).store().uuid)


def test_size_limits_before_loading(profile, monkeypatch):
    stream = io.BytesIO()
    np.savez_compressed(stream, large=np.zeros(1000))
    uid = stored(stream.getvalue())
    monkeypatch.setattr(result_arrays, "MAX_ARRAY_BYTES", 1000)
    monkeypatch.setattr(
        np, "load", lambda *a, **k: pytest.fail("Must reject before load")
    )
    with pytest.raises(ValueError, match="uncompressed"):
        result_arrays.inspect_result_array(uid, "arrays.npz", "large")
    header = io.BytesIO()
    np.lib.format.write_array_header_1_0(
        header, {"descr": "<f8", "fortran_order": False, "shape": (1000000000,)}
    )
    with pytest.raises(ValueError, match="uncompressed"):
        result_arrays.inspect_result_array(
            stored(header.getvalue(), "large.npy"), "large.npy", "array"
        )
    monkeypatch.setattr(result_arrays, "MAX_FILE_BYTES", 10)
    with pytest.raises(ValueError, match="8 MiB"):
        result_arrays.inspect_result_array(uid, "arrays.npz")


def test_duplicate_archive_keys_rejected(profile):
    array = io.BytesIO()
    np.save(array, np.arange(2))
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("levels.npy", array.getvalue())
        with pytest.warns(UserWarning):
            z.writestr("levels.npy", array.getvalue())
    with pytest.raises(ValueError, match="duplicate"):
        result_arrays.inspect_result_array(stored(archive.getvalue()), "arrays.npz")


def test_mixed_archive_metadata_does_not_block_numeric_data(profile):
    stream = io.BytesIO()
    np.savez(
        stream,
        levels=np.array([1.2, 3.4]),
        labels=np.array(["G", "X"]),
        absent_spin_channel=np.array(None, dtype=object),
    )
    uid = stored(stream.getvalue())
    inventory = result_arrays.inspect_result_array(uid, "arrays.npz")["arrays"]
    assert inventory["levels"]["readable"]
    assert not inventory["labels"]["readable"]
    assert not inventory["absent_spin_channel"]["readable"]
    assert result_arrays.inspect_result_array(uid, "arrays.npz", "levels")[
        "values"
    ] == [1.2, 3.4]
    with pytest.raises(ValueError, match="object/pickle"):
        result_arrays.inspect_result_array(uid, "arrays.npz", "absent_spin_channel")
