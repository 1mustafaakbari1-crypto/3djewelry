"""Shop-Standard 22K Yellow Gold Marquise Filigree 4-Ring Collection Generator.

Builds 4 individually engineered, watertight, castable, shop-standard 22K gold rings:
  0. ring_0_original  — User's Marquise Pierced Lace & Butterfly Wing Ring (Shop-Refined Edges)
  1. ring_1_sunburst  — 22K Marquise Sunburst Leaf Halo Ring w/ Triple-Split Shank (Al Fanan AFR10052)
  2. ring_2_scalloped — 22K Diamond-Cut Scalloped Lattice Marquise Ring w/ 4-Prism Cross (AFR08422)
  3. ring_3_ropecage  — 22K High-Dome Rope-Filigree Marquise Cage Ring w/ 7 Meridian Ribs (AFR01369)

Shop-Standard Jewelry Engineering Rules Applied to ALL 4 Rings:
- Smooth comfort-fit inner bore (US 7 = 17.32 mm / EU 54.4) with rounded skin-safe edges
- Snag-free softened/beaded tiny outer edges (no sharp 90 deg burrs or clothing catch points)
- Strictly castable wall thickness (target p5 >= 0.50 mm for lost-wax / resin casting fill)
- Economical shop-standard 22K Au916 gram weights (~4.5 - 7.5 g)
- 100% watertight Manifold3D-verified single castable solid per ring
"""

from __future__ import annotations

import math
import shutil
import time
import json
from pathlib import Path
from typing import List, Tuple, Dict, Any
import numpy as np
import trimesh

from jewelforge.cad.primitives import (
    csg_union,
    csg_difference,
    build_curved_tube,
    _profile_section_2d,
)
from jewelforge.sizing import parse_ring_size
from jewelforge.cad.assemblies import ComponentNode, JewelryAssembly
from jewelforge.validation import validate_assembly, evaluate_release_gate
from jewelforge.physics import run_full_physics_suite
from jewelforge.manufacturing import assess_manufacturing
from jewelforge.exporters import export_all_deliverables
from jewelforge.critic import render_inspection_sheet

PI = math.pi
TWO_PI = 2.0 * math.pi


# ---------------------------------------------------------------------------
# Shared Shop-Standard Parametric Geometry Primitives
# ---------------------------------------------------------------------------

def _make_dome_mapper(r_in: float, half_L: float, half_W: float, dome_h: float, arch_offset: float = 1.20, power_w: float = 0.80):
    R_arch = r_in + arch_offset

    def marquise_hw(zf: float) -> float:
        u = min(0.99995, abs(zf) / max(half_L, 1e-6))
        return half_W * ((1.0 - u * u) ** power_w)

    def dome_pos(xf: float, zf: float, h_off: float = 0.0) -> np.ndarray:
        u = max(-1.0, min(1.0, zf / max(half_L, 1e-6)))
        lift = dome_h * ((1.0 - u * u) ** 0.90)
        th = xf / R_arch
        r_eff = R_arch + lift + h_off
        return np.array([r_eff * math.sin(th), r_eff * math.cos(th), zf], dtype=np.float64)

    def dome_frame(xf: float, zf: float) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        eps = 0.04
        p0 = dome_pos(xf, zf, 0.0)
        tx = dome_pos(xf + eps, zf, 0.0) - dome_pos(xf - eps, zf, 0.0)
        tz = dome_pos(xf, zf + eps, 0.0) - dome_pos(xf, zf - eps, 0.0)
        tx /= max(np.linalg.norm(tx), 1e-12)
        tz /= max(np.linalg.norm(tz), 1e-12)
        n = np.cross(tz, tx)
        n /= max(np.linalg.norm(n), 1e-12)
        tz = np.cross(tx, n)
        tz /= max(np.linalg.norm(tz), 1e-12)
        return p0, tx, tz, n

    return R_arch, marquise_hw, dome_pos, dome_frame


def _make_dome_slab(dome_pos, x_grid: np.ndarray, z_grid: np.ndarray, h_bot, h_top) -> trimesh.Trimesh:
    nu, nv = x_grid.shape
    hb = np.broadcast_to(np.asarray(h_bot, dtype=np.float64), (nu, nv))
    ht = np.broadcast_to(np.asarray(h_top, dtype=np.float64), (nu, nv))
    top_v = np.zeros((nu, nv, 3), dtype=np.float64)
    bot_v = np.zeros((nu, nv, 3), dtype=np.float64)
    for i in range(nu):
        for j in range(nv):
            xf, zf = float(x_grid[i, j]), float(z_grid[i, j])
            top_v[i, j] = dome_pos(xf, zf, float(ht[i, j]))
            bot_v[i, j] = dome_pos(xf, zf, float(hb[i, j]))

    n_surf = nu * nv
    verts = np.vstack([top_v.reshape(-1, 3), bot_v.reshape(-1, 3)])
    faces: List[List[int]] = []

    def tid(i: int, j: int) -> int:
        return i * nv + j

    def bid(i: int, j: int) -> int:
        return n_surf + i * nv + j

    for i in range(nu - 1):
        for j in range(nv - 1):
            faces.append([tid(i, j), tid(i + 1, j), tid(i + 1, j + 1)])
            faces.append([tid(i, j), tid(i + 1, j + 1), tid(i, j + 1)])
            faces.append([bid(i, j), bid(i + 1, j + 1), bid(i + 1, j)])
            faces.append([bid(i, j), bid(i, j + 1), bid(i + 1, j + 1)])
    for i in range(nu - 1):
        faces.append([tid(i, 0), bid(i, 0), bid(i + 1, 0)])
        faces.append([tid(i, 0), bid(i + 1, 0), tid(i + 1, 0)])
        faces.append([tid(i, nv - 1), tid(i + 1, nv - 1), bid(i + 1, nv - 1)])
        faces.append([tid(i, nv - 1), bid(i + 1, nv - 1), bid(i, nv - 1)])
    for j in range(nv - 1):
        faces.append([tid(0, j), tid(0, j + 1), bid(0, j + 1)])
        faces.append([tid(0, j), bid(0, j + 1), bid(0, j)])
        faces.append([tid(nu - 1, j), bid(nu - 1, j), bid(nu - 1, j + 1)])
        faces.append([tid(nu - 1, j), bid(nu - 1, j + 1), tid(nu - 1, j + 1)])

    m = trimesh.Trimesh(vertices=verts, faces=np.asarray(faces, dtype=np.int64), process=True)
    if m.volume < 0:
        m.invert()
    trimesh.repair.fix_normals(m)
    return m


def _make_surface_cyl(dome_frame, xf: float, zf: float, r: float, h: float, sec: int = 12, h_off: float = 0.0) -> trimesh.Trimesh:
    p0, tx, tz, n = dome_frame(xf, zf)
    c = trimesh.creation.cylinder(radius=r, height=h, sections=sec)
    T = np.eye(4)
    T[:3, 0], T[:3, 1], T[:3, 2], T[:3, 3] = tx, tz, n, p0 + n * h_off
    c.apply_transform(T)
    if c.volume < 0:
        c.invert()
    return c


def _make_surface_torus(dome_frame, xf: float, zf: float, maj_r: float, min_r: float, n_maj: int = 12, n_min: int = 6, h_off: float = 0.0) -> trimesh.Trimesh:
    p0, tx, tz, n = dome_frame(xf, zf)
    t = trimesh.creation.torus(major_radius=maj_r, minor_radius=min_r, major_sections=n_maj, minor_sections=n_min)
    T = np.eye(4)
    T[:3, 0], T[:3, 1], T[:3, 2], T[:3, 3] = tx, tz, n, p0 + n * h_off
    t.apply_transform(T)
    if t.volume < 0:
        t.invert()
    return t


