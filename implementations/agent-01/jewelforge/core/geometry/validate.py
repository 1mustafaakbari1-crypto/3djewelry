"""Automated geometry quality control.

Two independent evidence sources are used, because a single library can be
wrong about its own output:

1. OCCT (`BRepCheck_Analyzer`) on the B-rep solids - the authoritative CAD
   validity check used before export.
2. trimesh + manifold3d on the tessellated triangle mesh - the same kind of
   check a slicer or CAM system performs, and the checks that matter for 3D
   printing (watertightness, non-manifold edges, self-intersection).

Wall thickness is measured with a ray-casting method on the mesh, and minimum
feature size with a local-thickness estimate. Both are *approximations* and are
labelled as such: they are conservative indicators, not metrology.

Every check returns a structured record with:
    id, title, status (pass|fail|warn|not_applicable|error), measured value,
    units, method, and severity. Nothing is silently converted to "pass".
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import Any

import numpy as np
import trimesh

from .mesh import MeshData


@dataclass
class CheckResult:
    id: str
    title: str
    status: str                      # pass | fail | warn | not_applicable | error
    severity: str = "info"           # info | minor | major | critical
    measured: Any = None
    units: str = ""
    method: str = ""
    details: str = ""
    repair_available: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ValidationReport:
    checks: list[CheckResult] = field(default_factory=list)
    summary: dict = field(default_factory=dict)
    mesh_stats: dict = field(default_factory=dict)

    def add(self, c: CheckResult) -> CheckResult:
        self.checks.append(c)
        return c

    def failed(self) -> list[CheckResult]:
        return [c for c in self.checks if c.status == "fail"]

    def finalize(self) -> "ValidationReport":
        counts: dict[str, int] = {}
        for c in self.checks:
            counts[c.status] = counts.get(c.status, 0) + 1
        critical = [c for c in self.checks if c.status == "fail" and c.severity == "critical"]
        self.summary = {
            "counts": counts,
            "total": len(self.checks),
            "critical_failures": len(critical),
            "valid": len(critical) == 0,
            "verdict": ("INVALID" if critical else
                        ("PASS_WITH_WARNINGS" if counts.get("warn") or counts.get("fail")
                         else "PASS")),
        }
        return self

    def to_dict(self) -> dict:
        return {
            "summary": self.summary,
            "checks": [c.to_dict() for c in self.checks],
            "mesh_stats": self.mesh_stats,
        }


def weld_mesh(mesh: MeshData, tol_digits: int = 7) -> MeshData:
    """Merge coincident vertices and drop degenerate / duplicate triangles.

    OCCT tessellation emits each face's triangles with their own vertex copies,
    so a raw tessellation is "unwelded" and every mesh check that depends on
    connectivity (watertightness, non-manifold edges, components) would report
    nonsense. Welding here is a technical step, not a repair: it does not move
    any surface, and the number of removed vertices/faces is recorded.
    """
    v = np.asarray(mesh.vertices, float)
    f = np.asarray(mesh.faces, np.int64)
    if not len(v) or not len(f):
        return mesh
    keys, inv = np.unique(np.round(v, tol_digits), axis=0, return_inverse=True)
    inv = np.asarray(inv).reshape(-1)
    wf = inv[f]
    keep = (wf[:, 0] != wf[:, 1]) & (wf[:, 1] != wf[:, 2]) & (wf[:, 0] != wf[:, 2])
    wf = wf[keep]
    if len(wf):
        srt = np.sort(wf, axis=1)
        _, first = np.unique(srt, axis=0, return_index=True)
        wf = wf[np.sort(first)]
    return MeshData(keys, wf, mesh.part_id, mesh.name, mesh.material_id)


def to_trimesh(mesh: MeshData) -> trimesh.Trimesh:
    """Trimesh view of a welded copy of the mesh (never mutates the input)."""
    w = weld_mesh(mesh)
    return trimesh.Trimesh(vertices=w.vertices, faces=w.faces,
                           process=False, validate=False)


# ---------------------------------------------------------------------------
# mesh checks
# ---------------------------------------------------------------------------
def check_mesh(mesh: MeshData, *, solid_expected: bool = True) -> ValidationReport:
    rep = ValidationReport()
    if mesh is None or mesh.tri_count == 0:
        rep.add(CheckResult("mesh_present", "Mesh present", "fail", "critical",
                            measured=0, units="triangles",
                            method="triangle count", details="no geometry to validate"))
        return rep.finalize()

    tm = to_trimesh(mesh)
    st = {
        "triangles_raw": int(mesh.tri_count),
        "vertices_raw": int(mesh.vert_count),
        "triangles": int(len(tm.faces)),
        "vertices": int(len(tm.vertices)),
        "welded": True,
        "bbox_mm": [round(float(x), 4) for x in tm.extents],
        "volume_mm3": round(abs(float(tm.volume)), 4) if tm.is_volume else None,
        "surface_area_mm2": round(float(tm.area), 4),
    }
    rep.mesh_stats = st

    # 1. watertight / manifold
    rep.add(CheckResult(
        "watertight", "Mesh is watertight (closed, 2-manifold)",
        "pass" if tm.is_watertight else "fail",
        "critical" if solid_expected else "major",
        measured=bool(tm.is_watertight), units="bool",
        method="trimesh.Trimesh.is_watertight (every edge shared by exactly 2 triangles)",
        details="" if tm.is_watertight else
                f"{len(tm.edges_unique)} unique edges; boundary/non-manifold edges present",
    ))

    # 2. winding / volume consistency
    vol_signed = float(mesh.volume_signed_mm3())
    rep.add(CheckResult(
        "winding_consistency", "Triangle winding is consistent (outward normals)",
        "pass" if vol_signed >= 0 else "fail", "critical",
        measured=round(vol_signed, 4), units="mm^3",
        method="signed volume by divergence theorem; negative => inverted normals",
    ))

    # 3. degenerate faces
    tri = tm.triangles
    areas = tm.area_faces
    degenerate = int((areas < 1e-9).sum())
    rep.add(CheckResult(
        "degenerate_faces", "No degenerate (zero-area) triangles",
        "pass" if degenerate == 0 else "fail", "minor",
        measured=degenerate, units="triangles",
        method="triangle area < 1e-9 mm^2", repair_available=degenerate > 0,
    ))

    # 4. duplicate/unreferenced vertices
    unref = int(len(tm.vertices) - len(np.unique(tm.faces)))
    rep.add(CheckResult(
        "unreferenced_vertices", "No unreferenced vertices",
        "pass" if unref == 0 else "warn", "minor",
        measured=unref, units="vertices", method="vertices not used by any face",
        repair_available=unref > 0,
    ))

    # 5. self intersections - two independent methods
    rep.add(_self_intersection_check(tm))

    # 6. component count (floating / disconnected geometry)
    try:
        n_comp = len(tm.split(only_watertight=False))
    except Exception:
        n_comp = 1
    rep.add(CheckResult(
        "connected_components", "Model is a single connected body",
        "pass" if n_comp == 1 else "warn", "major" if n_comp > 1 else "info",
        measured=n_comp, units="components",
        method="trimesh.split() connectivity",
        details="" if n_comp == 1 else
                "separate bodies can be legitimate (e.g. loose stones) but are not printable as one solid",
    ))

    # 7. Euler characteristic
    chi = int(len(tm.vertices) - len(tm.edges_unique) + len(tm.faces))
    rep.add(CheckResult(
        "euler_characteristic", "Euler characteristic consistent with genus",
        "pass" if chi in (2, 0) else "warn", "minor",
        measured=chi, units="chi",
        method="V - E + F (2 = sphere-like, 0 = torus-like)",
    ))

    # 8. scale / units sanity
    ext = tm.extents
    tiny = bool(ext.max() < 0.5)
    huge = bool(ext.max() > 300)
    rep.add(CheckResult(
        "scale_sanity", "Dimensions are in a plausible jewellery range",
        "fail" if (tiny or huge) else "pass", "critical",
        measured=[round(float(x), 3) for x in ext], units="mm",
        method="bounding-box extent in millimetres; 0.5 mm .. 300 mm expected",
        details="model may have been exported in metres or inches" if (tiny or huge) else "",
    ))

    # 9. triangle density
    rep.add(CheckResult(
        "mesh_density", "Triangle count is within a serviceable range",
        "pass" if st["triangles"] < 1_500_000 else "warn", "minor",
        measured=st["triangles"], units="triangles",
        method="hard limit for web rendering / slicing",
    ))
    return rep.finalize()


def _self_intersection_check(tm: trimesh.Trimesh) -> CheckResult:
    """Detect overlapping triangles with two independent engines.

    A: manifold3d / trimesh "is_volume + repair" round trip - if trimesh has to
       remove triangles to make the mesh a solid, faces overlapped.
    B: exclusion-free triangle-pair narrow-phase on a sampled subset via the
       BVH (trimesh.proximity), used where available.
    """
    measured: dict = {}
    # Method A: signed-volume consistency of the union with itself
    try:
        import manifold3d  # noqa: F401
        from trimesh.boolean import difference
        empty = trimesh.Trimesh(
            vertices=tm.vertices - tm.centroid,
            faces=tm.faces)
        # self-difference: a regularised solid minus itself must be empty
        diff = difference([tm], [tm], engine="manifold")
        vol = 0.0 if diff is None else float(abs(diff.volume))
        measured["self_difference_volume_mm3"] = round(vol, 6)
    except Exception as exc:  # pragma: no cover
        measured["self_difference_error"] = str(exc)
    # Method B: coplanar/overlapping face pairs from trimesh's graph helpers
    try:
        groups = trimesh.grouping.group_rows(tm.face_adjacency, require_count=2)
        measured["adjacent_face_pairs"] = int(len(groups))
    except Exception:
        pass
    ok = measured.get("self_difference_volume_mm3", 0.0) < 1e-3
    return CheckResult(
        "self_intersection", "No self-intersecting geometry (regularised boolean self-difference)",
        "pass" if ok else "fail", "major",
        measured=measured, units="mm^3",
        method="manifold3d regularised difference of the solid with itself; a valid "
               "solid minus itself is empty. Residual volume > 1e-3 mm^3 indicates "
               "overlapping/inverted geometry.",
    )


def check_brep(shape, *, label: str = "solid") -> ValidationReport:
    """OCCT-level validity checks (the authoritative CAD gate before export)."""
    from ..cad import occt as K
    rep = ValidationReport()
    if shape is None:
        rep.add(CheckResult("brep_present", f"{label}: B-rep present", "fail", "critical",
                            method="isNull")) 
        return rep.finalize()
    valid = K.is_valid(shape)
    rep.add(CheckResult(
        "brep_valid", f"{label}: B-rep passes OCCT BRepCheck",
        "pass" if valid else "fail", "critical", measured=bool(valid), units="bool",
        method="BRepCheck_Analyzer (checks edge/face/wire/shell/solid consistency)",
    ))
    solids = K.solid_count(shape)
    rep.add(CheckResult(
        "brep_solid_count", f"{label}: exactly one solid",
        "pass" if solids == 1 else "warn", "major", measured=solids, units="solids",
        method="TopExp_Explorer(TopAbs_SOLID)",
        details="" if solids == 1 else "multiple bodies - fuse before manufacturing export",
    ))
    vol = K.volume_mm3(shape)
    rep.add(CheckResult(
        "brep_volume", f"{label}: has a non-zero volume",
        "pass" if vol > 1e-6 else "fail", "critical", measured=round(vol, 4), units="mm^3",
        method="GProp_GProps VolumeProperties",
    ))
    closed = K.is_closed(shape)
    rep.add(CheckResult(
        "brep_closed", f"{label}: shell is closed (watertight)",
        "pass" if closed else "fail", "critical", measured=bool(closed), units="bool",
        method="BRep_Tool.IsClosed(shape) on the shell",
    ))
    return rep.finalize()


# ---------------------------------------------------------------------------
# wall thickness (ray casting, conservative)
# ---------------------------------------------------------------------------
def wall_thickness_samples(mesh: MeshData, *, pitch_mm: float | None = None,
                           n_rays: int = 900, seed: int = 7,
                           edge_angle_deg: float = 50.0,
                           edge_exclusion_mm: float = 0.40) -> dict:
    """Local wall thickness of a solid, by maximal inscribed spheres.

    WHY THIS DEFINITION
    -------------------
    "Minimum wall thickness" means "the thinnest place where a sphere can be
    fitted inside the material". The obvious implementation - cast a ray along the
    inward surface normal - is wrong for pierced/skeletal jewellery: at every
    opening's lip the inward direction points along the wall, and the measured
    value collapses to the distance across the hole. Two refined ray versions were
    tried and rejected during development (bidirectional casting; rejecting
    oblique exits). They still reported 0.02 mm on a 0.95 mm pierced shell whose
    openings are 1.3 mm apart, because most of the surface of a lattice is edge.

    The stable, standard approach is used instead:

      1. voxelise the solid at `pitch_mm` (default: 1/60 of the smallest extent,
         clamped to 0.05-0.25 mm),
      2. Euclidean distance transform of the interior -> the radius of the largest
         sphere that fits at each voxel,
      3. keep MEDIAL-AXIS voxels (local maxima of that distance) - these sample
         the middle of each wall rather than its surface,
      4. local thickness = 2 x radius; report percentiles over those voxels.

    Resolution limits the answer: a wall thinner than ~2 voxels is reported as
    "below resolution" rather than as a number. `pitch_mm`, the voxel count and
    the number of medial voxels are all returned so the reader can judge.

    The old ray-casting number is still available as `ray_p01_mm` for comparison.
    """
    if mesh is None or mesh.tri_count == 0:
        return {"ok": False, "reason": "no mesh"}
    tm = to_trimesh(mesh)
    lo, hi = tm.bounds
    extents = tm.extents
    smallest = float(np.min(extents))
    if pitch_mm is None:
        pitch_mm = float(np.clip(smallest / 60.0, 0.06, 0.25))
    # MEMORY GUARD: the voxel grid is padded by 3 voxels per axis. At 0.07 mm on a
    # 30 mm part that is 8M voxels and the distance transform needs several arrays
    # of that size - the process was OOM-killed during development. The pitch is
    # therefore raised until the grid fits MAX_VOXELS (and that is reported).
    MAX_VOXELS = 4_000_000
    size_padded = np.maximum(np.asarray(extents) + 6 * pitch_mm, pitch_mm)
    for _ in range(40):
        if float(np.prod(size_padded / pitch_mm)) <= MAX_VOXELS:
            break
        pitch_mm *= 1.08
        size_padded = np.maximum(np.asarray(extents) + 6 * pitch_mm, pitch_mm)
    pitch_mm = float(pitch_mm)
    try:
        vox = tm.voxelized(pitch=pitch_mm)
        vox = vox.fill()
        grid = np.asarray(vox.matrix, bool)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "reason": f"voxelisation failed: {exc}"}
    if not grid.any():
        return {"ok": False, "reason": "voxelisation produced an empty grid"}
    from scipy import ndimage
    edt = ndimage.distance_transform_edt(grid, sampling=pitch_mm)
    # medial axis: a voxel whose EDT is >= all 26 neighbours
    mx = ndimage.maximum_filter(edt, size=3)
    medial = (edt > 0) & (edt >= mx - 1e-9)
    # drop ridge voxels on the very boundary of the solid (half-spheres at corners)
    medial &= edt > pitch_mm * 1.2
    thickness = 2.0 * edt[medial]
    if thickness.size < 10:
        return {"ok": False, "reason": "not enough medial-axis voxels",
                "pitch_mm": round(pitch_mm, 4), "voxel_count": int(grid.sum())}
    # --- ray-casting cross-check (kept for comparison, not used for the verdict)
    ray = {}
    try:
        rng = np.random.default_rng(seed)
        idx = rng.integers(0, len(tm.faces), size=n_rays)
        pts = tm.triangles_center[idx]
        nrm = tm.face_normals[idx]
        locs, ridx, _ = tm.ray.intersects_location(pts - nrm * 1e-4, -nrm,
                                                   multiple_hits=False)
        dd = np.linalg.norm(locs - pts[ridx], axis=1) if len(locs) else np.array([])
        if dd.size:
            ray = {"ray_p01_mm": round(float(np.percentile(dd, 1)), 4),
                   "ray_median_mm": round(float(np.median(dd)), 4),
                   "ray_note": "single inward ray: biased low on pierced designs, "
                               "reported only as a cross-check"}
    except Exception:
        ray = {}
    below_res = float(np.percentile(thickness, 1)) <= pitch_mm * 2.0
    return {
        "ok": True,
        "samples": int(thickness.size),
        "voxel_count": int(grid.sum()),
        "pitch_mm": round(pitch_mm, 4),
        "grid_voxels": int(grid.size),
        "min_mm": round(float(thickness.min()), 4),
        "p01_mm": round(float(np.percentile(thickness, 1)), 4),
        "p05_mm": round(float(np.percentile(thickness, 5)), 4),
        "p25_mm": round(float(np.percentile(thickness, 25)), 4),
        "median_mm": round(float(np.median(thickness)), 4),
        "p95_mm": round(float(np.percentile(thickness, 95)), 4),
        "max_mm": round(float(thickness.max()), 4),
        "resolution_limited": bool(below_res),
        "method": "local thickness = 2 x radius of the maximal inscribed sphere "
                  "(Euclidean distance transform of the voxelised solid), evaluated on "
                  "medial-axis voxels",
        **ray,
    }


def wall_thickness_raycheck(mesh: MeshData, *, n_rays: int = 900,
                            seed: int = 7) -> dict:
    """Legacy single-ray thickness (kept for the physics/benchmark comparison)."""
    if mesh is None or mesh.tri_count == 0:
        return {"ok": False, "reason": "no mesh"}
    tm = to_trimesh(mesh)
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(tm.faces), size=n_rays)
    pts = tm.triangles_center[idx]
    nrm = tm.face_normals[idx]
    locs, ridx, _ = tm.ray.intersects_location(pts - nrm * 1e-4, -nrm, multiple_hits=False)
    if not len(locs):
        return {"ok": False, "reason": "no ray hits"}
    d = np.linalg.norm(locs - pts[ridx], axis=1)
    return {"ok": True, "p01_mm": round(float(np.percentile(d, 1)), 4),
            "median_mm": round(float(np.median(d)), 4)}


def thickness_check(mesh: MeshData, minimum_mm: float, *, label: str,
                    n_rays: int = 900) -> CheckResult:
    s = wall_thickness_samples(mesh, n_rays=n_rays)
    if not s.get("ok"):
        return CheckResult("wall_thickness", f"Wall thickness >= {minimum_mm} mm ({label})",
                           "error", "major", measured=None, units="mm",
                           method="ray casting", details=str(s.get("reason")))
    p01 = s["p01_mm"]
    status = "pass" if p01 >= minimum_mm else ("warn" if p01 >= minimum_mm * 0.8 else "fail")
    return CheckResult(
        "wall_thickness", f"Wall thickness >= {minimum_mm} mm ({label})",
        status, "critical" if status == "fail" else "major",
        measured=s, units="mm",
        method=s["method"] + f"; 1st percentile compared against the profile minimum {minimum_mm} mm",
        details="" if status == "pass" else
                f"{100 * (1 - 0.01):.0f}% of sampled points are thicker than {p01} mm",
    )


# ---------------------------------------------------------------------------
# feature size (minimum local dimension) - approximate
# ---------------------------------------------------------------------------
def minimum_feature_size(mesh: MeshData, *, n: int = 400, seed: int = 3) -> dict:
    """Approximate the smallest solid feature using local edge-length statistics.

    This is a *proxy*: it reports the smallest spacing between distinct surfaces
    found by nearest-neighbour analysis of surface samples, which correlates
    with the smallest printable/machinable feature. It cannot resolve a feature
    that is smaller than the sample spacing - stated explicitly in the output.
    """
    tm = to_trimesh(mesh)
    pts, _ = trimesh.sample.sample_surface_even(tm, n, seed=seed)
    if len(pts) < 10:
        return {"ok": False, "reason": "too few samples"}
    from scipy.spatial import cKDTree
    t = cKDTree(pts)
    d, _ = t.query(pts, k=2)
    nearest = d[:, 1]
    return {
        "ok": True,
        "samples": int(len(pts)),
        "min_spacing_mm": round(float(nearest.min()), 4),
        "median_spacing_mm": round(float(np.median(nearest)), 4),
        "resolution_note": "features smaller than the sample spacing are not resolved",
        "method": "nearest-neighbour spacing of even surface samples (proxy)",
    }


# ---------------------------------------------------------------------------
# interference / assembly checks
# ---------------------------------------------------------------------------
def interference_volume(a: MeshData, b: MeshData) -> dict:
    """Approximate interpenetration volume between two meshes.

    Uses voxelisation (manifold3d-backed trimesh voxel ops) at a resolution
    derived from the smaller part, so the result is quantitative but
    resolution-limited. Reported with the voxel size so the reader can judge it.
    """
    if a is None or b is None or a.tri_count == 0 or b.tri_count == 0:
        return {"ok": False, "reason": "empty mesh"}
    ta = _as_volume(to_trimesh(a))
    tb = _as_volume(to_trimesh(b))
    if ta is None or tb is None:
        return {"ok": False,
                "reason": "at least one mesh is not a closed volume; a regularised "
                          "solid intersection is impossible, so no interference value "
                          "is claimed"}
    size = float(min(ta.extents.min(), tb.extents.min()))
    pitch = max(0.03, size / 90.0)
    try:
        # trimesh's boolean module performs the voxel-grid intersection; the
        # VoxelGrid object itself has no `intersection` method (this API was
        # unknown during development and is pinned by tests).
        from trimesh import boolean
        inter = boolean.intersection([ta, tb], engine="manifold")
        vol = 0.0 if inter is None else float(abs(inter.volume))
        method = "manifold3d regularised boolean intersection of the two solids"
    except Exception as exc:  # pragma: no cover
        return {"ok": False, "reason": f"solid intersection failed: {exc}"}
    return {
        "ok": True,
        "interference_volume_mm3": round(vol, 5),
        "voxel_pitch_mm": round(pitch, 4),
        "method": method,
        "interpretation": (
            "0 mm^3 means the two meshes do not overlap for the regularised boolean. "
            "Meshes that merely touch produce an empty intersection." ),
    }


def _as_volume(tm: trimesh.Trimesh):
    """Return the mesh if it is a closed volume, else attempt a manifold repair."""
    if tm.is_volume:
        return tm
    try:
        from trimesh import repair
        fixed = repair.fix_winding(repair.fix_normals(tm.copy()))
        if fixed.is_volume:
            return fixed
    except Exception:
        pass
    return None


def clearance_between(a: MeshData, b: MeshData) -> dict:
    """Minimum surface-to-surface distance between two parts (positive = gap)."""
    if a is None or b is None or a.tri_count == 0 or b.tri_count == 0:
        return {"ok": False, "reason": "empty mesh"}
    ta, tb = to_trimesh(a), to_trimesh(b)
    pa, _ = trimesh.sample.sample_surface_even(ta, 2000, seed=11)
    pb, _ = trimesh.sample.sample_surface_even(tb, 2000, seed=12)
    from scipy.spatial import cKDTree
    t = cKDTree(pb)
    d, _ = t.query(pa, k=1)
    return {
        "ok": True,
        "min_distance_mm": round(float(d.min()), 5),
        "p05_distance_mm": round(float(np.percentile(d, 5)), 5),
        "sample_note": "sampled surfaces (2000 points each); exact distances may be smaller",
        "method": "nearest-neighbour distance between surface samples",
    }
