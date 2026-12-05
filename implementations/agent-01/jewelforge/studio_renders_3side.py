"""3-Side Jewelry Studio Renderer & Gold-vs-NonGold-vs-Air Material Analyzer.

Generates crisp 3-side orthographic/perspective renders for every CAD ring:
  1. reference.jpg       — Top Plan View (flower silhouette, pierced open-air gaps, stones)
  2. reference_side.jpg  — Side Gallery Profile (slim low crown height & comfort shank)
  3. reference_angle.jpg — 3/4 Perspective Angle (soft beveled edges & 3D petal cupping)

Also provides `analyze_gold_vs_nongold_air(img)` for image-to-3D workflows so
open-air voids and non-gold gemstones are separated cleanly from gold metal.
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Tuple

import numpy as np
from PIL import Image, ImageDraw
import trimesh


METAL_PALETTES: Dict[str, Tuple[Tuple[float, float, float], Tuple[float, float, float]]] = {
    "gold_22k_yellow_polished": ((244.0, 192.0, 58.0), (255.0, 246.0, 210.0)),
    "gold_21k_yellow_polished": ((242.0, 196.0, 68.0), (255.0, 246.0, 212.0)),
    "gold_18k_yellow_polished": ((236.0, 196.0, 92.0), (255.0, 248.0, 218.0)),
    "gold_18k_rose_polished":   ((232.0, 174.0, 150.0), (255.0, 238.0, 230.0)),
    "gold_18k_white_polished":  ((214.0, 218.0, 224.0), (255.0, 255.0, 255.0)),
    "platinum_950_polished":    ((208.0, 212.0, 220.0), (255.0, 255.0, 255.0)),
}

GEM_PALETTES: Dict[str, Tuple[Tuple[float, float, float], Tuple[float, float, float]]] = {
    "diamond":  ((228.0, 240.0, 255.0), (255.0, 255.0, 255.0)),
    "ruby":     ((210.0, 26.0, 62.0),   (255.0, 190.0, 210.0)),
    "emerald":  ((22.0, 158.0, 86.0),   (195.0, 255.0, 220.0)),
    "sapphire": ((34.0, 82.0, 210.0),   (200.0, 225.0, 255.0)),
}


def _render_scene_view(
    scene: trimesh.Scene,
    cam_dir: Tuple[float, float, float],
    metal_key: str,
    stone_key: str,
    size: int = 440,
    zoom: float = 1.15,
    up_override: Tuple[float, float, float] | None = None,
) -> Image.Image:
    verts_list, vn_list, faces_list, is_gem_face = [], [], [], []
    v_off = 0
    for name, g in scene.geometry.items():
        if not isinstance(g, trimesh.Trimesh) or len(g.faces) == 0:
            continue
        is_g = "gem" in name.lower() or "diamond" in name.lower()
        verts_list.append(g.vertices.astype(np.float64))
        vn_list.append(g.vertex_normals.astype(np.float64))
        faces_list.append(g.faces.astype(np.int64) + v_off)
        is_gem_face.append(np.full(len(g.faces), is_g, dtype=bool))
        v_off += len(g.vertices)

    if not verts_list:
        return Image.new("RGB", (size, size), (250, 249, 246))

    V = np.vstack(verts_list)
    VN = np.vstack(vn_list)
    F = np.vstack(faces_list)
    GEM_F = np.concatenate(is_gem_face)

    ctr = 0.5 * (V.min(axis=0) + V.max(axis=0))
    Vc = V - ctr

    d_v = np.array(cam_dir, dtype=np.float64)
    d_v /= max(1e-12, float(np.linalg.norm(d_v)))
    if up_override is not None:
        up_hint = np.array(up_override, dtype=np.float64)
    else:
        up_hint = np.array([0.0, 0.0, 1.0]) if abs(d_v[2]) < 0.92 else np.array([0.0, 1.0, 0.0])
    right = np.cross(up_hint, d_v)
    rn = float(np.linalg.norm(right))
    if rn < 1e-8:
        right = np.array([1.0, 0.0, 0.0])
    else:
        right /= rn
    up = np.cross(d_v, right)
    up /= max(1e-12, float(np.linalg.norm(up)))

    x = Vc @ right
    y = Vc @ up
    z = Vc @ d_v

    v0, v1, v2 = V[F[:, 0]], V[F[:, 1]], V[F[:, 2]]
    gfn = np.cross(v1 - v0, v2 - v0)
    keep = (gfn @ d_v) > 0.0
    if not np.any(keep):
        keep = np.ones(len(F), dtype=bool)
    Fk = F[keep]
    gem_k = GEM_F[keep]

    # Smooth normals for metal, crisp face normals for faceted gemstones!
    fn_smooth = VN[Fk[:, 0]] + VN[Fk[:, 1]] + VN[Fk[:, 2]]
    fn_smooth /= np.maximum(np.linalg.norm(fn_smooth, axis=1, keepdims=True), 1e-12)
    fn_flat = gfn[keep]
    fn_flat /= np.maximum(np.linalg.norm(fn_flat, axis=1, keepdims=True), 1e-12)
    fnk = np.where(gem_k[:, None], fn_flat, fn_smooth)

    fz = (z[Fk[:, 0]] + z[Fk[:, 1]] + z[Fk[:, 2]]) / 3.0
    order = np.argsort(fz)
    Fk = Fk[order]
    fnk = fnk[order]
    gem_k = gem_k[order]

    # Soft high-key 3-point jewelry light rig (matches studio softbox tent)
    l1 = np.array([0.36, 0.78, 0.51]); l1 /= np.linalg.norm(l1)
    l2 = np.array([-0.58, 0.54, -0.61]); l2 /= np.linalg.norm(l2)
    l3 = np.array([0.12, -0.62, 0.77]); l3 /= np.linalg.norm(l3)
    h1 = l1 + d_v; h1 /= np.linalg.norm(h1)
    h2 = l2 + d_v; h2 /= np.linalg.norm(h2)

    diff = (
        0.34
        + 0.46 * np.maximum(0.0, fnk @ l1)
        + 0.22 * np.maximum(0.0, fnk @ l2)
        + 0.10 * np.maximum(0.0, fnk @ l3)
    )
    spec_m = 0.52 * (np.maximum(0.0, fnk @ h1) ** 20) + 0.24 * (np.maximum(0.0, fnk @ h2) ** 12)
    spec_g = 0.92 * (np.maximum(0.0, fnk @ h1) ** 34) + 0.55 * (np.maximum(0.0, fnk @ h2) ** 22)

    m_base, m_hi = METAL_PALETTES.get(metal_key, METAL_PALETTES["gold_18k_yellow_polished"])
    g_base, g_hi = GEM_PALETTES.get(stone_key, GEM_PALETTES["diamond"])
    m_col = np.array(m_base, dtype=np.float32)[None, :] * diff[:, None] + np.array(m_hi, dtype=np.float32)[None, :] * spec_m[:, None]
    g_col = np.array(g_base, dtype=np.float32)[None, :] * (0.45 + 0.55 * diff[:, None]) + np.array(g_hi, dtype=np.float32)[None, :] * spec_g[:, None]
    rgb = np.clip(np.where(gem_k[:, None], g_col, m_col), 0, 255).astype(np.uint8)

    span = max(float(x.max() - x.min()), float(y.max() - y.min()), 1.0)
    scale = (size * 0.80 * zoom) / span
    cx_p = 0.5 * (float(x.min()) + float(x.max()))
    cy_p = 0.5 * (float(y.min()) + float(y.max()))
    px = (x - cx_p) * scale + size * 0.5
    py = -(y - cy_p) * scale + size * 0.5

    img = Image.new("RGB", (size, size), (249, 248, 245))
    draw = ImageDraw.Draw(img)
    for idx in range(len(Fk)):
        i0, i1, i2 = int(Fk[idx, 0]), int(Fk[idx, 1]), int(Fk[idx, 2])
        draw.polygon(
            [(px[i0], py[i0]), (px[i1], py[i1]), (px[i2], py[i2])],
            fill=(int(rgb[idx, 0]), int(rgb[idx, 1]), int(rgb[idx, 2])),
        )
    return img


def render_three_side_studio_views(
    glb_path: Path,
    out_dir: Path,
    metal_key: str,
    stone_key: str,
    size: int = 420,
) -> Dict[str, str]:
    """Render Top Plan, Side Gallery Profile, and 3/4 Perspective Angle JPEGs directly from model.glb."""
    scene = trimesh.load(str(glb_path), force="scene")
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Top Plan View (looking down -Y onto the floral crown — shows pierced air gaps clearly!)
    top_im = _render_scene_view(scene, cam_dir=(0.0, 1.0, 0.04), metal_key=metal_key, stone_key=stone_key, size=size, zoom=1.18)
    top_p = out_dir / "reference.jpg"
    top_im.save(top_p, format="JPEG", quality=86, optimize=True)

    # 2. Side Profile View (looking down +Z — proves slim tiny flower crown height & comfort band!)
    side_im = _render_scene_view(scene, cam_dir=(0.0, 0.05, 1.0), metal_key=metal_key, stone_key=stone_key, size=size, zoom=1.08, up_override=(0.0, 1.0, 0.0))
    side_p = out_dir / "reference_side.jpg"
    side_im.save(side_p, format="JPEG", quality=86, optimize=True)

    # 3. 3/4 Perspective Angle View (shows 3D petal curvature, soft bevels & shank flow)
    ang_im = _render_scene_view(scene, cam_dir=(-0.56, 0.66, 0.50), metal_key=metal_key, stone_key=stone_key, size=size, zoom=1.12, up_override=(0.0, 1.0, 0.0))
    ang_p = out_dir / "reference_angle.jpg"
    ang_im.save(ang_p, format="JPEG", quality=86, optimize=True)

    return {
        "top": str(top_p),
        "side": str(side_p),
        "angle": str(ang_p),
    }


def analyze_gold_vs_nongold_air(image_path: Path) -> Dict[str, float]:
    """Segment a jewelry photo into gold metal vs non-gold gemstones/inlays vs open-air background.

    Ensures CAD reconstruction never fills open-air holes with gold and separates
    colored/brilliant gemstones from metallic gold surfaces cleanly.
    """
    im = Image.open(image_path).convert("RGB").resize((256, 256), Image.Resampling.BILINEAR)
    arr = np.asarray(im, dtype=np.float32) / 255.0
    r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]
    mx = np.maximum(np.maximum(r, g), b)
    mn = np.minimum(np.minimum(r, g), b)
    sat = np.where(mx > 1e-5, (mx - mn) / np.maximum(mx, 1e-5), 0.0)
    lum = 0.299 * r + 0.587 * g + 0.114 * b

    # Estimate studio background color from border pixels
    border = np.concatenate([arr[0, :], arr[-1, :], arr[:, 0], arr[:, -1]], axis=0)
    bg = np.median(border, axis=0)
    bg_dist = np.linalg.norm(arr - bg[None, None, :], axis=2)

    air_mask = bg_dist < 0.14
    # Warm gold (yellow/rose): R > G >= B with warm chroma, or bright polished white metal inside silhouette
    warm_gold = (~air_mask) & (r >= b + 0.06) & (g >= b + 0.02) & (sat >= 0.14)
    # Colored non-gold gemstones (ruby red, emerald green, sapphire blue) or high-sparkle white gems
    colored_gem = (~air_mask) & (~warm_gold) & (sat >= 0.28)
    bright_gem = (~air_mask) & (~warm_gold) & (sat < 0.12) & (lum > 0.86)
    nongold_gem = colored_gem | bright_gem
    silver_white_metal = (~air_mask) & (~warm_gold) & (~nongold_gem)

    n_tot = float(arr.shape[0] * arr.shape[1])
    metal_mask = warm_gold | silver_white_metal
    return {
        "open_air_pct": round(float(air_mask.sum()) / n_tot * 100.0, 2),
        "gold_metal_pct": round(float(metal_mask.sum()) / n_tot * 100.0, 2),
        "nongold_gem_pct": round(float(nongold_gem.sum()) / n_tot * 100.0, 2),
        "has_open_air_cutouts": bool(air_mask.sum() > 0.15 * n_tot),
        "has_nongold_gems": bool(nongold_gem.sum() > 0.004 * n_tot),
    }
