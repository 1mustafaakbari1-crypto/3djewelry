"""Exact Faceted Gemstone CAD Generators (Section 10).

Generates strictly watertight, positive-volume manifold meshes in millimeters
with exact crown, girdle, and pavilion proportions. Girdle plane is anchored
at z = 0 (crown extends to +z, pavilion extends to -z).
"""

from __future__ import annotations

import math
from typing import Tuple, List
import numpy as np
import trimesh


def _build_layered_cut(
    rings_xy_z: List[Tuple[np.ndarray, float]],
    top_cap_center: Tuple[float, float, float] | None = None,
    bottom_cap_center: Tuple[float, float, float] | None = None,
) -> trimesh.Trimesh:
    """Build a watertight manifold faceted polyhedron from concentric planar rings.

    Each ring has N vertices in CCW order around +Z. Consecutive rings must have
    the same vertex count N (star/kite faceting is encoded by explicit vertex rings
    with shared vertex indices so topology is strictly 2-manifold).
    """
    n_pts = len(rings_xy_z[0][0])
    verts: List[List[float]] = []
    faces: List[List[int]] = []

    ring_offsets: List[int] = []
    for xy, z in rings_xy_z:
        assert len(xy) == n_pts, "All rings must share equal angular sampling."
        ring_offsets.append(len(verts))
        for x, y in xy:
            verts.append([float(x), float(y), float(z)])

    # Stitch adjacent rings (upper ring -> lower ring) with outward normals
    for r_idx in range(len(rings_xy_z) - 1):
        off_a = ring_offsets[r_idx]
        off_b = ring_offsets[r_idx + 1]
        for i in range(n_pts):
            j = (i + 1) % n_pts
            a0, a1 = off_a + i, off_a + j
            b0, b1 = off_b + i, off_b + j
            # Ring a is higher z than ring b -> outward normal points radially out
            faces.append([a0, b0, b1])
            faces.append([a0, b1, a1])

    # Top cap (table)
    if top_cap_center is not None:
        tc_idx = len(verts)
        verts.append(list(top_cap_center))
        off_top = ring_offsets[0]
        for i in range(n_pts):
            j = (i + 1) % n_pts
            faces.append([tc_idx, off_top + i, off_top + j])

    # Bottom cap (culet)
    if bottom_cap_center is not None:
        bc_idx = len(verts)
        verts.append(list(bottom_cap_center))
        off_bot = ring_offsets[-1]
        for i in range(n_pts):
            j = (i + 1) % n_pts
            faces.append([bc_idx, off_bot + j, off_bot + i])

    mesh = trimesh.Trimesh(
        vertices=np.asarray(verts, dtype=np.float64),
        faces=np.asarray(faces, dtype=np.int64),
        process=True,
    )
    if mesh.volume < 0:
        mesh.invert()
    trimesh.repair.fix_normals(mesh)
    return mesh


