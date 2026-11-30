"""True 3D Faceted & Cabochon Gemstone Solid Generator (`Section 10`).

Every gemstone is built as an exact guaranteed-2-manifold solid (`manifold3d.Manifold`)
with physical crown, girdle, table, culet, and pavilion facets so stone seats,
boolean cutters, carat mass calculations, and optical ray tracing operate on real geometry.
"""
from __future__ import annotations

import math

import manifold3d as m3d
import numpy as np
import trimesh

from jewelforge.models import GemCut


def manifold_to_trimesh(m: m3d.Manifold) -> trimesh.Trimesh:
    """Convert `manifold3d.Manifold` directly to `trimesh.Trimesh` preserving exact 2-manifold indexing."""
    md = m.to_mesh()
    verts = np.asarray(md.vert_properties[:, :3], dtype=np.float64)
    faces = np.asarray(md.tri_verts, dtype=np.int64)
    return trimesh.Trimesh(vertices=verts, faces=faces, process=False)


def _trim_plane_through_point(
    solid: m3d.Manifold, outward_normal: tuple[float, float, float], point: tuple[float, float, float]
) -> m3d.Manifold:
    """Keep the half-space `{x : dot(outward_normal, x - point) <= 0}`."""
    nx, ny, nz = outward_normal
    norm = math.sqrt(nx * nx + ny * ny + nz * nz)
    nx, ny, nz = nx / norm, ny / norm, nz / norm
    px, py, pz = point
    # manifold3d.trim_by_plane(normal, origin_offset) keeps dot(normal, x) >= origin_offset.
    # Setting normal = (-nx, -ny, -nz) keeps -dot(n, x) >= -dot(n, p) <=> dot(n, x) <= dot(n, p).
    d = nx * px + ny * py + nz * pz
    return solid.trim_by_plane([-nx, -ny, -nz], -d)


def _build_round_brilliant_unit(diameter: float) -> m3d.Manifold:
    r = diameter / 2.0
    crown_h = 0.162 * diameter
    girdle_h = 0.030 * diameter
    pav_h = 0.431 * diameter
    crown_ang = math.radians(34.5)
    pav_ang = math.radians(40.75)

    solid = m3d.Manifold.cylinder(
        crown_h + girdle_h + pav_h + 2.0, r, r, 64
    ).translate([0.0, 0.0, -pav_h - 1.0])

    # Table & culet planes (girdle centered at z = 0)
    solid = _trim_plane_through_point(solid, (0.0, 0.0, 1.0), (0.0, 0.0, crown_h + girdle_h / 2.0))
    solid = _trim_plane_through_point(solid, (0.0, 0.0, -1.0), (0.0, 0.0, -(pav_h + girdle_h / 2.0 - 0.015 * diameter)))

    # 8 bezel crown facets
    for i in range(8):
        th = i * (2.0 * math.pi / 8.0)
        nx = math.sin(crown_ang) * math.cos(th)
        ny = math.sin(crown_ang) * math.sin(th)
        nz = math.cos(crown_ang)
        solid = _trim_plane_through_point(solid, (nx, ny, nz), (r * math.cos(th), r * math.sin(th), girdle_h / 2.0))

    # 16 upper girdle facets
    ug_ang = math.radians(41.0)
    for i in range(16):
        th = (i + 0.5) * (2.0 * math.pi / 16.0)
        nx = math.sin(ug_ang) * math.cos(th)
        ny = math.sin(ug_ang) * math.sin(th)
        nz = math.cos(ug_ang)
        solid = _trim_plane_through_point(
            solid, (nx, ny, nz), (0.992 * r * math.cos(th), 0.992 * r * math.sin(th), girdle_h / 2.0)
        )

    # 8 star facets
    table_r = 0.57 * r
    st_ang = math.radians(22.0)
    for i in range(8):
        th = (i + 0.5) * (2.0 * math.pi / 8.0)
        nx = math.sin(st_ang) * math.cos(th)
        ny = math.sin(st_ang) * math.sin(th)
        nz = math.cos(st_ang)
        solid = _trim_plane_through_point(
            solid, (nx, ny, nz), (table_r * math.cos(th), table_r * math.sin(th), crown_h + girdle_h / 2.0)
        )

    # 8 pavilion main facets
    for i in range(8):
        th = i * (2.0 * math.pi / 8.0)
        nx = math.sin(pav_ang) * math.cos(th)
        ny = math.sin(pav_ang) * math.sin(th)
        nz = -math.cos(pav_ang)
        solid = _trim_plane_through_point(solid, (nx, ny, nz), (r * math.cos(th), r * math.sin(th), -girdle_h / 2.0))

    # 16 lower girdle facets
    lg_ang = math.radians(42.2)
    for i in range(16):
        th = (i + 0.5) * (2.0 * math.pi / 16.0)
        nx = math.sin(lg_ang) * math.cos(th)
        ny = math.sin(lg_ang) * math.sin(th)
        nz = -math.cos(lg_ang)
        solid = _trim_plane_through_point(
            solid, (nx, ny, nz), (0.995 * r * math.cos(th), 0.995 * r * math.sin(th), -girdle_h / 2.0)
        )

    return solid