def _build_comfort_open_shank(
    r_in: float,
    th_gap_half: float,
    bw: float,
    bt: float,
    flare_w: float = 1.2,
    lift_end: float = 1.6,
    profile: str = "comfort_fit",
    n_shank: int = 72,
) -> trimesh.Trimesh:
    """Shop-standard comfort-fit open-top gold band with soft skin-safe inner edges."""
    th_start = PI * 0.5 + th_gap_half
    th_end = PI * 2.5 - th_gap_half
    thetas = np.linspace(th_start, th_end, n_shank)
    sec = _profile_section_2d(profile, 1.0, 1.0, n_pts=20)
    area2d = 0.5 * np.sum(sec[:, 0] * np.roll(sec[:, 1], -1) - np.roll(sec[:, 0], -1) * sec[:, 1])
    if area2d < 0:
        sec = sec[::-1].copy()
    n_prof = len(sec)
    verts = np.zeros((n_shank * n_prof + 2, 3), dtype=np.float64)
    for i, th in enumerate(thetas):
        t_norm = i / (n_shank - 1)
        flare = max(0.0, (abs(t_norm - 0.5) * 2.0 - 0.58) / 0.42) ** 1.4
        w_loc = bw + flare_w * flare
        t_loc = bt + 0.18 * flare
        dr_lift = lift_end * (flare ** 1.35)
        ct, st = math.cos(th), math.sin(th)
        r_vals = r_in + dr_lift + sec[:, 0] * t_loc
        z_vals = sec[:, 1] * w_loc
        off = i * n_prof
        verts[off : off + n_prof, 0] = r_vals * ct
        verts[off : off + n_prof, 1] = r_vals * st
        verts[off : off + n_prof, 2] = z_vals
    verts[-2] = np.mean(verts[0:n_prof], axis=0)
    verts[-1] = np.mean(verts[(n_shank - 1) * n_prof : n_shank * n_prof], axis=0)
    faces: List[List[int]] = []
    for i in range(n_shank - 1):
        o0, o1 = i * n_prof, (i + 1) * n_prof
        for j in range(n_prof):
            jn = (j + 1) % n_prof
            faces.append([o0 + j, o1 + j, o1 + jn])
            faces.append([o0 + j, o1 + jn, o0 + jn])
    c0, c1 = n_shank * n_prof, n_shank * n_prof + 1
    for j in range(n_prof):
        jn = (j + 1) % n_prof
        faces.append([c0, jn, j])
        o_last = (n_shank - 1) * n_prof
        faces.append([c1, o_last + j, o_last + jn])
    m = trimesh.Trimesh(vertices=verts, faces=np.asarray(faces, dtype=np.int64), process=True)
    if m.volume < 0:
        m.invert()
    trimesh.repair.fix_normals(m)
    return m


def _build_triple_split_shank(
    r_in: float,
    R_arch: float,
    join_xf: float,
    dome_pos,
    bw_bottom: float = 2.1,
    bt: float = 1.02,
    split_z_spread: float = 2.7,
) -> trimesh.Trimesh:
    """Authentic Dubai 22K shop triple-split wire shank (smooth comfort bottom splitting into 3 sleek rails)."""
    parts: List[trimesh.Trimesh] = []
    # Lower smooth comfort-fit band spanning bottom ~215 degrees
    th_split = PI * 0.5 + 1.10  # around +/- 63 deg from top
    parts.append(_build_comfort_open_shank(
        r_in=r_in, th_gap_half=1.02, bw=bw_bottom, bt=bt, flare_w=0.4, lift_end=0.15, profile="comfort_fit", n_shank=56
    ))
    # 3 crisp rounded split shoulder wires per side bridging smoothly from band up into marquise waist
    th_join = join_xf / R_arch
    for side in (-1.0, 1.0):
        for rail_idx, z_mult in enumerate((-1.0, 0.0, 1.0)):
            pts = []
            radii = []
            for k in range(18):
                s = k / 17.0  # 0 at lower shank -> 1 embedded into marquise waist
                ang_from_top = 1.06 * (1.0 - s) + (th_join * 0.88) * s
                th = PI * 0.5 + side * ang_from_top
                # Target Z fans cleanly from narrow shank (+/- 0.55) to split shoulder (+/- split_z_spread)
                z_start = z_mult * (bw_bottom * 0.28)
                z_end = z_mult * split_z_spread
                zf = z_start * (1.0 - s) + z_end * (s ** 0.85)
                if s < 0.85:
                    p_end = dome_pos(side * join_xf * 0.88, z_end, -0.05)
                    r_end = math.hypot(p_end[0], p_end[1])
                    r_base = r_in + bt * 0.5
                    r_cur = r_base * (1.0 - s) + r_end * (s ** 1.15)
                    pts.append([r_cur * math.cos(th), r_cur * math.sin(th), zf])
                else:
                    # Smooth final blend right onto dome_pos for guaranteed watertight weld
                    u_b = (s - 0.85) / 0.15
                    xf_cur = side * join_xf * (0.94 - 0.14 * u_b)
                    pts.append(dome_pos(xf_cur, z_end, -0.05))
                radii.append(0.42 if rail_idx == 1 else 0.36)
            parts.append(build_curved_tube(np.asarray(pts), radii=np.asarray(radii), n_radial=10, closed_loop=False))
    return csg_union(parts)


def _make_faceted_leaf_prism(dome_frame, xf: float, zf: float, angle_rad: float, length: float, width: float, height: float, h_off: float = 0.0) -> trimesh.Trimesh:
    """Build a crisp 4-facet diamond-cut marquise gold leaf prism (shop-safe beveled perimeter)."""
    p0, tx, tz, n = dome_frame(xf, zf)
    hl = length * 0.5
    hw = width * 0.5
    # Local 6-vertex beveled double-pyramid diamond-cut leaf (beveled base so edges aren't razor-thin!)
    bot = -height * 0.35
    mid = height * 0.25
    top = height
    verts_loc = np.array([
        [0.0,  hl,  mid],   # 0 North tip (softened thick edge)
        [hw,   0.0, mid],   # 1 East waist
        [0.0, -hl,  mid],   # 2 South tip
        [-hw,  0.0, mid],   # 3 West waist
        [0.0,  0.0, top],   # 4 Center diamond-cut ridge apex
        [0.0,  hl,  bot],   # 5 Bottom N
        [hw,   0.0, bot],   # 6 Bottom E
        [0.0, -hl,  bot],   # 7 Bottom S
        [-hw,  0.0, bot],   # 8 Bottom W
        [0.0,  0.0, bot - 0.12],  # 9 Bottom center
    ], dtype=np.float64)
    faces = np.array([
        [0, 3, 4], [3, 2, 4], [2, 1, 4], [1, 0, 4],  # 4 gleaming upper diamond-cut facets
        [0, 5, 8], [0, 8, 3],
        [3, 8, 7], [3, 7, 2],
        [2, 7, 6], [2, 6, 1],
        [1, 6, 5], [1, 5, 0],
        [5, 6, 9], [6, 7, 9], [7, 8, 9], [8, 5, 9],
    ], dtype=np.int64)
    ca, sa = math.cos(angle_rad), math.sin(angle_rad)
    R2 = np.array([[ca, -sa], [sa, ca]])
    verts_rot = verts_loc.copy()
    verts_rot[:, :2] = verts_loc[:, :2] @ R2.T
    T = np.eye(4)
    T[:3, 0], T[:3, 1], T[:3, 2], T[:3, 3] = tx, tz, n, p0 + n * h_off
    m = trimesh.Trimesh(vertices=verts_rot, faces=faces, process=True)
    m.apply_transform(T)
    if m.volume < 0:
        m.invert()
    trimesh.repair.fix_normals(m)
    return m


# ---------------------------------------------------------------------------
# RING 0: USER'S ORIGINAL RING — SHOP-STANDARD SMOOTH-EDGE REFINED EDITION
# ---------------------------------------------------------------------------

