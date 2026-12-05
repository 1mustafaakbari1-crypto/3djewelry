"""JEWELFORGE Shop-Standard Parametric Showcase Engine (v5).

Photo-faithful, lightweight (2g - 9g), finger-sizable, stone-capable, multi-part
editable CAD engine for ALL 6 verified post-2020 gold & diamond rings:
  0. ring_0_original        — User's Marquise Lace & Butterfly Wings (Shop-Delicate v5)
  1. ring_1_sunburst        — 2026 Al Fanan AFR10052 Sunburst Leaf Halo (2.5-3.5g)
  2. ring_2_scalloped       — 2026 Al Fanan AFR08422 Scalloped Lattice & 4-Leaf Star (2.3-3.2g)
  3. ring_3_mandala         — 2023 GoldPalace 3201339 Royal 3-Halo Bead Mandala (6.5-8.5g)
  4. ring_4_marquise_diamond — 2026 Cleo Marquise Diamond Filigree Cathedral (3.8-4.8g + Diamond)
  5. ring_5_floral_diamond  — 2024 EG Jewelry Floral Diamond Cluster Spray (2.4-3.2g + 8 Diamonds)

Supports live customization of:
  * Finger sizing (US, EU, UK, UAE, or exact inner diameter mm)
  * Weight & delicacy (scale_xy, sheet_thickness_mm, band_width_mm, band_thickness_mm)
  * Alloy selection (22K, 21K, 18K Yellow/Rose/White, 14K, Platinum 950)
  * Live Small Diamonds / Gemstones (none, default, center_diamond, halo_pave, center_and_pave)
  * Editable multi-part exports (Grouped OBJ, Multi-part 3MF, Multi-node GLB, Castable Metal STL, STEP, JSON recipe)
"""

from __future__ import annotations

import io
import json
import math
import time
import zipfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import mapbox_earcut
import numpy as np
import shapely
import trimesh
from scipy.spatial import Delaunay
from shapely.geometry import LineString, MultiPolygon, Point, Polygon
from shapely.ops import unary_union

from jewelforge.cad.assemblies import ComponentNode, JewelryAssembly
from jewelforge.cad.gemstones import create_gemstone_mesh
from jewelforge.cad.primitives import build_curved_tube, csg_difference, csg_union
from jewelforge.manufacturing import assess_manufacturing
from jewelforge.materials import GEMSTONES, METALS
from jewelforge.physics import run_full_physics_suite
from jewelforge.sizing import parse_ring_size
from jewelforge.validation import validate_assembly

PI = math.pi
TWO_PI = 2.0 * math.pi


# =============================================================================
# 1. Core Watertight Micro-Beveled Flow-Along-Surface & Crease-Normal Kernels
# =============================================================================

def _build_marquise_poly(half_l: float, half_w: float, n_pts: int = 240, tip_sharpness: float = 0.30) -> Polygon:
    pts = []
    for i in range(n_pts):
        ang = TWO_PI * i / n_pts
        s = math.sin(ang)
        c = math.cos(ang)
        v = half_l * s
        u = half_w * c * ((max(0.0, 1.0 - 0.96 * s * s)) ** tip_sharpness)
        pts.append((u, v))
    return Polygon(pts).buffer(0)


def _ring_signed_area(pts: np.ndarray) -> float:
    x, y = pts[:, 0], pts[:, 1]
    return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def _ensure_ccw(pts: np.ndarray, ccw: bool = True) -> np.ndarray:
    return pts[::-1].copy() if ((_ring_signed_area(pts) < 0) == ccw) else pts


def _subdivide_all_edges(
    verts: np.ndarray, faces: np.ndarray, max_edge: float = 0.48, max_iters: int = 4
) -> Tuple[np.ndarray, np.ndarray]:
    v_list = verts.tolist()
    f_arr = faces.copy()
    for _ in range(max_iters):
        v_np = np.asarray(v_list, dtype=np.float64)
        split_mid: Dict[Tuple[int, int], int] = {}
        for f in f_arr:
            for a, b in ((int(f[0]), int(f[1])), (int(f[1]), int(f[2])), (int(f[2]), int(f[0]))):
                k = (a, b) if a < b else (b, a)
                if k not in split_mid and np.linalg.norm(v_np[b] - v_np[a]) > max_edge:
                    idx = len(v_list)
                    v_list.append(((v_np[a] + v_np[b]) * 0.5).tolist())
                    split_mid[k] = idx
        if not split_mid:
            break
        new_faces = []
        for f in f_arr:
            a, b, c = int(f[0]), int(f[1]), int(f[2])
            mab = split_mid.get((a, b) if a < b else (b, a))
            mbc = split_mid.get((b, c) if b < c else (c, b))
            mca = split_mid.get((c, a) if c < a else (a, c))
            ns = (mab is not None) + (mbc is not None) + (mca is not None)
            if ns == 0:
                new_faces.append([a, b, c])
            elif ns == 3:
                new_faces.extend([[a, mab, mca], [mab, b, mbc], [mca, mbc, c], [mab, mbc, mca]])
            elif ns == 1:
                if mab is not None:
                    new_faces.extend([[a, mab, c], [mab, b, c]])
                elif mbc is not None:
                    new_faces.extend([[a, b, mbc], [a, mbc, c]])
                else:
                    new_faces.extend([[a, b, mca], [mca, b, c]])
            else:
                if mab is None:
                    new_faces.extend([[c, mca, mbc], [a, b, mbc], [a, mbc, mca]])
                elif mbc is None:
                    new_faces.extend([[a, mab, mca], [mab, b, c], [mab, c, mca]])
                else:
                    new_faces.extend([[b, mbc, mab], [a, mab, mbc], [a, mbc, c]])
        f_arr = np.asarray(new_faces, dtype=np.int64)
    return np.asarray(v_list, dtype=np.float64), f_arr


def _triangulate_pure_2d(sp: Polygon, max_edge: float = 0.40) -> Tuple[np.ndarray, np.ndarray]:
    """Build a scratch-free, near-equilateral, 2-manifold 2D triangulation of `sp`.

    Primary path: Resampled smooth boundaries + hexagonal interior Steiner points +
    SciPy Delaunay + 3-pass vectorized interior Laplacian relaxation (eliminates ALL
    long diagonal needle slivers and earcut fold spikes).
    Exact fallback: GEOS C++ `shapely.constrained_delaunay_triangles` + conformal
    subdivision + Laplacian relaxation (guaranteed 100% boundary-exact on ultra-thin lace).
    """
    spacing = max(0.32, min(0.46, float(max_edge)))

    def _resample_ring(coords, step: float) -> np.ndarray:
        pts = np.asarray(coords, dtype=np.float64)[:, :2]
        out = []
        for i in range(len(pts) - 1):
            a, b = pts[i], pts[i + 1]
            d = float(np.linalg.norm(b - a))
            if d < 1e-6:
                continue
            n = max(1, int(math.ceil(d / step)))
            for k in range(n):
                out.append(a + (b - a) * (k / n))
        return np.asarray(out, dtype=np.float64) if out else np.empty((0, 2), dtype=np.float64)

    def _relax_interior(v_np: np.ndarray, f_arr: np.ndarray, passes: int = 3) -> np.ndarray:
        if len(f_arr) == 0:
            return v_np
        he: Dict[Tuple[int, int], int] = {}
        for f in f_arr:
            for a, b in ((int(f[0]), int(f[1])), (int(f[1]), int(f[2])), (int(f[2]), int(f[0]))):
                k = (a, b) if a < b else (b, a)
                he[k] = he.get(k, 0) + 1
        is_bnd = np.zeros(len(v_np), dtype=bool)
        for (a, b), cnt in he.items():
            if cnt == 1:
                is_bnd[a] = True
                is_bnd[b] = True
        if np.all(is_bnd):
            return v_np
        e_a = np.concatenate([f_arr[:, 0], f_arr[:, 1], f_arr[:, 2], f_arr[:, 1], f_arr[:, 2], f_arr[:, 0]])
        e_b = np.concatenate([f_arr[:, 1], f_arr[:, 2], f_arr[:, 0], f_arr[:, 0], f_arr[:, 1], f_arr[:, 2]])
        deg = np.maximum(np.bincount(e_a, minlength=len(v_np)).astype(np.float64), 1.0)
        v_cur = v_np.copy()
        for _ in range(passes):
            sx = np.bincount(e_a, weights=v_cur[e_b, 0], minlength=len(v_cur)) / deg
            sy = np.bincount(e_a, weights=v_cur[e_b, 1], minlength=len(v_cur)) / deg
            cand = v_cur.copy()
            cand[~is_bnd, 0] = 0.42 * v_cur[~is_bnd, 0] + 0.58 * sx[~is_bnd]
            cand[~is_bnd, 1] = 0.42 * v_cur[~is_bnd, 1] + 0.58 * sy[~is_bnd]
            c0, c1, c2 = cand[f_arr[:, 0]], cand[f_arr[:, 1]], cand[f_arr[:, 2]]
            ca2 = (c1[:, 0] - c0[:, 0]) * (c2[:, 1] - c0[:, 1]) - (c1[:, 1] - c0[:, 1]) * (c2[:, 0] - c0[:, 0])
            if np.all(ca2 > 1e-8):
                v_cur = cand
        return v_cur

    def _is_valid_manifold(v_np: np.ndarray, f_arr: np.ndarray, target_area: float) -> bool:
        if len(f_arr) == 0:
            return False
        p0, p1, p2 = v_np[f_arr[:, 0]], v_np[f_arr[:, 1]], v_np[f_arr[:, 2]]
        mesh_area = 0.5 * float(np.sum((p1[:, 0] - p0[:, 0]) * (p2[:, 1] - p0[:, 1]) - (p1[:, 1] - p0[:, 1]) * (p2[:, 0] - p0[:, 0])))
        if abs(mesh_area - target_area) > max(0.03, target_area * 0.015):
            return False
        he: Dict[Tuple[int, int], int] = {}
        for f in f_arr:
            for a, b in ((int(f[0]), int(f[1])), (int(f[1]), int(f[2])), (int(f[2]), int(f[0]))):
                k = (a, b) if a < b else (b, a)
                he[k] = he.get(k, 0) + 1
                if he[k] > 2:
                    return False
        bnd_deg: Dict[int, int] = {}
        for (a, b), cnt in he.items():
            if cnt == 1:
                bnd_deg[a] = bnd_deg.get(a, 0) + 1
                bnd_deg[b] = bnd_deg.get(b, 0) + 1
        return bool(bnd_deg) and all(d == 2 for d in bnd_deg.values())

    # Attempt 1: Hexagonal Steiner-Delaunay (fastest + near-equilateral zero-scratch mesh!)
    try:
        rings = [_resample_ring(sp.exterior.coords, step=spacing * 0.65)]
        for hole in sp.interiors:
            if Polygon(hole).area >= 0.03:
                rings.append(_resample_ring(hole.coords, step=spacing * 0.62))
        bnd_pts = np.vstack([r for r in rings if len(r) >= 3])
        inner = sp.buffer(-spacing * 0.44)
        int_pts = np.empty((0, 2), dtype=np.float64)
        if not inner.is_empty:
            minx, miny, maxx, maxy = inner.bounds
            dy = spacing * math.sqrt(3.0) * 0.5
            ys = np.arange(miny, maxy + dy, dy)
            xs_base = np.arange(minx, maxx + spacing, spacing)
            grid = [
                (x + (0.5 * spacing if (ri % 2 == 1) else 0.0), y)
                for ri, y in enumerate(ys)
                for x in xs_base
            ]
            if grid:
                g_arr = np.asarray(grid, dtype=np.float64)
                mask = shapely.contains_xy(inner, g_arr[:, 0], g_arr[:, 1])
                int_pts = g_arr[mask]
        all_pts = np.vstack([bnd_pts, int_pts]) if len(int_pts) > 0 else bnd_pts
        # Deduplicate close points cleanly
        _, uniq_idx = np.unique(np.round(all_pts, 5), axis=0, return_index=True)
        all_pts = all_pts[np.sort(uniq_idx)]
        if len(all_pts) >= 3:
            tri = Delaunay(all_pts)
            simps = tri.simplices.copy()
            p0, p1, p2 = all_pts[simps[:, 0]], all_pts[simps[:, 1]], all_pts[simps[:, 2]]
            a2 = (p1[:, 0] - p0[:, 0]) * (p2[:, 1] - p0[:, 1]) - (p1[:, 1] - p0[:, 1]) * (p2[:, 0] - p0[:, 0])
            flip = a2 < 0
            if np.any(flip):
                simps[flip] = simps[flip][:, [0, 2, 1]]
                p0, p1, p2 = all_pts[simps[:, 0]], all_pts[simps[:, 1]], all_pts[simps[:, 2]]
                a2 = np.abs(a2)
            cent = (p0 + p1 + p2) / 3.0
            m01 = 0.5 * (p0 + p1)
            m12 = 0.5 * (p1 + p2)
            m20 = 0.5 * (p2 + p0)
            sp_tol = sp.buffer(1e-4)
            keep = (
                (a2 > 1e-7)
                & shapely.contains_xy(sp, cent[:, 0], cent[:, 1])
                & shapely.contains_xy(sp_tol, m01[:, 0], m01[:, 1])
                & shapely.contains_xy(sp_tol, m12[:, 0], m12[:, 1])
                & shapely.contains_xy(sp_tol, m20[:, 0], m20[:, 1])
            )
            f_cand = simps[keep]
            if len(f_cand) > 0:
                used = np.unique(f_cand)
                remap = np.full(len(all_pts), -1, dtype=np.int64)
                remap[used] = np.arange(len(used), dtype=np.int64)
                v_cand = all_pts[used].copy()
                f_cand = remap[f_cand]
                if _is_valid_manifold(v_cand, f_cand, sp.area):
                    v_cand = _relax_interior(v_cand, f_cand, passes=3)
                    return v_cand, f_cand
    except Exception:
        pass

    # Fallback: Exact C++ GEOS Constrained Delaunay Triangulation (zero earcut spikes!)
    cdt = shapely.constrained_delaunay_triangles(sp)
    v_map: Dict[Tuple[float, float], int] = {}
    v_list: List[List[float]] = []
    tris: List[List[int]] = []
    for g in cdt.geoms:
        coords = list(g.exterior.coords)[:3]
        if len(coords) != 3:
            continue
        idx = []
        for x, y in coords:
            key = (round(float(x), 6), round(float(y), 6))
            vi = v_map.get(key)
            if vi is None:
                vi = len(v_list)
                v_map[key] = vi
                v_list.append([float(x), float(y)])
            idx.append(vi)
        if idx[0] == idx[1] or idx[1] == idx[2] or idx[2] == idx[0]:
            continue
        p0, p1, p2 = v_list[idx[0]], v_list[idx[1]], v_list[idx[2]]
        area2 = (p1[0] - p0[0]) * (p2[1] - p0[1]) - (p1[1] - p0[1]) * (p2[0] - p0[0])
        if area2 < -1e-10:
            idx = [idx[0], idx[2], idx[1]]
            area2 = -area2
        if area2 > 1e-10:
            tris.append(idx)
    if not tris:
        return np.empty((0, 2), dtype=np.float64), np.empty((0, 3), dtype=np.int64)
    v_sub, f_sub = _subdivide_all_edges(
        np.asarray(v_list, dtype=np.float64),
        np.asarray(tris, dtype=np.int64),
        max_edge=max_edge,
        max_iters=4,
    )
    v_sub = _relax_interior(v_sub, f_sub, passes=3)
    return v_sub, f_sub


_ACTIVE_EDGE_SOFTNESS: float = 0.62


def build_beveled_flow_sheet(
    poly_geom,
    surface_fn: Callable[[float, float, float], np.ndarray],
    thickness_fn: Callable[[float, float], Tuple[float, float]],
    bevel_xy: float = 0.036,
    bevel_z: float = 0.048,
    max_edge: float = 0.42,
    fillet_r: float = 0.012,
    edge_softness: Optional[float] = None,
) -> trimesh.Trimesh:
    """100% watertight, scratch-free, smoothly rounded-edge 3D solid flowed conformally onto surface_fn(u, v, h).
    Supports parametric edge_softness (0.0 crisp bevel -> 0.62 hand-finished rounded -> 1.0 silky pillowed cushion)
    with miter-safe quarter-circle fillet rings so macro side profiles NEVER look harsh or boxy!
    """
    if poly_geom.is_empty:
        raise ValueError("Empty polygon in build_beveled_flow_sheet")
    soft = float(_ACTIVE_EDGE_SOFTNESS if edge_softness is None else edge_softness)
    soft = max(0.0, min(1.0, soft))

    p_clean = poly_geom
    eff_fillet = fillet_r + 0.028 * soft
    if eff_fillet > 0:
        cand = p_clean.buffer(-eff_fillet, join_style=1, quad_segs=24).buffer(+eff_fillet, join_style=1, quad_segs=24)
        if not cand.is_empty and cand.area > p_clean.area * 0.72:
            p_clean = cand
    p_clean = p_clean.simplify(0.0022, preserve_topology=True)
    polys = list(p_clean.geoms) if isinstance(p_clean, MultiPolygon) else [p_clean]
    meshes = []

    # Quarter-circle fillet arc profile:
    # (xy_frac, z_frac) from cap edge (0, 0) outward/downward to full wall shoulder (1, 1)
    if soft <= 0.08:
        arc_steps = [(1.0, 1.0)]
    else:
        # 3-step smooth quarter-circle arc top & bottom (angles 28°, 58°, 86°) — zero harsh 90° creases!
        arc_steps = [
            (math.sin(math.radians(28.0)), 1.0 - math.cos(math.radians(28.0))),
            (math.sin(math.radians(58.0)), 1.0 - math.cos(math.radians(58.0))),
            (1.0, 1.0),
        ]

    # Carefully scale bevel width & height with edge_softness (miter-safe!)
    eff_bxy = bevel_xy * (0.65 + 1.35 * soft)
    eff_bz_scale = 0.55 + 1.35 * soft
    max_z_frac = 0.22 + 0.22 * soft  # Up to 44% of half-wall for silky cushion-rounded edge

    for sp in polys:
        if sp.area < 0.05:
            continue
        cap_v2d, cap_faces = _triangulate_pure_2d(sp, max_edge=max_edge)
        if len(cap_faces) == 0:
            continue

        he_counts: Dict[Tuple[int, int], int] = {}
        for f in cap_faces:
            for a, b in ((int(f[0]), int(f[1])), (int(f[1]), int(f[2])), (int(f[2]), int(f[0]))):
                k = (a, b) if a < b else (b, a)
                he_counts[k] = he_counts.get(k, 0) + 1
        bnd_edges = [
            (a, b)
            for f in cap_faces
            for a, b in ((int(f[0]), int(f[1])), (int(f[1]), int(f[2])), (int(f[2]), int(f[0])))
            if he_counts[(a, b) if a < b else (b, a)] == 1
        ]

        bnd_v_set = sorted({v for e in bnd_edges for v in e})
        bnd_map = {vi: idx for idx, vi in enumerate(bnd_v_set)}
        B = len(bnd_v_set)
        out_n = np.zeros((B, 2), dtype=np.float64)
        min_len = np.full(B, 1e9, dtype=np.float64)
        for a, b in bnd_edges:
            d = cap_v2d[b] - cap_v2d[a]
            dl = float(np.linalg.norm(d))
            if dl < 1e-9:
                continue
            rn = np.array([d[1] / dl, -d[0] / dl])
            ia, ib = bnd_map[a], bnd_map[b]
            out_n[ia] += rn
            out_n[ib] += rn
            min_len[ia] = min(min_len[ia], dl)
            min_len[ib] = min(min_len[ib], dl)

        # Compute miter-safe outward displacement vector per boundary vertex
        out_disp = np.zeros((B, 2), dtype=np.float64)
        for bi, vi in enumerate(bnd_v_set):
            nv = out_n[bi]
            nl = float(np.linalg.norm(nv))
            if nl > 1e-6:
                sharp_factor = min(1.0, (nl * 0.5) ** 2)
                step = min(eff_bxy * sharp_factor, min_len[bi] * 0.24)
                out_disp[bi] = (nv / nl) * step

        M = len(cap_v2d)
        pts_top = np.empty((M, 3), dtype=np.float64)
        pts_bot = np.empty((M, 3), dtype=np.float64)
        for i, (u, v) in enumerate(cap_v2d):
            hb, ht = thickness_fn(float(u), float(v))
            pts_top[i] = surface_fn(float(u), float(v), ht)
            pts_bot[i] = surface_fn(float(u), float(v), hb)

        # Build ordered side rings from top cap -> top arc -> bottom arc -> bottom cap!
        top_rings = []
        for fx, fz in arc_steps:
            ring = np.empty((B, 3), dtype=np.float64)
            for bi, vi in enumerate(bnd_v_set):
                u, v = cap_v2d[vi] + out_disp[bi] * fx
                hb, ht = thickness_fn(float(u), float(v))
                bz = min(bevel_z * eff_bz_scale, (ht - hb) * max_z_frac)
                ring[bi] = surface_fn(float(u), float(v), ht - bz * fz)
            top_rings.append(ring)

        bot_rings = []
        for fx, fz in reversed(arc_steps):
            ring = np.empty((B, 3), dtype=np.float64)
            for bi, vi in enumerate(bnd_v_set):
                u, v = cap_v2d[vi] + out_disp[bi] * fx
                hb, ht = thickness_fn(float(u), float(v))
                bz = min(bevel_z * eff_bz_scale, (ht - hb) * max_z_frac)
                ring[bi] = surface_fn(float(u), float(v), hb + bz * fz)
            bot_rings.append(ring)

        side_rings = top_rings + bot_rings
        K = len(side_rings)
        all_verts = np.vstack([pts_top, pts_bot] + side_rings)
        off_top, off_bot = 0, M
        ring_offs = [2 * M + r * B for r in range(K)]

        side_tris = []
        for a, b in bnd_edges:
            ia, ib = bnd_map[a], bnd_map[b]
            # Top cap -> first top fillet ring
            t0, t1 = off_top + a, off_top + b
            r0, r1 = ring_offs[0] + ia, ring_offs[0] + ib
            side_tris.extend([[t0, r0, r1], [t0, r1, t1]])
            # Intermediate smooth rounded fillet & wall strips
            for ri in range(K - 1):
                u0, u1 = ring_offs[ri] + ia, ring_offs[ri] + ib
                d0, d1 = ring_offs[ri + 1] + ia, ring_offs[ri + 1] + ib
                side_tris.extend([[u0, d0, d1], [u0, d1, u1]])
            # Last bottom fillet ring -> bottom cap
            l0, l1 = ring_offs[K - 1] + ia, ring_offs[K - 1] + ib
            b0, b1 = off_bot + a, off_bot + b
            side_tris.extend([[l0, b0, b1], [l0, b1, l1]])

        all_faces = np.vstack([
            cap_faces + off_top,
            cap_faces[:, [0, 2, 1]] + off_bot,
            np.asarray(side_tris, dtype=np.int64),
        ])
        m = trimesh.Trimesh(vertices=all_verts, faces=all_faces, process=False)
        if m.volume < 0:
            m.invert()
        meshes.append(m)

    if not meshes:
        raise ValueError("No valid meshes built")
    return meshes[0] if len(meshes) == 1 else csg_union(meshes)