def _round_brilliant_tolkowsky(diameter_mm: float) -> trimesh.Trimesh:
    """True 57-facet Tolkowsky Round Brilliant cut.

    Proportions (as fraction of diameter D):
    - Table diameter: 0.56 D
    - Crown height: 0.162 D
    - Girdle thickness: 0.025 D (centered around z=0: +0.0125 D to -0.0125 D)
    - Pavilion depth: 0.431 D
    - Total depth: 0.618 D
    """
    R = diameter_mm / 2.0
    table_r = 0.56 * R
    star_r = 0.77 * R
    crown_h = 0.162 * diameter_mm
    star_z = 0.0125 * diameter_mm + 0.52 * crown_h
    girdle_top_z = 0.0125 * diameter_mm
    girdle_bot_z = -0.0125 * diameter_mm
    pav_mid_r = 0.68 * R
    pav_mid_z = girdle_bot_z - 0.30 * (0.431 * diameter_mm)
    culet_z = girdle_bot_z - 0.431 * diameter_mm

    # Construct authentic 8-fold brilliant symmetry:
    # 8 table corners (angles 0, 45, ..., 315)
    # 8 star mid-points (angles 22.5, 67.5, ...)
    # 16 girdle points (angles 0, 22.5, 45, ...)
    # 8 lower-girdle inner pavilion vertices (angles 22.5, 67.5, ...)
    verts: List[List[float]] = []
    faces: List[List[int]] = []

    table_center = 0
    verts.append([0.0, 0.0, girdle_top_z + crown_h])

    # 8 table vertices (1..8)
    table_ids = []
    for k in range(8):
        a = k * (math.pi / 4.0)
        table_ids.append(len(verts))
        verts.append([table_r * math.cos(a), table_r * math.sin(a), girdle_top_z + crown_h])

    # 8 star-junction vertices (9..16) at half-angles
    star_ids = []
    for k in range(8):
        a = (k + 0.5) * (math.pi / 4.0)
        star_ids.append(len(verts))
        verts.append([star_r * math.cos(a), star_r * math.sin(a), star_z])

    # 16 upper girdle vertices (17..32)
    ug_ids = []
    for k in range(16):
        a = k * (math.pi / 8.0)
        ug_ids.append(len(verts))
        verts.append([R * math.cos(a), R * math.sin(a), girdle_top_z])

    # 16 lower girdle vertices (33..48)
    lg_ids = []
    for k in range(16):
        a = k * (math.pi / 8.0)
        lg_ids.append(len(verts))
        verts.append([R * math.cos(a), R * math.sin(a), girdle_bot_z])

    # 8 pavilion break vertices (49..56) at half-angles (matching star angles)
    pav_ids = []
    for k in range(8):
        a = (k + 0.5) * (math.pi / 4.0)
        pav_ids.append(len(verts))
        verts.append([pav_mid_r * math.cos(a), pav_mid_r * math.sin(a), pav_mid_z])

    culet_id = len(verts)
    verts.append([0.0, 0.0, culet_z])

    # Table (8 triangles forming planar octagon)
    for k in range(8):
        k_next = (k + 1) % 8
        faces.append([table_center, table_ids[k], table_ids[k_next]])

    # Crown facets:
    # - 8 Star facets: (table[k], star[k], table[k+1])
    # - 8 Bezel (kite) facets split along symmetry axis into 2 coplanar tris:
    #   each kite uses table[k], star[k-1], ug[2k], star[k]
    # - 16 Upper girdle facets: (star[k], ug[2k], ug[2k+1]) and (star[k], ug[2k+1], ug[2k+2])
    for k in range(8):
        k_next = (k + 1) % 8
        k_prev = (k - 1) % 8
        t0 = table_ids[k]
        t1 = table_ids[k_next]
        s0 = star_ids[k]
        s_prev = star_ids[k_prev]
        ug0 = ug_ids[(2 * k) % 16]
        ug1 = ug_ids[(2 * k + 1) % 16]
        ug2 = ug_ids[(2 * k + 2) % 16]

        # Star facet
        faces.append([t0, s0, t1])
        # Bezel kite facet (around angle 2k)
        faces.append([t0, s_prev, ug0])
        faces.append([t0, ug0, s0])
        # Two upper girdle facets flanking ug1
        faces.append([s0, ug0, ug1])
        faces.append([s0, ug1, ug2])

    # Girdle band (16 quads -> 32 tris)
    for k in range(16):
        k_next = (k + 1) % 16
        faces.append([ug_ids[k], lg_ids[k], lg_ids[k_next]])
        faces.append([ug_ids[k], lg_ids[k_next], ug_ids[k_next]])

    # Pavilion facets:
    # - 16 Lower girdle facets: (lg[2k], pav[k], lg[2k+1])? Wait: maintain exact edge matching!
    #   Edge (lg[2k], pav[k]) and (lg[2k+2], pav[k]) bound lower girdle halves with lg[2k+1]
    # - 8 Pavilion main kite facets: (culet, pav[k], lg[2k], pav[k-1])
    for k in range(8):
        k_prev = (k - 1) % 8
        p0 = pav_ids[k]
        p_prev = pav_ids[k_prev]
        lg0 = lg_ids[(2 * k) % 16]
        lg1 = lg_ids[(2 * k + 1) % 16]
        lg2 = lg_ids[(2 * k + 2) % 16]

        # Lower girdle facets (outward normal pointing downward-out)
        faces.append([lg0, p0, lg1])
        faces.append([lg1, p0, lg2])
        # Pavilion main facets (around angle 2k)
        faces.append([lg0, p_prev, culet_id])
        faces.append([lg0, culet_id, p0])

    mesh = trimesh.Trimesh(
        vertices=np.asarray(verts, dtype=np.float64),
        faces=np.asarray(faces, dtype=np.int64),
        process=True,
    )
    if mesh.volume < 0:
        mesh.invert()
    trimesh.repair.fix_normals(mesh)
    return mesh


