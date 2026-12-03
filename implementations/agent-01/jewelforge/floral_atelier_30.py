"""Atelier 3D — Master Goldsmith Slim Floral & Ornamental 30-Ring CAD Library.

Builds 30 distinct, whisper-slim, delicate floral & ornamental fine-jewelry rings
engineered to MatrixGold / RhinoArtisan / Buccellati / Van Cleef tolerances:
  - Slim, tiny floral top profiles (7.5–11.5 mm span, 0.95–1.85 mm low crown height)
  - Soft, non-bold rounded bevels & curved petal surfaces (Taubin volume-preserving
    micro-smoothing + curved dome flow — ZERO harsh boxy CAD slabs)
  - Real pierced open-air negative space ("where is not gold" stays real open air!)
  - Multi-part editable CAD hierarchy: separate named nodes (`shank`, `floral_crown`,
    `petal_details`, `micro_beads`, `gemstones`) so every metal & non-metal component
    opens cleanly separated in Rhino, MatrixGold, Blender, ZBrush, KeyShot & Fusion 360.
  - Watertight castable metal solid (`castable_bodies == 1`), featherlight 1.8–4.2 g (22K).
"""

from __future__ import annotations

import math
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np
import shapely.affinity as sa
from shapely.geometry import LineString, MultiPolygon, Point, Polygon
from shapely.ops import unary_union
import trimesh
from trimesh.smoothing import filter_taubin

from jewelforge.cad.assemblies import ComponentNode


# ═══════════════════════════════════════════════════════════════════════════════
# 1. DELICATE NON-BOLD GOLDSMITH MICRO-PRIMITIVES & PIERCED FLORAL HELPERS
# ═══════════════════════════════════════════════════════════════════════════════

def _clean_poly(geom, min_area: float = 0.04):
    if geom is None or geom.is_empty:
        return Polygon()
    g = geom.buffer(0)
    if isinstance(g, Polygon):
        return g if g.area >= min_area else Polygon()
    if isinstance(g, MultiPolygon):
        parts = [p for p in g.geoms if p.area >= min_area]
        return unary_union(parts) if parts else Polygon()
    if hasattr(g, "geoms"):
        parts = [p for p in g.geoms if isinstance(p, Polygon) and p.area >= min_area]
        return unary_union(parts) if parts else Polygon()
    return Polygon()


def _soft_petal_poly(
    length: float,
    width: float,
    offset_r: float = 0.45,
    angle_deg: float = 0.0,
    notched: bool = False,
    pointed: bool = False,
    pierced_ratio: float = 0.46,
    n_pts: int = 28,
) -> Polygon:
    """Create a graceful, tapered botanical petal with optional pierced open-air eye."""
    ts = np.linspace(0.0, 2.0 * math.pi, n_pts, endpoint=False)
    pts = []
    for t in ts:
        # Parameterize u in [0, 1] along petal length, v across width
        s = 0.5 * (1.0 - math.cos(t))  # 0 at base -> 1 at tip -> 0 at base
        side = 1.0 if math.sin(t) >= 0.0 else -1.0
        if pointed:
            profile = (math.sin(math.pi * s) ** 0.85) * (1.0 - 0.12 * s)
        else:
            profile = (math.sin(math.pi * (s ** 0.78)) ** 0.72) * (0.85 + 0.25 * math.sin(math.pi * s))
        r_len = length * s
        if notched and s > 0.78:
            # Cherry-blossom / Frivole heart-notch at petal tip
            notch = 0.16 * length * ((s - 0.78) / 0.22) ** 2 * (1.0 - min(1.0, abs(math.sin(t)) * 3.0))
            r_len -= notch
        x = offset_r + r_len
        y = side * (0.5 * width) * profile
        pts.append((x, y))

    outer = _clean_poly(Polygon(pts))
    if outer.is_empty:
        return outer

    if pierced_ratio > 0.05:
        # Real open-air pierced cutout inside the petal ("where is not gold")
        rim = max(0.32, min(width * (0.5 - pierced_ratio * 0.42), 0.52))
        hole = outer.buffer(-rim, join_style=1, quad_segs=10)
        if not hole.is_empty and hole.area > 0.14:
            outer = _clean_poly(outer.difference(hole))

    if abs(angle_deg) > 1e-6:
        outer = sa.rotate(outer, angle_deg, origin=(0.0, 0.0))
    return outer


def _leaf_poly(
    cx: float,
    cy: float,
    length: float,
    width: float,
    angle_deg: float,
    pierced: bool = True,
) -> Polygon:
    """Slim tapered botanical leaf with optional pierced center window."""
    p = _soft_petal_poly(
        length=length,
        width=width,
        offset_r=-0.5 * length,
        angle_deg=angle_deg,
        pointed=True,
        pierced_ratio=0.45 if pierced else 0.0,
        n_pts=24,
    )
    return sa.translate(p, xoff=cx, yoff=cy)


def _curved_wire_poly(pts: List[Tuple[float, float]], half_w: float = 0.26) -> Polygon:
    """Delicate rounded gold wire stroke along a smooth polyline."""
    if len(pts) < 2:
        return Polygon()
    ls = LineString(pts)
    return _clean_poly(ls.buffer(half_w, cap_style=1, join_style=1, quad_segs=10))


def _scroll_arc_pts(
    cx: float,
    cy: float,
    r0: float,
    r1: float,
    a0_deg: float,
    a1_deg: float,
    n: int = 22,
) -> List[Tuple[float, float]]:
    ang = np.linspace(math.radians(a0_deg), math.radians(a1_deg), n)
    rad = np.linspace(r0, r1, n)
    return [(cx + float(r * math.cos(a)), cy + float(r * math.sin(a))) for r, a in zip(rad, ang)]


def _micro_bezel_ring(cx: float, cy: float, r_inner: float, wall: float = 0.36) -> Polygon:
    outer = Point(cx, cy).buffer(r_inner + wall, quad_segs=18)
    inner = Point(cx, cy).buffer(max(0.25, r_inner), quad_segs=18)
    return _clean_poly(outer.difference(inner))


def _ensure_single_connected_crown(crown_poly, bridge_w: float = 0.34):
    """Ensure every delicate petal/motif connects cleanly to the floral core for 1-body castability."""
    g = _clean_poly(crown_poly)
    if g.is_empty or isinstance(g, Polygon):
        return g
    polys = sorted([p for p in g.geoms if isinstance(p, Polygon) and p.area > 0.04], key=lambda p: p.area, reverse=True)
    if not polys:
        return Polygon()
    main = polys[0]
    bridges = []
    for p in polys[1:]:
        if main.distance(p) <= 0.02:
            main = unary_union([main, p])
            continue
        # Shortest whisper-thin tie wire connecting floating motif into main flower
        c_main = main.representative_point()
        c_p = p.representative_point()
        line = LineString([(c_main.x, c_main.y), (c_p.x, c_p.y)])
        bridges.append(line.buffer(bridge_w * 0.5, cap_style=1, quad_segs=8))
        main = unary_union([main, p, bridges[-1]])
    return _clean_poly(main)


def _map_uv_to_ring(
    u: float,
    v: float,
    z_lift: float,
    r_outer: float,
    dome_h: float,
    dome_r: float,
) -> np.ndarray:
    """Wrap local floral (u, v, z_lift) softly onto the top arc of the ring band (Y=up, Z=finger axis)."""
    rad_local = math.hypot(u, v)
    t_dome = min(1.0, rad_local / max(2.0, dome_r))
    dome_z = dome_h * (math.cos(0.5 * math.pi * t_dome) ** 1.35)
    R = r_outer + dome_z + z_lift
    theta = 0.5 * math.pi + u / max(6.0, r_outer - 0.15)
    x = R * math.cos(theta)
    y = R * math.sin(theta)
    z = v
    return np.array([x, y, z], dtype=np.float64)


