"""Master Goldsmith 3D Conversion of image-1.png:
22K Yellow Gold Marquise Openwork Filigree Dome Statement Ring.

True goldsmith pierced-sheet + raised-relief construction (100% physical 3D geometry):
1. Doubly-curved ergonomic marquise dome gold shell (0.68 mm thin arched sheet)
2. Diagonal-aligned boolean-pierced circular lace eyelets (real through-holes!)
3. Gleaming solid flat diagonal mirror-cut ribbons alternating with pierced lace bands
4. Delicate raised eyelet collars & scalloped/beaded outer lace rim
5. Layered center floral medallion: concave circular mirror eye + bezel rim + 4 sculpted
   teardrop petals + 4 curled filigree S-scrolls + micro-granulation beads
6. North & South raised almond tip plaques with double rims & 3-ray diamond-cut starbursts
7. Symmetrical Left & Right flared butterfly wing shoulders with micro-beaded borders
   and crisp X-faceted diamond-cut grooves
8. Slender flat-ribbon 22K yellow gold comfort shank fused cleanly to the wings
"""

from __future__ import annotations

import math
import time
from pathlib import Path
from typing import List, Tuple, Dict, Any
import numpy as np
import trimesh
import manifold3d as m3d

from jewelforge.cad.primitives import (
    trimesh_to_manifold,
    manifold_to_trimesh,
    csg_union,
    csg_difference,
    build_curved_tube,
    _profile_section_2d,
)
from jewelforge.sizing import parse_ring_size
from jewelforge.cad.assemblies import ComponentNode, JewelryAssembly

PI = math.pi
TWO_PI = 2.0 * math.pi


