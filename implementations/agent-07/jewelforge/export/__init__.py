

# Public surface: re-export the IO entry points so callers do not need to know
# which submodule a writer lives in.
from .mesh_io import (  # noqa: E402
    write_stl, read_stl, write_obj, read_obj, write_glb, read_glb,
    write_3mf, read_3mf,
)


STEP_FACE_LIMIT = 12000


def step_feasibility(shape) -> dict:
    """Can this B-rep be written as a usable STEP file?

    A B-rep sewn from a triangle mesh carries one trimmed surface per triangle, so
    the file grows ~2.6 kB per face. The openwork veil at 63 502 faces produced a
    166 MB STEP - unusable in a machine shop and over the workspace budget. Refuse
    it explicitly instead of shipping a monster file.
    """
    try:
        n = int(shape.count("face"))
    except Exception:
        return {"ok": True, "faces": None, "reason": None}
    est_mb = n * 2.6 / 1024.0
    if n > STEP_FACE_LIMIT:
        return {"ok": False, "faces": n, "estimated_mb": round(est_mb, 1),
                "reason": (f"a sewn B-rep of {n} faces would write a ~{est_mb:.0f} MB "
                           f"STEP file (limit {STEP_FACE_LIMIT} faces); export 3MF or "
                           f"STL for this body")}
    return {"ok": True, "faces": n, "estimated_mb": round(est_mb, 1), "reason": None}


def write_step(assembly_or_shape, path):
    """Write the fused metal B-rep as STEP and verify by reading it back."""
    from ..occt_kernel import import_step
    shape = getattr(assembly_or_shape, "fused_metal_brep", assembly_or_shape)
    if shape is None:
        raise RuntimeError("no fused metal B-rep available (build with OCCT)")
    feas = step_feasibility(shape)
    if not feas["ok"]:
        raise RuntimeError(feas["reason"])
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