def _build_3d_cupped_petal_mesh(
    length: float,
    width: float,
    thickness: float,
    offset_r: float,
    angle_deg: float,
    r_outer: float,
    dome_h: float,
    dome_r: float,
    cup_lift: float = 0.28,
    z_base_lift: float = 0.14,
    center_uv: Tuple[float, float] = (0.0, 0.0),
    notched: bool = False,
) -> trimesh.Trimesh:
    """Sculpt a true 3D cupped, soft-edged, tapered flower petal (NOT a flat extruded stamp!)."""
    nu, nv = 12, 9
    us = np.linspace(0.0, 1.0, nu)
    vs = np.linspace(-1.0, 1.0, nv)
    ca = math.cos(math.radians(angle_deg))
    sa_v = math.sin(math.radians(angle_deg))
    cu0, cv0 = center_uv

    top_grid = np.zeros((nu, nv, 3), dtype=np.float64)
    bot_grid = np.zeros((nu, nv, 3), dtype=np.float64)

    for i, s in enumerate(us):
        # Soft botanical petal silhouette width
        w_env = (math.sin(math.pi * (s ** 0.75)) ** 0.68) * (0.90 + 0.18 * math.sin(math.pi * s))
        w_env = max(0.08, w_env)
        # Soft rounded edge thickness: thickest in mid-vein, whisper-slim at edges & tip!
        len_taper = 0.62 + 0.38 * math.sin(math.pi * s)
        for j, t in enumerate(vs):
            edge_round = math.sqrt(max(0.06, 1.0 - 0.88 * (t * t)))
            loc_x = offset_r + length * s
            if notched and s > 0.72:
                notch = 0.18 * length * ((s - 0.72) / 0.28) ** 2 * max(0.0, 1.0 - abs(t) * 2.1)
                loc_x -= notch
            loc_y = 0.5 * width * w_env * t
            # Rotate & translate into crown UV frame
            u = cu0 + loc_x * ca - loc_y * sa_v
            v = cv0 + loc_x * sa_v + loc_y * ca
            # Organic upward petal curl + gentle concave cupping toward edges
            cup = cup_lift * (0.55 * (s ** 1.3) + 0.45 * (t * t) * math.sin(math.pi * s))
            half_th = 0.5 * thickness * len_taper * edge_round
            z_mid = z_base_lift + cup
            top_grid[i, j] = _map_uv_to_ring(u, v, z_mid + half_th, r_outer, dome_h, dome_r)
            bot_grid[i, j] = _map_uv_to_ring(u, v, z_mid - half_th, r_outer, dome_h, dome_r)

    verts: List[np.ndarray] = []
    faces: List[List[int]] = []
    # Top surface: indices 0 .. nu*nv - 1; Bottom surface: nu*nv .. 2*nu*nv - 1
    top_flat = top_grid.reshape(-1, 3)
    bot_flat = bot_grid.reshape(-1, 3)
    all_v = np.vstack([top_flat, bot_flat])
    off_b = nu * nv

    def tid(i: int, j: int) -> int:
        return i * nv + j

    def bid(i: int, j: int) -> int:
        return off_b + i * nv + j

    for i in range(nu - 1):
        for j in range(nv - 1):
            # Top quads
            faces.append([tid(i, j), tid(i + 1, j), tid(i + 1, j + 1)])
            faces.append([tid(i, j), tid(i + 1, j + 1), tid(i, j + 1)])
            # Bottom quads (reversed winding)
            faces.append([bid(i, j), bid(i + 1, j + 1), bid(i + 1, j)])
            faces.append([bid(i, j), bid(i, j + 1), bid(i + 1, j + 1)])

    # Stitch all 4 boundary edges cleanly so the petal is 100% watertight
    for i in range(nu - 1):
        # j = 0 edge
        faces.append([tid(i, 0), bid(i, 0), bid(i + 1, 0)])
        faces.append([tid(i, 0), bid(i + 1, 0), tid(i + 1, 0)])
        # j = nv - 1 edge
        j = nv - 1
        faces.append([tid(i, j), tid(i + 1, j), bid(i + 1, j)])
        faces.append([tid(i, j), bid(i + 1, j), bid(i, j)])

    for j in range(nv - 1):
        # i = 0 base edge
        faces.append([tid(0, j), tid(0, j + 1), bid(0, j + 1)])
        faces.append([tid(0, j), bid(0, j + 1), bid(0, j)])
        # i = nu - 1 tip edge
        i = nu - 1
        faces.append([tid(i, j), bid(i, j), bid(i, j + 1)])
        faces.append([tid(i, j), bid(i, j + 1), tid(i, j + 1)])

    m = trimesh.Trimesh(vertices=all_v, faces=np.array(faces, dtype=np.int64), process=True)
    m.fix_normals()
    return m


def _build_micro_beads_on_ring(
    bead_uvr: List[Tuple[float, float, float, float]],
    r_outer: float,
    dome_h: float,
    dome_r: float,
) -> Optional[trimesh.Trimesh]:
    """Create crisp, silky-smooth micro-milgrain & floral stamen beads on the ring dome."""
    if not bead_uvr:
        return None
    base_sph = trimesh.creation.icosphere(subdivisions=2, radius=1.0)
    parts = []
    for u, v, rad, z_lift in bead_uvr:
        pos = _map_uv_to_ring(u, v, z_lift, r_outer, dome_h, dome_r)
        s = base_sph.copy()
        s.apply_scale(rad)
        s.apply_translation(pos)
        parts.append(s)
    return trimesh.util.concatenate(parts) if len(parts) > 1 else parts[0]


def _build_delicate_prongs_on_ring(
    gem_specs: List[Tuple[float, float, float, float]],
    r_outer: float,
    dome_h: float,
    dome_r: float,
) -> Optional[trimesh.Trimesh]:
    """Build ultra-slim rounded micro-prongs (4 tiny claws per stone) anchored into the flower crown."""
    if not gem_specs:
        return None
    parts = []
    sph = trimesh.creation.icosphere(subdivisions=2, radius=1.0)
    for u, v, diam, z_lift in gem_specs:
        r_g = 0.5 * diam
        n_prongs = 4 if diam >= 1.5 else 3
        prong_r = max(0.18, min(0.30, diam * 0.13))
        for k in range(n_prongs):
            ang = math.radians(45.0 + k * (360.0 / n_prongs))
            pu = u + (r_g + prong_r * 0.45) * math.cos(ang)
            pv = v + (r_g + prong_r * 0.45) * math.sin(ang)
            p_bot = _map_uv_to_ring(pu, pv, z_lift - 0.55, r_outer, dome_h, dome_r)
            p_top = _map_uv_to_ring(pu, pv, z_lift + diam * 0.24, r_outer, dome_h, dome_r)
            axis = p_top - p_bot
            h = float(np.linalg.norm(axis))
            if h < 0.2:
                continue
            cyl = trimesh.creation.cylinder(radius=prong_r, height=h, sections=10)
            z_dir = axis / h
            rot = trimesh.geometry.align_vectors([0.0, 0.0, 1.0], z_dir)
            cyl.apply_transform(rot)
            cyl.apply_translation(0.5 * (p_bot + p_top))
            parts.append(cyl)
            # Soft rounded prong bead tip (non-bold, snag-free!)
            tip = sph.copy()
            tip.apply_scale(prong_r * 1.08)
            tip.apply_translation(p_top)
            parts.append(tip)
    return trimesh.util.concatenate(parts) if parts else None


def _build_gems_on_ring(
    gem_specs: List[Tuple[float, float, float, float]],
    r_outer: float,
    dome_h: float,
    dome_r: float,
    round_brilliant_fn: Callable[[float], trimesh.Trimesh],
) -> List[trimesh.Trimesh]:
    """Place real faceted brilliant-cut gemstones oriented cleanly along the local dome normal."""
    gems: List[trimesh.Trimesh] = []
    for u, v, diam, z_lift in gem_specs:
        pos = _map_uv_to_ring(u, v, z_lift, r_outer, dome_h, dome_r)
        p_up = _map_uv_to_ring(u, v, z_lift + 1.0, r_outer, dome_h, dome_r)
        nrm = p_up - pos
        nrm /= max(1e-9, float(np.linalg.norm(nrm)))
        g = round_brilliant_fn(diam)
        rot = trimesh.geometry.align_vectors([0.0, 0.0, 1.0], nrm)
        g.apply_transform(rot)
        g.apply_translation(pos)
        gems.append(g)
    return gems


def _circle_beads(
    cx: float,
    cy: float,
    r: float,
    count: int,
    bead_r: float = 0.22,
    z_lift: float = 0.26,
    phase_deg: float = 0.0,
) -> List[Tuple[float, float, float, float]]:
    out = []
    for k in range(count):
        a = math.radians(phase_deg + k * (360.0 / count))
        out.append((cx + r * math.cos(a), cy + r * math.sin(a), bead_r, z_lift))
    return out


# ═══════════════════════════════════════════════════════════════════════════════
# 2. THE 30 DISTINCT SLIM, DELICATE FLORAL & ORNAMENTAL RING RECIPES
# ═══════════════════════════════════════════════════════════════════════════════