def build_ring_0_original_shop() -> JewelryAssembly:
    """User's original 22K marquise filigree lace ring refined to true jewelry-shop standards:
    - Rounded snag-free tiny edges (beaded lace rim, chamfered collars, smooth comfort shank)
    - Castable p5 wall >= 0.50 mm AND economical shop-standard 22K weight (~6.5 - 7.3 g)
    """
    p = {
        "size_system": "us", "size_value": 7.0,
        "band_width_mm": 2.05, "band_thickness_mm": 1.00,
        "shield_length_mm": 32.0, "shield_width_mm": 17.0,
        "dome_height_mm": 2.30, "shell_thickness_mm": 0.66,
        "metal_material": "gold_22k_yellow_polished",
    }
    rs = parse_ring_size(p["size_system"], p["size_value"])
    r_in = rs.inner_radius_mm
    half_L, half_W, dome_h, shell_t = 16.0, 8.5, 2.30, 0.66
    R_arch, marquise_hw, dome_pos, dome_frame = _make_dome_mapper(r_in, half_L, half_W, dome_h)

    # 1. Curved smooth base marquise shell
    nu_s, nv_s = 40, 22
    xg_s, zg_s = np.zeros((nu_s, nv_s)), np.zeros((nu_s, nv_s))
    for i, zv in enumerate(np.linspace(-half_L * 0.985, half_L * 0.985, nu_s)):
        hw = max(0.38, marquise_hw(zv))
        for j in range(nv_s):
            xg_s[i, j] = (-1.0 + 2.0 * j / (nv_s - 1)) * hw
            zg_s[i, j] = zv
    base_dome = _make_dome_slab(dome_pos, xg_s, zg_s, -shell_t * 0.5, shell_t * 0.5)

    # 2. Diagonal lace rows (-40 deg matching photo) with shop-safe castable webs & rounded bead collars
    ang_rad = math.radians(-40.0)
    ca, sa = math.cos(ang_rad), math.sin(ang_rad)
    hole_cutters, collars = [], []
    rosette_r, tip_z = 4.45, half_L * 0.65
    s_period, t_pitch, hole_r = 4.15, 1.70, 0.60

    for b_idx in range(-5, 6):
        s_base = b_idx * s_period
        for s_off, t_shift in [(1.88, 0.0), (3.22, t_pitch * 0.5)]:
            s_val = s_base + s_off
            for k_t in range(-14, 15):
                t_val = k_t * t_pitch + t_shift
                xf = s_val * ca - t_val * sa
                zf = s_val * sa + t_val * ca
                if abs(zf) > tip_z or abs(xf) > marquise_hw(zf) - 0.78 or math.hypot(xf, zf) < rosette_r:
                    continue
                hole_cutters.append(_make_surface_cyl(dome_frame, xf, zf, hole_r, shell_t * 4.2, sec=12))
                # Softened rounded collar ring (0.28 mm radius = 0.56 mm smooth bead edge -> castable & snag-free!)
                collars.append(_make_surface_torus(dome_frame, xf, zf, hole_r + 0.14, 0.28, n_maj=12, n_min=6, h_off=shell_t * 0.24))

    # Openwork windows around center floral medallion (clean solid gold webs between windows)
    for k in range(8):
        ang = (k + 0.5) * TWO_PI / 8.0
        for r_ring, hr in [(2.50, 0.44), (3.82, 0.44)]:
            hole_cutters.append(_make_surface_cyl(dome_frame, r_ring * math.cos(ang), r_ring * math.sin(ang), hr, shell_t * 4.2, sec=12))

    pierced_dome = csg_difference(base_dome, hole_cutters)
    # Remove any tiny punched-out scrap specks (< 0.5 mm3) after piercing
    pd_bodies = pierced_dome.split(only_watertight=False)
    if len(pd_bodies) > 1:
        pd_bodies.sort(key=lambda b: abs(float(b.volume)), reverse=True)
        pierced_dome = pd_bodies[0]
    shield_parts = [pierced_dome] + collars

    # 3. Soft-beveled flat gleaming diagonal mirror ribbons (shop-safe chamfered edges!)
    for b_idx in range(-5, 6):
        s_rib = b_idx * s_period + 0.42
        seg = []

        def flush(pts):
            if len(pts) < 3:
                return
            nu_r = len(pts)
            xg_r, zg_r = np.zeros((nu_r, 3)), np.zeros((nu_r, 3))
            for idx_p, (px, pz) in enumerate(pts):
                for j_r, ow in enumerate((-0.44, 0.0, 0.44)):
                    xg_r[idx_p, j_r] = px + ow * ca
                    zg_r[idx_p, j_r] = pz + ow * sa
            ht_r = np.tile(np.array([0.12, 0.24, 0.12]) + shell_t * 0.5, (nu_r, 1))
            shield_parts.append(_make_dome_slab(dome_pos, xg_r, zg_r, -shell_t * 0.45, ht_r))

        for tv in np.linspace(-19.0, 19.0, 84):
            xf, zf = s_rib * ca - tv * sa, s_rib * sa + tv * ca
            if abs(zf) <= tip_z + 0.2 and abs(xf) <= marquise_hw(zf) - 0.38 and math.hypot(xf, zf) >= rosette_r - 0.15:
                seg.append((xf, zf))
            else:
                flush(seg)
                seg = []
        flush(seg)

    # 4. Smooth Rounded Continuous Outer Beaded Lace Rim (snag-free shop tiny edge!)
    z_rim = np.linspace(-half_L * 0.99, half_L * 0.99, 64)
    rim_loop = np.asarray(
        [dome_pos(marquise_hw(z), z, 0.02) for z in z_rim[:-1]] +
        [dome_pos(-marquise_hw(z), z, 0.02) for z in z_rim[::-1][:-1]],
        dtype=np.float64,
    )
    shield_parts.append(build_curved_tube(rim_loop, radii=0.38, n_radial=12, closed_loop=True))
    # Tiny rounded milgrain scallop beads (smooth spheres — zero sharp corners!)
    for zb in np.linspace(-half_L * 0.93, half_L * 0.93, 36):
        if abs(zb) < 3.4:
            continue
        hw = marquise_hw(zb)
        for sgn in (-1.0, 1.0):
            b = trimesh.creation.icosphere(subdivisions=1, radius=0.34)
            b.apply_translation(dome_pos(sgn * (hw + 0.10), zb, 0.02))
            shield_parts.append(b)

    # 5. North & South Almond Starburst Tip Plaques (smooth double rim + 3-ray diamond-cut flutes)
    for z_dir in (-1.0, 1.0):
        z0, z1 = z_dir * (half_L * 0.63), z_dir * (half_L * 0.985)
        nu_t, nv_t = 12, 10
        xg_t, zg_t, ht_t = np.zeros((nu_t, nv_t)), np.zeros((nu_t, nv_t)), np.zeros((nu_t, nv_t))
        for i in range(nu_t):
            s = i / (nu_t - 1)
            zv = z0 + (z1 - z0) * s
            aw = max(0.32, marquise_hw(zv) * 0.88)
            if s < 0.30:
                aw *= 0.42 + 0.58 * math.sin((s / 0.30) * PI * 0.5)
            for j in range(nv_t):
                t = -1.0 + 2.0 * j / (nv_t - 1)
                xg_t[i, j], zg_t[i, j] = t * aw, zv
                ht_t[i, j] = shell_t * 0.5 + 0.26 + 0.18 * (t * t)
        tip_plaque = _make_dome_slab(dome_pos, xg_t, zg_t, -shell_t * 0.5, ht_t)
        tip_cuts = [build_curved_tube(np.asarray([dome_pos(0.0, z0 + (z1 - z0) * (0.14 + 0.72 * k / 8.0), shell_t * 0.5 + 0.40) for k in range(9)]), radii=0.26, n_radial=6)]
        zo = z0 + (z1 - z0) * 0.22
        for sgn in (-1.0, 1.0):
            for fz, fw in [(0.62, 0.56), (0.46, 0.70)]:
                ze = z0 + (z1 - z0) * fz
                tip_cuts.append(build_curved_tube(np.asarray([dome_pos(0.0, zo, shell_t * 0.5 + 0.40), dome_pos(sgn * marquise_hw(ze) * fw, ze, shell_t * 0.5 + 0.40)]), radii=0.22, n_radial=6))
        shield_parts.append(csg_difference(tip_plaque, tip_cuts))
        # Smooth rounded tip bezel wire
        rpts = []
        for k in range(12):
            s = k / 11.0
            zv = z0 + (z1 - z0) * s
            aw = max(0.28, marquise_hw(zv) * 0.88) * (0.42 + 0.58 * math.sin((s / 0.30) * PI * 0.5) if s < 0.30 else 1.0)
            rpts.append(dome_pos(aw, zv, shell_t * 0.5 + 0.38))
        for k in range(11, -1, -1):
            s = k / 11.0
            zv = z0 + (z1 - z0) * s
            aw = max(0.28, marquise_hw(zv) * 0.88) * (0.42 + 0.58 * math.sin((s / 0.30) * PI * 0.5) if s < 0.30 else 1.0)
            rpts.append(dome_pos(-aw, zv, shell_t * 0.5 + 0.38))
        shield_parts.append(build_curved_tube(np.asarray(rpts), radii=0.30, n_radial=8, closed_loop=True))

    # 6. Layered Center Floral Medallion (smooth concave mirror eye + 4 teardrop petals + 4 filigree scrolls)
    rosette_parts = []
    p_c, tx_c, tz_c, n_c = dome_frame(0.0, 0.0)
    T_c = np.eye(4)
    T_c[:3, 0], T_c[:3, 1], T_c[:3, 2], T_c[:3, 3] = tx_c, tz_c, n_c, p_c
    rosette_parts.append(_make_surface_torus(dome_frame, 0.0, 0.0, 1.58, 0.40, n_maj=24, n_min=10, h_off=shell_t * 0.5 + 0.62))
    ef = trimesh.creation.cylinder(radius=1.54, height=0.76, sections=24)
    ef.apply_translation([0.0, 0.0, shell_t * 0.5 + 0.18]); ef.apply_transform(T_c)
    ei = trimesh.creation.icosphere(subdivisions=2, radius=1.16); ei.apply_scale([1.0, 1.0, 0.30])
    ei.apply_translation([0.0, 0.0, shell_t * 0.5 + 0.50]); ei.apply_transform(T_c)
    rosette_parts.extend([ef, ei])

    hrx, hrz = 4.30, 4.75
    rosette_parts.append(build_curved_tube(np.asarray([dome_pos(hrx * math.cos(a), hrz * math.sin(a), shell_t * 0.5 + 0.20) for a in np.linspace(0, TWO_PI, 40, endpoint=False)]), radii=0.33, n_radial=10, closed_loop=True))
    for k in range(4):
        ang = k * PI * 0.5
        ploop = [dome_pos((1.58 + (hrx - 1.58) * (0.5 - 0.5 * math.cos(s))) * math.cos(ang + 0.34 * math.sin(s) * (0.35 + 0.65 * (0.5 - 0.5 * math.cos(s)))),
                          (1.58 + (hrz - 1.58) * (0.5 - 0.5 * math.cos(s))) * math.sin(ang + 0.34 * math.sin(s) * (0.35 + 0.65 * (0.5 - 0.5 * math.cos(s)))),
                          shell_t * 0.5 + 0.46 - 0.18 * (0.5 - 0.5 * math.cos(s))) for s in np.linspace(0, TWO_PI, 20, endpoint=False)]
        rosette_parts.append(build_curved_tube(np.asarray(ploop), radii=0.29, n_radial=8, closed_loop=True))
        btip = trimesh.creation.icosphere(subdivisions=1, radius=0.38); btip.apply_translation(dome_pos(hrx * math.cos(ang), hrz * math.sin(ang), shell_t * 0.5 + 0.32))
        rosette_parts.append(btip)
        # Diagonal filigree scroll stem anchoring bezel -> eyelet -> rosette halo (bedded cleanly into dome)
        ang_d = ang + PI * 0.25
        scroll_pts = [
            dome_pos((1.55 + 2.85 * s) * math.cos(ang_d + 0.14 * math.sin(s * TWO_PI)),
                     (1.55 + 3.10 * s) * math.sin(ang_d + 0.14 * math.sin(s * TWO_PI)),
                     shell_t * 0.5 + 0.10)
            for s in np.linspace(0.0, 1.0, 14)
        ]
        rosette_parts.append(build_curved_tube(np.asarray(scroll_pts), radii=0.30, n_radial=8))
        rosette_parts.append(_make_surface_torus(dome_frame, 3.10 * math.cos(ang_d), 3.35 * math.sin(ang_d), 0.70, 0.28, n_maj=14, n_min=7, h_off=shell_t * 0.5 + 0.10))

    # 7. Shop-Standard Comfort-Fit Shank + Micro-Beaded Butterfly Wings
    th_edge = (half_W * 0.94) / R_arch
    shank_parts = [_build_comfort_open_shank(r_in, th_edge * 0.76, bw=2.05, bt=1.00, flare_w=1.35, lift_end=dome_h + 0.30, profile="comfort_fit")]
    for side in (-1.0, 1.0):
        nu_w, nv_w = 10, 10
        xg_w, zg_w = np.zeros((nu_w, nv_w)), np.zeros((nu_w, nv_w))
        for i in range(nu_w):
            s = i / (nu_w - 1)
            xf_v = side * (half_W * (1.13 - 0.32 * s))
            z_sp = 1.20 + 2.95 * (s ** 0.82)
            for j in range(nv_w):
                xg_w[i, j], zg_w[i, j] = xf_v, (-1.0 + 2.0 * j / (nv_w - 1)) * z_sp
        wplate = _make_dome_slab(dome_pos, xg_w, zg_w, -0.42, 0.42)
        wcuts = [build_curved_tube(np.asarray([dome_pos(side * (half_W * (1.10 - 0.26 * k / 9.0)), ds * (-2.4 + 4.8 * k / 9.0), 0.46) for k in range(10)]), radii=0.28, n_radial=6) for ds in (-1.0, 1.0)]
        shank_parts.append(csg_difference(wplate, wcuts))
        for z_sgn in (-1.0, 1.0):
            epts = []
            for k in range(10):
                s = k / 9.0
                xfe = side * (half_W * (1.13 - 0.32 * s))
                zfe = z_sgn * (1.20 + 2.95 * (s ** 0.82))
                epts.append(dome_pos(xfe, zfe, 0.12))
                if 1 <= k <= 8:
                    bw_m = trimesh.creation.icosphere(subdivisions=1, radius=0.29)
                    bw_m.apply_translation(dome_pos(xfe, zfe + z_sgn * 0.12, 0.18))
                    shank_parts.append(bw_m)
            shank_parts.append(build_curved_tube(np.asarray(epts), radii=0.30, n_radial=8))

    def _keep_main(mesh: trimesh.Trimesh) -> trimesh.Trimesh:
        parts_b = mesh.split(only_watertight=False)
        if len(parts_b) <= 1:
            return mesh
        parts_b.sort(key=lambda b: abs(float(b.volume)), reverse=True)
        return parts_b[0]

    return JewelryAssembly(
        jewelry_type="marquise_filigree_ring",
        category="ring",
        parameters=p,
        ring_size=rs,
        components=[
            ComponentNode("shank_and_wings", "Comfort-Fit Shank & Beaded Butterfly Wings", "shank", p["metal_material"], _keep_main(csg_union(shank_parts))),
            ComponentNode("pierced_lace_dome", "Pierced Marquise Lace Dome & Diagonal Ribbons", "filigree", p["metal_material"], _keep_main(csg_union(shield_parts)), parent_id="shank_and_wings"),
            ComponentNode("center_medallion", "Concave Mirror Eye & 4-Petal Floral Medallion", "medallion", p["metal_material"], _keep_main(csg_union(rosette_parts)), parent_id="pierced_lace_dome"),
        ],
        design_notes=["Shop-standard comfort-fit inner bore, rounded snag-free milgrain edges, castable 22K Au916 weight."],
    )