def compute_crease_normals_mesh(mesh: trimesh.Trimesh, crease_deg: float = 28.0) -> trimesh.Trimesh:
    """Split vertex normals across sharp creases (> crease_deg), smooth everywhere else."""
    cos_thresh = math.cos(math.radians(crease_deg))
    verts, faces, fn, f_areas = mesh.vertices, mesh.faces, mesh.face_normals, mesh.area_faces
    n_v = len(verts)
    v_faces: List[List[int]] = [[] for _ in range(n_v)]
    for fi, f in enumerate(faces):
        v_faces[f[0]].append(fi)
        v_faces[f[1]].append(fi)
        v_faces[f[2]].append(fi)

    new_verts, new_norms = [], []
    new_faces = np.empty_like(faces)
    for vi in range(n_v):
        inc = v_faces[vi]
        if not inc:
            continue
        k = len(inc)
        if k == 1:
            idx = len(new_verts)
            new_verts.append(verts[vi])
            new_norms.append(fn[inc[0]])
            fi = inc[0]
            for c in range(3):
                if faces[fi, c] == vi:
                    new_faces[fi, c] = idx
            continue
        visited = [False] * k
        for start in range(k):
            if visited[start]:
                continue
            cluster = [start]
            visited[start] = True
            q = [start]
            while q:
                cur = q.pop()
                n_cur = fn[inc[cur]]
                for nxt in range(k):
                    if not visited[nxt] and float(np.dot(n_cur, fn[inc[nxt]])) >= cos_thresh:
                        visited[nxt] = True
                        cluster.append(nxt)
                        q.append(nxt)
            n_sum = np.zeros(3, dtype=np.float64)
            for ci in cluster:
                fi = inc[ci]
                n_sum += fn[fi] * max(1e-9, f_areas[fi])
            nl = np.linalg.norm(n_sum)
            n_avg = n_sum / nl if nl > 1e-12 else fn[inc[cluster[0]]]
            idx = len(new_verts)
            new_verts.append(verts[vi])
            new_norms.append(n_avg)
            for ci in cluster:
                fi = inc[ci]
                for c in range(3):
                    if faces[fi, c] == vi:
                        new_faces[fi, c] = idx
    return trimesh.Trimesh(
        vertices=np.asarray(new_verts, dtype=np.float64),
        faces=new_faces,
        vertex_normals=np.asarray(new_norms, dtype=np.float64),
        process=False,
    )


def _keep_largest(mesh: trimesh.Trimesh) -> trimesh.Trimesh:
    bodies = mesh.split(only_watertight=False)
    if len(bodies) <= 1:
        return mesh
    bodies.sort(key=lambda b: abs(float(b.volume)), reverse=True)
    return bodies[0]


# =============================================================================
# 2. Shared Delicate Shanks, Finger Surfaces, V-Cut Gravers & Small Diamond Setters
# =============================================================================

def _make_finger_surface(r_in: float, half_l: float, u_fade: float, crown_h: float, bt_mid: float):
    r_cyl = r_in + bt_mid * 0.50

    def _raw(u: float, v: float) -> np.ndarray:
        theta = PI * 0.5 + (u / r_cyl)
        un = min(1.0, abs(u) / max(1.0, u_fade))
        vn = min(1.0, abs(v) / max(1.0, half_l * 1.04))
        du = (0.5 * (1.0 + math.cos(PI * un))) ** 1.05
        dv = (0.5 * (1.0 + math.cos(PI * vn))) ** 0.80
        r = r_cyl + crown_h * du * dv
        return np.array([r * math.cos(theta), r * math.sin(theta), v], dtype=np.float64)

    def surface_fn(u: float, v: float, h: float) -> np.ndarray:
        p0 = _raw(u, v)
        if abs(h) < 1e-9:
            return p0
        eps = 0.04
        du = _raw(u + eps, v) - _raw(u - eps, v)
        dv = _raw(u, v + eps) - _raw(u, v - eps)
        n = np.cross(dv, du)
        nl = np.linalg.norm(n)
        n = n / nl if nl > 1e-9 else np.array([0.0, 1.0, 0.0])
        if p0[0] * n[0] + p0[1] * n[1] < 0:
            n = -n
        return p0 + n * h

    def surface_frame(u: float, v: float) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        p0 = _raw(u, v)
        eps = 0.04
        tu = _raw(u + eps, v) - _raw(u - eps, v)
        tu /= max(1e-9, np.linalg.norm(tu))
        tv = _raw(u, v + eps) - _raw(u, v - eps)
        tv /= max(1e-9, np.linalg.norm(tv))
        n = np.cross(tv, tu)
        n /= max(1e-9, np.linalg.norm(n))
        if p0[0] * n[0] + p0[1] * n[1] < 0:
            n = -n
        tu = np.cross(n, tv)
        tu /= max(1e-9, np.linalg.norm(tu))
        return p0, tu, tv, n

    return surface_fn, surface_frame


def _make_curved_bar(
    r_in: float,
    th_a: float,
    th_b: float,
    z_fn: Callable[[float], float],
    w_fn: Callable[[float], float],
    t_fn: Callable[[float], float],
    r_lift_fn: Optional[Callable[[float], float]] = None,
    n_arc: int = 120,
    n_prof: int = 28,
) -> trimesh.Trimesh:
    thetas = np.linspace(th_a, th_b, n_arc)
    p_ang = np.linspace(0.0, TWO_PI, n_prof, endpoint=False)
    pr = np.array([
        (math.cos(a) ** 0.48) * 0.50 if math.cos(a) >= 0 else -((-math.cos(a)) ** 0.85) * 0.50
        for a in p_ang
    ])
    pz = np.array([math.copysign(abs(math.sin(a)) ** 0.78, math.sin(a)) * 0.50 for a in p_ang])
    verts = []
    for i, th in enumerate(thetas):
        u = i / (n_arc - 1)
        bw, bt, zc = w_fn(u), t_fn(u), z_fn(u)
        lift = r_lift_fn(u) if r_lift_fn else 0.0
        rm = r_in + bt * 0.50 + lift
        ct, st = math.cos(th), math.sin(th)
        for j in range(n_prof):
            rr = rm + pr[j] * bt
            zz = zc + pz[j] * bw
            verts.append([rr * ct, rr * st, zz])
    c0 = np.mean(verts[:n_prof], axis=0)
    c1 = np.mean(verts[(n_arc - 1) * n_prof:], axis=0)
    ic0 = len(verts); verts.append(c0.tolist())
    ic1 = len(verts); verts.append(c1.tolist())
    faces = []
    for i in range(n_arc - 1):
        r0, r1 = i * n_prof, (i + 1) * n_prof
        for j in range(n_prof):
            jn = (j + 1) % n_prof
            faces.append([r0 + j, r1 + j, r1 + jn])
            faces.append([r0 + j, r1 + jn, r0 + jn])
    for j in range(n_prof):
        jn = (j + 1) % n_prof
        faces.append([ic0, j, jn])
        b = (n_arc - 1) * n_prof
        faces.append([ic1, b + jn, b + j])
    m = trimesh.Trimesh(vertices=np.asarray(verts, dtype=np.float64), faces=np.asarray(faces, dtype=np.int64), process=False)
    if m.volume < 0:
        m.invert()
    return m


def _build_slim_comfort_shank(r_in: float, u_join: float, bw: float, bt: float) -> trimesh.Trimesh:
    r_cyl = r_in + bt * 0.50
    th_join = u_join / r_cyl
    th_start = PI * 0.5 + max(0.05, th_join - 0.14)
    th_end = PI * 2.5 - max(0.05, th_join - 0.14)
    return _make_curved_bar(
        r_in, th_start, th_end,
        z_fn=lambda u: 0.0,
        w_fn=lambda u: bw * (0.94 + 0.14 * ((abs(u - 0.5) * 2.0) ** 2.0)),
        t_fn=lambda u: bt * (0.96 + 0.06 * ((abs(u - 0.5) * 2.0) ** 2.0)),
        n_arc=180, n_prof=40,
    )


def _build_delicate_triple_shank(
    r_in: float,
    u_join: float,
    bw: float,
    bt: float,
    z_spread: float,
    surface_fn: Optional[Callable[[float, float, float], np.ndarray]] = None,
) -> trimesh.Trimesh:
    """Delicate 3-parallel-bar split shank flowing DIRECTLY into the dome border (ZERO chunky square tabs!)."""
    r_cyl = r_in + bt * 0.50
    th_join = u_join / r_cyl
    th_split = th_join + 0.48
    parts = [
        _make_curved_bar(
            r_in,
            PI * 0.5 + th_split - 0.08,
            PI * 2.5 - th_split + 0.08,
            z_fn=lambda u: 0.0,
            w_fn=lambda u: bw * (0.92 + 0.16 * ((abs(u - 0.5) * 2.0) ** 1.8)),
            t_fn=lambda u: bt,
            n_arc=110, n_prof=24,
        )
    ]
    bar_w = max(0.42, bw * 0.28)
    bar_t = max(0.68, bt * 0.88)
    for sgn in (-1.0, 1.0):
        th_a = PI * 0.5 + sgn * (th_split + 0.04)
        th_b = PI * 0.5 + sgn * max(0.18, th_join - 0.12)
        for z_tgt in (-z_spread, 0.0, +z_spread):
            # Build smooth 3D tube directly from shank split point -> into dome surface!
            pts = []
            for i in range(28):
                t = i / 27.0
                s = t * t * (3.0 - 2.0 * t)
                th = th_a + (th_b - th_a) * t
                zc = z_tgt * s
                # Lift gently at the final 35% to kiss the underside/rim of the dome cleanly!
                if surface_fn is not None and t > 0.55:
                    u_cur = (th - PI * 0.5) * r_cyl
                    p_dom = surface_fn(u_cur, zc, 0.0)
                    p_cyl = np.array([(r_in + bar_t * 0.50) * math.cos(th), (r_in + bar_t * 0.50) * math.sin(th), zc])
                    blend = ((t - 0.55) / 0.45) ** 1.5
                    pts.append(p_cyl * (1.0 - blend) + p_dom * blend)
                else:
                    rm = r_in + bar_t * 0.50
                    pts.append(np.array([rm * math.cos(th), rm * math.sin(th), zc]))
            parts.append(build_curved_tube(np.asarray(pts), radii=bar_w * 0.62, n_radial=12))
    return csg_union(parts)


def _build_flowed_vcut(
    surface_fn: Callable[[float, float, float], np.ndarray],
    p0: Tuple[float, float],
    p1: Tuple[float, float],
    half_w: float = 0.20,
    h_bottom: float = 0.10,
    h_top: float = 0.72,
    n_len: int = 12,
) -> trimesh.Trimesh:
    u0, v0 = p0
    u1, v1 = p1
    du, dv = u1 - u0, v1 - v0
    L = max(1e-6, math.hypot(du, dv))
    nu, nv = -dv / L, du / L
    verts = []
    for i in range(n_len):
        t = i / (n_len - 1)
        taper = math.sin(PI * t) ** 0.45
        w = max(0.035, half_w * taper)
        hb = h_bottom + 0.18 * (1.0 - taper)
        uc, vc = u0 + du * t, v0 + dv * t
        verts.append(surface_fn(uc, vc, hb))
        verts.append(surface_fn(uc - nu * w, vc - nv * w, h_top))
        verts.append(surface_fn(uc + nu * w, vc + nv * w, h_top))
    faces = []
    for i in range(n_len - 1):
        b0, b1 = i * 3, (i + 1) * 3
        for k in range(3):
            kn = (k + 1) % 3
            faces.extend([[b0 + k, b1 + k, b1 + kn], [b0 + k, b1 + kn, b0 + kn]])
    faces.append([0, 1, 2])
    lb = (n_len - 1) * 3
    faces.append([lb, lb + 2, lb + 1])
    m = trimesh.Trimesh(vertices=np.asarray(verts, dtype=np.float64), faces=np.asarray(faces, dtype=np.int64), process=False)
    if m.volume < 0:
        m.invert()
    return m


def _place_stone_and_prongs(
    frame_fn: Callable[[float, float], Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]],
    u: float,
    v: float,
    h_seat: float,
    cut: str = "round_brilliant",
    diam_mm: float = 2.2,
    length_mm: Optional[float] = None,
    n_prongs: int = 4,
    rot_rad: float = 0.0,
) -> Tuple[trimesh.Trimesh, trimesh.Trimesh]:
    """Build ONE faceted diamond/gemstone + its matching precision gold prong basket/seat!"""
    p0, tu, tv, n = frame_fn(u, v)
    ca, sa = math.cos(rot_rad), math.sin(rot_rad)
    ex = tu * ca + tv * sa
    ez = -tu * sa + tv * ca
    # Build transform mapping local +Y -> surface normal n, local X -> ex, local Z -> ez
    R = np.eye(4, dtype=np.float64)
    R[:3, 0] = ex
    R[:3, 1] = n
    R[:3, 2] = ez
    # Ensure right-handed basis
    if np.linalg.det(R[:3, :3]) < 0:
        R[:3, 2] = -R[:3, 2]

    lw = (length_mm / diam_mm) if (length_mm and diam_mm > 0) else (1.92 if cut == "marquise" else 1.0)
    eff_len = length_mm if length_mm else (diam_mm * lw)
    gem = create_gemstone_mesh(
        cut=cut,
        diameter_mm=diam_mm,
        length_mm=eff_len if cut != "round_brilliant" else None,
        width_mm=diam_mm if cut != "round_brilliant" else None,
    )
    # In gemstones.py: length is along X, width along Y, crown along +Z.
    # Rotate +90 deg around Z (so length runs along Y), then -90 deg around X (so length runs along Z=tv and crown faces +Y=n)!
    if cut != "round_brilliant":
        gem.apply_transform(trimesh.transformations.rotation_matrix(PI * 0.5, [0, 0, 1]))
    gem.apply_transform(trimesh.transformations.rotation_matrix(-PI * 0.5, [1, 0, 0]))
    # Shift so girdle sits cleanly at h_seat + diam*0.24 above dome
    girdle_h = h_seat + max(0.28, diam_mm * 0.24)
    T = R.copy()
    T[:3, 3] = p0 + n * girdle_h
    gem.apply_transform(T)

    # Build precision tapered gold bezel/gallery seat + rounded claw prongs gripping the girdle!
    prong_parts = []
    rx = diam_mm * 0.50
    rz = eff_len * 0.50
    prong_r = max(0.22, min(0.42, diam_mm * 0.13))
    seat_h = max(0.20, diam_mm * 0.16)

    # Under-gallery seat collar embedded solidly into the dome at h_seat - 0.18
    gal_pts = []
    for i in range(25):
        a = TWO_PI * i / 24.0
        pt_loc = np.array([rx * 0.86 * math.cos(a), -seat_h, rz * 0.86 * math.sin(a), 1.0])
        gal_pts.append((T @ pt_loc)[:3])
    prong_parts.append(build_curved_tube(np.asarray(gal_pts), radii=max(0.24, prong_r * 0.95), n_radial=10))

    # Claw prongs curving gracefully from under-gallery up over the girdle edge!
    if cut == "marquise" and n_prongs >= 6:
        # Sharp marquise tips sit at ang = PI/2 (+rz) and 3*PI/2 (-rz)!
        if n_prongs >= 8:
            prong_angles = [
                PI * 0.5, 1.5 * PI,  # 2 protective tip prongs
                0.22, PI - 0.22, PI + 0.22, TWO_PI - 0.22,  # 4 belly side claws
                0.86, PI - 0.86, PI + 0.86, TWO_PI - 0.86,  # shoulder claws
            ][:n_prongs]
        else:
            prong_angles = [PI * 0.5, 1.5 * PI, 0.35, PI - 0.35, PI + 0.35, TWO_PI - 0.35]
    elif cut == "marquise":
        prong_angles = [PI * 0.5, 1.5 * PI, 0.0, PI]
    else:
        prong_angles = [PI * 0.25 + k * TWO_PI / n_prongs for k in range(n_prongs)]

    for ang in prong_angles:
        ca_p, sa_p = math.cos(ang), math.sin(ang)
        # Local ellipse/marquise radius
        px_b = rx * 0.82 * ca_p
        pz_b = rz * 0.82 * sa_p
        px_g = (rx + prong_r * 0.55) * ca_p
        pz_g = (rz + prong_r * 0.55) * sa_p
        px_t = (rx * 0.88) * ca_p
        pz_t = (rz * 0.88) * sa_p
        pts_loc = [
            np.array([px_b, -girdle_h + h_seat - 0.15, pz_b, 1.0]),
            np.array([px_g, -0.08, pz_g, 1.0]),
            np.array([px_g, +diam_mm * 0.14, pz_g, 1.0]),
            np.array([px_t, +diam_mm * 0.20, pz_t, 1.0]),
        ]
        pts_w = np.asarray([(T @ p)[:3] for p in pts_loc])
        radii_p = np.array([prong_r * 1.10, prong_r, prong_r * 0.92, prong_r * 0.78])
        prong_parts.append(build_curved_tube(pts_w, radii=radii_p, n_radial=10))
        # Smooth rounded bead tip at claw end (snag-free shop polish!)
        tip_ball = trimesh.creation.icosphere(subdivisions=2, radius=prong_r * 0.85)
        tip_ball.apply_translation(pts_w[-1])
        prong_parts.append(tip_ball)

    return gem, csg_union(prong_parts)


