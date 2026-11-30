

# Public surface: re-export the IO entry points so callers do not need to know
# which submodule a writer lives in.
from .mesh_io import (  # noqa: E402
    write_stl, read_stl, write_obj, read_obj, write_glb, read_glb,
    write_3mf, read_3mf,
)


def write_step(assembly_or_shape, path):
    """Write the fused metal B-rep as STEP and verify by reading it back."""
    from ..occt_kernel import import_step
    shape = getattr(assembly_or_shape, "fused_metal_brep", assembly_or_shape)
    if shape is None:
        raise RuntimeError("no fused metal B-rep available (build with OCCT)")
    info = shape.export_step(path)
    info["verification"] = import_step(path)
    info["volume_mm3"] = round(float(shape.volume()), 4)
    return info


def read_step(path):
    """Independent read-back of a STEP file: roots, solids and volume."""
    from ..occt_kernel import import_step
    r = import_step(path)
    return {
        "readable": bool(r.get("ok")),
        "solids": int(r.get("roots") or 0),
        "volume_mm3": r.get("volume"),
        "error": r.get("error"),
    }