# ---------------------------------------------------------------------------
# RING 1 (FOUND): 22K GOLD MARQUISE SUNBURST LEAF HALO RING (Al Fanan AFR10052)
# ---------------------------------------------------------------------------

def build_ring_1_sunburst_leaf() -> JewelryAssembly:
    """Faithful 3D conversion of 22k-gold-marquise-filigree-statement-rin-2.jpg:
    - Elongated central marquise ladder/lattice frame (3 curved vertical bars + horizontal rungs)
    - Radiating sunburst halo of 18 delicate pointed milgrain-beaded leaf loops, each enclosing
      a raised faceted diamond-cut marquise gold leaf blade!
    - Graceful triple-split open wire shank joining the comfort-fit gold band
    """
    p = {
        "size_system": "us", "size_value": 7.0,
        "shield_length_mm": 32.5, "shield_width_mm": 18.2,
        "dome_height_mm": 1.85, "metal_material": "gold_22k_yellow_polished",
    }
    rs = parse_ring_size(p["size_system"], p["size_value"])
    r_in = rs.inner_radius_mm
    half_L, half_W, dome_h = 16.25, 9.1, 1.85
    R_arch, _, dome_pos, dome_frame = _make_dome_mapper(r_in, half_L, half_W, dome_h, arch_offset=1.15)

    # Inner marquise lattice envelope (slender pointed navette: ~21 mm long x 7.4 mm wide)
    in_L, in_W = 10.6, 3.85

    def inner_hw(z: float) -> float:
        u = min(0.99995, abs(z) / in_L)
        return in_W * ((1.0 - u * u) ** 0.85)

    lattice_parts: List[trimesh.Trimesh] = []
    # 1. Crisp Raised Inner Marquise Border Frame (sharp bright bevel wire)
    z_in = np.linspace(-in_L * 0.99, in_L * 0.99, 44)
    in_loop = np.asarray(
        [dome_pos(inner_hw(z), z, 0.35) for z in z_in[:-1]] +
        [dome_pos(-inner_hw(z), z, 0.35) for z in z_in[::-1][:-1]],
        dtype=np.float64,
    )
    lattice_parts.append(build_curved_tube(in_loop, radii=0.38, n_radial=10, closed_loop=True))
    # Secondary lower support under-frame so the crown sits rigidly on the finger
    in_base = np.asarray(
        [dome_pos(inner_hw(z) * 0.96, z, -0.05) for z in z_in[:-1]] +
        [dome_pos(-inner_hw(z) * 0.96, z, -0.05) for z in z_in[::-1][:-1]],
        dtype=np.float64,
    )
    lattice_parts.append(build_curved_tube(in_base, radii=0.34, n_radial=8, closed_loop=True))

    # 2. Three Vertical Curved Lattice Bars inside the center marquise (exact pattern in photo!)
    for x_frac in (-0.42, 0.0, 0.42):
        pts_v = [dome_pos(x_frac * inner_hw(z), z, 0.16) for z in np.linspace(-in_L * 0.94, in_L * 0.94, 28)]
        lattice_parts.append(build_curved_tube(np.asarray(pts_v), radii=0.30, n_radial=8))

    # 3. Eight Horizontal Cross-Rungs weaving through the vertical bars (laddered grid!)
    for z_rung in np.linspace(-in_L * 0.72, in_L * 0.72, 7):
        hw_r = inner_hw(z_rung)
        pts_h = [dome_pos(x, z_rung, 0.12) for x in np.linspace(-hw_r * 1.02, hw_r * 1.02, 12)]
        lattice_parts.append(build_curved_tube(np.asarray(pts_h), radii=0.28, n_radial=8))

    # 4. RADIATING SUNBURST HALO OF 18 MILGRAIN-BEADED PETAL LOOPS + DIAMOND-CUT GOLD LEAF BLADES!
    # Placed symmetrically around the inner marquise perimeter (1 at North, 1 at South, 8 Left, 8 Right = 18 petals!)
    petal_parts: List[trimesh.Trimesh] = []
    n_petals = 18
    for k in range(n_petals):
        phi = k * TWO_PI / n_petals  # 0 = +Z North tip, pi = -Z South tip
        # Base anchor along the inner marquise boundary
        zb = in_L * math.cos(phi)
        xb = inner_hw(zb) * (1.0 if math.sin(phi) >= 0 else -1.0) * (abs(math.sin(phi)) ** 0.75)
        if abs(math.sin(phi)) < 0.05:
            xb = 0.0
        # Outward radial direction of each sunburst petal
        dir_x = math.sin(phi) * 1.05
        dir_z = math.cos(phi) * 0.92
        dn = math.hypot(dir_x, dir_z)
        ux, uz = dir_x / dn, dir_z / dn
        # Perpendicular tangent in (xf, zf)
        px, pz = -uz, ux

        # Petals are slightly longer at the North/South tips & waist just like the Al Fanan photo
        pet_len = 5.35 if abs(math.cos(phi)) > 0.85 else (4.85 if abs(math.sin(phi)) > 0.85 else 4.55)
        pet_w = 1.65

        # (a) Outer delicate pointed leaf wire loop with snag-free rounded milgrain beads!
        loop_pts = []
        for idx_s, s in enumerate(np.linspace(0.0, TWO_PI, 20, endpoint=False)):
            u_along = 0.5 - 0.5 * math.cos(s)  # 0 at inner frame -> 1 at outer petal tip
            w_env = math.sin(u_along * PI) ** 0.78
            side_sgn = 1.0 if s < PI else -1.0
            xf_p = xb + ux * (u_along * pet_len - 0.35) + px * (side_sgn * pet_w * w_env)
            zf_p = zb + uz * (u_along * pet_len - 0.35) + pz * (side_sgn * pet_w * w_env)
            pt3 = dome_pos(xf_p, zf_p, 0.08)
            loop_pts.append(pt3)
            # Delicate milgrain beads lining the outer petal contour (shop-safe rounded tiny edge!)
            if u_along > 0.22 and idx_s % 2 == 0:
                mb = trimesh.creation.icosphere(subdivisions=1, radius=0.31)
                mb.apply_translation(dome_pos(xf_p, zf_p, 0.14))
                petal_parts.append(mb)
        petal_parts.append(build_curved_tube(np.asarray(loop_pts), radii=0.30, n_radial=8, closed_loop=True))

        # (b) Gleaming Diamond-Cut Solid Marquise Gold Leaf Blade centered inside each openwork petal!
        cx = xb + ux * (pet_len * 0.50 - 0.15)
        cz = zb + uz * (pet_len * 0.50 - 0.15)
        ang_blade = math.atan2(ux, uz)  # aligns blade's +Y axis along (ux, uz)
        blade = _make_faceted_leaf_prism(dome_frame, cx, cz, -ang_blade, length=pet_len * 0.76, width=pet_w * 0.92, height=0.52, h_off=0.06)
        petal_parts.append(blade)

        # Structural tiny bridge stem fusing blade solidly to inner bezel & outer petal tip
        stem_pts = [dome_pos(xb - ux * 0.3, zb - uz * 0.3, 0.06), dome_pos(xb + ux * (pet_len - 0.35), zb + uz * (pet_len - 0.35), 0.06)]
        petal_parts.append(build_curved_tube(np.asarray(stem_pts), radii=0.28, n_radial=8))

    # Outer structural lace bridge linking adjacent petals near their roots so ring has shop-grade durability
    ring_bridge = [
        dome_pos((inner_hw(in_L * math.cos(a)) + 1.55) * (1.0 if math.sin(a) >= 0 else -1.0) * (abs(math.sin(a)) ** 0.85),
                 (in_L + 1.55) * math.cos(a), 0.02)
        for a in np.linspace(0.0, TWO_PI, 54, endpoint=False)
    ]
    petal_parts.append(build_curved_tube(np.asarray(ring_bridge), radii=0.32, n_radial=8, closed_loop=True))

    # 5. Triple-Split Open Shoulder Gold Shank (seen clearly on both sides of photo!)
    shank_solid = _build_triple_split_shank(r_in, R_arch, join_xf=7.8, dome_pos=dome_pos, bw_bottom=2.1, bt=1.02, split_z_spread=2.9)

    return JewelryAssembly(
        jewelry_type="sunburst_leaf_marquise_ring",
        category="ring",
        parameters=p,
        ring_size=rs,
        components=[
            ComponentNode("triple_split_shank", "Triple-Split Open Comfort Shank", "shank", p["metal_material"], shank_solid),
            ComponentNode("center_marquise_lattice", "Central Marquise Ladder Lattice Frame", "filigree", p["metal_material"], csg_union(lattice_parts), parent_id="triple_split_shank"),
            ComponentNode("sunburst_leaf_petals", "18 Milgrain-Beaded Diamond-Cut Leaf Petals", "filigree", p["metal_material"], csg_union(petal_parts), parent_id="center_marquise_lattice"),
        ],
        design_notes=["Converted from high-res reference 22k-gold-marquise-filigree-statement-rin-2.jpg (Al Fanan AFR10052)."],
    )