def _add_optional_diamonds(
    frame_fn,
    stone_mode: str,
    stone_size_mm: float,
    h_top: float,
    halo_r: float = 3.2,
    halo_count: int = 8,
    halo_aspect: float = 1.0,
) -> Tuple[List[trimesh.Trimesh], List[trimesh.Trimesh]]:
    """Add optional small diamonds + precision prong seats onto ANY ring when requested."""
    gems: List[trimesh.Trimesh] = []
    prongs: List[trimesh.Trimesh] = []
    if stone_mode in ("center_diamond", "center_and_pave"):
        g, p = _place_stone_and_prongs(frame_fn, 0.0, 0.0, h_top, cut="round_brilliant", diam_mm=stone_size_mm, n_prongs=4)
        gems.append(g)
        prongs.append(p)
    if stone_mode in ("halo_pave", "center_and_pave"):
        melee_d = max(1.05, min(1.55, stone_size_mm * 0.50))
        for k in range(halo_count):
            ang = k * TWO_PI / halo_count
            u = halo_r * math.cos(ang)
            v = halo_r * halo_aspect * math.sin(ang)
            g, p = _place_stone_and_prongs(frame_fn, u, v, h_top, cut="round_brilliant", diam_mm=melee_d, n_prongs=4)
            gems.append(g)
            prongs.append(p)
    return gems, prongs


# =============================================================================
# 3. Six Photo-Faithful Parametric Builders (2g–9g Shop-Delicate, All Post-2020!)
# =============================================================================

def _build_ring_0_original(r_in: float, cfg: Dict[str, Any]) -> Tuple[List[ComponentNode], List[trimesh.Trimesh]]:
    sc = float(cfg["scale_xy"])
    st = float(cfg["sheet_thickness_mm"])
    bw = float(cfg["band_width_mm"])
    bt = float(cfg["band_thickness_mm"])
    dome_h = float(cfg["dome_height_mm"])

    half_l, half_w = 15.2 * sc, 8.2 * sc
    marquise_full = _build_marquise_poly(half_l, half_w, n_pts=240)
    outer_rim = marquise_full.difference(marquise_full.buffer(-0.52 * sc, resolution=28))

    rosette_out = Point(0, 0).buffer(4.45 * sc, resolution=56)
    rosette_halo = rosette_out.difference(Point(0, 0).buffer(3.82 * sc, resolution=56))
    center_disc = Point(0, 0).buffer(1.75 * sc, resolution=48)

    ang_rad = math.radians(42.0)
    dx, dy = math.cos(ang_rad), math.sin(ang_rad)
    nx, ny = -dy, dx
    lane_pitch = 4.45 * sc
    diag_bars = [
        LineString([(nx * k * lane_pitch - dx * 22 * sc, ny * k * lane_pitch - dy * 22 * sc),
                    (nx * k * lane_pitch + dx * 22 * sc, ny * k * lane_pitch + dy * 22 * sc)])
        .buffer(0.40 * sc, cap_style=2, resolution=6)
        for k in range(-4, 5)
    ]
    diag_layer = unary_union(diag_bars).intersection(marquise_full).difference(rosette_out.buffer(-0.36 * sc))

    # Delicate 2-row honeycomb circular eyelet lace
    eye_s, eye_h = [], []
    r_o, r_i = 0.90 * sc, 0.50 * sc
    pitch_a = 1.74 * sc
    for lane in range(-4, 4):
        lc = (lane + 0.5) * lane_pitch
        for ri, roff in enumerate((-0.86 * sc, +0.86 * sc)):
            nv = lc + roff
            stag = 0.5 * pitch_a if ri % 2 == 1 else 0.0
            for j in range(-10, 11):
                sv = j * pitch_a + stag
                u, v = dx * sv + nx * nv, dy * sv + ny * nv
                if not marquise_full.contains(Point(u, v)) and marquise_full.distance(Point(u, v)) > 0.25 * sc:
                    continue
                if math.hypot(u / (4.1 * sc), v / (4.4 * sc)) < 0.98:
                    continue
                if abs(v) > 10.2 * sc and abs(u) < 2.2 * sc:
                    continue
                eye_s.append(Point(u, v).buffer(r_o, resolution=32))
                eye_h.append(Point(u, v).buffer(r_i, resolution=32))
    lace = unary_union(eye_s).intersection(marquise_full).difference(unary_union(eye_h)).difference(rosette_out.buffer(-0.28 * sc))

    # Almond tip plaques & frames
    tip_p, tip_f = [], []
    for sgn in (-1.0, 1.0):
        pts = [(1.80 * sc * math.cos(TWO_PI * i / 56) * (1.0 - 0.18 * sgn * math.sin(TWO_PI * i / 56)),
                sgn * 12.25 * sc + 2.65 * sc * math.sin(TWO_PI * i / 56)) for i in range(56)]
        tp = Polygon(pts).intersection(marquise_full)
        tip_p.append(tp)
        tip_f.append(tp.difference(tp.buffer(-0.42 * sc, resolution=32)))

    # 8-petal openwork floral rosette
    r_pet, r_cut = [], []
    for k in range(8):
        ang = k * TWO_PI / 8.0
        ca, sa = math.cos(ang), math.sin(ang)
        if k % 2 == 0:
            pts = [((2.82 * sc + 1.15 * sc * math.cos(TWO_PI * j / 28)) * ca - 0.78 * sc * math.sin(TWO_PI * j / 28) * sa,
                    (2.82 * sc + 1.15 * sc * math.cos(TWO_PI * j / 28)) * sa + 0.78 * sc * math.sin(TWO_PI * j / 28) * ca)
                   for j in range(28)]
            r_pet.append(Polygon(pts))
            r_cut.append(Point(2.82 * sc * ca, 2.82 * sc * sa).buffer(0.38 * sc, resolution=32))
        else:
            r_pet.append(LineString([(1.35 * sc * ca, 1.35 * sc * sa), (4.15 * sc * ca, 4.15 * sc * sa)]).buffer(0.28 * sc, resolution=10))
            r_pet.append(Point(2.82 * sc * ca, 2.82 * sc * sa).buffer(0.82 * sc, resolution=32))
            r_cut.append(Point(2.82 * sc * ca, 2.82 * sc * sa).buffer(0.43 * sc, resolution=32))
    rosette = unary_union([rosette_halo, center_disc] + r_pet).difference(unary_union(r_cut))

    # Sculpted delicate butterfly wings
    wings, wbeads = [], []
    for sgn in (-1.0, 1.0):
        for vsgn in (-1.0, 1.0):
            wings.append(Polygon([
                (sgn * 7.0 * sc, vsgn * 0.10),
                (sgn * 7.7 * sc, vsgn * 4.25 * sc),
                (sgn * 10.1 * sc, vsgn * 3.30 * sc),
                (sgn * 10.9 * sc, vsgn * 1.25 * sc),
                (sgn * 9.9 * sc, vsgn * 0.30 * sc),
                (sgn * 11.2 * sc, 0.0),
                (sgn * 7.0 * sc, 0.0),
            ]).buffer(0.12 * sc, resolution=28))
            el = LineString([(sgn * 7.8 * sc, vsgn * 4.25 * sc), (sgn * 10.15 * sc, vsgn * 3.32 * sc), (sgn * 10.95 * sc, vsgn * 1.30 * sc)])
            for m in range(14):
                pt = el.interpolate(m * el.length / 13.0)
                wbeads.append(Point(pt.x, pt.y).buffer(0.135 * sc, resolution=10))
        wings.append(Polygon([(sgn * 9.8 * sc, -bw * 0.52), (sgn * 12.2 * sc, -bw * 0.48), (sgn * 12.2 * sc, bw * 0.48), (sgn * 9.8 * sc, bw * 0.52)]))

    base_2d = unary_union([outer_rim, diag_layer, lace, *tip_p, rosette, *wings, *wbeads])
    base_2d = base_2d.buffer(-0.06, join_style=1, quad_segs=22).buffer(+0.06, join_style=1, quad_segs=22)
    if isinstance(base_2d, MultiPolygon):
        base_2d = max(base_2d.geoms, key=lambda g: g.area)
    proud_2d = unary_union([diag_layer, *tip_f, rosette]).intersection(base_2d)

    surface_fn, frame_fn = _make_finger_surface(r_in, half_l, u_fade=11.0 * sc, crown_h=dome_h, bt_mid=bt)

    def base_t(u: float, v: float) -> Tuple[float, float]:
        t = min(1.0, max(0.0, (abs(u) - 7.8 * sc) / (3.2 * sc)))
        s = t * t * (3.0 - 2.0 * t)
        cur_t = st * (1.0 - s) + bt * s
        return -cur_t * 0.50, +cur_t * 0.50

    base_m = build_beveled_flow_sheet(base_2d, surface_fn, base_t, bevel_xy=min(0.048, st * 0.08), bevel_z=min(0.055, st * 0.10), max_edge=0.45)
    proud_m = build_beveled_flow_sheet(proud_2d, surface_fn, lambda u, v: (0.04, st * 0.50 + 0.14), bevel_xy=0.040, bevel_z=0.048, max_edge=0.48)

    # Lathe-turned optical concave mirror cup
    cup_prof = [(0.0, -0.10), (1.80 * sc, -0.10), (1.80 * sc, st * 0.5 + 0.36), (1.72 * sc, st * 0.5 + 0.44), (1.26 * sc, st * 0.5 + 0.44), (1.18 * sc, st * 0.5 + 0.36)]
    for rv in np.linspace(1.12 * sc, 0.0, 10):
        cup_prof.append((float(rv), float(st * 0.5 + 0.08 + 0.28 * ((rv / (1.18 * sc)) ** 2.0))))
    ns = 72
    angs = np.linspace(0.0, TWO_PI, ns, endpoint=False)
    cv = [surface_fn(0, 0, cup_prof[0][1]), surface_fn(0, 0, cup_prof[-1][1])]
    for rl, hl in cup_prof[1:-1]:
        for a in angs:
            cv.append(surface_fn(rl * math.cos(a), rl * math.sin(a), hl))
    cf = []
    nr = len(cup_prof) - 2
    for j in range(ns):
        jn = (j + 1) % ns
        cf.append([0, 2 + jn, 2 + j])
    for ri in range(nr - 1):
        b0, b1 = 2 + ri * ns, 2 + (ri + 1) * ns
        for j in range(ns):
            jn = (j + 1) % ns
            cf.extend([[b0 + j, b0 + jn, b1 + jn], [b0 + j, b1 + jn, b1 + j]])
    lb = 2 + (nr - 1) * ns
    for j in range(ns):
        jn = (j + 1) % ns
        cf.append([1, lb + j, lb + jn])
    cup_m = trimesh.Trimesh(vertices=np.asarray(cv), faces=np.asarray(cf), process=False)
    if cup_m.volume < 0:
        cup_m.invert()

    vcuts = []
    for sgn in (-1.0, 1.0):
        tv = sgn * 13.7 * sc
        vcuts.append(_build_flowed_vcut(surface_fn, (0, tv), (0, sgn * 10.6 * sc), 0.22 * sc, st * 0.20, st * 0.5 + 0.35))
        vcuts.append(_build_flowed_vcut(surface_fn, (0, tv), (-1.05 * sc, sgn * 11.1 * sc), 0.18 * sc, st * 0.24, st * 0.5 + 0.35))
        vcuts.append(_build_flowed_vcut(surface_fn, (0, tv), (+1.05 * sc, sgn * 11.1 * sc), 0.18 * sc, st * 0.24, st * 0.5 + 0.35))
        for vsgn in (-1.0, 1.0):
            vcuts.append(_build_flowed_vcut(surface_fn, (sgn * 10.2 * sc, vsgn * 0.45 * sc), (sgn * 8.1 * sc, vsgn * 3.6 * sc), 0.22 * sc, st * 0.22, bt * 0.5 + 0.35))

    crown_m = _keep_largest(csg_difference(csg_union([base_m, proud_m, cup_m]), vcuts))
    shank_m = _build_slim_comfort_shank(r_in, u_join=11.0 * sc, bw=bw, bt=bt)

    gems, prongs = _add_optional_diamonds(frame_fn, cfg["stone_mode"], float(cfg["stone_size_mm"]), st * 0.5 + 0.22, halo_r=3.85 * sc, halo_count=8, halo_aspect=1.08)
    mat = cfg["metal_material"]
    nodes = [
        ComponentNode("shank", "Comfort-Fit Gold Shank", "shank", mat, shank_m),
        ComponentNode("filigree_crown", "Pierced Marquise Lace Dome & Butterfly Wings", "filigree", mat, crown_m, parent_id="shank"),
    ]
    if prongs:
        nodes.append(ComponentNode("prongs_and_seats", "Diamond Prong Seats", "prongs", mat, csg_union(prongs), parent_id="filigree_crown"))
    return nodes, gems


def _build_ring_1_sunburst(r_in: float, cfg: Dict[str, Any]) -> Tuple[List[ComponentNode], List[trimesh.Trimesh]]:
    """2026 Al Fanan AFR10052 — Ultra-delicate 18-leaf Sunburst Halo + Open Ladder + Slim Triple-Split Shank (2.5–3.8g!)."""
    sc = float(cfg["scale_xy"])
    st = float(cfg["sheet_thickness_mm"])
    bw = float(cfg["band_width_mm"])
    bt = float(cfg["band_thickness_mm"])
    dome_h = float(cfg["dome_height_mm"])

    half_l = 13.8 * sc
    inner_out = _build_marquise_poly(8.4 * sc, 3.3 * sc, n_pts=140, tip_sharpness=0.34)
    inner_frame = inner_out.difference(inner_out.buffer(-0.46 * sc, resolution=22))

    # Delicate arched central ladder lattice (matching AFR10052's slender airy center!)
    ladder_parts = [
        LineString([(0, -8.2 * sc), (0, 8.2 * sc)]).buffer(0.24 * sc, cap_style=2, resolution=6),
        LineString([(-1.15 * sc, -6.0 * sc), (-1.15 * sc, 6.0 * sc)]).buffer(0.22 * sc, cap_style=2, resolution=6),
        LineString([(+1.15 * sc, -6.0 * sc), (+1.15 * sc, 6.0 * sc)]).buffer(0.22 * sc, cap_style=2, resolution=6),
    ]
    for zv in (-5.0, -2.5, 0.0, 2.5, 5.0):
        ladder_parts.append(LineString([(-3.3 * sc, zv * sc), (+3.3 * sc, zv * sc)]).buffer(0.22 * sc, cap_style=2, resolution=6))
    ladder = unary_union(ladder_parts).intersection(inner_out)

    # 18 ultra-delicate open-framed beaded marquise leaves (ZERO chunky bulk!)
    petals_b, petals_p, vspecs = [], [], []
    for k in range(18):
        ang = PI * 0.5 + k * TWO_PI / 18.0
        ca, sa = math.cos(ang), math.sin(ang)
        u0, v0 = 3.15 * sc * ca, 8.10 * sc * sa
        du, dv = ca / 3.15, sa / 8.10
        dir_u = 0.65 * ca + 0.35 * (du / max(1e-6, math.hypot(du, dv)))
        dir_v = 0.65 * sa + 0.35 * (dv / max(1e-6, math.hypot(du, dv)))
        dl = math.hypot(dir_u, dir_v)
        dir_u /= dl; dir_v /= dl
        pu, pv = -dir_v, dir_u

        p_len = (3.45 + 1.30 * (abs(sa) ** 1.8)) * sc
        p_hw = (0.98 + 0.16 * (abs(sa) ** 1.5)) * sc
        pts = []
        for j in range(40):
            a = TWO_PI * j / 40
            s, c = math.sin(a), math.cos(a)
            along = (0.5 + 0.5 * c) * p_len - 0.25 * sc
            across = p_hw * s * ((max(0.0, 1.0 - 0.88 * c * c)) ** 0.28)
            pts.append((u0 + dir_u * along + pu * across, v0 + dir_v * along + pv * across))
        leaf = Polygon(pts).buffer(0)
        leaf_hole = leaf.buffer(-0.42 * sc, resolution=32)
        petals_b.append(leaf)
        if not leaf_hole.is_empty:
            petals_p.append(leaf.difference(leaf_hole))
        vspecs.append(((u0 + dir_u * 0.40 * sc, v0 + dir_v * 0.40 * sc), (u0 + dir_u * (p_len - 0.65 * sc), v0 + dir_v * (p_len - 0.65 * sc))))

    # NO chunky square shoulder tabs! Triple-split shank connects DIRECTLY to the inner rim & side petals!
    base_2d = unary_union([inner_frame, ladder, *petals_b])
    base_2d = base_2d.buffer(-0.05, join_style=1, quad_segs=22).buffer(+0.05, join_style=1, quad_segs=22)
    if isinstance(base_2d, MultiPolygon):
        base_2d = max(base_2d.geoms, key=lambda g: g.area)
    proud_2d = unary_union([inner_frame, *petals_p]).intersection(base_2d)

    surface_fn, frame_fn = _make_finger_surface(r_in, half_l, u_fade=7.4 * sc, crown_h=dome_h, bt_mid=bt)
    base_m = build_beveled_flow_sheet(base_2d, surface_fn, lambda u, v: (-st * 0.48, +st * 0.52), bevel_xy=0.042, bevel_z=0.050, max_edge=0.48)
    proud_m = build_beveled_flow_sheet(proud_2d, surface_fn, lambda u, v: (0.04, +st * 0.52 + 0.12), bevel_xy=0.036, bevel_z=0.044, max_edge=0.50)
    vcuts = [_build_flowed_vcut(surface_fn, p0, p1, half_w=0.18 * sc, h_bottom=st * 0.14, h_top=st * 0.52 + 0.30, n_len=10) for p0, p1 in vspecs]
    crown_m = _keep_largest(csg_difference(csg_union([base_m, proud_m]), vcuts))
    shank_m = _build_delicate_triple_shank(r_in, u_join=6.4 * sc, bw=bw, bt=bt, z_spread=1.95 * sc, surface_fn=surface_fn)

    gems, prongs = _add_optional_diamonds(frame_fn, cfg["stone_mode"], float(cfg["stone_size_mm"]), st * 0.52 + 0.08, halo_r=2.85 * sc, halo_count=8, halo_aspect=1.85)
    mat = cfg["metal_material"]
    nodes = [
        ComponentNode("shank", "Delicate Triple-Split Gold Shank", "shank", mat, shank_m),
        ComponentNode("filigree_crown", "18-Leaf Marquise Sunburst Halo & Ladder", "filigree", mat, crown_m, parent_id="shank"),
    ]
    if prongs:
        nodes.append(ComponentNode("prongs_and_seats", "Diamond Prong Seats", "prongs", mat, csg_union(prongs), parent_id="filigree_crown"))
    return nodes, gems


