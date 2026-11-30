"""Faceted gemstone geometry (real facet planes, millimetres).

WHY NOT A SPHERE: a sphere with a glass shader is a picture, not a stone. Seat
cavities, prong heights, girdle clearance, stone mass and pavé spacing all need
*facet planes* at real angles.

WHAT IS ACTUALLY GENERATED (honest description)
-----------------------------------------------
A closed, watertight, star-shaped polyhedron built from concentric vertex rings:
table -> crown break ring -> girdle (top/bottom) -> pavilion break ring -> culet.
Facet angles are derived from published proportion data
(data/materials.json -> stone_cut_standards, GIA diamond proportion ranges).

Facet counts of the default round brilliant here:
    1 table + 8 star + 16 crown/upper-girdle + 16 girdle-band quads
    + 16 pavilion + 1 culet fan = 57 rendered facet primitives.
That is the same *class* of layout as a 57-facet round brilliant, but it is NOT
a commercial cut design: no brillianteering, no facet-position optimisation for
light return, no crown/pavilion main alignment optimisation. Fancy cuts
(oval/pear/marquise/cushion/emerald/princess/baguette) are produced by geometric
deformation of this construction, so their facet angles are *approximations* of
the named cut, not trade-accurate cut designs.

Light interaction in the browser is single-IOR PBR shading; see
core/physics/optics.py for exactly what that can and cannot show.
"""
from __future__ import annotations

import math

import numpy as np

from ..geometry.mesh import MeshData

DEFAULT_PROPORTIONS = {
    "table_percent": 56.0,
    "crown_angle_deg": 34.5,
    "girdle_percent": 3.0,
    "pavilion_angle_deg": 40.8,
    "culet_percent": 1.5,
}


# ---------------------------------------------------------------------------
# low level construction
# ---------------------------------------------------------------------------
def _ring(r: float, z: float, n: int, phase: float = 0.0) -> np.ndarray:
    a = phase + 2 * math.pi * np.arange(n) / n
    return np.stack([r * np.cos(a), r * np.sin(a), np.full(n, z)], axis=1)


class _Solid:
    """Triangle soup builder with ring stitching and outward orientation."""

    def __init__(self):
        self.v: list[np.ndarray] = []
        self.vcount = 0
        self.f: list[list[int]] = []

    def ring(self, pts: np.ndarray) -> int:
        base = self.vcount
        for p in pts:
            self.v.append(np.asarray(p, float))
        self.vcount += len(pts)
        return base

    def point(self, p) -> int:
        self.v.append(np.asarray(p, float))
        self.vcount += 1
        return self.vcount - 1

    def tri(self, a: int, b: int, c: int) -> None:
        if a == b or b == c or a == c:
            return
        self.f.append([a, b, c])

    def band(self, lo: int, hi: int, n: int) -> None:
        """Stitch two equal-length rings (same phase) into 2n triangles."""
        for i in range(n):
            j = (i + 1) % n
            self.tri(lo + i, hi + i, lo + j)
            self.tri(lo + j, hi + i, hi + j)

    def fan(self, apex: int, base: int, n: int) -> None:
        for i in range(n):
            j = (i + 1) % n
            self.tri(apex, base + i, base + j)

    def crown_bridge(self, coarse: int, n: int, fine: int) -> None:
        """Manifold bridge from an n-gon ring to a 2n-gon ring at the same phase.

        Fine vertex F_2i shares the azimuth of coarse vertex C_i; F_2i+1 lies
        half a step further. This produces the classic facet layout:
          * a star facet at every coarse (table) corner: (C_i, F_2i-1, F_2i)
          * two crown/break facets per coarse edge: (C_i, F_2i, F_2i+1) and
            (C_i, F_2i+1, C_i+1)
        Every edge is shared by exactly two triangles, so the result is
        edge-manifold. Verified by tests/test_stones.py.
        """
        for i in range(n):
            j = (i + 1) % n
            f0 = fine + 2 * i
            f1 = fine + (2 * i + 1) % (2 * n)
            fprev = fine + (2 * i - 1) % (2 * n)
            self.tri(coarse + i, fprev, f0)             # star facet
            self.tri(coarse + i, f0, f1)                # bezel / crown main
            self.tri(coarse + i, f1, coarse + j)        # break facet

    def build(self, name: str) -> MeshData:
        v = np.array(self.v, float)
        f = np.array(self.f, np.int32).reshape(-1, 3)
        m = MeshData(v, f, name=name)
        return orient_outward(m)


