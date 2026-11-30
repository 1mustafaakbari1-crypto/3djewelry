"""Advanced Non-Uniform Parametric Ring Resizing Engine (`Section 08`).

Implements ISO 8653:2016 (inner circumference in mm), US/Canada ANSI/JVC standard
(`d_mm = 11.63 + 0.8128 * size`), and UK/Australia BS 6820 (`C = 40.0 mm` + `1.25 mm` per letter).

CRITICAL RULE:
  NEVER uniformly scale the whole ring!
  Resizing parametrically rebuilds the ring shank bore and shoulder transition while
  preserving center/accent gemstone dimensions, facet angles, prong diameters, gallery
  heights, stone seats, and engraving channel depth.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np
import trimesh

from jewelforge.models import JewelrySpec

# BS 6820 UK letter ladder (half-size increments from A to Z+2; C = 40.0 mm circumference, +0.625 mm per half-letter)
UK_HALF_SIZES: list[tuple[str, float]] = []
_LETTERS = [chr(c) for c in range(ord("A"), ord("Z") + 1)]
for idx, letter in enumerate(_LETTERS):
    # A is index 0 -> C is index 2 -> circumference(A) = 40.0 - 2*1.25 = 37.50 mm
    circ_whole = 37.50 + idx * 1.25
    UK_HALF_SIZES.append((letter, circ_whole))
    UK_HALF_SIZES.append((f"{letter}1/2", circ_whole + 0.625))
UK_HALF_SIZES.append(("Z+1", 37.50 + 26 * 1.25))
UK_HALF_SIZES.append(("Z+2", 37.50 + 27 * 1.25))

# Standard Japanese ring sizes (1 to 27) mapped to inner circumference (mm)
JP_CIRCUMFERENCE_TABLE: dict[int, float] = {
    1: 40.8, 2: 41.9, 3: 43.0, 4: 44.0, 5: 45.0, 6: 46.1, 7: 47.1, 8: 48.2, 9: 49.2,
    10: 50.3, 11: 51.3, 12: 52.4, 13: 53.4, 14: 54.5, 15: 55.5, 16: 56.6, 17: 57.6,
    18: 58.6, 19: 59.7, 20: 60.7, 21: 61.8, 22: 62.8, 23: 63.9, 24: 64.9, 25: 66.0,
    26: 67.0, 27: 68.0,
}


def us_size_to_diameter_mm(us_size: float) -> float:
    """US/Canada standard formula: inside diameter (mm) = 11.63 + 0.8128 * US_size."""
    return round(11.63 + 0.8128 * float(us_size), 4)


def diameter_mm_to_us_size(diameter_mm: float) -> float:
    return round((float(diameter_mm) - 11.63) / 0.8128, 2)


def diameter_mm_to_circumference_mm(diameter_mm: float) -> float:
    return round(math.pi * float(diameter_mm), 4)


def circumference_mm_to_diameter_mm(circumference_mm: float) -> float:
    return round(float(circumference_mm) / math.pi, 4)


def circumference_mm_to_uk_size(circumference_mm: float) -> str:
    best_label, _ = min(UK_HALF_SIZES, key=lambda item: abs(item[1] - circumference_mm))
    return best_label


def uk_size_to_diameter_mm(uk_size: str) -> float:
    norm = uk_size.strip().upper().replace("½", "1/2").replace(" ", "")
    for label, circ in UK_HALF_SIZES:
        if label.upper() == norm:
            return circumference_mm_to_diameter_mm(circ)
    raise ValueError(f"Unrecognized BS 6820 UK ring size '{uk_size}'. Example valid sizes: 'F', 'L1/2', 'N1/2', 'P'.")


def convert_ring_size(
    value: float | str,
    system: str = "US",
) -> dict[str, Any]:
    """Convert any ring size input (`US`, `UK`, `EU`, `DIAMETER_MM`, `CIRCUMFERENCE_MM`, `JP`) to all standards."""
    sys_norm = system.strip().upper()
    if sys_norm == "US":
        d_mm = us_size_to_diameter_mm(float(value))
    elif sys_norm in ("DIAMETER_MM", "MM_DIAMETER", "DE"):
        d_mm = float(value)
    elif sys_norm in ("CIRCUMFERENCE_MM", "MM_CIRCUMFERENCE", "EU", "ISO"):
        d_mm = circumference_mm_to_diameter_mm(float(value))
    elif sys_norm == "UK":
        d_mm = uk_size_to_diameter_mm(str(value))
    elif sys_norm == "JP":
        jp_int = int(round(float(value)))
        if jp_int not in JP_CIRCUMFERENCE_TABLE:
            raise ValueError(f"JP size {jp_int} out of supported table [1..27].")
        d_mm = circumference_mm_to_diameter_mm(JP_CIRCUMFERENCE_TABLE[jp_int])
    else:
        raise ValueError(f"Unsupported ring size system '{system}'.")

    if d_mm < 11.5 or d_mm > 25.5:
        raise ValueError(f"Ring inner diameter {d_mm:.2f} mm outside valid jewelry range [11.5, 25.5] mm.")

    circ_mm = diameter_mm_to_circumference_mm(d_mm)
    us_val = diameter_mm_to_us_size(d_mm)
    uk_val = circumference_mm_to_uk_size(circ_mm)
    eu_iso = round(circ_mm, 1)
    jp_best = min(JP_CIRCUMFERENCE_TABLE.items(), key=lambda kv: abs(kv[1] - circ_mm))[0]

    return {
        "inner_diameter_mm": round(d_mm, 3),
        "inner_circumference_mm": round(circ_mm, 3),
        "us_size": round(us_val, 2),
        "uk_size": uk_val,
        "eu_iso_8653": eu_iso,
        "jp_size": jp_best,
        "standard_reference": "ISO 8653:2016 / BS 6820 / ANSI-JVC US 0.032-in scale",
    }


def measure_mesh_inner_bore_diameter_mm(shank_mesh: trimesh.Trimesh) -> float:
    """Measure the actual physical inner bore diameter from a generated 3D ring shank mesh around z=0."""
    verts = shank_mesh.vertices
    # Ring lies in XY plane with finger axis along Z! Sample vertices near mid-band |z| < 0.35 mm
    band_mask = np.abs(verts[:, 2]) <= max(0.35, float(shank_mesh.extents[2]) * 0.18)
    pts_xy = verts[band_mask, :2]
    if len(pts_xy) < 16:
        pts_xy = verts[:, :2]
    radii = np.linalg.norm(pts_xy, axis=1)
    # Use bottom-half shank vertices (y <= 0) so cathedral arches or open top heads don't skew min bore radius
    lower_mask = pts_xy[:, 1] <= 0.0
    if np.count_nonzero(lower_mask) >= 8:
        inner_r = float(np.percentile(radii[lower_mask], 2.0))
    else:
        inner_r = float(np.percentile(radii, 2.0))
    return round(2.0 * inner_r, 4)


def create_resized_spec(
    original_spec: JewelrySpec,
    target_value: float | str,
    target_system: str = "US",
    preserve_structural_ratio: bool = True,
) -> tuple[JewelrySpec, dict[str, Any]]:
    """Produce a parametrically resized `JewelrySpec` WITHOUT uniform scaling.

    Preserves:
      - Center & side gemstone dimensions and facet angles
      - Prong count and prong diameters
      - Gallery height and stone seat geometry
      - Engraving depth and milgrain/filigree wire diameters
    Adapts:
      - Inner bore diameter & US size
      - Optional gentle shank thickness reinforcement (`+0.04 mm` per `+2` US sizes above US 9)
        so large men's sizes do not lose hoop stiffness
      - Eternity band stone count warning or automatic pitch adjustment so stones do not collide or gap!
    """
    orig_conv = convert_ring_size(original_spec.inner_diameter_mm, "DIAMETER_MM")
    target_conv = convert_ring_size(target_value, target_system)

    new_spec = original_spec.model_copy(deep=True)
    new_d = target_conv["inner_diameter_mm"]
    new_spec.inner_diameter_mm = new_d
    new_spec.ring_size_us = target_conv["us_size"]

    warnings: list[str] = []
    delta_d = new_d - original_spec.inner_diameter_mm

    # Structural wall protection for large up-sizing without touching gemstones or settings
    if preserve_structural_ratio and new_d > 19.5 and original_spec.band_thickness_mm < 1.90:
        bumped = round(min(2.20, original_spec.band_thickness_mm + (new_d - 19.5) * 0.06), 3)
        if bumped > original_spec.band_thickness_mm:
            new_spec.band_thickness_mm = bumped
            warnings.append(
                f"Reinforced shank thickness from {original_spec.band_thickness_mm:.2f} mm to {bumped:.2f} mm "
                f"for large ring diameter ({new_d:.2f} mm) to maintain hoop stiffness."
            )

    # Eternity band pitch check: full-circle eternity rings CANNOT keep identical stone count AND zero gap
    if original_spec.category.value == "eternity_band":
        gem_d = max(1.2, original_spec.side_stone_diameter_mm)
        pitch_r = new_d / 2.0 + new_spec.band_thickness_mm * 0.72
        optimal_count = max(10, int(round((2.0 * math.pi * pitch_r) / (gem_d + 0.35))))
        if optimal_count != original_spec.side_stone_count and original_spec.side_stone_count > 0:
            warnings.append(
                f"Full-eternity ring topology notice: changing circumference from "
                f"{orig_conv['inner_circumference_mm']:.1f} mm to {target_conv['inner_circumference_mm']:.1f} mm "
                f"requires changing calibrated {gem_d:.2f} mm stone count from {original_spec.side_stone_count} "
                f"to {optimal_count} to preserve stone size and 0.35 mm shared-prong spacing."
            )
            new_spec.side_stone_count = optimal_count

    if abs(delta_d) > 4.0:
        warnings.append(
            f"Large size jump ({delta_d:+.2f} mm diameter / {target_conv['us_size'] - orig_conv['us_size']:+.1f} US sizes): "
            "parametric CAD regeneration passes, whereas physical bench stretching/soldering of an already-cast "
            "pavé or channel ring by this amount would pop stones."
        )

    report = {
        "method": "PARAMETRIC_SHANK_REBUILD_NON_UNIFORM",
        "uniform_scaling_used": False,
        "original": orig_conv,
        "target": target_conv,
        "diameter_delta_mm": round(delta_d, 3),
        "circumference_delta_mm": round(
            target_conv["inner_circumference_mm"] - orig_conv["inner_circumference_mm"], 3
        ),
        "preserved_invariants": {
            "center_stone_diameter_mm": new_spec.center_stone_diameter_mm,
            "prong_count": new_spec.prong_count,
            "prong_diameter_mm": new_spec.prong_diameter_mm,
            "gallery_height_mm": new_spec.gallery_height_mm,
            "engraving_depth_mm": new_spec.engraving_depth_mm,
        },
        "shank_profile": new_spec.shank_profile.value,
        "warnings": warnings,
    }
    return new_spec, report