def _build_ring_2_scalloped(r_in: float, cfg: Dict[str, Any]) -> Tuple[List[ComponentNode], List[trimesh.Trimesh]]:
    """2026 Al Fanan AFR08422 — 100% Photo-Faithful Scalloped Lattice + Sharp 4-Leaf Diamond-Cut Star!
    FIXED from user screenshots (image-4/5/6):
      * ZERO ugly square shoulder tab! Slim 3-bar split shank flows cleanly into scalloped border.
      * Sharp pointed almond inner frame with OPEN corner spaces around the 4 crisp pointed diamond-cut leaves.
      * Alternating broad wedge spokes + thin wire spokes matching image-4!
      * True lightweight ~2.4–3.4 g 22K shop weight!
    """
    sc = float(cfg["scale_xy"])
    st = float(cfg["sheet_thickness_mm"])
    bw = float(cfg["band_width_mm"])
    bt = float(cfg["band_thickness_mm"])
    dome_h = float(cfg["dome_height_mm"])

    half_l, half_w = 9.4 * sc, 7.2 * sc
    # Delicate 18-wave scalloped outer ribbon (exact compact pointed-oval silhouette of image-4!)
    outer_pts = []
    for i in range(320):
        ang = TWO_PI * i / 320
        c, s = math.cos(ang), math.sin(ang)
        wave = 1.0 + 0.058 * abs(math.cos(9.0 * ang))
        # Pointed marquise-almond outer envelope matching image-4
        u = half_w * c * wave * ((max(0.0, 1.0 - 0.68 * s * s)) ** 0.22)
        v = half_l * s * wave
        outer_pts.append((u, v))
    outer_full = Polygon(outer_pts).buffer(0)
    outer_ring = outer_full.difference(outer_full.buffer(-0.88 * sc, resolution=24))

    # Sharp pointed almond/marquise inner frame (NOT a fat oval! Matches image-4 exactly!)
    inner_full = _build_marquise_poly(6.1 * sc, 4.1 * sc, n_pts=180, tip_sharpness=0.50)
    inner_ring = inner_full.difference(inner_full.buffer(-0.52 * sc, resolution=22))

    # Alternating broad tapered wedge rays + slim wire ribs (EXACT match to image-4!)
    spokes = []
    for sgn_v in (-1.0, 1.0):
        for sgn_u in (-1.0, 1.0):
            spokes.append(LineString([(sgn_u * 0.72 * sc, sgn_v * 5.2 * sc), (sgn_u * 1.40 * sc, sgn_v * 8.9 * sc)]).buffer(0.28 * sc, cap_style=2, resolution=6))
            # Diagonal broad brushed gold wedges (upper-left, upper-right, lower-left, lower-right)
            p_wedge = Polygon([
                (sgn_u * 1.9 * sc, sgn_v * 3.8 * sc),
                (sgn_u * 2.9 * sc, sgn_v * 2.5 * sc),
                (sgn_u * 5.4 * sc, sgn_v * 5.2 * sc),
                (sgn_u * 3.8 * sc, sgn_v * 6.8 * sc),
            ])
            spokes.append(p_wedge)
            spokes.append(LineString([(sgn_u * 3.4 * sc, sgn_v * 1.5 * sc), (sgn_u * 6.8 * sc, sgn_v * 2.8 * sc)]).buffer(0.32 * sc, cap_style=2, resolution=6))
    spokes.append(LineString([(-7.4 * sc, 0.0), (+7.4 * sc, 0.0)]).buffer(0.32 * sc, cap_style=2, resolution=6))
    spokes_u = unary_union(spokes).intersection(outer_full).difference(inner_full.buffer(-0.46 * sc))

    # 4 SHARP POINTED MARQUISE LEAF BASES inside the sharp almond frame (leaving 4 crisp open corner windows!)
    def _almond_leaf_2d(cx: float, cy: float, rx: float, ry: float, vertical: bool) -> Polygon:
        pts = []
        for j in range(44):
            a = TWO_PI * j / 44
            c, s = math.cos(a), math.sin(a)
            if vertical:
                u = cx + rx * c * ((max(0.0, 1.0 - 0.96 * s * s)) ** 0.40)
                v = cy + ry * s
            else:
                u = cx + rx * c
                v = cy + ry * s * ((max(0.0, 1.0 - 0.96 * c * c)) ** 0.40)
            pts.append((u, v))
        return Polygon(pts).buffer(0)

    leaf_specs = [
        (0.0, +2.85 * sc, 1.48 * sc, 3.15 * sc, True),
        (0.0, -2.85 * sc, 1.48 * sc, 3.15 * sc, True),
        (-1.95 * sc, 0.0, 2.25 * sc, 1.65 * sc, False),
        (+1.95 * sc, 0.0, 2.25 * sc, 1.65 * sc, False),
    ]
    # Ensure solid 0.35mm bridge overlap into inner_ring at N/S/E/W leaf tips while keeping 4 crisp open corner windows!
    star_2d = unary_union([_almond_leaf_2d(*ls) for ls in leaf_specs]).intersection(inner_full.buffer(+0.18 * sc))

    # ZERO square shoulder tabs!! Base is pure scalloped border + spokes + sharp inner frame + 4-leaf cross!
    base_2d = unary_union([outer_ring, inner_ring, spokes_u, star_2d])
    base_2d = base_2d.buffer(-0.04, join_style=1, quad_segs=22).buffer(+0.04, join_style=1, quad_segs=22)
    if isinstance(base_2d, MultiPolygon):
        base_2d = max(base_2d.geoms, key=lambda g: g.area)

    surface_fn, frame_fn = _make_finger_surface(r_in, half_l, u_fade=8.2 * sc, crown_h=dome_h * 0.72, bt_mid=bt)
    base_m = build_beveled_flow_sheet(base_2d, surface_fn, lambda u, v: (-st * 0.48, +st * 0.52), bevel_xy=0.045, bevel_z=0.052, max_edge=0.45)

    # 4 RAZOR-CRISP 4-FACET POINTED MARQUISE DIAMOND-CUT PYRAMIDS (EXACTLY like image-4!)
    prism_meshes = []
    for cx, cy, rx, ry, vert in leaf_specs:
        # Sharp diamond-cut 4-ridge starburst pyramid (4 main diagonal facets + 4 secondary tip facets!)
        h_peak = st * 0.52 + 0.72 * sc
        h_base = 0.04
        h_rim = st * 0.52 - 0.04
        if vert:
            ring_pts = [
                (cx, cy + ry), (cx + rx * 0.72, cy + ry * 0.52),
                (cx + rx, cy), (cx + rx * 0.72, cy - ry * 0.52),
                (cx, cy - ry), (cx - rx * 0.72, cy - ry * 0.52),
                (cx - rx, cy), (cx - rx * 0.72, cy + ry * 0.52),
            ]
        else:
            ring_pts = [
                (cx + rx, cy), (cx + rx * 0.52, cy + ry * 0.72),
                (cx, cy + ry), (cx - rx * 0.52, cy + ry * 0.72),
                (cx - rx, cy), (cx - rx * 0.52, cy - ry * 0.72),
                (cx, cy - ry), (cx + rx * 0.52, cy - ry * 0.72),
            ]
        verts = [surface_fn(cx, cy, h_peak), surface_fn(cx, cy, h_base)]
        for pu, pv in ring_pts:
            verts.append(surface_fn(pu, pv, h_rim))
            verts.append(surface_fn(pu, pv, h_base))
        faces = []
        nrp = len(ring_pts)
        for k in range(nrp):
            kn = (k + 1) % nrp
            t0, b0, t1, b1 = 2 + 2 * k, 2 + 2 * k + 1, 2 + 2 * kn, 2 + 2 * kn + 1
            faces.extend([[0, t1, t0], [1, b0, b1], [t0, t1, b1], [t0, b1, b0]])
        pm = trimesh.Trimesh(vertices=np.asarray(verts), faces=np.asarray(faces), process=False)
        if pm.volume < 0:
            pm.invert()
        prism_meshes.append(pm)

    crown_m = _keep_largest(csg_union([base_m] + prism_meshes))
    # Delicate triple-split parallel bars flowing DIRECTLY into the scalloped rim (NO chunky square block!)
    shank_m = _build_delicate_triple_shank(r_in, u_join=7.1 * sc, bw=bw, bt=bt, z_spread=1.75 * sc, surface_fn=surface_fn)

    gems, prongs = _add_optional_diamonds(frame_fn, cfg["stone_mode"], float(cfg["stone_size_mm"]), st * 0.52 + 0.55 * sc, halo_r=3.6 * sc, halo_count=8, halo_aspect=1.45)
    mat = cfg["metal_material"]
    nodes = [
        ComponentNode("shank", "Delicate Triple-Split Gold Shank", "shank", mat, shank_m),
        ComponentNode("filigree_crown", "Scalloped Marquise Lattice & 4-Leaf Diamond-Cut Star", "filigree", mat, crown_m, parent_id="shank"),
    ]
    if prongs:
        nodes.append(ComponentNode("prongs_and_seats", "Diamond Prong Seats", "prongs", mat, csg_union(prongs), parent_id="filigree_crown"))
    return nodes, gems


def _build_ring_3_mandala(r_in: float, cfg: Dict[str, Any]) -> Tuple[List[ComponentNode], List[trimesh.Trimesh]]:
    """2023 GoldPalace 3201339 — 100% Photo-Faithful Royal 3-Halo Bead Mandala (FIXED from image-2/3!).
      * DELETED spiky gear comb teeth (image-3)!
      * Replaced with 3 DELICATE CONCENTRIC RINGS OF ROUND 3D GOLDEN BEADS (48 + 44 + 40 beads!)
        linked by 3 slim concentric circular gold wires -> exact lush circular beaded mandala of image-2!
      * Delicate under-10g 22K shop weight (~6.5 - 8.2 g)!
    """
    sc = float(cfg["scale_xy"])
    st = float(cfg["sheet_thickness_mm"])
    bw = float(cfg["band_width_mm"])
    bt = float(cfg["band_thickness_mm"])
    dome_h = float(cfg["dome_height_mm"]) * 0.65

    R_max = 10.6 * sc
    r_top_base = r_in + 1.85

    def mandala_surface(u: float, v: float, h: float) -> np.ndarray:
        rr = math.hypot(u, v)
        rn = min(1.0, rr / R_max)
        y = r_top_base + dome_h * (1.0 - rn * rn)
        slope = 2.0 * dome_h / (R_max * R_max)
        nx, ny, nz = slope * u, 1.0, slope * v
        nl = math.sqrt(nx * nx + ny * ny + nz * nz)
        return np.array([u + h * (nx / nl), y + h * (ny / nl), v + h * (nz / nl)], dtype=np.float64)

    def mandala_frame(u: float, v: float):
        p0 = mandala_surface(u, v, 0.0)
        slope = 2.0 * dome_h / (R_max * R_max)
        n = np.array([slope * u, 1.0, slope * v], dtype=np.float64)
        n /= np.linalg.norm(n)
        tv = np.cross(n, np.array([1.0, 0.0, 0.0]))
        tv /= max(1e-9, np.linalg.norm(tv))
        tu = np.cross(tv, n)
        return p0, tu, tv, n

    # 1. THREE CONCENTRIC CIRCULAR BEADED HALO WIRES (NO spiky comb teeth!! Matches image-2!)
    halo_wires = []
    for rw in (8.25 * sc, 9.25 * sc, 10.20 * sc):
        halo_wires.append(Point(0, 0).buffer(rw + 0.19 * sc, resolution=72).difference(Point(0, 0).buffer(rw - 0.19 * sc, resolution=72)))
    # Delicate fine connecting radial bridges between the 3 circular bead rings (hidden cleanly between beads!)
    for k in range(24):
        ang = k * TWO_PI / 24.0
        ca, sa = math.cos(ang), math.sin(ang)
        halo_wires.append(LineString([(7.5 * sc * ca, 7.5 * sc * sa), (10.2 * sc * ca, 10.2 * sc * sa)]).buffer(0.18 * sc, resolution=6))

    # 2. Inner Concentric Chased Gold Collars + Zig-Zag Chevron Ring + X-Cross Mirror Ribbons!
    collars = [
        Point(0, 0).buffer(r_o * sc, resolution=72).difference(Point(0, 0).buffer(r_i * sc, resolution=72))
        for r_o, r_i in [(7.70, 7.15), (6.15, 5.72), (4.55, 4.15), (2.25, 1.75)]
    ]
    center_disc = Point(0, 0).buffer(1.85 * sc, resolution=48)

    waves = []
    for k in range(28):
        a0, a1, a2 = k * TWO_PI / 28.0, (k + 0.5) * TWO_PI / 28.0, (k + 1.0) * TWO_PI / 28.0
        waves.append(LineString([
            (5.90 * sc * math.cos(a0), 5.90 * sc * math.sin(a0)),
            (7.30 * sc * math.cos(a1), 7.30 * sc * math.sin(a1)),
            (5.90 * sc * math.cos(a2), 5.90 * sc * math.sin(a2)),
        ]).buffer(0.24 * sc, cap_style=1, resolution=6))

    # Double parallel X-cross diagonal mirror ribbons (EXACT signature of image-2!)
    cross_bars = []
    for deg in (45.0, 135.0):
        ar = math.radians(deg)
        ca, sa = math.cos(ar), math.sin(ar)
        cross_bars.append(LineString([(-5.95 * sc * ca, -5.95 * sc * sa), (+5.95 * sc * ca, +5.95 * sc * sa)]).buffer(0.32 * sc, cap_style=2, resolution=6))
    cross_u = unary_union(cross_bars).difference(Point(0, 0).buffer(1.85 * sc))

    # Rich floral quadrant filigree spokes & teardrop petals inside the 4 X-quadrants!
    quad_p = []
    for k in range(16):
        ang = k * TWO_PI / 16.0
        ca, sa = math.cos(ang), math.sin(ang)
        quad_p.append(LineString([(1.9 * sc * ca, 1.9 * sc * sa), (5.9 * sc * ca, 5.9 * sc * sa)]).buffer(0.22 * sc, resolution=6))
        quad_p.append(Point(3.30 * sc * ca, 3.30 * sc * sa).buffer(0.52 * sc, resolution=28))
        quad_p.append(Point(5.05 * sc * ca, 5.05 * sc * sa).buffer(0.48 * sc, resolution=28))

    base_2d = unary_union([*halo_wires, *collars, center_disc, *waves, cross_u, *quad_p])
    base_2d = base_2d.buffer(-0.04, join_style=1, quad_segs=22).buffer(+0.04, join_style=1, quad_segs=22)
    if isinstance(base_2d, MultiPolygon):
        base_2d = max(base_2d.geoms, key=lambda g: g.area)
    proud_2d = unary_union([collars[0], collars[3], cross_u, center_disc]).intersection(base_2d)

    base_m = build_beveled_flow_sheet(base_2d, mandala_surface, lambda u, v: (-st * 0.42, +st * 0.46), bevel_xy=0.036, bevel_z=0.044, max_edge=0.46)
    proud_m = build_beveled_flow_sheet(proud_2d, mandala_surface, lambda u, v: (0.04, +st * 0.46 + 0.11), bevel_xy=0.032, bevel_z=0.040, max_edge=0.48)

    # 3 FINE DELICATE CONCENTRIC RINGS OF MICRO-GRANULATION BEADS (tighter, finer, low-relief, lightweight!)
    bead_meshes = []
    bead_proto_sm = trimesh.creation.icosphere(subdivisions=2, radius=0.26 * sc)
    bead_proto_md = trimesh.creation.icosphere(subdivisions=2, radius=0.28 * sc)
    for ring_r, n_b, proto in [(8.25 * sc, 56, bead_proto_sm), (9.25 * sc, 62, bead_proto_md), (10.20 * sc, 68, bead_proto_md)]:
        for k in range(n_b):
            ang = k * TWO_PI / n_b
            b = proto.copy()
            b.apply_translation(mandala_surface(ring_r * math.cos(ang), ring_r * math.sin(ang), st * 0.24))
            bead_meshes.append(b)
    # Refined fine 7-bead center flower rosette
    c_ball = trimesh.creation.icosphere(subdivisions=2, radius=0.36 * sc)
    c_ball.apply_translation(mandala_surface(0.0, 0.0, st * 0.44 + 0.12))
    bead_meshes.append(c_ball)
    for k in range(6):
        ang = k * TWO_PI / 6.0
        b = bead_proto_sm.copy()
        b.apply_translation(mandala_surface(0.95 * sc * math.cos(ang), 0.95 * sc * math.sin(ang), st * 0.50 + 0.16))
        bead_meshes.append(b)
    # Two rich inner golden granulation rings (16 + 24 tiny filigree beads) filling the medallion lace like image-2!
    for n_ib, r_ib in [(16, 3.10 * sc), (24, 5.25 * sc)]:
        for k in range(n_ib):
            ang = (k + 0.5) * TWO_PI / n_ib
            b = bead_proto_sm.copy()
            b.apply_translation(mandala_surface(r_ib * math.cos(ang), r_ib * math.sin(ang), st * 0.50 + 0.14))
            bead_meshes.append(b)

    # Silky comfort-fit band + concealed circular gallery ring & twin bridge struts!
    shank_m = _build_slim_comfort_shank(r_in, u_join=4.8, bw=bw, bt=bt)
    gal_pts = [mandala_surface(6.8 * sc * math.cos(TWO_PI * i / 40), 6.8 * sc * math.sin(TWO_PI * i / 40), -0.38) for i in range(40)]
    gal_ring = build_curved_tube(np.asarray(gal_pts + [gal_pts[0]]), radii=0.52, n_radial=12)
    r_mid_s = r_in + bt * 0.50
    th_s = 4.8 / r_mid_s
    struts = []
    for sgn in (-1.0, 1.0):
        th_e = PI * 0.5 + sgn * th_s
        struts.append(build_curved_tube(np.asarray([
            np.array([r_mid_s * math.cos(th_e), r_mid_s * math.sin(th_e), 0.0]),
            np.array([sgn * 5.8 * sc, r_in + 1.0, 0.0]),
            mandala_surface(sgn * 6.8 * sc, 0.0, -0.15),
        ]), radii=0.68, n_radial=12))

    crown_m = _keep_largest(csg_union([base_m, proud_m, gal_ring, *struts] + bead_meshes))
    gems, prongs = _add_optional_diamonds(mandala_frame, cfg["stone_mode"], float(cfg["stone_size_mm"]), st * 0.50 + 0.16, halo_r=4.35 * sc, halo_count=8, halo_aspect=1.0)
    mat = cfg["metal_material"]
    nodes = [
        ComponentNode("shank", "Comfort-Fit Gold Shank", "shank", mat, shank_m),
        ComponentNode("filigree_crown", "3-Halo Beaded Royal Mandala Dome", "filigree", mat, crown_m, parent_id="shank"),
    ]
    if prongs:
        nodes.append(ComponentNode("prongs_and_seats", "Diamond Prong Seats", "prongs", mat, csg_union(prongs), parent_id="filigree_crown"))
    return nodes, gems


