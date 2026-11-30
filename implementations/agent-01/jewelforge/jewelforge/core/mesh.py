"""Mesh utilities: manifold booleans, merge/repair primitives, measurements.

All meshes are millimetre-scale triangle soups represented as trimesh.Trimesh.
Booleans route through manifold3d (guarantees manifold output).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, List, Optional, Sequence

import numpy as np
import trimesh


def as_mesh(vertices, faces) -> trimesh.Trimesh:
    v = np.asarray(vertices, dtype=np.float64)
    f = np.asarray(faces, dtype=np.int64)
    m = trimesh.Trimesh(vertices=v, faces=f, process=False)
    return m


def merge_vertices(mesh: trimesh.Trimesh, digits: int = 7) -> trimesh.Trimesh:
    """Weld coincident vertices (within rounding) — returns a new mesh."""
    m = mesh.copy()
    m.merge_vertices(merge_tex=True, merge_norm=True, digits_vertex=digits)
    return m


def _to_manifold(mesh: trimesh.Trimesh):
    import manifold3d

    m = merge_vertices(mesh)
    # manifold3d wants (vertices, faces) with int faces
    return manifold3d.Manifold(manifold3d.Mesh(
        vert_properties=np.asarray(m.vertices, dtype=np.float32),
        tri_verts=np.asarray(m.faces, dtype=np.uint32),
    ))


def from_manifold(man) -> trimesh.Trimesh:
    mesh = man.to_mesh()
    return as_mesh(np.asarray(mesh.vert_properties[:, :3], dtype=np.float64),
                   np.asarray(mesh.tri_verts, dtype=np.int64))


def boolean_union(parts: Sequence[trimesh.Trimesh]) -> trimesh.Trimesh:
    """Union of solids through manifold3d — output is manifold by construction.

    Empty input raises; a single part is returned processed.
    """
    parts = [p for p in parts if p is not None and len(p.faces) > 0]
    if not parts:
        raise ValueError("boolean_union: no input geometry")
    if len(parts) == 1:
        out = parts[0].copy()
        _ensure_outward(out)
        return out
    acc = _to_manifold(parts[0])
    for p in parts[1:]:
        acc = acc + _to_manifold(p)
    out = from_manifold(acc)
    # NOTE: do NOT merge_vertices() here — manifold output already shares
    # vertices; rounding-based welds can fuse distinct float32-coincident
    # vertices and destroy manifoldness (observed 2 -> 22 components).
    _ensure_outward(out)
    return out


def boolean_difference(a: trimesh.Trimesh, b: trimesh.Trimesh) -> trimesh.Trimesh:
    acc = _to_manifold(a) - _to_manifold(b)
    out = from_manifold(acc)
    # NOTE: do NOT merge_vertices() here — manifold output already shares
    # vertices; rounding-based welds can fuse distinct float32-coincident
    # vertices and destroy manifoldness (observed 2 -> 22 components).
    _ensure_outward(out)
    return out


def boolean_intersection(a: trimesh.Trimesh, b: trimesh.Trimesh) -> trimesh.Trimesh:
    acc = _to_manifold(a) ^ _to_manifold(b)
    out = from_manifold(acc)
    # NOTE: do NOT merge_vertices() here — manifold output already shares
    # vertices; rounding-based welds can fuse distinct float32-coincident
    # vertices and destroy manifoldness (observed 2 -> 22 components).
    _ensure_outward(out)
    return out


def transform(mesh: trimesh.Trimesh,
              translate: Sequence[float] = (0, 0, 0),
              rotate_deg: Sequence[float] = (0, 0, 0),
              scale: float | Sequence[float] = 1.0) -> trimesh.Trimesh:
    m = mesh.copy()
    if np.isscalar(scale):
        s = float(scale)
        S = np.eye(4)
        S[0, 0] = S[1, 1] = S[2, 2] = s
    else:
        S = np.eye(4)
        S[0, 0], S[1, 1], S[2, 2] = np.asarray(scale, dtype=float)
    R = trimesh.transformations.euler_matrix(
        np.radians(rotate_deg[0]), np.radians(rotate_deg[1]),
        np.radians(rotate_deg[2]), axes="sxyz")
    T = trimesh.transformations.translation_matrix(translate)
    m.apply_transform(T @ R @ S)
    return m


@dataclass
class MeshStats:
    vertices: int
    faces: int
    watertight: bool
    winding_consistent: bool
    volume_mm3: Optional[float]
    area_mm2: float
    components: int
    euler_number: int
    bounding_box_mm: List[float]
    min_extent_mm: float

    def to_dict(self) -> dict:
        return {
            "vertices": self.vertices,
            "faces": self.faces,
            "watertight": self.watertight,
            "winding_consistent": self.winding_consistent,
            "volume_mm3": self.volume_mm3,
            "area_mm2": self.area_mm2,
            "components": self.components,
            "euler_number": self.euler_number,
            "bounding_box_mm": [round(x, 4) for x in self.bounding_box_mm],
            "min_extent_mm": round(self.min_extent_mm, 4),
        }


def stats(mesh: trimesh.Trimesh) -> MeshStats:
    comps = mesh.split(only_watertight=False)
    ext = mesh.extents.tolist()
    vol = float(mesh.volume) if mesh.is_watertight else None
    return MeshStats(
        vertices=int(len(mesh.vertices)),
        faces=int(len(mesh.faces)),
        watertight=bool(mesh.is_watertight),
        winding_consistent=bool(mesh.is_winding_consistent),
        volume_mm3=vol,
        area_mm2=float(mesh.area),
        components=int(len(comps)),
        euler_number=int(mesh.euler_number),
        bounding_box_mm=[float(x) for x in ext],
        min_extent_mm=float(min(ext)) if ext else 0.0,
    )


def tube_along_polyline(points: np.ndarray, radius: float,
                        segments: int = 16,
                        cap: bool = True) -> trimesh.Trimesh:
    """Sweep a circular cross-section along a polyline (parallel-transport frames)."""
    pts = np.asarray(points, dtype=np.float64)
    n = len(pts)
    if n < 2:
        raise ValueError("tube needs >= 2 points")
    tangents = np.gradient(pts, axis=0)
    tangents /= np.linalg.norm(tangents, axis=1, keepdims=True) + 1e-12
    # initial normal
    up = np.array([0.0, 0.0, 1.0])
    if abs(np.dot(up, tangents[0])) > 0.9:
        up = np.array([1.0, 0.0, 0.0])
    normal = np.cross(tangents[0], up)
    normal /= np.linalg.norm(normal)
    rings = []
    prev_t = tangents[0]
    nrm = normal
    for i in range(n):
        t = tangents[i]
        # rotate normal minimally from prev tangent to new tangent
        v = np.cross(prev_t, t)
        c = np.dot(prev_t, t)
        if np.linalg.norm(v) > 1e-9:
            ang = np.arctan2(np.linalg.norm(v), c)
            axis = v / np.linalg.norm(v)
            nrm = _rodrigues(nrm, axis, ang)
        else:
            nrm = nrm - np.dot(nrm, t) * t
            nrm /= np.linalg.norm(nrm) + 1e-12
        binorm = np.cross(t, nrm)
        ring = []
        for s in range(segments):
            a = 2 * np.pi * s / segments
            ring.append(pts[i] + radius * (np.cos(a) * nrm + np.sin(a) * binorm))
        rings.append(np.array(ring))
        prev_t = t
    verts = np.vstack(rings)
    faces = []
    for i in range(n - 1):
        for s in range(segments):
            s2 = (s + 1) % segments
            a = i * segments + s
            b = i * segments + s2
            c = (i + 1) * segments + s2
            d = (i + 1) * segments + s
            faces.append([a, b, c])
            faces.append([a, c, d])
    if cap:
        c0 = len(verts)
        c1 = c0 + 1
        verts = np.vstack([verts, pts[0], pts[-1]])
        for s in range(segments):
            s2 = (s + 1) % segments
            faces.append([c0, s2, s])
            a = (n - 1) * segments + s
            b = (n - 1) * segments + s2
            faces.append([c1, a, b])
    m = as_mesh(verts, faces)
    m.merge_vertices()
    _ensure_outward(m)
    return m


def _ensure_outward(m: trimesh.Trimesh) -> None:
    """Flip faces in place if the signed volume is negative (inward normals).
    Manifold booleans misbehave on inverted solids."""
    try:
        if m.is_watertight and m.volume < 0:
            m.invert()
    except Exception:
        pass


def _rodrigues(v, axis, ang):
    return (v * np.cos(ang) + np.cross(axis, v) * np.sin(ang)
            + axis * np.dot(axis, v) * (1 - np.cos(ang)))


def lathe(profile: np.ndarray, segments: int = 96,
          closed: bool = True) -> trimesh.Trimesh:
    """Revolve a 2D profile (N×2, [radius, z]) around the Z axis.

    If closed, the profile's first and last points are assumed distinct
    (the loop is closed implicitly by connecting last→first ring).
    """
    prof = np.asarray(profile, dtype=np.float64)
    if prof.ndim != 2 or prof.shape[1] != 2:
        raise ValueError("profile must be Nx2 [r, z]")
    if closed and np.allclose(prof[0], prof[-1]):
        prof = prof[:-1]
    n_prof = len(prof)
    angles = np.linspace(0, 2 * np.pi, segments, endpoint=False)
    verts = []
    for a in angles:
        ca, sa = np.cos(a), np.sin(a)
        for r, z in prof:
            verts.append((r * ca, r * sa, z))
    verts = np.asarray(verts)
    faces = []
    n = n_prof if closed else n_prof - 1
    for i in range(segments):
        i2 = (i + 1) % segments
        for j in range(n):
            j2 = (j + 1) % n_prof if (j + 1) < n_prof or closed else j
            if not closed and (j + 1) >= n_prof:
                continue
            a = i * n_prof + j
            b = i * n_prof + j2
            c = i2 * n_prof + j2
            d = i2 * n_prof + j
            faces.append([a, b, c])
            faces.append([a, c, d])
    m = as_mesh(verts, faces)
    m.merge_vertices()
    _ensure_outward(m)
    return m


def revolve_solid_closed(profile: np.ndarray, segments: int = 96) -> trimesh.Trimesh:
    """Revolve a CLOSED 2D profile (loop in r>=0 half plane) into a solid."""
    return lathe(profile, segments=segments, closed=True)


def min_wall_thickness_ray(mesh: trimesh.Trimesh, samples: int = 4000,
                           seed: int = 0) -> dict:
    """Ray-cast inward from face centroids; first opposite hit ≈ local thickness.

    Requires a watertight mesh for meaningful results (rays originate inside).
    Returns dict with min/median/p10 thickness (mm) and sample count.
    """
    if not mesh.is_watertight:
        return {"status": "skipped", "reason": "mesh not watertight"}
    rng = np.random.default_rng(seed)
    idx = np.arange(len(mesh.faces))
    if len(idx) > samples:
        idx = rng.choice(idx, samples, replace=False)
    centroids = mesh.triangles_center[idx]
    normals = mesh.face_normals[idx]
    origins = centroids - normals * 1e-4  # start just inside
    dirs = -normals
    try:
        locs, ray_idx, face_idx = mesh.ray.intersects_location(
            ray_origins=origins, ray_directions=dirs, multiple_hits=True)
    except Exception as e:  # pragma: no cover
        return {"status": "error", "reason": str(e)}
    if len(ray_idx) == 0:
        return {"status": "no_hits"}
    dists = np.linalg.norm(locs - origins[ray_idx], axis=1)
    # Filter grazing/adjacent-face hits that fake a 0.01 mm "wall":
    # 1) hit face must FACE the ray (we pierced the opposite side of a
    #    wall, not slid along a neighbour): dot(n_hit, dir) < -0.2
    # 2) hit face must not share a vertex with the origin face
    # 3) distance floor 0.05 mm (below any real jewelry wall)
    if face_idx is not None and len(face_idx) == len(ray_idx):
        hit_n = mesh.face_normals[face_idx]
        facing = np.einsum("ij,ij->i", hit_n, dirs[ray_idx])
        # exiting face: outward normal aligns with ray → dot > 0.
        # (dot < 0 hits are the far side THROUGH the hole — wrong wall.)
        keep_face = facing > 0.2
        # adjacency via shared vertices (vectorised with a set per origin)
        origin_face_of_ray = ray_idx  # ray i originated from face i
        # build vertex sets lazily only for kept candidates
        cand = np.nonzero(keep_face & (dists > 0.05))[0]
        good = []
        for ci in cand:
            r = int(ray_idx[ci])
            ov = set(mesh.faces[r].tolist())
            hv = set(mesh.faces[int(face_idx[ci])].tolist())
            if ov.isdisjoint(hv):
                good.append(ci)
        if not good:
            return {"status": "no_hits"}
        first = {}
        order = np.argsort(ray_idx[good], kind="stable")
        for ci in np.array(good)[order]:
            r = int(ray_idx[ci])
            if r not in first:
                first[r] = float(dists[ci])
    else:
        order = np.argsort(ray_idx, kind="stable")
        ray_idx = ray_idx[order]
        dists = dists[order]
        first = {}
        for r, d in zip(ray_idx, dists):
            if r not in first:
                first[r] = d
    if not first:
        return {"status": "no_hits"}
    vals = np.array(list(first.values()))
    vals = vals[vals > 0.05]
    if len(vals) == 0:
        return {"status": "no_hits"}
    return {
        "status": "ok",
        "samples": int(len(vals)),
        "min_mm": float(vals.min()),
        "p10_mm": float(np.percentile(vals, 10)),
        "median_mm": float(np.median(vals)),
        "coverage": float(len(vals) / len(idx)),
    }
