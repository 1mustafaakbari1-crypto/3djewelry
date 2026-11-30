"""Parametric 3D jewelry CAD primitives powered by Manifold3D (guaranteed 2-manifold CSG).

All units are millimeters (mm). Coordinate convention:
- Rings: finger axis along Z, crown/top of ring at +Y, shank bottom at -Y, band width along Z.
- Gemstones: girdle plane in XY, table at +Z, culet at -Z (transformed into setting frame).
"""

from __future__ import annotations

import math
from typing import Dict, List, Sequence, Tuple

import manifold3d as m3d
import numpy as np
import trimesh

from ..schemas import GemstoneCut, RingProfile


# ---------------------------------------------------------------------------
# Low-level Manifold3D <-> Trimesh bridge & tube/loft builders
# ---------------------------------------------------------------------------

def manifold_from_verts_faces(vertices: np.ndarray, faces: np.ndarray) -> m3d.Manifold:
    """Create a guaranteed-oriented Manifold3D solid from numpy arrays."""
    v = np.ascontiguousarray(vertices, dtype=np.float32)
    f = np.ascontiguousarray(faces, dtype=np.uint32)
    # Verify positive signed volume; flip winding if inverted
    v0 = v[f[:, 0]]
    v1 = v[f[:, 1]]
    v2 = v[f[:, 2]]
    signed_vol = float(np.sum(np.einsum("ij,ij->i", v0, np.cross(v1, v2))) / 6.0)
    if signed_vol < 0:
        f = f[:, [0, 2, 1]].copy()
    mesh = m3d.Mesh(vert_properties=v, tri_verts=f)
    mesh.merge()
    return m3d.Manifold(mesh)


def manifold_to_trimesh(solid: m3d.Manifold) -> trimesh.Trimesh:
    """Convert a Manifold3D solid to an independent Trimesh mesh for QC and export."""
    mesh = solid.to_mesh()
    verts = np.asarray(mesh.vert_properties[:, :3], dtype=np.float64)
    faces = np.asarray(mesh.tri_verts, dtype=np.int64)
    tm = trimesh.Trimesh(vertices=verts, faces=faces, process=False)
    return tm


def trimesh_to_manifold(tm: trimesh.Trimesh) -> m3d.Manifold:
    return manifold_from_verts_faces(np.asarray(tm.vertices), np.asarray(tm.faces))


def union_all(solids: Sequence[m3d.Manifold]) -> m3d.Manifold:
    valid = [s for s in solids if s is not None and not s.is_empty()]
    if not valid:
        return m3d.Manifold()
    return m3d.Manifold.batch_boolean(valid, m3d.OpType.Add)


def build_lofted_closed_tube(
    rings_3d: List[np.ndarray],
    closed_loop: bool = True,
) -> m3d.Manifold:
    """Build a watertight lofted solid from a sequence of 3D cross-section polygons (each shape [K, 3]).

    If closed_loop=True, connects the last ring back to the first (torus/shank topology).
    If closed_loop=False, caps both ends cleanly using fan triangulation from ring centroids.
    """
    n_rings = len(rings_3d)
    k = rings_3d[0].shape[0]
    verts_list = [r.astype(np.float64) for r in rings_3d]
    faces: List[Tuple[int, int, int]] = []

    seg_count = n_rings if closed_loop else n_rings - 1
    for i in range(seg_count):
        ni = (i + 1) % n_rings
        base_i = i * k
        base_ni = ni * k
        for j in range(k):
            nj = (j + 1) % k
            a = base_i + j
            b = base_i + nj
            c = base_ni + nj
            d = base_ni + j
            faces.append((a, b, c))
            faces.append((a, c, d))

    verts = np.vstack(verts_list)

    if not closed_loop:
        # Start cap
        c0_idx = len(verts)
        c0 = rings_3d[0].mean(axis=0, keepdims=True)
        # End cap
        c1_idx = len(verts) + 1
        c1 = rings_3d[-1].mean(axis=0, keepdims=True)
        verts = np.vstack([verts, c0, c1])
        base_end = (n_rings - 1) * k
        for j in range(k):
            nj = (j + 1) % k
            faces.append((c0_idx, nj, j))
            faces.append((c1_idx, base_end + j, base_end + nj))

    return manifold_from_verts_faces(verts, np.asarray(faces, dtype=np.uint32))