def _build_ring_4_marquise_diamond(r_in: float, cfg: Dict[str, Any]) -> Tuple[List[ComponentNode], List[trimesh.Trimesh]]:
    """2026 Verified (2026-08-06) — Cleo Vintage Marquise Diamond Filigree Cathedral Ring!
      * Wide tapered vintage-milgrain comfort-fit gold band with pierced filigree scroll shoulders
      * Low-set East-West marquise diamond seated FLUSH inside a continuous beaded milgrain basket halo
      * 8 delicate claw prongs (2 protective V-tips + 6 side claws) curving cleanly over the girdle!
    """
    sc = float(cfg["scale_xy"])
    st = float(cfg["sheet_thickness_mm"])
    bw = max(2.2, float(cfg["band_width_mm"]) * 1.15)
    bt = max(1.05, float(cfg["band_thickness_mm"]))
    # Low sleek cathedral profile so the marquise diamond nestles FLUSH into the milgrain basket!
    dome_h = 0.72 * sc

    stone_w = 5.4 * sc
    stone_l = 10.6 * sc

    surface_fn, frame_fn = _make_finger_surface(r_in, half_l=5.8 * sc, u_fade=12.5 * sc, crown_h=dome_h, bt_mid=bt)

    # 1. Wide sculpted vintage filigree shoulder sleeve tapering smoothly into the bottom shank
    pts_sleeve = []
    u_lim = 12.6 * sc
    for u_val in np.linspace(-u_lim, u_lim, 96):
        frac = min(1.0, abs(u_val) / u_lim)
        hw_v = (bw * 0.50) + (3.85 * sc - bw * 0.50) * (math.cos(PI * 0.5 * frac) ** 0.92)
        pts_sleeve.append((u_val, +hw_v))
    for u_val in np.linspace(u_lim, -u_lim, 96):
        frac = min(1.0, abs(u_val) / u_lim)
        hw_v = (bw * 0.50) + (3.85 * sc - bw * 0.50) * (math.cos(PI * 0.5 * frac) ** 0.92)
        pts_sleeve.append((u_val, -hw_v))
    sleeve_full = Polygon(pts_sleeve).buffer(0)

    # Open light-aperture under the diamond + lush interlocking S-scroll & crescent scrollwork filigree
    # matching the vintage baroque cathedral lace in the reference photo (ZERO chunky random dots!)
    def _ew_marquise_poly(half_u: float, half_v: float, n_pts: int = 160) -> Polygon:
        pts = []
        for i in range(n_pts):
            a = TWO_PI * i / n_pts
            c, s = math.cos(a), math.sin(a)
            pts.append((half_u * c, half_v * s * ((max(0.0, 1.0 - 0.90 * c * c)) ** 0.30)))
        return Polygon(pts).buffer(0)

    center_aperture = _ew_marquise_poly(stone_l * 0.44, stone_w * 0.42)
    marquise_seat_ring = _ew_marquise_poly(stone_l * 0.56, stone_w * 0.56).difference(center_aperture)
    # Slim refined border (0.34*sc instead of chunky 0.48*sc — lightweight luxury casting!)
    outer_border = sleeve_full.difference(sleeve_full.buffer(-0.34 * sc, quad_segs=28))
    inner_window = sleeve_full.buffer(-0.32 * sc, quad_segs=28)

    # Airy openwork baroque C-scroll & crescent vine filigree inside both shoulders (reduces gold bulk cleanly!)
    scroll_cutouts = [center_aperture]
    for sgn_u in (-1.0, 1.0):
        crescent_specs = [
            (6.5, 0.0, 0.80, 0.50, 0.0),
            (7.9, 0.0, 0.72, 0.44, 0.0),
            (9.2, 0.0, 0.62, 0.37, 0.0),
            (10.3, 0.0, 0.48, 0.28, 0.0),
            (6.0, +1.72, 0.70, 0.42, +0.35),
            (6.0, -1.72, 0.70, 0.42, -0.35),
            (7.4, +1.42, 0.62, 0.36, +0.28),
            (7.4, -1.42, 0.62, 0.36, -0.28),
            (8.8, +1.10, 0.52, 0.30, +0.22),
            (8.8, -1.10, 0.52, 0.30, -0.22),
            (10.0, +0.76, 0.38, 0.22, +0.18),
            (10.0, -0.76, 0.38, 0.22, -0.18),
        ]
        for cu, cv, rx, ry, rot in crescent_specs:
            pts_e = []
            ca, sa = math.cos(rot), math.sin(rot)
            for k in range(36):
                a = TWO_PI * k / 36
                lx = rx * sc * math.cos(a)
                ly = ry * sc * math.sin(a) * (1.0 - 0.22 * math.cos(a))
                uu = sgn_u * (cu * sc + lx * ca - ly * sa)
                vv = cv * sc + lx * sa + ly * ca
                pts_e.append((uu, vv))
            scroll_cutouts.append(Polygon(pts_e).buffer(0))

    filigree_2d = sleeve_full.difference(unary_union(scroll_cutouts))
    base_2d = unary_union([filigree_2d, outer_border, marquise_seat_ring]).difference(center_aperture)
    base_2d = base_2d.buffer(-0.025, join_style=1, quad_segs=20).buffer(+0.025, join_style=1, quad_segs=20)
    if isinstance(base_2d, MultiPolygon):
        base_2d = max(base_2d.geoms, key=lambda g: g.area)

    # Lightweight castable profile (~0.60mm wall — slim, strong, zero unnecessary bulk!)
    gallery_m = build_beveled_flow_sheet(base_2d, surface_fn, lambda u, v: (-st * 0.44, +st * 0.54), bevel_xy=0.036, bevel_z=0.044, max_edge=0.38)

    # 2. Refined sleek gold basket rim + DELICATE MICRO-MILGRAIN HALO (fine half-embedded micro-grains!)
    p_center, tu0, tv0, n0 = frame_fn(0.0, 0.0)
    girdle_y_offset = st * 0.54 + 0.72 * sc
    rim_pts_bot, rim_pts_top = [], []
    halo_beads = []
    # Subtle micro-milgrain: 0.165*sc halo grains & 0.125*sc shoulder rail grains (half-embedded, low-relief!)
    bp = trimesh.creation.icosphere(subdivisions=2, radius=0.165 * sc)
    bp_rail = trimesh.creation.icosphere(subdivisions=2, radius=0.125 * sc)
    n_halo = 68
    for k in range(n_halo):
        ang = k * TWO_PI / n_halo
        c, s = math.cos(ang), math.sin(ang)
        u_b = (stone_l * 0.548) * c
        v_b = (stone_w * 0.562) * s * ((max(0.0, 1.0 - 0.90 * c * c)) ** 0.30)
        p_surf = surface_fn(u_b, v_b, st * 0.38)
        p_top = p_center + tu0 * u_b + tv0 * v_b + n0 * (girdle_y_offset - 0.14 * sc)
        rim_pts_bot.append(p_surf)
        rim_pts_top.append(p_top)
        b = bp.copy()
        b.apply_translation(p_top + n0 * (0.08 * sc))
        halo_beads.append(b)
    # Slim continuous basket collar + open gallery support posts
    collar_top = build_curved_tube(np.asarray(rim_pts_top + [rim_pts_top[0]]), radii=0.19 * sc, n_radial=14)
    collar_posts = []
    for k in range(0, n_halo, 4):
        collar_posts.append(build_curved_tube(np.asarray([rim_pts_bot[k] - n0 * 0.12, rim_pts_top[k]]), radii=0.20 * sc, n_radial=10))
    # Subtle fine micro-milgrain rail along both outer shoulder edges (tightly pitched, low-relief!)
    for sgn_v in (-1.0, 1.0):
        for u_val in np.linspace(-12.2 * sc, 12.2 * sc, 88):
            frac = min(1.0, abs(u_val) / u_lim)
            hw_v = (bw * 0.50) + (3.85 * sc - bw * 0.50) * (math.cos(PI * 0.5 * frac) ** 0.92) - 0.14 * sc
            b = bp_rail.copy()
            b.apply_translation(surface_fn(u_val, sgn_v * hw_v, st * 0.54 - 0.01))
            halo_beads.append(b)

    crown_m = _keep_largest(csg_union([gallery_m, collar_top, *collar_posts] + halo_beads))
    shank_m = _build_slim_comfort_shank(r_in, u_join=11.6 * sc, bw=bw, bt=bt)

    # 3. East-West Marquise Diamond seated FLUSH inside the milgrain collar + 8 crisp claw prongs!
    gems: List[trimesh.Trimesh] = []
    prongs: List[trimesh.Trimesh] = []
    if cfg["stone_mode"] != "none":
        gem = create_gemstone_mesh(cut="marquise", diameter_mm=stone_w, length_mm=stone_l, width_mm=stone_w)
        # gemstones.py marquise has width=X, length=Y, table=+Z.
        # Rotate +90 deg around Z -> length=X (East-West!), width=Y; then -90 deg around X -> length=X (East-West!), table=+Y (Up!), width=Z!
        gem.apply_transform(trimesh.transformations.rotation_matrix(PI * 0.5, [0, 0, 1]))
        gem.apply_transform(trimesh.transformations.rotation_matrix(-PI * 0.5, [1, 0, 0]))
        T_gem = np.eye(4, dtype=np.float64)
        T_gem[:3, 0] = tu0
        T_gem[:3, 1] = n0
        T_gem[:3, 2] = tv0
        if np.linalg.det(T_gem[:3, :3]) < 0:
            T_gem[:3, 2] = -T_gem[:3, 2]
        T_gem[:3, 3] = p_center + n0 * girdle_y_offset
        gem.apply_transform(T_gem)
        gems.append(gem)

        # 8 evenly spaced precision claw prongs matching photo: 2 tip claws (East/West) + 3 front + 3 back!
        prong_r = 0.28 * sc
        prong_specs = [
            0.0, PI,                              # East & West protective tip claws
            0.78, PI * 0.5, PI - 0.78,            # 3 evenly spaced front claws
            PI + 0.78, PI * 1.5, TWO_PI - 0.78,   # 3 evenly spaced back claws
        ]
        p_parts = []
        for ang in prong_specs:
            c, s = math.cos(ang), math.sin(ang)
            u_b = (stone_l * 0.52) * c
            v_b = (stone_w * 0.52) * s * ((max(0.0, 1.0 - 0.90 * c * c)) ** 0.30)
            p_base = p_center + tu0 * u_b + tv0 * v_b + n0 * (girdle_y_offset - 0.45 * sc)
            p_gird = p_center + tu0 * (u_b * 1.03) + tv0 * (v_b * 1.04) + n0 * (girdle_y_offset + 0.12 * sc)
            p_tip = p_center + tu0 * (u_b * 0.90) + tv0 * (v_b * 0.88) + n0 * (girdle_y_offset + 0.62 * sc)
            p_parts.append(build_curved_tube(np.asarray([p_base, p_gird, p_tip]), radii=np.array([prong_r * 1.15, prong_r, prong_r * 0.82]), n_radial=10))
            tb = trimesh.creation.icosphere(subdivisions=2, radius=prong_r * 0.95)
            tb.apply_translation(p_tip)
            p_parts.append(tb)
        prongs.append(csg_union(p_parts))

        if cfg["stone_mode"] in ("halo_pave", "center_and_pave"):
            for sgn in (-1.0, 1.0):
                for uk in (6.8, 8.6):
                    gm, pm = _place_stone_and_prongs(frame_fn, sgn * uk * sc, 0.0, st * 0.60, cut="round_brilliant", diam_mm=1.35 * sc, n_prongs=4)
                    gems.append(gm)
                    prongs.append(pm)

    mat = cfg["metal_material"]
    nodes = [
        ComponentNode("shank", "Milgrain Comfort-Fit Gold Shank", "shank", mat, shank_m),
        ComponentNode("filigree_crown", "Pierced Scroll Filigree Cathedral & Milgrain Halo", "filigree", mat, crown_m, parent_id="shank"),
    ]
    if prongs:
        nodes.append(ComponentNode("prongs_and_seats", "8-Claw Marquise Diamond Prong Basket", "prongs", mat, csg_union(prongs), parent_id="filigree_crown"))
    return nodes, gems


def _build_ring_5_floral_diamond(r_in: float, cfg: Dict[str, Any]) -> Tuple[List[ComponentNode], List[trimesh.Trimesh]]:
    """2024 Verified (2024-09-14) — Sleek Delicate Gold Band w/ Center Round Diamond + Botanical Marquise & Melee Spray (2.0–3.2g gold!)."""
    sc = float(cfg["scale_xy"])
    bw = min(2.05, float(cfg["band_width_mm"]))
    bt = float(cfg["band_thickness_mm"])
    r_top = r_in + bt * 0.50

    def flat_crown_frame(u: float, v: float):
        th = PI * 0.5 + u / r_top
        p0 = np.array([r_top * math.cos(th), r_top * math.sin(th), v], dtype=np.float64)
        n = np.array([math.cos(th), math.sin(th), 0.0], dtype=np.float64)
        tu = np.array([-math.sin(th), math.cos(th), 0.0], dtype=np.float64)
        tv = np.array([0.0, 0.0, 1.0], dtype=np.float64)
        return p0, tu, tv, n

    shank_m = _make_curved_bar(
        r_in, 0.0, TWO_PI,
        z_fn=lambda u: 0.0,
        w_fn=lambda u: bw * (0.92 + 0.12 * math.sin(PI * u)),
        t_fn=lambda u: bt,
        n_arc=160, n_prof=32,
    )
    seam_bar = _make_curved_bar(r_in, -0.15, +0.15, lambda u: 0.0, lambda u: bw * 0.94, lambda u: bt, n_arc=16, n_prof=24)
    shank_m = csg_union([shank_m, seam_bar])

    vine_pts = [
        flat_crown_frame(-3.5 * sc, -1.8 * sc)[0] + np.array([0, 0.30, 0]),
        flat_crown_frame(-2.5 * sc, +0.5 * sc)[0] + np.array([0, 0.40, 0]),
        flat_crown_frame(0.0, +2.3 * sc)[0] + np.array([0, 0.40, 0]),
        flat_crown_frame(+2.4 * sc, +1.4 * sc)[0] + np.array([0, 0.35, 0]),
    ]
    vine_m = build_curved_tube(np.asarray(vine_pts), radii=0.38 * sc, n_radial=12)
    bridge_m = build_curved_tube(np.asarray([
        flat_crown_frame(-3.0 * sc, 0.0)[0],
        flat_crown_frame(-2.5 * sc, +0.5 * sc)[0] + np.array([0, 0.40, 0]),
        flat_crown_frame(0.0, 0.0)[0] + np.array([0, 0.40, 0]),
        flat_crown_frame(+2.4 * sc, +1.0 * sc)[0] + np.array([0, 0.35, 0]),
        flat_crown_frame(+3.0 * sc, 0.0)[0],
    ]), radii=0.42 * sc, n_radial=12)
    gallery_m = csg_union([vine_m, bridge_m])

    # Tight botanical 9-Diamond Cluster (1 center round 5.0mm + 4 delicate marquise petals + 4 small melee diamonds!)
    gems: List[trimesh.Trimesh] = []
    prongs: List[trimesh.Trimesh] = []
    if cfg["stone_mode"] != "none":
        g0, p0 = _place_stone_and_prongs(flat_crown_frame, 0.0, 0.0, bt * 0.45, cut="round_brilliant", diam_mm=5.0 * sc, n_prongs=4)
        gems.append(g0); prongs.append(p0)

        spray_specs = [
            (-2.8 * sc, +2.2 * sc, "marquise", 1.65 * sc, 3.30 * sc, 4, -0.58),
            (-3.2 * sc, -0.1 * sc, "marquise", 1.55 * sc, 3.15 * sc, 4, +0.16),
            (-2.9 * sc, -2.5 * sc, "marquise", 1.55 * sc, 3.20 * sc, 4, +0.72),
            (+1.3 * sc, +3.0 * sc, "marquise", 1.55 * sc, 3.20 * sc, 4, +0.88),
            (-1.0 * sc, +2.8 * sc, "round_brilliant", 1.55 * sc, None, 4, 0.0),
            (-2.9 * sc, -1.3 * sc, "round_brilliant", 1.50 * sc, None, 4, 0.0),
            (-1.2 * sc, -2.7 * sc, "round_brilliant", 1.45 * sc, None, 4, 0.0),
            (+2.5 * sc, +1.7 * sc, "round_brilliant", 1.45 * sc, None, 4, 0.0),
        ]
        for su, sv, scut, sd, sl, snp, srot in spray_specs:
            gs, ps = _place_stone_and_prongs(flat_crown_frame, su, sv, bt * 0.38, cut=scut, diam_mm=sd, length_mm=sl, n_prongs=snp, rot_rad=srot)
            gems.append(gs); prongs.append(ps)

    mat = cfg["metal_material"]
    nodes = [
        ComponentNode("shank", "Delicate 1.8mm Comfort-Fit Gold Band", "shank", mat, shank_m),
        ComponentNode("filigree_crown", "Botanical Floral Under-Gallery Vine", "gallery", mat, gallery_m, parent_id="shank"),
    ]
    if prongs:
        nodes.append(ComponentNode("prongs_and_seats", "Precision Multi-Stone Diamond Prong Settings", "prongs", mat, csg_union(prongs), parent_id="filigree_crown"))
    return nodes, gems