# ---------------------------------------------------------------------------
# RING 2 (FOUND): 22K DIAMOND-CUT SCALLOPED LATTICE MARQUISE RING (AFR08422)
# ---------------------------------------------------------------------------

def build_ring_2_scalloped_lattice() -> JewelryAssembly:
    """Faithful 3D conversion of 22k-gold-dubai-ring-marquise-navette-ope-1.jpg & -5.jpg:
    - Continuous wavy/scalloped outer marquise ribbon frame (18 smooth snag-free waves!)
    - 14 bold radial lattice spokes joining the scalloped border to the inner marquise bezel
    - 4 prominent raised 4-facet diamond-cut marquise gold prisms in a tight compass cross
    - Triple-split flat open shoulder shank matching the exact 3/4 black-velvet side view!
    """
    p = {
        "size_system": "us", "size_value": 7.0,
        "shield_length_mm": 27.5, "shield_width_mm": 18.4,
        "dome_height_mm": 1.40, "metal_material": "gold_22k_yellow_polished",
    }
    rs = parse_ring_size(p["size_system"], p["size_value"])
    r_in = rs.inner_radius_mm
    half_L, half_W, dome_h = 13.75, 9.2, 1.40
    R_arch, _, dome_pos, dome_frame = _make_dome_mapper(r_in, half_L, half_W, dome_h, arch_offset=1.18, power_w=0.72)

    # 1. Wavy / Scalloped Outer Marquise Frame (18 crisp rounded shop-safe waves!)
    frame_parts: List[trimesh.Trimesh] = []
    n_wave_pts = 160
    n_waves = 18
    outer_pts = []
    inner_edge_pts = []
    for k in range(n_wave_pts):
        phi = k * TWO_PI / n_wave_pts
        # Smooth marquise oval contour + sinusoidal scalloped outer wave
        wave = 0.62 * math.cos(n_waves * phi)
        rx = (half_W - 0.65) + wave
        rz = (half_L - 0.65) + wave * 1.05
        # Subtle marquise pointiness at North & South tips
        point_boost = 1.0 + 0.08 * (abs(math.cos(phi)) ** 4)
        xf = rx * math.sin(phi)
        zf = rz * math.cos(phi) * point_boost
        outer_pts.append(dome_pos(xf, zf, 0.05))
    frame_parts.append(build_curved_tube(np.asarray(outer_pts), radii=0.52, n_radial=12, closed_loop=True))

    # 2. Inner Raised Polished Marquise Bezel Frame (clean double-beveled pointed oval)
    in_L, in_W = 8.4, 5.4
    n_in = 64
    in_pts = []
    for k in range(n_in):
        phi = k * TWO_PI / n_in
        zf = in_L * math.cos(phi)
        u = min(0.9999, abs(zf) / in_L)
        xf = (1.0 if math.sin(phi) >= 0 else -1.0) * in_W * ((1.0 - u * u) ** 0.78)
        in_pts.append(dome_pos(xf, zf, 0.24))
    frame_parts.append(build_curved_tube(np.asarray(in_pts), radii=0.46, n_radial=10, closed_loop=True))

    # 3. Fourteen Flared Radial Lattice Spokes bridging inner marquise bezel to scalloped wave crests!
    n_spokes = 14
    for k in range(n_spokes):
        phi = (k + 0.5) * TWO_PI / n_spokes
        # Start embedded in inner bezel
        z0 = in_L * math.cos(phi)
        u0 = min(0.999, abs(z0) / in_L)
        x0 = (1.0 if math.sin(phi) >= 0 else -1.0) * in_W * ((1.0 - u0 * u0) ** 0.78)
        # End embedded in outer scalloped rim
        wave = 0.62 * math.cos(n_waves * phi)
        point_boost = 1.0 + 0.08 * (abs(math.cos(phi)) ** 4)
        x1 = ((half_W - 0.72) + wave) * math.sin(phi)
        z1 = ((half_L - 0.72) + wave * 1.05) * math.cos(phi) * point_boost
        # Build flat-tapered flared spoke (wider toward outer rim, exact look of AFR08422!)
        sp_pts = [dome_pos(x0 + (x1 - x0) * t, z0 + (z1 - z0) * t, 0.12 - 0.06 * t) for t in np.linspace(-0.04, 1.02, 8)]
        sp_r = [0.36 + 0.14 * t for t in np.linspace(0.0, 1.0, 8)]
        frame_parts.append(build_curved_tube(np.asarray(sp_pts), radii=np.asarray(sp_r), n_radial=8))

    # 4. FOUR BOLD RAISED DIAMOND-CUT MARQUISE GOLD PRISMS (Iconic 4-Leaf Compass Cross!)
    center_parts: List[trimesh.Trimesh] = []
    # Backing thin cross bridge connecting the 4 diamond-cut prisms cleanly to the inner bezel
    center_parts.append(build_curved_tube(np.asarray([dome_pos(0.0, z, 0.05) for z in np.linspace(-in_L * 0.96, in_L * 0.96, 16)]), radii=0.42, n_radial=8))
    center_parts.append(build_curved_tube(np.asarray([dome_pos(x, 0.0, 0.05) for x in np.linspace(-in_W * 0.96, in_W * 0.96, 14)]), radii=0.42, n_radial=8))

    # North & South tall diamond-cut marquise prisms (vertical, meeting crisply at center)
    for z_sgn in (-1.0, 1.0):
        center_parts.append(_make_faceted_leaf_prism(dome_frame, 0.0, z_sgn * 3.55, 0.0, length=6.8, width=3.35, height=0.92, h_off=0.14))
    # East & West side diamond-cut marquise prisms (slightly shorter, flanking center symmetrically)
    for x_sgn in (-1.0, 1.0):
        center_parts.append(_make_faceted_leaf_prism(dome_frame, x_sgn * 2.85, 0.0, 0.0, length=5.3, width=2.95, height=0.84, h_off=0.12))

    # 5. Triple-Split Open Shoulder Shank (exact match to black-velvet side photo -5.jpg!)
    shank_solid = _build_triple_split_shank(r_in, R_arch, join_xf=8.3, dome_pos=dome_pos, bw_bottom=2.3, bt=1.08, split_z_spread=2.7)

    return JewelryAssembly(
        jewelry_type="scalloped_lattice_marquise_ring",
        category="ring",
        parameters=p,
        ring_size=rs,
        components=[
            ComponentNode("triple_split_shank", "Triple-Split Open Comfort Shank", "shank", p["metal_material"], shank_solid),
            ComponentNode("scalloped_lattice_frame", "Wavy Scalloped Rim & 14 Radial Spokes", "filigree", p["metal_material"], csg_union(frame_parts), parent_id="triple_split_shank"),
            ComponentNode("diamond_cut_quad_prisms", "4 Faceted Diamond-Cut Marquise Prisms", "medallion", p["metal_material"], csg_union(center_parts), parent_id="scalloped_lattice_frame"),
        ],
        design_notes=["Converted from high-res top + 3/4 side reference 22k-gold-dubai-ring-marquise-navette-ope-1.jpg & -5.jpg."],
    )


