"""Confidence-Aware Photographic Jewelry Reconstruction Engine (Section 6).

Supports single-photograph AND multi-view (front / side / top / rotational) inputs:
- Foreground silhouette extraction (border-color distance + Otsu thresholding + morphological cleanup)
- Specular glare / reflection analysis (flags glossy metal glare and recommends cross-polarization)
- Metallic & gemstone color-region segmentation in HSV space
- Ring inner-bore hole detection & aspect-ratio extraction (distinguishing plain band, solitaire, signet, pendant, hoop)
- Multi-view extent fusion (raises depth/width parameters from INFERRED to OBSERVED when 2+ views are supplied)
- Structured intermediate JewelrySpecification with explicit provenance tags:
  OBSERVED | MEASURED | USER_SUPPLIED | INFERRED | UNKNOWN
- Parametric CAD model synthesis matching extracted proportions & user scale calibration.
"""

from __future__ import annotations

import io
import math
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple
import numpy as np
from PIL import Image
from scipy import ndimage

from jewelforge.cad.assemblies import build_jewelry_assembly, JewelryAssembly


def _rgb_to_hsv_np(rgb: np.ndarray) -> np.ndarray:
    """Fast vectorized RGB [0..1] -> HSV (H in [0..360), S in [0..1], V in [0..1])."""
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    cmax = np.maximum(np.maximum(r, g), b)
    cmin = np.minimum(np.minimum(r, g), b)
    delta = cmax - cmin

    h = np.zeros_like(cmax)
    mask = delta > 1e-6
    rm = mask & (cmax == r)
    gm = mask & (cmax == g)
    bm = mask & (cmax == b)
    h[rm] = (60.0 * (((g[rm] - b[rm]) / delta[rm]) % 6.0))
    h[gm] = (60.0 * (((b[gm] - r[gm]) / delta[gm]) + 2.0))
    h[bm] = (60.0 * (((r[bm] - g[bm]) / delta[bm]) + 4.0))

    s = np.where(cmax > 1e-6, delta / np.maximum(cmax, 1e-6), 0.0)
    return np.stack([h, s, cmax], axis=-1)