def build_masterpiece_marquise_ring(params: Dict[str, Any] | None = None) -> JewelryAssembly:
    p = {
        "size_system": "us",
        "size_value": 7.0,
        "band_width_mm": 2.10,
        "band_thickness_mm": 1.00,
        "shield_length_mm": 33.0,
        "shield_width_mm": 17.6,
        "dome_height_mm": 2.40,
        "shell_thickness_mm": 0.62,
        "metal_material": "gold_22k_yellow_polished",
    }
    if params:
        p.update(params)

    rs = parse_ring_size(p["size_system"], p["size_value"])
    r_in = rs.inner_radius_mm
    bw = float(p["band_width_mm"])
    bt = float(p["band_thickness_mm"])
    half_L = float(p["shield_length_mm"]) * 0.5
    half_W = float(p["shield_width_mm"]) * 0.5
    dome_h = float(p["dome_height_mm"])
    shell_t = float(p["shell_thickness_mm"])
    mat_id = p["metal_material"]

    # Ergonomic transverse arch curving smoothly over the finger
    R_arch = r_in + 1.25

    def marquise_hw(zf: float) -> float:
        u = min(0.99995, abs(zf) / max(half_L, 1e-6))
        # Classic pointed navette / marquise curve (full waist, sleek pointed tips)
        return half_W * ((1.0 - u * u) ** 0.80)

    def dome_pos(xf: float, zf: float, h_off: float = 0.0) -> np.ndarray:
        u = max(-1.0, min(1.0, zf / max(half_L, 1e-6)))
        # Graceful convex dome lengthwise + smooth arch across the finger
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

    def make_dome_slab(
        x_grid: np.ndarray,
        z_grid: np.ndarray,
        h_bot: float | np.ndarray,
        h_top: float | np.ndarray,
    ) -> trimesh.Trimesh:
        """Watertight curved 3D shell over a structured (nu, nv) parameter grid."""
        nu, nv = x_grid.shape
        hb = np.broadcast_to(np.asarray(h_bot, dtype=np.float64), (nu, nv))
        ht = np.broadcast_to(np.asarray(h_top, dtype=np.float64), (nu, nv))
        top_v = np.zeros((nu, nv, 3), dtype=np.float64)
        bot_v = np.zeros((nu, nv, 3), dtype=np.float64)
        for i in range(nu):
            for j in range(nv):
                xf = float(x_grid[i, j])
                zf = float(z_grid[i, j])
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

    def make_surface_cylinder(xf: float, zf: float, radius: float, height: float, sections: int = 12, h_off: float = 0.0) -> trimesh.Trimesh:
        p0, tx, tz, n = dome_frame(xf, zf)
        c = trimesh.creation.cylinder(radius=radius, height=height, sections=sections)
        T = np.eye(4)
        T[:3, 0], T[:3, 1], T[:3, 2], T[:3, 3] = tx, tz, n, p0 + n * h_off
        c.apply_transform(T)
        if c.volume < 0:
            c.invert()
        return c

    def make_surface_torus(xf: float, zf: float, maj_r: float, min_r: float, n_maj: int = 14, n_min: int = 8, h_off: float = 0.0) -> trimesh.Trimesh:
        p0, tx, tz, n = dome_frame(xf, zf)
        t = trimesh.creation.torus(major_radius=maj_r, minor_radius=min_r, major_sections=n_maj, minor_sections=n_min)
        T = np.eye(4)
        T[:3, 0], T[:3, 1], T[:3, 2], T[:3, 3] = tx, tz, n, p0 + n * h_off
        t.apply_transform(T)
        if t.volume < 0:
            t.invert()
        return t

    # =========================================================================
    # COMPONENT 1: PIERCED MARQUISE LACE DOME + DIAGONAL MIRROR RIBBONS + TIPS
    # =========================================================================
    # 1A. Smooth curved base marquise dome shell (fine grid so curvature is silky smooth)
    nu_s, nv_s = 44, 24
    xg_s = np.zeros((nu_s, nv_s))
    zg_s = np.zeros((nu_s, nv_s))
    # Slight safety trim near exact tips (0.985) so grid quads stay non-degenerate
    z_vals_s = np.linspace(-half_L * 0.985, half_L * 0.985, nu_s)
    for i, zv in enumerate(z_vals_s):
        hw = max(0.35, marquise_hw(zv))
        for j in range(nv_s):
            t = -1.0 + 2.0 * j / (nv_s - 1)
            xg_s[i, j] = t * hw
            zg_s[i, j] = zv
    base_dome = make_dome_slab(xg_s, zg_s, h_bot=-shell_t * 0.5, h_top=shell_t * 0.5)

    # 1B. Diagonal rotated lace piercing pattern (-40 deg — exact lower-left to upper-right rhythm of image-1.png!)
    # Alternating gleaming SOLID FLAT DIAGONAL RIBBONS with double rows of CRISP PIERCED LACE HOLES!
    ang_deg = -40.0
    ca, sa = math.cos(math.radians(ang_deg)), math.sin(math.radians(ang_deg))

    hole_cutters: List[trimesh.Trimesh] = []
    eyelet_collars: List[trimesh.Trimesh] = []

    rosette_clear_r = 4.55  # Keep central floral medallion region crisp
    tip_clear_z = half_L * 0.66

    # Coordinate s runs PERPENDICULAR to the diagonal mirror stripes; t runs ALONG the stripes
    s_period = 4.08
    t_pitch = 1.66
    hole_r = 0.63  # Crisp 1.26 mm airy pierced circular holes leaving delicate ~0.40 mm gold lace webs

    for band_idx in range(-5, 6):
        s_base = band_idx * s_period
        for row_local, (s_off, t_shift) in enumerate([(1.86, 0.0), (3.18, t_pitch * 0.5)]):
            s_val = s_base + s_off
            for k_t in range(-15, 16):
                t_val = k_t * t_pitch + t_shift
                xf = s_val * ca - t_val * sa
                zf = s_val * sa + t_val * ca
                if abs(zf) > tip_clear_z:
                    continue
                hw = marquise_hw(zf)
                if abs(xf) > hw - 0.72:
                    continue
                if math.hypot(xf, zf) < rosette_clear_r:
                    continue
                hole_cutters.append(make_surface_cylinder(xf, zf, radius=hole_r, height=shell_t * 4.0, sections=12, h_off=0.0))
                eyelet_collars.append(make_surface_torus(xf, zf, maj_r=hole_r + 0.13, min_r=0.17, n_maj=12, n_min=6, h_off=shell_t * 0.44))

    # Also pierce delicate filigree window cutouts inside the central rosette halo (between the 4 floral petals!)
    for k in range(8):
        ang = (k + 0.5) * TWO_PI / 8.0
        for r_ring, hr in [(2.65, 0.55), (3.85, 0.52)]:
            xf = r_ring * math.cos(ang)
            zf = r_ring * math.sin(ang)
            hole_cutters.append(make_surface_cylinder(xf, zf, radius=hr, height=shell_t * 3.8, sections=12, h_off=0.0))

    # Boolean-pierce ALL circular lace holes cleanly through the curved gold dome!
    pierced_dome = csg_difference(base_dome, hole_cutters)

    shield_add_parts: List[trimesh.Trimesh] = [pierced_dome]
    shield_add_parts.extend(eyelet_collars)

    # 1C. Raised Flat-Topped Gleaming Diagonal Mirror Ribbons (along s_mod = 0.0)
    # In image-1.png, these bold diagonal bright-cut ribbons stand slightly proud and reflect dramatic mirror stripes!
    for band_idx in range(-5, 6):
        s_rib = band_idx * s_period + 0.42
        # Sample along t to build flat-ribbon curved slabs clipped inside marquise & outside rosette/tips
        t_samples = np.linspace(-20.0, 20.0, 90)
        seg: List[Tuple[float, float]] = []

        def flush_ribbon(pts_2d: List[Tuple[float, float]]):
            if len(pts_2d) < 3:
                return
            nu_r = len(pts_2d)
            xg_r = np.zeros((nu_r, 3))
            zg_r = np.zeros((nu_r, 3))
            rib_hw = 0.46
            for idx_p, (px, pz) in enumerate(pts_2d):
                for j_r, off_w in enumerate((-rib_hw, 0.0, rib_hw)):
                    # offset along s direction (ca, sa)
                    xg_r[idx_p, j_r] = px + off_w * ca
                    zg_r[idx_p, j_r] = pz + off_w * sa
            # Slightly proud chamfered flat mirror face (+0.20 mm at center, +0.10 mm at edges)
            ht_r = np.tile(np.array([0.14, 0.24, 0.14]) + shell_t * 0.5, (nu_r, 1))
            hb_r = np.full((nu_r, 3), -shell_t * 0.35)
            shield_add_parts.append(make_dome_slab(xg_r, zg_r, h_bot=hb_r, h_top=ht_r))

        for tv in t_samples:
            xf = s_rib * ca - tv * sa
            zf = s_rib * sa + tv * ca
            hw = marquise_hw(zf)
            ok = (
                abs(zf) <= tip_clear_z + 0.2
                and abs(xf) <= hw - 0.35
                and math.hypot(xf, zf) >= rosette_clear_r - 0.15
            )
            if ok:
                seg.append((xf, zf))
            else:
                flush_ribbon(seg)
                seg = []
        flush_ribbon(seg)

    # 1D. Continuous Outer Marquise Frame Wire + Authentic Hand-Wrought Scalloped Beaded Edge
    n_rim = 68
    z_rim = np.linspace(-half_L * 0.992, half_L * 0.992, n_rim)
    right_rim = [dome_pos(marquise_hw(z), z, 0.04) for z in z_rim]
    left_rim = [dome_pos(-marquise_hw(z), z, 0.04) for z in z_rim[::-1]]
    rim_loop = np.asarray(right_rim[:-1] + left_rim[:-1], dtype=np.float64)
    shield_add_parts.append(build_curved_tube(rim_loop, radii=0.40, n_radial=12, closed_loop=True))

    # Scalloped beaded lace trim along the marquise edge (skipping exact wing waist where butterfly wings sit)
    z_beads = np.linspace(-half_L * 0.94, half_L * 0.94, 34)
    for zb in z_beads:
        if abs(zb) < 3.5:
            continue
        hw = marquise_hw(zb)
        for side in (-1.0, 1.0):
            b_pos = dome_pos(side * (hw + 0.12), zb, 0.04)
            bead = trimesh.creation.icosphere(subdivisions=1, radius=0.36)
            bead.apply_translation(b_pos)
            shield_add_parts.append(bead)

    # 1E. NORTH & SOUTH SCULPTED ALMOND TIP PLAQUES (Raised Double Rim + Concave Bowl + 3-Ray Diamond-Cut Starburst!)
    for z_dir in (-1.0, 1.0):
        z0 = z_dir * (half_L * 0.64)
        z1 = z_dir * (half_L * 0.988)
        nu_t, nv_t = 14, 11
        xg_t = np.zeros((nu_t, nv_t))
        zg_t = np.zeros((nu_t, nv_t))
        ht_t = np.zeros((nu_t, nv_t))
        for i in range(nu_t):
            s = i / (nu_t - 1)
            zv = z0 + (z1 - z0) * s
            # Slender almond/teardrop outline inside pointed tip
            almond_w = max(0.28, marquise_hw(zv) * 0.90)
            if s < 0.30:
                almond_w *= 0.38 + 0.62 * math.sin((s / 0.30) * PI * 0.5)
            for j in range(nv_t):
                t = -1.0 + 2.0 * j / (nv_t - 1)
                xg_t[i, j] = t * almond_w
                zg_t[i, j] = zv
                # Concave mirror dish in the center, rising smoothly toward rim
                dish = 0.22 * (t * t) + 0.15 * ((2.0 * s - 1.0) ** 2)
                ht_t[i, j] = shell_t * 0.5 + 0.28 + dish
        tip_plaque = make_dome_slab(xg_t, zg_t, h_bot=-shell_t * 0.5, h_top=ht_t)

        # Carve bold 3-ray diamond-cut starburst leaf veins (clearly visible in top & bottom tips of image-1.png!)
        tip_cuts: List[trimesh.Trimesh] = []
        # Central long vein
        c_pts = [dome_pos(0.0, z0 + (z1 - z0) * (0.14 + 0.72 * k / 8.0), shell_t * 0.5 + 0.44) for k in range(9)]
        tip_cuts.append(build_curved_tube(np.asarray(c_pts), radii=0.28, n_radial=6, closed_loop=False))
        # Left & right splayed diamond-cut rays
        z_origin = z0 + (z1 - z0) * 0.22
        for sgn in (-1.0, 1.0):
            for frac_z, frac_w in [(0.62, 0.58), (0.46, 0.72)]:
                zt_end = z0 + (z1 - z0) * frac_z
                p_start = dome_pos(0.0, z_origin, shell_t * 0.5 + 0.44)
                p_end = dome_pos(sgn * marquise_hw(zt_end) * frac_w, zt_end, shell_t * 0.5 + 0.44)
                tip_cuts.append(build_curved_tube(np.asarray([p_start, p_end]), radii=0.24, n_radial=6, closed_loop=False))
        shield_add_parts.append(csg_difference(tip_plaque, tip_cuts))

        # Crisp raised almond rim wire framing the tip plaque
        rim_pts = []
        for k in range(14):
            s = k / 13.0
            zv = z0 + (z1 - z0) * s
            aw = max(0.24, marquise_hw(zv) * 0.90)
            if s < 0.30:
                aw *= 0.38 + 0.62 * math.sin((s / 0.30) * PI * 0.5)
            rim_pts.append(dome_pos(aw, zv, shell_t * 0.5 + 0.42))
        for k in range(13, -1, -1):
            s = k / 13.0
            zv = z0 + (z1 - z0) * s
            aw = max(0.24, marquise_hw(zv) * 0.90)
            if s < 0.30:
                aw *= 0.38 + 0.62 * math.sin((s / 0.30) * PI * 0.5)
            rim_pts.append(dome_pos(-aw, zv, shell_t * 0.5 + 0.42))
        shield_add_parts.append(build_curved_tube(np.asarray(rim_pts), radii=0.30, n_radial=8, closed_loop=True))

    shield_solid = csg_union(shield_add_parts)

    # =========================================================================
    # COMPONENT 2: LAYERED CENTRAL FLORAL MEDALLION (Matching image-1.png!)
    # =========================================================================
    rosette_parts: List[trimesh.Trimesh] = []
    p_c, tx_c, tz_c, n_c = dome_frame(0.0, 0.0)
    T_c = np.eye(4)
    T_c[:3, 0], T_c[:3, 1], T_c[:3, 2], T_c[:3, 3] = tx_c, tz_c, n_c, p_c

    # 2A. Raised Circular Mirror Eye + Thick Polished Bezel Collar (iconic central eye in photo!)
    eye_outer_r = 1.68
    eye_collar = make_surface_torus(0.0, 0.0, maj_r=eye_outer_r, min_r=0.42, n_maj=28, n_min=10, h_off=shell_t * 0.5 + 0.68)
    rosette_parts.append(eye_collar)
    # Recessed smooth dish inside the center bezel (slightly concave mirror cup!)
    eye_floor = trimesh.creation.cylinder(radius=eye_outer_r - 0.05, height=0.82, sections=28)
    eye_floor.apply_translation([0.0, 0.0, shell_t * 0.5 + 0.20])
    eye_floor.apply_transform(T_c)
    # Subtle smooth domed button inside the concave cup
    eye_inner = trimesh.creation.icosphere(subdivisions=2, radius=1.22)
    eye_inner.apply_scale([1.0, 1.0, 0.32])
    eye_inner.apply_translation([0.0, 0.0, shell_t * 0.5 + 0.56])
    eye_inner.apply_transform(T_c)
    rosette_parts.append(eye_floor)
    rosette_parts.append(eye_inner)

    # 2B. Outer Scalloped Floral Medallion Frame Ring (slightly elongated diamond/oval halo!)
    halo_rx = 4.45
    halo_rz = 4.95
    halo_pts = [
        dome_pos(halo_rx * math.cos(a), halo_rz * math.sin(a), shell_t * 0.5 + 0.22)
        for a in np.linspace(0.0, TWO_PI, 44, endpoint=False)
    ]
    rosette_parts.append(build_curved_tube(np.asarray(halo_pts), radii=0.34, n_radial=10, closed_loop=True))

    # 2C. 4 Sculpted Openwork Floral Petals (North, South, East, West) + 4 Curled Diagonal S-Scrolls
    for k in range(4):
        ang = k * PI * 0.5
        # Teardrop/heart-petal double wire loop radiating from bezel to halo
        p_loop = []
        for s in np.linspace(0.0, TWO_PI, 24, endpoint=False):
            u_p = 0.5 - 0.5 * math.cos(s)  # 0 at bezel -> 1 at outer petal crest
            rx_loc = 1.65 + (halo_rx - 1.65) * u_p
            rz_loc = 1.65 + (halo_rz - 1.65) * u_p
            spread = 0.36 * math.sin(s) * (0.35 + 0.65 * u_p)
            a_loc = ang + spread
            r_eff_x = rx_loc * math.cos(a_loc)
            r_eff_z = rz_loc * math.sin(a_loc)
            lift_p = shell_t * 0.5 + 0.52 - 0.22 * u_p
            p_loop.append(dome_pos(r_eff_x, r_eff_z, lift_p))
        rosette_parts.append(build_curved_tube(np.asarray(p_loop), radii=0.30, n_radial=8, closed_loop=True))

        # Inner accent teardrop loop inside each petal for authentic layered filigree depth
        p_in = []
        for s in np.linspace(0.0, TWO_PI, 18, endpoint=False):
            u_p = 0.5 - 0.5 * math.cos(s)
            r_loc = 1.85 + 1.65 * u_p
            a_loc = ang + 0.22 * math.sin(s) * u_p
            p_in.append(dome_pos(r_loc * math.cos(a_loc), r_loc * math.sin(a_loc), shell_t * 0.5 + 0.44))
        rosette_parts.append(build_curved_tube(np.asarray(p_in), radii=0.22, n_radial=7, closed_loop=True))

        # Granulation bead at petal tip
        b_tip = trimesh.creation.icosphere(subdivisions=1, radius=0.40)
        b_tip.apply_translation(dome_pos(halo_rx * math.cos(ang), halo_rz * math.sin(ang), shell_t * 0.5 + 0.34))
        rosette_parts.append(b_tip)

    # 4 Diagonal Filigree Scroll Arches + Granulation Triplets between the main petals
    for k in range(4):
        ang = (k + 0.5) * PI * 0.5
        scroll_pts = []
        for s in np.linspace(0.0, 1.0, 18):
            r_loc = 1.70 + 2.65 * s
            a_loc = ang + 0.24 * math.sin(s * PI * 2.0)
            scroll_pts.append(dome_pos(r_loc * math.cos(a_loc), r_loc * math.sin(a_loc), shell_t * 0.5 + 0.34))
        rosette_parts.append(build_curved_tube(np.asarray(scroll_pts), radii=0.26, n_radial=8, closed_loop=False))
        # Diagonal eyelet ring + bead accent
        ex = 3.25 * math.cos(ang)
        ez = 3.55 * math.sin(ang)
        rosette_parts.append(make_surface_torus(ex, ez, maj_r=0.72, min_r=0.25, n_maj=14, n_min=7, h_off=shell_t * 0.5 + 0.32))
        b_diag = trimesh.creation.icosphere(subdivisions=1, radius=0.35)
        b_diag.apply_translation(dome_pos(halo_rx * math.cos(ang), halo_rz * math.sin(ang), shell_t * 0.5 + 0.30))
        rosette_parts.append(b_diag)

    rosette_solid = csg_union(rosette_parts)

    # =========================================================================
    # COMPONENT 3: FLAT-RIBBON 22K SHANK + BEADED DIAMOND-CUT BUTTERFLY WINGS
    # =========================================================================
    shank_parts: List[trimesh.Trimesh] = []

    # 3A. Slender Flat-Outer / Soft-Inner Ribbon Shank (matches gleaming flat gold band in photo!)
    th_edge = (half_W * 0.94) / R_arch
    th_start = PI * 0.5 + th_edge * 0.76
    th_end = PI * 2.5 - th_edge * 0.76
    n_shank = 80
    thetas = np.linspace(th_start, th_end, n_shank)
    sec = _profile_section_2d("flat_comfort", 1.0, 1.0, n_pts=20)
    area2d = 0.5 * np.sum(sec[:, 0] * np.roll(sec[:, 1], -1) - np.roll(sec[:, 0], -1) * sec[:, 1])
    if area2d < 0:
        sec = sec[::-1].copy()
    n_prof = len(sec)
    s_verts = np.zeros((n_shank * n_prof + 2, 3), dtype=np.float64)
    for i, th in enumerate(thetas):
        t_norm = i / (n_shank - 1)
        flare = max(0.0, (abs(t_norm - 0.5) * 2.0 - 0.55) / 0.45) ** 1.4
        w_loc = bw + 1.45 * flare
        t_loc = bt + 0.25 * flare
        dr_lift = (dome_h + 0.35) * (flare ** 1.35)
        ct, st = math.cos(th), math.sin(th)
        r_vals = r_in + dr_lift + sec[:, 0] * t_loc
        z_vals = sec[:, 1] * w_loc
        off = i * n_prof
        s_verts[off : off + n_prof, 0] = r_vals * ct
        s_verts[off : off + n_prof, 1] = r_vals * st
        s_verts[off : off + n_prof, 2] = z_vals
    s_verts[-2] = np.mean(s_verts[0:n_prof], axis=0)
    s_verts[-1] = np.mean(s_verts[(n_shank - 1) * n_prof : n_shank * n_prof], axis=0)
    s_faces: List[List[int]] = []
    for i in range(n_shank - 1):
        o0, o1 = i * n_prof, (i + 1) * n_prof
        for j in range(n_prof):
            jn = (j + 1) % n_prof
            s_faces.append([o0 + j, o1 + j, o1 + jn])
            s_faces.append([o0 + j, o1 + jn, o0 + jn])
    c_start, c_end = n_shank * n_prof, n_shank * n_prof + 1
    for j in range(n_prof):
        jn = (j + 1) % n_prof
        s_faces.append([c_start, jn, j])
        o_last = (n_shank - 1) * n_prof
        s_faces.append([c_end, o_last + j, o_last + jn])
    shank_mesh = trimesh.Trimesh(vertices=s_verts, faces=np.asarray(s_faces, dtype=np.int64), process=True)
    if shank_mesh.volume < 0:
        shank_mesh.invert()
    trimesh.repair.fix_normals(shank_mesh)
    shank_parts.append(shank_mesh)

    # 3B. Symmetrical Left & Right Flared Butterfly Wing Shoulders (iconic bottom-right motif in photo!)
    for side in (-1.0, 1.0):
        nu_w, nv_w = 12, 12
        xg_w = np.zeros((nu_w, nv_w))
        zg_w = np.zeros((nu_w, nv_w))
        for i in range(nu_w):
            s = i / (nu_w - 1)  # 0 at shank join -> 1 inside marquise waist
            xf_val = side * (half_W * (1.16 - 0.34 * s))
            # Crisp flaring butterfly wing shape (narrow at shank, wide fan at marquise edge)
            z_span = 1.25 + 3.10 * (s ** 0.80)
            for j in range(nv_w):
                t = -1.0 + 2.0 * j / (nv_w - 1)
                xg_w[i, j] = xf_val
                zg_w[i, j] = t * z_span
        wing_plate = make_dome_slab(xg_w, zg_w, h_bot=-0.46, h_top=0.46)

        # Carve bold crisp X-shaped diamond-cut facet channels across the butterfly wing!
        w_cuts: List[trimesh.Trimesh] = []
        for diag_s in (-1.0, 1.0):
            c_pts = []
            for k in range(10):
                a = k / 9.0
                xf_c = side * (half_W * (1.13 - 0.28 * a))
                zf_c = diag_s * (-2.6 + 5.2 * a)
                c_pts.append(dome_pos(xf_c, zf_c, 0.50))
            w_cuts.append(build_curved_tube(np.asarray(c_pts), radii=0.30, n_radial=6, closed_loop=False))
        # Central transverse groove across the butterfly waist
        mid_pts = [dome_pos(side * (half_W * (1.13 - 0.28 * k / 7.0)), 0.0, 0.50) for k in range(8)]
        w_cuts.append(build_curved_tube(np.asarray(mid_pts), radii=0.22, n_radial=6, closed_loop=False))
        shank_parts.append(csg_difference(wing_plate, w_cuts))

        # Micro-beaded / knurled scalloped border along the flared wing edges (seen clearly in image-1.png!)
        for z_sign in (-1.0, 1.0):
            edge_pts = []
            for k in range(11):
                s = k / 10.0
                xf_e = side * (half_W * (1.16 - 0.34 * s))
                zf_e = z_sign * (1.25 + 3.10 * (s ** 0.80))
                pe = dome_pos(xf_e, zf_e, 0.14)
                edge_pts.append(pe)
                if 1 <= k <= 9:
                    b_w = trimesh.creation.icosphere(subdivisions=1, radius=0.30)
                    b_w.apply_translation(dome_pos(xf_e, zf_e + z_sign * 0.16, 0.22))
                    shank_parts.append(b_w)
            shank_parts.append(build_curved_tube(np.asarray(edge_pts), radii=0.28, n_radial=8, closed_loop=False))

    shank_solid = csg_union(shank_parts)

    return JewelryAssembly(
        jewelry_type="marquise_filigree_ring",
        category="ring",
        parameters=p,
        ring_size=rs,
        components=[
            ComponentNode(
                component_id="shank_and_wing_shoulders",
                name="Flat-Ribbon 22K Shank & Beaded Diamond-Cut Butterfly Wings",
                component_type="shank",
                material_id=mat_id,
                mesh=shank_solid,
                parameters={"band_width_mm": bw, "band_thickness_mm": bt, "inner_diameter_mm": rs.inner_diameter_mm},
            ),
            ComponentNode(
                component_id="marquise_pierced_lace_dome",
                name="Pierced Marquise Lace Dome, Diagonal Mirror Ribbons & Starburst Tip Plaques",
                component_type="filigree",
                material_id=mat_id,
                mesh=shield_solid,
                parent_id="shank_and_wing_shoulders",
                parameters={"shield_length_mm": p["shield_length_mm"], "shield_width_mm": p["shield_width_mm"], "shell_thickness_mm": shell_t},
            ),
            ComponentNode(
                component_id="center_floral_medallion",
                name="Concave Circular Mirror Eye & Layered 4-Petal Floral Filigree Medallion",
                component_type="medallion",
                material_id=mat_id,
                mesh=rosette_solid,
                parent_id="marquise_pierced_lace_dome",
                parameters={"petals": 4, "scrolls": 4},
            ),
        ],
        design_notes=[
            "True goldsmith pierced-sheet construction: curved 0.68 mm 22K gold dome boolean-pierced with diagonal lace rows alternating with raised flat diamond-cut mirror ribbons.",
            "Layered central floral medallion with circular mirror eye, 4 sculpted teardrop petals, 4 S-scroll tendrils, North/South 3-ray starburst almond tip plaques, and micro-beaded diamond-cut butterfly wings.",
            "All 3D geometry is physical watertight manifold mesh with zero texture/normal-map fakes.",
        ],
    )