def _build_step_or_princess_cut(
    width_x: float,
    length_y: float,
    corner_chamfer_ratio: float,
    step_tiers: int,
    pav_depth_ratio: float = 0.46,
    crown_height_ratio: float = 0.14,
) -> m3d.Manifold:
    hx = width_x / 2.0
    hy = length_y / 2.0
    ref = min(width_x, length_y)
    girdle_h = 0.032 * ref
    crown_h = crown_height_ratio * ref
    pav_h = pav_depth_ratio * ref

    solid = m3d.Manifold.cube([width_x, length_y, crown_h + girdle_h + pav_h + 2.0], center=True)
    solid = _trim_plane_through_point(solid, (0, 0, 1), (0, 0, crown_h + girdle_h / 2.0))
    solid = _trim_plane_through_point(solid, (0, 0, -1), (0, 0, -(pav_h + girdle_h / 2.0)))

    # Corner chamfers (emerald / asscher / radiant)
    if corner_chamfer_ratio > 0.0:
        c = corner_chamfer_ratio * ref
        for sx in (-1.0, 1.0):
            for sy in (-1.0, 1.0):
                solid = _trim_plane_through_point(
                    solid, (sx, sy, 0.0), (sx * (hx - c), sy * (hy - c), 0.0)
                )

    # Concentric step tiers on crown & pavilion
    crown_angles = np.linspace(math.radians(44.0), math.radians(26.0), step_tiers)
    pav_angles = np.linspace(math.radians(50.0), math.radians(38.0), step_tiers)

    dirs = [(1, 0), (-1, 0), (0, 1), (0, -1)]
    if corner_chamfer_ratio > 0.02:
        dirs += [(1, 1), (1, -1), (-1, 1), (-1, -1)]

    for t_idx in range(step_tiers):
        frac = t_idx / max(step_tiers, 1)
        ca = float(crown_angles[t_idx])
        pa = float(pav_angles[t_idx])
        zc = girdle_h / 2.0 + frac * crown_h * 0.55
        zp = -girdle_h / 2.0 - frac * pav_h * 0.45
        shrink = 1.0 - frac * 0.16
        for dx, dy in dirs:
            dlen = math.hypot(dx, dy)
            ux, uy = dx / dlen, dy / dlen
            if abs(dx) + abs(dy) == 2:
                rad = ((hx + hy) * 0.5 - corner_chamfer_ratio * ref * 0.5) * shrink
                px, py = ux * rad, uy * rad
            else:
                px = ux * hx * shrink
                py = uy * hy * shrink
            solid = _trim_plane_through_point(
                solid, (math.sin(ca) * ux, math.sin(ca) * uy, math.cos(ca)), (px, py, zc)
            )
            solid = _trim_plane_through_point(
                solid, (math.sin(pa) * ux, math.sin(pa) * uy, -math.cos(pa)), (px, py, zp)
            )
    return solid