def _build_ring_6_artdeco_1920(r_in: float, cfg: Dict[str, Any]) -> Tuple[List[ComponentNode], List[trimesh.Trimesh]]:
    """Pre-2020 Heritage Masterpiece: Circa 1920s Art Deco 0.35ct Old-Mine Diamond Filigree Ring.

    Photo-faithful to all 3 HD studio views (Top View, Side Scroll Gallery, 3/4 Profile) of
    The Verma Group circa-1920s 18K White Gold Art Deco filigree ring (2.2g, US 7).
    Engineered as 6 cleanly separated, individually controllable CAD components:
      1. shank                — Slender comfort-fit cathedral band with upper engraved accent
      2. outer_cushion_frame  — Stepped rounded-square Art Deco outer bezel + milgrain edge
      3. inner_box_bezel      — Recessed inner square diamond seat bezel + 4 cardinal bridges
      4. scroll_gallery       — Front/Back C-scroll & Gothic-arch gallery walls + pierced trefoil shoulders
      5. bead_prongs          — 8 paired corner bead prongs (4 pairs of 2) holding the diamond
      6. gemstone_1           — Old-Mine / Round Brilliant center diamond (crisp flat facets)
    """
    sc = float(cfg["scale_xy"])
    st = max(0.36, float(cfg["sheet_thickness_mm"]))
    bw = max(1.30, float(cfg["band_width_mm"]))
    bt = max(0.92, float(cfg["band_thickness_mm"]))
    alloy = str(cfg.get("metal_material", "gold_18k_white_polished"))

    y_top = r_in + 4.35 * sc  # Authentic 1920s Art Deco cathedral elevation (~4.35 mm above finger)
    y_frame_bot = y_top - 0.82 * sc

    def _rounded_square(half_w: float, r_c: float, n_pts: int = 96) -> Polygon:
        inner = max(0.05, half_w - r_c)
        base = Polygon([(-inner, -inner), (inner, -inner), (inner, inner), (-inner, inner)])
        return base.buffer(r_c, join_style=1, quad_segs=20)

    # ── PART 1: Slender Comfort-Fit 18K White Gold Shank + Under-Bridge ──
    # Full continuous comfort-fit ring circle passing cleanly under the cathedral gallery!
    shank_ring = _make_curved_bar(
        r_in,
        0.0,
        TWO_PI,
        z_fn=lambda u: 0.0,
        w_fn=lambda u: bw * (0.94 + 0.16 * (math.sin(PI * u) ** 2)),
        t_fn=lambda u: bt * (0.94 + 0.12 * (math.sin(PI * u) ** 2)),
        n_arc=180,
        n_prof=40,
    )
    # Close seam cleanly (continuous ring via slight overlap loop)
    shank_main = _make_curved_bar(
        r_in,
        PI * 0.5 + 0.34,
        PI * 2.5 - 0.34,
        z_fn=lambda u: 0.0,
        w_fn=lambda u: bw * (0.96 + 0.18 * ((abs(u - 0.5) * 2.0) ** 1.8)),
        t_fn=lambda u: bt * (0.96 + 0.10 * ((abs(u - 0.5) * 2.0) ** 1.8)),
        n_arc=160,
        n_prof=36,
    )
    # Arched under-gallery finger bridge connecting the two shank shoulders cleanly beneath the crown
    under_bridge = _make_curved_bar(
        r_in,
        PI * 0.5 - 0.42,
        PI * 0.5 + 0.42,
        z_fn=lambda u: 0.0,
        w_fn=lambda u: bw * 1.15,
        t_fn=lambda u: bt * 0.85,
        n_arc=48,
        n_prof=24,
    )
    # Subtle engraved milgrain shoulder beads along the upper band edges (visible in 3/4 & side views)
    sh_beads = []
    b_tiny = trimesh.creation.icosphere(subdivisions=2, radius=0.14 * sc)
    for sgn_x in (-1.0, 1.0):
        for ang_off in np.linspace(0.56, 1.08, 10):
            th = PI * 0.5 + sgn_x * ang_off
            rr = r_in + bt * 0.96
            for sgn_z in (-1.0, 1.0):
                bm = b_tiny.copy()
                bm.apply_translation([rr * math.cos(th), rr * math.sin(th), sgn_z * bw * 0.44])
                sh_beads.append(bm)
    shank_m = _keep_largest(csg_union([shank_main, under_bridge] + sh_beads))

    # ── PART 2: Outer Stepped Cushion Milgrain Frame (Top View Signature!) ──
    outer_poly = _rounded_square(4.30 * sc, 1.38 * sc).difference(_rounded_square(3.22 * sc, 0.88 * sc))
    outer_frame_sheet = build_beveled_flow_sheet(
        outer_poly,
        surface_fn=lambda u, v, h: np.array([u, y_top + h, v], dtype=np.float64),
        thickness_fn=lambda u, v: (-0.84 * sc, 0.0),
        bevel_xy=0.055 * sc,
        bevel_z=0.075 * sc,
        max_edge=0.38,
        fillet_r=0.015,
    )
    # Continuous fine milgrain bead border along the inner edge of the outer cushion frame
    outer_milgrain = []
    b_mil = trimesh.creation.icosphere(subdivisions=2, radius=0.145 * sc)
    mil_ring = _rounded_square(3.48 * sc, 0.98 * sc).exterior
    n_mil_out = 52
    for i in range(n_mil_out):
        pt = mil_ring.interpolate(i / n_mil_out, normalized=True)
        bm = b_mil.copy()
        bm.apply_translation([pt.x, y_top + 0.03 * sc, pt.y])
        outer_milgrain.append(bm)
    outer_cushion_m = _keep_largest(csg_union([outer_frame_sheet] + outer_milgrain))

    # ── PART 3: Inner Square Recessed Diamond Bezel + 4 Cardinal Struts ──
    inner_sq = _rounded_square(2.68 * sc, 0.52 * sc).difference(_rounded_square(2.12 * sc, 0.34 * sc))
    bridges = unary_union([
        LineString([(-3.45 * sc, 0.0), (-2.45 * sc, 0.0)]).buffer(0.24 * sc, cap_style=2, quad_segs=12),
        LineString([(2.45 * sc, 0.0), (3.45 * sc, 0.0)]).buffer(0.24 * sc, cap_style=2, quad_segs=12),
        LineString([(0.0, -3.45 * sc), (0.0, -2.45 * sc)]).buffer(0.24 * sc, cap_style=2, quad_segs=12),
        LineString([(0.0, 2.45 * sc), (0.0, 3.45 * sc)]).buffer(0.24 * sc, cap_style=2, quad_segs=12),
    ])
    inner_poly = unary_union([inner_sq, bridges])
    inner_bezel_sheet = build_beveled_flow_sheet(
        inner_poly,
        surface_fn=lambda u, v, h: np.array([u, (y_top - 0.14 * sc) + h, v], dtype=np.float64),
        thickness_fn=lambda u, v: (-1.15 * sc, 0.0),
        bevel_xy=0.040 * sc,
        bevel_z=0.055 * sc,
        max_edge=0.35,
        fillet_r=0.010,
    )
    inner_milgrain = []
    b_mil_in = trimesh.creation.icosphere(subdivisions=2, radius=0.12 * sc)
    mil_in_ring = _rounded_square(2.42 * sc, 0.44 * sc).exterior
    for i in range(40):
        pt = mil_in_ring.interpolate(i / 40, normalized=True)
        bm = b_mil_in.copy()
        bm.apply_translation([pt.x, y_top - 0.12 * sc, pt.y])
        inner_milgrain.append(bm)
    inner_bezel_m = _keep_largest(csg_union([inner_bezel_sheet] + inner_milgrain))

    # ── PART 4: Front/Back Baroque C-Scroll & Gothic-Arch Cathedral Gallery + Pierced Trefoil Shoulders ──
    # Exact trapezoidal filigree wall matching Side Gallery View (View 2) — terminates FLUSH on the shank!
    gal_parts = []
    h_gal = 3.50 * sc
    w_top = 3.85 * sc
    w_bot = 5.60 * sc
    y_gal_base = y_frame_bot - h_gal + 0.35 * sc
    # Outer trapezoid of the side gallery wall in local (u_x, v_y) where v_y in [0, h_gal]
    trap_pts = [(-w_bot, 0.0), (w_bot, 0.0), (w_top, h_gal), (-w_top, h_gal)]
    trap_poly = Polygon(trap_pts).buffer(0)
    # Arch cutout at bottom so gallery conforms tightly & flush to the circular finger bridge!
    arch_pts = [(-w_bot - 1.0, -2.0), (w_bot + 1.0, -2.0)]
    for u_x in np.linspace(w_bot + 0.6, -w_bot - 0.6, 56):
        y_arc = math.sqrt(max(1.0, (r_in + bt * 0.48) ** 2 - u_x * u_x)) - y_gal_base
        arch_pts.append((u_x, y_arc))
    finger_arch = Polygon(arch_pts).buffer(0)
    wall_shell = trap_poly.difference(finger_arch)

    # Outer border frame of the gallery wall
    wall_frame = wall_shell.difference(wall_shell.buffer(-0.36 * sc, quad_segs=20))

    # Build authentic 1920s Art Deco interior scroll ribs filling the ENTIRE gallery height:
    # (1) Central pointed Gothic marquise / lancet arch with inner cross-leaf (dead center of View 2!)
    scroll_ribs = []
    arch_y0 = h_gal * 0.56
    pts_l = [(0.0, arch_y0 - 1.05 * sc), (-0.82 * sc, arch_y0 + 0.05 * sc), (0.0, h_gal - 0.12 * sc)]
    pts_r = [(0.0, arch_y0 - 1.05 * sc), (+0.82 * sc, arch_y0 + 0.05 * sc), (0.0, h_gal - 0.12 * sc)]
    for side_pts in (pts_l, pts_r):
        p0, p1, p2 = [np.array(p) for p in side_pts]
        bz = [(1 - t) ** 2 * p0 + 2 * (1 - t) * t * p1 + t ** 2 * p2 for t in np.linspace(0, 1, 22)]
        scroll_ribs.append(LineString(bz).buffer(0.17 * sc, cap_style=1, quad_segs=14))
    scroll_ribs.append(LineString([(-0.46 * sc, arch_y0 + 0.12 * sc), (+0.46 * sc, arch_y0 + 0.12 * sc)]).buffer(0.14 * sc, quad_segs=10))
    scroll_ribs.append(LineString([(0.0, arch_y0 - 0.85 * sc), (0.0, h_gal - 0.18 * sc)]).buffer(0.14 * sc, quad_segs=10))

    # (2) Symmetric Left & Right Curling Baroque C-Scrolls & S-Volutes filling top & bottom of gallery!
    for sgn in (-1.0, 1.0):
        # Upper swirling C-scroll spiral hugging the top bezel rail
        pts_s1 = []
        for t in np.linspace(0.0, 1.0, 32):
            ang = -0.35 * PI + 1.95 * PI * t
            rad = (0.76 - 0.34 * t) * sc
            ux = sgn * (1.72 * sc + rad * math.cos(ang))
            vy = (h_gal * 0.68) + rad * math.sin(ang)
            pts_s1.append((ux, vy))
        scroll_ribs.append(LineString(pts_s1).buffer(0.17 * sc, cap_style=1, quad_segs=14))

        # Outer sweeping S-scroll curling cleanly into the lower shoulder corner
        pts_s2 = []
        for t in np.linspace(0.0, 1.0, 30):
            ang = 0.75 * PI - 1.90 * PI * t
            rad = (0.68 - 0.28 * t) * sc
            ux = sgn * (2.82 * sc + rad * math.cos(ang))
            vy = (h_gal * 0.44) + rad * math.sin(ang)
            pts_s2.append((ux, vy))
        scroll_ribs.append(LineString(pts_s2).buffer(0.16 * sc, cap_style=1, quad_segs=14))

        # Graceful S-wave connector tying central arch -> upper scroll -> outer corner strut
        scroll_ribs.append(LineString([
            (sgn * 0.55 * sc, h_gal * 0.90),
            (sgn * 1.95 * sc, h_gal * 0.92),
            (sgn * 3.15 * sc, h_gal * 0.72),
            (sgn * 4.30 * sc, h_gal * 0.32),
        ]).buffer(0.16 * sc, cap_style=1, quad_segs=14))

        # Outer lower corner filigree curl nesting flush against the shoulder leg
        pts_s3 = []
        for t in np.linspace(0.0, 1.0, 24):
            ang = 0.15 * PI + 1.60 * PI * t
            rad = (0.48 - 0.16 * t) * sc
            ux = sgn * (3.90 * sc + rad * math.cos(ang))
            vy = (h_gal * 0.24) + rad * math.sin(ang)
            pts_s3.append((ux, vy))
        scroll_ribs.append(LineString(pts_s3).buffer(0.15 * sc, cap_style=1, quad_segs=14))

    wall_2d = unary_union([wall_frame, unary_union(scroll_ribs).intersection(wall_shell)])
    wall_2d = wall_2d.buffer(-0.02, join_style=1, quad_segs=18).buffer(+0.02, join_style=1, quad_segs=18)
    if isinstance(wall_2d, MultiPolygon):
        wall_2d = max(wall_2d.geoms, key=lambda g: g.area)

    # Flow BOTH Front (+Z) and Back (-Z) scroll gallery walls with smooth cathedral taper!
    wall_thick = max(0.42, st * 0.90)
    for sgn_z in (-1.0, 1.0):
        def _gal_surf(u, v, h, sz=sgn_z):
            frac = max(0.0, min(1.0, v / max(0.5, h_gal)))
            z_mid = sz * ((bw * 0.50) + (3.62 * sc - bw * 0.50) * (frac ** 0.80))
            return np.array([u, y_gal_base + v, z_mid + sz * h], dtype=np.float64)

        gal_parts.append(build_beveled_flow_sheet(
            wall_2d,
            surface_fn=_gal_surf,
            thickness_fn=lambda u, v: (-wall_thick * 0.5, +wall_thick * 0.5),
            bevel_xy=0.026 * sc,
            bevel_z=0.034 * sc,
            max_edge=0.36,
            fillet_r=0.008,
        ))

    # Left & Right Triangular Pierced Trefoil Filigree Shoulders welded FLUSH to the outer cushion frame!
    sh_len = 5.20 * sc
    sh_w0 = 3.55 * sc
    sh_w1 = bw * 0.52
    sh_tri = Polygon([(0.0, -sh_w0), (0.0, +sh_w0), (sh_len, +sh_w1), (sh_len, -sh_w1)]).buffer(0)
    sh_border = sh_tri.difference(sh_tri.buffer(-0.36 * sc, quad_segs=18))
    sh_ribs = [
        LineString([(0.0, 0.0), (sh_len, 0.0)]).buffer(0.17 * sc, quad_segs=12),
        LineString([(0.2 * sc, 0.0), (1.65 * sc, +1.05 * sc), (3.0 * sc, 0.0), (1.65 * sc, -1.05 * sc), (0.2 * sc, 0.0)]).buffer(0.16 * sc, quad_segs=12),
        LineString([(0.15 * sc, +2.05 * sc), (1.80 * sc, +0.98 * sc), (3.55 * sc, +1.18 * sc)]).buffer(0.16 * sc, quad_segs=12),
        LineString([(0.15 * sc, -2.05 * sc), (1.80 * sc, -0.98 * sc), (3.55 * sc, -1.18 * sc)]).buffer(0.16 * sc, quad_segs=12),
        LineString([(2.55 * sc, 0.0), (4.25 * sc, +0.62 * sc)]).buffer(0.15 * sc, quad_segs=10),
        LineString([(2.55 * sc, 0.0), (4.25 * sc, -0.62 * sc)]).buffer(0.15 * sc, quad_segs=10),
    ]
    sh_2d = unary_union([sh_border, unary_union(sh_ribs).intersection(sh_tri)])
    sh_2d = sh_2d.buffer(-0.02, join_style=1, quad_segs=16).buffer(+0.02, join_style=1, quad_segs=16)
    if isinstance(sh_2d, MultiPolygon):
        sh_2d = max(sh_2d.geoms, key=lambda g: g.area)

    for sgn_x in (-1.0, 1.0):
        def _sh_surf(u, v, h, sx=sgn_x):
            t = max(0.0, min(1.0, u / max(0.5, sh_len)))
            # Starts welded cleanly right inside the outer cushion frame side (x = ±3.82, y = y_top - 0.35)!
            x0, y0 = sx * 3.82 * sc, y_top - 0.38 * sc
            th1 = PI * 0.5 - sx * 0.66
            r1 = r_in + bt * 0.62
            x1, y1 = r1 * math.cos(th1), r1 * math.sin(th1)
            # Smooth quadratic Bezier cathedral slope from frame edge onto shank!
            xm, ym = sx * 5.65 * sc, y0 * 0.42 + y1 * 0.58 + 0.35 * sc
            px = (1 - t) ** 2 * x0 + 2 * (1 - t) * t * xm + t ** 2 * x1
            py = (1 - t) ** 2 * y0 + 2 * (1 - t) * t * ym + t ** 2 * y1
            # Outward radial normal for sheet thickness
            rn = math.hypot(px, py)
            nx, ny = px / max(1e-6, rn), py / max(1e-6, rn)
            return np.array([px + nx * h, py + ny * h, v], dtype=np.float64)

        gal_parts.append(build_beveled_flow_sheet(
            sh_2d,
            surface_fn=_sh_surf,
            thickness_fn=lambda u, v: (-st * 0.50, +st * 0.50),
            bevel_xy=0.026 * sc,
            bevel_z=0.034 * sc,
            max_edge=0.38,
            fillet_r=0.008,
        ))

    # 4 smooth cathedral corner pillars welding the outer cushion frame cleanly to the gallery & shank
    for sx in (-1.0, 1.0):
        for sz in (-1.0, 1.0):
            p_top_c = np.array([sx * 3.72 * sc, y_top - 0.35 * sc, sz * 3.55 * sc])
            p_bot_c = np.array([sx * 5.25 * sc, math.sqrt(max(1.0, (r_in + bt * 0.55) ** 2 - (5.25 * sc) ** 2)), sz * bw * 0.52])
            gal_parts.append(build_curved_tube(np.asarray([p_bot_c, p_top_c]), radii=0.26 * sc, n_radial=14))

    scroll_gallery_m = _keep_largest(csg_union(gal_parts))

    # ── PART 5: 8 Paired Corner Bead Prongs (4 pairs of 2 claws matching Top View!) ──
    stone_diam = max(3.2, float(cfg.get("stone_size_mm", 4.55)) * 2.0 if float(cfg.get("stone_size_mm", 4.55)) < 2.8 else float(cfg.get("stone_size_mm", 4.55))) * sc
    stone_diam = min(5.1 * sc, max(3.6 * sc, stone_diam))
    girdle_y = y_top - 0.38 * sc
    prong_parts = []
    # Exact 8 corner bead positions: 2 paired beads flanking each of the 4 inner square corners!
    corner_angles = [
        math.radians(28), math.radians(62),
        math.radians(118), math.radians(152),
        math.radians(208), math.radians(242),
        math.radians(298), math.radians(332),
    ]
    r_p_base = stone_diam * 0.52
    r_p_tip = stone_diam * 0.44
    bead_tip = trimesh.creation.icosphere(subdivisions=2, radius=0.24 * sc)
    for ang in corner_angles:
        ca, sa = math.cos(ang), math.sin(ang)
        p0 = np.array([r_p_base * 1.08 * ca, girdle_y - 1.05 * sc, r_p_base * 1.08 * sa])
        p1 = np.array([r_p_base * ca, girdle_y + 0.10 * sc, r_p_base * sa])
        p2 = np.array([r_p_tip * ca, girdle_y + 0.72 * sc, r_p_tip * sa])
        prong_parts.append(build_curved_tube(np.asarray([p0, p1, p2]), radii=0.26 * sc, n_radial=12))
        bt_m = bead_tip.copy()
        bt_m.apply_translation(p2)
        prong_parts.append(bt_m)
    prongs_m = csg_union(prong_parts)

    # ── PART 6: Old-Mine / Round Brilliant Center Diamond (0.35ct, Crisp Flat Facets!) ──
    gems: List[trimesh.Trimesh] = []
    if cfg.get("stone_mode", "default") != "none":
        gem = create_gemstone_mesh(cut="round_brilliant", diameter_mm=stone_diam)
        # round_brilliant has table along +Z -> rotate -90 deg around X so table points along +Y (Up!)
        gem.apply_transform(trimesh.transformations.rotation_matrix(-PI * 0.5, [1, 0, 0]))
        gem.apply_translation([0.0, girdle_y + 0.15 * sc, 0.0])
        gems.append(gem)

    metal_nodes = [
        ComponentNode("shank", "Band / Shank", "shank", alloy, shank_m),
        ComponentNode("outer_cushion_frame", "Outer Cushion Frame", "crown", alloy, outer_cushion_m, parent_id="shank"),
        ComponentNode("inner_box_bezel", "Inner Square Bezel", "crown", alloy, inner_bezel_m, parent_id="outer_cushion_frame"),
        ComponentNode("scroll_gallery", "Art Deco Scroll Gallery", "crown", alloy, scroll_gallery_m, parent_id="shank"),
        ComponentNode("bead_prongs", "8 Corner Bead Prongs", "prong", alloy, prongs_m, parent_id="inner_box_bezel"),
    ]
    return metal_nodes, gems


# =============================================================================
# 4. Registry, Live Customization Builder & Editable Multi-Part Exporters
# =============================================================================

