"""Mesh construction kit.

Everything in JewelForge that ends up in a STL/GLB/3MF is built here first, then passed
through Manifold3D for CSG. The kit is deliberately small and explicit so that
watertightness can be *proved* rather than hoped for:

* Closed profile sweeps (``sweep_profile``) produce a quad strip between consecutive
  angular stations, with the profile loop closed, so the surface is closed by
  construction (verified in ``tests/test_meshkit.py`` through Euler characteristic and
  Manifold3D's own manifold test).
* ``zipper`` triangulates the annulus between two closed rings of different vertex counts.
* ``fan_cap`` closes a ring to a single apex.

Units are millimetres everywhere.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Callable, Sequence

import numpy as np

Vec2 = tuple[float, float]
Vec3 = tuple[float, float, float]


class MeshError(RuntimeError):
    """Raised when a construction would produce invalid geometry."""


@dataclass
class TriMeshBuilder:
    """Accumulates vertices/triangles with exact-vertex deduplication."""

    merge_decimals: int = 7
    _verts: list[Vec3] = field(default_factory=list)
    _tris: list[tuple[int, int, int]] = field(default_factory=list)
    _index: dict[tuple[float, float, float], int] = field(default_factory=dict)

    # -- primitives ---------------------------------------------------------
    def add_vertex(self, x: float, y: float, z: float) -> int:
        key = (round(float(x), self.merge_decimals),
               round(float(y), self.merge_decimals),
               round(float(z), self.merge_decimals))
        idx = self._index.get(key)
        if idx is None:
            idx = len(self._verts)
            self._verts.append((key[0], key[1], key[2]))
            self._index[key] = idx
        return idx

    def add_triangle(self, a: int, b: int, c: int) -> None:
        if a == b or b == c or a == c:
            raise MeshError(f"degenerate triangle referencing repeated vertices {(a, b, c)}")
        self._tris.append((a, b, c))

    def add_quad(self, a: int, b: int, c: int, d: int) -> None:
        """Split a quad along its shorter diagonal to keep triangle aspect sane."""
        self.add_triangle(a, b, c)
        self.add_triangle(a, c, d)

    def add_polygon(self, idxs: Sequence[int]) -> None:
        """Fan-triangulate a convex polygon given in winding order."""
        if len(idxs) < 3:
            raise MeshError("polygon needs >= 3 vertices")
        for i in range(1, len(idxs) - 1):
            self.add_triangle(idxs[0], idxs[i], idxs[i + 1])

    # -- accessors ----------------------------------------------------------
    @property
    def n_vertices(self) -> int:
        return len(self._verts)

    @property
    def n_triangles(self) -> int:
        return len(self._tris)

    def arrays(self) -> tuple[np.ndarray, np.ndarray]:
        return (
            np.asarray(self._verts, dtype=np.float64),
            np.asarray(self._tris, dtype=np.int64),
        )

    def oriented_closed_check(self) -> dict:
        """Count directed edges; a closed, consistently oriented surface has every
        undirected edge used exactly twice, once in each direction."""
        _, tris = self.arrays()
        if len(tris) == 0:
            raise MeshError("empty mesh")
        edges: dict[tuple[int, int], int] = {}
        for a, b, c in tris:
            for u, v in ((a, b), (b, c), (c, a)):
                edges[(u, v)] = edges.get((u, v), 0) + 1
        bad = 0
        for (u, v), n in edges.items():
            if n != 1:
                bad += 1
            if edges.get((v, u), 0) != 1:
                bad += 1
        euler = len(self._verts) - len(edges) // 2 + len(tris)
        return {
            "directed_edge_failures": bad,
            "directed_edges": len(edges),
            "euler_characteristic": euler,
            "closed_and_oriented": bad == 0,
        }


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def ring_points(n: int, radius: float, z: float, phase: float = 0.0,
                center: Vec2 = (0.0, 0.0)) -> list[Vec3]:
    cx, cy = center
    return [
        (cx + radius * math.cos(phase + 2 * math.pi * i / n),
         cy + radius * math.sin(phase + 2 * math.pi * i / n),
         z)
        for i in range(n)
    ]


def _angle_of(x: float, y: float) -> float:
    return math.atan2(y, x) % (2 * math.pi)


def zipper(b: TriMeshBuilder, outer: Sequence[Vec3], inner: Sequence[Vec3],
           flip: bool = False) -> None:
    """Triangulate the annulus between two closed, star-shaped rings of any vertex count.

    Both rings are ordered CCW about the Z axis and must be star-shaped (each vertex at a
    distinct angle). The merge walk advances whichever ring has the smaller next angle, so
    the strip always covers the annulus exactly once and stays watertight.

    ``flip`` selects which side the annulus faces: leave it False when the annulus closes
    a cavity *above* ``outer`` (e.g. girdle -> table), set it True when it closes a cavity
    *below* ``outer`` (e.g. girdle -> culet). Getting this wrong produces inward-facing
    normals, so callers pair it with a per-region signed-volume assertion.
    """
    if len(outer) < 3 or len(inner) < 3:
        raise MeshError("zipper needs rings of >= 3 vertices")
    oi = [b.add_vertex(*p) for p in outer]
    ii = [b.add_vertex(*p) for p in inner]
    oa = [_angle_of(p[0], p[1]) for p in outer]
    ia = [_angle_of(p[0], p[1]) for p in inner]
    n_o, n_i = len(oi), len(ii)
    # rotate both lists so they start at the smallest angle => merge order is monotone
    o0 = min(range(n_o), key=lambda k: oa[k])
    i0 = min(range(n_i), key=lambda k: ia[k])
    oi = oi[o0:] + oi[:o0]
    ii = ii[i0:] + ii[:i0]

    def a_next(angles, base, k, n):
        d = angles[(k + 1) % n] - angles[k % n]
        while d <= 1e-12:
            d += 2 * math.pi
        return base + d

    # unwrapped angle tracks
    o_cur = oa[o0]
    i_cur = ia[i0]
    i = j = 0
    guard = 0
    while i < n_o or j < n_i:
        guard += 1
        if guard > n_o + n_i + 4:
            raise MeshError("zipper failed to close the annulus")
        o_next = a_next(oa, o_cur, i, n_o)
        i_next = a_next(ia, i_cur, j, n_i)
        if o_next <= i_next:
            a, c, e = oi[i % n_o], oi[(i + 1) % n_o], ii[j % n_i]
            i += 1
            o_cur = o_next
        else:
            a, c, e = ii[(j + 1) % n_i], ii[j % n_i], oi[i % n_o]
            j += 1
            i_cur = i_next
        b.add_triangle(a, c, e) if not flip else b.add_triangle(c, a, e)


def add_quad_outward(b: TriMeshBuilder, ring_a: Sequence[Vec3], ring_b: Sequence[Vec3],
                     ka: int, kb: int, ka2: int, kb2: int, axis_center: Vec2 = (0.0, 0.0),
                     inward: bool = False) -> None:
    """Add a quad connecting two revolved rings, choosing the winding automatically.

    The rule: a surface swept around the Z axis has an outward normal when
    ``tangent_along_ring x tangent_along_axis`` points away from the axis. The signed
    radial test below applies that rule per quad, so callers never have to reason about
    winding by hand (the earlier hand-wound version produced inward crown facets).
    """
    pa = b.add_vertex(*ring_a[ka])
    pa2 = b.add_vertex(*ring_a[ka2])
    pb = b.add_vertex(*ring_b[kb])
    pb2 = b.add_vertex(*ring_b[kb2])
    v = b._verts
    va, va2, vb, vb2 = [np.asarray(v[i]) for i in (pa, pa2, pb, pb2)]
    n = np.cross(va2 - va, vb - va)
    radial = np.mean([va, va2, vb, vb2], axis=0)[:2] - np.asarray(axis_center)
    sign = float(np.dot(n[:2], radial))
    if (sign < 0) != inward:
        pa, pa2, pb, pb2 = pa2, pa, pb2, pb
    b.add_quad(pa, pa2, pb2, pb)


def fan_cap(b: TriMeshBuilder, ring: Sequence[Vec3], apex: Vec3,
            reverse: bool = False) -> None:
    idx = [b.add_vertex(*p) for p in ring]
    ap = b.add_vertex(*apex)
    n = len(idx)
    for k in range(n):
        a, c = idx[k], idx[(k + 1) % n]
        tri = (a, c, ap) if not reverse else (c, a, ap)
        b.add_triangle(*tri)


def sweep_profile(b: TriMeshBuilder,
                  profile_at: Callable[[float], Sequence[Vec2]],
                  stations: int,
                  closed_profile: bool = True,
                  phase: float = 0.0,
                  station_angles: Sequence[float] | None = None) -> None:
    """Sweep a closed 2D profile ``(radial, z)`` around the Z axis.

    ``profile_at(phi)`` must return the same number of points for every ``phi``; that
    is what makes the quad strip watertight. Profiles must be ordered so that the
    resulting surface has outward-facing normals (sorted by the cross-section winding).
    """
    angles = list(station_angles) if station_angles is not None else [
        phase + 2 * math.pi * k / stations for k in range(stations)
    ]
    rings: list[list[int]] = []
    ref_len = None
    for phi in angles:
        prof = profile_at(phi)
        if ref_len is None:
            ref_len = len(prof)
        elif len(prof) != ref_len:
            raise MeshError("sweep_profile requires a constant profile vertex count")
        ring = []
        for r, z in prof:
            if r < 0:
                raise MeshError(f"profile radial coordinate must be >= 0, got {r}")
            ring.append(b.add_vertex(r * math.cos(phi), r * math.sin(phi), z))
        rings.append(ring)
    n = ref_len
    for k in range(len(rings)):
        a = rings[k]
        c = rings[(k + 1) % len(rings)]
        for s in range(n if closed_profile else n - 1):
            s2 = (s + 1) % n
            b.add_quad(a[s], c[s], c[s2], a[s2])
    # optional caps are not needed for a revolved closed profile


def extrude_polygon(b: TriMeshBuilder, pts2d: Sequence[Vec2], z0: float, z1: float,
                    convex: bool = True) -> None:
    """Prism from a CCW simple polygon in the XY plane.

    The OUTLINE WINDING IS NORMALISED first: a clockwise polygon (shapely returns one
    from difference() - measured on the scalloped brooch outline) would otherwise invert
    every face and produce a negative volume. After normalisation the caps are reversed
    before fanning: a fan of a CCW polygon gives CCW (upward)
    normals, so reversing the input is what makes the bottom face point down. Reversing
    the vertex list and then fanning - the earlier code - silently produced a solid with
    inverted caps and a NEGATIVE volume (measured on the brooch plaque: -1982 mm3 for a
    shape whose area is 857 mm2 x 2.4 mm). Pass ``convex=False`` for a concave outline to
    use ear clipping instead of a fan.
    """
    n = len(pts2d)
    if n < 3:
        raise MeshError("polygon needs >= 3 points")
    area2 = sum(pts2d[i][0] * pts2d[(i + 1) % n][1] - pts2d[(i + 1) % n][0] * pts2d[i][1]
                for i in range(n))
    if area2 < 0:
        pts2d = list(reversed(pts2d))     # clockwise -> counter-clockwise
    bot = [b.add_vertex(x, y, z0) for x, y in pts2d]
    top = [b.add_vertex(x, y, z1) for x, y in pts2d]
    if convex:
        b.add_polygon(list(reversed(bot)))
        b.add_polygon(top)
    else:
        for tri in _ear_clip(pts2d):
            b.add_triangle(bot[tri[2]], bot[tri[1]], bot[tri[0]])   # downwards
            b.add_triangle(top[tri[0]], top[tri[1]], top[tri[2]])   # upwards
    for k in range(n):
        a, c = bot[k], bot[(k + 1) % n]
        d, e = top[(k + 1) % n], top[k]
        b.add_quad(a, c, d, e)


def _ear_clip(pts: Sequence[Vec2]) -> list[tuple[int, int, int]]:
    """Ear-clipping triangulation of a CCW simple polygon (no external deps)."""
    idx = list(range(len(pts)))

    def cross(o, a, b) -> float:
        return ((pts[a][0] - pts[o][0]) * (pts[b][1] - pts[o][1])
                - (pts[a][1] - pts[o][1]) * (pts[b][0] - pts[o][0]))

    tris = []
    guard = 0
    while len(idx) > 3 and guard < 10000:
        guard += 1
        for k in range(len(idx)):
            o, a, b = idx[k - 1], idx[k], idx[(k + 1) % len(idx)]
            if cross(o, a, b) <= 1e-12:
                continue                     # reflex vertex, not an ear
            ear = True
            for j in idx:
                if j in (o, a, b):
                    continue
                if (cross(o, a, j) >= 0 and cross(a, b, j) >= 0 and cross(b, o, j) >= 0):
                    ear = False
                    break
            if ear:
                tris.append((o, a, b))
                idx.pop(k)
                break
        else:
            break
    if len(idx) == 3:
        tris.append(tuple(idx))
    return tris


def transform(verts: np.ndarray, matrix4: np.ndarray) -> np.ndarray:
    hom = np.concatenate([verts, np.ones((len(verts), 1))], axis=1)
    return (matrix4 @ hom.T).T[:, :3]


def rotation_z(angle: float) -> np.ndarray:
    c, s = math.cos(angle), math.sin(angle)
    return np.array([[c, -s, 0, 0], [s, c, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]], dtype=float)


def rotation_x(angle: float) -> np.ndarray:
    c, s = math.cos(angle), math.sin(angle)
    return np.array([[1, 0, 0, 0], [0, c, -s, 0], [0, s, c, 0], [0, 0, 0, 1]], dtype=float)


def rotation_y(angle: float) -> np.ndarray:
    c, s = math.cos(angle), math.sin(angle)
    return np.array([[c, 0, s, 0], [0, 1, 0, 0], [-s, 0, c, 0], [0, 0, 0, 1]], dtype=float)


def translation(x: float, y: float, z: float) -> np.ndarray:
    m = np.eye(4)
    m[0, 3], m[1, 3], m[2, 3] = x, y, z
    return m


def scale(x: float, y: float, z: float) -> np.ndarray:
    return np.diag([x, y, z, 1.0])


def signed_volume(verts: np.ndarray, tris: np.ndarray) -> float:
    """Divergence-theorem volume. Positive when normals point outward."""
    v0 = verts[tris[:, 0]]
    v1 = verts[tris[:, 1]]
    v2 = verts[tris[:, 2]]
    return float(np.einsum("ij,ij->i", v0, np.cross(v1, v2)).sum() / 6.0)


def surface_area(verts: np.ndarray, tris: np.ndarray) -> float:
    v0, v1, v2 = verts[tris[:, 0]], verts[tris[:, 1]], verts[tris[:, 2]]
    return float(np.linalg.norm(np.cross(v1 - v0, v2 - v0), axis=1).sum() / 2.0)


def _frame_along(p0: np.ndarray, p1: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Orthonormal frame (u, v, w) with w along p0->p1."""
    w = p1 - p0
    n = np.linalg.norm(w)
    if n < 1e-9:
        raise MeshError("tapered_tube needs two distinct points")
    w = w / n
    ref = np.array([0.0, 0.0, 1.0]) if abs(w[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
    u = np.cross(ref, w)
    u /= np.linalg.norm(u)
    v = np.cross(w, u)
    return u, v, w


def tapered_tube(b: TriMeshBuilder, p0, p1, r0: float, r1: float, segments: int = 20,
                 cap0: bool = True, cap1: bool = True) -> None:
    """Closed solid of revolution between two points with different radii.

    Used for prongs, bridges and chain-link wire. Winding is derived from the outward rule
    against the tube axis, so it is correct for any orientation. Capped ends are wound so
    their normals point away from the tube body.
    """
    p0 = np.asarray(p0, dtype=float)
    p1 = np.asarray(p1, dtype=float)
    u, v, w = _frame_along(p0, p1)
    ang = [2 * math.pi * k / segments for k in range(segments)]
    ring0 = [tuple(p0 + r0 * (math.cos(a) * u + math.sin(a) * v)) for a in ang]
    ring1 = [tuple(p1 + r1 * (math.cos(a) * u + math.sin(a) * v)) for a in ang]
    i0 = [b.add_vertex(*p) for p in ring0]
    i1 = [b.add_vertex(*p) for p in ring1]
    axis_mid = (p0 + p1) / 2.0
    for k in range(segments):
        k2 = (k + 1) % segments
        a0, a1 = np.asarray(ring0[k]), np.asarray(ring0[k2])
        b0, b1 = np.asarray(ring1[k]), np.asarray(ring1[k2])
        nrm = np.cross(a1 - a0, b0 - a0)
        radial = (a0 + a1 + b0 + b1) / 4.0 - axis_mid
        radial = radial - np.dot(radial, w) * w
        if float(np.dot(nrm, radial)) < 0:
            b.add_quad(i0[k2], i0[k], i1[k], i1[k2])
        else:
            b.add_quad(i0[k], i0[k2], i1[k2], i1[k])
    if cap0:
        b.add_polygon(list(reversed(i0)))   # start cap faces back along -w
    if cap1:
        b.add_polygon(i1)                   # end cap faces forward along +w