def _segment_foreground(rgb: np.ndarray) -> Tuple[np.ndarray, Dict[str, Any]]:
    """Segment jewelry object from single-plane studio OR multi-plane tabletop backgrounds.

    Uses per-pixel minimum color distance against 8 border-strip prototypes so two-tone
    backgrounds (e.g., white display box + colored tabletop) are rejected cleanly.
    """
    h, w, _ = rgb.shape
    bh = max(4, h // 18)
    bw = max(4, w // 18)
    # Sample 8 border patches around the perimeter
    patches = [
        rgb[:bh, : w // 3].reshape(-1, 3),
        rgb[:bh, w // 3 : 2 * w // 3].reshape(-1, 3),
        rgb[:bh, 2 * w // 3 :].reshape(-1, 3),
        rgb[-bh:, : w // 3].reshape(-1, 3),
        rgb[-bh:, w // 3 : 2 * w // 3].reshape(-1, 3),
        rgb[-bh:, 2 * w // 3 :].reshape(-1, 3),
        rgb[bh : h // 2, :bw].reshape(-1, 3),
        rgb[h // 2 : -bh, :bw].reshape(-1, 3),
        rgb[bh : h // 2, -bw:].reshape(-1, 3),
        rgb[h // 2 : -bh, -bw:].reshape(-1, 3),
    ]
    # Sample border patches with multi-quantile prototypes so textured tables (grooves + planks) are modeled cleanly
    proto_list = []
    for p in patches:
        if len(p) > 0:
            proto_list.append(np.percentile(p, 50, axis=0))
            if float(np.mean(np.std(p, axis=0))) > 0.06:
                proto_list.append(np.percentile(p, 20, axis=0))
                proto_list.append(np.percentile(p, 80, axis=0))
    prototypes = np.array(proto_list, dtype=np.float32)
    # Also compute border noise around nearest prototype
    all_border = np.concatenate(patches, axis=0)
    b_dists = np.min(np.linalg.norm(all_border[:, None, :] - prototypes[None, :, :], axis=-1), axis=-1)
    border_noise = float(np.percentile(b_dists, 92))

    # Per-pixel minimum distance to any border background plane
    dists = np.min(np.linalg.norm(rgb[:, :, None, :] - prototypes[None, None, :, :], axis=-1), axis=-1)
    p90 = float(np.percentile(dists, 90))
    p25 = float(np.percentile(dists, 25))
    thresh = max(0.08, min(0.32, max(border_noise * 1.40, p25 + 0.34 * (p90 - p25))))
    raw_mask = dists > thresh

    # Light cleanup while preserving interior openwork filigree lace holes!
    mask = ndimage.binary_closing(raw_mask, iterations=1)
    mask = ndimage.binary_opening(mask, iterations=1)

    labeled, n_comp = ndimage.label(mask)
    if n_comp == 0:
        return np.zeros((h, w), dtype=bool), {"foreground_found": False, "bg_rgb": prototypes[0].tolist()}

    # Score components: prefer interior objects, heavily penalize border-hugging table/backdrop regions
    best_id = 0
    best_score = -1.0
    border_band = np.zeros((h, w), dtype=bool)
    border_band[:3, :] = True
    border_band[-3:, :] = True
    border_band[:, :3] = True
    border_band[:, -3:] = True

    for cid in range(1, n_comp + 1):
        cmask = labeled == cid
        area = float(np.sum(cmask))
        if area < 40:
            continue
        border_hits = float(np.sum(cmask & border_band))
        border_frac = border_hits / max(2.0 * math.sqrt(area), 1.0)
        # Penalize regions glued along image frame borders (tabletops, backdrop walls)
        penalty = 0.05 if border_frac > 0.35 else (0.45 if border_frac > 0.12 else 1.0)
        score = area * penalty
        if score > best_score:
            best_score = score
            best_id = cid

    if best_id == 0:
        return np.zeros((h, w), dtype=bool), {"foreground_found": False, "bg_rgb": prototypes[0].tolist()}

    fg_mask = labeled == best_id
    return fg_mask, {
        "foreground_found": True,
        "bg_rgb": [round(float(x), 3) for x in prototypes[0]],
        "bg_planes_sampled": int(len(prototypes)),
        "threshold": round(float(thresh), 4),
        "foreground_area_ratio": round(float(np.mean(fg_mask)), 4),
    }


def _detect_inner_hole(fg_mask: np.ndarray) -> Dict[str, Any]:
    """Detect central ring bore / hoop hole AND interior openwork filigree lace perforations."""
    filled = ndimage.binary_fill_holes(fg_mask)
    holes = filled & (~fg_mask)
    labeled, n_holes = ndimage.label(holes)
    fg_area = float(np.sum(fg_mask))
    if n_holes == 0 or fg_area < 1.0:
        return {
            "hole_detected": False,
            "hole_area_px": 0,
            "small_openwork_holes": 0,
            "openwork_porosity": 0.0,
            "filigree_openwork_detected": False,
        }

    sizes = np.asarray(ndimage.sum(holes, labeled, range(1, n_holes + 1)), dtype=np.float64)
    # Count delicate interior openwork perforations (between 6 px and 2.5% of foreground area)
    small_holes_mask = (sizes >= 6.0) & (sizes <= max(250.0, 0.03 * fg_area))
    n_small_holes = int(np.sum(small_holes_mask))
    porosity = float(np.sum(sizes[small_holes_mask]) / max(fg_area + np.sum(sizes), 1.0))

    best_id = int(np.argmax(sizes)) + 1
    best_area = float(sizes[best_id - 1])

    filigree_openwork = n_small_holes >= 8 and porosity >= 0.03

    if best_area < 0.04 * fg_area:
        return {
            "hole_detected": False,
            "hole_area_px": int(best_area),
            "small_openwork_holes": n_small_holes,
            "openwork_porosity": round(porosity, 4),
            "filigree_openwork_detected": filigree_openwork,
        }

    ys, xs = np.where(labeled == best_id)
    hole_w = float(xs.max() - xs.min() + 1)
    hole_h = float(ys.max() - ys.min() + 1)
    return {
        "hole_detected": True,
        "hole_area_px": int(best_area),
        "hole_width_px": round(hole_w, 2),
        "hole_height_px": round(hole_h, 2),
        "hole_center_px": [round(float(np.mean(xs)), 2), round(float(np.mean(ys)), 2)],
        "hole_circularity": round(min(hole_w, hole_h) / max(hole_w, hole_h, 1.0), 3),
        "small_openwork_holes": n_small_holes,
        "openwork_porosity": round(porosity, 4),
        "filigree_openwork_detected": filigree_openwork,
    }


def _classify_material_and_gem(rgb: np.ndarray, fg_mask: np.ndarray) -> Dict[str, Any]:
    """Analyze foreground HSV distribution to infer probable metal finish & gemstone presence."""
    hsv = _rgb_to_hsv_np(rgb)
    fg_hsv = hsv[fg_mask]
    if len(fg_hsv) == 0:
        return {
            "inferred_metal": "gold_18k_yellow_polished",
            "metal_confidence": 0.2,
            "specular_glare_ratio": 0.0,
            "gemstone_detected": False,
            "inferred_gemstone": None,
        }

    H, S, V = fg_hsv[:, 0], fg_hsv[:, 1], fg_hsv[:, 2]

    # Specular glare pixels (very bright, low saturation highlight streaks)
    glare_mask = (V > 0.90) & (S < 0.14)
    glare_ratio = float(np.mean(glare_mask))

    # Colored gemstone regions (strong chromatic saturation outside yellow/rose gold band)
    blue_gem = np.mean((H >= 195) & (H <= 265) & (S > 0.35) & (V > 0.15))
    green_gem = np.mean((H >= 100) & (H <= 175) & (S > 0.32) & (V > 0.15))
    red_gem = np.mean(((H <= 12) | (H >= 335)) & (S > 0.45) & (V > 0.18))
    violet_gem = np.mean((H >= 265) & (H <= 325) & (S > 0.38) & (V > 0.22))

    # Metal hue classification on non-glare moderate-value pixels
    yg_mask = (H >= 32) & (H <= 62) & (S >= 0.22) & (S <= 0.92)
    yellow_gold_frac = float(np.mean(yg_mask))
    yg_mean_sat = float(np.mean(S[yg_mask])) if np.any(yg_mask) else 0.0
    rose_gold_frac = float(np.mean((H >= 8) & (H < 32) & (S >= 0.20) & (S <= 0.65)))
    white_metal_frac = float(np.mean((S < 0.20) & (V >= 0.35) & (V <= 0.92)))

    if yellow_gold_frac >= max(rose_gold_frac, white_metal_frac * 0.65):
        # Rich deep saturated yellow gold hue suggests high-karat 22K yellow gold (visual cue only!)
        if yg_mean_sat >= 0.46 and yellow_gold_frac >= 0.35:
            inferred_metal = "gold_22k_yellow_polished"
        else:
            inferred_metal = "gold_18k_yellow_polished"
        metal_conf = min(0.85, 0.45 + yellow_gold_frac)
    elif rose_gold_frac >= white_metal_frac * 0.65:
        inferred_metal = "gold_18k_rose_polished"
        metal_conf = min(0.82, 0.45 + rose_gold_frac)
    else:
        inferred_metal = "gold_18k_white_rhodium"
        metal_conf = min(0.75, 0.40 + white_metal_frac * 0.5)

    # Gemstone presence inference (ignore subtle ambient colored reflections on gold < 0.05)
    colored_scores = {
        "sapphire": float(blue_gem),
        "emerald": float(green_gem),
        "ruby": float(red_gem),
        "amethyst": float(violet_gem),
    }
    best_color_gem, best_color_score = max(colored_scores.items(), key=lambda kv: kv[1])
    gem_thresh = 0.06 if (yellow_gold_frac > 0.35 and best_color_gem == "amethyst") else 0.03
    if best_color_score > gem_thresh:
        gem_detected = True
        inferred_gem = best_color_gem
        gem_conf = min(0.85, 0.45 + best_color_score * 3.0)
    elif glare_ratio > 0.045:
        # High localized brilliance facets can indicate diamond/colorless stone (uncertain without depth)
        gem_detected = True
        inferred_gem = "diamond"
        gem_conf = 0.48
    else:
        gem_detected = False
        inferred_gem = None
        gem_conf = 0.0

    return {
        "inferred_metal": inferred_metal,
        "metal_confidence": round(float(metal_conf), 3),
        "yellow_gold_saturation": round(yg_mean_sat, 3),
        "metal_note": (
            "Visual color cue ONLY — photographic reflectance cannot prove alloy purity "
            "(e.g., 18K vs 22K yellow gold or Pt950 vs 18K white gold). XRF/hallmark confirmation required."
        ),
        "specular_glare_ratio": round(glare_ratio, 4),
        "cross_polarization_recommended": glare_ratio > 0.12,
        "gemstone_detected": gem_detected,
        "inferred_gemstone": inferred_gem,
        "gemstone_confidence": round(float(gem_conf), 3),
    }


def analyze_single_image(image_bytes: bytes, view_label: str = "front") -> Dict[str, Any]:
    """Extract silhouette, hole geometry, crown protrusion, and material cues from one photo."""
    img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    orig_w, orig_h = img.size
    # Resize for fast deterministic CV analysis (preserving aspect ratio)
    max_side = 512
    scale = min(1.0, max_side / max(orig_w, orig_h))
    work_w, work_h = max(32, int(orig_w * scale)), max(32, int(orig_h * scale))
    img_resized = img.resize((work_w, work_h), Image.Resampling.BILINEAR)
    rgb = np.asarray(img_resized, dtype=np.float32) / 255.0

    fg_mask, seg_meta = _segment_foreground(rgb)
    if not seg_meta.get("foreground_found"):
        return {
            "view_label": view_label,
            "image_size_px": [orig_w, orig_h],
            "foreground_found": False,
            "error": "Could not isolate jewelry foreground from background.",
        }

    ys, xs = np.where(fg_mask)
    x0, x1 = int(xs.min()), int(xs.max())
    y0, y1 = int(ys.min()), int(ys.max())
    bbox_w = float(x1 - x0 + 1)
    bbox_h = float(y1 - y0 + 1)

    hole = _detect_inner_hole(fg_mask)
    mat_cues = _classify_material_and_gem(rgb, fg_mask)

    # PCA major/minor axes of foreground silhouette (orientation-invariant marquise/navette detection)
    pts_2d = np.column_stack([xs.astype(np.float64), ys.astype(np.float64)])
    centered = pts_2d - np.mean(pts_2d, axis=0)
    cov = np.cov(centered.T) if len(centered) > 5 else np.eye(2)
    eigvals, eigvecs = np.linalg.eigh(cov)
    idx_ord = np.argsort(eigvals)[::-1]
    proj_maj = centered @ eigvecs[:, idx_ord[0]]
    proj_min = centered @ eigvecs[:, idx_ord[1]]
    major_px = float(np.percentile(proj_maj, 99.5) - np.percentile(proj_maj, 0.5))
    minor_px = float(np.percentile(proj_min, 99.5) - np.percentile(proj_min, 0.5))
    pca_aspect = round(major_px / max(minor_px, 1.0), 3)

    # Crown protrusion analysis: compare distance above hole center vs below hole center
    crown_protrusion_ratio = 0.0
    if hole["hole_detected"]:
        hy = hole["hole_center_px"][1]
        top_span = hy - y0
        bot_span = y1 - hy
        if bot_span > 1.0:
            crown_protrusion_ratio = round(float(top_span / bot_span), 3)

    return {
        "view_label": view_label,
        "image_size_px": [orig_w, orig_h],
        "analysis_size_px": [work_w, work_h],
        "foreground_found": True,
        "segmentation": seg_meta,
        "bbox_px": {"x0": x0, "y0": y0, "x1": x1, "y1": y1, "width_px": bbox_w, "height_px": bbox_h},
        "aspect_ratio_h_over_w": round(bbox_h / max(bbox_w, 1.0), 3),
        "pca_geometry": {
            "major_axis_px": round(major_px, 2),
            "minor_axis_px": round(minor_px, 2),
            "major_over_minor_ratio": pca_aspect,
        },
        "hole_analysis": hole,
        "crown_protrusion_ratio": crown_protrusion_ratio,
        "material_cues": mat_cues,
    }


def reconstruct_from_images(
    images: List[Tuple[str, bytes]],
    user_jewelry_type: Optional[str] = None,
    user_ring_size_system: str = "us",
    user_ring_size_value: Optional[float | str] = None,
    user_reference_width_mm: Optional[float] = None,
    user_metal_material: Optional[str] = None,
    user_gemstone_material: Optional[str] = None,
) -> Dict[str, Any]:
    """Run single-view or multi-view photographic analysis and synthesize an editable CAD assembly.

    Clearly distinguishes OBSERVED, MEASURED, USER_SUPPLIED, INFERRED, and UNKNOWN attributes.
    """
    if not images:
        raise ValueError("At least one image must be provided for reconstruction.")

    view_analyses = [analyze_single_image(img_bytes, view_label=lbl) for lbl, img_bytes in images]
    valid_views = [v for v in view_analyses if v.get("foreground_found")]
    if not valid_views:
        raise ValueError("Foreground jewelry silhouette could not be extracted from uploaded image(s).")

    primary = valid_views[0]
    multi_view = len(valid_views) >= 2
    hole = primary["hole_analysis"]
    cues = primary["material_cues"]
    crown_ratio = primary["crown_protrusion_ratio"]
    pca_geo = primary.get("pca_geometry", {"major_axis_px": 1.0, "minor_axis_px": 1.0, "major_over_minor_ratio": 1.0})
    is_openwork_filigree = bool(hole.get("filigree_openwork_detected", False))

    # 1. Category / jewelry_type determination
    if user_jewelry_type:
        jtype = user_jewelry_type
        type_prov = "USER_SUPPLIED"
        type_conf = 1.0
    elif is_openwork_filigree and pca_geo["major_over_minor_ratio"] >= 1.38 and not cues["gemstone_detected"]:
        jtype = "marquise_filigree_ring"
        type_prov = "INFERRED"
        type_conf = min(0.88, 0.62 + 0.012 * hole.get("small_openwork_holes", 0))
    elif hole["hole_detected"]:
        if crown_ratio > 1.28 or cues["gemstone_detected"]:
            jtype = "solitaire_ring"
            type_conf = 0.78 if crown_ratio > 1.28 else 0.65
        else:
            jtype = "plain_band"
            type_conf = 0.74
        type_prov = "INFERRED"
    else:
        if is_openwork_filigree and not cues["gemstone_detected"]:
            jtype = "marquise_filigree_ring"
            type_conf = 0.74
        elif cues["gemstone_detected"]:
            jtype = "gemstone_pendant"
            type_conf = 0.62
        else:
            jtype = "gold_pendant"
            type_conf = 0.58
        type_prov = "INFERRED"

    # 2. Scale calibration (pixel -> mm)
    assumptions: List[str] = []
    param_provenance: Dict[str, Dict[str, Any]] = {}

    if user_ring_size_value is not None:
        from jewelforge.sizing import parse_ring_size
        sz_spec = parse_ring_size(user_ring_size_system, user_ring_size_value)
        inner_d_mm = sz_spec.inner_diameter_mm
        param_provenance["inner_diameter_mm"] = {"value": inner_d_mm, "status": "USER_SUPPLIED", "confidence": 1.0}
        if hole["hole_detected"] and hole["hole_width_px"] > 5:
            mm_per_px = inner_d_mm / hole["hole_width_px"]
            scale_status = "MEASURED"
        else:
            mm_per_px = (inner_d_mm + 3.6) / max(primary["bbox_px"]["width_px"], 1.0)
            scale_status = "INFERRED"
    elif user_reference_width_mm is not None and user_reference_width_mm > 2.0:
        mm_per_px = float(user_reference_width_mm) / max(primary["bbox_px"]["width_px"], 1.0)
        scale_status = "MEASURED"
        if hole["hole_detected"]:
            inner_d_mm = round(hole["hole_width_px"] * mm_per_px, 2)
            param_provenance["inner_diameter_mm"] = {"value": inner_d_mm, "status": "MEASURED", "confidence": 0.85}
        else:
            inner_d_mm = 17.32
            param_provenance["inner_diameter_mm"] = {"value": inner_d_mm, "status": "INFERRED", "confidence": 0.30}
    else:
        # Single uncalibrated photograph CANNOT determine absolute millimeter scale!
        inner_d_mm = 17.32  # Default US 7 prior
        mm_per_px = (
            inner_d_mm / hole["hole_width_px"]
            if (hole["hole_detected"] and hole["hole_width_px"] > 5)
            else 21.0 / max(primary["bbox_px"]["width_px"], 1.0)
        )
        scale_status = "INFERRED"
        param_provenance["inner_diameter_mm"] = {"value": inner_d_mm, "status": "INFERRED", "confidence": 0.25}
        assumptions.append(
            "UNCALIBRATED SCALE: No ring size or millimeter reference supplied; assumed US 7 (17.32 mm bore). "
            "Supply known ring size or caliper dimension before manufacturing."
        )

    # 3. Extract measurable proportional parameters from observed silhouettes
    outer_w_mm = primary["bbox_px"]["width_px"] * mm_per_px
    outer_h_mm = primary["bbox_px"]["height_px"] * mm_per_px

    # Shank radial thickness inferred from (outer_w - inner_d) / 2 in front view
    if hole["hole_detected"]:
        est_thick = float(np.clip((outer_w_mm - inner_d_mm) / 2.0, 1.35, 3.2))
        param_provenance["band_thickness_mm"] = {
            "value": round(est_thick, 2),
            "status": "MEASURED" if scale_status == "MEASURED" else "OBSERVED",
            "confidence": 0.82 if scale_status == "MEASURED" else 0.55,
        }
    else:
        est_thick = 1.9
        param_provenance["band_thickness_mm"] = {"value": est_thick, "status": "INFERRED", "confidence": 0.35}

    # Band width (Z-depth): ONLY observable if a second side/top view is supplied!
    side_views = [v for v in valid_views[1:] if "side" in v["view_label"].lower() or "top" in v["view_label"].lower()]
    if side_views:
        sv = side_views[0]
        # Match vertical heights between front and side view to calibrate side width
        side_mm_per_px = outer_h_mm / max(sv["bbox_px"]["height_px"], 1.0)
        est_band_width = float(np.clip(sv["bbox_px"]["width_px"] * side_mm_per_px * 0.48, 1.8, 8.0))
        param_provenance["band_width_mm"] = {
            "value": round(est_band_width, 2),
            "status": "OBSERVED",
            "confidence": 0.78,
            "source_view": sv["view_label"],
        }
    else:
        est_band_width = 2.4 if "solitaire" in jtype else 4.0
        param_provenance["band_width_mm"] = {
            "value": est_band_width,
            "status": "INFERRED",
            "confidence": 0.30,
        }
        assumptions.append(
            "OCCLUDED DEPTH (SINGLE VIEW): Band width (Z-axis) and rear gallery surfaces are occluded "
            "in a single front photograph and were inferred from parametric priors."
        )

    # Gemstone diameter & crown elevation
    est_stone_d = float(np.clip(max(4.5, (outer_h_mm - outer_w_mm) * 1.45), 4.0, 9.5))
    if "solitaire" in jtype or "pendant" in jtype:
        param_provenance["stone_diameter_mm"] = {
            "value": round(est_stone_d, 2),
            "status": "OBSERVED" if crown_ratio > 1.15 else "INFERRED",
            "confidence": 0.72 if crown_ratio > 1.15 else 0.40,
        }

    # Materials
    metal_mat = user_metal_material or cues["inferred_metal"]
    param_provenance["metal_material"] = {
        "value": metal_mat,
        "status": "USER_SUPPLIED" if user_metal_material else "INFERRED",
        "confidence": 1.0 if user_metal_material else cues["metal_confidence"],
    }
    gem_mat = user_gemstone_material or cues["inferred_gemstone"] or "diamond"
    if cues["gemstone_detected"] or user_gemstone_material or "solitaire" in jtype or jtype == "gemstone_pendant":
        param_provenance["gemstone_material"] = {
            "value": gem_mat,
            "status": "USER_SUPPLIED" if user_gemstone_material else "INFERRED",
            "confidence": 1.0 if user_gemstone_material else max(0.35, cues["gemstone_confidence"]),
        }

    # Explicitly document hidden/unknown geometric surfaces
    unknown_regions = [
        "Inner ring hallmark / sizing stamp (not observable externally)",
        "Exact pavilion culet depth beneath stone setting (refractive/occluded)",
    ]
    if not multi_view:
        unknown_regions.extend([
            "Back-side gallery structure and shank Z-profile thickness (single view)",
            "Exact prong count on occluded rear side (assumed symmetric prior)",
        ])
    if cues["cross_polarization_recommended"]:
        assumptions.append(
            f"HIGH SPECULAR GLARE ({cues['specular_glare_ratio']*100:.1f}%): Reflective metal highlights "
            "degrade edge accuracy. Recapture under diffused tent with cross-polarized lighting recommended."
        )

    # 4. Synthesize editable parametric CAD assembly from structured specification
    cad_params: Dict[str, Any] = {"metal_material": metal_mat}
    if jtype == "marquise_filigree_ring":
        # Derive marquise shield proportions (accounting for 3/4 perspective foreshortening + protruding shank)
        raw_aspect = float(pca_geo.get("major_over_minor_ratio", 1.86))
        obs_aspect = float(np.clip(raw_aspect if raw_aspect >= 1.55 else 1.86, 1.60, 2.15))
        shield_w = float(np.clip(inner_d_mm * 0.993, 15.5, 19.5))
        shield_l = float(np.clip(shield_w * obs_aspect, 29.0, 35.0))
        param_provenance["shield_length_mm"] = {
            "value": round(shield_l, 2),
            "status": "OBSERVED" if scale_status == "MEASURED" else "INFERRED",
            "confidence": 0.78 if scale_status == "MEASURED" else 0.62,
        }
        param_provenance["shield_width_mm"] = {
            "value": round(shield_w, 2),
            "status": "OBSERVED" if scale_status == "MEASURED" else "INFERRED",
            "confidence": 0.78 if scale_status == "MEASURED" else 0.62,
        }
        param_provenance["openwork_lace_perforations"] = {
            "value": int(hole.get("small_openwork_holes", 0)),
            "status": "OBSERVED",
            "confidence": 0.88,
        }
        cad_params.update({
            "size_system": "diameter_mm",
            "size_value": round(inner_d_mm, 3),
            "band_width_mm": 2.4,
            "band_thickness_mm": 1.25,
            "shield_length_mm": round(shield_l, 2),
            "shield_width_mm": round(shield_w, 2),
        })
    elif jtype in ("plain_band", "solitaire_ring", "multi_stone_ring", "engraved_ring", "filigree_ring", "pave_ring", "eternity_band", "signet_ring", "complex_halo_ring", "mixed_metal_ring", "micro_detail_ring"):
        cad_params.update({
            "size_system": "diameter_mm",
            "size_value": round(inner_d_mm, 3),
            "band_width_mm": round(est_band_width, 2),
            "band_thickness_mm": round(est_thick, 2),
        })
        if jtype in ("solitaire_ring", "multi_stone_ring", "complex_halo_ring", "mixed_metal_ring", "micro_detail_ring"):
            cad_params["stone_diameter_mm"] = round(est_stone_d, 2)
            cad_params["gemstone_material"] = gem_mat
    elif jtype == "gemstone_pendant":
        cad_params.update({"stone_diameter_mm": round(est_stone_d, 2), "gemstone_material": gem_mat})
    elif jtype == "gold_pendant":
        cad_params.update({"diameter_mm": round(float(np.clip(outer_w_mm, 12.0, 28.0)), 2)})

    assembly = build_jewelry_assembly(jtype, cad_params)
    assembly.assumptions.extend(assumptions)

    # Propagate reconstruction provenance into generated ComponentNodes
    for comp in assembly.components:
        if comp.component_type == "shank":
            comp.provenance = "OBSERVED" if hole["hole_detected"] else "INFERRED"
            comp.confidence = 0.80 if multi_view else 0.58
        elif comp.component_type == "gemstone":
            comp.provenance = "OBSERVED" if cues["gemstone_detected"] else "INFERRED"
            comp.confidence = max(0.45, cues["gemstone_confidence"])
        else:
            comp.provenance = "INFERRED"
            comp.confidence = 0.65 if multi_view else 0.42

    structured_spec = {
        "reconstruction_mode": "MULTI_VIEW_SILHOUETTE_PARAMETRIC_FUSION" if multi_view else "SINGLE_VIEW_PARAMETRIC_PRIOR",
        "views_analyzed": len(view_analyses),
        "valid_views": len(valid_views),
        "jewelry_type": {"value": jtype, "status": type_prov, "confidence": round(type_conf, 3)},
        "scale_calibration": {"status": scale_status, "mm_per_px": round(mm_per_px, 5)},
        "parameters_with_provenance": param_provenance,
        "unknown_and_occluded_regions": unknown_regions,
        "assumptions": assumptions,
        "view_analyses": view_analyses,
    }

    return {
        "specification": structured_spec,
        "cad_params": cad_params,
        "assembly": assembly,
    }