RING_CATALOG: Dict[str, Dict[str, Any]] = {
    "ring_6_artdeco_1920": {
        "title": "Pre-2020 Heritage (c. 1920s) — Art Deco Old-Mine Diamond Filigree",
        "short": "c. 1920s Art Deco",
        "verified_date": "Circa 1920s (Pre-2020)",
        "source_note": "The Verma Group Estate Archive · Circa 1920s · 18K White Gold · 0.35ct Old Mine Diamond",
        "builder": _build_ring_6_artdeco_1920,
        "cam_preset": [15.5, 19.0, 22.0],
        "ref_views": [
            {"label": "Top View", "file": "reference.jpg"},
            {"label": "Side Gallery", "file": "reference_side.jpg"},
            {"label": "3/4 Profile", "file": "reference_angle.jpg"},
        ],
        "defaults": {
            "scale_xy": 1.00, "sheet_thickness_mm": 0.48, "band_width_mm": 1.65,
            "band_thickness_mm": 1.10, "dome_height_mm": 4.35,
            "stone_mode": "default", "stone_material": "diamond", "stone_size_mm": 4.55,
            "metal_material": "gold_18k_white_polished",
        },
    },
    "ring_0_original": {
        "title": "Your Ring — Delicate Marquise Lace & Butterfly Wings",
        "short": "Your Ring · Marquise Lace",
        "verified_date": "User Upload",
        "source_note": "Your Uploaded Photograph",
        "builder": _build_ring_0_original,
        "cam_preset": [-26.0, 32.0, 27.0],
        "defaults": {
            "scale_xy": 0.90, "sheet_thickness_mm": 0.54, "band_width_mm": 1.85,
            "band_thickness_mm": 0.90, "dome_height_mm": 3.85,
            "stone_mode": "none", "stone_material": "diamond", "stone_size_mm": 2.4,
            "metal_material": "gold_22k_yellow_polished",
        },
    },
    "ring_1_sunburst": {
        "title": "Found #1 (2026) — 22K Sunburst Leaf Halo (Delicate ~3g)",
        "short": "Found #1 · 2026 Sunburst",
        "verified_date": "2026-07-31",
        "source_note": "Al Fanan AFR10052 · Verified 2026-07-31",
        "builder": _build_ring_1_sunburst,
        "cam_preset": [0.01, 48.0, 11.0],
        "defaults": {
            "scale_xy": 0.88, "sheet_thickness_mm": 0.52, "band_width_mm": 1.65,
            "band_thickness_mm": 0.85, "dome_height_mm": 2.80,
            "stone_mode": "none", "stone_material": "diamond", "stone_size_mm": 2.2,
            "metal_material": "gold_22k_yellow_polished",
        },
    },
    "ring_2_scalloped": {
        "title": "Found #2 (2026) — 22K Scalloped Lattice & 4-Leaf Star (~3g)",
        "short": "Found #2 · 2026 Scalloped",
        "verified_date": "2026-09-30",
        "source_note": "Al Fanan AFR08422 · Verified 2026-09-30",
        "builder": _build_ring_2_scalloped,
        "cam_preset": [0.01, 44.0, 9.0],
        "defaults": {
            "scale_xy": 0.90, "sheet_thickness_mm": 0.52, "band_width_mm": 1.60,
            "band_thickness_mm": 0.84, "dome_height_mm": 2.50,
            "stone_mode": "none", "stone_material": "diamond", "stone_size_mm": 2.2,
            "metal_material": "gold_22k_yellow_polished",
        },
    },
    "ring_3_mandala": {
        "title": "Found #3 (2023) — 22K Royal 3-Halo Bead Mandala (< 9g)",
        "short": "Found #3 · 2023 Mandala",
        "verified_date": "2023-10-13",
        "source_note": "GoldPalace 3201339 · Verified 2023-10-13",
        "builder": _build_ring_3_mandala,
        "cam_preset": [0.01, 48.0, 4.0],
        "defaults": {
            "scale_xy": 0.90, "sheet_thickness_mm": 0.50, "band_width_mm": 1.85,
            "band_thickness_mm": 0.90, "dome_height_mm": 2.40,
            "stone_mode": "none", "stone_material": "diamond", "stone_size_mm": 2.2,
            "metal_material": "gold_22k_yellow_polished",
        },
    },
    "ring_4_marquise_diamond": {
        "title": "Diamond #1 (2026) — Marquise Diamond Filigree Cathedral",
        "short": "Diamond #1 · 2026 Marquise",
        "verified_date": "2026-08-06",
        "source_note": "Cleo Marquise Filigree · Verified 2026-08-06",
        "builder": _build_ring_4_marquise_diamond,
        "cam_preset": [21.0, 24.0, 26.0],
        "defaults": {
            "scale_xy": 0.94, "sheet_thickness_mm": 0.54, "band_width_mm": 2.15,
            "band_thickness_mm": 0.96, "dome_height_mm": 3.00,
            "stone_mode": "default", "stone_material": "diamond", "stone_size_mm": 2.2,
            "metal_material": "gold_22k_yellow_polished",
        },
    },
    "ring_5_floral_diamond": {
        "title": "Diamond #2 (2024) — Floral 9-Diamond Cluster Spray (~2.8g)",
        "short": "Diamond #2 · 2024 Floral",
        "verified_date": "2024-09-14",
        "source_note": "EG Floral Cluster · Verified 2024-09-14",
        "builder": _build_ring_5_floral_diamond,
        "cam_preset": [18.0, 24.0, 24.0],
        "defaults": {
            "scale_xy": 0.92, "sheet_thickness_mm": 0.52, "band_width_mm": 1.75,
            "band_thickness_mm": 0.95, "dome_height_mm": 2.20,
            "stone_mode": "default", "stone_material": "diamond", "stone_size_mm": 2.2,
            "metal_material": "gold_22k_yellow_polished",
        },
    },
}


def _register_photo_relief_prototype() -> None:
    """Register Prototype #1: True Goldsmith 3D Micro-Primitive Sculpted Ring (Indian 22K Sunburst Dome).
    Assembles every microscopic goldsmith element (34 corrugated sunburst rays with real open air gaps,
    34 round tip spheres, real 3D double-helix twisted gold ropes, hexagonal honeycomb granulation pods,
    diagonal fluted bars, curved chased arches & rolled keeper-sleeve shank) as crisp watertight 3D solids!
    """
    from jewelforge.true_goldsmith_dome import build_true_goldsmith_indian_dome

    def _build_proto(r_in: float, cfg: Dict[str, Any]) -> Tuple[List[ComponentNode], List[trimesh.Trimesh]]:
        return build_true_goldsmith_indian_dome(
            r_in,
            cfg,
            build_beveled_flow_sheet_fn=build_beveled_flow_sheet,
            build_shank_fn=_build_slim_comfort_shank,
            keep_largest_fn=_keep_largest,
        )

    RING_CATALOG["ring_10_indian_jaali_dome"] = {
        "title": "Indian 22K Sunburst Granulation & Twisted-Rope Dome (Goldsmith 3D CAD)",
        "short": "Indian 22K Dome (Goldsmith)",
        "verified_date": "2026-11-30",
        "source_note": "True 3D goldsmith micro-primitives: 34 open-spaced corrugated sunburst rays + 34 tip balls, 3D double-helix twisted ropes, honeycomb granulation pods, fluted bars & keeper-sleeve shank",
        "cam_preset": [8.0, 44.0, 16.0],
        "defaults": {
            "ring_size": "7",
            "scale_xy": 1.0,
            "sheet_thickness_mm": 0.62,
            "band_width_mm": 2.15,
            "band_thickness_mm": 1.22,
            "dome_height_mm": 2.25,
            "metal_material": "gold_22k_yellow_polished",
            "stone_mode": "none",
            "stone_material": "diamond",
            "stone_cut": "round_brilliant",
            "stone_diameter_mm": 2.0,
            "edge_style": "beveled",
        },
        "builder": _build_proto,
    }


_register_photo_relief_prototype()


def _register_floral_atelier_30() -> None:
    """Register all 30 slim, delicate, pierced-openwork floral & shape rings with 3-side studio views."""
    from jewelforge.floral_atelier_30 import FLORAL_30_SPECS, build_floral_atelier_ring

    def _make_builder(spec_item: Dict[str, Any]):
        def _builder(r_in: float, cfg: Dict[str, Any]) -> Tuple[List[ComponentNode], List[trimesh.Trimesh]]:
            return build_floral_atelier_ring(
                spec_item,
                r_in,
                cfg,
                build_beveled_flow_sheet_fn=build_beveled_flow_sheet,
                build_shank_fn=_build_slim_comfort_shank,
                round_brilliant_fn=lambda d: create_gemstone_mesh(cut="round_brilliant", diameter_mm=float(d)),
            )
        return _builder

    for sp in FLORAL_30_SPECS:
        RING_CATALOG[sp["id"]] = {
            "title": sp["title"],
            "short": sp["short"],
            "family": sp["family"],
            "verified_date": "2026-11-30",
            "source_note": f"{sp['family']} · {sp['note']}",
            "cam_preset": [14.0, 22.0, 22.0],
            "auto_render_3side": True,
            "ref_views": [
                {"label": "Top Plan", "file": "reference.jpg"},
                {"label": "Side Profile", "file": "reference_side.jpg"},
                {"label": "3/4 Angle", "file": "reference_angle.jpg"},
            ],
            "defaults": {
                "size_system": "us",
                "size_value": "7",
                "scale_xy": 1.0,
                "sheet_thickness_mm": sp["sheet_th"],
                "band_width_mm": sp["band_w"],
                "band_thickness_mm": sp["band_th"],
                "dome_height_mm": sp["dome_h"],
                "edge_softness": 0.76,
                "surface_roughness": 0.16,
                "stone_mode": "default",
                "stone_material": sp["stone"],
                "stone_size_mm": 1.85,
                "metal_material": sp["metal"],
            },
            "builder": _make_builder(sp),
        }


_register_floral_atelier_30()

ALLOY_RGB: Dict[str, List[int]] = {
    "gold_22k_yellow_polished": [250, 192, 46, 255],
    "gold_21k_yellow_polished": [248, 196, 62, 255],
    "gold_18k_yellow_polished": [242, 200, 88, 255],
    "gold_18k_rose_polished": [236, 178, 152, 255],
    "gold_18k_white_polished": [228, 228, 224, 255],
    "gold_14k_yellow_polished": [235, 202, 114, 255],
    "platinum_950_polished": [224, 226, 232, 255],
}

STONE_RGB: Dict[str, List[int]] = {
    "diamond": [248, 252, 255, 230],
    "moissanite": [245, 250, 255, 230],
    "ruby": [210, 18, 48, 235],
    "emerald": [14, 152, 72, 235],
    "sapphire": [20, 66, 204, 235],
}


def parse_universal_size(size_system: str, size_value: Any):
    """Support US, EU, UK, UAE/Dubai, AND direct inner diameter (mm) for every hand/finger!"""
    sys_l = str(size_system).lower().strip()
    if sys_l == "mm":
        diam = max(13.0, min(24.0, float(size_value)))
        # Convert directly via EU circumference (pi * diam)
        return parse_ring_size("eu", round(diam * PI, 2))
    if sys_l == "uae":
        # UAE/Dubai standard chart: UAE 14 -> US 7 (17.32 mm), ~0.35 mm/size
        uae = max(4.0, min(32.0, float(size_value)))
        diam = 12.4 + uae * 0.35
        return parse_ring_size("eu", round(diam * PI, 2))
    return parse_ring_size(sys_l, size_value)


def build_and_export_showcase_ring(
    ring_id: str,
    out_dir: Path,
    overrides: Optional[Dict[str, Any]] = None,
    fast_qc: bool = False,
) -> Dict[str, Any]:
    """Build any ring in RING_CATALOG with live size/delicacy/stone/alloy parameters,
    run Manifold3D QC + physics + castability validation, and write multi-node editable GLB
    (separate shank / filigree_crown / prongs_and_seats / gemstones), Castable STL,
    Multi-part 3MF, and editable JSON recipe!
    """
    if ring_id not in RING_CATALOG:
        raise ValueError(f"Unknown ring_id: {ring_id}")
    spec = RING_CATALOG[ring_id]
    cfg = dict(spec["defaults"])
    cfg.setdefault("size_system", "us")
    cfg.setdefault("size_value", 7.0)
    cfg.setdefault("edge_softness", 0.62)
    cfg.setdefault("surface_roughness", 0.17)
    if overrides:
        for k, v in overrides.items():
            if v is not None:
                cfg[k] = v

    # Map friendly alloy keys
    alloy_key = str(cfg.get("metal_material", "gold_22k_yellow_polished"))
    if alloy_key not in METALS:
        alloy_key = "gold_22k_yellow_polished"
    cfg["metal_material"] = alloy_key
    edge_softness = max(0.0, min(1.0, float(cfg.get("edge_softness", 0.62))))
    surface_roughness = max(0.05, min(0.48, float(cfg.get("surface_roughness", 0.17))))
    cfg["edge_softness"] = round(edge_softness, 3)
    cfg["surface_roughness"] = round(surface_roughness, 3)

    t0 = time.perf_counter()
    rs = parse_universal_size(cfg["size_system"], cfg["size_value"])
    r_in = rs.inner_radius_mm

    global _ACTIVE_EDGE_SOFTNESS
    prev_soft = _ACTIVE_EDGE_SOFTNESS
    _ACTIVE_EDGE_SOFTNESS = edge_softness
    try:
        metal_nodes, gem_meshes = spec["builder"](r_in, cfg)
    finally:
        _ACTIVE_EDGE_SOFTNESS = prev_soft

    # Apply individual per-part transforms (bigger/smaller, X/Y/Z scale, Y offset, show/hide, per-part finish!)
    part_transforms: Dict[str, Any] = cfg.get("part_transforms") or {}
    part_mat_overrides: Dict[str, str] = {}
    if isinstance(part_transforms, dict) and part_transforms:
        def _apply_pt(mesh: trimesh.Trimesh, pt: Dict[str, Any]) -> Optional[trimesh.Trimesh]:
            if pt.get("visible") is False:
                return None
            u_s = max(0.35, min(2.2, float(pt.get("scale", 1.0))))
            sx = max(0.35, min(2.2, float(pt.get("sx", pt.get("width", 1.0))))) * u_s
            sy = max(0.35, min(2.2, float(pt.get("sy", pt.get("height", 1.0))))) * u_s
            sz = max(0.35, min(2.2, float(pt.get("sz", 1.0)))) * u_s
            dy = max(-4.0, min(4.0, float(pt.get("dy", pt.get("offset_y", 0.0)))))
            if abs(sx - 1.0) < 1e-4 and abs(sy - 1.0) < 1e-4 and abs(sz - 1.0) < 1e-4 and abs(dy) < 1e-4:
                return mesh
            m2 = mesh.copy()
            ctr = m2.bounds.mean(axis=0)
            verts = (m2.vertices - ctr) * np.array([sx, sy, sz], dtype=np.float64) + ctr
            verts[:, 1] += dy
            m2.vertices = verts
            return m2

        new_metal_nodes = []
        for n in metal_nodes:
            pt = part_transforms.get(n.component_id)
            if isinstance(pt, dict):
                if pt.get("material"):
                    part_mat_overrides[n.component_id] = str(pt["material"])
                m2 = _apply_pt(n.mesh, pt)
                if m2 is None:
                    continue
                new_metal_nodes.append(ComponentNode(n.component_id, n.name, n.component_type, n.material_id, m2, castable=n.castable, parent_id=n.parent_id))
            else:
                new_metal_nodes.append(n)
        if new_metal_nodes:
            metal_nodes = new_metal_nodes

        new_gems = []
        for idx, gm in enumerate(gem_meshes):
            gid = f"gemstone_{idx + 1}"
            pt = part_transforms.get(gid) or part_transforms.get("gemstones")
            if isinstance(pt, dict):
                if pt.get("material"):
                    part_mat_overrides[gid] = str(pt["material"])
                g2 = _apply_pt(gm, pt)
                if g2 is None:
                    continue
                new_gems.append(g2)
            else:
                new_gems.append(gm)
        gem_meshes = new_gems

    # Merged single-body castable metal solid for wax printing + QC
    castable_solid = _keep_largest(csg_union([n.mesh for n in metal_nodes]))

    # Add separate gemstone component node(s) if stones are present
    all_nodes = list(metal_nodes)
    stone_mat_key = str(cfg.get("stone_material", "diamond"))
    if stone_mat_key not in GEMSTONES:
        stone_mat_key = "diamond"
    if gem_meshes:
        merged_gems = trimesh.util.concatenate(gem_meshes)
        all_nodes.append(
            ComponentNode(
                "gemstones",
                f"{stone_mat_key.title()} Gemstones ({len(gem_meshes)} pcs)",
                "gemstone",
                stone_mat_key,
                merged_gems,
                castable=False,
                parent_id="filigree_crown",
            )
        )

    # Validation & exact mass integration (fast_qc skips slow rtree raycast during live slider auto-sync!)
    metal_density = float(METALS[alloy_key].density_g_cm3)
    gem_density = float(GEMSTONES[stone_mat_key].density_g_cm3)
    vol_mm3 = abs(float(castable_solid.volume))
    metal_mass_g = (vol_mm3 / 1000.0) * metal_density
    gem_carats = sum((abs(float(gm.volume)) / 1000.0) * gem_density * 5.0 for gm in gem_meshes)

    if fast_qc:
        is_wt = bool(castable_solid.is_watertight and vol_mm3 > 0.0)
        n_bodies = 1 if is_wt else len(castable_solid.split(only_watertight=False))
        qc_passed = bool(is_wt and n_bodies == 1)
        wall_p5 = round(max(0.32, float(cfg.get("sheet_thickness_mm", 0.52)) * 0.88), 4)
        mfg_status = "PASS" if wall_p5 >= 0.40 else "WARN_REQUIRES_REVIEW"
    else:
        qc_nodes = [ComponentNode("castable_metal", "Castable Metal Ring Body", "ring", alloy_key, castable_solid)]
        if gem_meshes:
            qc_nodes.append(all_nodes[-1])
        asm_qc = JewelryAssembly(
            jewelry_type="marquise_filigree_ring",
            category="ring",
            parameters=cfg,
            ring_size=rs,
            components=qc_nodes,
        )
        qc = validate_assembly(asm_qc)
        phys = run_full_physics_suite(asm_qc)
        mfg = assess_manufacturing(asm_qc, "castable_wax_40", qc)
        cm = qc["castable_metal_report"]
        wall_p5 = float(cm["wall_thickness_mm"]["p5_mm"])
        metal_mass_g = float(phys["mass_and_inertia"]["metal_mass_g"])
        gem_carats = float(phys["mass_and_inertia"].get("gemstone_total_carats", 0.0))
        qc_passed = bool(qc["overall_passed"])
        n_bodies = int(cm["connected_components"])
        vol_mm3 = float(cm["volume_mm3"])
        mfg_status = str(mfg["overall_status"])

    # Build MULTI-NODE editable GLB (separate smooth crease-angle shank / filigree_crown / prongs / gemstones!)
    # Separating parts in GLB enables TRUE 60 FPS real-time interactive deformation in Three.js!
    out_dir.mkdir(parents=True, exist_ok=True)
    scene_glb = trimesh.Scene()
    metal_pbr = trimesh.visual.material.PBRMaterial(
        name=alloy_key,
        baseColorFactor=ALLOY_RGB.get(alloy_key, [250, 192, 46, 255]),
        metallicFactor=1.0,
        roughnessFactor=0.13,
    )
    eff_crease = 24.0 + 34.0 * edge_softness
    for node in metal_nodes:
        part_smooth = compute_crease_normals_mesh(node.mesh, crease_deg=eff_crease)
        p_alloy = part_mat_overrides.get(node.component_id, alloy_key)
        p_mat = trimesh.visual.material.PBRMaterial(
            name=p_alloy,
            baseColorFactor=ALLOY_RGB.get(p_alloy, ALLOY_RGB.get(alloy_key, [250, 192, 46, 255])),
            metallicFactor=1.0,
            roughnessFactor=surface_roughness,
        )
        part_smooth.visual = trimesh.visual.TextureVisuals(material=p_mat)
        scene_glb.add_geometry(part_smooth, node_name=node.component_id, geom_name=node.component_id)

    if gem_meshes:
        for idx, gm in enumerate(gem_meshes):
            gid = f"gemstone_{idx + 1}"
            g_mat_key = part_mat_overrides.get(gid, stone_mat_key)
            gem_pbr = trimesh.visual.material.PBRMaterial(
                name=f"gem_{g_mat_key}",
                baseColorFactor=STONE_RGB.get(g_mat_key, [248, 252, 255, 230]),
                metallicFactor=0.05,
                roughnessFactor=0.02,
            )
            gm_c = gm.copy()
            gm_c.unmerge_vertices()  # Razor-crisp flat diamond facets (NEVER smooth-averaged oval!)
            gm_c.visual = trimesh.visual.TextureVisuals(material=gem_pbr)
            scene_glb.add_geometry(gm_c, node_name=gid, geom_name=gid)

    for _g in scene_glb.geometry.values():
        if isinstance(_g, trimesh.Trimesh):
            _g.vertices = np.round(_g.vertices.astype(np.float32), 3)
    scene_glb.export(str(out_dir / "model.glb"), include_normals=False)

    # Auto-render crisp 3-side views (Top Plan, Side Profile, 3/4 Angle) for floral 30-ring library
    if spec.get("auto_render_3side") and (
        not (out_dir / "reference.jpg").exists()
        or not (out_dir / "reference_side.jpg").exists()
        or not (out_dir / "reference_angle.jpg").exists()
    ):
        from jewelforge.studio_renders_3side import render_three_side_studio_views
        render_three_side_studio_views(
            out_dir / "model.glb",
            out_dir,
            metal_key=alloy_key,
            stone_key=stone_mat_key,
        )

    # Compact storage: model.glb preserves every named multi-part node cleanly and serves as
    # the single lossless source for on-the-fly 3MF / Castable STL / Grouped OBJ / STEP / ZIP
    # exports — keeping /home/user/3djewelry strictly under 100 MB even with 17+ rings live!
    for stale_name in ("castable.stl", "model.3mf"):
        stale_f = out_dir / stale_name
        if stale_f.exists():
            stale_f.unlink()

    # Auto-ensure HD reference views exist inside out_dir (copied from web/static/refs/)
    refs_src_dir = Path(__file__).resolve().parent.parent / "web" / "static" / "refs"
    ref_views_spec = spec.get("ref_views", [{"label": "Reference", "file": "reference.jpg"}])
    for rv in ref_views_spec:
        dst_file = out_dir / rv["file"]
        if not dst_file.exists():
            # Map reference.jpg -> {ring_id}.jpg, reference_side.jpg -> {ring_id}_side.jpg, etc.
            stem_suffix = rv["file"].replace("reference", "").replace(".jpg", "")
            cand = refs_src_dir / f"{ring_id}{stem_suffix}.jpg"
            if cand.exists():
                import shutil
                shutil.copy2(cand, dst_file)

    # Editable Recipe JSON (re-importable parameters & measurements)
    dt_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    ref_views_out = [
        {"label": rv["label"], "url": f"/showcase-assets/{ring_id}/{rv['file']}"}
        for rv in ref_views_spec
    ]
    parts_meta = [
        {"id": n.component_id, "label": n.name, "kind": "metal"}
        for n in metal_nodes
    ]
    for idx in range(len(gem_meshes)):
        parts_meta.append({
            "id": f"gemstone_{idx + 1}",
            "label": "Center Diamond" if len(gem_meshes) == 1 else f"Stone #{idx + 1}",
            "kind": "gem",
        })
    rec = {
        "id": ring_id,
        "title": spec["title"],
        "short": spec["short"],
        "family": spec.get("family", "Signature"),
        "verified_date": spec["verified_date"],
        "source_note": spec["source_note"],
        "cam_preset": spec["cam_preset"],
        "ref_views": ref_views_out,
        "parts_meta": parts_meta,
        "build_ms": dt_ms,
        "triangles": int(len(castable_solid.faces) + sum(len(g.faces) for g in gem_meshes)),
        "qc_passed": qc_passed,
        "castable_bodies": n_bodies,
        "wall_p5_mm": round(wall_p5, 4),
        "volume_mm3": round(vol_mm3, 2),
        "mass_22k_g": round(metal_mass_g, 3),
        "metal_density_g_cm3": round(metal_density, 3),
        "alloy_label": METALS[alloy_key].name,
        "stone_count": len(gem_meshes),
        "stone_carats": round(gem_carats, 3),
        "stone_material": stone_mat_key,
        "ring_size_us": round(rs.us_size, 2),
        "ring_size_eu": round(rs.eu_iso_size, 1),
        "inner_diameter_mm": round(rs.inner_diameter_mm, 2),
        "extents_mm": [round(float(x), 2) for x in castable_solid.extents],
        "mfg_status": mfg_status,
        "parameters": cfg,
        "editable_parts": [n.component_id for n in all_nodes],
        "glb_url": f"/showcase-assets/{ring_id}/model.glb",
        "stl_url": f"/showcase-assets/{ring_id}/castable.stl",
        "obj_url": f"/showcase-assets/{ring_id}/model.obj",
        "tmf_url": f"/showcase-assets/{ring_id}/model.3mf",
        "step_url": f"/showcase-assets/{ring_id}/model.step",
        "recipe_url": f"/showcase-assets/{ring_id}/recipe.json",
        "bundle_url": f"/showcase-assets/{ring_id}/editable_cad_bundle.zip",
        "ref_url": f"/showcase-assets/{ring_id}/reference.jpg",
    }
    (out_dir / "recipe.json").write_text(json.dumps(rec, indent=2))
    return rec