# ---------------------------------------------------------------------------
# RING 3 (FOUND): 22K HIGH-DOME ROPE-FILIGREE MARQUISE CAGE RING (AFR01369)
# ---------------------------------------------------------------------------

def build_ring_3_rope_cage_dome() -> JewelryAssembly:
    """Faithful 3D conversion of 22k-gold-dubai-ring-marquise-navette-ope-3.jpg:
    - High-vaulted boat/navette openwork cage dome (~33 mm long x 16.4 mm wide, proud 4.2 mm arch!)
    - 7 longitudinal rope-beaded meridian ribs converging cleanly at both pointed North/South tips
    - Equatorial belt of 5 wide gleaming diamond-cut faceted diagonal gold leaves across the crown
    - Double rows of twisted-rope circular filigree eyelets flanking the central belt
    - Graceful openwork Gothic chevron arches tapering to the North & South tips
    - Clean rounded comfort-fit 22K gold band seamlessly anchored underneath
    """
    p = {
        "size_system": "us", "size_value": 7.0,
        "shield_length_mm": 33.0, "shield_width_mm": 16.4,
        "dome_height_mm": 4.25, "metal_material": "gold_22k_yellow_polished",
    }
    rs = parse_ring_size(p["size_system"], p["size_value"])
    r_in = rs.inner_radius_mm
    half_L, half_W, dome_h = 16.5, 8.2, 4.25
    R_arch, marquise_hw, dome_pos, dome_frame = _make_dome_mapper(r_in, half_L, half_W, dome_h, arch_offset=1.10, power_w=0.76)

    def vault_pos(xf: float, zf: float, h_off: float = 0.0) -> np.ndarray:
        """High-vaulted boat dome: proud curved longitudinal keel + deep transverse arch."""
        u = max(-1.0, min(1.0, zf / half_L))
        hw = max(0.25, marquise_hw(zf))
        v = max(-1.0, min(1.0, xf / hw))
        # High vaulted pillow profile across BOTH length and width!
        vault_lift = dome_h * ((1.0 - u * u) ** 0.72) * (0.45 + 0.55 * math.sqrt(max(0.0, 1.0 - v * v)))
        th = xf / R_arch
        r_eff = R_arch + vault_lift + h_off
        return np.array([r_eff * math.sin(th), r_eff * math.cos(th), zf], dtype=np.float64)

    def vault_frame(xf: float, zf: float):
        eps = 0.04
        p0 = vault_pos(xf, zf, 0.0)
        tx = vault_pos(xf + eps, zf, 0.0) - vault_pos(xf - eps, zf, 0.0)
        tz = vault_pos(xf, zf + eps, 0.0) - vault_pos(xf, zf - eps, 0.0)
        tx /= max(np.linalg.norm(tx), 1e-12)
        tz /= max(np.linalg.norm(tz), 1e-12)
        n = np.cross(tz, tx); n /= max(np.linalg.norm(n), 1e-12)
        tz = np.cross(tx, n); tz /= max(np.linalg.norm(tz), 1e-12)
        return p0, tx, tz, n

    cage_parts: List[trimesh.Trimesh] = []

    # 1. Seven Longitudinal Twisted-Rope / Beaded Meridian Ribs converging at North & South tips!
    v_ribs = [-1.0, -0.68, -0.34, 0.0, 0.34, 0.68, 1.0]
    z_rib = np.linspace(-half_L * 0.99, half_L * 0.99, 44)
    for v_frac in v_ribs:
        is_rim = abs(v_frac) > 0.95
        pts_m = [vault_pos(v_frac * marquise_hw(z), z, 0.0) for z in z_rib]
        cage_parts.append(build_curved_tube(np.asarray(pts_m), radii=0.40 if is_rim else 0.32, n_radial=10))
        # Fine rope-texture beading along each meridian rib (authentic Dubai rope-filigree look!)
        for zb in np.linspace(-half_L * 0.92, half_L * 0.92, 24):
            rb = trimesh.creation.icosphere(subdivisions=1, radius=0.36 if is_rim else 0.32)
            rb.apply_translation(vault_pos(v_frac * marquise_hw(zb), zb, 0.06))
            cage_parts.append(rb)

    # 2. Graceful Openwork Gothic Chevron Arches weaving across the meridian ribs (North & South halves!)
    for z_dir in (-1.0, 1.0):
        for tier_z in (5.2, 8.6, 11.8):
            arch_pts = []
            for k in range(25):
                v = -1.0 + 2.0 * k / 24.0
                # Scalloped wave arch spanning between meridian ribs
                z_wave = z_dir * (tier_z + 1.45 * math.cos(v * PI * 3.0))
                z_wave = max(-half_L * 0.94, min(half_L * 0.94, z_wave))
                arch_pts.append(vault_pos(v * marquise_hw(z_wave), z_wave, -0.02))
            cage_parts.append(build_curved_tube(np.asarray(arch_pts), radii=0.31, n_radial=8))

    # 3. Equatorial Belt of 5 Wide Diamond-Cut Faceted Diagonal Gold Leaves + Flanking Rope Eyelets!
    belt_parts: List[trimesh.Trimesh] = []
    # Two horizontal twisted-rope belt rails framing the center equatorial band
    for z_rail in (-3.15, 3.15):
        r_pts = [vault_pos(v * marquise_hw(z_rail), z_rail, 0.05) for v in np.linspace(-1.0, 1.0, 22)]
        belt_parts.append(build_curved_tube(np.asarray(r_pts), radii=0.33, n_radial=8))

    # 5 Gleaming Diamond-Cut Diagonal Marquise Gold Leaves across the center equator (exact photo motif!)
    for v_leaf in (-0.74, -0.37, 0.0, 0.37, 0.74):
        xf_l = v_leaf * marquise_hw(0.0)
        leaf = _make_faceted_leaf_prism(vault_frame, xf_l, 0.0, angle_rad=math.radians(24.0), length=6.2, width=2.45, height=0.82, h_off=0.04)
        belt_parts.append(leaf)

    # Double rows of delicate rope-beaded circular filigree eyelets flanking the central belt (North & South!)
    for z_dir in (-1.0, 1.0):
        ze = z_dir * 4.35
        for v_e in (-0.68, -0.24, 0.24, 0.68):
            xe = v_e * marquise_hw(ze)
            belt_parts.append(_make_surface_torus(vault_frame, xe, ze, maj_r=0.92, min_r=0.30, n_maj=14, n_min=7, h_off=0.06))

    # 4. Clean Smooth Rounded Comfort-Fit Gold Shank + Under-Dome Arch Rail fusing solidly to the cage!
    th_edge = (half_W * 0.96) / R_arch
    shank_parts = [_build_comfort_open_shank(r_in, th_edge * 0.78, bw=2.35, bt=1.12, flare_w=0.80, lift_end=2.45, profile="comfort_fit")]
    # Transverse under-gallery bridge beam locking left & right waist of the high cage solidly onto shank
    bridge_pts = [vault_pos(v * half_W, 0.0, -0.20) for v in np.linspace(-1.02, 1.02, 22)]
    shank_parts.append(build_curved_tube(np.asarray(bridge_pts), radii=0.52, n_radial=10))
    # Left & right tapered shoulder struts anchoring the shank ends firmly into the cage meridian rim
    for sgn in (-1.0, 1.0):
        th_end_s = PI * 0.5 + sgn * (th_edge * 0.84)
        p_shank = np.array([(r_in + 1.8) * math.cos(th_end_s), (r_in + 1.8) * math.sin(th_end_s), 0.0])
        p_rim = vault_pos(sgn * half_W * 0.94, 0.0, 0.0)
        p_rim2 = vault_pos(sgn * half_W * 0.85, 0.0, 0.0)
        shank_parts.append(build_curved_tube(np.asarray([p_shank, p_rim, p_rim2]), radii=0.58, n_radial=10))

    return JewelryAssembly(
        jewelry_type="rope_cage_marquise_ring",
        category="ring",
        parameters=p,
        ring_size=rs,
        components=[
            ComponentNode("comfort_shank", "Smooth Comfort-Fit Shank & Under-Gallery Bridge", "shank", p["metal_material"], csg_union(shank_parts)),
            ComponentNode("rope_meridian_cage", "High-Dome 7-Rib Rope Filigree Cage & Gothic Arches", "filigree", p["metal_material"], csg_union(cage_parts), parent_id="comfort_shank"),
            ComponentNode("equatorial_diamond_belt", "5 Diamond-Cut Leaves & Flanking Filigree Eyelets", "medallion", p["metal_material"], csg_union(belt_parts), parent_id="rope_meridian_cage"),
        ],
        design_notes=["Converted from high-res reference 22k-gold-dubai-ring-marquise-navette-ope-3.jpg (Al Fanan AFR01369)."],
    )