FLORAL_30_SPECS: List[Dict[str, Any]] = [
    # ── FAMILY A: WHISPER-SLIM BOTANICAL BLOSSOMS (5) ─────────────────────────
    {
        "id": "fl_01_frivole_trio",
        "family": "Blossoms",
        "title": "Petite Frivole 3-Blossom Cluster (Slim Gold)",
        "short": "Frivole 3-Blossom",
        "motif": "frivole_trio",
        "metal": "gold_18k_yellow_polished",
        "stone": "diamond",
        "crown_span_mm": 9.8,
        "dome_h": 1.15,
        "sheet_th": 0.44,
        "band_w": 1.55,
        "band_th": 0.92,
        "note": "3 tilted heart-cupped micro-flowers with real open air gaps & 3 tiny brilliant diamonds",
    },
    {
        "id": "fl_02_lotus_openwork",
        "family": "Blossoms",
        "title": "Slim Pierced Lotus Bloom (Openwork Filigree)",
        "short": "Pierced Lotus",
        "motif": "lotus_openwork",
        "metal": "gold_22k_yellow_polished",
        "stone": "diamond",
        "crown_span_mm": 10.4,
        "dome_h": 1.25,
        "sheet_th": 0.45,
        "band_w": 1.60,
        "band_th": 0.94,
        "note": "8-petal double-tier pierced lotus with real open-air petal windows & micro-beaded heart",
    },
    {
        "id": "fl_03_sakura_five",
        "family": "Blossoms",
        "title": "Delicate Sakura 5-Petal Blossom (Rose Gold)",
        "short": "Sakura 5-Petal",
        "motif": "sakura_five",
        "metal": "gold_18k_rose_polished",
        "stone": "diamond",
        "crown_span_mm": 9.2,
        "dome_h": 1.10,
        "sheet_th": 0.42,
        "band_w": 1.50,
        "band_th": 0.90,
        "note": "Notched cherry-blossom petals, fine stamen filaments with gold tips & slender vine shoulders",
    },
    {
        "id": "fl_04_jasmine_star",
        "family": "Blossoms",
        "title": "Tiny Jasmine Starlet Spray (22K Whisper Gold)",
        "short": "Jasmine Starlet",
        "motif": "jasmine_star",
        "metal": "gold_22k_yellow_polished",
        "stone": "diamond",
        "crown_span_mm": 9.6,
        "dome_h": 1.05,
        "sheet_th": 0.42,
        "band_w": 1.50,
        "band_th": 0.90,
        "note": "6 slender pointed star-jasmine petals with wide open air gaps & twin side leaf buds",
    },
    {
        "id": "fl_05_camellia_lace",
        "family": "Blossoms",
        "title": "Camellia Tulle Lace Flower (18K White Gold)",
        "short": "Camellia Lace",
        "motif": "camellia_lace",
        "metal": "gold_18k_white_polished",
        "stone": "diamond",
        "crown_span_mm": 10.2,
        "dome_h": 1.20,
        "sheet_th": 0.44,
        "band_w": 1.58,
        "band_th": 0.92,
        "note": "Buccellati-style pierced lacy camellia with open-cell cutouts & micro-milgrain border",
    },
    # ── FAMILY B: DELICATE VINE, LEAF & GARLAND SHAPES (5) ────────────────────
    {
        "id": "fl_06_olive_wreath",
        "family": "Vines",
        "title": "Slim Olive-Leaf Crown Band (Pierced Leaves)",
        "short": "Olive Wreath",
        "motif": "olive_wreath",
        "metal": "gold_18k_yellow_polished",
        "stone": "diamond",
        "crown_span_mm": 11.2,
        "dome_h": 0.95,
        "sheet_th": 0.42,
        "band_w": 1.48,
        "band_th": 0.90,
        "note": "Alternating pierced marquise olive leaves with open air eyes & micro-diamond dewdrops",
    },
    {
        "id": "fl_07_laurel_bypass",
        "family": "Vines",
        "title": "Petite Laurel Twig Bypass (Tiny Solitaire)",
        "short": "Laurel Bypass",
        "motif": "laurel_bypass",
        "metal": "gold_18k_rose_polished",
        "stone": "diamond",
        "crown_span_mm": 10.6,
        "dome_h": 1.05,
        "sheet_th": 0.44,
        "band_w": 1.52,
        "band_th": 0.92,
        "note": "Two opposing slender laurel twigs with tiny carved leaves embracing a petite center diamond",
    },
    {
        "id": "fl_08_ivy_trellis",
        "family": "Vines",
        "title": "Openwork Ivy Vine Trellis (Lace Gallery)",
        "short": "Ivy Trellis",
        "motif": "ivy_trellis",
        "metal": "gold_22k_yellow_polished",
        "stone": "emerald",
        "crown_span_mm": 11.0,
        "dome_h": 1.00,
        "sheet_th": 0.44,
        "band_w": 1.55,
        "band_th": 0.92,
        "note": "Wavy ultra-slim twin gold ribbons laced with tiny ivy leaves & emerald micro-accent",
    },
    {
        "id": "fl_09_fern_feather",
        "family": "Vines",
        "title": "Whisper Fern Plume Ring (Asymmetrical)",
        "short": "Fern Plume",
        "motif": "fern_feather",
        "metal": "gold_18k_yellow_polished",
        "stone": "diamond",
        "crown_span_mm": 10.8,
        "dome_h": 1.05,
        "sheet_th": 0.42,
        "band_w": 1.50,
        "band_th": 0.90,
        "note": "Delicate curved botanical fern frond with fine separated pinnules & real open-air slots",
    },
    {
        "id": "fl_10_lily_bud",
        "family": "Vines",
        "title": "Lily-of-the-Valley Twin Buds (18K White)",
        "short": "Lily Buds",
        "motif": "lily_bud",
        "metal": "gold_18k_white_polished",
        "stone": "diamond",
        "crown_span_mm": 9.8,
        "dome_h": 1.15,
        "sheet_th": 0.44,
        "band_w": 1.50,
        "band_th": 0.90,
        "note": "Graceful S-curve micro-stem holding 3 tiny cupped bell blossoms with brilliant droplets",
    },
    # ── FAMILY C: COUTURE CLOVER, QUATREFOIL & ROSETTE SHAPES (5) ─────────────
    {
        "id": "fl_11_alhambra_clover",
        "family": "Clovers",
        "title": "Slim Quatrefoil Clover Frame (Beaded Rim)",
        "short": "Alhambra Clover",
        "motif": "alhambra_clover",
        "metal": "gold_18k_yellow_polished",
        "stone": "diamond",
        "crown_span_mm": 9.4,
        "dome_h": 1.00,
        "sheet_th": 0.45,
        "band_w": 1.55,
        "band_th": 0.92,
        "note": "Scalloped 4-lobe beaded-edge clover with pierced open-air window & tiny center diamond",
    },
    {
        "id": "fl_12_milanese_rosette",
        "family": "Clovers",
        "title": "Tiny Milanese 8-Petal Rosette (Open Lace)",
        "short": "Milanese Rosette",
        "motif": "milanese_rosette",
        "metal": "gold_18k_white_polished",
        "stone": "sapphire",
        "crown_span_mm": 9.8,
        "dome_h": 1.12,
        "sheet_th": 0.44,
        "band_w": 1.55,
        "band_th": 0.92,
        "note": "Ultra-slim octagonal lace rosette with 8 pierced teardrop windows & sapphire bezel center",
    },
    {
        "id": "fl_13_marquise_daisy",
        "family": "Clovers",
        "title": "Petite Marquise Daisy Halo (6-Petal Air)",
        "short": "Marquise Daisy",
        "motif": "marquise_daisy",
        "metal": "gold_18k_rose_polished",
        "stone": "diamond",
        "crown_span_mm": 9.4,
        "dome_h": 1.15,
        "sheet_th": 0.42,
        "band_w": 1.50,
        "band_th": 0.90,
        "note": "6 whisper-thin pierced marquise petal frames radiating around a petite round brilliant",
    },
    {
        "id": "fl_14_hex_honeycomb",
        "family": "Clovers",
        "title": "Delicate Honeycomb Blossom (Buccellati Tulle)",
        "short": "Honeycomb Tulle",
        "motif": "hex_honeycomb",
        "metal": "gold_22k_yellow_polished",
        "stone": "diamond",
        "crown_span_mm": 10.0,
        "dome_h": 1.05,
        "sheet_th": 0.44,
        "band_w": 1.56,
        "band_th": 0.92,
        "note": "Open-cell 7-hexagon tulle flower cluster with real hexagonal air voids & center diamond",
    },
    {
        "id": "fl_15_arabesque_star",
        "family": "Clovers",
        "title": "Slim 8-Point Floral Star (Granulated Tips)",
        "short": "Arabesque Star",
        "motif": "arabesque_star",
        "metal": "gold_22k_yellow_polished",
        "stone": "ruby",
        "crown_span_mm": 9.8,
        "dome_h": 1.15,
        "sheet_th": 0.44,
        "band_w": 1.55,
        "band_th": 0.92,
        "note": "Interlaced 8-point floral star with pierced petal lobes, micro-bead tips & ruby heart",
    },
    # ── FAMILY D: ROMANTIC BUTTERFLY, HEART & BOW MICRO-SHAPES (5) ────────────
    {
        "id": "fl_16_papillon_lace",
        "family": "Romantic",
        "title": "Slim Pierced Papillon Butterfly (Filigree)",
        "short": "Papillon Lace",
        "motif": "papillon_lace",
        "metal": "gold_18k_rose_polished",
        "stone": "diamond",
        "crown_span_mm": 10.2,
        "dome_h": 1.15,
        "sheet_th": 0.42,
        "band_w": 1.48,
        "band_th": 0.90,
        "note": "Ultra-delicate 4-wing filigree butterfly with pierced wing air cells & tiny diamond spine",
    },
    {
        "id": "fl_17_heart_blossom",
        "family": "Romantic",
        "title": "Twin Heart-Petal Blossom (4-Heart Clover)",
        "short": "Heart Blossom",
        "motif": "heart_blossom",
        "metal": "gold_18k_rose_polished",
        "stone": "ruby",
        "crown_span_mm": 9.2,
        "dome_h": 1.08,
        "sheet_th": 0.42,
        "band_w": 1.50,
        "band_th": 0.90,
        "note": "4 delicate pierced open-heart petals meeting gracefully around a petite ruby heart",
    },
    {
        "id": "fl_18_silk_bow",
        "family": "Romantic",
        "title": "Petite Ribbon Bow Filigree (Whisper Gold)",
        "short": "Silk Ribbon Bow",
        "motif": "silk_bow",
        "metal": "gold_18k_white_polished",
        "stone": "diamond",
        "crown_span_mm": 10.4,
        "dome_h": 1.05,
        "sheet_th": 0.42,
        "band_w": 1.48,
        "band_th": 0.90,
        "note": "Softly draped ultra-slim gold ribbon loops with open air voids & tiny diamond knot",
    },
    {
        "id": "fl_19_dragonfly_twig",
        "family": "Romantic",
        "title": "Tiny Dragonfly Wing Ring (Gossamer Openwork)",
        "short": "Dragonfly Wing",
        "motif": "dragonfly_twig",
        "metal": "gold_18k_yellow_polished",
        "stone": "sapphire",
        "crown_span_mm": 10.8,
        "dome_h": 1.08,
        "sheet_th": 0.42,
        "band_w": 1.48,
        "band_th": 0.90,
        "note": "4 gossamer pierced lace wings poised diagonally on a whisper-slim comfort band",
    },
    {
        "id": "fl_20_crescent_flower",
        "family": "Romantic",
        "title": "Crescent Moon & Micro-Blossom (Celestial)",
        "short": "Crescent Flower",
        "motif": "crescent_flower",
        "metal": "gold_18k_yellow_polished",
        "stone": "diamond",
        "crown_span_mm": 9.6,
        "dome_h": 1.08,
        "sheet_th": 0.42,
        "band_w": 1.50,
        "band_th": 0.90,
        "note": "Slender moon crescent cradling a tiny 5-petal gold flower & twinkling starlet beads",
    },
    # ── FAMILY E: HERITAGE MUGHAL / PERSIAN SLIM FLORAL MINIATURES (5) ────────
    {
        "id": "fl_21_mughal_chameli",
        "family": "Heritage",
        "title": "Slim Mughal Chameli Flower (22K Emerald)",
        "short": "Mughal Chameli",
        "motif": "mughal_chameli",
        "metal": "gold_22k_yellow_polished",
        "stone": "emerald",
        "crown_span_mm": 10.0,
        "dome_h": 1.22,
        "sheet_th": 0.45,
        "band_w": 1.58,
        "band_th": 0.94,
        "note": "8-petal scalloped lotus-chameli with pierced jaali windows, granulation & emerald heart",
    },
    {
        "id": "fl_22_paisley_drop",
        "family": "Heritage",
        "title": "Petite Openwork Paisley Bud (Slim Mango)",
        "short": "Paisley Bud",
        "motif": "paisley_drop",
        "metal": "gold_22k_yellow_polished",
        "stone": "ruby",
        "crown_span_mm": 10.2,
        "dome_h": 1.15,
        "sheet_th": 0.44,
        "band_w": 1.55,
        "band_th": 0.92,
        "note": "Graceful slender teardrop paisley frame with interior tiny vine scroll & open air voids",
    },
    {
        "id": "fl_23_jaali_petal_oval",
        "family": "Heritage",
        "title": "Slim Pierced Jaali Navette (3-Floret Lattice)",
        "short": "Jaali Navette",
        "motif": "jaali_petal_oval",
        "metal": "gold_22k_yellow_polished",
        "stone": "diamond",
        "crown_span_mm": 11.0,
        "dome_h": 1.15,
        "sheet_th": 0.44,
        "band_w": 1.58,
        "band_th": 0.92,
        "note": "Pointed marquise filigree lattice with 3 tiny floral diamond nodes & open diamond cells",
    },
    {
        "id": "fl_24_persian_gul",
        "family": "Heritage",
        "title": "Persian Gul-e-Surkh Mini Rose (Spiral Petals)",
        "short": "Persian Mini Rose",
        "motif": "persian_gul",
        "metal": "gold_22k_yellow_polished",
        "stone": "ruby",
        "crown_span_mm": 9.4,
        "dome_h": 1.32,
        "sheet_th": 0.44,
        "band_w": 1.55,
        "band_th": 0.92,
        "note": "Layered slender spiral rosebud petals with delicate air gaps between tiers & low height",
    },
    {
        "id": "fl_25_sunburst_mini",
        "family": "Heritage",
        "title": "Tiny 16-Ray Floral Sunlet (Petite 22K)",
        "short": "Mini Floral Sunlet",
        "motif": "sunburst_mini",
        "metal": "gold_22k_yellow_polished",
        "stone": "diamond",
        "crown_span_mm": 9.8,
        "dome_h": 1.18,
        "sheet_th": 0.44,
        "band_w": 1.55,
        "band_th": 0.92,
        "note": "Ultra-slim miniature sunburst flower with 16 open-spaced rays, tip beads & central gem",
    },
    # ── FAMILY F: SCULPTURAL MODERN ORGANIC & ARCHITECTURAL FLORALS (5) ───────
    {
        "id": "fl_26_calla_wrap",
        "family": "Modern",
        "title": "Slim Calla-Lily Ribbon Wrap (Sculpted)",
        "short": "Calla Ribbon",
        "motif": "calla_wrap",
        "metal": "gold_18k_yellow_polished",
        "stone": "diamond",
        "crown_span_mm": 9.6,
        "dome_h": 1.25,
        "sheet_th": 0.44,
        "band_w": 1.50,
        "band_th": 0.92,
        "note": "Fluid sculpted calla-lily ribbon curving softly around a tiny diamond stamen",
    },
    {
        "id": "fl_27_tulip_cathedral",
        "family": "Modern",
        "title": "Petite Tulip Gallery Solitaire (Platinum)",
        "short": "Tulip Cathedral",
        "motif": "tulip_cathedral",
        "metal": "platinum_950_polished",
        "stone": "diamond",
        "crown_span_mm": 8.2,
        "dome_h": 1.45,
        "sheet_th": 0.46,
        "band_w": 1.52,
        "band_th": 0.94,
        "note": "Classic slim tulip-petal open basket cradling a crisp diamond with airy cathedral arches",
    },
    {
        "id": "fl_28_peony_halo",
        "family": "Modern",
        "title": "Scalloped Peony Micro-Cluster (3-Stone)",
        "short": "Peony Cluster",
        "motif": "peony_halo",
        "metal": "gold_18k_rose_polished",
        "stone": "diamond",
        "crown_span_mm": 9.8,
        "dome_h": 1.20,
        "sheet_th": 0.44,
        "band_w": 1.52,
        "band_th": 0.92,
        "note": "7 ultra-thin overlapping scalloped peony petals framing a delicate 3-stone floral triad",
    },
    {
        "id": "fl_29_ginkgo_fan",
        "family": "Modern",
        "title": "Whisper Ginkgo Fan Leaf (Twin Pleated)",
        "short": "Ginkgo Fan",
        "motif": "ginkgo_fan",
        "metal": "gold_18k_yellow_polished",
        "stone": "diamond",
        "crown_span_mm": 10.4,
        "dome_h": 1.05,
        "sheet_th": 0.42,
        "band_w": 1.50,
        "band_th": 0.90,
        "note": "Delicate notched twin ginkgo fan leaves with pierced micro-veins & tiny stem diamond",
    },
    {
        "id": "fl_30_infinity_floret",
        "family": "Modern",
        "title": "Infinity Vine & Triple Floret (18K White)",
        "short": "Infinity Floret",
        "motif": "infinity_floret",
        "metal": "gold_18k_white_polished",
        "stone": "diamond",
        "crown_span_mm": 10.8,
        "dome_h": 1.05,
        "sheet_th": 0.42,
        "band_w": 1.48,
        "band_th": 0.90,
        "note": "Braided ultra-slim infinity vine topped with 3 tiny graduated open-petal florets",
    },
]


