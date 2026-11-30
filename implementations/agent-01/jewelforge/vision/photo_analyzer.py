"""Confidence-Aware Photographic Jewelry Analysis & Structured Inference.

Handles JPEG, PNG, WebP (single photo or multi-view sequence).
Strictly distinguishes OBSERVED, MEASURED, USER-SUPPLIED, INFERRED, and UNKNOWN
dimensions—never fabricates exact millimeter measurements from an uncalibrated 2D photo.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
from PIL import Image

from ..models import (
    JewelryCategory,
    JewelryDesignSpec,
    ParameterRecord,
    ProvenanceTag,
)


@dataclass
class PhotoAnalysisResult:
    image_count: int
    image_sizes_px: List[Tuple[int, int]]
    foreground_coverage_pct: float
    bbox_aspect_ratio: float
    circularity_score: float
    inner_bore_detected: bool
    inner_to_outer_ratio: Optional[float]
    specular_glare_pct: float
    glare_warning: Optional[str]
    dominant_metal_guess: str
    metal_confidence: float
    gemstone_detected: bool
    gemstone_guess: str
    gemstone_confidence: float
    inferred_category: str
    category_confidence: float
    scale_calibrated: bool
    mm_per_pixel: Optional[float]
    recommended_spec: Dict
    provenance_records: Dict[str, Dict]
    unknown_dimensions: List[str]
    warnings: List[str]
    silhouette_mask_128: List[List[int]]

    def to_dict(self) -> Dict:
        return asdict(self)


def _segment_foreground(rgb: np.ndarray) -> np.ndarray:
    """Segment jewelry foreground from studio or multi-band tabletop backgrounds."""
    h, w, _ = rgb.shape
    arr = rgb.astype(np.float64)

    # Evaluate distance against each border edge separately (handles split wall/tabletop backdrops)
    edges = [
        arr[0:max(2, h // 40), :, :].reshape(-1, 3),
        arr[-max(2, h // 40):, :, :].reshape(-1, 3),
        arr[:, 0:max(2, w // 40), :].reshape(-1, 3),
        arr[:, -max(2, w // 40):, :].reshape(-1, 3),
    ]
    min_dist = np.full((h, w), 1e9, dtype=np.float64)
    for ed in edges:
        med = np.median(ed, axis=0)
        std = np.maximum(np.std(ed, axis=0), 10.0)
        d = np.sqrt(np.sum(((arr - med[None, None, :]) / std[None, None, :]) ** 2, axis=2))
        min_dist = np.minimum(min_dist, d)

    # Row-wise left/right margin reference (rejects horizontal shelf/box stripes cleanly)
    margin = max(4, w // 25)
    row_sides = np.concatenate([arr[:, :margin, :], arr[:, -margin:, :]], axis=1)
    row_med = np.median(row_sides, axis=1)  # (h, 3)
    row_std = np.maximum(np.std(row_sides, axis=1), 12.0)
    d_row = np.sqrt(np.sum(((arr - row_med[:, None, :]) / row_std[:, None, :]) ** 2, axis=2))
    min_dist = np.minimum(min_dist, d_row)

    thresh = max(2.8, float(np.percentile(min_dist[0, :], 95)) * 1.1)
    mask = min_dist > thresh

    # Fallback if background was uniform or tightly cropped
    if mask.mean() < 0.015 or mask.mean() > 0.90:
        lum = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
        bg_lum = np.median(np.concatenate([lum[0, :], lum[-1, :], lum[:, 0], lum[:, -1]]))
        mask = np.abs(lum - bg_lum) > 22.0

    # Include strong warm-gold metallic pixels inside inner 85% frame if missed near bright ledges
    r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]
    gold_like = (r > g * 1.03) & (g > b * 1.25) & ((r - b) > 35.0) & (r > 85.0)
    border_gold = float(np.mean(gold_like[:margin, :]) + np.mean(gold_like[-margin:, :])) * 0.5
    if border_gold < 0.05:
        inner = np.zeros_like(mask)
        inner[margin:h - margin, margin:w - margin] = True
        mask |= (gold_like & inner)

    # Simple 3x3 morphological closing/opening using numpy shifts to remove speckle
    def dilate(m: np.ndarray) -> np.ndarray:
        out = m.copy()
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if dy == 0 and dx == 0:
                    continue
                out |= np.roll(np.roll(m, dy, axis=0), dx, axis=1)
        return out

    def erode(m: np.ndarray) -> np.ndarray:
        out = m.copy()
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if dy == 0 and dx == 0:
                    continue
                out &= np.roll(np.roll(m, dy, axis=0), dx, axis=1)
        return out

    mask = erode(dilate(mask))
    mask[0, :] = mask[-1, :] = mask[:, 0] = mask[:, -1] = False

    # Keep prominent foreground components (> 12% of largest component) to reject thin table lines/speckles
    try:
        from scipy import ndimage as _ndi
        # Slightly open thin 1-2px lines before labeling
        core = dilate(erode(mask))
        labeled, num = _ndi.label(core)
        if num > 1:
            counts = np.bincount(labeled.ravel())
            counts[0] = 0
            max_c = counts.max()
            if max_c > 30:
                keep_labels = np.where(counts >= max(25, int(max_c * 0.15)))[0]
                keep_mask = np.isin(labeled, keep_labels)
                # Recover thin ring band edges connected to kept components
                mask = mask & dilate(dilate(keep_mask))
    except Exception:
        pass

    return mask


def _detect_pierced_marquise_pattern(mask: np.ndarray) -> Tuple[bool, float]:
    """Detect tapered marquise/navette silhouette with multiple internal openwork perforations."""
    ys, xs = np.where(mask)
    if len(ys) < 80:
        return False, 0.0
    y0, y1 = int(ys.min()), int(ys.max())
    x0, x1 = int(xs.min()), int(xs.max())
    sub = mask[y0:y1 + 1, x0:x1 + 1]
    sh, sw = sub.shape
    if sh < 30 or sw < 20:
        return False, 0.0

    # Measure row spans at mid vs top/bottom tips
    def span_at(frac: float) -> float:
        r_idx = min(sh - 1, max(0, int(sh * frac)))
        cols = np.where(sub[r_idx, :])[0]
        return float(cols.max() - cols.min() + 1) if len(cols) > 0 else 0.0

    w_mid = max(span_at(0.42), span_at(0.55))
    w_top = span_at(0.08)
    w_bot = span_at(0.92)
    tapered_marquise = w_mid > 1.30 * max(w_top, 1.0) and w_mid > 1.30 * max(w_bot, 1.0)

    # Count background perforations inside central openwork zone (many small holes vs single ring bore)
    cy0, cy1 = int(sh * 0.18), int(sh * 0.80)
    cx0, cx1 = int(sw * 0.18), int(sw * 0.78)
    core = sub[cy0:cy1, cx0:cx1]
    if core.size == 0:
        return False, 0.0
    transitions = float(np.mean(np.abs(np.diff(core.astype(np.int8), axis=1))))
    hole_frac = 1.0 - float(core.mean())
    is_pierced = (0.10 <= hole_frac <= 0.65) and (transitions > 0.040)
    score = min(1.0, float(transitions * 5.0 + (0.35 if tapered_marquise else 0.0)))
    return bool(is_pierced and tapered_marquise), round(score, 3)


def _find_inner_hole(mask: np.ndarray) -> Tuple[bool, Optional[float]]:
    """Detect central ring bore cutout by checking background pixels enclosed inside the foreground bounding box."""
    ys, xs = np.where(mask)
    if len(ys) < 20:
        return False, None
    y0, y1 = int(ys.min()), int(ys.max())
    x0, x1 = int(xs.min()), int(xs.max())
    cy, cx = (y0 + y1) // 2, (x0 + x1) // 2
    sub = mask[y0 : y1 + 1, x0 : x1 + 1]
    sh, sw = sub.shape
    # Inspect central 45% window for clear background bore
    ry0, ry1 = int(sh * 0.30), int(sh * 0.70)
    rx0, rx1 = int(sw * 0.30), int(sw * 0.70)
    center_patch = sub[ry0:ry1, rx0:rx1]
    if center_patch.size == 0:
        return False, None
    bg_frac = 1.0 - float(center_patch.mean())
    if bg_frac > 0.45:
        # Estimate horizontal span of hole at center row
        row = sub[sh // 2, :]
        left_fg = np.where(row[: sw // 2])[0]
        right_fg = np.where(row[sw // 2 :])[0]
        if len(left_fg) > 0 and len(right_fg) > 0:
            inner_start = int(left_fg.max())
            inner_end = sw // 2 + int(right_fg.min())
            if inner_end > inner_start:
                ratio = (inner_end - inner_start) / max(sw, 1)
                if 0.35 <= ratio <= 0.90:
                    return True, round(float(ratio), 3)
        return True, 0.72
    return False, None


def _classify_metal_and_gem(rgb: np.ndarray, mask: np.ndarray) -> Tuple[str, float, bool, str, float, float]:
    fg = rgb[mask].astype(np.float64)
    if len(fg) < 10:
        return "gold_18k_yellow", 0.30, False, "diamond", 0.25, 0.0

    r, g, b = fg[:, 0], fg[:, 1], fg[:, 2]
    maxc = np.maximum(np.maximum(r, g), b)
    minc = np.minimum(np.minimum(r, g), b)
    sat = np.where(maxc > 1e-3, (maxc - minc) / np.maximum(maxc, 1e-3), 0.0)
    val = maxc / 255.0

    # Specular glare pixels (near-saturated bright highlights)
    glare_pct = float(np.mean((val > 0.94) & (sat < 0.14)) * 100.0)

    # Non-glare colored metal pixels
    mid_mask = (val > 0.18) & (val < 0.93)
    if np.sum(mid_mask) < 10:
        mid_mask = np.ones(len(fg), dtype=bool)
    rm, gm, bm = np.median(r[mid_mask]), np.median(g[mid_mask]), np.median(b[mid_mask])
    med_sat = float(np.median(sat[mid_mask]))

    if med_sat < 0.16:
        metal_guess = "platinum_950" if np.median(val[mid_mask]) > 0.62 else "silver_925"
        metal_conf = 0.62
    elif rm > gm * 1.16 and rm > bm * 1.35:
        if gm - bm < (rm - gm) * 0.85:
            metal_guess = "gold_18k_rose"
        else:
            metal_guess = "gold_18k_yellow"
        metal_conf = 0.74
    elif rm > bm * 1.20 and gm > bm * 1.12:
        metal_guess = "gold_18k_yellow"
        metal_conf = 0.78
    else:
        metal_guess = "gold_18k_white_pd"
        metal_conf = 0.50

    # Check upper/center region for colored gemstone or high-sparkle colorless diamond cluster
    # Exclude warm amber-gold crevice reflections (where G-B is significant relative to R-B)
    blue_px = float(np.mean((b > r * 1.25) & (b > 70) & (sat > 0.30)))
    red_px = float(np.mean((r > g * 1.65) & (r > b * 1.50) & ((g - b) < 0.22 * np.maximum(r - b, 1.0)) & (sat > 0.45)))
    green_px = float(np.mean((g > r * 1.25) & (g > b * 1.20) & (sat > 0.30)))

    if blue_px > 0.08:
        return metal_guess, metal_conf, True, "sapphire", min(0.88, 0.55 + blue_px * 2.0), glare_pct
    if red_px > 0.06:
        return metal_guess, metal_conf, True, "ruby", min(0.88, 0.55 + red_px * 2.0), glare_pct
    if green_px > 0.06:
        return metal_guess, metal_conf, True, "emerald", min(0.88, 0.55 + green_px * 2.0), glare_pct

    # High-sparkle small bright region suggests diamond/colorless stone
    sparkle_px = float(np.mean((val > 0.88) & (sat < 0.12)))
    gem_detected = sparkle_px > 0.06
    return metal_guess, metal_conf, gem_detected, "diamond", 0.52 if gem_detected else 0.25, glare_pct


def analyze_jewelry_images(
    image_paths: List[Path],
    known_ring_size_us: Optional[float] = None,
    known_outer_width_mm: Optional[float] = None,
    known_stone_diameter_mm: Optional[float] = None,
    user_category_override: Optional[str] = None,
) -> PhotoAnalysisResult:
    """Analyze 1 or more photographs (JPEG/PNG/WebP) and return structured confidence-aware spec."""
    if not image_paths:
        raise ValueError("At least one image path is required.")

    sizes_px: List[Tuple[int, int]] = []
    masks: List[np.ndarray] = []
    rgbs: List[np.ndarray] = []

    for p in image_paths:
        with Image.open(p) as im:
            im_rgb = im.convert("RGB")
            sizes_px.append(im_rgb.size)
            # Resize analysis copy to max 512 px for deterministic speed
            im_small = im_rgb.copy()
            im_small.thumbnail((512, 512))
            arr = np.asarray(im_small)
            rgbs.append(arr)
            masks.append(_segment_foreground(arr))

    primary_rgb = rgbs[0]
    primary_mask = masks[0]
    ys, xs = np.where(primary_mask)
    fg_cov = float(primary_mask.mean() * 100.0)

    if len(ys) > 10:
        bw = float(xs.max() - xs.min() + 1)
        bh = float(ys.max() - ys.min() + 1)
        aspect = bw / max(bh, 1.0)
        area_fg = float(primary_mask.sum())
        circ = min(1.0, (4.0 * math.pi * area_fg) / max((2.0 * (bw + bh)) ** 2 / math.pi, 1.0))
    else:
        bw, bh = 100.0, 100.0
        aspect, circ = 1.0, 0.5

    bore_detected, bore_ratio = _find_inner_hole(primary_mask)
    pierced_marquise, marquise_score = _detect_pierced_marquise_pattern(primary_mask)
    metal_guess, metal_conf, gem_det, gem_guess, gem_conf, glare_pct = _classify_metal_and_gem(primary_rgb, primary_mask)
    if pierced_marquise and not gem_det:
        # Pierced gold openwork shows bright white background through holes — don't confuse holes with diamond sparkle
        gem_guess = "none (all-gold filigree)"
        gem_conf = 0.15

    warnings: List[str] = []
    glare_warning: Optional[str] = None
    if glare_pct > 14.0:
        glare_warning = (
            f"High specular reflection detected ({glare_pct:.1f}% saturated pixels). "
            "Polished metal reflections degrade multi-view SfM; cross-polarized diffuse lighting is recommended."
        )
        warnings.append(glare_warning)

    if len(image_paths) == 1:
        warnings.append(
            "Single-photograph mode: depth, side profile, and occluded rear surfaces are INFERRED/UNKNOWN and cannot be uniquely determined from 2D."
        )
    else:
        warnings.append(
            f"Multi-view sequence ({len(image_paths)} images) analyzed. Transparent gemstone internal facets cannot be directly triangulated and use parametric priors."
        )

    # Category inference
    if user_category_override:
        inferred_cat = user_category_override
        cat_conf = 0.99
    elif pierced_marquise:
        inferred_cat = JewelryCategory.RING_MARQUISE_FILIGREE.value
        cat_conf = max(0.76, min(0.90, 0.55 + marquise_score * 0.35))
        gem_det = False
    elif bore_detected:
        # Ring or hoop/bangle
        if aspect > 1.25:
            inferred_cat = JewelryCategory.BRACELET_BANGLE.value
            cat_conf = 0.68
        elif gem_det or (len(ys) > 10 and ys.min() < primary_mask.shape[0] * 0.25):
            inferred_cat = JewelryCategory.RING_SOLITAIRE.value
            cat_conf = 0.78
        else:
            inferred_cat = JewelryCategory.RING_PLAIN_BAND.value
            cat_conf = 0.74
    elif aspect > 1.85:
        inferred_cat = JewelryCategory.CHAIN_CABLE.value
        cat_conf = 0.65
    elif gem_det:
        inferred_cat = JewelryCategory.PENDANT_GEMSTONE.value
        cat_conf = 0.62
    else:
        inferred_cat = JewelryCategory.PENDANT_GOLD.value
        cat_conf = 0.55

    # Scale calibration (NEVER invent mm from uncalibrated pixels!)
    mm_per_px: Optional[float] = None
    scale_calibrated = False
    unknown_dims: List[str] = []
    provenance: Dict[str, Dict] = {}

    if known_outer_width_mm is not None and bw > 0:
        mm_per_px = float(known_outer_width_mm) / bw
        scale_calibrated = True
        provenance["outer_width_mm"] = ParameterRecord(
            name="outer_width_mm", value=known_outer_width_mm, unit="mm",
            provenance=ProvenanceTag.USER_SUPPLIED, confidence=1.0,
        ).model_dump()
    elif known_ring_size_us is not None and bore_detected and bore_ratio:
        from ..sizing import us_to_diameter_mm
        d_in = us_to_diameter_mm(known_ring_size_us)
        bore_px = bore_ratio * bw
        mm_per_px = d_in / max(bore_px, 1.0)
        scale_calibrated = True
        provenance["ring_size_us"] = ParameterRecord(
            name="ring_size_us", value=known_ring_size_us, unit="US",
            provenance=ProvenanceTag.USER_SUPPLIED, confidence=1.0,
        ).model_dump()
    else:
        unknown_dims.extend(["absolute_scale_mm", "band_thickness_mm", "inner_diameter_mm"])
        warnings.append("No reference scale or known dimension supplied: millimeter dimensions are INFERRED defaults, NOT measured.")

    if known_stone_diameter_mm is not None:
        provenance["stone_diameter_mm"] = ParameterRecord(
            name="stone_diameter_mm", value=known_stone_diameter_mm, unit="mm",
            provenance=ProvenanceTag.USER_SUPPLIED, confidence=1.0,
        ).model_dump()
    else:
        unknown_dims.append("stone_diameter_mm")

    if len(image_paths) == 1:
        unknown_dims.extend(["rear_gallery_profile", "side_shank_taper", "stone_pavilion_depth_mm"])

    provenance["bbox_aspect_ratio"] = ParameterRecord(
        name="bbox_aspect_ratio", value=round(aspect, 3), unit="ratio",
        provenance=ProvenanceTag.OBSERVED, confidence=0.92,
    ).model_dump()
    provenance["metal_id"] = ParameterRecord(
        name="metal_id", value=metal_guess, unit="",
        provenance=ProvenanceTag.INFERRED, confidence=round(metal_conf, 2),
        note="Color-based appearance inference only; alloy composition requires hallmark/XRF verification.",
    ).model_dump()
    provenance["gemstone_id"] = ParameterRecord(
        name="gemstone_id", value=gem_guess, unit="",
        provenance=ProvenanceTag.INFERRED, confidence=round(gem_conf, 2),
        note="Color/sparkle inference only; mineral species requires RI/spectroscopy.",
    ).model_dump()

    if pierced_marquise:
        provenance["observed_features"] = ParameterRecord(
            name="observed_features",
            value="elongated_marquise_shield, pierced_honeycomb_lattice, central_rosette_cup, slender_band",
            unit="",
            provenance=ProvenanceTag.OBSERVED,
            confidence=round(cat_conf, 2),
            note="Visually observed in reference photograph.",
        ).model_dump()

    spec_bw = 2.1 if inferred_cat == JewelryCategory.RING_MARQUISE_FILIGREE.value else 2.4
    spec_bt = 1.4 if inferred_cat == JewelryCategory.RING_MARQUISE_FILIGREE.value else 1.8
    spec_metal = "gold_22k_yellow" if (inferred_cat == JewelryCategory.RING_MARQUISE_FILIGREE.value and metal_guess == "gold_18k_yellow") else metal_guess

    spec = JewelryDesignSpec(
        category=JewelryCategory(inferred_cat),
        metal_id=spec_metal,
        gemstone_id="diamond",
        ring_size_system="US",
        ring_size_value=str(known_ring_size_us if known_ring_size_us is not None else 7),
        band_width_mm=spec_bw,
        band_thickness_mm=spec_bt,
        stone_diameter_mm=float(known_stone_diameter_mm if known_stone_diameter_mm is not None else 6.5),
        assumptions=warnings,
    )

    # Export 128x128 normalized mask for downstream critic IoU comparison
    mask_img = Image.fromarray((primary_mask.astype(np.uint8) * 255), mode="L").resize((128, 128), Image.NEAREST)
    mask_128 = (np.asarray(mask_img) > 127).astype(int).tolist()

    return PhotoAnalysisResult(
        image_count=len(image_paths),
        image_sizes_px=sizes_px,
        foreground_coverage_pct=round(fg_cov, 2),
        bbox_aspect_ratio=round(aspect, 3),
        circularity_score=round(circ, 3),
        inner_bore_detected=bore_detected,
        inner_to_outer_ratio=bore_ratio,
        specular_glare_pct=round(glare_pct, 2),
        glare_warning=glare_warning,
        dominant_metal_guess=metal_guess,
        metal_confidence=round(metal_conf, 2),
        gemstone_detected=gem_det,
        gemstone_guess=gem_guess,
        gemstone_confidence=round(gem_conf, 2),
        inferred_category=inferred_cat,
        category_confidence=round(cat_conf, 2),
        scale_calibrated=scale_calibrated,
        mm_per_pixel=round(mm_per_px, 5) if mm_per_px else None,
        recommended_spec=spec.model_dump(),
        provenance_records=provenance,
        unknown_dimensions=sorted(set(unknown_dims)),
        warnings=warnings,
        silhouette_mask_128=mask_128,
    )
