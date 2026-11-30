"""Image analysis and reconstruction scaffolding.

What this module actually does (measured, with OpenCV):

* loads JPEG/PNG/WebP/BMP/TIFF with EXIF orientation applied;
* segments the jewellery from the background;
* measures the silhouette: area, bounding box, circularity, symmetry, hole count and the
  largest interior hole (which is what distinguishes a ring from a pendant);
* detects round-ish stones with a Hough transform and measures their pixel diameter;
* estimates the metal tone from the foreground chroma (reported as a *tone*, never as an
  alloy: colour does not prove composition);
* calibrates pixels-per-millimetre from one user-supplied known dimension;
* emits a structured jewellery specification in which every field is tagged
  OBSERVED / MEASURED / USER_SUPPLIED / INFERRED / UNKNOWN.

What it does NOT do - and will not pretend to do
-----------------------------------------------
* It does not reconstruct hidden 3D surfaces from a single photograph. A single 2D image
  cannot uniquely determine 3D geometry, so the hidden side of the object is INFERRED by
  symmetry, and that inference is labelled as such.
* It does not run multi-view photogrammetry (COLMAP/SfM) in this environment; that needs
  a multi-view capture set and a long-running bundle adjustment. See docs/roadmap.md.
* It does not invent absolute sizes. Without a scale reference every metric length is
  UNKNOWN and the parametric model is built from the platform's default proportions,
  clearly marked INFERRED.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from ..evidence import Confidence, Evidence, Quant

SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}

CATEGORY_LABELS = {
    "ring": "Ring",
    "band": "Band / plain ring",
    "pendant": "Pendant",
    "earring": "Earring",
    "bracelet": "Bracelet / bangle",
    "necklace": "Necklace / chain",
    "brooch": "Brooch",
    "unknown": "Unclassified",
}


class ImageError(ValueError):
    pass


def load_image(path: str | Path) -> np.ndarray:
    p = Path(path)
    if p.suffix.lower() not in SUPPORTED_EXTENSIONS:
        raise ImageError(f"unsupported image type {p.suffix!r}; supported: {sorted(SUPPORTED_EXTENSIONS)}")
    data = np.fromfile(str(p), dtype=np.uint8)
    img = cv2.imdecode(data, cv2.IMREAD_UNCHANGED)
    if img is None:
        raise ImageError(f"could not decode {p.name}; the file may be corrupt or mislabelled")
    if img.ndim == 2:
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    if img.shape[2] == 4:
        img = cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)
    # honour EXIF rotation so downstream pixel measurements are not silently wrong
    try:
        from PIL import Image, ImageOps
        with Image.open(str(p)) as pil:
            fixed = ImageOps.exif_transpose(pil).convert("RGB")
            img = cv2.cvtColor(np.asarray(fixed), cv2.COLOR_RGB2BGR)
    except Exception:
        pass
    return img


# ---------------------------------------------------------------------------
# segmentation
# ---------------------------------------------------------------------------

def segment_foreground(img: np.ndarray) -> tuple[np.ndarray, dict]:
    """Return a binary mask of the jewellery and diagnostics on how it was obtained."""
    h, w = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    blur = cv2.GaussianBlur(gray, (5, 5), 0)

    # Is the product shot on a plain background? Measure border statistics.
    border = np.concatenate([blur[0, :], blur[-1, :], blur[:, 0], blur[:, -1]])
    border_std = float(np.std(border))
    border_mean = float(np.mean(border))

    method = ""
    mask = None
    if border_std < 12.0:
        # uniform backdrop: threshold away from the border colour
        diff = np.abs(blur.astype(np.int16) - int(border_mean))
        _, mask = cv2.threshold(diff.astype(np.uint8), 18, 255, cv2.THRESH_BINARY)
        method = "backdrop_distance_threshold"
    else:
        # cluttered background: Otsu on saturation+value contrast
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        sat = hsv[:, :, 1]
        _, m_sat = cv2.threshold(sat, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        _, m_val = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        mask = cv2.bitwise_or(m_sat, m_val)
        method = "otsu_saturation_value"

    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel, iterations=2)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel, iterations=1)

    # keep the largest connected component (plus any component > 8% of its area)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    if n <= 1:
        raise ImageError("no foreground object found; the image may be empty or the "
                         "background may be the same tone as the jewellery")
    areas = stats[1:, cv2.CC_STAT_AREA]
    biggest = int(np.argmax(areas)) + 1
    keep = labels == biggest
    for k in range(1, n):
        if k != biggest and stats[k, cv2.CC_STAT_AREA] > 0.08 * stats[biggest, cv2.CC_STAT_AREA]:
            keep |= labels == k
    mask = (keep.astype(np.uint8)) * 255

    return mask, {
        "method": method,
        "border_std": round(border_std, 2),
        "border_mean_gray": round(border_mean, 2),
        "background_uniform": bool(border_std < 12.0),
        "image_size_px": [int(w), int(h)],
        "foreground_fraction": round(float((mask > 0).mean()), 4),
    }


# ---------------------------------------------------------------------------
# silhouette analysis
# ---------------------------------------------------------------------------

def analyse_silhouette(mask: np.ndarray) -> dict:
    contours, hierarchy = cv2.findContours(mask, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    if not contours:
        raise ImageError("silhouette analysis found no contour")
    outer_idx = max(
        (i for i in range(len(contours)) if hierarchy[0][i][3] == -1),
        key=lambda i: cv2.contourArea(contours[i]),
    )
    outer = contours[outer_idx]
    area = float(cv2.contourArea(outer))
    x, y, bw, bh = cv2.boundingRect(outer)
    perim = float(cv2.arcLength(outer, True))
    circularity = (4 * math.pi * area / perim ** 2) if perim else 0.0

    # interior holes = child contours of the outer contour
    holes = []
    for i in range(len(contours)):
        if hierarchy[0][i][3] == outer_idx:
            ha = float(cv2.contourArea(contours[i]))
            if ha > 0.01 * area:
                hx, hy, hw, hh = cv2.boundingRect(contours[i])
                (_, _), hr = cv2.minEnclosingCircle(contours[i])
                holes.append({
                    "area_px2": round(ha, 1),
                    "area_fraction": round(ha / area, 4),
                    "bbox_px": [int(hx), int(hy), int(hw), int(hh)],
                    "equivalent_diameter_px": round(2 * math.sqrt(ha / math.pi), 2),
                    "enclosing_radius_px": round(float(hr), 2),
                    "roundness": round(
                        4 * math.pi * ha / max(cv2.arcLength(contours[i], True) ** 2, 1e-9), 3),
                })
    holes.sort(key=lambda h: -h["area_px2"])

    moments = cv2.moments(outer)
    cx = moments["m10"] / moments["m00"] if moments["m00"] else x + bw / 2
    cy = moments["m01"] / moments["m00"] if moments["m00"] else y + bh / 2

    # mirror symmetry score about the vertical axis through the centroid
    flip = cv2.flip(mask, 1)
    inter = float((mask & flip).sum())
    union = float((mask | flip).sum())
    symmetry_iou = inter / union if union else 0.0

    return {
        "area_px2": round(area, 1),
        "bbox_px": [int(x), int(y), int(bw), int(bh)],
        "aspect_ratio": round(bw / bh, 3) if bh else None,
        "perimeter_px": round(perim, 1),
        "circularity": round(circularity, 3),
        "centroid_px": [round(float(cx), 2), round(float(cy), 2)],
        "holes": holes,
        "largest_hole_area_fraction": holes[0]["area_fraction"] if holes else 0.0,
        "horizontal_symmetry_iou": round(symmetry_iou, 3),
    }


def estimate_metal_tone(img: np.ndarray, mask: np.ndarray) -> dict:
    """Estimate the *appearance* of the metal.

    Reported as a tone (yellow, rose, white, blackened) with a hue distribution. This is
    explicitly NOT an alloy identification: an 18K yellow appearance does not prove the
    alloy contains a particular composition.
    """
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    sel = mask > 0
    val_full = hsv[:, :, 2].astype(float)
    hue = hsv[:, :, 0][sel].astype(float)
    sat = hsv[:, :, 1][sel].astype(float)
    val = hsv[:, :, 2][sel].astype(float)
    if len(hue) == 0:
        return {"available": False}
    # Classify on ALL foreground pixels. Selecting only the brightest pixels (an earlier
    # attempt) picks up white antialiasing and mislabels yellow gold as silver, because
    # HSV "value" is the max channel and a saturated yellow has a high max channel too.
    med_h, med_s, med_v = float(np.median(hue)), float(np.median(sat)), float(np.median(val))
    desaturated_fraction = float((sat < 26).mean())
    # OpenCV hue is 0..179 (degrees/2)
    hue_deg = med_h * 2
    if med_v < 55:
        tone = "blackened / dark"
    elif desaturated_fraction > 0.45:
        tone = "white / silver tone"
    elif 30 <= hue_deg <= 52 and med_s > 60:
        tone = "yellow gold tone"          # 18K yellow sits near 36-44 deg here
    elif 5 <= hue_deg < 30 and med_s > 60:
        tone = "rose / copper gold tone"
    elif 52 < hue_deg <= 68:
        tone = "green gold tone"
    elif med_s > 60:
        tone = "warm metal tone (indeterminate alloy)"
    else:
        tone = "indeterminate"
    highlight_fraction = float(((val_full > 245) & sel).sum() / max(sel.sum(), 1))
    return {
        "available": True,
        "median_hue_deg": round(hue_deg, 1),
        "median_saturation": round(med_s, 1),
        "median_value": round(med_v, 1),
        "desaturated_fraction": round(desaturated_fraction, 4),
        "tone": tone,
        "specular_highlight_fraction": round(highlight_fraction, 4),
        "evidence": Evidence.OBSERVED.value,
        "confidence": Confidence.MEDIUM.value,
        "caveat": "appearance only. Metal tone never identifies alloy composition; "
                  "lighting and white balance change it substantially.",
    }


def _analyse_band(img: np.ndarray, mask: np.ndarray, sil: dict) -> dict:
    """Analyse the annular band region separately from the finger opening.

    A face-on photo of a ring is an annulus with a stone on one side. The bore is a huge
    perfect circle, so a global Hough transform always locks onto it and never sees the
    stone (measured: 5 large circles found, 0 stones). Splitting the foreground into the
    *band annulus* and everything else makes the stone the dominant circular structure.
    """
    h, w = mask.shape
    outer = max(sil["bbox_px"][2], sil["bbox_px"][3]) / 2.0
    cx, cy = sil["centroid_px"]
    bore_r = None
    if sil["holes"]:
        bore_r = sil["holes"][0]["equivalent_diameter_px"] / 2.0
    ys, xs = np.mgrid[0:h, 0:w]
    fg = mask > 0
    # The ring centroid is offset toward the side carrying the head, so classifying by
    # radius from the centroid cannot separate the stone from the band. Build the ideal
    # annulus about the BORE CENTRE and take the symmetric difference of the foreground
    # with it: protrusions (head, stone, prongs) remain.
    sym_h, sym_w = mask.shape
    bore_cx, bore_cy = sym_w / 2.0, sym_h / 2.0
    if sil["holes"] and sil["holes"][0].get("bbox_px"):
        hx, hy, hw, hh = sil["holes"][0]["bbox_px"]
        bore_cx, bore_cy = hx + hw / 2.0, hy + hh / 2.0
    rr2 = np.hypot(xs - bore_cx, ys - bore_cy)
    inner_edge = bore_r * 1.02 if bore_r else 0.0
    # The ideal outer radius is the MEDIAN foreground radius measured from the bore
    # centre. Using the bounding-box radius instead lets a stone that sits on top of the
    # ring inflate the "ideal" annulus until it swallows the stone (measured: a stone at
    # 165 px from the bore centre was classified as band).
    fg_radii = rr2[fg]
    outer_edge = float(np.median(fg_radii)) * 1.06 if fg_radii.size else outer * 1.10
    ideal_annulus = (rr2 >= inner_edge) & (rr2 <= outer_edge)
    extra = fg & ~ideal_annulus
    band = fg & ideal_annulus
    areas = {"band_annulus_fraction": round(float(band.sum() / max(fg.sum(), 1)), 4),
             "non_band_fraction": round(float(extra.sum() / max(fg.sum(), 1)), 4),
             "ideal_outer_radius_px": round(outer_edge, 2),
             "bore_radius_px": round(bore_r, 2) if bore_r else None}
    # keep only sizeable blobs outside the band (stone, head, prongs)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(extra.astype(np.uint8), connectivity=8)
    keep = np.zeros_like(extra, dtype=bool)
    min_area = max(30, int(0.004 * fg.sum()))
    for k in range(1, n):
        if stats[k, cv2.CC_STAT_AREA] >= min_area:
            keep |= labels == k
    return {"band_mask": band, "extra_mask": keep, "stats": areas}


def detect_stones(img: np.ndarray, mask: np.ndarray, sil: dict | None = None) -> dict:
    """Detect round stones, excluding the finger opening and the plain band.

    A face-on ring photo is an annulus with a stone on one side. Naive circle detection
    fails in two opposite ways, both measured on a controlled synthetic test image with a
    known stone at (350, 155) r=26:

      * a global Hough sweep at a permissive accumulator returns the bore and dozens of
        tangential "circles" on the annulus, and the stone never ranks first;
      * rejecting every centre that is not outside the band annulus also throws the stone
        away, because a centre stone sits ON the band.

    The detector therefore uses positive evidence instead of a rejection rule: for a
    circular edge at radius r centred at (x, y), compute the fraction of its circumference
    that has a strong local gradient. Metal highlights are tangential arcs (low support);
    a stone's girdle is a complete circle (high support).
    """
    if sil is None:
        sil = analyse_silhouette(mask)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    smooth = cv2.GaussianBlur(gray, (7, 7), 1.6)
    gx = cv2.Sobel(smooth, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(smooth, cv2.CV_32F, 0, 1, ksize=3)
    gmag = cv2.magnitude(gx, gy)
    # strong-edge threshold from the image itself
    fg_mag = gmag[mask > 0]
    strong = float(np.percentile(fg_mag, 88)) if fg_mag.size else 60.0

    h, w = gray.shape
    # A stone cannot be wider than the shank is thick: physical upper bound on radius.
    band_thickness = max(4.0, (max(sil["bbox_px"][2], sil["bbox_px"][3]) / 2.0
                               - (sil["holes"][0]["equivalent_diameter_px"] / 2.0 if sil["holes"] else 0.0)))
    max_r = max(6, int(band_thickness * 0.62))
    min_r = max(4, int(min(h, w) * 0.006))

    pool: list[tuple[float, float, float]] = []
    for acc in (10, 14, 18, 22, 26, 30):
        cs = cv2.HoughCircles(smooth, cv2.HOUGH_GRADIENT, dp=1.2, minDist=6,
                              param1=110, param2=acc, minRadius=min_r, maxRadius=max_r)
        if cs is not None:
            for c in np.round(cs[0], 1):
                pool.append((float(c[0]), float(c[1]), float(c[2])))

    def support(x: float, y: float, r: float, n: int = 96) -> float:
        th = np.linspace(0, 2 * math.pi, n, endpoint=False)
        # sample slightly outside and inside r and take the larger gradient response
        vals = []
        for rr in (r * 0.94, r, r * 1.06):
            ex = np.clip((x + rr * np.cos(th)).astype(int), 0, w - 1)
            ey = np.clip((y + rr * np.sin(th)).astype(int), 0, h - 1)
            vals.append(gmag[ey, ex])
        v = np.max(np.stack(vals), axis=0)
        return float((v > strong).mean())

    # radius refinement: the Hough radius quantises, and the edge support falls off fast
    # off-centre on the true circumference, so each candidate radius is polished by a
    # local search before scoring (measured: support 0.66 at the true r, 0.42 at r-1.3 px)
    def refine_radius(x: float, y: float, r: float) -> float:
        best_r, best_s = r, -1.0
        for rr in (r - 1.5, r - 0.75, r, r + 0.75, r + 1.5):
            if rr < min_r or rr > max_r + 1:
                continue
            sc = support(x, y, rr)
            if sc > best_s:
                best_r, best_s = rr, sc
        return best_r

    pool = [(x, y, refine_radius(x, y, r)) for (x, y, r) in pool]
    scored = []
    for (x, y, r) in pool:
        if not (0 <= y < h and 0 <= x < w):
            continue
        # NOTE: the centre is deliberately NOT required to be inside the segmentation
        # mask. A bright diamond on a white backdrop is *excluded* by the backdrop
        # threshold (measured: mask[155,350]==0 for a real stone), so requiring mask
        # membership discarded the only true detection in the test set.
        sup = support(x, y, r)
        y0, y1 = max(0, int(y - r)), min(h, int(y + r))
        x0, x1 = max(0, int(x - r)), min(w, int(x + r))
        patch = gray[y0:y1, x0:x1]
        contrast = float(np.std(patch)) if patch.size else 0.0
        # interior facet structure: a stone has bright/dark variation inside the girdle
        scored.append({
            "centre_px": [round(x, 1), round(y, 1)],
            "radius_px": round(r, 1),
            "diameter_px": round(2 * r, 1),
            "circumference_edge_support": round(sup, 3),
            "interior_contrast": round(contrast, 2),
            "confidence": (Confidence.HIGH.value if sup > 0.62 and contrast > 10
                           else Confidence.MEDIUM.value if sup > 0.45
                           else Confidence.LOW.value),
        })

    # non-maximum suppression: keep the best-supported circle in each local neighbourhood
    scored.sort(key=lambda s: (-s["circumference_edge_support"], -s["diameter_px"]))
    kept = []
    for s in scored:
        # NMS must be radius-INDEPENDENT. Scaling the suppression radius with the circle
        # radius (an earlier version used 0.8*r) let a weak near-duplicate 20 px away
        # suppress the strongly supported true circle.
        if any(math.hypot(s["centre_px"][0] - k["centre_px"][0],
                          s["centre_px"][1] - k["centre_px"][1]) < 5.0
               for k in kept):
            continue
        kept.append(s)
    kept = [k for k in kept if k["circumference_edge_support"] >= 0.35][:12]
    return {
        "candidates": kept,
        "count": len(kept),
        "strong_edge_gradient": round(strong, 2),
        "radius_bounds_px": [min_r, max_r],
        "method": "multi-threshold Hough sweep + circumference edge-support scoring + NMS",
        "caveat": "a fully circular engraved groove can out-score a dull stone; candidates "
                  "are proposals and must be confirmed by a human before becoming geometry",
    }


# ---------------------------------------------------------------------------
# calibration + category
# ---------------------------------------------------------------------------

def calibrate(known_length_mm: float, measured_px: float) -> dict:
    if measured_px <= 0:
        raise ValueError("measured pixel length must be positive")
    px_per_mm = measured_px / known_length_mm
    return {
        "px_per_mm": round(px_per_mm, 4),
        "mm_per_px": round(1.0 / px_per_mm, 6),
        "known_length_mm": known_length_mm,
        "measured_px": round(measured_px, 3),
        "evidence": Evidence.MEASURED.value,
        "confidence": Confidence.HIGH.value,
        "note": "calibration is only as good as the supplied reference dimension; "
                "perspective error is not corrected",
    }


def classify_category(sil: dict, stones: dict) -> dict:
    """Rule-based classification with the reasons stated.

    A ring is identified by a large interior hole whose roundness and area fraction match
    a finger opening. This is a geometric decision, not a classifier trained on images, so
    it is reported with explicit evidence and can be overridden by the user.
    """
    aspect = sil.get("aspect_ratio") or 1.0
    hole_frac = sil.get("largest_hole_area_fraction", 0.0)
    holes = sil.get("holes", [])
    main_hole = holes[0] if holes else None
    symmetric = sil.get("horizontal_symmetry_iou", 0.0)

    reasons = []
    category = "unknown"
    conf = Confidence.LOW

    if main_hole and hole_frac > 0.16:
        roundness = main_hole.get("roundness", 0.0)
        hole_d = main_hole["equivalent_diameter_px"]
        body_w = sil["bbox_px"][2]
        ratio = hole_d / body_w if body_w else 0
        reasons.append(f"interior void covers {hole_frac:.0%} of the silhouette")
        reasons.append(f"void roundness {roundness:.2f}, void/body width {ratio:.2f}")
        if ratio > 0.45:
            category = "ring"
            conf = Confidence.HIGH if (0.6 < aspect < 1.6 and ratio > 0.55) else Confidence.MEDIUM
            if conf is Confidence.MEDIUM:
                reasons.append("silhouette is asymmetric for a ring; the photo may be angled")
        else:
            category = "bangle" if ratio > 0.3 else "bracelet"
            conf = Confidence.LOW
    elif aspect > 1.7:
        # wide and flat: chain, necklace or bracelet laid out
        category = "necklace" if aspect > 3.0 else "bracelet"
        conf = Confidence.LOW
        reasons.append(f"wide aspect ratio {aspect:.2f} with no finger-sized void")
    elif sil.get("circularity", 0) > 0.55 and aspect < 1.45:
        category = "pendant" if stones.get("count", 0) else "earring"
        conf = Confidence.LOW
        reasons.append("compact, round silhouette without an interior void")
    else:
        reasons.append("no geometric signature matched a category confidently")

    if symmetric > 0.9:
        reasons.append(f"strong mirror symmetry ({symmetric:.2f}) suggests a face-on product shot")

    return {
        "category": category,
        "label": CATEGORY_LABELS.get(category, category),
        "confidence": conf.value,
        "reasons": reasons,
        "evidence": Evidence.INFERRED.value,
        "note": "geometric inference from one view; the user can override it and must "
                "confirm the category before a model is generated",
    }


# ---------------------------------------------------------------------------
# one-shot analysis
# ---------------------------------------------------------------------------

def analyse(path: str | Path, known_length_mm: float | None = None,
            known_length_ref: str = "inner_diameter") -> dict:
    img = load_image(path)
    mask, seg = segment_foreground(img)
    sil = analyse_silhouette(mask)
    tone = estimate_metal_tone(img, mask)
    stones = detect_stones(img, mask)
    category = classify_category(sil, stones)

    calibration = None
    measurements: dict[str, Any] = {}
    if known_length_mm:
        if known_length_ref == "inner_diameter" and sil["holes"]:
            ref_px = sil["holes"][0]["equivalent_diameter_px"]
            calibration = calibrate(known_length_mm, ref_px)
            calibration["reference_used"] = "largest interior void (finger opening)"
            mmpp = calibration["mm_per_px"]
            bw_px = sil["bbox_px"][3]
            measurements["outer_diameter_mm"] = Quant(
                round(sil["bbox_px"][2] * mmpp, 2), "mm", Evidence.MEASURED, Confidence.MEDIUM,
                "silhouette width x calibration; perspective not corrected")
            band_px = max(1.0, (sil["bbox_px"][3] - sil["holes"][0]["bbox_px"][3]) / 2.0)
            measurements["band_width_mm"] = Quant(
                round(band_px * mmpp, 2), "mm", Evidence.MEASURED, Confidence.LOW,
                "band width from the silhouette thickness; a single view underestimates it "
                "when the ring is tilted")
        else:
            raise ValueError(
                "no interior void was found to calibrate against; supply the ring's inner "
                "diameter or calibrate with a reference object of known length")
    else:
        measurements["outer_diameter_mm"] = Quant(None, "mm", Evidence.UNKNOWN, Confidence.LOW,
                                                  "no scale reference supplied")

    return {
        "source": str(path),
        "segmentation": seg,
        "silhouette": sil,
        "metal_tone": tone,
        "stones": stones,
        "category": category,
        "calibration": calibration,
        "measurements": {k: v.as_dict() for k, v in measurements.items()},
        "limits": [
            "single view only: hidden surfaces are not reconstructed",
            "no photogrammetry / SfM is performed",
            "perspective and lens distortion are not corrected",
            "stone detection cannot separate metal highlights from stones without human review",
        ],
    }


def visible_mask_png(path: str | Path, out_png: str | Path) -> dict:
    """Write the segmentation mask for visual audit (evidence of what the CV actually did)."""
    img = load_image(path)
    mask, seg = segment_foreground(img)
    overlay = img.copy()
    overlay[mask > 0] = (0.55 * overlay[mask > 0] + 0.45 * np.array([0, 210, 255])).astype(np.uint8)
    cv2.imwrite(str(out_png), overlay)
    return {"overlay": str(out_png), "segmentation": seg}
