"""Complex Traditional Indian (22K) & Arabic/Gulf (21K) Gold Ring CAD Builders.

10 production-grade, lightweight, castable, micro-milgrain, multi-part 3D CAD ring
builders faithful to authentic studio reference photography:
  Indian Heritage (5):
    - ring_7_indian_rajkamal_kundan     : Rajkamal 22K Kundan Floral Chakra Ring
    - ring_8_indian_rajmohini_paisley   : Rajmohini 22K Teardrop Kundan Paisley Ring
    - ring_9_indian_rajwadi_butterfly   : Rajwadi 22K Royal Filigree Cocktail Ring
    - ring_10_indian_jaali_dome         : Indian 22K Sunburst Jaali Dome Ring
    - ring_11_indian_bridal_band        : Indian 22K Bridal Dome Filigree Band
  Arabic & Gulf Heritage (5):
    - ring_12_arabic_alfanan_diamond    : Al-Fanan 21K Emirati Diamond Filigree Ring
    - ring_13_arabic_mashrabiya_panel   : Dubai 21K Geometric Mashrabiya Panel Ring
    - ring_14_arabic_bahraini_oval      : Bahraini 21K Royal Oval Mushabbak Ring
    - ring_15_arabic_bahraini_navette   : Bahraini 21K Pointed Navette Filigree Ring
    - ring_16_arabic_calligraphy_lace   : Arabic 21K Openwork Calligraphy Lace Band
"""
from __future__ import annotations

import math
from typing import Any, Callable, Dict, List, Tuple

import numpy as np
import trimesh
from shapely.geometry import LineString, MultiPolygon, Point, Polygon
from shapely.ops import unary_union

from jewelforge.cad.assemblies import ComponentNode
from jewelforge.cad.primitives import build_curved_tube, csg_union

PI = math.pi
TWO_PI = 2.0 * math.pi


def _largest_poly(geom: Any) -> Polygon:
    if isinstance(geom, MultiPolygon):
        return max(geom.geoms, key=lambda g: g.area)
    return geom


def _micro_milgrain_ring(
    pts_uv: List[Tuple[float, float]],
    surface_fn: Callable[[float, float, float], np.ndarray],
    z_embed: float,
    radius_mm: float = 0.135,
) -> List[trimesh.Trimesh]:
    """Generate fine, low-relief, half-embedded micro-milgrain beads along UV coordinates."""
    proto = trimesh.creation.icosphere(subdivisions=2, radius=radius_mm)
    beads = []
    for u, v in pts_uv:
        b = proto.copy()
        b.apply_translation(surface_fn(u, v, z_embed))
        beads.append(b)
    return beads


def _make_domed_surface(
    r_in: float,
    rx_dome: float,
    ry_dome: float,
    dome_h: float,
    bt: float,
) -> Tuple[
    Callable[[float, float, float], np.ndarray],
    Callable[[float, float], Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]],
]:
    """Smooth convex crown dome seated cleanly on top of the finger cylinder (zero underside bulk!)."""
    r_base = r_in + bt * 0.56

    def surface_fn(u: float, v: float, offset: float = 0.0) -> np.ndarray:
        th = u / r_in
        rho2 = (u / max(1.0, rx_dome)) ** 2 + (v / max(1.0, ry_dome)) ** 2
        lift = dome_h * max(0.0, 1.0 - min(1.0, rho2)) ** 1.15
        rad = r_base + lift + offset
        return np.array([rad * math.sin(th), rad * math.cos(th), v], dtype=np.float64)

    def frame_fn(u: float, v: float) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        eps = 0.05
        p0 = surface_fn(u, v, 0.0)
        tu = surface_fn(u + eps, v, 0.0) - surface_fn(u - eps, v, 0.0)
        tv = surface_fn(u, v + eps, 0.0) - surface_fn(u, v - eps, 0.0)
        n = np.cross(tv, tu)
        n /= max(1e-9, float(np.linalg.norm(n)))
        if float(np.dot(n, p0)) < 0.0:
            n = -n
        tv /= max(1e-9, float(np.linalg.norm(tv)))
        tu = np.cross(tv, n)
        tu /= max(1e-9, float(np.linalg.norm(tu)))
        return p0, tu, tv, n

    return surface_fn, frame_fn


def _make_split_bridge_shank(
    r_in: float,
    u_join: float,
    bw: float,
    bt: float,
    split_v: float,
    build_shank_fn: Callable[..., trimesh.Trimesh],
    surface_fn: Callable[[float, float, float], np.ndarray],
    z_top: float = 0.15,
) -> trimesh.Trimesh:
    """Comfort-fit slim gold shank with twin split cathedral shoulders tying solidly into the crown."""
    shank = build_shank_fn(r_in, u_join=u_join, bw=bw, bt=bt)
    bridges = []
    for sgn_u in (-1.0, 1.0):
        for sgn_v in (-1.0, 1.0):
            pts = []
            for t in np.linspace(0.0, 1.0, 14):
                uu = sgn_u * (u_join * (1.0 - 0.45 * t))
                vv = sgn_v * (bw * 0.24 + (split_v - bw * 0.24) * (t ** 0.85))
                zz = -bt * 0.08 + (z_top + bt * 0.08) * t
                pts.append(surface_fn(uu, vv, zz))
            bridges.append(build_curved_tube(np.asarray(pts), radii=max(0.46, bt * 0.40), n_radial=12))
    return csg_union([shank] + bridges)


def _petal_poly(cx: float, cy: float, angle: float, length: float, width: float, n: int = 24) -> Polygon:
    ca, sa = math.cos(angle), math.sin(angle)
    pts = []
    for i in range(n):
        t = TWO_PI * i / n
        lx = 0.5 * length * (1.0 + math.cos(t))
        ly = 0.5 * width * math.sin(t) * (1.0 - 0.25 * math.cos(t))
        pts.append((cx + lx * ca - ly * sa, cy + lx * sa + ly * ca))
    return Polygon(pts).buffer(0)


# =============================================================================
# 1. RING 7 — INDIAN RAJKAMAL 22K KUNDAN FLORAL CHAKRA RING
# =============================================================================
def build_ring_7_indian_rajkamal_kundan(r_in: float, cfg: Dict[str, Any], helpers: Dict[str, Any]) -> Tuple[List[ComponentNode], List[trimesh.Trimesh]]:
    sc = float(cfg["scale_xy"])
    st = max(0.62, float(cfg["sheet_thickness_mm"]) * 0.92)
    bw = float(cfg["band_width_mm"])
    bt = float(cfg["band_thickness_mm"])
    dome_h = float(cfg["dome_height_mm"]) * 0.52

    surface_fn, frame_fn = _make_domed_surface(r_in, 8.8 * sc, 8.8 * sc, dome_h, bt)

    # Scalloped circular Kundan lotus chakra (center bezel + 8 inner petals + 12 outer scalloped petals)
    center_ring = Point(0, 0).buffer(2.35 * sc, resolution=56)
    mid_ring = Point(0, 0).buffer(5.35 * sc, resolution=64).difference(Point(0, 0).buffer(4.78 * sc, resolution=64))
    outer_ring = Point(0, 0).buffer(8.15 * sc, resolution=72).difference(Point(0, 0).buffer(7.62 * sc, resolution=72))

    parts = [center_ring, mid_ring, outer_ring]
    cutouts = [Point(0, 0).buffer(1.42 * sc, resolution=40)]  # Light aperture under central diamond!

    # 8 inner lotus petal frames (pierced for lightweight castable openwork!)
    for k in range(8):
        ang = k * TWO_PI / 8.0
        parts.append(_petal_poly(1.95 * sc * math.cos(ang), 1.95 * sc * math.sin(ang), ang, 3.35 * sc, 2.35 * sc))
        cutouts.append(_petal_poly(2.45 * sc * math.cos(ang), 2.45 * sc * math.sin(ang), ang, 2.15 * sc, 1.32 * sc))

    # 12 outer scalloped Kundan teardrop cells + delicate outer scalloped halo
    outer_beads_uv = []
    for k in range(12):
        ang = k * TWO_PI / 12.0 + PI / 12.0
        parts.append(_petal_poly(4.85 * sc * math.cos(ang), 4.85 * sc * math.sin(ang), ang, 3.45 * sc, 2.55 * sc))
        cutouts.append(_petal_poly(5.45 * sc * math.cos(ang), 5.45 * sc * math.sin(ang), ang, 2.10 * sc, 1.35 * sc))

    for k in range(72):
        ang = k * TWO_PI / 72.0
        rr = (8.08 + 0.16 * math.cos(12.0 * ang)) * sc
        outer_beads_uv.append((rr * math.cos(ang), rr * math.sin(ang)))

    base_2d = _largest_poly(unary_union(parts).difference(unary_union(cutouts)).buffer(-0.025, quad_segs=18).buffer(+0.025, quad_segs=18))
    proud_2d = unary_union([center_ring, mid_ring, outer_ring]).intersection(base_2d)

    base_m = helpers["build_beveled_flow_sheet"](base_2d, surface_fn, lambda u, v: (-st * 0.44, +st * 0.52), bevel_xy=0.036, bevel_z=0.044, max_edge=0.40)
    proud_m = helpers["build_beveled_flow_sheet"](proud_2d, surface_fn, lambda u, v: (0.04, +st * 0.52 + 0.18), bevel_xy=0.030, bevel_z=0.040, max_edge=0.42)
    mil_beads = _micro_milgrain_ring(outer_beads_uv, surface_fn, st * 0.52 + 0.04, radius_mm=0.14 * sc)

    crown_m = helpers["keep_largest"](csg_union([base_m, proud_m] + mil_beads))
    shank_m = _make_split_bridge_shank(r_in, u_join=7.4 * sc, bw=bw, bt=bt, split_v=3.2 * sc, build_shank_fn=helpers["build_shank"], surface_fn=surface_fn, z_top=st * 0.05)

    gems, prongs = [], []
    if cfg["stone_mode"] != "none":
        g0, p0 = helpers["place_stone"](frame_fn, 0.0, 0.0, st * 0.52 + 0.22, cut="round_brilliant", diam_mm=3.2 * sc, n_prongs=6)
        gems.append(g0)
        prongs.append(p0)
        if cfg["stone_mode"] in ("halo_pave", "center_and_pave"):
            for k in range(8):
                ang = k * TWO_PI / 8.0
                g1, p1 = helpers["place_stone"](frame_fn, 3.45 * sc * math.cos(ang), 3.45 * sc * math.sin(ang), st * 0.52 + 0.06, cut="round_brilliant", diam_mm=1.25 * sc, n_prongs=4)
                gems.append(g1)
                prongs.append(p1)

    mat = cfg["metal_material"]
    nodes = [
        ComponentNode("shank", "22K Gold Split Comfort Shank", "shank", mat, shank_m),
        ComponentNode("filigree_crown", "Rajkamal Kundan Lotus Chakra Crown", "filigree", mat, crown_m, parent_id="shank"),
    ]
    if prongs:
        nodes.append(ComponentNode("prongs_and_seats", "Kundan Center & Petal Stone Seats", "prongs", mat, csg_union(prongs), parent_id="filigree_crown"))
    return nodes, gems


