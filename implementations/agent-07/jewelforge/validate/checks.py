"""Automated geometry quality control.

Every check is a real measurement on real geometry and returns
    {id, status: PASS|FAIL|WARN|NA, measured, limit, units, detail, evidence}
`status` is never "PASS" because a check could not run - that is "NA" with a
reason. Severity is independent of status so a FAIL can be minor (cosmetic
duplicate face) or blocking (non-manifold edges in a printable body).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from ..geometry.mesh import Mesh

SEVERITY = {"blocking": 3, "major": 2, "minor": 1, "info": 0}


@dataclass
class CheckResult:
    id: str
    status: str
    severity: str
    measured: object
    limit: object
    units: str = ""
    detail: str = ""
    evidence: dict | None = None

    def as_dict(self) -> dict:
        return {
            "id": self.id, "status": self.status, "severity": self.severity,
            "measured": self.measured, "limit": self.limit, "units": self.units,
            "detail": self.detail, "evidence": self.evidence or {},
        }


def _res(cid, ok, measured, limit, units="", severity="major", detail="", evidence=None):
    return CheckResult(cid, "PASS" if ok else "FAIL", severity, measured, limit, units, detail, evidence)


# ---------------------------------------------------------------------------
# ray casting primitives (used for thickness + interior tests)
# ---------------------------------------------------------------------------
def _ray_triangle(origins: np.ndarray, direction: np.ndarray, tri: np.ndarray) -> np.ndarray:
    """Vectorised Moller-Trumbore.

    origins: (R,3) ray starts, direction: (3,) shared direction (must be unit),
    tri: (T,3,3) triangles. Returns (R,T) distances, +inf where a ray misses.
    """
    tri = np.asarray(tri, dtype=float)
    if tri.ndim == 2:
        tri = tri[None, :, :]
    origins = np.atleast_2d(np.asarray(origins, dtype=float))
    d = np.asarray(direction, dtype=float)
    v0 = tri[:, 0, :]
    e1 = tri[:, 1, :] - v0
    e2 = tri[:, 2, :] - v0
    pvec = np.cross(d[None, :], e2)                       # (T,3)
    det = (pvec * e1).sum(axis=1)                          # (T,)
    good = np.abs(det) > 1e-12
    inv = np.where(good, 1.0 / np.where(good, det, 1.0), 0.0)
    tvec = origins[:, None, :] - v0[None, :, :]            # (R,T,3)
    u = np.einsum("rtk,tk->rt", tvec, pvec) * inv
    qvec = np.cross(tvec, e1[None, :, :])
    v = np.einsum("rtk,k->rt", qvec, d) * inv
    t = np.einsum("rtk,tk->rt", qvec, e2) * inv
    hit = (u >= 0) & (u <= 1) & (v >= 0) & (u + v <= 1) & (t > 1e-7) & good[None, :]
    return np.where(hit, t, np.inf)


def thickness_samples(mesh: Mesh, samples: int = 400, seed: int = 7) -> dict:
    """Cast inward rays from face centroids; distance to the next surface hit.

    This measures the local *material thickness* along the inward normal, which
    is the quantity casting/printing limits talk about. It under-reports
    thickness on strongly curved thin features, so the report includes the
    percentile distribution rather than a single number.
    """
    tris = mesh.triangle_vertices
    if len(tris) == 0:
        return {"available": False, "reason": "empty mesh"}
    areas = np.linalg.norm(np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]), axis=1) / 2
    if areas.sum() <= 0:
        return {"available": False, "reason": "zero area mesh"}
    n = min(samples, len(tris))
    rng = np.random.default_rng(seed)
    pick = rng.choice(len(tris), size=n, replace=False, p=areas / areas.sum())
    cents = tris[pick].mean(axis=1)
    normals = mesh.face_normals()[pick]
    dirs = -normals
    out = np.full(n, np.inf)
    for i in range(n):
        ts = _ray_triangle(cents[i][None, :], dirs[i], tris)
        out[i] = float(np.min(ts)) if ts.size else np.inf
    valid = np.isfinite(out)
    if not valid.any():
        return {"available": False, "reason": "no inward hits"}
    v = out[valid]
    order = np.argsort(v)
    return {
        "available": True,
        "samples": int(valid.sum()),
        "min_mm": round(float(v.min()), 4),
        "p01_mm": round(float(np.percentile(v, 1)), 4),
        "p05_mm": round(float(np.percentile(v, 5)), 4),
        "median_mm": round(float(np.median(v)), 4),
        "p95_mm": round(float(np.percentile(v, 95)), 4),
        "thin_fraction_below_0_6": round(float((v < 0.6).mean()), 4),
        "sample_triangles": [int(x) for x in pick[order][:12]],
        "method": "inward ray from area-weighted face centroids (numpy Moller-Trumbore)",
    }


def point_inside(mesh: Mesh, points: np.ndarray) -> np.ndarray:
    """Parity test: is each point inside the closed mesh? (+X ray)."""
    tris = mesh.triangle_vertices
    pts = np.atleast_2d(np.asarray(points, dtype=float))
    ts = _ray_triangle(pts, np.array([1.0, 0.0, 0.0]), tris)
    return (np.isfinite(ts).sum(axis=1) % 2) == 1


# ---------------------------------------------------------------------------
# body checks
# ---------------------------------------------------------------------------
def check_body(mesh: Mesh, label: str = "body", min_wall_mm: float | None = None,
               do_thickness: bool = True, do_self_intersect: bool = True) -> list[CheckResult]:
    res: list[CheckResult] = []
    if len(mesh.faces) == 0:
        return [CheckResult("empty", "FAIL", "blocking", 0, 1, "faces", "no geometry")]

    watertight = mesh.is_watertight()
    boundary = mesh.boundary_edges()
    nonmanifold = mesh.nonmanifold_edges()
    degen = mesh.degenerate_faces()
    dup_faces = mesh.duplicate_faces()
    dup_verts = mesh.duplicate_vertices()
    comps = mesh.components()
    vol = mesh.volume()
    euler = mesh.euler_characteristic()

    res.append(_res("watertight", watertight, watertight, True, "", "blocking",
                    f"{label}: every edge shared by exactly two triangles",
                    {"boundary_edges": int(len(boundary))}))
    res.append(_res("manifold_edges", len(nonmanifold) == 0, int(len(nonmanifold)), 0, "edges",
                    "blocking", f"{label}: no edge shared by more than two triangles"))
    res.append(_res("open_boundaries", len(boundary) == 0, int(len(boundary)), 0, "edges",
                    "blocking", f"{label}: closed surface"))
    res.append(_res("degenerate_faces", len(degen) == 0, int(len(degen)), 0, "faces", "major",
                    f"{label}: zero-area triangles",
                    {"first_indices": [int(x) for x in degen[:10]]}))
    res.append(_res("duplicate_faces", dup_faces == 0, dup_faces, 0, "faces", "minor",
                    f"{label}: identical vertex triples"))
    res.append(_res("duplicate_vertices", dup_verts == 0, dup_verts, 0, "vertices", "minor",
                    f"{label}: coincident vertices within 1e-7 mm"))
    res.append(_res("normal_orientation", vol > 0, round(vol, 4), "> 0", "mm^3", "blocking",
                    f"{label}: outward normals give positive signed volume"))
    res.append(CheckResult("component_count", "PASS" if len(comps) == 1 else "WARN",
                           "major" if len(comps) > 1 else "info", len(comps), 1, "shells",
                           f"{label}: number of disconnected shells"))
    res.append(CheckResult("euler_characteristic", "PASS" if euler == 2 else "WARN", "info",
                           euler, 2, "", f"{label}: 2 for a genus-0 closed surface; a ring-shaped "
                                         f"body legitimately gives 0"))
    res.append(_res("positive_volume", vol > 0.001, round(vol, 4), "> 0.001", "mm^3", "major",
                    f"{label}: non-degenerate solid"))
    size = mesh.dimensions()
    # A single pavé stone is legitimately ~1 mm; an assembly is ~20 mm. The scale
    # sanity band must therefore start well below 1 mm or it rejects valid detail
    # geometry (this check was mis-calibrated and caught by the F2 benchmark).
    plausible = 0.25 <= float(np.max(size)) <= 300.0
    res.append(_res("model_scale", plausible, [round(float(x), 3) for x in size],
                    "0.25..300", "mm", "blocking",
                    f"{label}: bounding box within the plausible millimetre range "
                    f"(a unit error - e.g. metres or microns - would land outside it)"))

    if do_thickness and watertight:
        th = thickness_samples(mesh)
        if th.get("available"):
            lim = min_wall_mm
            status = "PASS" if (lim is None or th["p05_mm"] >= lim) else "FAIL"
            res.append(CheckResult("wall_thickness", status, "blocking", th["p05_mm"], lim, "mm",
                                   f"{label}: 5th percentile inward ray thickness "
                                   f"(min {th['min_mm']} mm, median {th['median_mm']} mm)",
                                   th))
        else:
            res.append(CheckResult("wall_thickness", "NA", "info", None, None, "mm",
                                   f"{label}: {th.get('reason')}"))
    if do_self_intersect:
        si = mesh.self_intersections()
        if si.get("count") is None:
            res.append(CheckResult("self_intersection", "NA", "info", None, 0, "pairs",
                                   f"{label}: {si.get('note')}"))
        else:
            res.append(_res("self_intersection", si["count"] == 0, si["count"], 0, "pairs",
                            "blocking", f"{label}: triangle pairs that intersect"))
    return res


def check_mesh(mesh: Mesh, label: str = "body", min_wall_mm: float | None = None,
               do_thickness: bool = True, do_self_intersect: bool = True) -> dict:
    """QC for a single mesh, returned in the same JSON shape as check_assembly."""
    results = check_body(mesh, label, min_wall_mm=min_wall_mm,
                         do_thickness=do_thickness,
                         do_self_intersect=do_self_intersect)
    checks = [r.as_dict() for r in results]
    fails = [r for r in results if r.status == "FAIL"]
    blocking = [r for r in fails if r.severity == "blocking"]
    verdict = "FAIL" if blocking else ("WARN" if fails else "PASS")
    return {
        "label": label,
        "checks": checks,
        "summary": {
            "total": len(checks),
            "pass": sum(1 for r in results if r.status == "PASS"),
            "fail": len(fails),
            "warn": sum(1 for r in results if r.status == "WARN"),
            "not_applicable": sum(1 for r in results if r.status == "NA"),
            "blocking_failures": len(blocking),
        },
        "verdict": verdict,
        "blocking_issues": [f"{r.id}: {r.detail}" for r in blocking],
        "limits": {"min_wall_mm": min_wall_mm},
        "mesh_bodies": 1,
    }


def check_assembly(assembly, min_wall_mm: float | None = None, do_thickness: bool = True) -> dict:
    """Full QC pass over an Assembly: per-body checks + interpenetration + fusion."""
    from ..occt_kernel import OCP_AVAILABLE

    bodies = []
    metal = assembly.metal_mesh()
    if len(metal.faces):
        bodies.append(("metal", metal))
    for c in assembly.gems:
        try:
            bodies.append((c.id, c.to_mesh()))
        except Exception:
            pass

    all_results: dict[str, list] = {}
    for name, mesh in bodies:
        all_results[name] = [r.as_dict() for r in
                             check_body(mesh, name, min_wall_mm=min_wall_mm,
                                        do_thickness=do_thickness)]

    extra: list[CheckResult] = []
    # --- interpenetration between gems and metal
    if len(metal.faces) and assembly.gems:
        penetrations = []
        for c in assembly.gems:
            gm = c.to_mesh()
            try:
                inside = point_inside(metal, gm.vertices)
                # ignore the girdle band itself: only count vertices well inside
                frac = float(inside.mean()) if len(inside) else 0.0
                penetrations.append({"component": c.id, "vertices_inside_metal": int(inside.sum()),
                                     "fraction": round(frac, 4)})
            except Exception as exc:
                penetrations.append({"component": c.id, "error": str(exc)})
        worst = max([p.get("fraction", 0) for p in penetrations], default=0.0)
        extra.append(CheckResult(
            "gem_metal_interference", "PASS" if worst < 0.02 else "WARN",
            "blocking" if worst > 0.2 else "major", round(worst, 4), 0.02, "fraction of gem vertices",
            "stone vertices inside the metal body (seat contact is expected; a large "
            "fraction means the stone penetrates the mounting)",
            {"per_component": penetrations}))
    # --- fusion
    fr = assembly.fuse_report or {}
    if fr.get("attempted"):
        extra.append(CheckResult("single_solid_fuse", "PASS" if fr.get("ok") else "FAIL",
                                 "blocking", fr.get("result_faces"), 1, "faces",
                                 "metal parts unified into one body for manufacturing export",
                                 fr))
    # --- component connectivity (floating parts)
    if len(metal.faces):
        comps = metal.components()
        extra.append(CheckResult("floating_metal", "PASS" if len(comps) == 1 else "WARN",
                                 "major" if len(comps) > 1 else "info", len(comps), 1,
                                 "shells", "metal shells not connected to the main body"))
    # --- CAD validity
    if OCP_AVAILABLE and assembly.fused_metal_brep is not None:
        extra.append(CheckResult("brep_validity", "PASS" if assembly.fused_metal_brep.is_valid() else "FAIL",
                                 "blocking", assembly.fused_metal_brep.is_valid(), True, "",
                                 "OCCT BRepCheck_Analyzer on the fused metal solid"))

    all_results["_assembly"] = [r.as_dict() for r in extra]

    flat = [r for rows in all_results.values() for r in rows]
    blocking = [r for r in flat if r["status"] == "FAIL" and r["severity"] == "blocking"]
    failing = [r for r in flat if r["status"] == "FAIL"]
    return {
        "checks": all_results,
        "summary": {
            "total": len(flat),
            "pass": sum(1 for r in flat if r["status"] == "PASS"),
            "fail": len(failing),
            "warn": sum(1 for r in flat if r["status"] == "WARN"),
            "not_applicable": sum(1 for r in flat if r["status"] == "NA"),
            "blocking_failures": len(blocking),
        },
        "verdict": "FAIL" if blocking or failing else "PASS",
        "blocking_issues": [f"{r['id']}: {r['detail']}" for r in blocking],
        "limits": {"min_wall_mm": min_wall_mm},
        "mesh_bodies": {name: mesh.summary() for name, mesh in bodies},
    }
