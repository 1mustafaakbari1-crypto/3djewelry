"""Build-orientation and overhang analysis (for LPBF direct metal printing).

This is a *geometric* analysis: it computes, for the +Z build direction, which
fraction of the surface area faces downwards more steeply than the process limit
(i.e. needs support). It is not a thermal-distortion or support-generation
simulation, and it does not choose an orientation for the user.
"""
from __future__ import annotations

import numpy as np

from ..geometry.mesh import MeshData


def estimate_overhangs(mesh: MeshData, *, max_overhang_deg: float = 45.0) -> dict:
    v, f = mesh.vertices, mesh.faces
    if not len(f):
        return {"ok": False, "reason": "no mesh"}
    a, b, c = v[f[:, 0]], v[f[:, 1]], v[f[:, 2]]
    n = np.cross(b - a, c - a)
    area = 0.5 * np.linalg.norm(n, axis=1)
    nlen = np.linalg.norm(n, axis=1)
    nlen[nlen == 0] = 1.0
    n_unit = n / nlen[:, None]
    # angle between the face normal and the build direction (+Z)
    # support needed when the surface faces downwards beyond the limit:
    # for a downward-facing plane at angle alpha from horizontal, normal .
    # build_direction = -sin(alpha). We count faces whose inclination from the
    # build plate is shallower than the limit.
    cos_build = n_unit[:, 2]
    inclination_from_plate = np.degrees(np.arcsin(np.clip(cos_build, -1, 1)))
    needs_support = (cos_build < 0) & (np.abs(inclination_from_plate) < max_overhang_deg)
    support_area = float(area[needs_support].sum())
    total = float(area.sum())
    # bounding dimensions in build orientation
    lo, hi = mesh.bounds()
    return {
        "ok": True,
        "build_direction": [0, 0, 1],
        "overhang_limit_deg": max_overhang_deg,
        "surface_area_mm2": round(total, 4),
        "support_required_area_mm2": round(support_area, 4),
        "support_fraction": round(support_area / total, 5) if total else None,
        "build_height_mm": round(float(hi[2] - lo[2]), 4),
        "footprint_mm2": round(float((hi[0] - lo[0]) * (hi[1] - lo[1])), 4),
        "method": ("per-face inclination test of the tessellated surface against the "
                   "build direction; support structures are NOT generated"),
        "limit_note": "an overhang limit is a machine/material parameter, not a constant",
    }


def orientation_candidates(mesh: MeshData, *, max_overhang_deg: float = 45.0) -> list[dict]:
    """Compare a few candidate orientations for support area and build height.

    Reported as decision support only: the real build orientation also depends on
    surface finish priorities, support removal access and the machine build plate.
    """
    out = []
    v0 = mesh.vertices.copy()
    for name, rot in (("as_designed", None), ("standing_up", "x"), ("face_down", "y")):
        m = mesh
        if rot == "x":
            m = _rot(mesh, np.pi / 2, axis=0)
        elif rot == "y":
            m = _rot(mesh, -np.pi / 2, axis=0)
        info = estimate_overhangs(m, max_overhang_deg=max_overhang_deg)
        out.append({"orientation": name, **info})
    return out


def _rot(mesh: MeshData, angle: float, axis: int) -> MeshData:
    c, s = np.cos(angle), np.sin(angle)
    R = np.eye(3)
    if axis == 0:
        R[1, 1], R[1, 2], R[2, 1], R[2, 2] = c, -s, s, c
    else:
        R[0, 0], R[0, 2], R[2, 0], R[2, 2] = c, s, -s, c
    return MeshData(mesh.vertices @ R.T, mesh.faces, mesh.part_id, mesh.name, mesh.material_id)