# =============================================================================
# 2. RING 8 — INDIAN RAJMOHINI 22K TEARDROP KUNDAN PAISLEY RING
# =============================================================================
def build_ring_8_indian_rajmohini_paisley(r_in: float, cfg: Dict[str, Any], helpers: Dict[str, Any]) -> Tuple[List[ComponentNode], List[trimesh.Trimesh]]:
    sc = float(cfg["scale_xy"])
    st = max(0.62, float(cfg["sheet_thickness_mm"]) * 0.92)
    bw = float(cfg["band_width_mm"])
    bt = float(cfg["band_thickness_mm"])
    dome_h = float(cfg["dome_height_mm"]) * 0.50

    surface_fn, frame_fn = _make_domed_surface(r_in, 7.6 * sc, 10.6 * sc, dome_h, bt)

    def _teardrop_poly(sx: float, sy: float, y_shift: float = 0.0, n: int = 120) -> Polygon:
        pts = []
        for i in range(n):
            a = TWO_PI * i / n
            # Pointed North (+v), full rounded lobe South (-v) — classic Indian paisley/kairi teardrop!
            vv = sy * math.sin(a) + y_shift
            taper = 0.62 + 0.38 * (1.0 - math.sin(a)) * 0.5
            if math.sin(a) > 0.0:
                taper *= (1.0 - 0.55 * (math.sin(a) ** 1.35))
            uu = sx * math.cos(a) * max(0.06, taper)
            pts.append((uu, vv))
        return Polygon(pts).buffer(0)

    outer_td = _teardrop_poly(7.6 * sc, 9.8 * sc, y_shift=0.8 * sc)
    mid_td = _teardrop_poly(5.1 * sc, 6.7 * sc, y_shift=0.4 * sc)
    inner_td = _teardrop_poly(3.3 * sc, 4.3 * sc, y_shift=0.1 * sc)
    center_hole = _teardrop_poly(2.05 * sc, 2.75 * sc, y_shift=0.1 * sc)

    rim_outer = outer_td.difference(outer_td.buffer(-0.46 * sc, quad_segs=24))
    rim_mid = mid_td.difference(mid_td.buffer(-0.44 * sc, quad_segs=24))
    rim_inner = inner_td.difference(center_hole)

    # 18 radial openwork Kundan petal partitions between mid_td & outer_td + inner_td & mid_td
    spokes = []
    for k in range(18):
        ang = k * TWO_PI / 18.0
        spokes.append(LineString([(0.0, 0.2 * sc), (11.0 * sc * math.cos(ang), 0.2 * sc + 12.0 * sc * math.sin(ang))]).buffer(0.24 * sc, resolution=8))
    lace = unary_union(spokes).intersection(outer_td.difference(inner_td))

    base_2d = _largest_poly(unary_union([rim_outer, rim_mid, rim_inner, lace]).difference(center_hole).buffer(-0.02, quad_segs=18).buffer(+0.02, quad_segs=18))
    proud_2d = unary_union([rim_outer, rim_inner]).intersection(base_2d)

    # Micro-milgrain along exact teardrop outer contour
    ext_line = LineString(list(outer_td.buffer(-0.18 * sc, quad_segs=24).exterior.coords))
    mil_uv = [(ext_line.interpolate(i * ext_line.length / 76.0).x, ext_line.interpolate(i * ext_line.length / 76.0).y) for i in range(76)]

    base_m = helpers["build_beveled_flow_sheet"](base_2d, surface_fn, lambda u, v: (-st * 0.44, +st * 0.52), bevel_xy=0.035, bevel_z=0.044, max_edge=0.38)
    proud_m = helpers["build_beveled_flow_sheet"](proud_2d, surface_fn, lambda u, v: (0.04, +st * 0.52 + 0.16), bevel_xy=0.030, bevel_z=0.040, max_edge=0.40)
    mil_beads = _micro_milgrain_ring(mil_uv, surface_fn, st * 0.52 + 0.04, radius_mm=0.135 * sc)

    crown_m = helpers["keep_largest"](csg_union([base_m, proud_m] + mil_beads))
    shank_m = _make_split_bridge_shank(r_in, u_join=6.4 * sc, bw=bw, bt=bt, split_v=3.0 * sc, build_shank_fn=helpers["build_shank"], surface_fn=surface_fn, z_top=st * 0.05)

    gems, prongs = [], []
    if cfg["stone_mode"] != "none":
        g0, p0 = helpers["place_stone"](frame_fn, 0.0, -0.1 * sc, st * 0.52 + 0.20, cut="pear", diam_mm=4.2 * sc, n_prongs=5)
        gems.append(g0)
        prongs.append(p0)

    mat = cfg["metal_material"]
    nodes = [
        ComponentNode("shank", "22K Gold Split Comfort Shank", "shank", mat, shank_m),
        ComponentNode("filigree_crown", "Rajmohini Paisley Teardrop Kundan Crown", "filigree", mat, crown_m, parent_id="shank"),
    ]
    if prongs:
        nodes.append(ComponentNode("prongs_and_seats", "Pear Kundan Prong Basket", "prongs", mat, csg_union(prongs), parent_id="filigree_crown"))
    return nodes, gems


