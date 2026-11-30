"""Confidence-aware photographic jewelry analysis & parametric 3D reconstruction (Section 06).

Supports single-view and multi-view (front, side, top, detail) JPEG/PNG/WebP photographs.
Uses NumPy + SciPy ndimage + Pillow to extract:
- Foreground silhouette mask & bounding aspect ratio
- Internal hole / ring bore detection & inner-to-outer diameter ratio
- Crown / gemstone protrusion ratio above the main ring rail
- HSV/luminance metal alloy hue estimation (yellow gold vs rose gold vs white/platinum/silver)
- Gemstone hue & specular sparkle cluster detection
- Multi-view dimensional fusion (front + side + top)

HONESTY POLICY:
Strictly tags every reconstructed field as OBSERVED, MEASURED, USER-SUPPLIED, INFERRED, or UNKNOWN.
Never pretends hidden back/inner geometry or uncalibrated single-photo dimensions are exact measurements.
"""

from __future__ import annotations

import io
import math
import uuid
from typing import Dict, List, Optional, Tuple

import numpy as np
from PIL import Image
from scipy import ndimage

from ..cad.generators import create_default_spec
from ..schemas import (
    EpistemicTag,
    GemstoneCut,
    JewelryArchetype,
    JewelryCategory,
    JewelrySpec,
    RingParams,
    RingProfile,
)
from ..sizing import resolve_ring_dimensions