def _ensure_ccw(contour_xy: np.ndarray) -> np.ndarray:
    x = contour_xy[:, 0]
    y = contour_xy[:, 1]
    signed_area = 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))
    return contour_xy[::-1].copy() if signed_area < 0.0 else contour_xy


def _build_contour_faceted_gem(contour_xy: np.ndarray, ref_d: float) -> m3d.Manifold:
    """Build a faceted brilliant gem from an arbitrary convex/smooth 2D girdle contour (pear, marquise, cushion, heart)."""
    contour_xy = _ensure_ccw(contour_xy)
    girdle_h = 0.032 * ref_d
    crown_h = 0.155 * ref_d
    pav_h = 0.425 * ref_d

    cs_girdle = m3d.CrossSection([contour_xy.tolist()])
    girdle = m3d.Manifold.extrude(cs_girdle, girdle_h, n_divisions=1).translate([0, 0, -girdle_h / 2.0])

    # Crown frustum (extrude with scale_top -> flat table!)
    crown = m3d.Manifold.extrude(
        cs_girdle, crown_h, n_divisions=2, scale_top=(0.58, 0.58)
    ).translate([0, 0, girdle_h / 2.0 - 0.002])

    # Pavilion inverted pyramid/cone to small culet
    pav_top = m3d.Manifold.extrude(
        cs_girdle, pav_h, n_divisions=2, scale_top=(0.03, 0.03)
    ).mirror([0, 0, 1]).translate([0, 0, -girdle_h / 2.0 + 0.002])

    return m3d.Manifold.batch_boolean([girdle, crown, pav_top], m3d.OpType.Add)