# =============================================================================
# 3. RING 9 — INDIAN RAJWADI 22K ROYAL FILIGREE BUTTERFLY COCKTAIL RING
# =============================================================================
def build_ring_9_indian_rajwadi_butterfly(r_in: float, cfg: Dict[str, Any], helpers: Dict[str, Any]) -> Tuple[List[ComponentNode], List[trimesh.Trimesh]]:
    sc = float(cfg["scale_xy"])
    st = max(0.62, float(cfg["sheet_thickness_mm"]) * 0.90)
    bw = float(cfg["band_width_mm"])
    bt = float(cfg["band_thickness_mm"])
    dome_h = float(cfg["dome_height_mm"]) * 0.58

    surface_fn, frame_fn = _make_domed_surface(r_in, 7.2 * sc, 12.2 * sc, dome_h, bt)

    # Iconic Rajwadi hourglass / royal double-wing symmetrical silhouette (long along finger North-South!)
    wing_blobs = [Point(0, 0).buffer(4.25 * sc, resolution=56)]
    for sgn_v in (-1.0, 1.0):
        wing_blobs.append(Point(0.0, sgn_v * 6.8 * sc).buffer(4.35 * sc, resolution=56))
        wing_blobs.append(Point(0.0, sgn_v * 9.8 * sc).buffer(2.55 * sc, resolution=48))
        for sgn_u in (-1.0, 1.0):
            wing_blobs.append(Point(sgn_u * 2.3 * sc, sgn_v * 5.2 * sc).buffer(2.45 * sc, resolution=44))
            wing_blobs.append(Point(sgn_u * 2.0 * sc, sgn_v * 8.2 * sc).buffer(2.05 * sc, resolution=44))
    silhouette = unary_union(wing_blobs).buffer(+0.35 * sc, quad_segs=24).buffer(-0.35 * sc, quad_segs=24)

    outer_rim = silhouette.difference(silhouette.buffer(-0.46 * sc, quad_segs=24))
    inner_body = silhouette.buffer(-0.42 * sc, quad_segs=24)

    # Intricate Rajwadi pierced paisley & quatrefoil filigree cutouts (lightweight openwork!)
    cutouts = []
    for sgn_v in (-1.0, 1.0):
        cutouts.append(Point(0.0, sgn_v * 7.2 * sc).buffer(1.15 * sc, resolution=36))
        cutouts.append(Point(0.0, sgn_v * 10.1 * sc).buffer(0.72 * sc, resolution=32))
        for sgn_u in (-1.0, 1.0):
            cutouts.append(_petal_poly(sgn_u * 1.15 * sc, sgn_v * 4.4 * sc, sgn_v * (PI * 0.35 if sgn_u > 0 else PI * 0.65), 2.5 * sc, 1.35 * sc))
            cutouts.append(_petal_poly(sgn_u * 1.05 * sc, sgn_v * 7.6 * sc, sgn_v * (PI * 0.40 if sgn_u > 0 else PI * 0.60), 2.1 * sc, 1.15 * sc))
            cutouts.append(Point(sgn_u * 2.55 * sc, sgn_v * 2.2 * sc).buffer(0.68 * sc, resolution=28))
    # 6 radial petal cutouts around central royal medallion
    for k in range(6):
        ang = k * TWO_PI / 6.0
        cutouts.append(Point(2.55 * sc * math.cos(ang), 2.55 * sc * math.sin(ang)).buffer(0.62 * sc, resolution=24))

    center_med = Point(0, 0).buffer(1.75 * sc, resolution=44)
    filigree_2d = inner_body.difference(unary_union(cutouts))
    base_2d = _largest_poly(unary_union([outer_rim, filigree_2d, center_med]).buffer(-0.025, quad_segs=18).buffer(+0.025, quad_segs=18))
    proud_2d = unary_union([outer_rim, center_med]).intersection(base_2d)

    # Delicate micro-milgrain tracing full royal double-wing perimeter
    ext_line = LineString(list(silhouette.buffer(-0.18 * sc, quad_segs=24).exterior.coords))
    mil_uv = [(ext_line.interpolate(i * ext_line.length / 96.0).x, ext_line.interpolate(i * ext_line.length / 96.0).y) for i in range(96)]

    base_m = helpers["build_beveled_flow_sheet"](base_2d, surface_fn, lambda u, v: (-st * 0.44, +st * 0.50), bevel_xy=0.036, bevel_z=0.044, max_edge=0.40)
    proud_m = helpers["build_beveled_flow_sheet"](proud_2d, surface_fn, lambda u, v: (0.04, +st * 0.50 + 0.14), bevel_xy=0.030, bevel_z=0.038, max_edge=0.42)
    mil_beads = _micro_milgrain_ring(mil_uv, surface_fn, st * 0.50 + 0.04, radius_mm=0.13 * sc)

    crown_m = helpers["keep_largest"](csg_union([base_m, proud_m] + mil_beads))
    shank_m = _make_split_bridge_shank(r_in, u_join=4.6 * sc, bw=bw, bt=bt, split_v=3.4 * sc, build_shank_fn=helpers["build_shank"], surface_fn=surface_fn, z_top=st * 0.05)

    gems, prongs = [], []
    if cfg["stone_mode"] != "none":
        g0, p0 = helpers["place_stone"](frame_fn, 0.0, 0.0, st * 0.50 + 0.16, cut="round_brilliant", diam_mm=2.4 * sc, n_prongs=4)
        gems.append(g0)
        prongs.append(p0)
        for sgn_v in (-1.0, 1.0):
            ga, pa = helpers["place_stone"](frame_fn, 0.0, sgn_v * 4.5 * sc, st * 0.50 + 0.08, cut="round_brilliant", diam_mm=1.45 * sc, n_prongs=4)
            gems.append(ga)
            prongs.append(pa)

    mat = cfg["metal_material"]
    nodes = [
        ComponentNode("shank", "22K Gold Tapered Comfort Shank", "shank", mat, shank_m),
        ComponentNode("filigree_crown", "Rajwadi Royal Winged Filigree Crown", "filigree", mat, crown_m, parent_id="shank"),
    ]
    if prongs:
        nodes.append(ComponentNode("prongs_and_seats", "Rajwadi Accent Stone Bezel Prongs", "prongs", mat, csg_union(prongs), parent_id="filigree_crown"))
    return nodes, gems


# =============================================================================
# 4. RING 10 — INDIAN 22K SUNBURST JAALI DOME RING
# =============================================================================
def build_ring_10_indian_jaali_dome(r_in: float, cfg: Dict[str, Any], helpers: Dict[str, Any]) -> Tuple[List[ComponentNode], List[trimesh.Trimesh]]:
    sc = float(cfg["scale_xy"])
    st = max(0.60, float(cfg["sheet_thickness_mm"]) * 0.88)
    bw = float(cfg["band_width_mm"])
    bt = float(cfg["band_thickness_mm"])
    dome_h = float(cfg["dome_height_mm"]) * 0.78

    surface_fn, frame_fn = _make_domed_surface(r_in, 9.4 * sc, 9.4 * sc, dome_h, bt)

    # Classic Indian circular jaali filigree dome: 4 fine concentric rings + 24 radial spokes + diamond lattice!
    rings = [
        Point(0, 0).buffer(ro * sc, resolution=72).difference(Point(0, 0).buffer(ri * sc, resolution=72))
        for ro, ri in [(9.05, 8.55), (7.10, 6.68), (5.05, 4.66), (2.95, 2.52)]
    ]
    center_flower = Point(0, 0).buffer(1.45 * sc, resolution=48)
    lattice = []
    # 24 delicate radial ribs
    for k in range(24):
        ang = k * TWO_PI / 24.0
        ca, sa = math.cos(ang), math.sin(ang)
        r_start = 1.25 * sc if (k % 2 == 0) else 2.75 * sc
        lattice.append(LineString([(r_start * ca, r_start * sa), (8.80 * sc * ca, 8.80 * sc * sa)]).buffer(0.19 * sc, resolution=6))
    # Criss-cross chevron diamond jaali in middle & outer bands
    for r_in_b, r_out_b, n_zig in [(4.85, 6.88, 24), (6.88, 8.80, 32)]:
        for k in range(n_zig):
            a0 = k * TWO_PI / n_zig
            a1 = (k + 0.5) * TWO_PI / n_zig
            a2 = (k + 1.0) * TWO_PI / n_zig
            lattice.append(LineString([
                (r_in_b * sc * math.cos(a0), r_in_b * sc * math.sin(a0)),
                (r_out_b * sc * math.cos(a1), r_out_b * sc * math.sin(a1)),
                (r_in_b * sc * math.cos(a2), r_in_b * sc * math.sin(a2)),
            ]).buffer(0.18 * sc, cap_style=1, resolution=6))

    base_2d = _largest_poly(unary_union([*rings, center_flower, *lattice]).buffer(-0.025, quad_segs=18).buffer(+0.025, quad_segs=18))
    proud_2d = unary_union([rings[0], rings[2], center_flower]).intersection(base_2d)

    # Subtle micro-milgrain rim along outer circular edge (88 fine half-embedded micro-grains!)
    mil_uv = [(8.82 * sc * math.cos(k * TWO_PI / 88.0), 8.82 * sc * math.sin(k * TWO_PI / 88.0)) for k in range(88)]

    base_m = helpers["build_beveled_flow_sheet"](base_2d, surface_fn, lambda u, v: (-st * 0.42, +st * 0.48), bevel_xy=0.035, bevel_z=0.042, max_edge=0.40)
    proud_m = helpers["build_beveled_flow_sheet"](proud_2d, surface_fn, lambda u, v: (0.04, +st * 0.48 + 0.12), bevel_xy=0.028, bevel_z=0.036, max_edge=0.42)
    mil_beads = _micro_milgrain_ring(mil_uv, surface_fn, st * 0.48 + 0.03, radius_mm=0.14 * sc)

    crown_m = helpers["keep_largest"](csg_union([base_m, proud_m] + mil_beads))
    shank_m = _make_split_bridge_shank(r_in, u_join=7.6 * sc, bw=bw, bt=bt, split_v=3.4 * sc, build_shank_fn=helpers["build_shank"], surface_fn=surface_fn, z_top=st * 0.05)

    gems, prongs = helpers["add_optional_diamonds"](frame_fn, str(cfg.get("stone_mode", "none")), float(cfg.get("stone_diameter_mm", 2.3)) * sc, st * 0.48 + 0.14, halo_r=4.2 * sc, halo_count=8)
    mat = cfg["metal_material"]
    nodes = [
        ComponentNode("shank", "22K Gold Comfort-Fit Shank", "shank", mat, shank_m),
        ComponentNode("filigree_crown", "Sunburst Jaali Pierced Gold Dome", "filigree", mat, crown_m, parent_id="shank"),
    ]
    if prongs:
        nodes.append(ComponentNode("prongs_and_seats", "Optional Center Stone Prongs", "prongs", mat, csg_union(prongs), parent_id="filigree_crown"))
    return nodes, gems