def _outline_points(cut: str, length_mm: float, width_mm: float, n: int = 32) -> np.ndarray:
    """Return CCW 2D girdle outline points for non-round fancy cuts."""
    hx = width_mm / 2.0
    hy = length_mm / 2.0

    if cut == "princess":
        # Square with sharp 4 corners (subdivided to 8 points for facet symmetry)
        s = min(hx, hy)
        pts = [
            (s, 0.0), (s, s), (0.0, s), (-s, s),
            (-s, 0.0), (-s, -s), (0.0, -s), (s, -s),
        ]
        return np.asarray(pts, dtype=np.float64)

    if cut in ("emerald_cut", "asscher", "radiant"):
        if cut == "asscher":
            hx = hy = min(hx, hy)
            chamfer = 0.24 * hx
        elif cut == "radiant":
            chamfer = 0.18 * min(hx, hy)
        else:
            chamfer = 0.22 * min(hx, hy)
        pts = [
            (hx, hy - chamfer),
            (hx - chamfer, hy),
            (-(hx - chamfer), hy),
            (-hx, hy - chamfer),
            (-hx, -(hy - chamfer)),
            (-(hx - chamfer), -hy),
            (hx - chamfer, -hy),
            (hx, -(hy - chamfer)),
        ]
        return np.asarray(pts, dtype=np.float64)

    if cut == "baguette":
        chamfer = 0.06 * min(hx, hy)
        pts = [
            (hx, hy - chamfer),
            (hx - chamfer, hy),
            (-(hx - chamfer), hy),
            (-hx, hy - chamfer),
            (-hx, -(hy - chamfer)),
            (-(hx - chamfer), -hy),
            (hx - chamfer, -hy),
            (hx, -(hy - chamfer)),
        ]
        return np.asarray(pts, dtype=np.float64)

    if cut == "oval":
        ang = np.linspace(0, 2 * math.pi, n, endpoint=False)
        return np.column_stack([hx * np.cos(ang), hy * np.sin(ang)])

    if cut == "cushion":
        # Superellipse (n_exp = 3.2) for pillowed cushion corners
        ang = np.linspace(0, 2 * math.pi, n, endpoint=False)
        c, s = np.cos(ang), np.sin(ang)
        p = 0.62
        x = hx * np.sign(c) * (np.abs(c) ** p)
        y = hy * np.sign(s) * (np.abs(s) ** p)
        return np.column_stack([x, y])

    if cut == "marquise":
        # Pointed eye curve (almond)
        ang = np.linspace(0, 2 * math.pi, n, endpoint=False)
        x = hx * (np.cos(ang)) * (1.0 - 0.15 * np.sin(ang) ** 2)
        y = hy * np.sign(np.sin(ang)) * (np.abs(np.sin(ang)) ** 0.85)
        # Ensure sharp tips at +/- hy
        return np.column_stack([x, y])

    if cut == "pear":
        # Teardrop: rounded bottom (-hy), pointed tip (+hy)
        ang = np.linspace(0, 2 * math.pi, n, endpoint=False)
        # Parametric teardrop
        s = np.sin(ang)
        c = np.cos(ang)
        taper = 0.5 * (1.0 - s)  # 0 at tip (s=1), 1 at base (s=-1)
        x = hx * c * (0.35 + 0.65 * (taper ** 0.55))
        y = hy * s
        return np.column_stack([x, y])

    if cut == "heart":
        ang = np.linspace(0, 2 * math.pi, n, endpoint=False)
        x = 16.0 * (np.sin(ang) ** 3)
        y = (
            13.0 * np.cos(ang)
            - 5.0 * np.cos(2 * ang)
            - 2.0 * np.cos(3 * ang)
            - np.cos(4 * ang)
        )
        # Normalize to hx, hy and ensure CCW order
        x = x / np.max(np.abs(x)) * hx
        y = (y - (np.max(y) + np.min(y)) / 2.0) / ((np.max(y) - np.min(y)) / 2.0) * hy
        # Standard heart parametrization is clockwise; reverse to CCW
        pts = np.column_stack([x, y])[::-1]
        return pts

    # Fallback circle
    ang = np.linspace(0, 2 * math.pi, n, endpoint=False)
    return np.column_stack([hx * np.cos(ang), hy * np.sin(ang)])


