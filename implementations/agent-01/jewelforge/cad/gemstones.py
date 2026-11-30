"""True Watertight Faceted Gemstone Geometry Generator.

Produces mathematically valid, closed, outward-wound faceted cuts (NEVER spheres
disguised as faceted stones). Supports:
- round_brilliant (Tolkowsky-proportioned 8-fold crown + girdle + pavilion + culet)
- princess (square modified brilliant)
- emerald (octagonal step-cut with chamfered corners)
- oval (elliptical brilliant)
- cushion (pillow-shaped brilliant)
- pear (teardrop brilliant)
- baguette (rectangular step-cut)

Each gemstone is built with +Z as the table normal (crown upward, pavilion downward),
girdle plane centered at Z = 0..girdle_h so stone-seat placement is exact.
"""

from __future__ import annotations

import math
from typing import Dict, Tuple

import manifold3d as m3d
import numpy as np
import trimesh

from .kernel import trimesh_to_manifold


def _convex_hull_manifold(pts: np.ndarray) -> m3d.Manifold:
    hull = m3d.Manifold.hull_points([tuple(map(float, p)) for p in pts])
    return hull


def generate_gemstone(
    cut: str,
    diameter_mm: float,
    aspect_ratio: float = 1.35,
) -> Tuple[m3d.Manifold, Dict[str, float]]:
    """Build a watertight faceted gemstone Manifold and return (manifold, dimension_dict).

    Coordinate convention:
      - Girdle bottom at z = 0.0, girdle top at z = girdle_h
      - Crown extends up to z = girdle_h + crown_h
      - Pavilion extends down to z = -pavilion_d
    """
    d = float(diameter_mm)
    r = d / 2.0
    cut_norm = cut.lower().strip()

    if cut_norm == "round_brilliant":
        # Tolkowsky proportions: table ~56% diameter, crown ~16.2%, girdle ~2.5%, pavilion ~43.1%
        crown_h = 0.162 * d
        girdle_h = max(0.025 * d, 0.12)
        pav_d = 0.431 * d
        table_r = 0.56 * r
        star_r = 0.78 * r
        star_z = girdle_h + 0.52 * crown_h
        pav_mid_r = 0.42 * r
        pav_mid_z = -0.58 * pav_d
        culet_r = max(0.015 * r, 0.03)

        pts = []
        # 8 table vertices (even angles)
        for k in range(8):
            a = k * (math.pi / 4.0)
            pts.append((table_r * math.cos(a), table_r * math.sin(a), girdle_h + crown_h))
        # 8 upper-star / bezel mid points (offset by 22.5 deg)
        for k in range(8):
            a = (k + 0.5) * (math.pi / 4.0)
            pts.append((star_r * math.cos(a), star_r * math.sin(a), star_z))
        # 16 girdle top & bottom vertices
        for k in range(16):
            a = k * (math.pi / 8.0)
            x, y = r * math.cos(a), r * math.sin(a)
            pts.append((x, y, girdle_h))
            pts.append((x, y, 0.0))
        # 8 pavilion mid vertices
        for k in range(8):
            a = (k + 0.5) * (math.pi / 4.0)
            pts.append((pav_mid_r * math.cos(a), pav_mid_r * math.sin(a), pav_mid_z))
        # Culet octagon
        for k in range(8):
            a = k * (math.pi / 4.0)
            pts.append((culet_r * math.cos(a), culet_r * math.sin(a), -pav_d))

        mf = _convex_hull_manifold(np.asarray(pts))
        length_mm = d
        width_mm = d

    elif cut_norm == "princess":
        hw = r
        crown_h = 0.15 * d
        girdle_h = max(0.028 * d, 0.14)
        pav_d = 0.52 * d
        t_hw = 0.68 * hw
        chamfer = 0.08 * d

        def sq_ring(half_w: float, z: float, ch: float):
            c = min(ch, half_w * 0.25)
            return [
                (half_w, half_w - c, z), (half_w - c, half_w, z),
                (-half_w + c, half_w, z), (-half_w, half_w - c, z),
                (-half_w, -half_w + c, z), (-half_w + c, -half_w, z),
                (half_w - c, -half_w, z), (half_w, -half_w + c, z),
            ]

        pts = []
        pts.extend(sq_ring(t_hw, girdle_h + crown_h, chamfer * 0.5))
        pts.extend(sq_ring(0.86 * hw, girdle_h + 0.5 * crown_h, chamfer * 0.7))
        pts.extend(sq_ring(hw, girdle_h, chamfer))
        pts.extend(sq_ring(hw, 0.0, chamfer))
        pts.extend(sq_ring(0.45 * hw, -0.55 * pav_d, chamfer * 0.5))
        pts.append((0.0, 0.0, -pav_d))
        mf = _convex_hull_manifold(np.asarray(pts))
        length_mm = d
        width_mm = d

    elif cut_norm in ("emerald", "baguette"):
        ar = float(aspect_ratio) if cut_norm == "emerald" else max(1.6, float(aspect_ratio))
        hw = r
        hl = r * ar
        ch = 0.22 * hw if cut_norm == "emerald" else 0.06 * hw
        crown_h = 0.15 * d
        girdle_h = max(0.03 * d, 0.14)
        pav_d = 0.46 * d

        def oct_ring(sx: float, sy: float, z: float, corner: float):
            c = min(corner, sx * 0.45, sy * 0.45)
            return [
                (sx, sy - c, z), (sx - c, sy, z),
                (-sx + c, sy, z), (-sx, sy - c, z),
                (-sx, -sy + c, z), (-sx + c, -sy, z),
                (sx - c, -sy, z), (sx, -sy + c, z),
            ]

        pts = []
        pts.extend(oct_ring(0.64 * hw, 0.64 * hl, girdle_h + crown_h, ch * 0.7))
        pts.extend(oct_ring(0.82 * hw, 0.82 * hl, girdle_h + 0.55 * crown_h, ch * 0.85))
        pts.extend(oct_ring(hw, hl, girdle_h, ch))
        pts.extend(oct_ring(hw, hl, 0.0, ch))
        pts.extend(oct_ring(0.55 * hw, 0.55 * hl, -0.5 * pav_d, ch * 0.6))
        pts.extend([(0.0, 0.25 * (hl - hw), -pav_d), (0.0, -0.25 * (hl - hw), -pav_d)])
        mf = _convex_hull_manifold(np.asarray(pts))
        width_mm = d
        length_mm = d * ar

    elif cut_norm == "oval":
        base_mf, dims = generate_gemstone("round_brilliant", d, 1.0)
        ar = float(aspect_ratio)
        mf = base_mf.scale((1.0, ar, 1.0))
        width_mm = d
        length_mm = d * ar
        crown_h = dims["crown_height_mm"]
        girdle_h = dims["girdle_height_mm"]
        pav_d = dims["pavilion_depth_mm"]

    elif cut_norm == "cushion":
        hw = r
        crown_h = 0.17 * d
        girdle_h = max(0.03 * d, 0.14)
        pav_d = 0.46 * d

        def squircle(scale: float, z: float, n: int = 24):
            ring = []
            for k in range(n):
                a = 2.0 * math.pi * k / n
                ca, sa = math.cos(a), math.sin(a)
                # Superellipse p=3.2 gives classic cushion pillow outline
                rx = scale * hw * (abs(ca) ** 0.62) * (1.0 if ca >= 0 else -1.0)
                ry = scale * hw * (abs(sa) ** 0.62) * (1.0 if sa >= 0 else -1.0)
                ring.append((rx, ry, z))
            return ring

        pts = []
        pts.extend(squircle(0.58, girdle_h + crown_h, 16))
        pts.extend(squircle(0.82, girdle_h + 0.5 * crown_h, 16))
        pts.extend(squircle(1.0, girdle_h, 24))
        pts.extend(squircle(1.0, 0.0, 24))
        pts.extend(squircle(0.45, -0.58 * pav_d, 16))
        pts.append((0.0, 0.0, -pav_d))
        mf = _convex_hull_manifold(np.asarray(pts))
        width_mm = d
        length_mm = d

    elif cut_norm == "pear":
        crown_h = 0.16 * d
        girdle_h = max(0.028 * d, 0.14)
        pav_d = 0.44 * d
        ar = float(aspect_ratio)

        def pear_ring(scale: float, z: float, n: int = 24):
            ring = []
            for k in range(n):
                t = 2.0 * math.pi * k / n
                # Parametric teardrop: wide rounded base at -Y, tapered tip at +Y
                x = scale * r * math.sin(t) * (0.85 - 0.35 * math.cos(t))
                y = scale * r * ar * math.cos(t)
                ring.append((x, y, z))
            return ring

        pts = []
        pts.extend(pear_ring(0.56, girdle_h + crown_h, 16))
        pts.extend(pear_ring(0.80, girdle_h + 0.52 * crown_h, 16))
        pts.extend(pear_ring(1.0, girdle_h, 24))
        pts.extend(pear_ring(1.0, 0.0, 24))
        pts.extend(pear_ring(0.45, -0.58 * pav_d, 16))
        pts.append((0.0, -0.1 * r, -pav_d))
        mf = _convex_hull_manifold(np.asarray(pts))
        width_mm = d
        length_mm = d * ar

    else:
        raise ValueError(f"Unsupported gemstone cut: {cut}")

    dims_out = {
        "width_mm": round(width_mm, 3),
        "length_mm": round(length_mm, 3),
        "total_depth_mm": round(crown_h + girdle_h + pav_d, 3),
        "crown_height_mm": round(crown_h, 3),
        "girdle_height_mm": round(girdle_h, 3),
        "pavilion_depth_mm": round(pav_d, 3),
    }
    return mf, dims_out