# =============================================================================
# 5. RING 11 — INDIAN 22K BRIDAL DOME FILIGREE BAND
# =============================================================================
def build_ring_11_indian_bridal_band(r_in: float, cfg: Dict[str, Any], helpers: Dict[str, Any]) -> Tuple[List[ComponentNode], List[trimesh.Trimesh]]:
    sc = float(cfg["scale_xy"])
    st = max(0.62, float(cfg["sheet_thickness_mm"]) * 0.90)
    bw = max(2.4, float(cfg["band_width_mm"]) * 1.12)
    bt = float(cfg["band_thickness_mm"])
    dome_h = float(cfg["dome_height_mm"]) * 0.56

    surface_fn, frame_fn = helpers["make_finger_surface"](r_in, half_l=6.2 * sc, u_fade=15.0 * sc, crown_h=dome_h, bt_mid=bt)

    # Wide tapered bridal dome silhouette (wraps generously 15mm east-west around finger!)
    u_lim = 15.0 * sc
    pts_top, pts_bot = [], []
    for u_val in np.linspace(-u_lim, u_lim, 80):
        frac = abs(u_val) / u_lim
        hw = bw * 0.50 + (5.25 * sc - bw * 0.50) * (math.cos(PI * 0.5 * frac) ** 0.85)
        pts_top.append((u_val, +hw))
        pts_bot.append((u_val, -hw))
    band_full = Polygon(pts_top + list(reversed(pts_bot))).buffer(0)
    outer_border = band_full.difference(band_full.buffer(-0.42 * sc, quad_segs=24))

    # 5 linked pierced floral bridal medallions + openwork filigree arches (featherlight vs solid dome!)
    cutouts = []
    med_centers = [(-8.6, 0.0, 1.35), (-4.4, 0.0, 1.72), (0.0, 0.0, 2.05), (+4.4, 0.0, 1.72), (+8.6, 0.0, 1.35)]
    med_rings = []
    for cu, cv, mr in med_centers:
        cu_s, mr_s = cu * sc, mr * sc
        med_rings.append(Point(cu_s, cv).buffer(mr_s, resolution=40).difference(Point(cu_s, cv).buffer(mr_s - 0.36 * sc, resolution=40)))
        for k in range(6):
            ang = k * TWO_PI / 6.0
            cutouts.append(Point(cu_s + mr_s * 0.56 * math.cos(ang), mr_s * 0.56 * math.sin(ang)).buffer(mr_s * 0.24, resolution=20))
        # Upper & lower crescent filigree openings flanking each medallion
        for sgn_v in (-1.0, 1.0):
            if abs(cu) <= 9.0:
                cutouts.append(Point(cu_s, sgn_v * (mr_s + 1.05 * sc)).buffer(0.68 * sc, resolution=24))
    for cu in (-11.6, -6.5, -2.2, 2.2, 6.5, 11.6):
        for sgn_v in (-1.0, 1.0):
            cutouts.append(Point(cu * sc, sgn_v * 1.45 * sc).buffer(0.55 * sc, resolution=20))

    filigree_2d = band_full.difference(unary_union(cutouts))
    base_2d = _largest_poly(unary_union([filigree_2d, outer_border, *med_rings]).buffer(-0.025, quad_segs=18).buffer(+0.025, quad_segs=18))
    proud_2d = unary_union([outer_border, *med_rings]).intersection(base_2d)

    # Fine twin micro-milgrain rails tracing upper & lower tapered dome borders
    mil_uv = []
    for sgn_v in (-1.0, 1.0):
        for u_val in np.linspace(-14.2 * sc, 14.2 * sc, 72):
            frac = abs(u_val) / u_lim
            hw = bw * 0.50 + (5.25 * sc - bw * 0.50) * (math.cos(PI * 0.5 * frac) ** 0.85) - 0.17 * sc
            mil_uv.append((u_val, sgn_v * hw))

    base_m = helpers["build_beveled_flow_sheet"](base_2d, surface_fn, lambda u, v: (-st * 0.42, +st * 0.52), bevel_xy=0.036, bevel_z=0.044, max_edge=0.40)
    proud_m = helpers["build_beveled_flow_sheet"](proud_2d, surface_fn, lambda u, v: (0.04, +st * 0.52 + 0.14), bevel_xy=0.030, bevel_z=0.038, max_edge=0.42)
    mil_beads = _micro_milgrain_ring(mil_uv, surface_fn, st * 0.52 + 0.03, radius_mm=0.13 * sc)

    crown_m = helpers["keep_largest"](csg_union([base_m, proud_m] + mil_beads))
    shank_m = helpers["build_shank"](r_in, u_join=13.8 * sc, bw=bw, bt=bt)

    gems, prongs = helpers["add_optional_diamonds"](frame_fn, str(cfg.get("stone_mode", "none")), float(cfg.get("stone_diameter_mm", 2.0)) * sc, st * 0.52 + 0.16, halo_r=3.8 * sc, halo_count=6, halo_aspect=0.55)
    mat = cfg["metal_material"]
    nodes = [
        ComponentNode("shank", "22K Gold Comfort-Fit Band Shank", "shank", mat, shank_m),
        ComponentNode("filigree_crown", "Indian Bridal Dome Floral Medallion Crown", "filigree", mat, crown_m, parent_id="shank"),
    ]
    if prongs:
        nodes.append(ComponentNode("prongs_and_seats", "Bridal Medallion Stone Seats", "prongs", mat, csg_union(prongs), parent_id="filigree_crown"))
    return nodes, gems


# =============================================================================
# 6. RING 12 — AL-FANAN 21K EMIRATI DIAMOND FILIGREE RING
# =============================================================================
def build_ring_12_arabic_alfanan_diamond(r_in: float, cfg: Dict[str, Any], helpers: Dict[str, Any]) -> Tuple[List[ComponentNode], List[trimesh.Trimesh]]:
    sc = float(cfg["scale_xy"])
    st = max(0.60, float(cfg["sheet_thickness_mm"]) * 0.88)
    bw = max(2.2, float(cfg["band_width_mm"]) * 1.15)
    bt = float(cfg["band_thickness_mm"])
    dome_h = float(cfg["dome_height_mm"]) * 0.42

    surface_fn, frame_fn = helpers["make_finger_surface"](r_in, half_l=9.6 * sc, u_fade=13.8 * sc, crown_h=dome_h, bt_mid=bt)

    # Signature Al-Fanan rotated 45-degree diamond lozenge crown + lattice filigree shoulder band!
    D_u, D_v = 8.4 * sc, 9.2 * sc
    lozenge = Polygon([(0, D_v), (D_u, 0), (0, -D_v), (-D_u, 0)]).buffer(0.28 * sc, join_style=1, quad_segs=16)
    loz_rim = lozenge.difference(lozenge.buffer(-0.46 * sc, quad_segs=18))
    inner_loz = Polygon([(0, D_v * 0.56), (D_u * 0.56, 0), (0, -D_v * 0.56), (-D_u * 0.56, 0)]).buffer(0.18 * sc, join_style=1, quad_segs=12)
    inner_loz_rim = inner_loz.difference(inner_loz.buffer(-0.38 * sc, quad_segs=14))

    # Interlaced Emirati arabesque scrolls & quatrefoil petals inside the diamond lozenge
    arabesque = [
        Point(0, 0).buffer(1.45 * sc, resolution=40),
        LineString([(-D_u * 0.92, 0), (D_u * 0.92, 0)]).buffer(0.24 * sc, resolution=8),
        LineString([(0, -D_v * 0.92), (0, D_v * 0.92)]).buffer(0.24 * sc, resolution=8),
    ]
    for sgn_u in (-1.0, 1.0):
        for sgn_v in (-1.0, 1.0):
            # Curved scroll loops filling all 4 triangular diamond quadrants
            arabesque.append(Point(sgn_u * 2.55 * sc, sgn_v * 2.75 * sc).buffer(1.48 * sc, resolution=32).difference(Point(sgn_u * 2.55 * sc, sgn_v * 2.75 * sc).buffer(0.96 * sc, resolution=32)))
            arabesque.append(Point(sgn_u * 1.45 * sc, sgn_v * 5.25 * sc).buffer(0.95 * sc, resolution=28).difference(Point(sgn_u * 1.45 * sc, sgn_v * 5.25 * sc).buffer(0.54 * sc, resolution=28)))
            arabesque.append(Point(sgn_u * 4.85 * sc, sgn_v * 1.55 * sc).buffer(0.95 * sc, resolution=28).difference(Point(sgn_u * 4.85 * sc, sgn_v * 1.55 * sc).buffer(0.54 * sc, resolution=28)))
    arabesque_in = unary_union(arabesque).intersection(lozenge)

    # Pierced Arabian lattice shoulders tying the lozenge seamlessly into the band
    sh_full = Polygon([(-13.8 * sc, -bw * 0.62), (13.8 * sc, -bw * 0.62), (13.8 * sc, bw * 0.62), (-13.8 * sc, bw * 0.62)])
    sh_rim = sh_full.difference(sh_full.buffer(-0.36 * sc, quad_segs=12))
    sh_cuts = []
    for sgn_u in (-1.0, 1.0):
        for cu in (8.6, 10.6, 12.2):
            sh_cuts.append(Polygon([(sgn_u * (cu - 0.65) * sc, 0), (sgn_u * cu * sc, 0.72 * sc), (sgn_u * (cu + 0.65) * sc, 0), (sgn_u * cu * sc, -0.72 * sc)]))
    sh_lace = unary_union([sh_rim, sh_full.difference(unary_union(sh_cuts))])

    base_2d = _largest_poly(unary_union([loz_rim, inner_loz_rim, arabesque_in, sh_lace]).buffer(-0.025, quad_segs=18).buffer(+0.025, quad_segs=18))
    proud_2d = unary_union([loz_rim, inner_loz_rim, Point(0, 0).buffer(1.45 * sc)]).intersection(base_2d)

    # Crisp micro-milgrain lining all 4 sides of the rotated diamond lozenge!
    ext_line = LineString(list(lozenge.buffer(-0.20 * sc, quad_segs=18).exterior.coords))
    mil_uv = [(ext_line.interpolate(i * ext_line.length / 80.0).x, ext_line.interpolate(i * ext_line.length / 80.0).y) for i in range(80)]

    base_m = helpers["build_beveled_flow_sheet"](base_2d, surface_fn, lambda u, v: (-st * 0.42, +st * 0.50), bevel_xy=0.034, bevel_z=0.042, max_edge=0.38)
    proud_m = helpers["build_beveled_flow_sheet"](proud_2d, surface_fn, lambda u, v: (0.04, +st * 0.50 + 0.14), bevel_xy=0.028, bevel_z=0.036, max_edge=0.40)
    mil_beads = _micro_milgrain_ring(mil_uv, surface_fn, st * 0.50 + 0.04, radius_mm=0.13 * sc)

    crown_m = helpers["keep_largest"](csg_union([base_m, proud_m] + mil_beads))
    shank_m = helpers["build_shank"](r_in, u_join=12.8 * sc, bw=bw * 1.15, bt=bt)

    gems, prongs = helpers["add_optional_diamonds"](frame_fn, str(cfg.get("stone_mode", "none")), float(cfg.get("stone_diameter_mm", 2.2)) * sc, st * 0.50 + 0.16, halo_r=3.6 * sc, halo_count=8)
    mat = cfg["metal_material"]
    nodes = [
        ComponentNode("shank", "21K Gold Lattice Shoulder Shank", "shank", mat, shank_m),
        ComponentNode("filigree_crown", "Al-Fanan Emirati Diamond Filigree Crown", "filigree", mat, crown_m, parent_id="shank"),
    ]
    if prongs:
        nodes.append(ComponentNode("prongs_and_seats", "Optional Center Stone Prongs", "prongs", mat, csg_union(prongs), parent_id="filigree_crown"))
    return nodes, gems


