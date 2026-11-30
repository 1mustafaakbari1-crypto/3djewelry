"""Image analysis & reconstruction (spec §06).

Honest scope for this environment (no GPU, no model-weight downloads):
classical computer vision — background segmentation, silhouette extraction,
aspect/shape heuristics for category suggestion, optional scale
calibration from a known-length reference, multi-view silhouette fusion
into a coarse visual-hull volume.

Every output carries provenance (OBSERVED/MEASURED/INFERRED/UNKNOWN) and
confidence. A single 2-D photograph CANNOT determine hidden 3-D surfaces —
hidden geometry is always marked INFERRED and the user is prompted for
reference measurements where needed.

Deep learning methods (COLMAP/MVS/neural recon) are documented as future
work in the research report — they need weights or GPU time we don't have.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import numpy as np
from PIL import Image


@dataclass
class ImageAnalysis:
    path: str
    width: int
    height: int
    background_method: str
    foreground_fraction: float
    silhouette_bbox: Tuple[int, int, int, int]     # x0,y0,x1,y1
    silhouette_area_px: int
    aspect_ratio: float                            # bbox w/h
    suggested_category: str
    category_confidence: float
    scale: Optional[dict] = None                   # {px_per_mm, method, ref}
    dominant_colors: List[List[int]] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)
    provenance: Dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "path": self.path,
            "width": self.width, "height": self.height,
            "background_method": self.background_method,
            "foreground_fraction": round(self.foreground_fraction, 4),
            "silhouette_bbox": list(self.silhouette_bbox),
            "silhouette_area_px": self.silhouette_area_px,
            "aspect_ratio": round(self.aspect_ratio, 3),
            "suggested_category": self.suggested_category,
            "category_confidence": round(self.category_confidence, 3),
            "scale": self.scale,
            "dominant_colors": self.dominant_colors,
            "notes": self.notes,
            "provenance": self.provenance,
        }


def _load(path: str) -> np.ndarray:
    img = Image.open(path).convert("RGB")
    return np.asarray(img).astype(np.int16)


def extract_silhouette(arr: np.ndarray) -> Tuple[np.ndarray, str]:
    """Return boolean foreground mask + method used.

    Strategy: border-color sampling → threshold. Falls back to Otsu on
    luminance if border colors are too varied (busy background).
    """
    h, w, _ = arr.shape
    border = np.concatenate([
        arr[0, :, :], arr[-1, :, :], arr[:, 0, :], arr[:, -1, :]])
    bg = np.median(border, axis=0)
    dist = np.linalg.norm(arr - bg[None, None, :], axis=2)
    # Otsu on the distance map
    thr = _otsu(dist)
    mask = dist > max(thr, 18.0)
    method = "border_median+otsu_on_distance"
    # if foreground is implausible (<1% or >95%), retry pure luminance otsu
    frac = mask.mean()
    if frac < 0.01 or frac > 0.95:
        lum = arr.mean(axis=2)
        thr2 = _otsu(lum)
        mask = lum < thr2 if lum.mean() > thr2 else lum > thr2
        method = "otsu_luminance_fallback"
    # morphological cleanup: remove isolated pixels (3x3 majority)
    mask = _majority_clean(mask, iters=2)
    return mask, method


def _otsu(vals: np.ndarray) -> float:
    v = vals.ravel()
    if v.size == 0:
        return 0.0
    hist, bins = np.histogram(v, bins=64)
    hist = hist.astype(float)
    total = hist.sum()
    if total == 0:
        return 0.0
    sum_all = np.dot(hist, bins[:-1])
    sum_b = 0.0
    w_b = 0.0
    best, best_thr = -1.0, bins[0]
    for i in range(len(hist)):
        w_b += hist[i]
        if w_b == 0:
            continue
        w_f = total - w_b
        if w_f == 0:
            break
        sum_b += hist[i] * bins[i]
        m_b = sum_b / w_b
        m_f = (sum_all - sum_b) / w_f
        var = w_b * w_f * (m_b - m_f) ** 2
        if var > best:
            best, best_thr = var, bins[i + 1] if i + 1 < len(bins) else bins[i]
    return float(best_thr)


def _majority_clean(mask: np.ndarray, iters: int = 1) -> np.ndarray:
    m = mask.copy()
    for _ in range(iters):
        p = np.pad(m, 1, constant_values=False)
        count = (p[:-2, 1:-1].astype(np.int8) + p[2:, 1:-1] +
                 p[1:-1, :-2] + p[1:-1, 2:] +
                 p[:-2, :-2] + p[:-2, 2:] + p[2:, :-2] + p[2:, 2:])
        m = np.where(count >= 5, True, np.where(count <= 2, False, m))
    return m


_CATEGORY_HINTS = [
    # (name, test(fn on mask, aspect) -> score 0..1)
    ("ring", lambda a, ar: _ring_score(a, ar)),
    ("earrings", lambda a, ar: _pair_score(a)),
    ("pendant", lambda a, ar: _compact_score(a, ar)),
    ("bracelet", lambda a, ar: _ring_score(a, ar) * 0.8),
    ("chain", lambda a, ar: 0.5 if ar > 2.5 else 0.1),
]


def _ring_score(mask: np.ndarray, ar: float) -> float:
    """Rings/bracelets: hole in the middle + roughly square bbox."""
    from scipy import ndimage
    filled = ndimage.binary_fill_holes(mask)
    holes = filled & ~mask
    if holes.sum() == 0:
        return 0.15
    hole_frac = holes.sum() / max(mask.sum(), 1)
    square = 1.0 - min(abs(math.log(max(ar, 1e-3))), 1.0)
    return float(np.clip(0.55 * min(hole_frac * 4, 1.0) + 0.45 * square, 0, 1))


def _pair_score(mask: np.ndarray) -> float:
    from scipy import ndimage
    lab, n = ndimage.label(mask)
    if n == 2:
        return 0.85
    if n == 3:  # pair + post/backing
        return 0.6
    return 0.2 if n == 1 else 0.3


def _compact_score(mask: np.ndarray, ar: float) -> float:
    fill = mask.sum() / max((mask.ptp() if False else 1), 1)
    from scipy import ndimage
    filled = ndimage.binary_fill_holes(mask)
    solidity = mask.sum() / max(filled.sum(), 1)
    compact = 1.0 - min(abs(math.log(max(ar, 1e-3))), 1.0)
    return float(np.clip(0.5 * solidity + 0.5 * compact, 0, 1))


def analyze_image(path: str,
                  known_length_mm: Optional[float] = None,
                  reference_box_px: Optional[Tuple[int, int, int, int]] = None
                  ) -> ImageAnalysis:
    """Analyze one photograph: silhouette, category hint, optional scale.

    known_length_mm + reference_box_px → px_per_mm MEASURED (provenance
    MEASURED); without them scale stays UNKNOWN.
    """
    arr = _load(path)
    h, w, _ = arr.shape
    mask, method = extract_silhouette(arr)
    ys, xs = np.where(mask)
    if len(xs) == 0:
        return ImageAnalysis(
            path=path, width=w, height=h, background_method=method,
            foreground_fraction=0.0, silhouette_bbox=(0, 0, 0, 0),
            silhouette_area_px=0, aspect_ratio=1.0,
            suggested_category="unknown", category_confidence=0.0,
            notes=["no foreground detected — check image contrast"],
            provenance={"silhouette": "UNKNOWN"},
        )
    x0, x1 = int(xs.min()), int(xs.max())
    y0, y1 = int(ys.min()), int(ys.max())
    bw, bh = x1 - x0 + 1, y1 - y0 + 1
    ar = bw / max(bh, 1)

    scores = {name: fn(mask, ar) for name, fn in _CATEGORY_HINTS}
    best = max(scores, key=scores.get)
    conf = scores[best]

    # dominant colors inside silhouette (k-means-lite: quantize)
    px = arr[mask]
    if len(px) > 5000:
        idx = np.random.default_rng(0).choice(len(px), 5000, replace=False)
        px = px[idx]
    quant = (px // 48) * 48
    uniq, cnt = np.unique(quant, axis=0, return_counts=True)
    order = np.argsort(-cnt)[:4]
    colors = [[int(c) for c in uniq[i]] for i in order]

    scale = None
    notes = []
    prov = {"silhouette": "OBSERVED", "category": "INFERRED",
            "dimensions": "UNKNOWN"}
    if known_length_mm and reference_box_px:
        rx0, ry0, rx1, ry1 = reference_box_px
        ref_px = max(abs(rx1 - rx0), abs(ry1 - ry0))
        if known_length_mm > 0 and ref_px > 0:
            px_per_mm = ref_px / known_length_mm
            scale = {"px_per_mm": round(px_per_mm, 4),
                     "method": "user_reference_box",
                     "reference_length_mm": known_length_mm,
                     "reference_box_px": list(reference_box_px)}
            prov["dimensions"] = "MEASURED"
            notes.append("scale measured from user-provided reference box")
    if scale is None:
        notes.append("no scale reference — absolute dimensions UNKNOWN; "
                     "supply known_length_mm + reference_box_px or a "
                     "user-supplied measurement")
    notes.append("hidden (occluded/back) surfaces are INFERRED, not observed")

    return ImageAnalysis(
        path=path, width=w, height=h, background_method=method,
        foreground_fraction=float(mask.mean()),
        silhouette_bbox=(x0, y0, x1, y1),
        silhouette_area_px=int(mask.sum()),
        aspect_ratio=ar, suggested_category=best,
        category_confidence=conf, scale=scale,
        dominant_colors=colors, notes=notes, provenance=prov,
    )


@dataclass
class MultiViewReconstruction:
    views: List[dict]
    hull_voxel_mm: float
    hull_voxels_filled: int
    hull_bbox_mm: Optional[List[float]]
    method: str
    confidence: float
    limitations: List[str]

    def to_dict(self) -> dict:
        return {
            "views": self.views,
            "hull_voxel_mm": self.hull_voxel_mm,
            "hull_voxels_filled": self.hull_voxels_filled,
            "hull_bbox_mm": self.hull_bbox_mm,
            "method": self.method,
            "confidence": round(self.confidence, 3),
            "limitations": self.limitations,
        }


def visual_hull(views: List[Tuple[np.ndarray, np.ndarray, float]],
                voxel_mm: float = 0.4) -> MultiViewReconstruction:
    """Approximate 3-D shape from N silhouettes (visual hull).

    views: list of (mask, rotation_matrix_3x3, px_per_mm). Each mask is
    projected into a common voxel grid; a voxel survives if it projects
    inside EVERY silhouette. This is classical visual-hull (Laurentini) —
    concavities cannot be recovered; accuracy degrades with few views.
    """
    if not views:
        raise ValueError("need at least one view")
    # bounding box from first view extent
    all_pts = []
    for mask, R, pxmm in views:
        ys, xs = np.where(mask)
        # back-project at z=0 plane in camera coords, then world
        cam = np.stack([(xs - mask.shape[1] / 2) / pxmm,
                        -(ys - mask.shape[0] / 2) / pxmm,
                        np.zeros(len(xs))], axis=1)
        world = cam @ R.T
        all_pts.append(world)
    P = np.vstack(all_pts)
    lo = P.min(axis=0) - voxel_mm
    hi = P.max(axis=0) + voxel_mm
    dims = np.ceil((hi - lo) / voxel_mm).astype(int)
    # cap grid size (memory)
    max_voxels = 4_000_000
    if int(np.prod(dims)) > max_voxels:
        scale = (max_voxels / float(np.prod(dims))) ** (1 / 3)
        voxel_mm = voxel_mm / scale
        dims = np.ceil((hi - lo) / voxel_mm).astype(int)
    gx = np.arange(dims[0]) * voxel_mm + lo[0]
    gy = np.arange(dims[1]) * voxel_mm + lo[1]
    gz = np.arange(dims[2]) * voxel_mm + lo[2]
    X, Y, Z = np.meshgrid(gx, gy, gz, indexing="ij")
    pts = np.stack([X.ravel(), Y.ravel(), Z.ravel()], axis=1)
    alive = np.ones(len(pts), dtype=bool)
    for mask, R, pxmm in views:
        cam = pts @ R  # world → camera (R rows are camera axes)
        u = cam[:, 0] * pxmm + mask.shape[1] / 2
        v = -cam[:, 1] * pxmm + mask.shape[0] / 2
        ui = np.round(u).astype(int)
        vi = np.round(v).astype(int)
        inside = (ui >= 0) & (ui < mask.shape[1]) & \
                 (vi >= 0) & (vi < mask.shape[0])
        hit = np.zeros(len(pts), dtype=bool)
        hit[inside] = mask[vi[inside], ui[inside]]
        alive &= hit
        if alive.sum() == 0:
            break
    filled = int(alive.sum())
    bbox = [round(float(x), 3) for x in (hi - lo)] if filled else None
    n = len(views)
    conf = min(0.25 + 0.2 * n, 0.85) if filled > 0 else 0.0
    return MultiViewReconstruction(
        views=[{"view_index": i, "silhouette_px": int(m.sum())}
               for i, (m, _, _) in enumerate(views)],
        hull_voxel_mm=round(voxel_mm, 4),
        hull_voxels_filled=filled,
        hull_bbox_mm=bbox,
        method="visual_hull (Laurentini) from binary silhouettes",
        confidence=conf,
        limitations=[
            "visual hull cannot recover concavities",
            "requires calibrated relative views (assumed orthographic here)",
            "reflective/transparent jewelry silhouettes are noisy — "
            "cross-polarized capture recommended",
            "single view → hull collapses toward a generalized cylinder",
        ],
    )


def silhouette_to_mesh(mask: np.ndarray, px_per_mm: float,
                       thickness_mm: float = 2.0
                       ) -> "trimesh.Trimesh":
    """Extrude a silhouette into a coarse relief mesh (single-view stand-in).
    Marked INFERRED: depth is assumed uniform — NOT observed."""
    from jewelforge.cad.jewelry import _extrude_polygon
    from jewelforge.core.mesh import _ensure_outward
    ys, xs = np.where(mask)
    if len(xs) < 10:
        raise ValueError("silhouette too small")
    # convex-ish outline: use contour via simple boundary tracing
    pts = _trace_boundary(xs, ys, mask)
    if len(pts) < 6:
        raise ValueError("boundary tracing failed")
    # px → mm, centered
    cx, cy = xs.mean(), ys.mean()
    pts_mm = np.stack([(pts[:, 0] - cx) / px_per_mm,
                       -(pts[:, 1] - cy) / px_per_mm], axis=1)
    # simplify: keep every k-th point to cap size
    if len(pts_mm) > 400:
        k = math.ceil(len(pts_mm) / 400)
        pts_mm = pts_mm[::k]
    mesh = _extrude_polygon(pts_mm, thickness_mm)
    return mesh


def _trace_boundary(xs: np.ndarray, ys: np.ndarray,
                    mask: np.ndarray) -> np.ndarray:
    """Moore-neighbour boundary tracing (Jacob's stopping criterion).

    Returns contour pixel coords (N,2) as float array.
    """
    h, w = mask.shape
    y_min = int(ys.min())
    x_start = None
    for x in range(w):
        if mask[y_min, x]:
            x_start = x
            break
    if x_start is None:
        return np.zeros((0, 2))
    # 8-neighbourhood clockwise starting from West
    nbrs = [(-1, 0), (-1, -1), (0, -1), (1, -1),
            (1, 0), (1, 1), (0, 1), (-1, 1)]
    start = (x_start, y_min)
    contour = [start]
    # initial backtrack direction: came from the left (searched from x=0)
    b_idx = 0  # West neighbour is index 0
    cur = start
    for _ in range(4 * (h + w)):
        found = False
        # start searching from the neighbour AFTER the backtrack direction
        for k in range(1, 9):
            d = (b_idx + k) % 8
            dx, dy = nbrs[d]
            nx, ny = cur[0] + dx, cur[1] + dy
            if 0 <= nx < w and 0 <= ny < h and mask[ny, nx]:
                # new backtrack = opposite of the direction we came from
                b_idx = (d + 4) % 8
                cur = (nx, ny)
                found = True
                break
        if not found:
            break
        if cur == start and len(contour) > 3:
            break
        contour.append(cur)
    return np.array(contour, dtype=float)