def create_gemstone_mesh(
    cut: str = "round_brilliant",
    diameter_mm: float = 6.5,
    length_mm: float | None = None,
    width_mm: float | None = None,
    depth_ratio: float | None = None,
) -> trimesh.Trimesh:
    """Create a watertight, outward-oriented faceted gemstone mesh in millimeters.

    Girdle center lies at z = 0; crown is +z, pavilion is -z.
    """
    cut_norm = cut.strip().lower()

    if cut_norm == "round_brilliant":
        return _round_brilliant_tolkowsky(diameter_mm)

    if cut_norm == "cabochon":
        # Domed cabochon / pearl (flat base at z=0, smooth dome to +z)
        r = diameter_mm / 2.0
        h = (depth_ratio or 0.55) * diameter_mm
        n_ang = 32
        n_lat = 10
        ang = np.linspace(0, 2 * math.pi, n_ang, endpoint=False)
        rings = []
        for k in range(1, n_lat):
            phi = (k / n_lat) * (math.pi / 2.0)
            rr = r * math.sin(phi)
            zz = h * math.cos(phi)
            rings.append((np.column_stack([rr * np.cos(ang), rr * np.sin(ang)]), zz))
        # Base ring at z = 0
        rings.append((np.column_stack([r * np.cos(ang), r * np.sin(ang)]), 0.0))
        return _build_layered_cut(
            rings,
            top_cap_center=(0.0, 0.0, h),
            bottom_cap_center=(0.0, 0.0, 0.0),
        )

    # Fancy cuts with length/width aspect ratios
    default_aspect = {
        "princess": 1.0,
        "emerald_cut": 1.35,
        "oval": 1.35,
        "pear": 1.45,
        "marquise": 1.85,
        "cushion": 1.05,
        "radiant": 1.25,
        "asscher": 1.0,
        "heart": 1.0,
        "baguette": 1.8,
    }
    aspect = default_aspect.get(cut_norm, 1.0)
    w = width_mm if width_mm is not None else diameter_mm
    l = length_mm if length_mm is not None else diameter_mm * aspect
    ref_dim = min(w, l)

    girdle_xy = _outline_points(cut_norm, l, w, n=24)
    girdle_h = 0.03 * ref_dim
    crown_h = (0.16 if cut_norm not in ("emerald_cut", "baguette", "asscher") else 0.14) * ref_dim
    pav_d = (depth_ratio if depth_ratio else 0.46) * ref_dim

    if cut_norm in ("emerald_cut", "asscher", "baguette"):
        # Step-cut tiers (2 crown steps, 2 pavilion steps)
        rings = [
            (girdle_xy * 0.62, girdle_h / 2 + crown_h),
            (girdle_xy * 0.80, girdle_h / 2 + 0.55 * crown_h),
            (girdle_xy * 1.00, girdle_h / 2),
            (girdle_xy * 1.00, -girdle_h / 2),
            (girdle_xy * 0.72, -girdle_h / 2 - 0.35 * pav_d),
            (girdle_xy * 0.40, -girdle_h / 2 - 0.72 * pav_d),
        ]
    else:
        # Brilliant-style crown + pavilion tiers
        rings = [
            (girdle_xy * 0.58, girdle_h / 2 + crown_h),
            (girdle_xy * 0.80, girdle_h / 2 + 0.50 * crown_h),
            (girdle_xy * 1.00, girdle_h / 2),
            (girdle_xy * 1.00, -girdle_h / 2),
            (girdle_xy * 0.65, -girdle_h / 2 - 0.35 * pav_d),
        ]

    # Compute centroid for caps
    cx, cy = float(np.mean(girdle_xy[:, 0])), float(np.mean(girdle_xy[:, 1]))
    return _build_layered_cut(
        rings,
        top_cap_center=(cx, cy, girdle_h / 2 + crown_h),
        bottom_cap_center=(cx, cy, -girdle_h / 2 - pav_d),
    )


def estimate_carat_weight(mesh: trimesh.Trimesh, density_g_cm3: float) -> float:
    """Exact geometric carat weight from actual mesh volume (1 ct = 0.2 g = 200 mg)."""
    vol_cm3 = abs(float(mesh.volume)) / 1000.0
    mass_g = vol_cm3 * density_g_cm3
    return mass_g * 5.0