# =============================================================================
# 7. RING 13 — DUBAI 21K GEOMETRIC MASHRABIYA STAR PANEL RING
# =============================================================================
def build_ring_13_arabic_mashrabiya_panel(r_in: float, cfg: Dict[str, Any], helpers: Dict[str, Any]) -> Tuple[List[ComponentNode], List[trimesh.Trimesh]]:
    sc = float(cfg["scale_xy"])
    st = max(0.64, float(cfg["sheet_thickness_mm"]) * 0.94)
    bw = max(2.8, float(cfg["band_width_mm"]) * 1.45)
    bt = float(cfg["band_thickness_mm"])
    dome_h = float(cfg["dome_height_mm"]) * 0.34

    surface_fn, frame_fn = helpers["make_finger_surface"](r_in, half_l=5.2 * sc, u_fade=15.0 * sc, crown_h=dome_h, bt_mid=bt)

    # Architectural Dubai rectangular panel (14.4mm x 7.4mm) with geometric Mashrabiya 8-point faceted stars + mesh band!
    pw, ph = 7.2 * sc, 3.7 * sc
    panel = Polygon([(-pw, -ph), (pw, -ph), (pw, ph), (-pw, ph)]).buffer(0.22 * sc, join_style=1, quad_segs=12)
    panel_rim = panel.difference(panel.buffer(-0.46 * sc, quad_segs=14))

    # Crisp repeating 4x2 geometric Mashrabiya diamond-star grid with lightweight pierced apertures!
    grid_parts = [panel_rim]
    cell_w, cell_h = (2.0 * pw - 0.8 * sc) / 4.0, (2.0 * ph - 0.8 * sc) / 2.0
    star_pyramids = []
    for ix in range(4):
        for iy in range(2):
            cx = -pw + 0.4 * sc + (ix + 0.5) * cell_w
            cy = -ph + 0.4 * sc + (iy + 0.5) * cell_h
            # Diamond outer frame + crossed X diagonals (iconic Gulf diamond-cut geometric star!)
            d_poly = Polygon([(cx, cy + cell_h * 0.48), (cx + cell_w * 0.48, cy), (cx, cy - cell_h * 0.48), (cx - cell_w * 0.48, cy)])
            grid_parts.append(d_poly.difference(d_poly.buffer(-0.28 * sc)))
            grid_parts.append(LineString([(cx - cell_w * 0.48, cy - cell_h * 0.48), (cx + cell_w * 0.48, cy + cell_h * 0.48)]).buffer(0.18 * sc, resolution=6))
            grid_parts.append(LineString([(cx - cell_w * 0.48, cy + cell_h * 0.48), (cx + cell_w * 0.48, cy - cell_h * 0.48)]).buffer(0.18 * sc, resolution=6))
            # Crisp raised 3D faceted pyramid diamond star at each cell center!
            p0, tu, tv, n = frame_fn(cx, cy)
            pyr_v = np.array([
                p0 + tu * (-cell_w * 0.34) + tv * 0.0 + n * (st * 0.46),
                p0 + tu * 0.0 + tv * (+cell_h * 0.34) + n * (st * 0.46),
                p0 + tu * (+cell_w * 0.34) + tv * 0.0 + n * (st * 0.46),
                p0 + tu * 0.0 + tv * (-cell_h * 0.34) + n * (st * 0.46),
                p0 + n * (st * 0.46 + 0.68 * sc),  # Crisp 3D faceted peak!
                p0 + n * (st * 0.10),               # Base anchor fused solidly into panel!
            ])
            pyr_f = np.array([
                [0, 1, 4], [1, 2, 4], [2, 3, 4], [3, 0, 4],
                [1, 0, 5], [2, 1, 5], [3, 2, 5], [0, 3, 5],
            ])
            pm = trimesh.Trimesh(vertices=pyr_v, faces=pyr_f, process=True)
            pm.fix_normals()
            star_pyramids.append(pm)

    # Woven Gulf mesh textured shoulders tapering cleanly into comfort shank
    sh_full = Polygon([(-14.6 * sc, -bw * 0.56), (14.6 * sc, -bw * 0.56), (14.6 * sc, bw * 0.56), (-14.6 * sc, bw * 0.56)])
    sh_rim = sh_full.difference(sh_full.buffer(-0.40 * sc, quad_segs=10))
    sh_cuts = []
    for sgn_u in (-1.0, 1.0):
        for cu in np.linspace(8.2, 13.4, 5):
            for cv in (-0.85, 0.85):
                sh_cuts.append(Point(sgn_u * cu * sc, cv * sc).buffer(0.38 * sc, resolution=12))
    sh_mesh = unary_union([sh_rim, sh_full.difference(unary_union(sh_cuts))])

    base_2d = _largest_poly(unary_union([*grid_parts, sh_mesh]).buffer(-0.02, quad_segs=16).buffer(+0.02, quad_segs=16))
    proud_2d = panel_rim.intersection(base_2d)

    # Subtle micro-milgrain lining top & bottom rectangular panel rails
    mil_uv = []
    for sgn_v in (-1.0, 1.0):
        for u_val in np.linspace(-pw + 0.25 * sc, pw - 0.25 * sc, 36):
            mil_uv.append((u_val, sgn_v * (ph - 0.16 * sc)))

    base_m = helpers["build_beveled_flow_sheet"](base_2d, surface_fn, lambda u, v: (-st * 0.42, +st * 0.50), bevel_xy=0.032, bevel_z=0.040, max_edge=0.38)
    proud_m = helpers["build_beveled_flow_sheet"](proud_2d, surface_fn, lambda u, v: (0.04, +st * 0.50 + 0.16), bevel_xy=0.026, bevel_z=0.034, max_edge=0.40)
    mil_beads = _micro_milgrain_ring(mil_uv, surface_fn, st * 0.50 + 0.12, radius_mm=0.13 * sc)

    crown_m = helpers["keep_largest"](csg_union([base_m, proud_m] + star_pyramids + mil_beads))
    shank_m = helpers["build_shank"](r_in, u_join=13.6 * sc, bw=bw, bt=bt)

    gems, prongs = helpers["add_optional_diamonds"](frame_fn, str(cfg.get("stone_mode", "none")), float(cfg.get("stone_diameter_mm", 1.8)) * sc, st * 0.50 + 0.55, halo_r=2.8 * sc, halo_count=6, halo_aspect=0.6)
    mat = cfg["metal_material"]
    nodes = [
        ComponentNode("shank", "21K Gold Textured Mesh Band Shank", "shank", mat, shank_m),
        ComponentNode("filigree_crown", "Dubai Mashrabiya Faceted Geometric Star Panel", "filigree", mat, crown_m, parent_id="shank"),
    ]
    if prongs:
        nodes.append(ComponentNode("prongs_and_seats", "Optional Center Stone Prongs", "prongs", mat, csg_union(prongs), parent_id="filigree_crown"))
    return nodes, gems


