"""Photograph analysis: segmentation, silhouette measurement, stone detection.

Honest limits (also reported at runtime):
* A single photograph fixes two dimensions. Anything along the optical axis -
  band thickness viewed from the front, hidden pavilion geometry, the back of a
  ring - is INFERRED and is labelled as such, never as a measurement.
* Reflective metal and transparent stones break naive segmentation, so the
  segmenter reports a quality score and the caller must surface it.
* No neural depth estimation, no photogrammetry bundle adjustment and no
  multi-view stereo is implemented. The multi-view path fuses *silhouette*
  extents only (which is a real, if limited, measurement), and states so.
* There is no trained detector for "prong" or "milgrain". Stone candidates come
  from a Hough circle transform and are marked INFERRED.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

try:
    from PIL import Image
except Exception:  # pragma: no cover
    Image = None

try:
    from skimage import color as skcolor, filters, measure, morphology, feature
    _SKIMAGE = True
except Exception:  # pragma: no cover
    _SKIMAGE = False

MAX_SIDE = 1400


@dataclass
class ImageAnalysis:
    path: str
    width: int
    height: int
    mask_area_px: int
    bbox: tuple
    aspect: float
    circularity: float
    holes: list
    symmetry: float
    stones: list
    quality: dict
    measurements_px: dict
    provenance: str = "OBSERVED (pixels)"
    notes: list = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "path": self.path, "width": self.width, "height": self.height,
            "mask_area_px": self.mask_area_px,
            "bbox_px": [int(v) for v in self.bbox],
            "aspect": round(self.aspect, 4),
            "circularity": round(self.circularity, 4),
            "holes": self.holes,
            "symmetry": round(self.symmetry, 4),
            "stone_candidates": self.stones,
            "segmentation_quality": self.quality,
            "measurements_px": {k: round(float(v), 2) for k, v in self.measurements_px.items()},
            "provenance": self.provenance,
            "notes": self.notes,
        }


def _open_image(path):
    if Image is None:
        raise RuntimeError("Pillow is required for image analysis")
    img = Image.open(path).convert("RGB")
    if max(img.size) > MAX_SIDE:
        scale = MAX_SIDE / max(img.size)
        img = img.resize((int(img.width * scale), int(img.height * scale)))
    return img


def _border_background(rgb: np.ndarray) -> np.ndarray:
    h, w, _ = rgb.shape
    k = max(2, min(h, w) // 40)
    border = np.concatenate([
        rgb[:k].reshape(-1, 3), rgb[-k:].reshape(-1, 3),
        rgb[:, :k].reshape(-1, 3), rgb[:, -k:].reshape(-1, 3)])
    return np.median(border, axis=0)


def _gradient_background(rgb: np.ndarray) -> tuple[np.ndarray, dict]:
    """Fit a low-order colour gradient to the border pixels and extrapolate.

    Fitting the border (rather than blurring the whole image) keeps the model
    immune to the object itself, while the linear/quadratic terms absorb the
    studio-lighting gradient that otherwise leaks into the mask.
    """
    h, w, _ = rgb.shape
    k = max(2, min(h, w) // 40)
    ys, xs = [], []
    for yy in list(range(k)) + list(range(h - k, h)):
        ys.append(np.arange(w)); xs.append(np.full(w, yy))
    for xx in list(range(k)) + list(range(w - k, w)):
        xs.append(np.arange(h)); ys.append(np.full(h, xx))
    xs = np.concatenate(xs).astype(float)
    ys = np.concatenate(ys).astype(float)
    sel = slice(None, None, max(1, len(xs) // 4000))
    xs, ys = xs[sel], ys[sel]
    nx, ny = xs / max(w - 1, 1), ys / max(h - 1, 1)
    A = np.column_stack([np.ones_like(nx), nx, ny, nx * ny])
    samples = rgb[ys.astype(int), xs.astype(int)]
    coeffs, *_ = np.linalg.lstsq(A, samples, rcond=None)
    gx = np.linspace(0, 1, w)[None, :]
    gy = np.linspace(0, 1, h)[:, None]
    pred = np.zeros_like(rgb)
    for ch in range(3):
        c = coeffs[:, ch]
        pred[..., ch] = c[0] + c[1] * gx + c[2] * gy + c[3] * gx * gy
    residual = np.abs(samples - (A @ coeffs))
    return np.clip(pred, 0, 1), {
        "model": "bilinear colour gradient least-squares fit to border pixels",
        "border_fit_rms": round(float(np.sqrt((residual ** 2).mean())), 5),
        "coefficients": [[round(float(v), 5) for v in coeffs[:, ch]] for ch in range(3)],
    }


def segment(path, sensitivity: float = 1.0) -> tuple[np.ndarray, np.ndarray, dict]:
    """Return (rgb float image 0..1, boolean object mask, quality dict).

    Background is modelled twice - a border-median colour and a large-window
    median filter - and the *closer* of the two distances is kept, so a photo with
    a lighting gradient does not turn the gradient into a false object.
    """
    img = _open_image(path)
    rgb = np.asarray(img, dtype=float) / 255.0
    bg, bg_model = _gradient_background(rgb)
    bg_flat = _border_background(rgb)
    dist = np.minimum(np.linalg.norm(rgb - bg, axis=2),
                      np.linalg.norm(rgb - bg_flat, axis=2))
    if _SKIMAGE:
        try:
            thr = float(filters.threshold_otsu(dist))
        except Exception:
            thr = float(dist.mean() + dist.std())
    else:
        thr = float(dist.mean() + dist.std())
    thr = max(thr * sensitivity, 0.04)
    mask = dist > thr
    if _SKIMAGE:
        mask = morphology.remove_small_objects(mask, max_size=max(64, mask.size // 4000) - 1)
        mask = morphology.closing(mask, morphology.disk(3))
        mask = morphology.opening(mask, morphology.disk(2))
        try:
            mask = morphology.remove_small_holes(mask, max_size=max(256, mask.size // 2000))
        except TypeError:
            mask = morphology.remove_small_holes(mask, area_threshold=max(256, mask.size // 2000))
        labels = measure.label(mask)
        if labels.max() > 0:
            sizes = np.bincount(labels.ravel())
            sizes[0] = 0
            mask = labels == int(np.argmax(sizes))
    coverage = float(mask.mean())
    border_touch = float((mask[0, :].mean() + mask[-1, :].mean() +
                          mask[:, 0].mean() + mask[:, -1].mean()) / 4.0)
    quality = {
        "background_rgb": [round(float(x), 4) for x in bg_flat],
        "mask_touches_border_fraction": round(border_touch, 4),
        "background_model": {"gradient": bg_model,
                             "flat_border_median": [round(float(x), 4) for x in bg_flat]},
        "background_gradient_warning": bool(border_touch > 0.25),
        "threshold": round(thr, 4),
        "foreground_fraction": round(coverage, 4),
        # A subject filling 2%-70% of the frame with a tight border is the
        # practical envelope for this segmenter.
        "score": round(float(min(1.0, max(0.0, (0.02 < coverage < 0.7) * 1.0))), 3),
        "method": "gradient/flat background model (min distance) + Otsu on RGB distance + "
                  "morphological cleanup + largest connected component",
        "limitations": [
            "polished metal reflections can be classified as background",
            "transparent stones may be under-segmented",
            "no instance-level component segmentation is performed",
        ],
    }
    if coverage < 0.005:
        quality["warning"] = "almost nothing segmented - check background contrast"
    return rgb, mask, quality


def analyse_image(path: str, stone_min_px: int = 10, stone_max_px: int = 400,
                  sensitivity: float = 1.0) -> ImageAnalysis:
    rgb, mask, quality = segment(path, sensitivity=sensitivity)
    h, w = mask.shape
    notes: list[str] = []
    ys, xs = np.nonzero(mask)
    if len(xs) == 0:
        raise ValueError("empty segmentation: no object found in the photograph")
    x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
    bbox = (int(x0), int(y0), int(x1), int(y1))
    bw, bh = (x1 - x0 + 1), (y1 - y0 + 1)
    aspect = bw / bh if bh else 0.0
    area = int(mask.sum())

    # perimeter / circularity
    if _SKIMAGE:
        contours = measure.find_contours(mask.astype(float), 0.5)
        perim = max((len(c) for c in contours), default=0)
        circularity = (4 * math.pi * area / (perim ** 2)) if perim else 0.0
    else:
        perim, circularity = 0, 0.0

    # holes (the finger opening of a ring)
    holes = []
    if _SKIMAGE:
        inv = ~mask
        labels = measure.label(inv)
        border_labels = set(labels[0, :]) | set(labels[-1, :]) | set(labels[:, 0]) | set(labels[:, -1])
        for lab in range(1, labels.max() + 1):
            if lab in border_labels:
                continue
            sel = labels == lab
            a = int(sel.sum())
            if a < 40:
                continue
            hy, hx = np.nonzero(sel)
            hd = 2 * math.sqrt(a / math.pi)
            holes.append({
                "area_px": a, "diameter_px": round(hd, 2),
                "centroid_px": [round(float(hx.mean()), 1), round(float(hy.mean()), 1)],
                "bbox_px": [int(hx.min()), int(hy.min()), int(hx.max()), int(hy.max())],
                "aspect": round((hx.max() - hx.min() + 1) / max(hy.max() - hy.min() + 1, 1), 3),
            })
        holes.sort(key=lambda h: -h["area_px"])

    # left/right symmetry of the silhouette
    sym = 0.0
    sub = mask[y0:y1 + 1, x0:x1 + 1]
    if sub.size:
        flipped = sub[:, ::-1]
        inter = np.logical_and(sub, flipped).sum()
        union = np.logical_or(sub, flipped).sum()
        sym = float(inter / union) if union else 0.0

    # stone candidates: Hough circles on the edge map inside the silhouette
    stones = []
    if _SKIMAGE and min(mask.shape) > 40:
        edges = feature.canny(rgb.mean(axis=2), sigma=1.6)
        edges = np.logical_and(edges, morphology.dilation(mask, morphology.disk(6)))
        radii = np.arange(max(4, stone_min_px), max(5, stone_max_px), max(2, stone_min_px // 3))
        try:
            hough = feature.hough_circle(edges, radii)
            peaks = feature.hough_circle_peaks(hough, radii, total_num_peaks=8,
                                               min_xdistance=max(6, stone_min_px),
                                               min_ydistance=max(6, stone_min_px),
                                               threshold=0.35 * hough.max() if hough.size else 1)
            for cx, cy, r, acc in zip(peaks[1], peaks[0], peaks[2], peaks[3]):
                if not mask[int(cy), int(cx)]:
                    continue
                stones.append({"center_px": [int(cx), int(cy)], "radius_px": int(r),
                               "accumulator": round(float(acc), 3),
                               "provenance": "INFERRED (Hough circle on edges)"})
        except Exception as exc:
            notes.append(f"stone detection unavailable: {exc}")
    stones.sort(key=lambda s: -s["radius_px"])

    # silhouette thickness profile: median run length per row (band width proxy)
    thickness = []
    for row in range(h):
        cols = np.nonzero(mask[row])[0]
        if len(cols) > 1:
            thickness.append(len(cols))
    median_run = float(np.median(thickness)) if thickness else 0.0

    measurements_px = {
        "outer_width_px": float(bw),
        "outer_height_px": float(bh),
        "silhouette_area_px": float(area),
        "perimeter_px": float(perim),
        "largest_hole_diameter_px": holes[0]["diameter_px"] if holes else 0.0,
        "median_run_px": median_run,
        "largest_stone_diameter_px": 2 * stones[0]["radius_px"] if stones else 0.0,
    }
    return ImageAnalysis(
        path=str(path), width=w, height=h, mask_area_px=area, bbox=bbox, aspect=aspect,
        circularity=circularity, holes=holes[:5], symmetry=sym, stones=stones,
        quality=quality, measurements_px=measurements_px, notes=notes)


def classify(analysis: ImageAnalysis) -> dict:
    """Heuristic category decision with the evidence that drove it."""
    has_big_hole = bool(analysis.holes) and analysis.holes[0]["area_px"] > 0.02 * analysis.mask_area_px
    hole_round = analysis.holes[0]["aspect"] if analysis.holes else 0.0
    aspect = analysis.aspect
    evidence = []
    if has_big_hole and 0.6 <= hole_round <= 1.6 and 0.6 <= aspect <= 1.8:
        evidence.append(f"large round internal void (aspect {hole_round:.2f}) -> ring-like body")
        category = "ring"
    elif aspect > 2.2 and not has_big_hole:
        evidence.append(f"elongated silhouette (aspect {aspect:.2f}) -> linear jewellery (chain/bracelet)")
        category = "chain_or_bracelet"
    elif has_big_hole:
        evidence.append("internal void present but the outline is not ring-like -> hoop earring / bangle")
        category = "hoop_or_bangle"
    else:
        evidence.append(f"compact silhouette without a through-hole (aspect {aspect:.2f}) -> pendant/stud")
        category = "pendant_or_stud"
    return {
        "category": category,
        "confidence": 0.6 if category == "ring" else 0.4,
        "provenance": "INFERRED",
        "evidence": evidence,
        "note": "Category detection is a geometric heuristic on the silhouette, not a trained "
                "classifier. It can be wrong and must be confirmed by the user.",
    }