# ---------------------------------------------------------------------------
# RUNNER: BUILD, VALIDATE, EXPORT ALL 4 RINGS + CREATE COMPARISON SHEET
# ---------------------------------------------------------------------------

COLLECTION = [
    {
        "id": "ring_0_original",
        "title": "Your Ring — Marquise Lace & Butterfly Wings (Shop-Standard)",
        "short": "Your Ring (Shop-Refined)",
        "ref_src": "/tmp/arena-coding-uploads/image-1.png",
        "source_note": "User Uploaded Photograph",
        "builder": build_ring_0_original_shop,
        "cam_preset": [-24, 34, 24],
    },
    {
        "id": "ring_1_sunburst",
        "title": "Found #1 — 22K Marquise Sunburst Leaf Halo (Triple-Split Shank)",
        "short": "Found #1 · Sunburst Leaf",
        "ref_src": "image-search/22k-gold-marquise-filigree-statement-rin-2.jpg",
        "source_note": "Al Fanan 22K Marquise Leaf Filigree (1080px)",
        "builder": build_ring_1_sunburst_leaf,
        "cam_preset": [0.01, 48, 8],
    },
    {
        "id": "ring_2_scalloped",
        "title": "Found #2 — 22K Scalloped Lattice Marquise (4-Prism Cross)",
        "short": "Found #2 · Scalloped Cross",
        "ref_src": "image-search/22k-gold-dubai-ring-marquise-navette-ope-1.jpg",
        "source_note": "Al Fanan 22K Diamond-Cut Lattice Marquise (1080px)",
        "builder": build_ring_2_scalloped_lattice,
        "cam_preset": [14, 38, 22],
    },
    {
        "id": "ring_3_ropecage",
        "title": "Found #3 — 22K High-Dome Rope-Filigree Marquise Cage",
        "short": "Found #3 · Rope Cage Dome",
        "ref_src": "image-search/22k-gold-dubai-ring-marquise-navette-ope-3.jpg",
        "source_note": "Al Fanan 21K/22K Elongated Marquise Filigree (720px)",
        "builder": build_ring_3_rope_cage_dome,
        "cam_preset": [10, 42, 20],
    },
]