# =============================================================================
# 8. RING 14 — BAHRAINI 21K ROYAL OVAL MUSHABBAK RING
# =============================================================================
def build_ring_14_arabic_bahraini_oval(r_in: float, cfg: Dict[str, Any], helpers: Dict[str, Any]) -> Tuple[List[ComponentNode], List[trimesh.Trimesh]]:
    sc = float(cfg["scale_xy"])
    st = max(0.60, float(cfg["sheet_thickness_mm"]) * 0.86)
    bw = float(cfg["band_width_mm"])
    bt = float(cfg["band_thickness_mm"])
    dome_h = float(cfg["dome_height_mm"]) * 0.72

    surface_fn, frame_fn = _make_domed_surface(r_in, 7.6 * sc, 11.4 * sc, dome_h, bt)

    def _oval(rx: float, ry: float, n: int = 96) -> Polygon:
        return Polygon([(rx * math.cos(TWO_PI * i / n), ry * math.sin(TWO_PI * i / n)) for i in range(n)]).buffer(0)

    # Iconic Bahraini elongated oval mushabbak lace shield (14.4mm x 21.6mm!)
    ov_outer = _oval(7.2 * sc, 10.8 * sc)
    ov_mid = _oval(5.2 * sc, 7.8 * sc)
    ov_inner = _oval(3.0 * sc, 4.5 * sc)

    rims = [
        ov_outer.difference(_oval(6.72 * sc, 10.28 * sc)),
        ov_mid.difference(_oval(4.80 * sc, 7.36 * sc)),
        ov_inner.difference(_oval(2.60 * sc, 4.06 * sc)),
    ]
    center_star = Point(0, 0).buffer(1.42 * sc, resolution=40)

    # Fine radial mushabbak lancet petals & scalloped openwork arches across both oval tiers!
    lace = []
    for k in range(28):
        ang = k * TWO_PI / 28.0
        ca, sa = math.cos(ang), math.sin(ang)
        r0_u, r0_v = (2.8 * sc * ca, 4.2 * sc * sa) if (k % 2 == 0) else (5.0 * sc * ca, 7.5 * sc * sa)
        lace.append(LineString([(r0_u, r0_v), (7.0 * sc * ca, 10.5 * sc * sa)]).buffer(0.19 * sc, resolution=6))
    for k in range(24):
        a0, a1, a2 = k * TWO_PI / 24.0, (k + 0.5) * TWO_PI / 24.0, (k + 1.0) * TWO_PI / 24.0
        lace.append(LineString([
            (5.0 * sc * math.cos(a0), 7.5 * sc * math.sin(a0)),
            (6.9 * sc * math.cos(a1), 10.4 * sc * math.sin(a1)),
            (5.0 * sc * math.cos(a2), 7.5 * sc * math.sin(a2)),
        ]).buffer(0.18 * sc, cap_style=1, resolution=6))
    for k in range(12):
        ang = k * TWO_PI / 12.0
        lace.append(LineString([(0, 0), (2.85 * sc * math.cos(ang), 4.25 * sc * math.sin(ang))]).buffer(0.20 * sc, resolution=6))

    base_2d = _largest_poly(unary_union([*rims, center_star, *lace]).buffer(-0.025, quad_segs=18).buffer(+0.025, quad_segs=18))
    proud_2d = unary_union([rims[0], rims[2], center_star]).intersection(base_2d)

    # Delicate micro-milgrain halo along full oval mushabbak edge (88 micro-beads!)
    mil_uv = [(7.02 * sc * math.cos(k * TWO_PI / 88.0), 10.54 * sc * math.sin(k * TWO_PI / 88.0)) for k in range(88)]

    base_m = helpers["build_beveled_flow_sheet"](base_2d, surface_fn, lambda u, v: (-st * 0.42, +st * 0.48), bevel_xy=0.035, bevel_z=0.042, max_edge=0.40)
    proud_m = helpers["build_beveled_flow_sheet"](proud_2d, surface_fn, lambda u, v: (0.04, +st * 0.48 + 0.13), bevel_xy=0.028, bevel_z=0.036, max_edge=0.42)
    mil_beads = _micro_milgrain_ring(mil_uv, surface_fn, st * 0.48 + 0.03, radius_mm=0.135 * sc)

    crown_m = helpers["keep_largest"](csg_union([base_m, proud_m] + mil_beads))
    shank_m = _make_split_bridge_shank(r_in, u_join=6.4 * sc, bw=bw, bt=bt, split_v=3.6 * sc, build_shank_fn=helpers["build_shank"], surface_fn=surface_fn, z_top=st * 0.05)

    gems, prongs = helpers["add_optional_diamonds"](frame_fn, str(cfg.get("stone_mode", "none")), float(cfg.get("stone_diameter_mm", 2.2)) * sc, st * 0.48 + 0.15, halo_r=3.4 * sc, halo_count=8, halo_aspect=1.45)
    mat = cfg["metal_material"]
    nodes = [
        ComponentNode("shank", "21K Gold Split Comfort Shank", "shank", mat, shank_m),
        ComponentNode("filigree_crown", "Bahraini Royal Oval Mushabbak Lace Crown", "filigree", mat, crown_m, parent_id="shank"),
    ]
    if prongs:
        nodes.append(ComponentNode("prongs_and_seats", "Optional Center Stone Prongs", "prongs", mat, csg_union(prongs), parent_id="filigree_crown"))
    return nodes, gems


# =============================================================================
# 9. RING 15 — BAHRAINI 21K POINTED NAVETTE FILIGREE RING
# =============================================================================
def build_ring_15_arabic_bahraini_navette(r_in: float, cfg: Dict[str, Any], helpers: Dict[str, Any]) -> Tuple[List[ComponentNode], List[trimesh.Trimesh]]:
    sc = float(cfg["scale_xy"])
    st = max(0.60, float(cfg["sheet_thickness_mm"]) * 0.86)
    bw = float(cfg["band_width_mm"])
    bt = float(cfg["band_thickness_mm"])
    dome_h = float(cfg["dome_height_mm"]) * 0.64

    surface_fn, frame_fn = _make_domed_surface(r_in, 6.2 * sc, 12.6 * sc, dome_h, bt)

    def _navette(hw: float, hl: float, n: int = 120) -> Polygon:
        pts = []
        for i in range(n):
            a = TWO_PI * i / n
            c, s = math.cos(a), math.sin(a)
            pts.append((hw * c * ((max(0.0, 1.0 - 0.88 * s * s)) ** 0.34), hl * s))
        return Polygon(pts).buffer(0)

    # Dramatic Bahraini pointed-marquise crown (11.2mm x 24.4mm) with symmetric chevron leaf filigree!
    nav_out = _navette(5.6 * sc, 12.2 * sc)
    nav_in = _navette(3.5 * sc, 7.6 * sc)
    rim_out = nav_out.difference(_navette(5.14 * sc, 11.68 * sc))
    rim_in = nav_in.difference(_navette(3.12 * sc, 7.18 * sc))

    # Central spine + symmetrical Arabian palm-frond chevron ribs radiating cleanly to the pointed rim!
    ribs = [
        LineString([(0, -11.8 * sc), (0, 11.8 * sc)]).buffer(0.28 * sc, resolution=8),
        LineString([(-5.2 * sc, 0), (5.2 * sc, 0)]).buffer(0.24 * sc, resolution=8),
        Point(0, 0).buffer(1.40 * sc, resolution=36),
    ]
    for sgn_v in (-1.0, 1.0):
        for y0 in (1.4, 3.2, 5.0, 6.8, 8.6, 10.2):
            for sgn_u in (-1.0, 1.0):
                ribs.append(LineString([(0.0, sgn_v * y0 * sc), (sgn_u * 5.6 * sc, sgn_v * (y0 + 1.8) * sc)]).buffer(0.20 * sc, resolution=6))
                if y0 <= 6.8:
                    ribs.append(LineString([(0.0, sgn_v * (y0 + 1.6) * sc), (sgn_u * 4.8 * sc, sgn_v * (y0 - 0.3) * sc)]).buffer(0.17 * sc, resolution=6))
    lace = unary_union(ribs).intersection(nav_out)

    base_2d = _largest_poly(unary_union([rim_out, rim_in, lace]).buffer(-0.025, quad_segs=18).buffer(+0.025, quad_segs=18))
    proud_2d = unary_union([rim_out, Point(0, 0).buffer(1.40 * sc)]).intersection(base_2d)

    # Fine micro-milgrain tracing exact pointed-marquise perimeter
    ext_line = LineString(list(nav_out.buffer(-0.18 * sc, quad_segs=20).exterior.coords))
    mil_uv = [(ext_line.interpolate(i * ext_line.length / 88.0).x, ext_line.interpolate(i * ext_line.length / 88.0).y) for i in range(88)]

    base_m = helpers["build_beveled_flow_sheet"](base_2d, surface_fn, lambda u, v: (-st * 0.42, +st * 0.48), bevel_xy=0.035, bevel_z=0.042, max_edge=0.38)
    proud_m = helpers["build_beveled_flow_sheet"](proud_2d, surface_fn, lambda u, v: (0.04, +st * 0.48 + 0.13), bevel_xy=0.028, bevel_z=0.036, max_edge=0.40)
    mil_beads = _micro_milgrain_ring(mil_uv, surface_fn, st * 0.48 + 0.03, radius_mm=0.13 * sc)

    crown_m = helpers["keep_largest"](csg_union([base_m, proud_m] + mil_beads))
    shank_m = _make_split_bridge_shank(r_in, u_join=5.1 * sc, bw=bw, bt=bt, split_v=3.4 * sc, build_shank_fn=helpers["build_shank"], surface_fn=surface_fn, z_top=st * 0.05)

    gems, prongs = helpers["add_optional_diamonds"](frame_fn, str(cfg.get("stone_mode", "none")), float(cfg.get("stone_diameter_mm", 2.2)) * sc, st * 0.48 + 0.15, halo_r=3.0 * sc, halo_count=8, halo_aspect=1.85)
    mat = cfg["metal_material"]
    nodes = [
        ComponentNode("shank", "21K Gold Slender Comfort Shank", "shank", mat, shank_m),
        ComponentNode("filigree_crown", "Bahraini Pointed Navette Chevron Filigree Crown", "filigree", mat, crown_m, parent_id="shank"),
    ]
    if prongs:
        nodes.append(ComponentNode("prongs_and_seats", "Optional Navette Stone Prongs", "prongs", mat, csg_union(prongs), parent_id="filigree_crown"))
    return nodes, gems