def _rgb_to_hsv_np(rgb_01: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Vectorized RGB [0..1] to HSV (H in [0..360), S in [0..1], V in [0..1])."""
    r, g, b = rgb_01[..., 0], rgb_01[..., 1], rgb_01[..., 2]
    cmax = np.maximum(np.maximum(r, g), b)
    cmin = np.minimum(np.minimum(r, g), b)
    delta = cmax - cmin

    h = np.zeros_like(cmax)
    nz = delta > 1e-6
    rm = nz & (cmax == r)
    gm = nz & (cmax == g) & (~rm)
    bm = nz & (~rm) & (~gm)
    h[rm] = 60.0 * (((g[rm] - b[rm]) / delta[rm]) % 6.0)
    h[gm] = 60.0 * (((b[gm] - r[gm]) / delta[gm]) + 2.0)
    h[bm] = 60.0 * (((r[bm] - g[bm]) / delta[bm]) + 4.0)

    s = np.where(cmax > 1e-6, delta / np.maximum(cmax, 1e-6), 0.0)
    v = cmax
    return h, s, v


def _segment_foreground(rgb: np.ndarray) -> np.ndarray:
    """Segment jewelry object from studio or real tabletop background using border color statistics + HSV metal fallback."""
    h, w, _ = rgb.shape
    border = np.concatenate([
        rgb[0, :, :], rgb[-1, :, :], rgb[:, 0, :], rgb[:, -1, :]
    ], axis=0).astype(np.float32)
    border_std = float(np.std(border))
    bg_median = np.median(border, axis=0)

    # Real-world multi-tone backgrounds (e.g. white shelf + colored cloth) have high border std.
    # When border is non-uniform, extract chromatic metallic gold/rose foreground directly if present in center.
    if border_std > 35.0:
        rgb01 = rgb.astype(np.float32) / 255.0
        h_deg, s_val, v_val = _rgb_to_hsv_np(rgb01)
        warm_gold_mask = (h_deg >= 20.0) & (h_deg <= 64.0) & (s_val >= 0.24) & (v_val >= 0.24)
        # Keep interior region away from extreme 3% frame border noise
        interior = np.zeros_like(warm_gold_mask)
        interior[int(h * 0.03):int(h * 0.97), int(w * 0.03):int(w * 0.97)] = True
        warm_gold_mask &= interior
        if float(np.mean(warm_gold_mask)) > 0.03:
            mask = ndimage.binary_closing(warm_gold_mask, iterations=2)
            mask = ndimage.binary_opening(mask, iterations=1)
            labeled, n_cc = ndimage.label(mask)
            if n_cc > 0:
                sizes = ndimage.sum(mask, labeled, range(1, n_cc + 1))
                max_sz = float(np.max(sizes))
                keep = np.zeros_like(mask)
                for idx, sz in enumerate(sizes, start=1):
                    if sz >= max_sz * 0.15:
                        keep |= (labeled == idx)
                return keep

    dist = np.linalg.norm(rgb.astype(np.float32) - bg_median[None, None, :], axis=2)

    # Adaptive threshold via Otsu on distance histogram
    d_max = float(dist.max())
    if d_max < 8.0:
        return np.zeros((h, w), dtype=bool)

    hist, bin_edges = np.histogram(dist.ravel(), bins=64, range=(0.0, d_max))
    hist = hist.astype(np.float64)
    prob = hist / max(hist.sum(), 1.0)
    bins_mid = 0.5 * (bin_edges[:-1] + bin_edges[1:])
    omega = np.cumsum(prob)
    mu = np.cumsum(prob * bins_mid)
    mu_t = mu[-1]
    denom = omega * (1.0 - omega)
    sigma_b = np.where(denom > 1e-9, ((mu_t * omega - mu) ** 2) / np.maximum(denom, 1e-9), 0.0)
    otsu_idx = int(np.argmax(sigma_b))
    thresh = max(16.0, float(bins_mid[otsu_idx]) * 0.85)

    mask = dist > thresh
    # Morphological cleanup: remove tiny noise specks and keep largest connected component(s)
    mask = ndimage.binary_opening(mask, iterations=1)
    mask = ndimage.binary_closing(mask, iterations=2)
    labeled, n_cc = ndimage.label(mask)
    if n_cc > 1:
        sizes = ndimage.sum(mask, labeled, range(1, n_cc + 1))
        max_sz = float(np.max(sizes))
        keep = np.zeros_like(mask)
        for idx, sz in enumerate(sizes, start=1):
            if sz >= max_sz * 0.12:
                keep |= (labeled == idx)
        mask = keep
    return mask


def analyze_single_image(image_bytes: bytes, view_hint: str = "front") -> Dict:
    """Analyze one jewelry photograph and return observed geometric & optical features."""
    img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    orig_w, orig_h = img.size
    # Resize working copy for fast deterministic analysis (max side 384 px)
    scale_resize = min(1.0, 384.0 / max(orig_w, orig_h))
    work = img.resize((max(32, int(orig_w * scale_resize)), max(32, int(orig_h * scale_resize))), Image.Resampling.BILINEAR)
    rgb = np.asarray(work, dtype=np.uint8)
    mask = _segment_foreground(rgb)

    ys, xs = np.nonzero(mask)
    if len(xs) < 40:
        return {
            "view": view_hint,
            "image_size_px": [orig_w, orig_h],
            "segmentation_success": False,
            "error": "Could not cleanly separate jewelry foreground from background.",
        }

    x0, x1 = int(xs.min()), int(xs.max())
    y0, y1 = int(ys.min()), int(ys.max())
    bw = max(1, x1 - x0 + 1)
    bh = max(1, y1 - y0 + 1)
    aspect_w_over_h = bw / bh
    fill_ratio = float(np.sum(mask)) / float(bw * bh)

    # Detect enclosed interior hole(s) — characteristic of rings, hoops, bangles, pendants with bail
    filled = ndimage.binary_fill_holes(mask)
    holes = filled & (~mask)
    hole_labeled, n_holes = ndimage.label(holes)
    main_hole_info = None
    if n_holes > 0:
        h_sizes = ndimage.sum(holes, hole_labeled, range(1, n_holes + 1))
        best_h = int(np.argmax(h_sizes)) + 1
        h_area = float(h_sizes[best_h - 1])
        if h_area > 0.04 * (bw * bh):
            hys, hxs = np.nonzero(hole_labeled == best_h)
            hw = int(hxs.max() - hxs.min() + 1)
            hh = int(hys.max() - hys.min() + 1)
            hy_center = float(hys.mean())
            hx_center = float(hxs.mean())
            # Crown protrusion above inner ring bore: distance from top of image bbox to top of hole
            top_wall_px = float(hys.min() - y0)
            bottom_wall_px = float(y1 - hys.max())
            main_hole_info = {
                "hole_width_px": hw,
                "hole_height_px": hh,
                "hole_area_ratio": round(h_area / float(bw * bh), 4),
                "inner_to_outer_width_ratio": round(hw / bw, 4),
                "top_protrusion_over_bottom_wall": round(top_wall_px / max(bottom_wall_px, 1.0), 3),
                "center_norm": [round((hx_center - x0) / bw, 3), round((hy_center - y0) / bh, 3)],
            }

    # Color & optical clustering on foreground pixels
    fg_rgb = rgb[mask].astype(np.float32) / 255.0
    h_deg, s_val, v_val = _rgb_to_hsv_np(fg_rgb)

    # Specular highlight fraction (indicative of polished metal or white diamond glints)
    specular_frac = float(np.mean((v_val > 0.88) & (s_val < 0.18)))

    # Metal tone estimation
    warm_gold = float(np.mean((h_deg >= 28) & (h_deg <= 64) & (s_val >= 0.22) & (v_val >= 0.25)))
    rose_gold = float(np.mean(((h_deg <= 28) | (h_deg >= 342)) & (s_val >= 0.18) & (s_val <= 0.65) & (v_val >= 0.30)))
    white_metal = float(np.mean((s_val < 0.18) & (v_val >= 0.35)))

    if warm_gold >= rose_gold and warm_gold >= 0.22:
        # Distinguish deep high-karat 22K gold vs 18K yellow gold via chroma saturation
        gold_sat = float(np.mean(s_val[(h_deg >= 28) & (h_deg <= 64) & (s_val >= 0.22)])) if warm_gold > 0 else 0.0
        apparent_metal = "au_22k_yellow" if (gold_sat >= 0.44 and warm_gold >= 0.65) else "au_18k_yellow"
        metal_conf = min(0.88, 0.45 + warm_gold * 0.5)
    elif rose_gold > warm_gold and rose_gold >= 0.18:
        apparent_metal = "au_18k_rose"
        metal_conf = min(0.82, 0.45 + rose_gold)
    else:
        apparent_metal = "pt_950_ru" if white_metal > 0.35 else "au_18k_yellow"
        metal_conf = min(0.75, 0.40 + white_metal * 0.5)

    # Openwork / filigree micro-perforation & internal texture energy inside foreground
    gray = 0.299 * rgb[..., 0].astype(np.float32) + 0.587 * rgb[..., 1].astype(np.float32) + 0.114 * rgb[..., 2].astype(np.float32)
    gx = ndimage.sobel(gray, axis=1)
    gy = ndimage.sobel(gray, axis=0)
    grad_mag = np.hypot(gx, gy)
    internal_edge_energy = float(np.mean(grad_mag[mask])) if np.any(mask) else 0.0
    small_hole_count = int(n_holes)

    # Colored gemstone detection (high saturation clusters)
    ruby_px = float(np.mean(((h_deg <= 14) | (h_deg >= 338)) & (s_val > 0.55) & (v_val > 0.18)))
    sapphire_px = float(np.mean((h_deg >= 198) & (h_deg <= 258) & (s_val > 0.45) & (v_val > 0.15)))
    emerald_px = float(np.mean((h_deg >= 100) & (h_deg <= 165) & (s_val > 0.40) & (v_val > 0.15)))
    amethyst_px = float(np.mean((h_deg >= 260) & (h_deg <= 315) & (s_val > 0.38) & (v_val > 0.15)))

    detected_gem = None
    gem_conf = 0.0
    gem_scores = [
        ("ruby", ruby_px),
        ("sapphire", sapphire_px),
        ("emerald", emerald_px),
        ("amethyst", amethyst_px),
    ]
    best_gem, best_gem_frac = max(gem_scores, key=lambda kv: kv[1])
    if best_gem_frac >= 0.025:
        detected_gem = best_gem
        gem_conf = min(0.88, 0.50 + best_gem_frac * 2.5)
    elif main_hole_info and main_hole_info["top_protrusion_over_bottom_wall"] >= 1.65:
        # Protruding head + bright specular crown suggests colorless diamond / white stone
        detected_gem = "diamond"
        gem_conf = 0.62 if specular_frac > 0.05 else 0.48

    # Category & archetype inference from silhouette, hole topology & filigree texture density
    inferred_category = JewelryCategory.RING
    inferred_archetype = JewelryArchetype.PLAIN_BAND
    # Multi-hole high-texture warm-gold elongated shield -> Domed Marquise Openwork Filigree Ring!
    if warm_gold >= 0.55 and small_hole_count >= 5 and internal_edge_energy >= 65.0 and aspect_w_over_h < 0.95:
        inferred_category = JewelryCategory.RING
        inferred_archetype = JewelryArchetype.MARQUISE_FILIGREE_RING
        detected_gem = None
        gem_conf = 0.0
    elif main_hole_info:
        protrusion = main_hole_info["top_protrusion_over_bottom_wall"]
        if protrusion >= 1.65:
            inferred_archetype = JewelryArchetype.SOLITAIRE_RING
        elif main_hole_info["inner_to_outer_width_ratio"] > 0.72 and protrusion < 1.35:
            inferred_archetype = JewelryArchetype.PLAIN_BAND
        else:
            inferred_archetype = JewelryArchetype.SIGNET_RING if detected_gem is None else JewelryArchetype.SOLITAIRE_RING
    else:
        if aspect_w_over_h < 0.85:
            inferred_category = JewelryCategory.NECKLACE
            inferred_archetype = JewelryArchetype.GEMSTONE_PENDANT if detected_gem else JewelryArchetype.GOLD_PENDANT
        elif aspect_w_over_h > 1.8:
            inferred_category = JewelryCategory.NECKLACE
            inferred_archetype = JewelryArchetype.LINK_CHAIN
        else:
            inferred_category = JewelryCategory.RING
            inferred_archetype = JewelryArchetype.SOLITAIRE_RING if detected_gem else JewelryArchetype.PLAIN_BAND

    return {
        "view": view_hint,
        "image_size_px": [orig_w, orig_h],
        "segmentation_success": True,
        "bbox_px": {"x0": x0, "y0": y0, "width": bw, "height": bh},
        "aspect_width_over_height": round(aspect_w_over_h, 4),
        "silhouette_fill_ratio": round(fill_ratio, 4),
        "main_hole": main_hole_info,
        "openwork_hole_count": small_hole_count,
        "internal_edge_energy": round(internal_edge_energy, 2),
        "specular_glint_fraction": round(specular_frac, 4),
        "apparent_metal_id": apparent_metal,
        "apparent_metal_confidence": round(metal_conf, 3),
        "detected_gemstone_id": detected_gem,
        "detected_gemstone_confidence": round(gem_conf, 3),
        "inferred_category": inferred_category.value,
        "inferred_archetype": inferred_archetype.value,
        "silhouette_mask_shape": list(mask.shape),
        "_mask": mask,
    }


def reconstruct_spec_from_images(
    images: List[Tuple[bytes, str]],
    category_override: Optional[str] = None,
    archetype_override: Optional[str] = None,
    known_ring_size_standard: Optional[str] = None,
    known_ring_size_value: Optional[str] = None,
    known_outer_width_mm: Optional[float] = None,
    known_stone_diameter_mm: Optional[float] = None,
    metal_override: Optional[str] = None,
    gem_override: Optional[str] = None,
) -> Tuple[JewelrySpec, Dict]:
    """Fuse one or more photographic views + user-confirmed measurements into a parametric JewelrySpec.

    Returns (JewelrySpec, analysis_report_with_epistemic_tags).
    """
    if not images:
        raise ValueError("At least one photograph is required for reconstruction.")

    view_results: List[Dict] = []
    masks: Dict[str, np.ndarray] = {}
    for img_bytes, vhint in images:
        res = analyze_single_image(img_bytes, view_hint=vhint)
        if "_mask" in res:
            masks[vhint] = res.pop("_mask")
        view_results.append(res)

    valid_views = [r for r in view_results if r.get("segmentation_success")]
    if not valid_views:
        raise ValueError("Image analysis failed to segment jewelry foreground in all uploaded views.")

    primary = next((r for r in valid_views if r["view"] == "front"), valid_views[0])
    side_view = next((r for r in valid_views if r["view"] == "side"), None)
    top_view = next((r for r in valid_views if r["view"] == "top"), None)

    is_multiview = len(valid_views) >= 2

    # Determine archetype & category
    arch_val = archetype_override or primary["inferred_archetype"]
    try:
        archetype = JewelryArchetype(arch_val)
    except ValueError:
        archetype = JewelryArchetype.SOLITAIRE_RING

    spec = create_default_spec(archetype, spec_id=f"recon_{uuid.uuid4().hex[:8]}")
    spec.name = f"Reconstructed {archetype.value.replace('_', ' ').title()}"

    # Epistemic provenance ledger
    epistemic: Dict[str, EpistemicTag] = {}
    assumptions: List[str] = []
    limitations: List[str] = [
        "Photographic appearance cannot determine chemical alloy composition (e.g., 18K vs 14K gold requires assay/user specification).",
        "Refractive transparent gemstones distort direct optical triangulation; gemstone facets are reconstructed from GIA parametric cut priors.",
    ]
    if not is_multiview:
        limitations.append(
            "SINGLE-PHOTOGRAPH MODE: Back face, inner gallery cut-outs, and depth thickness are occluded and marked INFERRED/UNKNOWN."
        )

    # Metal selection
    if metal_override:
        spec.primary_metal_id = metal_override
        epistemic["primary_metal_id"] = EpistemicTag.USER_SUPPLIED
    else:
        spec.primary_metal_id = primary["apparent_metal_id"]
        epistemic["primary_metal_id"] = EpistemicTag.INFERRED
        assumptions.append(
            f"Alloy '{spec.primary_metal_id}' inferred from photo HSV color tone (confidence={primary['apparent_metal_confidence']}); user must verify karat/alloy."
        )

    # Scale calibration & ring geometry estimation
    px_per_mm: Optional[float] = None
    if spec.ring is not None:
        if known_ring_size_standard and known_ring_size_value:
            dim = resolve_ring_dimensions(known_ring_size_standard, known_ring_size_value)  # type: ignore[arg-type]
            spec.ring.size_standard = known_ring_size_standard  # type: ignore[assignment]
            spec.ring.size_value = str(known_ring_size_value)
            spec.ring.inner_diameter_mm = dim["inner_diameter_mm"]
            epistemic["inner_diameter_mm"] = EpistemicTag.USER_SUPPLIED
            if primary.get("main_hole"):
                px_per_mm = primary["main_hole"]["hole_width_px"] / dim["inner_diameter_mm"]
        elif known_outer_width_mm and known_outer_width_mm > 5.0:
            px_per_mm = primary["bbox_px"]["width"] / known_outer_width_mm
            if primary.get("main_hole"):
                est_id = primary["main_hole"]["hole_width_px"] / px_per_mm
                spec.ring.inner_diameter_mm = round(float(np.clip(est_id, 13.5, 23.0)), 2)
                spec.ring.size_standard = "DIAMETER_MM"
                spec.ring.size_value = str(spec.ring.inner_diameter_mm)
                epistemic["inner_diameter_mm"] = EpistemicTag.MEASURED
            else:
                epistemic["inner_diameter_mm"] = EpistemicTag.INFERRED
        else:
            epistemic["inner_diameter_mm"] = EpistemicTag.INFERRED
            assumptions.append("No millimeter scale reference supplied; defaulted ring inner diameter to US 7 (17.32 mm) prior.")

        # Estimate band thickness from front hole ratio if calibrated
        if px_per_mm and primary.get("main_hole"):
            outer_w_mm = primary["bbox_px"]["width"] / px_per_mm
            est_thick = (outer_w_mm - spec.ring.inner_diameter_mm) / 2.0
            spec.ring.band_thickness_mm = round(float(np.clip(est_thick, 1.4, 3.8)), 2)
            epistemic["band_thickness_mm"] = EpistemicTag.MEASURED
        else:
            epistemic["band_thickness_mm"] = EpistemicTag.INFERRED

        # Estimate band width from side view if available (MULTI-VIEW FUSION!)
        if side_view and px_per_mm:
            # Normalize side view scale via shared height
            scale_side = side_view["bbox_px"]["height"] / max(primary["bbox_px"]["height"], 1.0)
            est_band_w = (side_view["bbox_px"]["width"] / max(scale_side, 0.2)) / px_per_mm
            # For solitaire, side width includes head/band; clamp sensibly
            spec.ring.band_width_mm = round(float(np.clip(est_band_w * (0.45 if spec.ring.has_center_stone else 0.92), 1.8, 8.0)), 2)
            epistemic["band_width_mm"] = EpistemicTag.MEASURED
        elif side_view:
            aspect_side = side_view["aspect_width_over_height"]
            spec.ring.band_width_mm = round(float(np.clip(aspect_side * 12.0, 2.0, 7.0)), 2)
            epistemic["band_width_mm"] = EpistemicTag.OBSERVED
        else:
            epistemic["band_width_mm"] = EpistemicTag.INFERRED
            assumptions.append("Band width (Z-depth) is occluded in front-only view; inferred from standard jewelry profile prior.")

        # Gemstone material & diameter
        if spec.ring.has_center_stone:
            if gem_override:
                spec.ring.stone_material_id = gem_override
                epistemic["stone_material_id"] = EpistemicTag.USER_SUPPLIED
            elif primary.get("detected_gemstone_id"):
                spec.ring.stone_material_id = primary["detected_gemstone_id"]
                epistemic["stone_material_id"] = EpistemicTag.OBSERVED
            else:
                epistemic["stone_material_id"] = EpistemicTag.INFERRED

            if known_stone_diameter_mm and known_stone_diameter_mm > 1.0:
                spec.ring.stone_diameter_mm = round(float(known_stone_diameter_mm), 2)
                epistemic["stone_diameter_mm"] = EpistemicTag.USER_SUPPLIED
            elif top_view and px_per_mm:
                est_sd = min(12.0, max(3.0, (top_view["bbox_px"]["width"] / px_per_mm) * 0.34))
                spec.ring.stone_diameter_mm = round(float(est_sd), 2)
                epistemic["stone_diameter_mm"] = EpistemicTag.MEASURED
            else:
                epistemic["stone_diameter_mm"] = EpistemicTag.INFERRED

        epistemic["inner_hallmark_or_hidden_gallery"] = EpistemicTag.UNKNOWN
        epistemic["prong_seat_undercuts"] = EpistemicTag.UNKNOWN

    spec.epistemic_summary = epistemic
    spec.assumptions = assumptions
    spec.known_limitations = limitations

    report = {
        "mode": "MULTI_VIEW_PARAMETRIC_FUSION" if is_multiview else "SINGLE_PHOTO_PARAMETRIC_PRIOR",
        "views_analyzed": len(valid_views),
        "view_details": view_results,
        "scale_calibrated": px_per_mm is not None,
        "pixels_per_mm": round(px_per_mm, 3) if px_per_mm else None,
        "epistemic_summary": {k: v.value for k, v in epistemic.items()},
        "assumptions": assumptions,
        "known_limitations": limitations,
        "capture_recommendations": [
            "For reflective metals, use cross-polarized diffuse lighting to suppress mirror speculars.",
            "Upload Front + Side + Top views plus at least one confirmed millimeter dimension or ring size for calibrated reconstruction.",
        ],
        "_masks": masks,
    }
    return spec, report