# ═══════════════════════════════════════════════════════════════════════════════
# 3. MOTIF PLAN GENERATORS (TRUE PIERCED 2D + 3D CUPPED PETALS + BEADS + GEMS)
# ═══════════════════════════════════════════════════════════════════════════════

def _build_motif_geometry_spec(
    motif: str,
    scale_xy: float,
    stone_mode: str,
    stone_diam: float,
) -> Tuple[Any, List[Dict[str, Any]], List[Tuple[float, float, float, float]], List[Tuple[float, float, float, float]]]:
    """Return:
      - crown_poly: pierced 2D openwork filigree plan (real open-air cutouts = NOT gold!)
      - cupped_petals: list of 3D sculpted curved petals (adds gentle 3D organic lift)
      - bead_uvr: list of (u, v, rad, z_lift) delicate milgrain & stamen micro-spheres
      - gem_specs: list of (u, v, diam, z_lift) separate non-gold faceted gemstones
    """
    s = scale_xy
    polys: List[Any] = []
    cupped: List[Dict[str, Any]] = []
    beads: List[Tuple[float, float, float, float]] = []
    gems: List[Tuple[float, float, float, float]] = []
    use_gems = stone_mode != "none"
    sd = max(1.15, min(2.4, stone_diam))

    # Slim tapered shoulder bridges that merge seamlessly into the ring band at +/-X
    def add_slim_shoulders(x_reach: float = 5.4, y_spread: float = 1.15, w: float = 0.34):
        for sx in (-1.0, 1.0):
            polys.append(_curved_wire_poly(
                [(sx * (x_reach * 0.42), 0.0), (sx * (x_reach * 0.76), y_spread * 0.45), (sx * x_reach, 0.0)],
                half_w=w * 0.5,
            ))
            polys.append(_curved_wire_poly(
                [(sx * (x_reach * 0.42), 0.0), (sx * (x_reach * 0.76), -y_spread * 0.45), (sx * x_reach, 0.0)],
                half_w=w * 0.5,
            ))

    if motif == "frivole_trio":
        # 3 delicate tilted 3-petal heart flowers (Van Cleef Frivole silhouette)
        clusters = [(0.0, 0.25, 1.0, 18.0), (-2.85, -0.55, 0.76, -24.0), (2.85, -0.55, 0.76, 42.0)]
        polys.append(_curved_wire_poly([(-4.6, 0.0), (-2.85, -0.55), (0.0, 0.25), (2.85, -0.55), (4.6, 0.0)], half_w=0.26))
        for cx, cy, sc, base_a in clusters:
            polys.append(_micro_bezel_ring(cx, cy, 0.55 * sc, wall=0.30))
            for k in range(3):
                ang = base_a + k * 120.0
                p = _soft_petal_poly(2.35 * sc, 1.95 * sc, offset_r=0.42 * sc, angle_deg=ang, notched=True, pierced_ratio=0.36)
                polys.append(sa.translate(p, xoff=cx, yoff=cy))
                cupped.append(dict(length=2.15 * sc, width=1.65 * sc, offset_r=0.45 * sc, angle_deg=ang, center_uv=(cx, cy), cup_lift=0.32 * sc, notched=True))
            if use_gems:
                gems.append((cx, cy, max(1.15, sd * 0.78 * sc), 0.34))
            else:
                beads.append((cx, cy, 0.42 * sc, 0.34))

    elif motif == "lotus_openwork":
        polys.append(_micro_bezel_ring(0.0, 0.0, 1.05, wall=0.34))
        for k in range(8):
            a = k * 45.0
            polys.append(_soft_petal_poly(3.65, 1.90, offset_r=0.85, angle_deg=a, pointed=True, pierced_ratio=0.52))
            if k % 2 == 0:
                cupped.append(dict(length=2.55, width=1.25, offset_r=0.95, angle_deg=a + 22.5, cup_lift=0.30))
        add_slim_shoulders(5.3, 1.25, 0.34)
        beads.extend(_circle_beads(0.0, 0.0, 1.22, 12, bead_r=0.20, z_lift=0.30))
        if use_gems:
            gems.append((0.0, 0.0, sd * 0.95, 0.38))

    elif motif == "sakura_five":
        polys.append(_micro_bezel_ring(0.0, 0.0, 0.85, wall=0.30))
        for k in range(5):
            a = -90.0 + k * 72.0
            polys.append(_soft_petal_poly(3.35, 2.35, offset_r=0.65, angle_deg=a, notched=True, pierced_ratio=0.46))
            # Delicate inner sculpted mini-petal leaving the outer pierced cherry-blossom air window open!
            cupped.append(dict(length=1.45, width=0.88, offset_r=0.68, angle_deg=a, cup_lift=0.26, notched=True))
        # Tiny vine leaf buds flanking the blossom
        polys.append(_leaf_poly(-3.95, -0.55, 2.0, 0.95, 205.0, pierced=True))
        polys.append(_leaf_poly(3.95, 0.55, 2.0, 0.95, 25.0, pierced=True))
        add_slim_shoulders(5.1, 0.95, 0.32)
        beads.extend(_circle_beads(0.0, 0.0, 1.38, 10, bead_r=0.18, z_lift=0.36, phase_deg=18.0))
        if use_gems:
            gems.append((0.0, 0.0, sd * 0.85, 0.38))

    elif motif == "jasmine_star":
        polys.append(_micro_bezel_ring(0.0, 0.0, 0.85, wall=0.30))
        for k in range(6):
            a = k * 60.0
            polys.append(_soft_petal_poly(3.80, 1.35, offset_r=0.68, angle_deg=a, pointed=True, pierced_ratio=0.42))
            cupped.append(dict(length=3.30, width=1.05, offset_r=0.75, angle_deg=a, cup_lift=0.26))
        for sx in (-1.0, 1.0):
            polys.append(_leaf_poly(sx * 3.8, sx * 0.8, 1.85, 0.82, 22.0 if sx > 0 else 202.0, pierced=True))
            beads.append((sx * 3.1, -sx * 0.7, 0.24, 0.28))
        add_slim_shoulders(5.3, 1.0, 0.32)
        if use_gems:
            gems.append((0.0, 0.0, sd * 0.88, 0.38))

    elif motif == "camellia_lace":
        polys.append(_micro_bezel_ring(0.0, 0.0, 0.95, wall=0.32))
        # Outer delicate scalloped lace ring + 6 pierced inner camellia petals
        outer_rim = Point(0.0, 0.0).buffer(4.25, quad_segs=24).difference(Point(0.0, 0.0).buffer(3.75, quad_segs=24))
        polys.append(outer_rim)
        for k in range(6):
            a = k * 60.0
            polys.append(_soft_petal_poly(3.20, 2.25, offset_r=0.78, angle_deg=a, pierced_ratio=0.52))
            polys.append(_soft_petal_poly(2.05, 1.45, offset_r=0.72, angle_deg=a + 30.0, pierced_ratio=0.40))
        add_slim_shoulders(5.4, 1.2, 0.34)
        beads.extend(_circle_beads(0.0, 0.0, 4.00, 24, bead_r=0.19, z_lift=0.24))
        if use_gems:
            gems.append((0.0, 0.0, sd * 0.92, 0.38))

    elif motif == "olive_wreath":
        # Ultra-slim alternating olive-leaf crown across the top arc
        polys.append(_curved_wire_poly([(-5.4, 0.0), (-2.6, 0.18), (0.0, -0.10), (2.6, 0.18), (5.4, 0.0)], half_w=0.24))
        leaf_cfg = [
            (-3.6, 0.95, 2.3, 1.05, 40), (-2.1, -1.05, 2.4, 1.10, -45),
            (-0.6, 1.15, 2.55, 1.15, 32), (0.8, -1.15, 2.55, 1.15, -35),
            (2.3, 1.05, 2.4, 1.10, 42), (3.7, -0.95, 2.25, 1.02, -40),
        ]
        for lx, ly, ll, lw, la in leaf_cfg:
            polys.append(_leaf_poly(lx, ly, ll, lw, la, pierced=True))
            beads.append((lx * 0.85, -ly * 0.38, 0.21, 0.26))
        if use_gems:
            for gx, gy in [(-2.4, 0.12), (0.0, -0.05), (2.4, 0.12)]:
                polys.append(_micro_bezel_ring(gx, gy, 0.55, wall=0.26))
                gems.append((gx, gy, max(1.15, sd * 0.68), 0.32))

    elif motif == "laurel_bypass":
        # Two slender curving laurel branches bypassing around a petite solitaire
        polys.append(_curved_wire_poly([(-5.3, -0.15), (-3.0, 0.65), (-1.1, 0.95), (0.4, 0.55)], half_w=0.26))
        polys.append(_curved_wire_poly([(5.3, 0.15), (3.0, -0.65), (1.1, -0.95), (-0.4, -0.55)], half_w=0.26))
        polys.append(_micro_bezel_ring(0.0, 0.0, 0.95, wall=0.34))
        for lx, ly, la in [(-3.4, 1.25, 55), (-1.9, 1.55, 38), (3.4, -1.25, 235), (1.9, -1.55, 218), (-2.6, -0.35, -35), (2.6, 0.35, 145)]:
            polys.append(_leaf_poly(lx, ly, 2.15, 0.95, la, pierced=True))
        if use_gems:
            gems.append((0.0, 0.0, sd * 1.02, 0.42))

    elif motif == "ivy_trellis":
        xs = np.linspace(-5.3, 5.3, 28)
        top_w = [(float(x), 0.72 * math.sin(x * 0.95) + 0.52) for x in xs]
        bot_w = [(float(x), -0.72 * math.sin(x * 0.95) - 0.52) for x in xs]
        polys.append(_curved_wire_poly(top_w, half_w=0.24))
        polys.append(_curved_wire_poly(bot_w, half_w=0.24))
        for kx, ky, ang in [(-2.9, 0.0, 45), (0.0, 0.0, 0), (2.9, 0.0, -45)]:
            polys.append(_micro_bezel_ring(kx, ky, 0.62, wall=0.28))
            polys.append(_leaf_poly(kx, ky + 1.35, 1.85, 0.98, 90 + ang * 0.3, pierced=True))
            polys.append(_leaf_poly(kx, ky - 1.35, 1.85, 0.98, -90 - ang * 0.3, pierced=True))
        if use_gems:
            gems.append((0.0, 0.0, sd * 0.85, 0.34))
            gems.append((-2.9, 0.0, max(1.1, sd * 0.62), 0.28))
            gems.append((2.9, 0.0, max(1.1, sd * 0.62), 0.28))

    elif motif == "fern_feather":
        # Graceful arched fern rachis with separated fine pinnules (open air slots between every leaf!)
        stem = [(float(x), 0.95 * math.sin(x * 0.32)) for x in np.linspace(-5.2, 4.8, 22)]
        polys.append(_curved_wire_poly(stem, half_w=0.25))
        for idx, x in enumerate(np.linspace(-3.6, 3.6, 7)):
            y0 = 0.95 * math.sin(x * 0.32)
            env = 1.0 - 0.55 * (abs(x) / 4.2) ** 1.6
            polys.append(_leaf_poly(x + 0.35, y0 + 1.15 * env, 2.25 * env, 0.82 * env, 58.0, pierced=True))
            polys.append(_leaf_poly(x + 0.35, y0 - 1.15 * env, 2.25 * env, 0.82 * env, -58.0, pierced=True))
            if idx % 2 == 1:
                beads.append((x, y0, 0.22, 0.28))
        if use_gems:
            polys.append(_micro_bezel_ring(-0.2, 0.0, 0.72, wall=0.28))
            gems.append((-0.2, 0.0, sd * 0.82, 0.34))

    elif motif == "lily_bud":
        # S-curve stem with 3 tiny bell blossoms
        stem = [(float(x), 0.95 * math.sin(x * 0.55)) for x in np.linspace(-5.0, 5.0, 24)]
        polys.append(_curved_wire_poly(stem, half_w=0.25))
        buds = [(-2.4, 1.35, 115), (0.0, -1.35, -75), (2.4, 1.35, 65)]
        for bx, by, ba in buds:
            polys.append(_micro_bezel_ring(bx, by, 0.65, wall=0.28))
            for da in (-36, 0, 36):
                p = _soft_petal_poly(1.85, 1.15, offset_r=0.35, angle_deg=ba + da, pierced_ratio=0.32)
                polys.append(sa.translate(p, xoff=bx, yoff=by))
                cupped.append(dict(length=1.65, width=0.95, offset_r=0.40, angle_deg=ba + da, center_uv=(bx, by), cup_lift=0.24))
            if use_gems:
                gems.append((bx, by, max(1.15, sd * 0.68), 0.34))
            else:
                beads.append((bx, by, 0.42, 0.34))

    elif motif == "alhambra_clover":
        # Van Cleef inspired 4-lobe beaded clover frame with real pierced air interior!
        lobes = unary_union([Point(1.85 * math.cos(math.radians(a)), 1.85 * math.sin(math.radians(a))).buffer(2.15, quad_segs=20) for a in (0, 90, 180, 270)])
        hole = lobes.buffer(-0.62, join_style=1, quad_segs=16)
        polys.append(_clean_poly(lobes.difference(hole)))
        # Delicate interior cross filaments holding the tiny center diamond
        polys.append(_curved_wire_poly([(-3.5, 0.0), (3.5, 0.0)], half_w=0.24))
        polys.append(_curved_wire_poly([(0.0, -3.5), (0.0, 3.5)], half_w=0.24))
        polys.append(_micro_bezel_ring(0.0, 0.0, 0.85, wall=0.32))
        add_slim_shoulders(5.3, 1.15, 0.34)
        # Signature beaded perimeter along the clover contour!
        ext = lobes.buffer(-0.28).exterior
        n_b = 28
        for k in range(n_b):
            pt = ext.interpolate(k / n_b, normalized=True)
            beads.append((pt.x, pt.y, 0.22, 0.26))
        if use_gems:
            gems.append((0.0, 0.0, sd * 0.92, 0.38))

    elif motif == "milanese_rosette":
        polys.append(_micro_bezel_ring(0.0, 0.0, 0.95, wall=0.34))
        outer = Point(0.0, 0.0).buffer(4.15, quad_segs=24).difference(Point(0.0, 0.0).buffer(3.62, quad_segs=24))
        polys.append(outer)
        for k in range(8):
            a = k * 45.0
            polys.append(_soft_petal_poly(2.95, 1.48, offset_r=0.88, angle_deg=a, pointed=True, pierced_ratio=0.50))
        add_slim_shoulders(5.3, 1.20, 0.34)
        beads.extend(_circle_beads(0.0, 0.0, 3.88, 24, bead_r=0.18, z_lift=0.24))
        if use_gems:
            gems.append((0.0, 0.0, sd * 0.95, 0.40))

    elif motif == "marquise_daisy":
        polys.append(_micro_bezel_ring(0.0, 0.0, 0.95, wall=0.32))
        for k in range(6):
            a = k * 60.0
            polys.append(_soft_petal_poly(3.30, 1.75, offset_r=0.82, angle_deg=a, pointed=True, pierced_ratio=0.55))
            # Tiny outer bead tip on every marquise petal
            beads.append((4.15 * math.cos(math.radians(a)), 4.15 * math.sin(math.radians(a)), 0.22, 0.24))
        add_slim_shoulders(5.2, 1.15, 0.34)
        if use_gems:
            gems.append((0.0, 0.0, sd * 0.98, 0.42))

    elif motif == "hex_honeycomb":
        # 7 delicate open-cell hexagons (Buccellati tulle geometry — pure open air cells!)
        r_hex = 1.48
        centers = [(0.0, 0.0)] + [
            (2.25 * math.cos(math.radians(30 + k * 60)), 2.25 * math.sin(math.radians(30 + k * 60)))
            for k in range(6)
        ]
        for cx, cy in centers:
            hx_pts = [(cx + r_hex * math.cos(math.radians(k * 60)), cy + r_hex * math.sin(math.radians(k * 60))) for k in range(6)]
            hx = Polygon(hx_pts)
            hole = hx.buffer(-0.38, join_style=1, quad_segs=6)
            polys.append(_clean_poly(hx.difference(hole)))
            for vx, vy in hx_pts:
                beads.append((vx, vy, 0.17, 0.24))
        polys.append(_micro_bezel_ring(0.0, 0.0, 0.85, wall=0.30))
        add_slim_shoulders(5.3, 1.15, 0.34)
        if use_gems:
            gems.append((0.0, 0.0, sd * 0.88, 0.36))

    elif motif == "arabesque_star":
        # Interlaced 8-point slim floral star (dual rotated hollow squares + pierced petal arches)
        for rot_d in (0.0, 45.0):
            sq = sa.rotate(Polygon([(-3.0, -3.0), (3.0, -3.0), (3.0, 3.0), (-3.0, 3.0)]), rot_d, origin=(0, 0))
            polys.append(_clean_poly(sq.buffer(0.18, join_style=1).difference(sq.buffer(-0.42, join_style=1))))
        for k in range(8):
            a = k * 45.0
            polys.append(_soft_petal_poly(2.55, 1.25, offset_r=0.85, angle_deg=a, pointed=True, pierced_ratio=0.45))
            beads.append((4.25 * math.cos(math.radians(a + 22.5)), 4.25 * math.sin(math.radians(a + 22.5)), 0.21, 0.24))
        polys.append(_micro_bezel_ring(0.0, 0.0, 0.90, wall=0.32))
        add_slim_shoulders(5.3, 1.15, 0.34)
        if use_gems:
            gems.append((0.0, 0.0, sd * 0.92, 0.38))

    elif motif == "papillon_lace":
        # Slim pierced 4-wing butterfly filigree
        polys.append(_curved_wire_poly([(0.0, -2.2), (0.0, 2.2)], half_w=0.32))
        for sx in (-1.0, 1.0):
            # Upper wing (large pierced teardrop)
            uw = _soft_petal_poly(4.15, 2.75, offset_r=0.32, angle_deg=30.0 if sx > 0 else 150.0, pierced_ratio=0.52)
            # Lower wing (petite pierced teardrop)
            lw = _soft_petal_poly(2.85, 1.95, offset_r=0.32, angle_deg=-38.0 if sx > 0 else 218.0, pierced_ratio=0.48)
            polys.extend([uw, lw])
            # Delicate wing interior scroll vein (leaves pierced butterfly air cells 100% open!)
            polys.append(_curved_wire_poly([(sx * 0.4, 0.2), (sx * 2.3, 1.25), (sx * 3.1, 1.75)], half_w=0.19))
            cupped.append(dict(length=1.75, width=0.85, offset_r=0.42, angle_deg=30.0 if sx > 0 else 150.0, cup_lift=0.32))
            # Antennae
            polys.append(_curved_wire_poly([(0.0, 1.8), (sx * 0.55, 2.75), (sx * 1.15, 3.15)], half_w=0.16))
            beads.append((sx * 1.18, 3.18, 0.19, 0.24))
        add_slim_shoulders(5.3, 1.10, 0.32)
        if use_gems:
            gems.append((0.0, 0.55, max(1.15, sd * 0.72), 0.36))
            gems.append((0.0, -0.75, max(1.05, sd * 0.58), 0.32))

    elif motif == "heart_blossom":
        polys.append(_micro_bezel_ring(0.0, 0.0, 0.85, wall=0.30))
        for k in range(4):
            a = 45.0 + k * 90.0
            polys.append(_soft_petal_poly(3.35, 2.65, offset_r=0.62, angle_deg=a, notched=True, pierced_ratio=0.52))
            cupped.append(dict(length=1.35, width=0.92, offset_r=0.66, angle_deg=a, cup_lift=0.26, notched=True))
        add_slim_shoulders(5.2, 1.10, 0.32)
        beads.extend(_circle_beads(0.0, 0.0, 1.25, 8, bead_r=0.18, z_lift=0.30))
        if use_gems:
            gems.append((0.0, 0.0, sd * 0.92, 0.38))

    elif motif == "silk_bow":
        # Whisper-slim draped ribbon bow with real open-air loops & trailing tails
        polys.append(_micro_bezel_ring(0.0, 0.0, 0.78, wall=0.32))
        for sx in (-1.0, 1.0):
            loop = _soft_petal_poly(4.25, 2.65, offset_r=0.45, angle_deg=8.0 if sx > 0 else 172.0, pierced_ratio=0.58)
            polys.append(loop)
            tail = _curved_wire_poly([(sx * 0.45, -0.45), (sx * 1.65, -1.75), (sx * 2.55, -2.75)], half_w=0.28)
            polys.append(tail)
            beads.append((sx * 2.55, -2.75, 0.20, 0.24))
        add_slim_shoulders(5.4, 1.0, 0.32)
        if use_gems:
            gems.append((0.0, 0.0, sd * 0.88, 0.38))

    elif motif == "dragonfly_twig":
        # 4 gossamer pierced dragonfly wings tilted gracefully at 18 deg
        body = _curved_wire_poly([(-0.85, -2.95), (0.85, 2.95)], half_w=0.28)
        polys.append(body)
        for side_a, l_w, w_w in [(15, 4.4, 1.45), (195, 4.4, 1.45), (-22, 3.6, 1.22), (158, 3.6, 1.22)]:
            polys.append(_soft_petal_poly(l_w, w_w, offset_r=0.32, angle_deg=side_a, pointed=True, pierced_ratio=0.52))
        add_slim_shoulders(5.4, 0.95, 0.32)
        for t_b in np.linspace(-2.4, 2.4, 7):
            beads.append((0.28 * t_b, t_b, 0.20, 0.30))
        if use_gems:
            gems.append((0.22, 0.75, max(1.15, sd * 0.78), 0.36))

    elif motif == "crescent_flower":
        # Slim crescent moon cradling a tiny 5-petal blossom
        moon_out = Point(-0.6, 0.0).buffer(3.65, quad_segs=26)
        moon_cut = Point(0.85, 0.15).buffer(3.15, quad_segs=26)
        crescent = _clean_poly(moon_out.difference(moon_cut))
        polys.append(crescent)
        # Tiny 5-petal flower nested inside crescent curve
        fx, fy = 1.55, 0.10
        polys.append(_micro_bezel_ring(fx, fy, 0.58, wall=0.26))
        for k in range(5):
            a = k * 72.0
            p = _soft_petal_poly(1.85, 1.25, offset_r=0.40, angle_deg=a, notched=True, pierced_ratio=0.34)
            polys.append(sa.translate(p, xoff=fx, yoff=fy))
            cupped.append(dict(length=1.65, width=1.05, offset_r=0.45, angle_deg=a, center_uv=(fx, fy), cup_lift=0.26, notched=True))
        # Tie wire bridging crescent tips to flower & shoulders
        polys.append(_curved_wire_poly([(-4.8, 0.0), (-2.6, 0.0), (fx, fy), (4.8, 0.0)], half_w=0.24))
        beads.extend([(-2.8, 2.1, 0.22, 0.26), (-2.8, -2.1, 0.22, 0.26), (3.6, 1.25, 0.19, 0.24)])
        if use_gems:
            gems.append((fx, fy, max(1.15, sd * 0.76), 0.36))

    elif motif == "mughal_chameli":
        polys.append(_micro_bezel_ring(0.0, 0.0, 1.05, wall=0.34))
        for k in range(8):
            a = k * 45.0
            polys.append(_soft_petal_poly(3.45, 1.92, offset_r=0.92, angle_deg=a, pierced_ratio=0.50))
            beads.append((4.35 * math.cos(math.radians(a)), 4.35 * math.sin(math.radians(a)), 0.22, 0.24))
            beads.append((2.45 * math.cos(math.radians(a + 22.5)), 2.45 * math.sin(math.radians(a + 22.5)), 0.18, 0.28))
        add_slim_shoulders(5.3, 1.20, 0.34)
        if use_gems:
            gems.append((0.0, 0.0, sd * 0.98, 0.40))

    elif motif == "paisley_drop":
        # Graceful slender pierced paisley (boteh) with tiny curled tip & interior vine scroll
        pts = []
        for t in np.linspace(0, 2 * math.pi, 40, endpoint=False):
            # Curved teardrop paisley contour
            r = 2.55 * (1.0 - 0.35 * math.cos(t))
            x = r * math.cos(t) + 0.55 * math.sin(2 * t)
            y = 1.35 * r * math.sin(t)
            pts.append((x, y))
        p_out = _clean_poly(Polygon(pts))
        p_in = p_out.buffer(-0.52, join_style=1, quad_segs=12)
        polys.append(_clean_poly(p_out.difference(p_in)))
        # Delicate interior paisley scroll & tiny flower center
        polys.append(_curved_wire_poly(_scroll_arc_pts(-0.35, -0.35, 1.55, 0.42, -40, 310, 24), half_w=0.22))
        polys.append(_micro_bezel_ring(-0.45, -0.35, 0.72, wall=0.28))
        add_slim_shoulders(5.3, 1.15, 0.34)
        ext = p_out.buffer(-0.24).exterior
        for k in range(22):
            pt = ext.interpolate(k / 22, normalized=True)
            beads.append((pt.x, pt.y, 0.19, 0.24))
        if use_gems:
            gems.append((-0.45, -0.35, sd * 0.88, 0.38))

    elif motif == "jaali_petal_oval":
        # Slim pointed marquise jaali lattice with 3 tiny floral nodes
        nav = _soft_petal_poly(9.6, 5.2, offset_r=-4.8, angle_deg=0.0, pointed=True, pierced_ratio=0.0, n_pts=36)
        polys.append(_clean_poly(nav.difference(nav.buffer(-0.48, join_style=1))))
        # Criss-cross ultra-slim jaali diamond lattice wires (lots of open air cells!)
        for dx in (-2.4, 0.0, 2.4):
            polys.append(_curved_wire_poly([(dx - 1.8, -2.0), (dx + 1.8, 2.0)], half_w=0.19))
            polys.append(_curved_wire_poly([(dx - 1.8, 2.0), (dx + 1.8, -2.0)], half_w=0.19))
            polys.append(_micro_bezel_ring(dx, 0.0, 0.56 if dx != 0 else 0.78, wall=0.26))
        # Clip lattice cleanly to the marquise outer shell
        polys = [p.intersection(nav.buffer(0.05)) for p in polys]
        add_slim_shoulders(5.4, 1.05, 0.32)
        if use_gems:
            gems.append((0.0, 0.0, sd * 0.88, 0.36))
            gems.append((-2.4, 0.0, max(1.08, sd * 0.58), 0.30))
            gems.append((2.4, 0.0, max(1.08, sd * 0.58), 0.30))

    elif motif == "persian_gul":
        # Layered slender spiral rosebud (2 offset tiers of 5 cupped petals — low profile & airy!)
        polys.append(_micro_bezel_ring(0.0, 0.0, 0.82, wall=0.30))
        for k in range(5):
            a = k * 72.0
            polys.append(_soft_petal_poly(3.25, 2.35, offset_r=0.72, angle_deg=a, pierced_ratio=0.44))
            cupped.append(dict(length=2.85, width=2.05, offset_r=0.78, angle_deg=a, cup_lift=0.26))
            cupped.append(dict(length=1.95, width=1.45, offset_r=0.55, angle_deg=a + 36.0, cup_lift=0.42, z_base_lift=0.22))
        add_slim_shoulders(5.2, 1.15, 0.34)
        if use_gems:
            gems.append((0.0, 0.0, sd * 0.85, 0.44))

    elif motif == "sunburst_mini":
        # Tiny 16-ray delicate miniature sunburst flower with open air gaps between every ray!
        polys.append(_micro_bezel_ring(0.0, 0.0, 1.15, wall=0.36))
        for k in range(16):
            a = k * 22.5
            r_len = 3.15 if k % 2 == 0 else 2.55
            polys.append(_soft_petal_poly(r_len, 0.72, offset_r=1.18, angle_deg=a, pointed=True, pierced_ratio=0.0, n_pts=16))
            rad_tip = 1.18 + r_len + 0.10
            beads.append((rad_tip * math.cos(math.radians(a)), rad_tip * math.sin(math.radians(a)), 0.23 if k % 2 == 0 else 0.18, 0.24))
        add_slim_shoulders(5.2, 1.15, 0.34)
        beads.extend(_circle_beads(0.0, 0.0, 1.38, 12, bead_r=0.18, z_lift=0.30))
        if use_gems:
            gems.append((0.0, 0.0, sd * 1.00, 0.40))

    elif motif == "calla_wrap":
        # Sculptural single-twist calla-lily ribbon curving softly around a tiny diamond stamen
        ribbon = _curved_wire_poly(_scroll_arc_pts(0.0, 0.0, 3.35, 1.05, -165, 175, 32), half_w=0.42)
        polys.append(ribbon)
        polys.append(_micro_bezel_ring(0.0, 0.0, 0.78, wall=0.30))
        cupped.append(dict(length=3.45, width=2.25, offset_r=0.55, angle_deg=25.0, cup_lift=0.45))
        cupped.append(dict(length=2.85, width=1.85, offset_r=0.55, angle_deg=205.0, cup_lift=0.35))
        add_slim_shoulders(5.2, 0.95, 0.34)
        if use_gems:
            gems.append((0.0, 0.0, sd * 0.95, 0.42))

    elif motif == "tulip_cathedral":
        # Petite classic tulip-petal open gallery solitaire
        polys.append(_micro_bezel_ring(0.0, 0.0, 1.18, wall=0.34))
        for k in range(6):
            a = k * 60.0
            polys.append(_soft_petal_poly(2.15, 1.15, offset_r=0.98, angle_deg=a, pierced_ratio=0.36))
            cupped.append(dict(length=1.95, width=0.95, offset_r=1.02, angle_deg=a, cup_lift=0.48))
        add_slim_shoulders(5.0, 1.10, 0.36)
        if use_gems:
            gems.append((0.0, 0.0, sd * 1.15, 0.52))

    elif motif == "peony_halo":
        # 7 ultra-thin scalloped peony petals framing a petite 3-stone floral triad (outer air windows open!)
        polys.append(_micro_bezel_ring(0.0, 0.0, 1.35, wall=0.32))
        for k in range(7):
            a = k * (360.0 / 7.0)
            polys.append(_soft_petal_poly(2.85, 2.05, offset_r=1.18, angle_deg=a, notched=True, pierced_ratio=0.52))
            cupped.append(dict(length=1.25, width=0.82, offset_r=1.15, angle_deg=a, cup_lift=0.26, notched=True))
        add_slim_shoulders(5.3, 1.15, 0.34)
        if use_gems:
            for k in range(3):
                a = math.radians(90.0 + k * 120.0)
                gems.append((0.68 * math.cos(a), 0.68 * math.sin(a), max(1.15, sd * 0.66), 0.38))

    elif motif == "ginkgo_fan":
        # Twin pleated ginkgo fan leaves with pierced micro-veins
        for sx in (-1.0, 1.0):
            base_a = 18.0 if sx > 0 else 198.0
            for da in (-26.0, 0.0, 26.0):
                polys.append(_soft_petal_poly(3.65, 1.48, offset_r=0.45, angle_deg=base_a + da, notched=True, pierced_ratio=0.48))
            cupped.append(dict(length=1.65, width=1.15, offset_r=0.52, angle_deg=base_a, cup_lift=0.26, notched=True))
        polys.append(_micro_bezel_ring(0.0, 0.0, 0.72, wall=0.30))
        add_slim_shoulders(5.3, 1.0, 0.32)
        if use_gems:
            gems.append((0.0, 0.0, sd * 0.84, 0.36))

    else:  # infinity_floret
        # Braided ultra-slim infinity vine topped with 3 tiny graduated open-petal florets
        xs = np.linspace(-5.3, 5.3, 30)
        polys.append(_curved_wire_poly([(float(x), 0.85 * math.sin(x * 0.75)) for x in xs], half_w=0.24))
        polys.append(_curved_wire_poly([(float(x), -0.85 * math.sin(x * 0.75)) for x in xs], half_w=0.24))
        for fx, sc in [(-2.75, 0.76), (0.0, 1.0), (2.75, 0.76)]:
            polys.append(_micro_bezel_ring(fx, 0.0, 0.55 * sc, wall=0.26))
            for k in range(5):
                a = k * 72.0
                p = _soft_petal_poly(1.95 * sc, 1.25 * sc, offset_r=0.42 * sc, angle_deg=a, pierced_ratio=0.36)
                polys.append(sa.translate(p, xoff=fx, yoff=0.0))
            if use_gems:
                gems.append((fx, 0.0, max(1.10, sd * 0.75 * sc), 0.34))
            else:
                beads.append((fx, 0.0, 0.42 * sc, 0.34))

    merged = _ensure_single_connected_crown(unary_union([p for p in polys if p is not None and not p.is_empty]))
    if abs(s - 1.0) > 1e-4 and not merged.is_empty:
        merged = sa.scale(merged, xfact=s, yfact=s, origin=(0.0, 0.0))
        for cp in cupped:
            cp["length"] *= s
            cp["width"] *= s
            cp["offset_r"] *= s
            if "center_uv" in cp:
                cp["center_uv"] = (cp["center_uv"][0] * s, cp["center_uv"][1] * s)
        beads = [(u * s, v * s, r, zl) for (u, v, r, zl) in beads]
        gems = [(u * s, v * s, d, zl) for (u, v, d, zl) in gems]

    return merged, cupped, beads, gems


