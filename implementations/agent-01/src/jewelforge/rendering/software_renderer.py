"""Headless multi-view analytical PBR-style software inspection renderer (NumPy + PIL).

Renders actual generated 3D triangle geometry (never fake illustrations!) from orthographic
Front, Side, Top, Isometric, and Close-Up views using C-accelerated PIL Painter's-algorithm
triangle rasterization with metallic/dielectric studio softbox shading.
Produces both inspection PNGs and exact binary silhouette masks for the automated Critic.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np
from PIL import Image, ImageDraw

from ..cad.generators import Assembly
from ..materials import resolve_pbr_properties


def _rotation_matrix_view(view: str) -> np.ndarray:
    if view == "front":
        return np.eye(3)
    if view == "side":
        return np.array([[0.0, 0.0, -1.0], [0.0, 1.0, 0.0], [1.0, 0.0, 0.0]])
    if view == "top":
        return np.array([[1.0, 0.0, 0.0], [0.0, 0.0, -1.0], [0.0, 1.0, 0.0]])
    if view == "closeup":
        ay = math.radians(24.0)
        ax = math.radians(18.0)
        ry = np.array([[math.cos(ay), 0.0, math.sin(ay)], [0.0, 1.0, 0.0], [-math.sin(ay), 0.0, math.cos(ay)]])
        rx = np.array([[1.0, 0.0, 0.0], [0.0, math.cos(ax), -math.sin(ax)], [0.0, math.sin(ax), math.cos(ax)]])
        return rx @ ry
    ay = math.radians(32.0)
    ax = math.radians(22.0)
    ry = np.array([[math.cos(ay), 0.0, math.sin(ay)], [0.0, 1.0, 0.0], [-math.sin(ay), 0.0, math.cos(ay)]])
    rx = np.array([[1.0, 0.0, 0.0], [0.0, math.cos(ax), -math.sin(ax)], [0.0, math.sin(ax), math.cos(ax)]])
    return rx @ ry


def render_assembly_view(
    assembly: Assembly,
    view: str = "iso",
    size: int = 384,
    bg_rgb: Tuple[int, int, int] = (20, 23, 30),
    zoom: float = 1.0,
) -> Tuple[Image.Image, np.ndarray]:
    """Render an Assembly from a canonical camera view via C-accelerated depth-sorted triangle polygons."""
    R = _rotation_matrix_view(view)

    all_verts_cam: List[np.ndarray] = []
    comp_draws: List[Tuple[np.ndarray, np.ndarray, Dict]] = []

    for c in assembly.components:
        if len(c.mesh.vertices) == 0 or len(c.mesh.faces) == 0:
            continue
        vc = np.asarray(c.mesh.vertices, dtype=np.float64) @ R.T
        all_verts_cam.append(vc)
        pbr = resolve_pbr_properties(c.material_id, c.finish.value)
        comp_draws.append((vc, np.asarray(c.mesh.faces, dtype=np.int64), pbr))

    if not all_verts_cam:
        img = Image.new("RGB", (size, size), bg_rgb)
        return img, np.zeros((size, size), dtype=bool)

    stacked = np.vstack(all_verts_cam)
    bmin = stacked.min(axis=0)
    bmax = stacked.max(axis=0)
    center = 0.5 * (bmin + bmax)
    if view == "closeup":
        center[1] = bmin[1] + 0.72 * (bmax[1] - bmin[1])
        zoom = max(zoom, 1.85)

    span = max(float(bmax[0] - bmin[0]), float(bmax[1] - bmin[1]), 1.0)
    scale = (size * 0.78 * zoom) / span

    # Studio background gradient
    yy = np.linspace(0.0, 1.0, size)[:, None]
    bg = np.zeros((size, size, 3), dtype=np.uint8)
    bg[:, :, 0] = np.clip(bg_rgb[0] * (1.15 - 0.35 * yy), 0, 255).astype(np.uint8)
    bg[:, :, 1] = np.clip(bg_rgb[1] * (1.15 - 0.35 * yy), 0, 255).astype(np.uint8)
    bg[:, :, 2] = np.clip(bg_rgb[2] * (1.20 - 0.30 * yy), 0, 255).astype(np.uint8)

    img = Image.fromarray(bg, mode="RGB")
    mask_img = Image.new("L", (size, size), 0)
    draw = ImageDraw.Draw(img)
    mask_draw = ImageDraw.Draw(mask_img)

    lights = [
        (np.array([0.45, 0.72, 0.53]), 1.05, np.array([1.0, 0.98, 0.95])),
        (np.array([-0.68, 0.38, 0.62]), 0.65, np.array([0.88, 0.93, 1.0])),
        (np.array([0.05, -0.55, 0.83]), 0.42, np.array([1.0, 1.0, 1.0])),
    ]
    lights = [(d / np.linalg.norm(d), intensity, col) for d, intensity, col in lights]
    view_dir = np.array([0.0, 0.0, 1.0])

    # Collect all visible triangles across all components for global back-to-front depth sort
    poly_coords_all: List[np.ndarray] = []
    poly_depths_all: List[np.ndarray] = []
    poly_colors_all: List[np.ndarray] = []

    for vc, faces, pbr in comp_draws:
        v0 = vc[faces[:, 0]]
        v1 = vc[faces[:, 1]]
        v2 = vc[faces[:, 2]]
        fn = np.cross(v1 - v0, v2 - v0)
        fn_len = np.linalg.norm(fn, axis=1, keepdims=True)
        valid_f = fn_len[:, 0] > 1e-10
        v0, v1, v2, fn = v0[valid_f], v1[valid_f], v2[valid_f], fn[valid_f] / fn_len[valid_f]

        is_gem = pbr["kind"] == "gemstone"
        if not is_gem:
            front = fn[:, 2] > -0.02
            v0, v1, v2, fn = v0[front], v1[front], v2[front], fn[front]
            if len(v0) == 0:
                continue
        else:
            fn = np.where(fn[:, 2:3] < 0, -fn, fn)

        base_col = np.array(pbr["baseColorFactor"][:3], dtype=np.float64)
        rough = float(pbr["roughnessFactor"])
        shininess = min(180.0, max(12.0, (2.0 / max(rough * rough, 0.008)) - 2.0))

        color = np.zeros((len(fn), 3), dtype=np.float64)
        env_grad = 0.28 + 0.44 * np.clip(fn[:, 1] * 0.5 + 0.5, 0.0, 1.0)
        if not is_gem:
            color += base_col * env_grad[:, None] * 0.52
        else:
            color += base_col * (0.30 + 0.36 * np.abs(fn[:, 2:3]))

        for ldir, lint, lcol in lights:
            ndotl = np.clip(fn @ ldir, 0.0, 1.0)
            half_v = ldir + view_dir
            half_v /= np.linalg.norm(half_v)
            ndoth = np.clip(fn @ half_v, 0.0, 1.0)
            spec = (ndoth ** shininess) * (1.25 if not is_gem else 2.4)
            if not is_gem:
                color += lint * lcol * (0.48 * ndotl[:, None] * base_col + 0.85 * spec[:, None] * (0.65 * base_col + 0.35))
            else:
                color += lint * lcol * (0.36 * ndotl[:, None] * base_col + 1.25 * spec[:, None])

        color = (color * (2.51 * color + 0.03)) / (color * (2.43 * color + 0.59) + 0.14)
        color = np.clip(color, 0.0, 1.0) ** (1.0 / 2.2)
        c255 = (color * 255.0).astype(np.uint8)

        x0 = (v0[:, 0] - center[0]) * scale + size * 0.5
        y0 = size * 0.5 - (v0[:, 1] - center[1]) * scale
        x1 = (v1[:, 0] - center[0]) * scale + size * 0.5
        y1 = size * 0.5 - (v1[:, 1] - center[1]) * scale
        x2 = (v2[:, 0] - center[0]) * scale + size * 0.5
        y2 = size * 0.5 - (v2[:, 1] - center[1]) * scale

        coords = np.stack([x0, y0, x1, y1, x2, y2], axis=1)
        depths = (v0[:, 2] + v1[:, 2] + v2[:, 2]) / 3.0
        poly_coords_all.append(coords)
        poly_depths_all.append(depths)
        poly_colors_all.append(c255)

    if poly_coords_all:
        all_coords = np.vstack(poly_coords_all)
        all_depths = np.concatenate(poly_depths_all)
        all_colors = np.vstack(poly_colors_all)
        order = np.argsort(all_depths)  # back-to-front Painter's sort

        coords_list = all_coords[order].tolist()
        colors_list = [tuple(c) for c in all_colors[order].tolist()]
        for pts, col in zip(coords_list, colors_list):
            draw.polygon(pts, fill=col)
            mask_draw.polygon(pts, fill=255)

    mask = np.asarray(mask_img, dtype=np.uint8) > 127
    return img, mask


def render_inspection_sheet(
    assembly: Assembly,
    output_path: str | Path,
    tile_size: int = 320,
) -> Dict:
    """Render a 2x2 multi-view inspection sheet (Iso, Front, Side, Close-Up) and save PNG."""
    views = [
        ("iso", "3/4 Studio Isometric"),
        ("front", "Front View"),
        ("side", "Side Profile"),
        ("closeup", "Crown / Detail Close-Up"),
    ]
    sheet = Image.new("RGB", (tile_size * 2, tile_size * 2), (16, 18, 24))
    draw = ImageDraw.Draw(sheet)
    masks: Dict[str, np.ndarray] = {}

    positions = [(0, 0), (tile_size, 0), (0, tile_size), (tile_size, tile_size)]
    for (vkey, label), (ox, oy) in zip(views, positions):
        tile, m = render_assembly_view(assembly, view=vkey, size=tile_size)
        sheet.paste(tile, (ox, oy))
        draw.rectangle([ox, oy, ox + tile_size - 1, oy + tile_size - 1], outline=(55, 62, 78), width=1)
        draw.rectangle([ox + 6, oy + 6, ox + 170, oy + 24], fill=(12, 14, 20))
        draw.text((ox + 12, oy + 10), label, fill=(228, 206, 150))
        masks[vkey] = m

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, format="PNG", optimize=True)

    return {
        "sheet_path": str(out),
        "views_rendered": [v for v, _ in views],
        "silhouette_fill_ratios": {k: round(float(np.mean(v)), 4) for k, v in masks.items()},
        "masks": masks,
    }