# =============================================================================
# 10. RING 16 — ARABIC 21K OPENWORK CALLIGRAPHY LACE BAND
# =============================================================================
def build_ring_16_arabic_calligraphy_lace(r_in: float, cfg: Dict[str, Any], helpers: Dict[str, Any]) -> Tuple[List[ComponentNode], List[trimesh.Trimesh]]:
    sc = float(cfg["scale_xy"])
    st = max(0.64, float(cfg["sheet_thickness_mm"]) * 0.96)
    bt = max(1.05, float(cfg["band_thickness_mm"]))
    band_hw = 3.25 * sc  # 6.5mm airy openwork calligraphy lace height!

    # Full-360° cylindrical surface so the Arabic calligraphic scrollwork wraps continuously with ZERO seam!
    r_mid = r_in + bt * 0.50
    circ = TWO_PI * r_in

    def cyl_surface(u: float, v: float, offset: float = 0.0) -> np.ndarray:
        th = u / r_in
        rad = r_mid + offset
        return np.array([rad * math.sin(th), rad * math.cos(th), v], dtype=np.float64)

    def cyl_frame(u: float, v: float) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        th = u / r_in
        p0 = cyl_surface(u, v, 0.0)
        n = np.array([math.sin(th), math.cos(th), 0.0], dtype=np.float64)
        tu = np.array([math.cos(th), -math.sin(th), 0.0], dtype=np.float64)
        tv = np.array([0.0, 0.0, 1.0], dtype=np.float64)
        return p0, tu, tv, n

    # Build continuous 180-degree front calligraphy lace + 180-degree back calligraphy lace seamlessly fused!
    # Flowing Arabian Thuluth-inspired calligraphic S-flourishes, arched alif strokes, and diacritic diamonds!
    def _build_half_lace(u0: float, u1: float) -> trimesh.Trimesh:
        parts = [
            # Slim top & bottom structural framing rails (keeps all calligraphic strokes watertight & castable!)
            LineString([(u0 - 0.6, +band_hw), (u1 + 0.6, +band_hw)]).buffer(0.36 * sc, cap_style=2, resolution=8),
            LineString([(u0 - 0.6, -band_hw), (u1 + 0.6, -band_hw)]).buffer(0.36 * sc, cap_style=2, resolution=8),
        ]
        # 5 repeating calligraphic motif bays per half-circumference (= 10 bays around full 360° band!)
        n_bays = 5
        bay_w = (u1 - u0) / n_bays
        for i in range(n_bays):
            bu = u0 + (i + 0.5) * bay_w
            # Sweeping Arabic S-stroke ribbon connecting bottom-left to top-right
            s_pts = [
                (bu - bay_w * 0.48, -band_hw * 0.85),
                (bu - bay_w * 0.16, -band_hw * 0.58),
                (bu + bay_w * 0.08, +band_hw * 0.12),
                (bu + bay_w * 0.34, +band_hw * 0.72),
                (bu + bay_w * 0.50, +band_hw * 0.85),
            ]
            parts.append(LineString(s_pts).buffer(0.32 * sc, cap_style=1, join_style=1, resolution=10))
            # Counter-curved bowl stroke (Arabic nun / waw swoop!)
            bowl_pts = [
                (bu - bay_w * 0.44, +band_hw * 0.82),
                (bu - bay_w * 0.32, +band_hw * 0.10),
                (bu - bay_w * 0.05, -band_hw * 0.44),
                (bu + bay_w * 0.28, -band_hw * 0.32),
                (bu + bay_w * 0.44, -band_hw * 0.82),
            ]
            parts.append(LineString(bowl_pts).buffer(0.28 * sc, cap_style=1, join_style=1, resolution=10))
            # Elegant vertical slanted alif accent + diamond diacritic dot (nuqta!)
            parts.append(LineString([(bu - bay_w * 0.10, +band_hw * 0.85), (bu + bay_w * 0.04, -band_hw * 0.15)]).buffer(0.24 * sc, resolution=8))
            parts.append(Polygon([
                (bu + bay_w * 0.24, +band_hw * 0.20 + 0.52 * sc),
                (bu + bay_w * 0.24 + 0.50 * sc, +band_hw * 0.20),
                (bu + bay_w * 0.24, +band_hw * 0.20 - 0.52 * sc),
                (bu + bay_w * 0.24 - 0.50 * sc, +band_hw * 0.20),
            ]))
        poly = _largest_poly(unary_union(parts).buffer(-0.02, quad_segs=16).buffer(+0.02, quad_segs=16))
        return helpers["build_beveled_flow_sheet"](poly, cyl_surface, lambda u, v: (-bt * 0.48, +bt * 0.52), bevel_xy=0.036, bevel_z=0.046, max_edge=0.40)

    front_lace = _build_half_lace(-circ * 0.26, +circ * 0.26)
    back_lace = _build_half_lace(+circ * 0.24, +circ * 0.76)

    # Subtle micro-milgrain beads encircling top & bottom band rims (110 micro-beads per rail!)
    mil_uv = []
    for sgn_v in (-1.0, 1.0):
        for k in range(110):
            mil_uv.append((k * circ / 110.0, sgn_v * band_hw))
    mil_beads = _micro_milgrain_ring(mil_uv, cyl_surface, bt * 0.52 - 0.01, radius_mm=0.125 * sc)

    crown_m = helpers["keep_largest"](csg_union([front_lace] + mil_beads[:110]))
    shank_m = helpers["keep_largest"](csg_union([back_lace] + mil_beads[110:]))

    gems, prongs = helpers["add_optional_diamonds"](cyl_frame, str(cfg.get("stone_mode", "none")), float(cfg.get("stone_diameter_mm", 1.8)) * sc, bt * 0.52 + 0.05, halo_r=2.6 * sc, halo_count=6, halo_aspect=0.5)
    mat = cfg["metal_material"]
    nodes = [
        ComponentNode("shank", "21K Gold Lower Calligraphy Eternity Arch", "shank", mat, shank_m),
        ComponentNode("filigree_crown", "Arabic 21K Openwork Calligraphy Crown Lace", "filigree", mat, crown_m, parent_id="shank"),
    ]
    if prongs:
        nodes.append(ComponentNode("prongs_and_seats", "Optional Accent Stone Prongs", "prongs", mat, csg_union(prongs), parent_id="filigree_crown"))
    return nodes, gems