# ═══════════════════════════════════════════════════════════════════════════════
# 4. MASTER BUILDER FOR ANY OF THE 30 SLIM FLORAL RINGS
# ═══════════════════════════════════════════════════════════════════════════════

def build_floral_atelier_ring(
    spec: Dict[str, Any],
    r_in: float,
    cfg: Dict[str, Any],
    *,
    build_beveled_flow_sheet_fn: Callable,
    build_shank_fn: Callable,
    round_brilliant_fn: Callable[[float], trimesh.Trimesh],
) -> Tuple[List[ComponentNode], List[trimesh.Trimesh]]:
    """Build one of the 30 slim, delicate, pierced-openwork floral rings as multi-part CAD."""
    scale_xy = float(cfg.get("scale_xy", 1.0))
    sheet_th = float(cfg.get("sheet_thickness_mm", spec["sheet_th"]))
    band_w = float(cfg.get("band_width_mm", spec["band_w"]))
    band_th = float(cfg.get("band_thickness_mm", spec["band_th"]))
    dome_h = float(cfg.get("dome_height_mm", spec["dome_h"]))
    edge_soft = float(cfg.get("edge_softness", 0.76))
    stone_mode = str(cfg.get("stone_mode", "default"))
    stone_diam = float(cfg.get("stone_size_mm", cfg.get("stone_diameter_mm", 1.85)))
    mat = str(cfg.get("metal_material", spec["metal"]))

    r_outer = r_in + band_th
    dome_r = max(4.2, spec["crown_span_mm"] * 0.56 * scale_xy)

    crown_poly, cupped_defs, beads_uvr, gem_specs = _build_motif_geometry_spec(
        spec["motif"], scale_xy=scale_xy, stone_mode=stone_mode, stone_diam=stone_diam,
    )

    # Exact shoulder overlap so shank fuses watertightly into the slim floral crown (1 castable body!)
    minx, _, maxx, _ = crown_poly.bounds
    u_join = max(2.8, min(5.4, 0.5 * (maxx - minx) * 0.78))

    # 1. Whisper-slim comfort shank (tapered softly toward floral shoulders)
    shank_mesh = build_shank_fn(
        r_in,
        u_join=u_join,
        bw=band_w,
        bt=band_th,
    )

    # 2. Pierced openwork floral filigree crown (soft quarter-circle rounded bevels, NOT bold boxy!)
    def _surf(u: float, v: float, h: float) -> np.ndarray:
        return _map_uv_to_ring(u, v, h, r_outer=r_outer - 0.16, dome_h=dome_h, dome_r=dome_r)

    th_val = max(0.38, sheet_th)

    def _th_fn(u: float, v: float) -> Tuple[float, float]:
        # Gently slimmed toward outer petal tips for organic non-bold jewelry feel!
        t = min(1.0, math.hypot(u, v) / max(3.5, dome_r))
        top_h = th_val * (1.0 - 0.16 * t)
        return (-0.18, top_h)

    crown_mesh = build_beveled_flow_sheet_fn(
        crown_poly,
        surface_fn=_surf,
        thickness_fn=_th_fn,
        bevel_xy=0.042,
        bevel_z=0.055,
        max_edge=0.44,
        fillet_r=0.016,
        edge_softness=edge_soft,
    )
    # Apply gentle volume-preserving Taubin silk-polish so OBJ surfaces & edges are silky smooth!
    if len(crown_mesh.vertices) > 20:
        try:
            filter_taubin(crown_mesh, lamb=0.40, nu=-0.42, iterations=max(2, int(round(2 + edge_soft * 3))))
            crown_mesh.fix_normals()
        except Exception:
            pass

    nodes: List[ComponentNode] = [
        ComponentNode("shank", "Slim Comfort Band", "shank", mat, shank_mesh),
        ComponentNode("floral_crown", f"{spec['short']} Crown", "filigree", mat, crown_mesh),
    ]

    # 3. Sculpted 3D cupped petals (optional organic 3D blossom lift) as separate editable node
    if cupped_defs:
        petal_meshes = []
        for cd in cupped_defs:
            pm = _build_3d_cupped_petal_mesh(
                length=cd["length"],
                width=cd["width"],
                thickness=max(0.30, th_val * 0.72),
                offset_r=cd["offset_r"],
                angle_deg=cd["angle_deg"],
                r_outer=r_outer - 0.12,
                dome_h=dome_h,
                dome_r=dome_r,
                cup_lift=cd.get("cup_lift", 0.24),
                z_base_lift=cd.get("z_base_lift", th_val * 0.45),
                center_uv=cd.get("center_uv", (0.0, 0.0)),
                notched=cd.get("notched", False),
            )
            petal_meshes.append(pm)
        petals_combined = trimesh.util.concatenate(petal_meshes) if len(petal_meshes) > 1 else petal_meshes[0]
        nodes.append(ComponentNode("petal_details", "Sculpted 3D Petals", "filigree", mat, petals_combined))

    # 4. Micro-milgrain beads & delicate rounded prongs as separate editable node
    detail_parts: List[trimesh.Trimesh] = []
    beads_mesh = _build_micro_beads_on_ring(beads_uvr, r_outer=r_outer - 0.12, dome_h=dome_h, dome_r=dome_r)
    if beads_mesh is not None:
        detail_parts.append(beads_mesh)
    prongs_mesh = _build_delicate_prongs_on_ring(gem_specs, r_outer=r_outer - 0.12, dome_h=dome_h, dome_r=dome_r)
    if prongs_mesh is not None:
        detail_parts.append(prongs_mesh)
    if detail_parts:
        det_all = trimesh.util.concatenate(detail_parts) if len(detail_parts) > 1 else detail_parts[0]
        nodes.append(ComponentNode("micro_beads", "Milgrain & Prongs", "milgrain", mat, det_all))

    # 5. Non-gold faceted gemstones (real separate gemstone objects — NEVER merged into gold STL!)
    gems = _build_gems_on_ring(
        gem_specs,
        r_outer=r_outer - 0.04,
        dome_h=dome_h,
        dome_r=dome_r,
        round_brilliant_fn=round_brilliant_fn,
    )
    return nodes, gems