def build_gemstone_manifold(
    cut: GemCut | str,
    diameter_mm: float = 6.50,
    aspect_ratio: float | None = None,
) -> tuple[m3d.Manifold, dict[str, float]]:
    """Build an exact 2-manifold gemstone centered with girdle at z=0."""
    cut_enum = GemCut(cut) if isinstance(cut, str) else cut
    d = max(0.8, float(diameter_mm))

    if cut_enum == GemCut.ROUND_BRILLIANT:
        m = _build_round_brilliant_unit(d)
        dims = {"width_mm": d, "length_mm": d}

    elif cut_enum == GemCut.OVAL:
        ar = aspect_ratio if aspect_ratio and aspect_ratio > 1.02 else 1.35
        base = _build_round_brilliant_unit(d)
        m = base.scale([1.0, ar, 1.0])
        dims = {"width_mm": d, "length_mm": round(d * ar, 3)}

    elif cut_enum == GemCut.PRINCESS:
        m = _build_step_or_princess_cut(d, d, corner_chamfer_ratio=0.02, step_tiers=2, pav_depth_ratio=0.50)
        dims = {"width_mm": d, "length_mm": d}

    elif cut_enum == GemCut.EMERALD_CUT:
        ar = aspect_ratio if aspect_ratio and aspect_ratio > 1.05 else 1.38
        m = _build_step_or_princess_cut(d, d * ar, corner_chamfer_ratio=0.15, step_tiers=3, pav_depth_ratio=0.45)
        dims = {"width_mm": d, "length_mm": round(d * ar, 3)}

    elif cut_enum == GemCut.ASSCHER:
        m = _build_step_or_princess_cut(d, d, corner_chamfer_ratio=0.20, step_tiers=3, pav_depth_ratio=0.52)
        dims = {"width_mm": d, "length_mm": d}

    elif cut_enum == GemCut.RADIANT:
        ar = aspect_ratio if aspect_ratio and aspect_ratio > 1.05 else 1.25
        m = _build_step_or_princess_cut(d, d * ar, corner_chamfer_ratio=0.14, step_tiers=2, pav_depth_ratio=0.47)
        dims = {"width_mm": d, "length_mm": round(d * ar, 3)}

    elif cut_enum == GemCut.BAGUETTE:
        ar = aspect_ratio if aspect_ratio and aspect_ratio > 1.2 else 1.85
        m = _build_step_or_princess_cut(d, d * ar, corner_chamfer_ratio=0.03, step_tiers=2, pav_depth_ratio=0.42, crown_height_ratio=0.12)
        dims = {"width_mm": d, "length_mm": round(d * ar, 3)}

    elif cut_enum == GemCut.CUSHION:
        ar = aspect_ratio if aspect_ratio and aspect_ratio >= 1.0 else 1.10
        th = np.linspace(0, 2 * math.pi, 32, endpoint=False)
        rx, ry = d / 2.0, (d * ar) / 2.0
        pts = np.column_stack([
            rx * np.sign(np.cos(th)) * (np.abs(np.cos(th)) ** 0.62),
            ry * np.sign(np.sin(th)) * (np.abs(np.sin(th)) ** 0.62),
        ])
        m = _build_contour_faceted_gem(pts, d)
        dims = {"width_mm": d, "length_mm": round(d * ar, 3)}

    elif cut_enum == GemCut.MARQUISE:
        ar = aspect_ratio if aspect_ratio and aspect_ratio > 1.3 else 1.85
        th = np.linspace(0, 2 * math.pi, 36, endpoint=False)
        rx, ry = d / 2.0, (d * ar) / 2.0
        pts = np.column_stack([
            rx * np.cos(th) * (1.0 - 0.22 * (np.sin(th) ** 2)),
            ry * np.sin(th),
        ])
        m = _build_contour_faceted_gem(pts, d)
        dims = {"width_mm": d, "length_mm": round(d * ar, 3)}

    elif cut_enum == GemCut.PEAR:
        ar = aspect_ratio if aspect_ratio and aspect_ratio > 1.2 else 1.50
        th = np.linspace(0, 2 * math.pi, 36, endpoint=False)
        rx, ry = d / 2.0, (d * ar) / 2.0
        taper = 1.0 - 0.32 * np.maximum(0.0, np.sin(th))
        pts = np.column_stack([rx * np.cos(th) * taper, ry * np.sin(th)])
        m = _build_contour_faceted_gem(pts, d)
        dims = {"width_mm": d, "length_mm": round(d * ar, 3)}

    elif cut_enum == GemCut.HEART:
        th = np.linspace(0, 2 * math.pi, 48, endpoint=False)
        raw_x = 16.0 * (np.sin(th) ** 3)
        raw_y = 13.0 * np.cos(th) - 5.0 * np.cos(2 * th) - 2.0 * np.cos(3 * th) - np.cos(4 * th)
        pts = np.column_stack([
            raw_x / (np.max(raw_x) - np.min(raw_x)) * d,
            raw_y / (np.max(raw_y) - np.min(raw_y)) * d,
        ])
        m = _build_contour_faceted_gem(pts, d)
        dims = {"width_mm": d, "length_mm": d}

    elif cut_enum == GemCut.CABOCHON:
        ar = aspect_ratio if aspect_ratio and aspect_ratio >= 1.0 else 1.25
        dome = m3d.Manifold.sphere(d / 2.0, 48).scale([1.0, ar, 0.68])
        m = dome.trim_by_plane([0, 0, 1], -0.04 * d)
        dims = {"width_mm": d, "length_mm": round(d * ar, 3)}

    elif cut_enum == GemCut.PEARL_SPHERE:
        m = m3d.Manifold.sphere(d / 2.0, 48)
        dims = {"width_mm": d, "length_mm": d}

    else:
        m = _build_round_brilliant_unit(d)
        dims = {"width_mm": d, "length_mm": d}

    tm = manifold_to_trimesh(m)
    bounds = tm.bounds
    dims["height_mm"] = round(float(bounds[1, 2] - bounds[0, 2]), 3)
    dims["volume_mm3"] = round(float(tm.volume), 4)
    return m, dims