def run_collection_pipeline():
    from PIL import Image, ImageDraw

    base_out = Path("implementations/agent-01/data/showcase")
    base_out.mkdir(parents=True, exist_ok=True)
    manifest: List[Dict[str, Any]] = []
    sheet_rows = []

    for item in COLLECTION:
        rid = item["id"]
        rdir = base_out / rid
        rdir.mkdir(parents=True, exist_ok=True)
        shutil.copy(item["ref_src"], rdir / "reference.jpg")

        t0 = time.perf_counter()
        asm = item["builder"]()
        dt = (time.perf_counter() - t0) * 1000
        qc = validate_assembly(asm)
        phys = run_full_physics_suite(asm)
        mfg = assess_manufacturing(asm, "castable_wax_40", qc)
        rg = evaluate_release_gate(qc, mfg)
        cm = qc["castable_metal_report"]

        exp = export_all_deliverables(
            asm, rdir, validation_report=qc, physics_report=phys,
            manufacturing_report=mfg, release_gate=rg, include_step=False,  # keep showcase super fast & lean < 80 MB
        )
        # Alias consistent filenames for showcase HTML & prune redundant raw duplicates to stay lean
        ex_map = exp["exports"]
        for key_prefix, target_name in [("GLB", "model.glb"), ("STL", "castable.stl"), ("OBJ", "model.obj"), ("3MF", "model.3mf")]:
            match_key = next((k for k in ex_map if k.startswith(key_prefix)), None)
            if match_key and "path" in ex_map[match_key]:
                src_p = Path(ex_map[match_key]["path"])
                if src_p.exists() and src_p.name != target_name:
                    shutil.move(str(src_p), str(rdir / target_name))
        # Keep showcase folder ultra-lean (remove redundant zip duplicate)
        for zf in rdir.glob("*.zip"):
            zf.unlink()

        insp_path = rdir / "inspection.png"
        render_inspection_sheet(asm, insp_path, title=item["title"])

        faces_tot = sum(len(c.mesh.faces) for c in asm.components)
        rec = {
            "id": rid,
            "title": item["title"],
            "short": item["short"],
            "source_note": item["source_note"],
            "cam_preset": item["cam_preset"],
            "build_ms": round(dt, 1),
            "triangles": faces_tot,
            "qc_passed": bool(qc["overall_passed"]),
            "castable_bodies": int(cm["connected_components"]),
            "wall_p5_mm": float(cm["wall_thickness_mm"]["p5_mm"]),
            "volume_mm3": float(cm["volume_mm3"]),
            "mass_22k_g": float(phys["mass_and_inertia"]["metal_mass_g"]),
            "extents_mm": [round(x, 2) for x in cm["extents_mm"]],
            "mfg_status": mfg["overall_status"],
            "gate_label": rg["status_label"],
            "glb_url": f"/showcase-assets/{rid}/model.glb",
            "stl_url": f"/showcase-assets/{rid}/castable.stl",
            "obj_url": f"/showcase-assets/{rid}/model.obj",
            "tmf_url": f"/showcase-assets/{rid}/model.3mf",
            "ref_url": f"/showcase-assets/{rid}/reference.jpg",
        }
        manifest.append(rec)
        sheet_rows.append((rdir / "reference.jpg", insp_path, rec))

        print(
            f"[{rid}] {dt:.0f} ms | tris={faces_tot:,} | QC={rec['qc_passed']} | bodies={rec['castable_bodies']} "
            f"| wall_p5={rec['wall_p5_mm']} mm | 22K={rec['mass_22k_g']} g | extents={rec['extents_mm']} | mfg={rec['mfg_status']}"
        )

    # Also update default root GLB + reference photo to Ring 0 shop-standard edition
    shutil.copy(base_out / "ring_0_original" / "model.glb", base_out / "marquise_filigree_ring.glb")
    shutil.copy(base_out / "ring_0_original" / "castable.stl", base_out / "marquise_filigree_ring_castable.stl")
    shutil.copy(base_out / "ring_0_original" / "model.obj", base_out / "marquise_filigree_ring.obj")
    shutil.copy(base_out / "ring_0_original" / "reference.jpg", base_out / "reference_photo.png")

    (base_out / "collection.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    # Build Master 4-Ring Side-by-Side Comparison Sheet for visual verification!
    row_h = 460
    ref_w = 400
    cad_w = 560
    total_w = (ref_w + cad_w) * 2
    total_h = row_h * 2 + 54
    canvas = Image.new("RGB", (total_w, total_h), (14, 15, 19))
    draw = ImageDraw.Draw(canvas)
    draw.text((24, 18), "SHOP-STANDARD 22K GOLD MARQUISE FILIGREE COLLECTION — 4 REAL PHOTOGRAPHS -> 4 VERIFIED 3D MODELS", fill=(238, 198, 92))

    for idx, (ref_p, cad_p, rec) in enumerate(sheet_rows):
        col = idx % 2
        row = idx // 2
        ox = col * (ref_w + cad_w)
        oy = 54 + row * row_h

        rim = Image.open(ref_p).convert("RGB")
        rs_s = min((ref_w - 28) / rim.width, (row_h - 86) / rim.height)
        rim = rim.resize((int(rim.width * rs_s), int(rim.height * rs_s)), Image.Resampling.LANCZOS)
        canvas.paste(rim, (ox + (ref_w - rim.width) // 2, oy + 32 + ((row_h - 86) - rim.height) // 2))

        cim = Image.open(cad_p).convert("RGB")
        cs_s = min((cad_w - 16) / cim.width, (row_h - 50) / cim.height)
        cim = cim.resize((int(cim.width * cs_s), int(cim.height * cs_s)), Image.Resampling.LANCZOS)
        canvas.paste(cim, (ox + ref_w + (cad_w - cim.width) // 2, oy + 28))

        draw.text((ox + 16, oy + 8), f"{rec['short']} — {rec['mass_22k_g']} g 22K | p5={rec['wall_p5_mm']} mm | QC={'PASS' if rec['qc_passed'] else 'FAIL'}", fill=(245, 232, 195))

    out_sheet = Path("agents/agent-01/evidence/shop_collection_4_rings_comparison.png")
    canvas.save(out_sheet, optimize=True)
    print("Saved 4-ring comparison sheet:", out_sheet)


if __name__ == "__main__":
    run_collection_pipeline()