# =============================================================================
# REGISTRY FOR ALL 10 COMPLEX INDIAN & ARABIC RINGS
# =============================================================================
HERITAGE_RING_SPECS: Dict[str, Dict[str, Any]] = {
    "ring_7_indian_rajkamal_kundan": {
        "title": "Indian 22K Rajkamal Kundan Floral Chakra",
        "short": "Rajkamal Kundan",
        "verified_date": "2026-11-30",
        "source_note": "Authentic 22K Indian Rajkamal Kundan lotus rosette — micro-milgrain & pierced openwork",
        "cam_preset": [0.0, 44.0, 12.0],
        "defaults": {
            "ring_size": "7", "scale_xy": 1.0, "sheet_thickness_mm": 0.72, "band_width_mm": 2.2,
            "band_thickness_mm": 1.25, "dome_height_mm": 1.65, "metal_material": "gold_22k_yellow_polished",
            "stone_mode": "center_only", "stone_material": "diamond", "stone_cut": "round_brilliant",
            "stone_diameter_mm": 3.2, "edge_style": "beveled",
        },
        "builder": build_ring_7_indian_rajkamal_kundan,
    },
    "ring_8_indian_rajmohini_paisley": {
        "title": "Indian 22K Rajmohini Paisley Teardrop Kundan",
        "short": "Rajmohini Paisley",
        "verified_date": "2026-11-30",
        "source_note": "Authentic 22K Indian Rajmohini teardrop kairi Kundan ring — micro-milgrain & pierced gallery",
        "cam_preset": [0.0, 44.0, 14.0],
        "defaults": {
            "ring_size": "7", "scale_xy": 1.0, "sheet_thickness_mm": 0.72, "band_width_mm": 2.1,
            "band_thickness_mm": 1.25, "dome_height_mm": 1.60, "metal_material": "gold_22k_yellow_polished",
            "stone_mode": "center_only", "stone_material": "diamond", "stone_cut": "pear",
            "stone_diameter_mm": 4.2, "edge_style": "beveled",
        },
        "builder": build_ring_8_indian_rajmohini_paisley,
    },
    "ring_9_indian_rajwadi_butterfly": {
        "title": "Indian 22K Rajwadi Royal Winged Filigree",
        "short": "Rajwadi Winged",
        "verified_date": "2026-11-30",
        "source_note": "Authentic 22K Indian Rajwadi antique filigree cocktail ring — lightweight openwork & micro-milgrain",
        "cam_preset": [14.0, 42.0, 22.0],
        "defaults": {
            "ring_size": "7", "scale_xy": 1.0, "sheet_thickness_mm": 0.70, "band_width_mm": 2.1,
            "band_thickness_mm": 1.25, "dome_height_mm": 1.75, "metal_material": "gold_22k_yellow_polished",
            "stone_mode": "center_only", "stone_material": "ruby", "stone_cut": "round_brilliant",
            "stone_diameter_mm": 2.4, "edge_style": "beveled",
        },
        "builder": build_ring_9_indian_rajwadi_butterfly,
    },
    "ring_10_indian_jaali_dome": {
        "title": "Indian 22K Sunburst Jaali Filigree Dome",
        "short": "Indian Jaali Dome",
        "verified_date": "2026-11-30",
        "source_note": "Authentic 22K Indian sunburst jaali filigree dome ring — radial diamond lattice & fine micro-milgrain",
        "cam_preset": [12.0, 42.0, 20.0],
        "defaults": {
            "ring_size": "7", "scale_xy": 1.0, "sheet_thickness_mm": 0.68, "band_width_mm": 2.1,
            "band_thickness_mm": 1.25, "dome_height_mm": 2.20, "metal_material": "gold_22k_yellow_polished",
            "stone_mode": "none", "stone_material": "diamond", "stone_cut": "round_brilliant",
            "stone_diameter_mm": 2.3, "edge_style": "beveled",
        },
        "builder": build_ring_10_indian_jaali_dome,
    },
    "ring_11_indian_bridal_band": {
        "title": "Indian 22K Bridal Dome Floral Medallion Band",
        "short": "Indian Bridal Band",
        "verified_date": "2026-11-30",
        "source_note": "Authentic 22K Indian bridal domed filigree band — 5 pierced floral medallions & hollow lightweight arch",
        "cam_preset": [18.0, 34.0, 26.0],
        "defaults": {
            "ring_size": "7", "scale_xy": 1.0, "sheet_thickness_mm": 0.70, "band_width_mm": 2.4,
            "band_thickness_mm": 1.28, "dome_height_mm": 1.70, "metal_material": "gold_22k_yellow_polished",
            "stone_mode": "none", "stone_material": "diamond", "stone_cut": "round_brilliant",
            "stone_diameter_mm": 2.0, "edge_style": "beveled",
        },
        "builder": build_ring_11_indian_bridal_band,
    },
    "ring_12_arabic_alfanan_diamond": {
        "title": "Arabic 21K Al-Fanan Emirati Diamond Filigree",
        "short": "Emirati Diamond",
        "verified_date": "2026-11-30",
        "source_note": "Authentic 21K Emirati Al-Fanan geometric diamond lozenge filigree ring — openwork arabesque scrolls",
        "cam_preset": [0.0, 44.0, 14.0],
        "defaults": {
            "ring_size": "7", "scale_xy": 1.0, "sheet_thickness_mm": 0.68, "band_width_mm": 2.2,
            "band_thickness_mm": 1.22, "dome_height_mm": 1.45, "metal_material": "gold_22k_yellow_polished",
            "stone_mode": "none", "stone_material": "diamond", "stone_cut": "round_brilliant",
            "stone_diameter_mm": 2.2, "edge_style": "beveled",
        },
        "builder": build_ring_12_arabic_alfanan_diamond,
    },
    "ring_13_arabic_mashrabiya_panel": {
        "title": "Arabic 21K Dubai Geometric Mashrabiya Panel",
        "short": "Dubai Mashrabiya",
        "verified_date": "2026-11-30",
        "source_note": "Authentic 21K Dubai Al-Fanan rectangular geometric pyramid star panel ring — micro-milgrain rails",
        "cam_preset": [16.0, 36.0, 24.0],
        "defaults": {
            "ring_size": "7", "scale_xy": 1.0, "sheet_thickness_mm": 0.72, "band_width_mm": 2.6,
            "band_thickness_mm": 1.25, "dome_height_mm": 1.20, "metal_material": "gold_22k_yellow_polished",
            "stone_mode": "none", "stone_material": "diamond", "stone_cut": "round_brilliant",
            "stone_diameter_mm": 1.8, "edge_style": "beveled",
        },
        "builder": build_ring_13_arabic_mashrabiya_panel,
    },
    "ring_14_arabic_bahraini_oval": {
        "title": "Arabic 21K Bahraini Royal Oval Mushabbak",
        "short": "Bahraini Oval",
        "verified_date": "2026-11-30",
        "source_note": "Authentic 21K Bahraini Saeed Jewelry oval pierced mushabbak lace ring — lightweight filigree dome",
        "cam_preset": [12.0, 44.0, 18.0],
        "defaults": {
            "ring_size": "7", "scale_xy": 1.0, "sheet_thickness_mm": 0.68, "band_width_mm": 2.1,
            "band_thickness_mm": 1.22, "dome_height_mm": 2.05, "metal_material": "gold_22k_yellow_polished",
            "stone_mode": "none", "stone_material": "diamond", "stone_cut": "round_brilliant",
            "stone_diameter_mm": 2.2, "edge_style": "beveled",
        },
        "builder": build_ring_14_arabic_bahraini_oval,
    },
    "ring_15_arabic_bahraini_navette": {
        "title": "Arabic 21K Bahraini Pointed Navette Filigree",
        "short": "Bahraini Navette",
        "verified_date": "2026-11-30",
        "source_note": "Authentic 21K Bahraini pointed-marquise chevron filigree ring — ultra-delicate openwork & micro-milgrain",
        "cam_preset": [14.0, 44.0, 20.0],
        "defaults": {
            "ring_size": "7", "scale_xy": 1.0, "sheet_thickness_mm": 0.68, "band_width_mm": 2.0,
            "band_thickness_mm": 1.22, "dome_height_mm": 1.85, "metal_material": "gold_22k_yellow_polished",
            "stone_mode": "none", "stone_material": "diamond", "stone_cut": "round_brilliant",
            "stone_diameter_mm": 2.2, "edge_style": "beveled",
        },
        "builder": build_ring_15_arabic_bahraini_navette,
    },
    "ring_16_arabic_calligraphy_lace": {
        "title": "Arabic 21K Openwork Calligraphy Lace Band",
        "short": "Arabic Calligraphy",
        "verified_date": "2026-11-30",
        "source_note": "Authentic 21K full-360° pierced Arabian calligraphic scroll band — featherlight openwork & micro-milgrain",
        "cam_preset": [22.0, 22.0, 26.0],
        "defaults": {
            "ring_size": "7", "scale_xy": 1.0, "sheet_thickness_mm": 0.72, "band_width_mm": 2.4,
            "band_thickness_mm": 1.18, "dome_height_mm": 1.00, "metal_material": "gold_22k_yellow_polished",
            "stone_mode": "none", "stone_material": "diamond", "stone_cut": "round_brilliant",
            "stone_diameter_mm": 1.8, "edge_style": "beveled",
        },
        "builder": build_ring_16_arabic_calligraphy_lace,
    },
}
