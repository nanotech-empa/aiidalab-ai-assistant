"""Bounded inspection of saved numerical arrays, without rerunning a solver."""

import io
import math
import zipfile
from pathlib import PurePosixPath

MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_ARRAY_BYTES = 32 * 1024 * 1024
MAX_ARRAYS = 64


def inspect_result_array(identifier, filename="", array_name="", offset=0, limit=50):
    """Inventory an NPZ/NPY result, or read a bounded C-order slice verbatim."""
    import numpy as np
    from aiida import orm

    from .diagnostics import validate_identifier
    from .operations import profile_name

    profile_name()
    identifier = validate_identifier(identifier)
    if not 0 <= offset or not 1 <= limit <= 200:
        raise ValueError("Use a nonnegative offset and a limit from 1 to 200.")
    node = orm.load_node(int(identifier) if identifier.isdecimal() else identifier)
    if not isinstance(node, (orm.FolderData, orm.SinglefileData)):
        raise ValueError("Select a FolderData or SinglefileData result UUID.")
    if not filename and isinstance(node, orm.SinglefileData):
        filename = node.filename
    path = PurePosixPath(filename)
    if not filename or path.is_absolute() or ".." in path.parts or "\\" in filename:
        raise ValueError("Use a relative repository filename, not a filesystem path.")
    if path.suffix.lower() not in {".npz", ".npy"}:
        raise ValueError("This tool reads numeric NPZ/NPY files only.")
    with node.base.repository.open(filename, mode="rb") as handle:
        content = handle.read(MAX_FILE_BYTES + 1)
    source_uuid = node.uuid
    del node
    if len(content) > MAX_FILE_BYTES:
        raise ValueError("Result file exceeds the 8 MiB inspection limit.")

    def header(stream):
        version = np.lib.format.read_magic(stream)
        if version == (1, 0):
            shape, fortran, dtype = np.lib.format.read_array_header_1_0(stream)
        elif version == (2, 0):
            shape, fortran, dtype = np.lib.format.read_array_header_2_0(stream)
        else:
            raise ValueError("Unsupported NPY header version for bounded inspection.")
        readable = not (dtype.hasobject or dtype.fields) and dtype.kind in "biufc"
        size = math.prod(shape)
        if size * dtype.itemsize > MAX_ARRAY_BYTES:
            raise ValueError("Array exceeds the 32 MiB uncompressed inspection limit.")
        return {
            "shape": list(shape),
            "dtype": str(dtype),
            "size": size,
            "storage_order": "F" if fortran else "C",
            "readable": readable,
            "unsupported_reason": None
            if readable
            else (
                "Only plain numeric arrays can be read; object/pickle and text "
                "entries are inventoried without loading their contents."
            ),
        }

    inventory = {}
    if path.suffix.lower() == ".npz":
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            members = archive.infolist()
            if (
                len(members) > MAX_ARRAYS
                or sum(m.file_size for m in members) > MAX_ARRAY_BYTES
            ):
                raise ValueError("Archive exceeds 64 arrays or 32 MiB uncompressed.")
            for member in members:
                if not member.filename.endswith(".npy"):
                    raise ValueError("NPZ contains a non-array member.")
                name = member.filename[:-4]
                if name in inventory:
                    raise ValueError("NPZ contains duplicate array names.")
                with archive.open(member) as stream:
                    inventory[name] = header(stream)
    else:
        inventory["array"] = header(io.BytesIO(content))
    result = {
        "source_uuid": source_uuid,
        "filename": filename,
        "arrays": inventory,
        "scope": (
            "Stored numerical data only; no solver, transformations or file writes."
        ),
    }
    if not array_name:
        return result
    if array_name not in inventory:
        raise ValueError("Unknown array name; inspect the returned inventory first.")
    if not inventory[array_name]["readable"]:
        raise ValueError(inventory[array_name]["unsupported_reason"])
    loaded = np.load(io.BytesIO(content), allow_pickle=False)
    try:
        values = (
            loaded[array_name] if isinstance(loaded, np.lib.npyio.NpzFile) else loaded
        )
        flat = values.ravel(order="C")
        selected = flat[offset : offset + limit]
        if values.dtype.kind == "c":
            data = [
                {
                    "real": float(v.real) if np.isfinite(v.real) else None,
                    "imag": float(v.imag) if np.isfinite(v.imag) else None,
                }
                for v in selected
            ]
        else:
            data = [v.item() if np.isfinite(v) else None for v in selected]
        result.update(
            array_name=array_name,
            offset=offset,
            values=data,
            index_convention="Zero-based flattened C order; use shape to recover axes.",
            next_offset=offset + len(data) if offset + len(data) < flat.size else None,
            nonfinite_in_slice=int(np.count_nonzero(~np.isfinite(selected))),
            nonfinite_representation=(
                "Nonfinite real/imaginary components are null, never zero."
            ),
            units="Not inferred from the file: inspect linked model/result metadata.",
        )
    finally:
        if isinstance(loaded, np.lib.npyio.NpzFile):
            loaded.close()
    return result