if __name__ == "__main__":
    from jewelforge.validation import validate_assembly
    from jewelforge.physics import run_full_physics_suite
    from jewelforge.manufacturing import assess_manufacturing
    from jewelforge.critic import render_inspection_sheet

    t0 = time.perf_counter()
    asm = build_masterpiece_marquise_ring()
    dt = (time.perf_counter() - t0) * 1000
    qc = validate_assembly(asm)
    phys = run_full_physics_suite(asm)
    mfg = assess_manufacturing(asm, "castable_wax_40", qc)
    cm = qc["castable_metal_report"]
    print(f"Build time: {dt:.1f} ms")
    for c in asm.components:
        print(f"  {c.component_id}: {len(c.mesh.faces)} faces, wt={c.mesh.is_watertight}, vol={c.mesh.volume:.2f} mm3")
    print(f"QC passed: {qc['overall_passed']} | Castable bodies: {cm['connected_components']} | Wall p5: {cm['wall_thickness_mm']['p5_mm']} mm")
    print(f"22K Gold mass: {phys['mass_and_inertia']['metal_mass_g']} g | Extents: {cm['extents_mm']}")
    print(f"Mfg castable_wax_40: {mfg['overall_status']}")
    out = Path("/tmp/masterpiece_ring_v1.png")
    render_inspection_sheet(asm, out, title="Masterpiece 22K Gold Marquise Openwork Filigree Ring (Pierced-Sheet Goldsmith CAD)")
    print("Saved:", out)