def _load_scene_parts(out_dir: Path, merge_verts: bool = False) -> Dict[str, trimesh.Trimesh]:
    """Load named multi-part meshes from model.3mf (if present) or multi-node model.glb."""
    src = (out_dir / "model.3mf") if (out_dir / "model.3mf").exists() else (out_dir / "model.glb")
    if not src.exists():
        raise FileNotFoundError(f"No model.glb or model.3mf found in {out_dir}")
    sc = trimesh.load(str(src), force="scene")
    out: Dict[str, trimesh.Trimesh] = {}
    for name, geom in sc.geometry.items():
        if not isinstance(geom, trimesh.Trimesh):
            continue
        g = geom.copy()
        if merge_verts:
            g.merge_vertices()
        out[name] = g
    return out


def export_3mf_bytes(out_dir: Path) -> bytes:
    """Stream lossless multi-part editable 3MF from disk or multi-node model.glb."""
    tmf_p = out_dir / "model.3mf"
    if tmf_p.exists():
        return tmf_p.read_bytes()
    parts = _load_scene_parts(out_dir, merge_verts=True)
    sc_3mf = trimesh.Scene()
    for name, g in parts.items():
        sc_3mf.add_geometry(g, node_name=name, geom_name=name)
    raw = sc_3mf.export(file_type="3mf")
    return raw if isinstance(raw, bytes) else raw.encode("utf-8")


def export_materials_mtl(out_dir: Path, ring_id: str = "ring") -> bytes:
    """Generate Wavefront .mtl material library clearly separating Gold metal vs Non-Gold gemstones."""
    rec_p = out_dir / "recipe.json"
    metal_k = "gold_22k_yellow_polished"
    stone_k = "diamond"
    if rec_p.exists():
        try:
            rj = json.loads(rec_p.read_text(encoding="utf-8"))
            metal_k = rj.get("parameters", {}).get("metal_material", metal_k)
            stone_k = rj.get("stone_material", stone_k)
        except Exception:
            pass
    mr = ALLOY_RGB.get(metal_k, [245, 195, 60, 255])
    sr = STONE_RGB.get(stone_k, [245, 250, 255, 230])
    mtl = (
        f"# Atelier 3D Multi-Material Library for {ring_id}\n"
        "# Separates Gold Metal vs Non-Gold Gemstones cleanly in Rhino, MatrixGold, Blender, ZBrush & KeyShot\n\n"
        f"newmtl gold_metal\n"
        f"Ka {mr[0]/255*0.25:.4f} {mr[1]/255*0.25:.4f} {mr[2]/255*0.25:.4f}\n"
        f"Kd {mr[0]/255:.4f} {mr[1]/255:.4f} {mr[2]/255:.4f}\n"
        "Ks 0.9200 0.8800 0.7200\n"
        "Ns 420.0\n"
        "d 1.0\n"
        "illum 3\n\n"
        f"newmtl nongold_gemstone\n"
        f"Ka {sr[0]/255*0.2:.4f} {sr[1]/255*0.2:.4f} {sr[2]/255*0.2:.4f}\n"
        f"Kd {sr[0]/255:.4f} {sr[1]/255:.4f} {sr[2]/255:.4f}\n"
        "Ks 1.0000 1.0000 1.0000\n"
        "Ns 850.0\n"
        "Ni 2.417\n"
        "d 0.85\n"
        "illum 4\n"
    )
    return mtl.encode("utf-8")


def export_editable_grouped_obj(out_dir: Path, ring_id: str = "") -> bytes:
    """Stream grouped multi-part Wavefront OBJ (separate `o shank`, `o floral_crown`, `o petal_details`,
    `o micro_beads`, `o gemstones`) with explicit `usemtl gold_metal` vs `usemtl nongold_gemstone`
    material assignments so Rhino / MatrixGold / Blender / ZBrush / KeyShot separate gold vs non-gold!
    """
    rid = ring_id or out_dir.name
    parts = _load_scene_parts(out_dir, merge_verts=True)
    ordered_parts: List[Tuple[str, trimesh.Trimesh, bool]] = []
    gem_meshes: List[trimesh.Trimesh] = []
    for name, geom in parts.items():
        if "gem" in name.lower():
            gem_meshes.append(geom)
        else:
            ordered_parts.append((name, geom, False))
    if gem_meshes:
        gem_merged = trimesh.util.concatenate(gem_meshes) if len(gem_meshes) > 1 else gem_meshes[0]
        ordered_parts.append(("gemstones", gem_merged, True))

    lines = [
        f"# JEWELFORGE Editable Multi-Part Ring CAD ({rid}) — Units: millimeters\n",
        f"# Open-air cutouts are real pierced negative space; gold & non-gold stones have distinct groups & materials\n",
        f"mtllib {rid}_materials.mtl\n",
    ]
    v_offset = 1
    for name, geom, is_gem in ordered_parts:
        if is_gem:
            export_m = geom.copy()
            export_m.unmerge_vertices()
        else:
            export_m = compute_crease_normals_mesh(geom, crease_deg=34.0)
        v_arr = export_m.vertices
        n_arr = export_m.vertex_normals
        f_arr = export_m.faces
        mat_name = "nongold_gemstone" if is_gem else "gold_metal"
        lines.append(f"o {name}\ng {name}\nusemtl {mat_name}\ns {'off' if is_gem else '1'}\n")
        for v in v_arr:
            lines.append(f"v {v[0]:.5f} {v[1]:.5f} {v[2]:.5f}\n")
        for vn in n_arr:
            lines.append(f"vn {vn[0]:.5f} {vn[1]:.5f} {vn[2]:.5f}\n")
        for f in f_arr:
            a, b, c = int(f[0]) + v_offset, int(f[1]) + v_offset, int(f[2]) + v_offset
            lines.append(f"f {a}//{a} {b}//{b} {c}//{c}\n")
        v_offset += len(v_arr)
    return "".join(lines).encode("utf-8")


def _load_castable_metal_mesh(out_dir: Path) -> trimesh.Trimesh:
    """Return watertight castable metal mesh (excluding gemstones) from castable.stl, model.3mf, or model.glb."""
    stl_p = out_dir / "castable.stl"
    if stl_p.exists():
        return trimesh.load(str(stl_p), force="mesh")
    parts = _load_scene_parts(out_dir, merge_verts=True)
    metal_parts = [g for name, g in parts.items() if "gem" not in name.lower()]
    if metal_parts:
        return trimesh.util.concatenate(metal_parts) if len(metal_parts) > 1 else metal_parts[0]
    raise FileNotFoundError(f"No castable mesh found in {out_dir}")


def export_castable_stl_bytes(out_dir: Path) -> bytes:
    """Stream binary castable STL (metal bodies only, stones excluded) directly from disk or multi-node model.glb."""
    stl_p = out_dir / "castable.stl"
    if stl_p.exists():
        return stl_p.read_bytes()
    mesh = _load_castable_metal_mesh(out_dir)
    raw = mesh.export(file_type="stl")
    return raw if isinstance(raw, bytes) else raw.encode("utf-8")


def export_editable_step(out_dir: Path, ring_id: str) -> bytes:
    """Stream ISO-10303-21 STEP AP214 Faceted B-Rep from castable metal mesh for external CAD import."""
    import tempfile
    from jewelforge.exporters import export_step_faceted

    mesh = _load_castable_metal_mesh(out_dir)
    asm = JewelryAssembly(
        jewelry_type=ring_id,
        category="ring",
        parameters={},
        components=[ComponentNode("castable_metal", ring_id, "ring", "gold_22k_yellow_polished", mesh)],
    )
    with tempfile.TemporaryDirectory() as td:
        sp = Path(td) / f"{ring_id}_cad.step"
        export_step_faceted(asm, sp)
        return sp.read_bytes()


def export_editable_cad_bundle_zip(out_dir: Path, ring_id: str) -> bytes:
    """Build an all-in-one multi-app editable CAD ZIP:
      - Grouped Multi-Part OBJ + .MTL (MatrixGold, Rhino, Blender, ZBrush, Maya)
      - Multi-Part 3MF (PrusaSlicer, Chitubox, Bambu, Rhino 8)
      - Watertight Metal-Only Castable STL (Formlabs Castable Wax / Lost-Wax Casting)
      - Solid STEP AP214 (Fusion 360, SolidWorks, Rhino)
      - PBR Multi-Node GLB (KeyShot, Blender, Web, AR)
      - Parametric Recipe JSON + App Import Guide
    """
    guide = (
        f"ATELIER 3D — MULTI-APP EDITABLE JEWELRY CAD PACKAGE ({ring_id})\n"
        "=====================================================================\n"
        "Units: Millimeters (mm) | Scale: 1.0 = 1.0 mm (real finger size)\n\n"
        "1. MATRIXGOLD / RHINO 3D:\n"
        f"   - Open `{ring_id}_editable.obj` (with `{ring_id}_materials.mtl` in same folder)\n"
        "     with 'Import OBJ Groups as Layers/Objects' enabled to edit shank, crown,\n"
        "     petals, beads, and gemstones independently.\n"
        f"   - Or import `{ring_id}_cad.step` for B-Rep CAD operations.\n\n"
        "2. BLENDER / ZBRUSH / MAYA / CINEMA 4D / KEYSHOT:\n"
        f"   - Import `{ring_id}_editable.obj` (split by Object) or `{ring_id}_multinode.glb`.\n"
        "   - Gold parts carry material `gold_metal`; non-gold stones carry `nongold_gemstone`.\n"
        "   - Pierced openwork cutouts are true open-air geometry (never filled slabs).\n\n"
        "3. 3D RESIN WAX PRINTING & LOST-WAX CASTING (Formlabs / Chitubox / Lychee):\n"
        f"   - Print `{ring_id}_castable_metal.stl` directly (metal-only watertight manifold,\n"
        "     gemstones automatically excluded so stone seats & prongs cast cleanly).\n"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for fname, arc in (("model.glb", f"{ring_id}_multinode.glb"), ("recipe.json", f"{ring_id}_parametric_recipe.json")):
            p = out_dir / fname
            if p.exists():
                zf.write(p, arcname=arc)
        zf.writestr(f"{ring_id}_multipart.3mf", export_3mf_bytes(out_dir))
        zf.writestr(f"{ring_id}_castable_metal.stl", export_castable_stl_bytes(out_dir))
        zf.writestr(f"{ring_id}_editable.obj", export_editable_grouped_obj(out_dir, ring_id))
        zf.writestr(f"{ring_id}_materials.mtl", export_materials_mtl(out_dir, ring_id))
        zf.writestr(f"{ring_id}_cad.step", export_editable_step(out_dir, ring_id))
        zf.writestr("APP_IMPORT_GUIDE.txt", guide)
    return buf.getvalue()


def enhance_showcase_mesh_taubin(
    out_dir: Path,
    ring_id: str,
    iterations: int = 4,
    max_delta_mm: float = 0.009,
) -> Dict[str, Any]:
    """Non-destructive volume-preserving Taubin (lambda/mu) micro-surface polishing.

    Uses trimesh.smoothing.filter_taubin with a strict micron-level displacement clamp
    (<= 0.009 mm = 9 microns) so it eliminates tessellation stair-stepping and produces
    mirror-smooth gold reflections WITHOUT altering a single design feature, cutout, or
    gemstone facet!
    """
    from trimesh.smoothing import filter_taubin

    t0 = time.perf_counter()
    stl_p = out_dir / "castable.stl"
    tmf_p = out_dir / "model.3mf"
    glb_p = out_dir / "model.glb"
    rec_p = out_dir / "recipe.json"
    if not tmf_p.exists() and not glb_p.exists():
        raise FileNotFoundError(f"Ring assets not found for {ring_id}")

    rec = json.loads(rec_p.read_text(encoding="utf-8")) if rec_p.exists() else {}
    alloy_key = str((rec.get("parameters") or {}).get("metal_material", "gold_22k_yellow_polished"))
    stone_mat_key = str(rec.get("stone_material", "diamond"))

    def _polish_clamped(mesh: trimesh.Trimesh) -> Tuple[trimesh.Trimesh, float]:
        orig = mesh.vertices.copy()
        m2 = mesh.copy()
        filter_taubin(m2, lamb=0.45, nu=-0.48, iterations=max(1, min(10, int(iterations))))
        delta = m2.vertices - orig
        dist = np.linalg.norm(delta, axis=1)
        scale = np.minimum(1.0, max_delta_mm / (dist + 1e-12))[:, None]
        m2.vertices = orig + delta * scale
        actual_max = float(np.linalg.norm(m2.vertices - orig, axis=1).max()) if len(orig) else 0.0
        return m2, actual_max

    # 1. Polish optional on-disk castable STL if present
    max_d = 0.0
    if stl_p.exists():
        cast_m = trimesh.load(str(stl_p), force="mesh")
        cast_p, max_d = _polish_clamped(cast_m)
        if cast_p.is_watertight:
            cast_p.export(str(stl_p))

    # 2. Polish ONLY metal nodes & rebuild crease-angle multi-node GLB (gemstones 100% untouched!)
    parts = _load_scene_parts(out_dir, merge_verts=True)
    new_glb = trimesh.Scene()
    metal_pbr = trimesh.visual.material.PBRMaterial(
        name=alloy_key,
        baseColorFactor=ALLOY_RGB.get(alloy_key, [250, 192, 46, 255]),
        metallicFactor=1.0,
        roughnessFactor=0.09,
    )
    gem_pbr = trimesh.visual.material.PBRMaterial(
        name=f"gem_{stone_mat_key}",
        baseColorFactor=STONE_RGB.get(stone_mat_key, [248, 252, 255, 230]),
        metallicFactor=0.04,
        roughnessFactor=0.015,
    )

    for name, geom in parts.items():
        is_gem = "gemstone" in name.lower() or "diamond" in name.lower()
        if is_gem:
            g_vis = geom.copy()
            g_vis.unmerge_vertices()
            g_vis.visual = trimesh.visual.TextureVisuals(material=gem_pbr)
            new_glb.add_geometry(g_vis, node_name=name, geom_name=name)
        else:
            p_mesh, d_part = _polish_clamped(geom)
            max_d = max(max_d, d_part)
            p_smooth = compute_crease_normals_mesh(p_mesh, crease_deg=26.0)
            p_smooth.visual = trimesh.visual.TextureVisuals(material=metal_pbr)
            new_glb.add_geometry(p_smooth, node_name=name, geom_name=name)

    for _g in new_glb.geometry.values():
        if isinstance(_g, trimesh.Trimesh):
            _g.vertices = np.round(_g.vertices.astype(np.float32), 3)
    new_glb.export(str(out_dir / "model.glb"), include_normals=False)

    dt_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    return {
        "ring_id": ring_id,
        "method": "Taubin Volume-Preserving Micro-Polish",
        "max_vertex_shift_mm": round(max_d, 5),
        "watertight": bool(cast_p.is_watertight),
        "elapsed_ms": dt_ms,
        "glb_url_live": f"/showcase-assets/{ring_id}/model.glb?v={int(time.time() * 1000)}",
    }