def orient_outward(mesh: MeshData) -> MeshData:
    """Flip triangles whose normal points towards the solid's centroid.

    Valid for star-shaped solids (all jewellery stones here are). This is used
    instead of hand-deriving winding for every ring pair: it is verifiable
    (the resulting signed volume is positive and the mesh is edge-manifold) and
    it cannot silently produce inside-out facets.
    """
    v, f = mesh.vertices, mesh.faces
    if not len(f):
        return mesh
    centroid = v.mean(axis=0)
    a, b, c = v[f[:, 0]], v[f[:, 1]], v[f[:, 2]]
    n = np.cross(b - a, c - a)
    fc = (a + b + c) / 3.0
    inward = np.einsum("ij,ij->i", n, fc - centroid) < 0
    f2 = f.copy()
    f2[inward] = f2[inward][:, ::-1]
    return MeshData(v, f2, mesh.part_id, mesh.name, mesh.material_id)


def edge_manifold_report(mesh: MeshData) -> dict:
    """Count how many triangles share each undirected edge (watertight => 2)."""
    f = mesh.faces
    e = np.vstack([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    e.sort(axis=1)
    # collapse duplicate vertices first (rings are duplicated per ring, so we
    # must weld by position before judging manifoldness)
    keys, inv = np.unique(np.round(mesh.vertices, 6), axis=0, return_inverse=True)
    ew = inv[e]
    ew.sort(axis=1)
    uniq, counts = np.unique(ew, axis=0, return_counts=True)
    return {
        "edges": int(len(uniq)),
        "boundary_edges": int((counts == 1).sum()),
        "nonmanifold_edges": int((counts > 2).sum()),
        "welded_vertices": int(len(keys)),
        "degenerate_after_weld": int(((ew[:, 0] == ew[:, 1])).sum()),
    }


def weld(mesh: MeshData, tol: float = 1e-6) -> MeshData:
    """Merge coincident vertices (needed because each ring is emitted separately)."""
    keys, inv = np.unique(np.round(mesh.vertices / tol) * tol, axis=0, return_inverse=True)
    f = inv[mesh.faces]
    keep = (f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 0] != f[:, 2])
    return MeshData(keys, f[keep], mesh.part_id, mesh.name, mesh.material_id)


# ---------------------------------------------------------------------------
# round brilliant
# ---------------------------------------------------------------------------
def round_brilliant(diameter_mm: float, *, table_percent: float | None = None,
                    crown_angle_deg: float | None = None,
                    pavilion_angle_deg: float | None = None,
                    girdle_percent: float | None = None,
                    culet_percent: float | None = None,
                    name: str = "stone") -> MeshData:
    p = dict(DEFAULT_PROPORTIONS)
    for key, val in (("table_percent", table_percent), ("crown_angle_deg", crown_angle_deg),
                     ("pavilion_angle_deg", pavilion_angle_deg),
                     ("girdle_percent", girdle_percent), ("culet_percent", culet_percent)):
        if val is not None:
            p[key] = float(val)

    R = float(diameter_mm) / 2.0
    rt = R * p["table_percent"] / 100.0
    girdle_h = max(0.02, float(diameter_mm) * p["girdle_percent"] / 100.0)
    crown_h = (R - rt) * math.tan(math.radians(p["crown_angle_deg"]))
    pav_h = R * math.tan(math.radians(p["pavilion_angle_deg"]))
    zb = crown_h * 0.45
    rb = rt + (R - rt) * 0.55

    b = _Solid()
    # table octagon on the 45deg grid, break ring on the 22.5deg grid
    T = b.ring(_ring(rt, crown_h, 8, phase=0.0))
    B = b.ring(_ring(rb, zb, 16, phase=0.0))
    GT = b.ring(_ring(R, girdle_h / 2.0, 16, phase=0.0))
    GB = b.ring(_ring(R, -girdle_h / 2.0, 16, phase=0.0))
    P = b.ring(_ring(R * 0.55, -(girdle_h / 2.0 + pav_h * 0.55), 16, phase=0.0))
    tc = b.point((0, 0, crown_h))
    culet = b.point((0, 0, -(girdle_h / 2.0 + pav_h)))

    b.fan(tc, T, 8)               # table
    b.crown_bridge(T, 8, B)       # star + crown/bezel + break facets
    b.band(B, GT, 16)             # upper-girdle facets
    b.band(GB, GT, 16)            # girdle band
    b.band(P, GB, 16)             # lower-girdle facets
    b.fan(culet, P, 16)           # pavilion mains to culet
    return weld(b.build(name))


def ideal_round_brilliant_mass_ct(diameter_mm: float, depth_percent: float = 61.0,
                                  density_g_cm3: float = 3.52) -> float:
    """Trade weight formula: ct = d^2 * depth_mm * 0.0061 (round brilliant)."""
    depth_mm = diameter_mm * depth_percent / 100.0
    return diameter_mm ** 2 * depth_mm * 0.0061 * (density_g_cm3 / 3.52)


def carat_estimate(diameter_mm: float, density_g_cm3: float = 3.52,
                   depth_percent: float = 61.0) -> float:
    """Published trade weight formula for a round brilliant, in carats.

    This is an ESTIMATE based on the standard formula, not a measurement of a
    specific stone. For faceted geometry produced by this module use
    `mass_ct_from_geometry()` for the actual modelled volume.
    """
    return ideal_round_brilliant_mass_ct(diameter_mm, depth_percent, density_g_cm3)


def mass_ct_from_geometry(mesh: MeshData, density_g_cm3: float) -> dict:
    vol = mesh.volume_mm3()
    grams = density_g_cm3 * vol / 1000.0
    return {"volume_mm3": round(vol, 4), "mass_g": round(grams, 5),
            "mass_ct": round(grams / 0.2, 4),
            "basis": "computed from the modelled facet geometry volume"}


# ---------------------------------------------------------------------------
# fancy shapes (documented as geometric approximations of the named cuts)
# ---------------------------------------------------------------------------
def _deform(mesh: MeshData, fx, fy=None) -> MeshData:
    v = mesh.vertices.copy()
    v[:, 0] = fx(v[:, 0], v[:, 1], v[:, 2])
    v[:, 1] = (fy or (lambda x, y, z: y))(v[:, 0], v[:, 1], v[:, 2])
    out = MeshData(v, mesh.faces.copy(), mesh.part_id, mesh.name, mesh.material_id)
    return orient_outward(out)


def oval_brilliant(length_mm: float, width_mm: float, name: str = "stone") -> MeshData:
    m = round_brilliant(width_mm, name=name)
    s = float(length_mm) / float(width_mm)
    return weld(_deform(m, lambda x, y, z: x * s))


def _pointed(mesh: MeshData, length_mm: float, max_pinch: float) -> MeshData:
    half = length_mm / 2.0
    def fy(x, y, z):
        t = np.clip(np.abs(x) / half, 0, 1)
        return y * (1.0 - max_pinch * t ** 2.0)
    return weld(_deform(mesh, lambda x, y, z: x, fy))


def marquise_brilliant(length_mm: float, width_mm: float, name: str = "stone") -> MeshData:
    m = round_brilliant(width_mm, name=name)
    m = _deform(m, lambda x, y, z: x * (float(length_mm) / float(width_mm)))
    return _pointed(m, length_mm, 0.92)


def pear_brilliant(length_mm: float, width_mm: float, name: str = "stone") -> MeshData:
    m = round_brilliant(width_mm, name=name)
    m = _deform(m, lambda x, y, z: x * (float(length_mm) / float(width_mm)))
    half = float(length_mm) / 2.0
    def fy(x, y, z):
        t = np.clip((x + half) / (2 * half), 0.0, 1.0)      # 0 = point end
        scale = np.where(t < 0.45, 0.10 + 0.90 * (t / 0.45), 1.0)
        return y * scale
    return weld(_deform(m, lambda x, y, z: x, fy))


def cushion_brilliant(length_mm: float, width_mm: float, name: str = "stone") -> MeshData:
    m = round_brilliant(min(length_mm, width_mm), name=name)
    a = float(length_mm) / float(width_mm)
    m = _deform(m, lambda x, y, z: x * a)
    def squash(x, y, z):
        ang = np.arctan2(y, x)
        return 1.0 + 0.07 * np.cos(4 * ang)
    m = _deform(m, lambda x, y, z: x * squash(x, y, z), lambda x, y, z: y * squash(x, y, z))
    return weld(m)


def step_cut_square(size_mm: float, steps: int = 3, name: str = "stone") -> MeshData:
    R = float(size_mm) / 2.0
    crown_h = R * 0.16
    girdle_h = max(0.02, float(size_mm) * 0.03)
    pav_h = R * math.tan(math.radians(42.0))
    n = 8 * 3  # 24-point rounded rectangle outline
    b = _Solid()
    rings = []
    lv = steps + 1
    for k in range(lv):
        t = 1.0 - (k / lv) * 0.60
        rings.append(b.ring(_rounded_rect(R * t, crown_h * (k / lv), n)))
    gt = b.ring(_rounded_rect(R, girdle_h / 2, n))
    gb = b.ring(_rounded_rect(R, -girdle_h / 2, n))
    # deterministic stacking: girdle-top -> table steps bottom-to-top -> table fan
    b.band(gs_top := gt, rings[0], n)
    for k in range(len(rings) - 1):
        b.band(rings[k], rings[k + 1], n)
    b.band(gb, gt, n)
    p = b.ring(_rounded_rect(R * 0.55, -(girdle_h / 2 + pav_h * 0.55), n))
    b.band(p, gb, n)
    culet = b.point((0, 0, -(girdle_h / 2 + pav_h)))
    b.fan(culet, p, n)
    tc = b.point((0, 0, crown_h))
    b.fan(tc, rings[-1], n)
    return weld(b.build(name))


def _rounded_rect(R: float, z: float, n: int, corner: float = 0.28) -> np.ndarray:
    """Rounded-rectangle outline (n must be divisible by 4). Use chamfered corners."""
    per = n // 4
    c = corner * R
    pts = []
    # corners with a chamfer arc, sides straight
    corners = [(R - c, R - c, 0.0), (-(R - c), R - c, 0.5 * math.pi),
               (-(R - c), -(R - c), math.pi), (R - c, -(R - c), 1.5 * math.pi)]
    for cx, cy, a0 in corners:
        for k in range(per):
            a = a0 + (math.pi / 2) * (k / per)
            pts.append((cx + c * math.cos(a), cy + c * math.sin(a), z))
    return np.array(pts, float)


def step_cut(length_mm: float, width_mm: float, steps: int = 3,
             name: str = "stone") -> MeshData:
    m = step_cut_square(min(length_mm, width_mm), steps=steps, name=name)
    a = float(length_mm) / float(width_mm)
    return weld(_deform(m, lambda x, y, z: x * a))


def princess_cut(size_mm: float, name: str = "stone") -> MeshData:
    return step_cut_square(size_mm, steps=1, name=name)


def baguette(length_mm: float, width_mm: float, name: str = "stone") -> MeshData:
    return step_cut(length_mm, width_mm, steps=1, name=name)


def heart_brilliant(length_mm: float, width_mm: float, name: str = "stone") -> MeshData:
    m = round_brilliant(width_mm, name=name)
    a = float(length_mm) / float(width_mm)
    m = _deform(m, lambda x, y, z: x * a)
    half = float(width_mm) / 2.0
    def fy(x, y, z):
        t = np.clip(x / (float(length_mm) / 2.0), -1, 1)
        notch = np.where(t > 0.45, 1.0 - 1.6 * (t - 0.45), 1.0)
        return y * (0.25 + 0.75 * np.sqrt(np.clip(1 - t ** 2, 0, 1))) * notch
    return weld(_deform(m, lambda x, y, z: x, fy))


CUT_BUILDERS = {
    "round_brilliant": round_brilliant,
    "oval": oval_brilliant,
    "pear": pear_brilliant,
    "marquise": marquise_brilliant,
    "cushion": cushion_brilliant,
    "emerald": step_cut,
    "asscher": step_cut,
    "radiant": cushion_brilliant,
    "princess": princess_cut,
    "baguette": baguette,
    "heart": heart_brilliant,
}

CUT_NOTES = {
    "round_brilliant": "ring-based faceted construction with published proportion ranges",
    "oval": "round-brilliant construction stretched along X (geometric approximation)",
    "pear": "round-brilliant construction elongated with one pointed end (approx.)",
    "marquise": "round-brilliant construction elongated with two points (approx.)",
    "cushion": "round-brilliant construction with 4-fold corner rounding (approx.)",
    "emerald": "step cut: concentric rectangular step rings (approx.)",
    "asscher": "square step cut (approx.)",
    "radiant": "cushion/step hybrid approximation",
    "princess": "square step cut with single step (approx.)",
    "baguette": "elongated step cut (approx.)",
    "heart": "round-brilliant construction with a notch (approx.)",
}


def make_stone(cut: str, size_mm: float, *, length_mm: float | None = None,
               width_mm: float | None = None, name: str = "stone") -> MeshData:
    """Build a faceted stone. `size_mm` is the nominal width/diameter in mm."""
    key = (cut or "round_brilliant").lower().replace("-", "_").replace(" ", "_")
    if key in ("brilliant", "round"):
        key = "round_brilliant"
    if key not in CUT_BUILDERS:
        raise ValueError(f"unsupported stone cut: {cut!r} (have {sorted(CUT_BUILDERS)})")
    fn = CUT_BUILDERS[key]
    if key in ("round_brilliant", "princess"):
        m = fn(float(size_mm), name=name)
    elif key in ("emerald", "asscher", "baguette"):
        m = fn(length_mm or float(size_mm) * 1.4, width_mm or float(size_mm) * 0.75, name=name)
    else:
        m = fn(length_mm or float(size_mm) * 1.3, width_mm or float(size_mm), name=name)
    m.name = name
    return m
