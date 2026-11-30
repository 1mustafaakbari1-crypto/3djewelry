"""Parametric Jewelry Assembly Builders across All Product Categories (A-Q).

Preserves an explicit component assembly hierarchy (`ComponentSpec` + per-component
`trimesh.Trimesh`) so downstream inspection, physics, sizing, and multi-material
rendering operate on real, distinguishable sub-parts.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

import manifold3d as m3d
import numpy as np
import trimesh

from ..materials import get_gemstone, get_metal
from ..models import (
    ComponentSpec,
    GemstoneCut,
    JewelryCategory,
    JewelryDesignSpec,
    ProvenanceTag,
    RingProfile,
)
from ..sizing.ring_sizing import RingSizeMetrics, resolve_ring_size
from .gemstones import generate_gemstone
from .kernel import (
    batch_union,
    make_cylinder_between,
    make_profile_2d,
    manifold_to_trimesh,
    sweep_closed_loop,
    sweep_closed_tube,
    sweep_open_tube,
    trimesh_to_manifold,
)
from .micro_detail import (
    build_engraving_cutters_ring,
    build_filigree_scroll_wires,
    build_milgrain_ring_beads,
)


@dataclass
class BuiltPart:
    spec: ComponentSpec
    manifold: m3d.Manifold
    mesh: trimesh.Trimesh


@dataclass
class BuiltAssembly:
    design: JewelryDesignSpec
    ring_size: Optional[RingSizeMetrics]
    parts: List[BuiltPart]
    combined_metal_mesh: Optional[trimesh.Trimesh]
    combined_all_mesh: trimesh.Trimesh
    notes: List[str]


def _rot_x_matrix(angle_rad: float) -> np.ndarray:
    c, s = math.cos(angle_rad), math.sin(angle_rad)
    m = np.eye(4)
    m[1, 1], m[1, 2] = c, -s
    m[2, 1], m[2, 2] = s, c
    return m


def _rot_y_matrix(angle_rad: float) -> np.ndarray:
    c, s = math.cos(angle_rad), math.sin(angle_rad)
    m = np.eye(4)
    m[0, 0], m[0, 2] = c, s
    m[2, 0], m[2, 2] = -s, c
    return m


def _rot_z_matrix(angle_rad: float) -> np.ndarray:
    c, s = math.cos(angle_rad), math.sin(angle_rad)
    m = np.eye(4)
    m[0, 0], m[0, 1] = c, -s
    m[1, 0], m[1, 1] = s, c
    return m


def _orient_z_to_dir(mf: m3d.Manifold, target_dir: Sequence[float], pos: Sequence[float]) -> m3d.Manifold:
    d = np.asarray(target_dir, dtype=np.float64)
    d /= np.linalg.norm(d)
    z = np.array([0.0, 0.0, 1.0])
    dot = float(np.clip(np.dot(z, d), -1.0, 1.0))
    if dot < -0.999999:
        R = np.diag([1.0, -1.0, -1.0])
    elif dot > 0.999999:
        R = np.eye(3)
    else:
        axis = np.cross(z, d)
        axis /= np.linalg.norm(axis)
        ang = math.acos(dot)
        K = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
        R = np.eye(3) + math.sin(ang) * K + (1.0 - math.cos(ang)) * (K @ K)
    mat = np.zeros((3, 4))
    mat[:3, :3] = R
    mat[:3, 3] = np.asarray(pos, dtype=np.float64)
    return mf.transform(mat)


def _build_ring_shank(
    inner_r: float,
    width_mm: float,
    thickness_mm: float,
    profile: str,
    taper_ratio: float = 1.0,
    cathedral: bool = False,
    split_shank: bool = False,
    head_clearance_ang: float = 0.0,
    n_seg: int = 80,
) -> m3d.Manifold:
    """Build parametric ring shank in XY plane centered at (0,0,0), top at +Y (angle=pi/2)."""
    angles = np.linspace(0.0, 2.0 * math.pi, n_seg, endpoint=False)
    centers = np.zeros((n_seg, 3))
    normals = np.zeros((n_seg, 3))
    binormals = np.zeros((n_seg, 3))
    profiles = []

    for i, ang in enumerate(angles):
        # Angular distance from top (+Y, pi/2)
        d_top = abs((ang - math.pi / 2.0 + math.pi) % (2.0 * math.pi) - math.pi)
        # Smooth taper factor: 1.0 at bottom (-Y), taper_ratio near shoulders (+Y)
        shoulder_weight = 0.5 * (1.0 + math.cos(d_top))  # 1 at top, 0 at bottom
        w_local = width_mm * (1.0 - (1.0 - taper_ratio) * (shoulder_weight ** 1.5))

        # Cathedral subtle lift near shoulders (between 12 deg and 45 deg from top)
        r_lift = 0.0
        if cathedral:
            if d_top < 0.95:
                r_lift = 0.85 * thickness_mm * (math.cos(d_top * math.pi / (2.0 * 0.95)) ** 1.4)

        r_in = inner_r + r_lift
        centers[i] = [r_in * math.cos(ang), r_in * math.sin(ang), 0.0]
        normals[i] = [math.cos(ang), math.sin(ang), 0.0]
        binormals[i] = [0.0, 0.0, 1.0]
        profiles.append(make_profile_2d(profile, thickness_mm, w_local, n_pts=24))

    shank = sweep_closed_loop(centers, normals, binormals, profiles)

    if split_shank:
        # Carve symmetric split-shank openings in the upper shoulder arcs (+Y left/right)
        r_mid = inner_r + thickness_mm * 0.5
        cut_parts = []
        for sign in (-1.0, 1.0):
            pts = []
            for k in range(18):
                ang = math.pi / 2.0 + sign * (0.18 + (k / 17.0) * 0.58)
                pts.append([r_mid * math.cos(ang), r_mid * math.sin(ang), 0.0])
            cut_parts.append(sweep_open_tube(np.asarray(pts), [max(0.35, width_mm * 0.16)] * len(pts), segments=10, cap_ends=True))
        shank = shank - batch_union(cut_parts)

    # Note: sweep_closed_loop already maintains r >= inner_r on every profile point;
    # subtracting a coplanar cylinder at exact inner_r creates grazing float32 pinch edges.
    return shank


def _build_prong_head(
    stone_diameter_mm: float,
    stone_cut: str,
    aspect_ratio: float,
    prong_count: int,
    prong_diameter_mm: float,
    gallery_height_mm: float,
    base_y_mm: float,
) -> Tuple[m3d.Manifold, m3d.Manifold, Dict[str, float], float]:
    """Build a realistic gallery collet + tapered curved prongs + faceted gemstone at +Y.

    Returns (head_metal_manifold, gem_manifold, gem_dims, girdle_y_mm).
    """
    gem_local, gem_dims = generate_gemstone(stone_cut, stone_diameter_mm, aspect_ratio)
    girdle_y = base_y_mm + gallery_height_mm
    gem_world = _orient_z_to_dir(gem_local, [0.0, 1.0, 0.0], [0.0, girdle_y, 0.0])

    # Under-bezel gallery ring + tapered peg base
    r_stone = stone_diameter_mm / 2.0
    r_seat = max(0.9, r_stone * 0.72)
    seat_h = max(0.8, gallery_height_mm * 0.36)
    collet_pts = [
        (max(0.7, r_seat * 0.55), 0.0),
        (r_seat, seat_h),
        (r_seat, seat_h + 0.55),
        (max(0.5, r_seat - 0.55), seat_h + 0.55),
        (max(0.45, r_seat * 0.55 - 0.5), 0.0),
    ]
    collet = m3d.CrossSection([collet_pts]).revolve(36)
    collet = _orient_z_to_dir(collet, [0.0, 1.0, 0.0], [0.0, base_y_mm + gallery_height_mm - seat_h - 0.6, 0.0])

    # Lower peg / gallery stem connecting collet to shank
    stem_bottom = base_y_mm - 0.45
    stem_top = base_y_mm + gallery_height_mm - seat_h
    stem = make_cylinder_between([0.0, stem_bottom, 0.0], [0.0, stem_top, 0.0], r_seat * 0.48, r_seat * 0.62, 24)

    # Subtract stone seat (slightly scaled gem pavilion) from collet so stone seats cleanly
    seat_cutter = _orient_z_to_dir(gem_local.scale((1.015, 1.015, 1.015)), [0.0, 1.0, 0.0], [0.0, girdle_y, 0.0])
    head_metal = (collet + stem) - seat_cutter

    # Prongs around stone perimeter
    n_prongs = max(4, prong_count) if prong_count > 0 else 4
    r_prong = prong_diameter_mm / 2.0
    crown_h = gem_dims["crown_height_mm"]
    girdle_h = gem_dims["girdle_height_mm"]

    prongs: List[m3d.Manifold] = []
    for k in range(n_prongs):
        if n_prongs == 4:
            ang = math.pi / 4.0 + k * (math.pi / 2.0)
        else:
            ang = k * (2.0 * math.pi / n_prongs)
        rx_scale = 1.0
        rz_scale = aspect_ratio if stone_cut in ("oval", "emerald", "pear", "baguette") else 1.0
        # Radial direction in XZ plane around +Y head axis
        dx = math.cos(ang) * rx_scale
        dz = math.sin(ang) * rz_scale
        norm_xz = math.hypot(dx, dz)
        ux, uz = dx / norm_xz, dz / norm_xz
        r_girdle_local = r_stone * norm_xz

        p0 = [ux * (r_seat * 0.68), stem_bottom + 0.35, uz * (r_seat * 0.68)]
        p1 = [ux * (r_girdle_local + r_prong * 0.48), girdle_y - 0.35, uz * (r_girdle_local + r_prong * 0.48)]
        p2 = [ux * (r_girdle_local + r_prong * 0.42), girdle_y + girdle_h + 0.12, uz * (r_girdle_local + r_prong * 0.42)]
        p3 = [ux * (r_girdle_local - r_prong * 0.28), girdle_y + girdle_h + crown_h * 0.58, uz * (r_girdle_local - r_prong * 0.28)]

        pts = np.asarray([p0, p1, p2, p3], dtype=np.float64)
        radii = [r_prong * 1.05, r_prong, r_prong * 0.96, r_prong * 0.80]
        prongs.append(sweep_open_tube(pts, radii, segments=14, cap_ends=True))

    # Optional gallery rail ring uniting prongs at mid-height
    gallery_rail_r = r_stone * 0.88 + r_prong * 0.3
    rail_pts = []
    for i in range(36):
        a = 2.0 * math.pi * i / 36
        rail_pts.append([gallery_rail_r * math.cos(a), girdle_y - seat_h * 0.45, gallery_rail_r * math.sin(a)])
    rail = sweep_closed_tube(np.asarray(rail_pts), max(0.32, r_prong * 0.65), segments=10)

    head_metal = batch_union([head_metal, rail] + prongs) - seat_cutter
    return head_metal, gem_world, gem_dims, girdle_y


def _build_marquise_filigree_ring(
    inner_r: float,
    design: JewelryDesignSpec,
) -> Tuple[m3d.Manifold, m3d.Manifold, Dict[str, float]]:
    """Build a 22K-style pierced marquise (navette) filigree shield ring on a slender shank.

    Features true 3D physical geometry:
    - Slender comfort/flat gold shank matching target ISO 8653 inner diameter
    - Curved navette dome shield spanning along the finger axis (Z) and arching across the finger
    - Staggered pierced honeycomb circular perforations cut cleanly through the curved dome
    - Raised central circular medallion cup + 8 curved radial filigree petal ribs
    - Diamond-cut fluted pointed leaf end-caps + perimeter frame wire + shoulder wing bridges
    """
    shank_w = max(1.8, min(2.4, design.band_width_mm))
    shank_t = max(1.05, min(1.35, design.band_thickness_mm * 0.78))
    shank_mf = _build_ring_shank(inner_r, shank_w, shank_t, "flat", taper_ratio=1.0, n_seg=72)

    L_half = 13.0  # ~26.0 mm total marquise shield length
    W_half = 6.9   # ~13.8 mm waist arc width
    eps_w = 0.42   # non-zero tip half-width avoids degenerate zero-area faces
    t_shield = 0.82
    r_base = inner_r + shank_t * 0.28

    def half_width(u: float) -> float:
        return eps_w + (W_half - eps_w) * (max(0.0, 1.0 - u * u) ** 0.82)

    def shield_radii(u: float, v: float) -> Tuple[float, float, float, float]:
        hw = half_width(u)
        theta = math.pi / 2.0 - v * (hw / r_base)
        # Hug the finger curvature closely with a subtle central arch
        r_in = r_base + 0.72 * (1.0 - u * u) + 0.30 * (1.0 - v * v)
        r_out = r_in + t_shield
        z = u * L_half
        return theta, r_in, r_out, z

    nu, nv = 48, 24
    us = np.linspace(-1.0, 1.0, nu + 1)
    vs = np.linspace(-1.0, 1.0, nv + 1)

    # Vertex layout: [0 .. (nu+1)*(nv+1)-1] = inner surface, next block = outer surface
    n_grid = (nu + 1) * (nv + 1)
    verts = np.zeros((2 * n_grid, 3), dtype=np.float64)
    for i, u in enumerate(us):
        for j, v in enumerate(vs):
            theta, r_in, r_out, z = shield_radii(float(u), float(v))
            c, s = math.cos(theta), math.sin(theta)
            idx = i * (nv + 1) + j
            verts[idx] = [r_in * c, r_in * s, z]
            verts[n_grid + idx] = [r_out * c, r_out * s, z]

    faces: List[Tuple[int, int, int]] = []
    for i in range(nu):
        for j in range(nv):
            a = i * (nv + 1) + j
            b = (i + 1) * (nv + 1) + j
            c_idx = (i + 1) * (nv + 1) + (j + 1)
            d = i * (nv + 1) + (j + 1)
            faces.append((a, c_idx, b))
            faces.append((a, d, c_idx))
            oa, ob, oc, od = n_grid + a, n_grid + b, n_grid + c_idx, n_grid + d
            faces.append((oa, ob, oc))
            faces.append((oa, oc, od))

    # Stitch 4 side walls
    for j in range(nv):
        a, d = j, j + 1
        oa, od = n_grid + a, n_grid + d
        faces.append((a, oa, od))
        faces.append((a, od, d))
    base_i = nu * (nv + 1)
    for j in range(nv):
        a, d = base_i + j, base_i + j + 1
        oa, od = n_grid + a, n_grid + d
        faces.append((a, d, od))
        faces.append((a, od, oa))
    for i in range(nu):
        a, b = i * (nv + 1), (i + 1) * (nv + 1)
        oa, ob = n_grid + a, n_grid + b
        faces.append((a, b, ob))
        faces.append((a, ob, oa))
    for i in range(nu):
        a, b = i * (nv + 1) + nv, (i + 1) * (nv + 1) + nv
        oa, ob = n_grid + a, n_grid + b
        faces.append((a, ob, b))
        faces.append((a, oa, ob))

    tm_shell = trimesh.Trimesh(vertices=verts, faces=np.asarray(faces, dtype=np.int64), process=False)
    tm_shell.fix_normals()
    shield_mf = trimesh_to_manifold(tm_shell)

    # Cut airy staggered pierced honeycomb circular holes + open center filigree window
    hole_cutters: List[m3d.Manifold] = []
    dz = 1.40
    d_arc = 1.32
    r_hole = 0.56
    row_idx = 0
    z_val = -L_half * 0.66
    while z_val <= L_half * 0.66 + 1e-6:
        u = z_val / L_half
        hw = half_width(u)
        arc_offset = 0.5 * d_arc if (row_idx % 2 == 1) else 0.0
        arc_max = hw - 0.85
        arc_x = -arc_max + arc_offset
        while arc_x <= arc_max + 1e-6:
            dist_center = math.hypot(z_val, arc_x)
            # Leave diagonal chevron ribs solid for delicate multi-panel lace look
            on_diag_rib = abs(abs(arc_x) - 0.52 * abs(z_val) - 1.2) < 0.34
            if dist_center > 3.65 and abs(arc_x) <= hw - 0.82 and not on_diag_rib:
                v = arc_x / max(hw, 1e-3)
                theta, r_in, r_out, z = shield_radii(u, v)
                nx, ny = math.cos(theta), math.sin(theta)
                r_mid = 0.5 * (r_in + r_out)
                cyl = m3d.Manifold.cylinder(t_shield + 2.0, r_hole, r_hole, 12, center=True)
                hole_cutters.append(_orient_z_to_dir(cyl, [nx, ny, 0.0], [nx * r_mid, ny * r_mid, z]))
            arc_x += d_arc
        z_val += dz
        row_idx += 1

    # Open pierced ring window around central medallion cup (so petals bridge open space!)
    _, r_in0, r_out0, _ = shield_radii(0.0, 0.0)
    r_mid0 = 0.5 * (r_in0 + r_out0)
    rosette_outer_cut = _orient_z_to_dir(
        m3d.Manifold.cylinder(t_shield + 3.0, 3.45, 3.45, 28, center=True),
        [0.0, 1.0, 0.0], [0.0, r_mid0, 0.0],
    )
    rosette_inner_keep = _orient_z_to_dir(
        m3d.Manifold.cylinder(t_shield + 3.4, 1.35, 1.35, 24, center=True),
        [0.0, 1.0, 0.0], [0.0, r_mid0, 0.0],
    )
    rosette_annulus_cut = rosette_outer_cut - rosette_inner_keep

    # Diamond-cut V-flutes & leaf slits on pointed marquise end-caps
    flute_cutters: List[m3d.Manifold] = [rosette_annulus_cut]
    for sign_z in (-1.0, 1.0):
        for v_off in (-0.30, 0.0, 0.30):
            u_a = sign_z * 0.68
            u_b = sign_z * 0.94
            th_a, _, ro_a, z_a = shield_radii(u_a, v_off)
            th_b, _, ro_b, z_b = shield_radii(u_b, v_off * 0.22)
            p_a = [ro_a * math.cos(th_a), ro_a * math.sin(th_a), z_a]
            p_b = [ro_b * math.cos(th_b), ro_b * math.sin(th_b), z_b]
            flute_cutters.append(sweep_open_tube(np.asarray([p_a, p_b]), [0.24, 0.16], segments=8, cap_ends=True))

    shield_mf = shield_mf - batch_union(hole_cutters + flute_cutters)

    # Outer marquise perimeter frame + rosette surround ring + central bezel cup
    rim_pts: List[List[float]] = []
    n_rim = 30
    for u in np.linspace(-1.0, 1.0, n_rim):
        th, r_in, r_out, z = shield_radii(float(u), 0.98)
        rm = 0.5 * (r_in + r_out) + 0.06
        rim_pts.append([rm * math.cos(th), rm * math.sin(th), z])
    for u in np.linspace(1.0, -1.0, n_rim)[1:-1]:
        th, r_in, r_out, z = shield_radii(float(u), -0.98)
        rm = 0.5 * (r_in + r_out) + 0.06
        rim_pts.append([rm * math.cos(th), rm * math.sin(th), z])
    rim_wire = sweep_closed_tube(np.asarray(rim_pts), 0.38, segments=10)

    top_y = r_out0
    inner_ring_pts = []
    outer_ring_pts = []
    for k in range(28):
        ang = 2.0 * math.pi * k / 28.0
        inner_ring_pts.append([1.35 * math.cos(ang), top_y + 0.14, 1.35 * math.sin(ang)])
        uz = max(-0.9, min(0.9, (3.55 * math.sin(ang)) / L_half))
        hw_u = half_width(uz)
        vz = max(-0.9, min(0.9, (3.55 * math.cos(ang)) / max(hw_u, 1.0)))
        th_r, _, r_or, _ = shield_radii(uz, vz)
        outer_ring_pts.append([(r_or - 0.08) * math.cos(th_r), (r_or - 0.08) * math.sin(th_r), 3.55 * math.sin(ang)])

    center_ring = sweep_closed_tube(np.asarray(inner_ring_pts), 0.34, segments=10)
    rosette_frame = sweep_closed_tube(np.asarray(outer_ring_pts), 0.36, segments=10)
    center_cup = m3d.Manifold.cylinder(0.42, 1.18, 0.92, 20, center=True)
    center_cup = _orient_z_to_dir(center_cup, [0.0, 1.0, 0.0], [0.0, top_y - 0.04, 0.0])

    petal_wires: List[m3d.Manifold] = [rim_wire, center_ring, rosette_frame, center_cup]
    for p_idx in range(8):
        ang0 = 2.0 * math.pi * p_idx / 8.0
        p_pts = []
        for s_k in range(9):
            t_s = s_k / 8.0
            rad_p = 1.30 + 2.25 * t_s
            ang_p = ang0 + 0.34 * math.sin(t_s * math.pi)
            px = rad_p * math.cos(ang_p)
            pz = rad_p * math.sin(ang_p)
            u_p = max(-0.9, min(0.9, pz / L_half))
            hw_p = half_width(u_p)
            v_p = max(-0.9, min(0.9, px / max(hw_p, 1.0)))
            th_p, r_ip, r_op, _ = shield_radii(u_p, v_p)
            r_mid_p = 0.5 * (r_ip + r_op) + 0.16 * math.sin(t_s * math.pi)
            p_pts.append([r_mid_p * math.cos(th_p), r_mid_p * math.sin(th_p), pz])
        petal_wires.append(sweep_open_tube(np.asarray(p_pts), [0.30] * len(p_pts), segments=8, cap_ends=True))

    # Solid curved triangular shoulder wing gussets seamlessly bridging marquise waist onto shank
    for side in (-1.0, 1.0):
        th_w, r_iw, r_ow, _ = shield_radii(0.0, side * 0.92)
        r_w = 0.5 * (r_iw + r_ow)
        th_s = math.pi / 2.0 - side * ((W_half + 1.4) / r_base)
        r_s = inner_r + shank_t * 0.52
        for z_wing in (-1.15, 0.0, 1.15):
            scale_z = 1.0 - 0.45 * (abs(z_wing) / 1.2)
            p_a = [r_w * math.cos(th_w), r_w * math.sin(th_w), z_wing]
            p_b = [r_s * math.cos(th_s), r_s * math.sin(th_s), z_wing * 0.42 * scale_z]
            petal_wires.append(sweep_open_tube(np.asarray([p_a, p_b]), [0.50, 0.50], segments=10, cap_ends=True))

    # Safety inner bore clearance (10 microns inside inner_r to prevent coplanar grazing)
    bore = m3d.Manifold.cylinder(L_half * 2.5, inner_r - 0.01, inner_r - 0.01, 72, center=True)
    shield_mf = (shield_mf + batch_union(petal_wires)) - bore

    meta = {
        "inner_diameter_mm": round(inner_r * 2.0, 4),
        "shield_length_mm": round(L_half * 2.0, 3),
        "shield_width_mm": round(W_half * 2.0, 3),
        "shield_thickness_mm": t_shield,
        "shank_width_mm": shank_w,
        "hole_count": len(hole_cutters),
    }
    return shank_mf, shield_mf, meta


def _part_from_manifold(
    cid: str,
    ctype: str,
    parent_id: Optional[str],
    mf: m3d.Manifold,
    material_id: str,
    material_kind: str,
    dims: Dict[str, float],
    provenance: ProvenanceTag = ProvenanceTag.USER_SUPPLIED,
    assumptions: Optional[List[str]] = None,
) -> BuiltPart:
    tm = manifold_to_trimesh(mf)
    spec = ComponentSpec(
        component_id=cid,
        component_type=ctype,
        parent_id=parent_id,
        material_id=material_id,
        material_kind=material_kind,
        dimensions_mm={k: round(float(v), 4) for k, v in dims.items()},
        volume_mm3=round(float(tm.volume), 4),
        surface_area_mm2=round(float(tm.area), 4),
        bounds_mm=tm.bounds.round(4).tolist() if not tm.is_empty else [],
        provenance=provenance,
        assumptions=assumptions or [],
        validation_status="BUILT_MANIFOLD" if tm.is_watertight else "CHECK_REQUIRED",
    )
    return BuiltPart(spec=spec, manifold=mf, mesh=tm)


def build_jewelry_assembly(design: JewelryDesignSpec) -> BuiltAssembly:
    """Build complete multi-component parametric jewelry assembly."""
    # Validate material IDs exist
    get_metal(design.metal_id)
    if design.secondary_metal_id:
        get_metal(design.secondary_metal_id)
    get_gemstone(design.gemstone_id)

    head_metal_id = design.secondary_metal_id or design.metal_id
    cat = design.category
    parts: List[BuiltPart] = []
    notes: List[str] = []
    ring_size: Optional[RingSizeMetrics] = None

    is_ring = cat.value.startswith("ring_")
    if is_ring:
        ring_size = resolve_ring_size(design.ring_size_system, design.ring_size_value)
        inner_r = ring_size.inner_radius_mm
        outer_r = inner_r + design.band_thickness_mm

        if cat == JewelryCategory.RING_PLAIN_BAND:
            shank_mf = _build_ring_shank(
                inner_r, design.band_width_mm, design.band_thickness_mm,
                design.ring_profile.value, taper_ratio=1.0, cathedral=False, split_shank=False,
            )
            if design.enable_engraving:
                cutters = build_engraving_cutters_ring(outer_r, design.band_width_mm, design.engraving_depth_mm, design.engraving_motif, skip_top_rad=0.0)
                shank_mf = shank_mf - cutters
            if design.enable_milgrain:
                z_edge = design.band_width_mm * 0.44
                mg = batch_union([
                    build_milgrain_ring_beads(outer_r - 0.08, z_edge, design.milgrain_bead_mm),
                    build_milgrain_ring_beads(outer_r - 0.08, -z_edge, design.milgrain_bead_mm),
                ])
                shank_mf = shank_mf + mg
            parts.append(_part_from_manifold(
                "shank_main", "shank", None, shank_mf, design.metal_id, "metal",
                {"inner_diameter_mm": ring_size.inner_diameter_mm, "band_width_mm": design.band_width_mm, "band_thickness_mm": design.band_thickness_mm},
            ))

        elif cat == JewelryCategory.RING_SOLITAIRE:
            shank_mf = _build_ring_shank(
                inner_r, design.band_width_mm, design.band_thickness_mm,
                design.ring_profile.value, taper_ratio=design.taper_ratio,
                cathedral=design.cathedral_shoulder, split_shank=design.split_shank,
            )
            base_y = inner_r + design.band_thickness_mm * 0.72
            head_mf, gem_mf, gem_dims, girdle_y = _build_prong_head(
                design.stone_diameter_mm, design.gemstone_cut.value, design.stone_aspect_ratio,
                design.prong_count or 6, design.prong_diameter_mm, design.gallery_height_mm, base_y,
            )
            # Ensure finger bore remains strictly open without coplanar grazing
            bore = m3d.Manifold.cylinder(design.band_width_mm * 4.0, inner_r - 0.01, inner_r - 0.01, 72, center=True)
            head_mf = head_mf - bore

            if design.enable_engraving:
                cutters = build_engraving_cutters_ring(outer_r, design.band_width_mm, design.engraving_depth_mm, design.engraving_motif, skip_top_rad=0.45)
                shank_mf = shank_mf - cutters
            if design.enable_milgrain:
                z_edge = design.band_width_mm * 0.44
                mg = batch_union([
                    build_milgrain_ring_beads(outer_r - 0.08, z_edge, design.milgrain_bead_mm, skip_top_rad=0.45),
                    build_milgrain_ring_beads(outer_r - 0.08, -z_edge, design.milgrain_bead_mm, skip_top_rad=0.45),
                ])
                shank_mf = shank_mf + mg

            parts.append(_part_from_manifold(
                "shank_main", "shank", None, shank_mf, design.metal_id, "metal",
                {"inner_diameter_mm": ring_size.inner_diameter_mm, "band_width_mm": design.band_width_mm, "band_thickness_mm": design.band_thickness_mm},
            ))
            parts.append(_part_from_manifold(
                "head_setting", "head", "shank_main", head_mf, head_metal_id, "metal",
                {"prong_count": design.prong_count or 6, "prong_diameter_mm": design.prong_diameter_mm, "gallery_height_mm": design.gallery_height_mm},
            ))
            parts.append(_part_from_manifold(
                "gem_center", "gemstone", "head_setting", gem_mf, design.gemstone_id, "gemstone", gem_dims,
            ))

        elif cat == JewelryCategory.RING_MULTI_STONE:
            # Center stone + 2 side stones in 4-prong side baskets
            shank_mf = _build_ring_shank(
                inner_r, design.band_width_mm, design.band_thickness_mm,
                design.ring_profile.value, taper_ratio=design.taper_ratio,
                cathedral=design.cathedral_shoulder, split_shank=False,
            )
            bore = m3d.Manifold.cylinder(design.band_width_mm * 4.0, inner_r - 0.01, inner_r - 0.01, 72, center=True)
            base_y = inner_r + design.band_thickness_mm * 0.72
            center_head, center_gem, center_dims, _ = _build_prong_head(
                design.stone_diameter_mm, design.gemstone_cut.value, design.stone_aspect_ratio,
                design.prong_count or 4, design.prong_diameter_mm, design.gallery_height_mm, base_y,
            )
            side_d = design.side_stone_diameter_mm
            offset_ang = math.atan2((design.stone_diameter_mm + side_d) * 0.56, inner_r + design.band_thickness_mm + design.gallery_height_mm * 0.5)
            side_heads = []
            side_gems = []
            for idx, sign in enumerate((-1.0, 1.0)):
                sh, sg, s_dims, _ = _build_prong_head(
                    side_d, "round_brilliant", 1.0, 4, max(0.65, design.prong_diameter_mm * 0.8),
                    design.gallery_height_mm * 0.72, base_y - 0.25,
                )
                rot = _rot_z_matrix(sign * offset_ang)[:3, :]
                side_heads.append(sh.transform(rot))
                side_gems.append((f"gem_side_{idx+1}", sg.transform(rot), s_dims))

            metal_head_all = batch_union([center_head] + side_heads) - bore
            parts.append(_part_from_manifold("shank_main", "shank", None, shank_mf, design.metal_id, "metal", {"inner_diameter_mm": ring_size.inner_diameter_mm}))
            parts.append(_part_from_manifold("head_trilogy", "head", "shank_main", metal_head_all, head_metal_id, "metal", {"stone_count": 3}))
            parts.append(_part_from_manifold("gem_center", "gemstone", "head_trilogy", center_gem, design.gemstone_id, "gemstone", center_dims))
            for gid, sg_mf, s_dims in side_gems:
                parts.append(_part_from_manifold(gid, "gemstone", "head_trilogy", sg_mf, design.gemstone_id, "gemstone", s_dims))

        elif cat == JewelryCategory.RING_PAVE:
            # Solitaire center + micro-pavé shoulder stones + micro bead prongs + drill seats
            shank_mf = _build_ring_shank(
                inner_r, max(design.band_width_mm, design.pave_stone_diameter_mm + 0.9), design.band_thickness_mm,
                design.ring_profile.value, taper_ratio=design.taper_ratio, cathedral=design.cathedral_shoulder,
            )
            bore = m3d.Manifold.cylinder(design.band_width_mm * 4.0, inner_r - 0.01, inner_r - 0.01, 72, center=True)
            base_y = inner_r + design.band_thickness_mm * 0.72
            head_mf, center_gem, center_dims, _ = _build_prong_head(
                design.stone_diameter_mm, design.gemstone_cut.value, design.stone_aspect_ratio,
                design.prong_count or 4, design.prong_diameter_mm, design.gallery_height_mm, base_y,
            )
            pave_d = design.pave_stone_diameter_mm
            pave_proto, pave_dims = generate_gemstone("round_brilliant", pave_d, 1.0)
            r_surf = inner_r + design.band_thickness_mm
            start_ang = math.atan2(design.stone_diameter_mm * 0.58 + pave_d * 0.7, r_surf)
            step_ang = (pave_d * 1.18) / r_surf
            bead_proto = m3d.Manifold.sphere(max(0.22, pave_d * 0.19), 10)
            pave_cuts = []
            pave_beads = []
            pave_gems = []
            for side in (-1.0, 1.0):
                for j in range(design.pave_count_per_side):
                    ang = math.pi / 2.0 + side * (start_ang + j * step_ang)
                    ux, uy = math.cos(ang), math.sin(ang)
                    g_pos = [ux * (r_surf - 0.15), uy * (r_surf - 0.15), 0.0]
                    gem_i = _orient_z_to_dir(pave_proto, [ux, uy, 0.0], g_pos)
                    seat_i = _orient_z_to_dir(pave_proto.scale((1.05, 1.05, 1.1)), [ux, uy, 0.0], g_pos)
                    pave_gems.append(gem_i)
                    pave_cuts.append(seat_i)
                    for z_off in (-pave_d * 0.42, pave_d * 0.42):
                        pave_beads.append(bead_proto.translate((ux * (r_surf + 0.06), uy * (r_surf + 0.06), z_off)))

            shank_mf = shank_mf - batch_union(pave_cuts) + batch_union(pave_beads)
            head_mf = head_mf - bore
            parts.append(_part_from_manifold("shank_pave", "shank", None, shank_mf, design.metal_id, "metal", {"pave_stones": 2 * design.pave_count_per_side}))
            parts.append(_part_from_manifold("head_center", "head", "shank_pave", head_mf, head_metal_id, "metal", {"prong_count": design.prong_count or 4}))
            parts.append(_part_from_manifold("gem_center", "gemstone", "head_center", center_gem, design.gemstone_id, "gemstone", center_dims))
            for idx, pg in enumerate(pave_gems):
                parts.append(_part_from_manifold(f"gem_pave_{idx+1}", "gemstone", "shank_pave", pg, design.gemstone_id, "gemstone", pave_dims))

        elif cat == JewelryCategory.RING_ETERNITY:
            # Full-circumference shared-prong eternity band
            stone_d = min(design.side_stone_diameter_mm, design.band_width_mm * 0.92)
            r_surf = inner_r + design.band_thickness_mm
            pitch = stone_d * 1.15
            n_stones = max(10, int(round(2.0 * math.pi * r_surf / pitch)))
            shank_mf = _build_ring_shank(inner_r, max(design.band_width_mm, stone_d + 0.6), design.band_thickness_mm * 0.85, "flat", 1.0)

            stone_proto, stone_dims = generate_gemstone("round_brilliant", stone_d, 1.0)
            prong_r = max(0.32, stone_d * 0.17)
            seats = []
            prongs = []
            gems = []
            for i in range(n_stones):
                ang = 2.0 * math.pi * i / n_stones
                ux, uy = math.cos(ang), math.sin(ang)
                g_pos = [ux * r_surf, uy * r_surf, 0.0]
                gems.append(_orient_z_to_dir(stone_proto, [ux, uy, 0.0], g_pos))
                seats.append(_orient_z_to_dir(stone_proto.scale((1.04, 1.04, 1.15)), [ux, uy, 0.0], g_pos))
                # Shared prong pair midway to next stone
                ang_mid = ang + math.pi / n_stones
                mx, my = math.cos(ang_mid), math.sin(ang_mid)
                for z_off in (-stone_d * 0.42, stone_d * 0.42):
                    p0 = [mx * (r_surf - 0.3), my * (r_surf - 0.3), z_off]
                    p1 = [mx * (r_surf + stone_d * 0.22), my * (r_surf + stone_d * 0.22), z_off]
                    prongs.append(sweep_open_tube(np.asarray([p0, p1]), [prong_r, prong_r * 0.85], segments=10, cap_ends=True))

            shank_mf = (shank_mf + batch_union(prongs)) - batch_union(seats)
            parts.append(_part_from_manifold("shank_eternity", "shank", None, shank_mf, design.metal_id, "metal", {"stone_count": n_stones, "inner_diameter_mm": ring_size.inner_diameter_mm}))
            for idx, g_mf in enumerate(gems):
                parts.append(_part_from_manifold(f"gem_eternity_{idx+1}", "gemstone", "shank_eternity", g_mf, design.gemstone_id, "gemstone", stone_dims))

        elif cat == JewelryCategory.RING_ENGRAVED:
            shank_mf = _build_ring_shank(inner_r, max(3.6, design.band_width_mm), design.band_thickness_mm, design.ring_profile.value, 1.0)
            cutters = build_engraving_cutters_ring(outer_r, max(3.6, design.band_width_mm), design.engraving_depth_mm, design.engraving_motif, skip_top_rad=0.0)
            shank_mf = shank_mf - cutters
            z_edge = max(3.6, design.band_width_mm) * 0.43
            mg = batch_union([
                build_milgrain_ring_beads(outer_r - 0.06, z_edge, design.milgrain_bead_mm),
                build_milgrain_ring_beads(outer_r - 0.06, -z_edge, design.milgrain_bead_mm),
            ])
            shank_mf = shank_mf + mg
            parts.append(_part_from_manifold("shank_engraved", "shank", None, shank_mf, design.metal_id, "metal", {"motif": 1.0, "inner_diameter_mm": ring_size.inner_diameter_mm}))

        elif cat == JewelryCategory.RING_FILIGREE:
            bw = max(4.2, design.band_width_mm)
            # Two delicate outer border rails + pierced filigree scroll wires
            rail_t = max(0.85, design.band_thickness_mm * 0.55)
            rail_w = 0.85
            rails = []
            for z_off in (-bw * 0.40, bw * 0.40):
                r_mf = _build_ring_shank(inner_r, rail_w, rail_t, "rounded", 1.0).translate((0.0, 0.0, z_off))
                rails.append(r_mf)
            scrolls = build_filigree_scroll_wires(inner_r, rail_t, bw, wire_diameter_mm=0.55, n_scrolls=14)
            shank_mf = batch_union(rails + [scrolls])
            parts.append(_part_from_manifold("shank_filigree", "shank", None, shank_mf, design.metal_id, "metal", {"inner_diameter_mm": ring_size.inner_diameter_mm, "wire_diameter_mm": 0.55}))

        elif cat == JewelryCategory.RING_MARQUISE_FILIGREE:
            shank_mf, shield_mf, meta = _build_marquise_filigree_ring(inner_r, design)
            parts.append(_part_from_manifold(
                "shank_slender", "shank", None, shank_mf, design.metal_id, "metal",
                {"inner_diameter_mm": ring_size.inner_diameter_mm, "band_width_mm": meta["shank_width_mm"]},
            ))
            parts.append(_part_from_manifold(
                "shield_marquise_filigree", "head", "shank_slender", shield_mf, design.metal_id, "metal",
                meta,
            ))

        elif cat == JewelryCategory.RING_SIGNET:
            # Tapered wide signet shank + flat oval bezel face at +Y + engraved recessed crest groove
            bw_bottom = max(2.8, design.band_width_mm)
            shank_mf = _build_ring_shank(inner_r, bw_bottom * 1.45, design.band_thickness_mm * 1.15, "d_shape", taper_ratio=1.25)
            face_w = max(8.5, bw_bottom * 2.8)
            face_h = max(10.5, bw_bottom * 3.4)
            bezel_y = inner_r + design.band_thickness_mm * 1.15
            signet_plate = m3d.Manifold.cylinder(2.4, face_w * 0.5, face_w * 0.44, 36, center=True).scale((1.0, face_h / face_w, 1.0))
            signet_plate = _orient_z_to_dir(signet_plate, [0.0, 1.0, 0.0], [0.0, bezel_y + 0.35, 0.0])
            # Recessed geometric shield engraving on top of signet face
            crest_cut = m3d.Manifold.cylinder(0.7, face_w * 0.30, face_w * 0.28, 6, center=True).scale((1.0, 1.15, 1.0))
            crest_cut = _orient_z_to_dir(crest_cut, [0.0, 1.0, 0.0], [0.0, bezel_y + 1.45, 0.0])
            bore = m3d.Manifold.cylinder(face_h * 2.0, inner_r - 0.01, inner_r - 0.01, 72, center=True)
            signet_all = (shank_mf + (signet_plate - bore)) - crest_cut
            parts.append(_part_from_manifold("shank_signet", "shank", None, signet_all, design.metal_id, "metal", {"inner_diameter_mm": ring_size.inner_diameter_mm, "face_width_mm": face_w, "face_length_mm": face_h}))

    elif cat == JewelryCategory.EARRING_HOOP:
        r_mid = design.hoop_outer_diameter_mm / 2.0 - design.hoop_tube_diameter_mm / 2.0
        r_tube = design.hoop_tube_diameter_mm / 2.0
        for idx, x_off in enumerate((-design.hoop_outer_diameter_mm * 0.72, design.hoop_outer_diameter_mm * 0.72)):
            # Open C-hoop arc (300 degrees) + hinge knuckle + curved ear post
            pts = []
            for k in range(48):
                ang = 0.38 + (k / 47.0) * (2.0 * math.pi - 0.76)
                pts.append([r_mid * math.cos(ang), r_mid * math.sin(ang), 0.0])
            hoop = sweep_open_tube(np.asarray(pts), [r_tube] * len(pts), segments=16, cap_ends=True)
            post_pts = [[r_mid * math.cos(-0.38), r_mid * math.sin(-0.38), 0.0], [r_mid * math.cos(0.35), r_mid * math.sin(0.35), 0.0]]
            post = sweep_open_tube(np.asarray(post_pts), [0.42, 0.40], segments=10, cap_ends=True)
            knuckle = m3d.Manifold.sphere(r_tube * 1.15, 14).translate(tuple(pts[0]))
            earring = (hoop + post + knuckle).translate((x_off, 0.0, 0.0))
            parts.append(_part_from_manifold(f"earring_hoop_{idx+1}", "earring_hoop", None, earring, design.metal_id, "metal", {"outer_diameter_mm": design.hoop_outer_diameter_mm, "tube_diameter_mm": design.hoop_tube_diameter_mm}))

    elif cat == JewelryCategory.EARRING_STUD:
        for idx, x_off in enumerate((-design.stone_diameter_mm * 1.1, design.stone_diameter_mm * 1.1)):
            head_mf, gem_mf, gem_dims, _ = _build_prong_head(
                design.stone_diameter_mm, design.gemstone_cut.value, design.stone_aspect_ratio,
                4, max(0.65, design.prong_diameter_mm * 0.85), max(2.8, design.gallery_height_mm * 0.75), 0.0,
            )
            post = make_cylinder_between([0.0, 0.0, 0.0], [0.0, -9.5, 0.0], 0.42, 0.40, 12)
            scroll = m3d.Manifold.cylinder(1.1, 2.2, 2.2, 20, center=True)
            scroll = _orient_z_to_dir(scroll, [0.0, 1.0, 0.0], [0.0, -6.5, 0.0])
            stud_metal = (head_mf + post + scroll).translate((x_off, 0.0, 0.0))
            stud_gem = gem_mf.translate((x_off, 0.0, 0.0))
            parts.append(_part_from_manifold(f"stud_setting_{idx+1}", "head", None, stud_metal, head_metal_id, "metal", {"post_length_mm": 9.5}))
            parts.append(_part_from_manifold(f"stud_gem_{idx+1}", "gemstone", f"stud_setting_{idx+1}", stud_gem, design.gemstone_id, "gemstone", gem_dims))

    elif cat == JewelryCategory.EARRING_DROP:
        for idx, x_off in enumerate((-design.stone_diameter_mm * 1.25, design.stone_diameter_mm * 1.25)):
            # Leverback hook + jump ring + articulated bezel drop stone
            hook_pts = []
            for k in range(24):
                a = -0.3 + (k / 23.0) * (1.45 * math.pi)
                hook_pts.append([0.0, 9.0 + 4.2 * math.sin(a), 4.2 * math.cos(a)])
            hook = sweep_open_tube(np.asarray(hook_pts), [0.45] * len(hook_pts), segments=10, cap_ends=True)
            jring = m3d.CrossSection.circle(0.50, 12).translate((1.8, 0.0)).revolve(24)
            jring = jring.translate((0.0, 4.5, 0.0))
            gem_mf, gem_dims = generate_gemstone("pear", design.stone_diameter_mm, 1.45)
            # Orient stone vertical (+Z -> +Z facing forward)
            gem_front = gem_mf.transform(_rot_x_matrix(math.pi / 2.0)[:3, :]).translate((0.0, -1.5, 0.0))
            bezel_ring = gem_mf.scale((1.16, 1.16, 0.7)).transform(_rot_x_matrix(math.pi / 2.0)[:3, :]).translate((0.0, -1.5, -0.5))
            bezel = bezel_ring - gem_front.scale((1.03, 1.03, 1.03))
            drop_metal = (hook + jring + bezel).translate((x_off, 0.0, 0.0))
            drop_gem = gem_front.translate((x_off, 0.0, 0.0))
            parts.append(_part_from_manifold(f"drop_metal_{idx+1}", "earring_drop", None, drop_metal, design.metal_id, "metal", {"drop_length_mm": 18.0}))
            parts.append(_part_from_manifold(f"drop_gem_{idx+1}", "gemstone", f"drop_metal_{idx+1}", drop_gem, design.gemstone_id, "gemstone", gem_dims))

    elif cat in (JewelryCategory.PENDANT_GOLD, JewelryCategory.PENDANT_GEMSTONE):
        r_pend = design.pendant_diameter_mm / 2.0
        t_pend = design.pendant_thickness_mm
        # Bail loop at +Y top
        bail_pts = []
        for k in range(24):
            a = 2.0 * math.pi * k / 24
            bail_pts.append([0.0, r_pend + 2.6 + 2.6 * math.cos(a), 1.6 * math.sin(a)])
        bail = sweep_closed_tube(np.asarray(bail_pts), 0.85, segments=12)

        if cat == JewelryCategory.PENDANT_GOLD:
            disc = m3d.Manifold.cylinder(t_pend, r_pend, r_pend, 48, center=True)
            rim = m3d.CrossSection.circle(t_pend * 0.52, 16).translate((r_pend - 0.3, 0.0)).revolve(48)
            if design.custom_relief_contours:
                try:
                    cs = m3d.CrossSection(design.custom_relief_contours)
                    relief = cs.extrude(1.10).translate((0.0, 0.0, t_pend * 0.38))
                    if relief.is_empty():
                        raise ValueError("Empty contour extrusion")
                except Exception:
                    relief = m3d.Manifold.cylinder(0.65, r_pend * 0.55, r_pend * 0.45, 6, center=True).translate((0.0, 0.0, t_pend * 0.48))
            else:
                relief = m3d.Manifold.cylinder(0.65, r_pend * 0.55, r_pend * 0.45, 6, center=True).translate((0.0, 0.0, t_pend * 0.48))
            pendant_mf = disc + rim + relief + bail
            parts.append(_part_from_manifold("pendant_medallion", "pendant", None, pendant_mf, design.metal_id, "metal", {"diameter_mm": design.pendant_diameter_mm, "thickness_mm": t_pend, "custom_contours": len(design.custom_relief_contours)}))
        else:
            gem_mf, gem_dims = generate_gemstone(design.gemstone_cut.value, design.stone_diameter_mm * 1.3, design.stone_aspect_ratio)
            bezel_outer = m3d.Manifold.cylinder(gem_dims["total_depth_mm"] * 0.85, design.stone_diameter_mm * 0.65 + design.bezel_wall_mm, design.stone_diameter_mm * 0.65 + design.bezel_wall_mm, 40, center=True)
            seat_cut = gem_mf.scale((1.03, 1.03, 1.03))
            bezel = (bezel_outer - seat_cut) + bail.translate((0.0, (design.stone_diameter_mm * 0.65 - r_pend), 0.0))
            parts.append(_part_from_manifold("pendant_bezel", "bezel", None, bezel, design.metal_id, "metal", {"bezel_wall_mm": design.bezel_wall_mm}))
            parts.append(_part_from_manifold("pendant_gem", "gemstone", "pendant_bezel", gem_mf, design.gemstone_id, "gemstone", gem_dims))

    elif cat in (JewelryCategory.CHAIN_CABLE, JewelryCategory.CHAIN_BOX):
        n_links = design.chain_link_count
        L = design.chain_link_length_mm
        w_r = design.chain_wire_diameter_mm / 2.0
        # Ensure real clearance between adjacent orthogonal links (>= 0.35 mm)
        pitch = L * 0.64
        r_arc = max(w_r * 1.8, L * 0.28)
        straight = max(0.4, L - 2.0 * r_arc - 2.0 * w_r)

        def make_oval_link() -> m3d.Manifold:
            pts = []
            for k in range(12):
                a = -math.pi / 2 + k * math.pi / 11
                pts.append([straight * 0.5 + r_arc * math.cos(a), r_arc * math.sin(a), 0.0])
            for k in range(12):
                a = math.pi / 2 + k * math.pi / 11
                pts.append([-straight * 0.5 + r_arc * math.cos(a), r_arc * math.sin(a), 0.0])
            return sweep_closed_tube(np.asarray(pts), w_r, segments=12)

        def make_box_link() -> m3d.Manifold:
            s = L * 0.42
            outer = m3d.Manifold.cube([s * 2.0, s * 2.0, w_r * 2.4], center=True)
            inner = m3d.Manifold.cube([max(0.4, s * 2.0 - w_r * 4.2), max(0.4, s * 2.0 - w_r * 4.2), w_r * 3.0], center=True)
            return outer - inner

        link_proto = make_box_link() if cat == JewelryCategory.CHAIN_BOX else make_oval_link()
        x_start = -0.5 * (n_links - 1) * pitch
        for i in range(n_links):
            rot = _rot_x_matrix(math.pi / 2.0 if (i % 2 == 1) else 0.0)[:3, :]
            lk = link_proto.transform(rot).translate((x_start + i * pitch, 0.0, 0.0))
            parts.append(_part_from_manifold(f"chain_link_{i+1}", "link", None, lk, design.metal_id, "metal", {"link_length_mm": L, "wire_diameter_mm": design.chain_wire_diameter_mm}))

        # Lobster clasp assembly at right end
        clasp_x = x_start + n_links * pitch
        clasp_body = m3d.Manifold.cylinder(L * 1.15, w_r * 2.2, w_r * 1.4, 16, center=True)
        clasp_body = _orient_z_to_dir(clasp_body, [1.0, 0.0, 0.0], [clasp_x, 0.0, 0.0])
        parts.append(_part_from_manifold("chain_clasp", "clasp", f"chain_link_{n_links}", clasp_body, design.metal_id, "metal", {"clasp_length_mm": L * 1.15}))

    elif cat == JewelryCategory.BRACELET_BANGLE:
        rx = design.bracelet_inner_width_mm / 2.0
        ry = design.bracelet_inner_height_mm / 2.0
        t = design.bracelet_thickness_mm
        w = max(4.0, design.band_width_mm * 1.6)
        n_seg = 96
        centers = np.zeros((n_seg, 3))
        normals = np.zeros((n_seg, 3))
        binormals = np.zeros((n_seg, 3))
        profs = []
        p2d = make_profile_2d("comfort_fit", t, w, 24)
        for i in range(n_seg):
            a = 2.0 * math.pi * i / n_seg
            cx, cy = rx * math.cos(a), ry * math.sin(a)
            nx, ny = math.cos(a) / rx, math.sin(a) / ry
            n_len = math.hypot(nx, ny)
            centers[i] = [cx, cy, 0.0]
            normals[i] = [nx / n_len, ny / n_len, 0.0]
            binormals[i] = [0.0, 0.0, 1.0]
            profs.append(p2d)
        bangle = sweep_closed_loop(centers, normals, binormals, profs)
        # Hinge knuckle at -X and box clasp at +X
        hinge = m3d.Manifold.cylinder(w * 0.9, t * 0.85, t * 0.85, 16, center=True).translate((-rx - t * 0.5, 0.0, 0.0))
        clasp = m3d.Manifold.cube([t * 1.8, 6.0, w * 1.15], center=True).translate((rx + t * 0.5, 0.0, 0.0))
        parts.append(_part_from_manifold("bangle_body", "bracelet_body", None, bangle, design.metal_id, "metal", {"inner_width_mm": design.bracelet_inner_width_mm, "inner_height_mm": design.bracelet_inner_height_mm}))
        parts.append(_part_from_manifold("bangle_hinge", "hinge", "bangle_body", hinge, design.metal_id, "metal", {"hinge_diameter_mm": t * 1.7}))
        parts.append(_part_from_manifold("bangle_clasp", "clasp", "bangle_body", clasp, design.metal_id, "metal", {"clasp_width_mm": w * 1.15}))

    elif cat == JewelryCategory.BRACELET_TENNIS:
        # Linear bracelet segment of 9 articulated 4-prong links + calibrated stones + box clasp
        stone_d = min(4.0, design.side_stone_diameter_mm)
        pitch = stone_d * 1.32
        n_units = 9
        x0 = -0.5 * (n_units - 1) * pitch
        for i in range(n_units):
            xc = x0 + i * pitch
            head_mf, gem_mf, gem_dims, _ = _build_prong_head(stone_d, "round_brilliant", 1.0, 4, max(0.65, stone_d * 0.2), 2.4, 0.0)
            parts.append(_part_from_manifold(f"tennis_collet_{i+1}", "head", None, head_mf.translate((xc, 0.0, 0.0)), design.metal_id, "metal", {"pitch_mm": pitch}))
            parts.append(_part_from_manifold(f"tennis_gem_{i+1}", "gemstone", f"tennis_collet_{i+1}", gem_mf.translate((xc, 0.0, 0.0)), design.gemstone_id, "gemstone", gem_dims))
            if i < n_units - 1:
                pin = make_cylinder_between([xc + stone_d * 0.4, 0.8, -0.6], [xc + pitch - stone_d * 0.4, 0.8, -0.6], 0.35, 0.35, 8)
                pin2 = make_cylinder_between([xc + stone_d * 0.4, 0.8, 0.6], [xc + pitch - stone_d * 0.4, 0.8, 0.6], 0.35, 0.35, 8)
                parts.append(_part_from_manifold(f"tennis_link_pin_{i+1}", "link", f"tennis_collet_{i+1}", pin + pin2, design.metal_id, "metal", {"pin_diameter_mm": 0.7}))
        clasp = m3d.Manifold.cube([5.5, 2.8, stone_d * 1.1], center=True).translate((x0 + n_units * pitch, 1.2, 0.0))
        parts.append(_part_from_manifold("tennis_clasp", "clasp", None, clasp, design.metal_id, "metal", {"clasp_length_mm": 5.5}))

    elif cat == JewelryCategory.CUFFLINK:
        for idx, x_off in enumerate((-12.0, 12.0)):
            face = m3d.Manifold.cube([14.0, 2.2, 10.0], center=True).translate((x_off, 1.1, 0.0))
            stem = make_cylinder_between([x_off, 0.0, 0.0], [x_off, -9.0, 0.0], 1.1, 0.9, 14)
            toggle = make_cylinder_between([x_off, -9.0, -5.5], [x_off, -9.0, 5.5], 0.95, 0.95, 14)
            cuff = face + stem + toggle
            parts.append(_part_from_manifold(f"cufflink_{idx+1}", "cufflink", None, cuff, design.metal_id, "metal", {"face_width_mm": 14.0, "face_height_mm": 10.0}))

    elif cat == JewelryCategory.BROOCH:
        # Pierced oval frame + center gem bezel + rear pin stem & C-clasp
        pts = []
        for k in range(48):
            a = 2.0 * math.pi * k / 48
            pts.append([14.0 * math.cos(a), 10.0 * math.sin(a), 0.0])
        frame = sweep_closed_tube(np.asarray(pts), 1.35, segments=14)
        cross_h = make_cylinder_between([-14.0, 0.0, 0.0], [14.0, 0.0, 0.0], 0.75, 0.75, 10)
        cross_v = make_cylinder_between([0.0, -10.0, 0.0], [0.0, 10.0, 0.0], 0.75, 0.75, 10)
        pin = make_cylinder_between([-11.0, 0.0, -2.0], [11.0, 0.0, -2.0], 0.48, 0.35, 10)
        catch = m3d.Manifold.cylinder(1.8, 1.1, 1.1, 12, center=True).translate((10.5, 0.0, -1.5))
        gem_mf, gem_dims = generate_gemstone("oval", 6.0, 1.4)
        bezel = m3d.Manifold.cylinder(3.2, 3.8, 3.8, 28, center=True).scale((1.0, 1.35, 1.0)) - gem_mf.scale((1.03, 1.03, 1.03))
        brooch_metal = frame + cross_h + cross_v + pin + catch + bezel
        parts.append(_part_from_manifold("brooch_frame", "brooch", None, brooch_metal, design.metal_id, "metal", {"width_mm": 28.0, "height_mm": 20.0}))
        parts.append(_part_from_manifold("brooch_gem", "gemstone", "brooch_frame", gem_mf, design.gemstone_id, "gemstone", gem_dims))

    else:
        raise ValueError(f"Unhandled jewelry category: {cat}")

    # Combine metal meshes & full assembly mesh
    metal_parts = [p for p in parts if p.spec.material_kind == "metal"]
    if metal_parts:
        # For single-body printable items (rings, pendants, brooch, bangle), boolean-union metal parts
        # so the exported STL has exact non-overlapping volume; keep articulated links/pairs separate.
        if cat.value.startswith("ring_") or cat in (
            JewelryCategory.PENDANT_GOLD,
            JewelryCategory.PENDANT_GEMSTONE,
            JewelryCategory.BROOCH,
            JewelryCategory.BRACELET_BANGLE,
        ):
            combined_metal = manifold_to_trimesh(batch_union([p.manifold for p in metal_parts]))
        else:
            combined_metal = trimesh.util.concatenate([p.mesh for p in metal_parts])
    else:
        combined_metal = None
    all_meshes = [p.mesh for p in parts]
    combined_all = trimesh.util.concatenate(all_meshes)

    return BuiltAssembly(
        design=design,
        ring_size=ring_size,
        parts=parts,
        combined_metal_mesh=combined_metal,
        combined_all_mesh=combined_all,
        notes=notes,
    )