def build_swept_wire(
    centerline: np.ndarray,
    radii: np.ndarray | float,
    radial_segments: int = 16,
    closed_loop: bool = False,
    cap_spheres: bool = False,
) -> m3d.Manifold:
    """Sweep a circular cross-section along an arbitrary 3D polyline using Bishop parallel transport."""
    pts = np.asarray(centerline, dtype=np.float64)
    n = len(pts)
    if np.isscalar(radii):
        r_arr = np.full(n, float(radii), dtype=np.float64)
    else:
        r_arr = np.asarray(radii, dtype=np.float64)

    # Compute smooth tangents
    tangents = np.zeros_like(pts)
    for i in range(n):
        if closed_loop:
            t = pts[(i + 1) % n] - pts[(i - 1) % n]
        elif i == 0:
            t = pts[1] - pts[0]
        elif i == n - 1:
            t = pts[-1] - pts[-2]
        else:
            t = pts[i + 1] - pts[i - 1]
        norm = np.linalg.norm(t)
        tangents[i] = t / (norm if norm > 1e-9 else 1.0)

    # Initial frame
    t0 = tangents[0]
    ref = np.array([0.0, 0.0, 1.0]) if abs(t0[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
    n0 = np.cross(t0, ref)
    n0 /= np.linalg.norm(n0)
    b0 = np.cross(t0, n0)

    normals = [n0]
    binormals = [b0]
    for i in range(1, n):
        t_prev = tangents[i - 1]
        t_curr = tangents[i]
        v = np.cross(t_prev, t_curr)
        s = np.linalg.norm(v)
        c = float(np.clip(np.dot(t_prev, t_curr), -1.0, 1.0))
        if s < 1e-8:
            ni = normals[-1]
        else:
            axis = v / s
            angle = math.atan2(s, c)
            # Rodrigues rotation
            k_vec = axis
            n_prev = normals[-1]
            ni = (
                n_prev * math.cos(angle)
                + np.cross(k_vec, n_prev) * math.sin(angle)
                + k_vec * np.dot(k_vec, n_prev) * (1.0 - math.cos(angle))
            )
            ni = ni - np.dot(ni, t_curr) * t_curr
            ni /= np.linalg.norm(ni)
        bi = np.cross(t_curr, ni)
        normals.append(ni)
        binormals.append(bi)

    # Twist closure correction for closed loops
    twist_step = 0.0
    if closed_loop:
        # Compare last frame rotated onto t0 with n0
        t_last = tangents[-1]
        n_end = normals[-1]
        n_end_proj = n_end - np.dot(n_end, t0) * t0
        if np.linalg.norm(n_end_proj) > 1e-8:
            n_end_proj /= np.linalg.norm(n_end_proj)
            cos_a = float(np.clip(np.dot(n_end_proj, n0), -1.0, 1.0))
            sin_a = float(np.dot(np.cross(n_end_proj, n0), t0))
            twist_total = math.atan2(sin_a, cos_a)
            twist_step = twist_total / n

    angles = np.linspace(0.0, 2.0 * math.pi, radial_segments, endpoint=False)
    rings: List[np.ndarray] = []
    for i in range(n):
        ang = angles + twist_step * i
        ca = np.cos(ang)[:, None]
        sa = np.sin(ang)[:, None]
        ring = pts[i] + r_arr[i] * (ca * normals[i] + sa * binormals[i])
        rings.append(ring)

    solid = build_lofted_closed_tube(rings, closed_loop=closed_loop)
    if cap_spheres and not closed_loop:
        s0 = m3d.Manifold.sphere(float(r_arr[0]), radial_segments).translate(tuple(pts[0]))
        s1 = m3d.Manifold.sphere(float(r_arr[-1]), radial_segments).translate(tuple(pts[-1]))
        solid = union_all([solid, s0, s1])
    return solid


# ---------------------------------------------------------------------------
# 2D Ring Cross-Section Profiles (Section 08)
# ---------------------------------------------------------------------------

def ring_section_profile_2d(
    profile: RingProfile,
    width_mm: float,
    thickness_mm: float,
    n_pts: int = 32,
) -> np.ndarray:
    """Generate a closed 2D cross-section polygon (u=radial offset >= 0 from inner rail, v=axial Z).

    Minimum radial offset u_min is guaranteed to be exactly 0.0 at v=0 so inner diameter is exact.
    """
    hw = width_mm / 2.0
    th = thickness_mm
    t = np.linspace(0.0, 2.0 * math.pi, n_pts, endpoint=False)

    if profile == RingProfile.FLAT:
        # Chamfered rectangle so edges are comfortable and castable
        ch = min(0.18, th * 0.12, hw * 0.12)
        corners = np.array([
            [0.0, -hw + ch],
            [ch, -hw],
            [th - ch, -hw],
            [th, -hw + ch],
            [th, hw - ch],
            [th - ch, hw],
            [ch, hw],
            [0.0, hw - ch],
        ])
        # Resample uniformly to n_pts
        return _resample_closed_polygon(corners, n_pts)

    elif profile == RingProfile.ROUNDED:
        # Classic half-round (D-profile): flat interior, domed exterior
        u = np.where(np.cos(t) >= 0, th * np.cos(t), 0.08 * th * (1.0 + np.cos(t)))
        v = hw * np.sin(t)
        u -= u.min()
        # Scale radially to exact thickness
        u = u * (th / max(u.max(), 1e-6))
        return np.column_stack([u, v])

    elif profile == RingProfile.COMFORT_FIT or profile == RingProfile.WIDE_BAND:
        # Superellipse with gently domed comfort-fit interior and soft rounded exterior
        p_exp = 2.6 if profile == RingProfile.WIDE_BAND else 2.2
        cu = np.sign(np.cos(t)) * (np.abs(np.cos(t)) ** (2.0 / p_exp))
        cv = np.sign(np.sin(t)) * (np.abs(np.sin(t)) ** (2.0 / p_exp))
        u = 0.5 * th * (1.0 + cu)
        v = hw * cv
        return np.column_stack([u, v])

    elif profile == RingProfile.KNIFE_EDGE:
        # Comfort interior rising to a sharp-crested triangular ridge on outer face
        pts = np.array([
            [0.0, 0.0],
            [0.12 * th, -0.65 * hw],
            [0.30 * th, -hw],
            [0.52 * th, -0.78 * hw],
            [th, -0.06 * hw],
            [th, 0.06 * hw],
            [0.52 * th, 0.78 * hw],
            [0.30 * th, hw],
            [0.12 * th, 0.65 * hw],
        ])
        return _resample_closed_polygon(pts, n_pts)

    else:
        # Cathedral, Split Shank, Tapered, Custom default to smooth court/comfort profile
        cu = np.sign(np.cos(t)) * (np.abs(np.cos(t)) ** 0.85)
        cv = np.sign(np.sin(t)) * (np.abs(np.sin(t)) ** 0.85)
        u = 0.5 * th * (1.0 + cu)
        v = hw * cv
        return np.column_stack([u, v])


def _resample_closed_polygon(pts: np.ndarray, n_pts: int) -> np.ndarray:
    closed = np.vstack([pts, pts[0]])
    diffs = np.diff(closed, axis=0)
    seg_lens = np.linalg.norm(diffs, axis=1)
    cum = np.concatenate([[0.0], np.cumsum(seg_lens)])
    total = cum[-1]
    targets = np.linspace(0.0, total, n_pts, endpoint=False)
    out = np.zeros((n_pts, 2), dtype=np.float64)
    for idx, s in enumerate(targets):
        seg = int(np.searchsorted(cum, s, side="right")) - 1
        seg = max(0, min(seg, len(seg_lens) - 1))
        alpha = (s - cum[seg]) / max(seg_lens[seg], 1e-9)
        out[idx] = closed[seg] * (1.0 - alpha) + closed[seg + 1] * alpha
    return out


# ---------------------------------------------------------------------------
# Parametric Ring Shank Builder (supports all 9 profiles + exact inner radius!)
# ---------------------------------------------------------------------------

def build_ring_shank(
    inner_diameter_mm: float,
    band_width_mm: float,
    band_thickness_mm: float,
    profile: RingProfile = RingProfile.COMFORT_FIT,
    taper_ratio: float = 0.80,
    cathedral_lift_mm: float = 2.0,
    split_gap_mm: float = 1.6,
    azimuth_segments: int = 96,
    section_segments: int = 28,
    top_opening_angle_deg: float = 0.0,
) -> m3d.Manifold:
    """Build a watertight 2-manifold ring shank with exact inner diameter.

    Finger hole axis is Z; crown/top is at +Y (theta = pi/2).
    """
    r_in = inner_diameter_mm / 2.0
    base_sec = ring_section_profile_2d(profile, band_width_mm, band_thickness_mm, section_segments)
    # Normalize base_sec into unit factors
    u_norm = base_sec[:, 0] / max(band_thickness_mm, 1e-6)
    v_norm = base_sec[:, 1] / max(band_width_mm / 2.0, 1e-6)

    thetas = np.linspace(0.0, 2.0 * math.pi, azimuth_segments, endpoint=False)

    if profile == RingProfile.SPLIT_SHANK:
        # Build main lower-to-upper continuous rail + two split upper arms arching smoothly
        # Main base band stays intact while upper shoulders split along +-Z
        rings_a: List[np.ndarray] = []
        rings_b: List[np.ndarray] = []
        for th in thetas:
            # Proximity to top (+Y, theta = pi/2)
            top_w = max(0.0, math.sin(th)) ** 2.2
            z_shift = 0.5 * split_gap_mm * top_w
            w_local = band_width_mm * (1.0 - 0.35 * top_w)
            t_local = band_thickness_mm * (1.0 + 0.15 * top_w)
            c, s = math.cos(th), math.sin(th)
            rad = r_in + u_norm * t_local
            z_base = v_norm * (w_local / 2.0)
            rings_a.append(np.column_stack([rad * c, rad * s, z_base + z_shift]))
            rings_b.append(np.column_stack([rad * c, rad * s, z_base - z_shift]))
        shank_a = build_lofted_closed_tube(rings_a, closed_loop=True)
        shank_b = build_lofted_closed_tube(rings_b, closed_loop=True)
        return union_all([shank_a, shank_b])

    rings: List[np.ndarray] = []
    for th in thetas:
        # Top proximity (1 at crown +Y, 0 at bottom -Y)
        top_factor = 0.5 * (1.0 + math.sin(th))
        crown_focus = max(0.0, math.sin(th)) ** 3.0

        w_local = band_width_mm
        t_local = band_thickness_mm
        r_offset = 0.0

        if profile == RingProfile.TAPERED:
            w_local = band_width_mm * (1.0 - (1.0 - taper_ratio) * crown_focus)
            t_local = band_thickness_mm * (1.0 + 0.15 * crown_focus)
        elif profile == RingProfile.CATHEDRAL:
            w_local = band_width_mm * (1.0 - 0.18 * crown_focus)
            # Cathedral arches smoothly lift outer shank toward head while preserving inner finger rail!
            t_local = band_thickness_mm + cathedral_lift_mm * (max(0.0, math.sin(th)) ** 4.0)
        elif profile == RingProfile.WIDE_BAND:
            w_local = max(band_width_mm, 5.5)

        c, s = math.cos(th), math.sin(th)
        rad = r_in + r_offset + u_norm * t_local
        z = v_norm * (w_local / 2.0)
        ring_3d = np.column_stack([rad * c, rad * s, z])
        rings.append(ring_3d)

    shank = build_lofted_closed_tube(rings, closed_loop=True)

    # Optional clean bridge cutout at crown for open gallery seating
    if top_opening_angle_deg > 1.0:
        cut_w = 2.0 * (r_in + band_thickness_mm) * math.sin(math.radians(top_opening_angle_deg / 2.0))
        cutter = m3d.Manifold.cube([cut_w, band_thickness_mm * 3.0 + cathedral_lift_mm, band_width_mm * 2.5], center=True)
        cutter = cutter.translate((0.0, r_in + band_thickness_mm * 0.5, 0.0))
        shank = shank - cutter

    return shank


# ---------------------------------------------------------------------------
# Faceted Gemstone Geometry (Section 10 — actual faceted crystal solids!)
# ---------------------------------------------------------------------------

def build_gemstone(
    cut: GemstoneCut,
    diameter_mm: float,
    length_ratio: float = 1.0,
) -> m3d.Manifold:
    """Generate a guaranteed watertight faceted gemstone solid.

    Local frame: girdle centered at Z=0, table faces +Z, culet at -Z.
    Proportions follow GIA / Tolkowsky brilliant & standard fancy cut ratios.
    """
    r = diameter_mm / 2.0

    if cut == GemstoneCut.ROUND_BRILLIANT:
        # Tolkowsky / GIA Ideal Round Brilliant (57 facets: table + 8 star + 8 bezel + 16 upper girdle
        # + 16 lower girdle + 8 pavilion mains + girdle band)
        table_r = r * 0.56
        crown_h = diameter_mm * 0.155
        girdle_h = max(0.14, diameter_mm * 0.032)
        pavilion_d = diameter_mm * 0.432
        star_r = r * 0.78
        star_z = girdle_h / 2.0 + crown_h * 0.58

        pts: List[List[float]] = []
        # Table octagon (8 vertices)
        for i in range(8):
            a = math.radians(i * 45.0 + 22.5)
            pts.append([table_r * math.cos(a), table_r * math.sin(a), girdle_h / 2.0 + crown_h])
        # Star / bezel junctions (8 vertices)
        for i in range(8):
            a = math.radians(i * 45.0)
            pts.append([star_r * math.cos(a), star_r * math.sin(a), star_z])
        # Upper and lower girdle (16 vertices each)
        for i in range(16):
            a = math.radians(i * 22.5)
            pts.append([r * math.cos(a), r * math.sin(a), girdle_h / 2.0])
            pts.append([r * math.cos(a), r * math.sin(a), -girdle_h / 2.0])
        # Lower pavilion break (8 vertices)
        for i in range(8):
            a = math.radians(i * 45.0 + 22.5)
            pts.append([r * 0.72 * math.cos(a), r * 0.72 * math.sin(a), -girdle_h / 2.0 - pavilion_d * 0.25])
        # Culet point
        pts.append([0.0, 0.0, -girdle_h / 2.0 - pavilion_d])

        return m3d.Manifold.hull_points(np.asarray(pts, dtype=np.float32))

    elif cut in (GemstoneCut.PRINCESS, GemstoneCut.ASSCHER, GemstoneCut.RADIANT):
        # Square/rectangular faceted cut with chamfered corners
        rx = r
        ry = r * (length_ratio if cut == GemstoneCut.RADIANT else 1.0)
        cham = 0.06 if cut == GemstoneCut.PRINCESS else 0.24
        crown_h = diameter_mm * 0.14
        girdle_h = max(0.15, diameter_mm * 0.03)
        pav_d = diameter_mm * 0.52

        def oct_ring(sx: float, sy: float, z: float, c_frac: float) -> List[List[float]]:
            cx, cy = sx * (1.0 - c_frac), sy * (1.0 - c_frac)
            return [
                [sx, cy, z], [cx, sy, z],
                [-cx, sy, z], [-sx, cy, z],
                [-sx, -cy, z], [-cx, -sy, z],
                [cx, -sy, z], [sx, -cy, z],
            ]

        pts = []
        pts.extend(oct_ring(rx * 0.68, ry * 0.68, girdle_h / 2.0 + crown_h, cham))
        pts.extend(oct_ring(rx * 0.86, ry * 0.86, girdle_h / 2.0 + crown_h * 0.5, cham))
        pts.extend(oct_ring(rx, ry, girdle_h / 2.0, cham))
        pts.extend(oct_ring(rx, ry, -girdle_h / 2.0, cham))
        pts.extend(oct_ring(rx * 0.58, ry * 0.58, -girdle_h / 2.0 - pav_d * 0.45, cham))
        pts.append([0.0, 0.0, -girdle_h / 2.0 - pav_d])
        return m3d.Manifold.hull_points(np.asarray(pts, dtype=np.float32))

    elif cut in (GemstoneCut.EMERALD, GemstoneCut.BAGUETTE):
        ratio = max(1.35, length_ratio) if cut == GemstoneCut.EMERALD else max(1.7, length_ratio)
        rx = r
        ry = r * ratio
        cham = 0.22 if cut == GemstoneCut.EMERALD else 0.05
        crown_h = diameter_mm * 0.13
        girdle_h = max(0.15, diameter_mm * 0.03)
        pav_d = diameter_mm * 0.46

        def step_ring(sx: float, sy: float, z: float) -> List[List[float]]:
            cx, cy = sx * (1.0 - cham), sy * (1.0 - cham)
            return [
                [sx, cy, z], [cx, sy, z], [-cx, sy, z], [-sx, cy, z],
                [-sx, -cy, z], [-cx, -sy, z], [cx, -sy, z], [sx, -cy, z],
            ]

        pts = []
        pts.extend(step_ring(rx * 0.65, ry * 0.72, girdle_h / 2.0 + crown_h))
        pts.extend(step_ring(rx * 0.84, ry * 0.88, girdle_h / 2.0 + crown_h * 0.52))
        pts.extend(step_ring(rx, ry, girdle_h / 2.0))
        pts.extend(step_ring(rx, ry, -girdle_h / 2.0))
        pts.extend(step_ring(rx * 0.62, ry * 0.70, -girdle_h / 2.0 - pav_d * 0.55))
        # Keel line at bottom of step-cut pavilion
        pts.append([0.0, ry * 0.42, -girdle_h / 2.0 - pav_d])
        pts.append([0.0, -ry * 0.42, -girdle_h / 2.0 - pav_d])
        return m3d.Manifold.hull_points(np.asarray(pts, dtype=np.float32))

    elif cut == GemstoneCut.CABOCHON:
        # Smooth dome for opal / pearl
        n_ring = 24
        dome_h = diameter_mm * 0.42
        pts = []
        for layer in range(1, 7):
            phi = (math.pi / 2.0) * (layer / 6.0)
            rad = r * math.cos(phi)
            z = dome_h * math.sin(phi)
            for i in range(n_ring):
                a = 2.0 * math.pi * i / n_ring
                pts.append([rad * math.cos(a), rad * length_ratio * math.sin(a), z])
        for i in range(n_ring):
            a = 2.0 * math.pi * i / n_ring
            pts.append([r * math.cos(a), r * length_ratio * math.sin(a), 0.0])
            pts.append([r * 0.92 * math.cos(a), r * 0.92 * length_ratio * math.sin(a), -0.18])
        pts.append([0.0, 0.0, dome_h])
        return m3d.Manifold.hull_points(np.asarray(pts, dtype=np.float32))

    else:
        # Fancy convex faceted shapes: OVAL, PEAR, MARQUISE, CUSHION, HEART
        ratio = max(1.35, length_ratio) if cut in (GemstoneCut.OVAL, GemstoneCut.PEAR) else (
            max(1.75, length_ratio) if cut == GemstoneCut.MARQUISE else max(1.05, length_ratio)
        )
        n = 16
        crown_h = diameter_mm * 0.15
        girdle_h = max(0.14, diameter_mm * 0.03)
        pav_d = diameter_mm * 0.43

        def outline(scale: float, z: float) -> List[List[float]]:
            out = []
            for i in range(n):
                a = 2.0 * math.pi * i / n
                if cut == GemstoneCut.CUSHION:
                    x = r * scale * np.sign(math.cos(a)) * (abs(math.cos(a)) ** 0.72)
                    y = r * ratio * scale * np.sign(math.sin(a)) * (abs(math.sin(a)) ** 0.72)
                elif cut == GemstoneCut.PEAR:
                    t = math.sin(a)
                    taper = 1.0 - 0.45 * max(0.0, t)
                    x = r * scale * math.cos(a) * taper
                    y = r * ratio * scale * t
                elif cut == GemstoneCut.MARQUISE:
                    x = r * scale * math.cos(a) * (1.0 - 0.55 * (math.sin(a) ** 2))
                    y = r * ratio * scale * math.sin(a)
                else:
                    # Oval / Heart convex approximation
                    x = r * scale * math.cos(a)
                    y = r * ratio * scale * math.sin(a)
                out.append([float(x), float(y), float(z)])
            return out

        pts = []
        pts.extend(outline(0.56, girdle_h / 2.0 + crown_h))
        pts.extend(outline(0.78, girdle_h / 2.0 + crown_h * 0.55))
        pts.extend(outline(1.0, girdle_h / 2.0))
        pts.extend(outline(1.0, -girdle_h / 2.0))
        pts.extend(outline(0.60, -girdle_h / 2.0 - pav_d * 0.45))
        pts.append([0.0, 0.0, -girdle_h / 2.0 - pav_d])
        return m3d.Manifold.hull_points(np.asarray(pts, dtype=np.float32))


# ---------------------------------------------------------------------------
# Stone Settings: Prong Basket, Bezel Cup, Halo, Pavé Seat Cutters
# ---------------------------------------------------------------------------

def build_prong_head(
    stone_diameter_mm: float,
    prong_count: int = 6,
    prong_diameter_mm: float = 0.95,
    gallery_height_mm: float = 4.6,
    cut_stone_seats: bool = True,
) -> Tuple[m3d.Manifold, float]:
    """Build a realistic multi-prong basket setting with upper & lower gallery rails and seat notches.

    Local frame: base sits at Z=0, stone girdle sits at Z=girdle_z.
    Returns (setting_manifold, girdle_z).
    """
    r_stone = stone_diameter_mm / 2.0
    r_prong = prong_diameter_mm / 2.0
    girdle_z = gallery_height_mm * 0.72
    tip_z = girdle_z + max(0.85, stone_diameter_mm * 0.16)
    base_r = max(1.1, r_stone * 0.52)
    girdle_ring_r = r_stone + r_prong * 0.58  # Prong overlaps girdle by ~42% for stone seat!

    parts: List[m3d.Manifold] = []

    # 1. Lower base gallery ring (sits solidly on shank bridge)
    base_ring_pts = np.array([
        [base_r * math.cos(a), base_r * math.sin(a), 0.45]
        for a in np.linspace(0, 2 * math.pi, 32, endpoint=False)
    ])
    parts.append(build_swept_wire(base_ring_pts, max(0.45, r_prong * 0.88), radial_segments=14, closed_loop=True))

    # 2. Upper gallery rail connecting all prongs below the girdle
    upper_r = base_r + (girdle_ring_r - base_r) * 0.72
    upper_z = girdle_z * 0.68
    upper_ring_pts = np.array([
        [upper_r * math.cos(a), upper_r * math.sin(a), upper_z]
        for a in np.linspace(0, 2 * math.pi, 36, endpoint=False)
    ])
    parts.append(build_swept_wire(upper_ring_pts, max(0.38, r_prong * 0.76), radial_segments=14, closed_loop=True))

    # 3. Individual curved tapered prongs with claw tips curving over crown
    angle_offset = math.pi / prong_count if prong_count == 4 else 0.0
    for i in range(prong_count):
        ang = 2.0 * math.pi * i / prong_count + angle_offset
        ca, sa = math.cos(ang), math.sin(ang)
        # Smooth 7-point Bezier-like prong centerline from base -> gallery -> girdle -> bent claw tip
        r_vals = [
            base_r,
            base_r + (girdle_ring_r - base_r) * 0.32,
            upper_r,
            girdle_ring_r * 1.02,
            girdle_ring_r * 1.01,
            r_stone + r_prong * 0.12,
            r_stone - r_prong * 0.28,
        ]
        z_vals = [
            0.0,
            girdle_z * 0.34,
            upper_z,
            girdle_z * 0.94,
            girdle_z + 0.30,
            tip_z * 0.96,
            tip_z,
        ]
        rad_vals = [
            r_prong * 1.05,
            r_prong * 1.00,
            r_prong * 0.98,
            r_prong * 0.96,
            r_prong * 0.92,
            r_prong * 0.82,
            r_prong * 0.65,
        ]
        cl = np.array([[rv * ca, rv * sa, zv] for rv, zv in zip(r_vals, z_vals)])
        parts.append(build_swept_wire(cl, np.array(rad_vals), radial_segments=14, closed_loop=False, cap_spheres=True))

    head = union_all(parts)

    # 4. Boolean stone seat cutter: cuts clean setting notches in inner prong walls for the girdle
    if cut_stone_seats:
        seat_cutter = build_gemstone(GemstoneCut.ROUND_BRILLIANT, stone_diameter_mm * 0.985)
        seat_cutter = seat_cutter.translate((0.0, 0.0, girdle_z))
        head = head - seat_cutter

    return head, girdle_z


def build_bezel_head(
    stone_diameter_mm: float,
    wall_thickness_mm: float = 0.85,
    gallery_height_mm: float = 3.8,
    cut: GemstoneCut = GemstoneCut.ROUND_BRILLIANT,
    length_ratio: float = 1.0,
) -> Tuple[m3d.Manifold, float]:
    """Build a solid castable bezel setting with inner stone seat ledge and light-entry opening."""
    r_stone = stone_diameter_mm / 2.0
    girdle_z = gallery_height_mm * 0.72
    bezel_top = girdle_z + max(0.45, stone_diameter_mm * 0.08)

    outer = m3d.Manifold.cylinder(
        bezel_top,
        radius_low=r_stone * 0.78 + wall_thickness_mm,
        radius_high=r_stone + wall_thickness_mm,
        circular_segments=48,
    )
    if length_ratio != 1.0:
        outer = outer.scale((1.0, length_ratio, 1.0))

    # Inner bore for light entry & pavilion clearance
    bore = m3d.Manifold.cylinder(
        bezel_top + 1.0,
        radius_low=r_stone * 0.62,
        radius_high=r_stone * 0.76,
        circular_segments=48,
    ).translate((0.0, 0.0, -0.5))
    if length_ratio != 1.0:
        bore = bore.scale((1.0, length_ratio, 1.0))

    # Seat cutter matching stone profile
    seat = build_gemstone(cut, stone_diameter_mm * 1.01, length_ratio=length_ratio).translate((0.0, 0.0, girdle_z))
    # Upper opening slightly smaller than stone girdle to represent bezel lip before/after setting
    top_cut = m3d.Manifold.cylinder(
        bezel_top,
        radius_low=r_stone * 0.93,
        radius_high=r_stone * 0.95,
        circular_segments=48,
    ).translate((0.0, 0.0, girdle_z))
    if length_ratio != 1.0:
        top_cut = top_cut.scale((1.0, length_ratio, 1.0))

    bezel = outer - bore - seat - top_cut
    return bezel, girdle_z


# ---------------------------------------------------------------------------
# Micro-Detail Real 3D Geometry: Engraving, Milgrain, Filigree
# ---------------------------------------------------------------------------

# Minimalist 5x7 stroke-vector font for real 3D Boolean geometric engraving
_STROKE_FONT: Dict[str, List[Tuple[Tuple[float, float], Tuple[float, float]]]] = {
    "A": [((0, 0), (0.5, 1)), ((0.5, 1), (1, 0)), ((0.2, 0.4), (0.8, 0.4))],
    "B": [((0, 0), (0, 1)), ((0, 1), (0.7, 1)), ((0.7, 1), (0.9, 0.75)), ((0.9, 0.75), (0.7, 0.5)), ((0, 0.5), (0.75, 0.5)), ((0.75, 0.5), (0.95, 0.25)), ((0.95, 0.25), (0.7, 0)), ((0.7, 0), (0, 0))],
    "C": [((1, 0.85), (0.5, 1)), ((0.5, 1), (0, 0.5)), ((0, 0.5), (0.5, 0)), ((0.5, 0), (1, 0.15))],
    "D": [((0, 0), (0, 1)), ((0, 1), (0.65, 0.95)), ((0.65, 0.95), (1, 0.5)), ((1, 0.5), (0.65, 0.05)), ((0.65, 0.05), (0, 0))],
    "E": [((1, 1), (0, 1)), ((0, 1), (0, 0)), ((0, 0), (1, 0)), ((0, 0.5), (0.8, 0.5))],
    "F": [((1, 1), (0, 1)), ((0, 1), (0, 0)), ((0, 0.5), (0.8, 0.5))],
    "G": [((1, 0.85), (0.5, 1)), ((0.5, 1), (0, 0.5)), ((0, 0.5), (0.5, 0)), ((0.5, 0), (1, 0.2)), ((1, 0.2), (1, 0.5)), ((1, 0.5), (0.55, 0.5))],
    "H": [((0, 0), (0, 1)), ((1, 0), (1, 1)), ((0, 0.5), (1, 0.5))],
    "I": [((0.2, 1), (0.8, 1)), ((0.5, 1), (0.5, 0)), ((0.2, 0), (0.8, 0))],
    "J": [((0.2, 1), (1, 1)), ((0.75, 1), (0.75, 0.2)), ((0.75, 0.2), (0.4, 0)), ((0.4, 0), (0, 0.25))],
    "K": [((0, 0), (0, 1)), ((1, 1), (0, 0.45)), ((0.2, 0.55), (1, 0))],
    "L": [((0, 1), (0, 0)), ((0, 0), (1, 0))],
    "M": [((0, 0), (0, 1)), ((0, 1), (0.5, 0.45)), ((0.5, 0.45), (1, 1)), ((1, 1), (1, 0))],
    "N": [((0, 0), (0, 1)), ((0, 1), (1, 0)), ((1, 0), (1, 1))],
    "O": [((0.5, 1), (1, 0.5)), ((1, 0.5), (0.5, 0)), ((0.5, 0), (0, 0.5)), ((0, 0.5), (0.5, 1))],
    "P": [((0, 0), (0, 1)), ((0, 1), (0.75, 1)), ((0.75, 1), (1, 0.75)), ((1, 0.75), (0.75, 0.5)), ((0.75, 0.5), (0, 0.5))],
    "R": [((0, 0), (0, 1)), ((0, 1), (0.75, 1)), ((0.75, 1), (1, 0.75)), ((1, 0.75), (0.75, 0.5)), ((0.75, 0.5), (0, 0.5)), ((0.45, 0.5), (1, 0))],
    "S": [((1, 0.85), (0.5, 1)), ((0.5, 1), (0, 0.75)), ((0, 0.75), (1, 0.25)), ((1, 0.25), (0.5, 0)), ((0.5, 0), (0, 0.15))],
    "T": [((0, 1), (1, 1)), ((0.5, 1), (0.5, 0))],
    "U": [((0, 1), (0, 0.2)), ((0, 0.2), (0.5, 0)), ((0.5, 0), (1, 0.2)), ((1, 0.2), (1, 1))],
    "V": [((0, 1), (0.5, 0)), ((0.5, 0), (1, 1))],
    "W": [((0, 1), (0.25, 0)), ((0.25, 0), (0.5, 0.55)), ((0.5, 0.55), (0.75, 0)), ((0.75, 0), (1, 1))],
    "X": [((0, 1), (1, 0)), ((0, 0), (1, 1))],
    "Y": [((0, 1), (0.5, 0.5)), ((1, 1), (0.5, 0.5)), ((0.5, 0.5), (0.5, 0))],
    "Z": [((0, 1), (1, 1)), ((1, 1), (0, 0)), ((0, 0), (1, 0))],
    "0": [((0.5, 1), (1, 0.5)), ((1, 0.5), (0.5, 0)), ((0.5, 0), (0, 0.5)), ((0, 0.5), (0.5, 1))],
    "1": [((0.5, 1), (0.5, 0))],
    "2": [((0, 0.8), (0.5, 1)), ((0.5, 1), (1, 0.75)), ((1, 0.75), (0, 0)), ((0, 0), (1, 0))],
    "4": [((0.8, 0), (0.8, 1)), ((0.8, 1), (0, 0.35)), ((0, 0.35), (1, 0.35))],
    "7": [((0, 1), (1, 1)), ((1, 1), (0.3, 0))],
    "8": [((0.5, 1), (0.9, 0.75)), ((0.9, 0.75), (0.1, 0.25)), ((0.1, 0.25), (0.5, 0)), ((0.5, 0), (0.9, 0.25)), ((0.9, 0.25), (0.1, 0.75)), ((0.1, 0.75), (0.5, 1))],
    "-": [((0.15, 0.5), (0.85, 0.5))],
    " ": [],
}


def build_engraving_cutter_ring(
    text: str,
    radius_mm: float,
    char_height_mm: float = 1.6,
    stroke_radius_mm: float = 0.22,
    depth_mm: float = 0.35,
    is_outer: bool = True,
) -> m3d.Manifold:
    """Build real 3D stroke geometry wrapped onto a cylindrical ring surface for Boolean engraving."""
    clean = (text or "JF").upper()
    char_w = char_height_mm * 0.65
    spacing = char_height_mm * 0.92
    total_arc = len(clean) * spacing
    start_angle = math.pi / 2.0 - (total_arc / (2.0 * radius_mm))

    strokes: List[m3d.Manifold] = []
    r_target = radius_mm - depth_mm * 0.45 if is_outer else radius_mm + depth_mm * 0.45

    for idx, ch in enumerate(clean):
        segs = _STROKE_FONT.get(ch, [])
        ch_start = start_angle + idx * (spacing / radius_mm)
        for (x0, y0), (x1, y1) in segs:
            pts = []
            for s in np.linspace(0.0, 1.0, 6):
                ux = x0 * (1.0 - s) + x1 * s
                uy = y0 * (1.0 - s) + y1 * s
                ang = ch_start + (ux * char_w) / radius_mm
                z = (uy - 0.5) * char_height_mm
                pts.append([r_target * math.cos(ang), r_target * math.sin(ang), z])
            strokes.append(
                build_swept_wire(
                    np.asarray(pts),
                    max(stroke_radius_mm, depth_mm * 0.65),
                    radial_segments=8,
                    closed_loop=False,
                    cap_spheres=True,
                )
            )
    return union_all(strokes)


def build_engraving_cutter_planar(
    text: str,
    char_height_mm: float = 4.2,
    stroke_radius_mm: float = 0.32,
    depth_mm: float = 0.40,
) -> m3d.Manifold:
    """Build planar 3D stroke geometry in XY (centered at origin, Z=0) for signet/pendant engraving."""
    clean = (text or "JF").upper()
    char_w = char_height_mm * 0.62
    spacing = char_height_mm * 0.85
    total_w = max(char_w, (len(clean) - 1) * spacing + char_w)
    x_origin = -total_w / 2.0
    strokes: List[m3d.Manifold] = []
    for idx, ch in enumerate(clean):
        segs = _STROKE_FONT.get(ch, [])
        cx = x_origin + idx * spacing
        for (x0, y0), (x1, y1) in segs:
            p0 = np.array([cx + x0 * char_w, (y0 - 0.5) * char_height_mm, 0.0])
            p1 = np.array([cx + x1 * char_w, (y1 - 0.5) * char_height_mm, 0.0])
            strokes.append(
                build_swept_wire(
                    np.vstack([p0, p1]),
                    max(stroke_radius_mm, depth_mm * 0.75),
                    radial_segments=10,
                    closed_loop=False,
                    cap_spheres=True,
                )
            )
    return union_all(strokes)


def build_milgrain_ring(
    radius_mm: float,
    z_offset_mm: float,
    bead_diameter_mm: float = 0.42,
    arc_start_rad: float = 0.0,
    arc_end_rad: float = 2.0 * math.pi,
) -> m3d.Manifold:
    """Create actual physical 3D milgrain beading along a ring edge."""
    bead_r = bead_diameter_mm / 2.0
    arc_len = abs(arc_end_rad - arc_start_rad) * radius_mm
    count = max(8, int(round(arc_len / (bead_diameter_mm * 1.08))))
    bead = m3d.Manifold.sphere(bead_r, 10)
    beads = []
    for i in range(count):
        a = arc_start_rad + (arc_end_rad - arc_start_rad) * (i / count)
        beads.append(bead.translate((radius_mm * math.cos(a), radius_mm * math.sin(a), z_offset_mm)))
    return union_all(beads)


def build_filigree_band(
    inner_diameter_mm: float,
    band_width_mm: float,
    band_thickness_mm: float,
    wire_diameter_mm: float = 0.55,
    scroll_waves: int = 14,
) -> m3d.Manifold:
    """Create a real open-work 3D filigree ring with dual structural rails and intertwined sinusoidal wires."""
    r_in = inner_diameter_mm / 2.0
    r_mid = r_in + band_thickness_mm * 0.5
    wire_r = max(0.24, wire_diameter_mm / 2.0)
    rail_r = max(0.45, band_thickness_mm * 0.36)
    z_rail = band_width_mm / 2.0 - rail_r

    parts: List[m3d.Manifold] = []
    # Dual outer structural rails
    thetas_rail = np.linspace(0.0, 2.0 * math.pi, 84, endpoint=False)
    for sign in (-1.0, 1.0):
        rail_pts = np.column_stack([
            r_mid * np.cos(thetas_rail),
            r_mid * np.sin(thetas_rail),
            np.full_like(thetas_rail, sign * z_rail),
        ])
        parts.append(build_swept_wire(rail_pts, rail_r, radial_segments=12, closed_loop=True))

    # Two phase-opposed intertwined 3D filigree scroll wires spanning between rails
    thetas_wave = np.linspace(0.0, 2.0 * math.pi, scroll_waves * 12, endpoint=False)
    amp_z = max(0.5, z_rail * 0.92)
    for phase in (0.0, math.pi):
        z_w = amp_z * np.sin(scroll_waves * thetas_wave + phase)
        r_w = r_mid + 0.12 * np.cos(2.0 * scroll_waves * thetas_wave + phase)
        wave_pts = np.column_stack([r_w * np.cos(thetas_wave), r_w * np.sin(thetas_wave), z_w])
        parts.append(build_swept_wire(wave_pts, wire_r, radial_segments=10, closed_loop=True))

    # Micro-beads at scroll nodes
    bead = m3d.Manifold.sphere(wire_r * 1.15, 10)
    for k in range(scroll_waves * 2):
        a = k * math.pi / scroll_waves
        parts.append(bead.translate((r_mid * math.cos(a), r_mid * math.sin(a), 0.0)))

    return union_all(parts)


# ---------------------------------------------------------------------------
# Non-Ring Jewelry Primitives: Chain Links, Clasps, Bails, Hoops, Studs
# ---------------------------------------------------------------------------

def build_stadium_link(
    length_mm: float,
    width_mm: float,
    wire_diameter_mm: float,
    segments: int = 36,
) -> m3d.Manifold:
    """Build a closed oval/stadium chain link in the XY plane centered at origin."""
    wr = wire_diameter_mm / 2.0
    rx = max(wr * 1.4, (length_mm - wire_diameter_mm) / 2.0)
    ry = max(wr * 1.3, (width_mm - wire_diameter_mm) / 2.0)
    straight = max(0.0, rx - ry)
    pts: List[List[float]] = []
    half = segments // 2
    for i in range(half):
        a = -math.pi / 2.0 + math.pi * (i / half)
        pts.append([straight + ry * math.cos(a), ry * math.sin(a), 0.0])
    for i in range(half):
        a = math.pi / 2.0 + math.pi * (i / half)
        pts.append([-straight + ry * math.cos(a), ry * math.sin(a), 0.0])
    return build_swept_wire(np.asarray(pts), wr, radial_segments=12, closed_loop=True)


def build_pendant_bail(
    inner_diameter_mm: float = 3.8,
    thickness_mm: float = 1.1,
    width_mm: float = 2.2,
) -> m3d.Manifold:
    """Build a tapered teardrop pendant bail oriented in YZ plane (chain passes along X)."""
    n = 36
    rx = inner_diameter_mm * 0.55 + thickness_mm * 0.5
    ry = inner_diameter_mm * 0.80 + thickness_mm * 0.5
    pts = []
    radii = []
    for i in range(n):
        a = 2.0 * math.pi * i / n
        # Tapered teardrop (narrow at bottom, wider at top)
        taper = 0.72 + 0.28 * (0.5 * (1.0 + math.sin(a)))
        y = ry * math.sin(a)
        z = rx * math.cos(a) * taper
        pts.append([0.0, y, z])
        radii.append(max(0.42, (thickness_mm * 0.5) * (0.85 + 0.35 * max(0.0, math.sin(a)))))
    return build_swept_wire(np.asarray(pts), np.asarray(radii), radial_segments=14, closed_loop=True).scale((width_mm / max(thickness_mm, 0.8), 1.0, 1.0))


def build_lobster_clasp(length_mm: float = 10.5) -> m3d.Manifold:
    """Build an articulated-style jewelry lobster clasp body + trigger lever + attachment loop."""
    s = length_mm / 10.5
    # C-shaped clasp body
    angles = np.linspace(math.radians(-30), math.radians(295), 28)
    pts = []
    radii = []
    for idx, a in enumerate(angles):
        t = idx / (len(angles) - 1)
        rx = 2.2 * s * (0.7 + 0.5 * math.sin(t * math.pi))
        ry = 3.8 * s
        pts.append([rx * math.cos(a), ry * math.sin(a), 0.0])
        radii.append((0.75 + 0.35 * math.sin(t * math.pi)) * s)
    body = build_swept_wire(np.asarray(pts), np.asarray(radii), radial_segments=12, closed_loop=False, cap_spheres=True)
    # Trigger thumb tab
    trigger = build_swept_wire(
        np.array([[1.8 * s, -0.8 * s, 0.0], [3.6 * s, -1.6 * s, 0.0]]),
        0.55 * s,
        radial_segments=10,
        cap_spheres=True,
    )
    # Tail jump ring loop
    tail = build_stadium_link(3.4 * s, 3.0 * s, 0.85 * s).translate((0.0, -4.6 * s, 0.0))
    return union_all([body, trigger, tail])


# ---------------------------------------------------------------------------
# Marquise / Navette Domed Openwork Filigree Cocktail Ring Primitives
# ---------------------------------------------------------------------------

def build_marquise_filigree_dome_parts(
    inner_diameter_mm: float = 17.32,
    band_thickness_mm: float = 1.38,
    navette_length_mm: float = 31.6,
    navette_width_mm: float = 16.6,
    dome_height_mm: float = 4.0,
) -> Tuple[m3d.Manifold, m3d.Manifold, m3d.Manifold]:
    """Build a three-subassembly museum-grade Domed Marquise Openwork Filigree Ring.

    Returns (shank_and_wings, openwork_filigree_dome, central_rosette_and_plaques):
      - Anatomically curved saddle-dome hugging the finger cylinder (+Y crown, +-Z finger axis)
      - Continuous pointed marquise perimeter frame + scalloped outer beads
      - Diagonal crisscrossing bright-cut lattice ribs + pierced 3D circular filigree ringlets
      - Raised central circular concave medallion + 8 sculpted floral petals + granulation beads
      - North & South pointed almond leaf tip plaques with real 3D carved V-vein flutes
      - East & West flared diamond-cut wing shoulder plates seamlessly bridging to the slim band
    """
    r_in = inner_diameter_mm / 2.0
    L = navette_length_mm / 2.0
    W = navette_width_mm / 2.0
    r_wrap = r_in + band_thickness_mm + 1.6

    def w_env(u: float) -> float:
        t = min(1.0, abs(u) / max(L, 1e-4))
        return W * max(0.0, 1.0 - (t ** 1.48))

    def surf_pt(u: float, v: float, h_off: float = 0.0) -> np.ndarray:
        t_u = min(0.999, abs(u) / L)
        t_v = min(0.999, abs(v) / (W * 1.08))
        dome = dome_height_mm * ((1.0 - t_u * t_u) ** 0.72) * ((1.0 - t_v * t_v) ** 0.62)
        rad = r_in + band_thickness_mm + 0.50 + dome + h_off
        phi = v / r_wrap
        return np.array([rad * math.sin(phi), rad * math.cos(phi), u], dtype=np.float64)

    def surf_frame(u: float, v: float) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        eps = 0.08
        p = surf_pt(u, v)
        pu = surf_pt(min(L - 0.01, u + eps), v) - surf_pt(max(-L + 0.01, u - eps), v)
        pv = surf_pt(u, v + eps) - surf_pt(u, v - eps)
        tu = pu / max(np.linalg.norm(pu), 1e-8)
        tv = pv / max(np.linalg.norm(pv), 1e-8)
        n = np.cross(tv, tu)
        n_len = np.linalg.norm(n)
        n = n / n_len if n_len > 1e-8 else np.array([0.0, 1.0, 0.0])
        if n[1] < 0:
            n = -n
        tv = np.cross(tu, n)
        tv = tv / max(np.linalg.norm(tv), 1e-8)
        return p, tu, tv, n

    def _orient_at(solid: m3d.Manifold, p: np.ndarray, tu: np.ndarray, tv: np.ndarray, n: np.ndarray) -> m3d.Manifold:
        # Local X->tv, Y->tu, Z->n
        mat = np.array([
            [tv[0], tu[0], n[0], p[0]],
            [tv[1], tu[1], n[1], p[1]],
            [tv[2], tu[2], n[2], p[2]],
        ], dtype=np.float64)
        return solid.transform(mat)

    def _build_curved_ringlet(u: float, v: float, major_r: float = 0.86, tube_r: float = 0.32) -> m3d.Manifold:
        p, tu, tv, n = surf_frame(u, v)
        n_seg = 16
        angs = np.linspace(0.0, 2.0 * math.pi, n_seg, endpoint=False)
        pts = np.array([p + major_r * (math.cos(a) * tv + math.sin(a) * tu) for a in angs], dtype=np.float64)
        return build_swept_wire(pts, tube_r, radial_segments=8, closed_loop=True)

    # ------------------------------------------------------------------
    # 1. Slim Open-Crown Polished Gold Ring Shank + East/West Flared Wing Shoulders
    # ------------------------------------------------------------------
    # Open top arc (~78 deg) leaves the underside of the openwork filigree dome airy & see-through,
    # matching the authentic goldsmith construction in the photograph!
    shank = build_ring_shank(
        inner_diameter_mm=inner_diameter_mm,
        band_width_mm=2.6,
        band_thickness_mm=band_thickness_mm,
        profile=RingProfile.FLAT,
        top_opening_angle_deg=60.0,
    )

    wing_parts: List[m3d.Manifold] = [shank]
    # Build sculpted East (-X) and West (+X) flared butterfly-wing shoulder plates seamlessly
    # bridging the open shank ends into the lateral flanks of the marquise shield
    for side_sgn in (-1.0, 1.0):
        wing_hull_pts: List[np.ndarray] = []
        for u_val in np.linspace(-4.4, 4.4, 11):
            w_out = w_env(u_val)
            frac = max(0.0, 1.0 - abs(u_val) / 4.6)
            v_inner = side_sgn * max(w_out - 3.1 * frac - 0.3, 4.0)
            v_outer = side_sgn * (w_out + 0.45 * frac)
            for v_val in (v_inner, 0.5 * (v_inner + v_outer), v_outer):
                wing_hull_pts.append(surf_pt(u_val, v_val, -0.42))
                wing_hull_pts.append(surf_pt(u_val, v_val, 0.40))
        # Taper smoothly into the shank end cross-section at phi ≈ ±42°
        phi_join = side_sgn * math.radians(40.0)
        for z_s in (-1.3, 0.0, 1.3):
            for dr in (0.05, band_thickness_mm):
                r_j = r_in + dr
                wing_hull_pts.append(np.array([r_j * math.sin(phi_join), r_j * math.cos(phi_join), z_s], dtype=np.float64))
        wing_plate = m3d.Manifold.hull_points(np.asarray(wing_hull_pts, dtype=np.float32))

        # Carve crossed diagonal diamond-cut flutes into the outer face of the wing plate
        flute_cuts: List[m3d.Manifold] = []
        for d_sgn in (-1.0, 1.0):
            f_pts = []
            for t in np.linspace(-1.0, 1.0, 7):
                u_f = t * 2.9
                v_f = side_sgn * (W - 1.4 + d_sgn * t * 1.05)
                f_pts.append(surf_pt(u_f, v_f, 0.36))
            flute_cuts.append(build_swept_wire(np.asarray(f_pts), 0.24, radial_segments=8, cap_spheres=True))
        wing_plate = wing_plate - union_all(flute_cuts)
        wing_parts.append(wing_plate)

        # Fine milgrain beads along wing border
        for u_b in np.linspace(-3.8, 3.8, 11):
            v_b = side_sgn * (w_env(u_b) + 0.15)
            pb = surf_pt(u_b, v_b, 0.36)
            wing_parts.append(m3d.Manifold.sphere(0.30, 8).translate(tuple(pb)))

    shank_and_wings = union_all(wing_parts)
    # Clean inner bore trim so the finger opening stays razor-sharp & exact!
    bore = m3d.Manifold.cylinder(navette_length_mm * 1.5, r_in, r_in, circular_segments=84, center=True)
    shank_and_wings = shank_and_wings - bore

    # ------------------------------------------------------------------
    # 2. Pierced Openwork Filigree Dome: Rim + Diagonal Lattice + Circular Ringlets
    # ------------------------------------------------------------------
    dome_parts: List[m3d.Manifold] = []

    # 2a. Continuous pointed marquise perimeter rim wire
    n_side = 42
    u_fwd = np.linspace(-L + 0.15, L - 0.15, n_side)
    rim_pts: List[np.ndarray] = []
    for u_val in u_fwd:
        rim_pts.append(surf_pt(float(u_val), w_env(float(u_val)), 0.0))
    for u_val in u_fwd[::-1]:
        rim_pts.append(surf_pt(float(u_val), -w_env(float(u_val)), 0.0))
    dome_parts.append(build_swept_wire(np.asarray(rim_pts), 0.48, radial_segments=10, closed_loop=True))

    # Inner secondary framing wire slightly inset from rim
    rim_in_pts: List[np.ndarray] = []
    for u_val in np.linspace(-L + 1.4, L - 1.4, 34):
        w_in = max(0.35, w_env(float(u_val)) - 0.72)
        rim_in_pts.append(surf_pt(float(u_val), w_in, -0.05))
    for u_val in np.linspace(L - 1.4, -L + 1.4, 34):
        w_in = max(0.35, w_env(float(u_val)) - 0.72)
        rim_in_pts.append(surf_pt(float(u_val), -w_in, -0.05))
    dome_parts.append(build_swept_wire(np.asarray(rim_in_pts), 0.34, radial_segments=8, closed_loop=True))

    # 2b. Diagonal bright-cut crisscrossing lattice ribs across the curved dome
    diag_slope = 1.22
    for slope_sgn in (-1.0, 1.0):
        for c_off in np.arange(-18.0, 18.5, 4.2):
            rib_pts: List[np.ndarray] = []
            for u_val in np.linspace(-L + 0.6, L - 0.6, 48):
                v_val = (c_off - u_val) / (slope_sgn * diag_slope)
                if abs(v_val) <= w_env(float(u_val)) + 0.05:
                    rib_pts.append(surf_pt(float(u_val), float(v_val), 0.10))
            if len(rib_pts) >= 4:
                dome_parts.append(build_swept_wire(np.asarray(rib_pts), 0.36, radial_segments=8, cap_spheres=True))

    # 2c. Dozens of pierced 3D openwork circular filigree ringlets packed across all four dome quadrants
    # Diagonal grid spacing carefully chosen so adjacent ringlets kiss/fuse tangentially while leaving crisp circular daylight holes!
    du = 2.05
    dv = 1.92
    for iu in range(-7, 8):
        for iv in range(-4, 5):
            u_c = iu * du + (0.5 * du if (iv % 2) != 0 else 0.0)
            v_c = iv * dv
            # Skip outside pointed navette envelope
            w_lim = w_env(u_c) - 0.95
            if abs(u_c) > L - 4.3 or abs(v_c) > w_lim:
                continue
            # Skip central floral rosette sanctuary
            if math.hypot(u_c * 0.92, v_c) < 3.75:
                continue
            # Skip lateral wing solid zones
            if abs(u_c) < 3.2 and abs(v_c) > W - 2.4:
                continue
            dome_parts.append(_build_curved_ringlet(u_c, v_c, major_r=0.86, tube_r=0.33))

    # Structural longitudinal spine + transverse ribs under the openwork mesh for rock-solid castability
    spine_pts = [surf_pt(float(u_val), 0.0, -0.10) for u_val in np.linspace(-L + 0.5, L - 0.5, 36)]
    dome_parts.append(build_swept_wire(np.asarray(spine_pts), 0.38, radial_segments=8, cap_spheres=True))

    openwork_dome = union_all(dome_parts) - bore

    # ------------------------------------------------------------------
    # 3. Central Floral Rosette Medallion + North & South Almond Leaf Tip Plaques
    # ------------------------------------------------------------------
    ornament_parts: List[m3d.Manifold] = []

    # 3a. Central raised circular medallion cup at apex (u=0, v=0)
    p0, tu0, tv0, n0 = surf_frame(0.0, 0.0)
    cup_outer = m3d.Manifold.cylinder(1.15, 1.55, 1.48, circular_segments=28).translate((0.0, 0.0, -0.30))
    cup_dish = m3d.Manifold.sphere(1.22, 20).scale((1.0, 1.0, 0.55)).translate((0.0, 0.0, 0.98))
    center_cup = _orient_at(cup_outer - cup_dish, p0, tu0, tv0, n0)
    ornament_parts.append(center_cup)

    # Outer scalloped halo wire framing the central floral rosette
    rosette_r_pts = []
    for i in range(36):
        a = 2.0 * math.pi * i / 36
        rosette_r_pts.append(surf_pt(3.75 * math.sin(a), 3.45 * math.cos(a), 0.14))
    ornament_parts.append(build_swept_wire(np.asarray(rosette_r_pts), 0.36, radial_segments=8, closed_loop=True))

    # 8 sculpted 3D teardrop floral petals radiating around the central gold cup + granulation beads
    for k in range(8):
        ang = 2.0 * math.pi * k / 8.0
        # Petal arched wire loop + solid raised lobe
        petal_pts = []
        for s in np.linspace(0.0, 1.0, 13):
            th_p = (s - 0.5) * 2.0 * math.pi
            r_loc = 1.65 + 1.85 * (0.5 * (1.0 + math.cos(th_p)))
            a_loc = ang + 0.24 * math.sin(th_p)
            petal_pts.append(surf_pt(r_loc * math.sin(a_loc), r_loc * math.cos(a_loc) * 0.94, 0.26))
        ornament_parts.append(build_swept_wire(np.asarray(petal_pts), 0.34, radial_segments=8, closed_loop=True))
        # Tiny spherical gold granulation bead nestled between petals
        a_mid = ang + math.pi / 8.0
        p_bead = surf_pt(2.55 * math.sin(a_mid), 2.40 * math.cos(a_mid), 0.38)
        ornament_parts.append(m3d.Manifold.sphere(0.36, 10).translate(tuple(p_bead)))

    # 3b. North (+Z) and South (-Z) Pointed Almond Leaf Tip Plaques with 3D Carved Leaf Veins
    for tip_sgn in (-1.0, 1.0):
        u_start = tip_sgn * (L - 5.2)
        u_end = tip_sgn * (L - 0.25)
        plaque_pts: List[np.ndarray] = []
        for t in np.linspace(0.0, 1.0, 12):
            u_val = u_start + t * (u_end - u_start)
            w_p = max(0.25, w_env(u_val) * 0.88)
            for v_f in (-1.0, -0.5, 0.0, 0.5, 1.0):
                v_val = v_f * w_p
                crown_bump = 0.42 * (1.0 - v_f * v_f) * math.sin(t * math.pi)
                plaque_pts.append(surf_pt(u_val, v_val, -0.38))
                plaque_pts.append(surf_pt(u_val, v_val, 0.28 + crown_bump))
        plaque = m3d.Manifold.hull_points(np.asarray(plaque_pts, dtype=np.float32))

        # Carve radiating diamond-cut leaf veins into each almond tip plaque
        vein_cuts: List[m3d.Manifold] = []
        # Central leaf midrib groove
        mid_pts = [surf_pt(u_start + t * (u_end - u_start), 0.0, 0.55) for t in np.linspace(0.18, 0.85, 6)]
        vein_cuts.append(build_swept_wire(np.asarray(mid_pts), 0.22, radial_segments=8, cap_spheres=True))
        # Angled chevron leaf veins on left and right
        for side_v in (-1.0, 1.0):
            for frac_t in (0.30, 0.52):
                u0 = u_start + frac_t * (u_end - u_start)
                u1 = u_start + (frac_t + 0.22) * (u_end - u_start)
                w1 = w_env(u1) * 0.65
                v_pts = [surf_pt(u0, 0.0, 0.55), surf_pt(u1, side_v * w1, 0.45)]
                vein_cuts.append(build_swept_wire(np.asarray(v_pts), 0.20, radial_segments=8, cap_spheres=True))
        plaque = plaque - union_all(vein_cuts)
        ornament_parts.append(plaque)

    rosette_and_plaques = union_all(ornament_parts) - bore
    return shank_and_wings, openwork_dome, rosette_and_plaques

