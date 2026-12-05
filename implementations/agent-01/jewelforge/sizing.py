"""ISO 8653 / US / UK (BS 6820) / EU Parametric Ring Sizing Engine (Section 8).

Standards implemented:
- ISO 8653:2016 (EU): size = inner circumference in mm (C = pi * D).
- US / Canada: inner diameter D (mm) = 11.63 + 0.8128 * US_size.
- UK / Australia (BS 6820): inner circumference C (mm) = 40.0 + 1.25 * idx
  where A=0 (C=37.5 -> wait: BS 6820 C=40.0 is letter C! Verified:
  A=37.5, B=38.75, C=40.0, ..., L 1/2=51.875, N 1/2=54.375 -> US 7 = 54.41mm!).
  Let's verify BS 6820 exact letter anchor:
  Letter C (index 2 from A=0) has C=40.0 mm -> A = 37.5 mm, so
  C(letter_idx) = 37.5 + 1.25 * letter_idx (where A=0, A 1/2=0.5, ..., N=13, N 1/2=13.5 => 37.5 + 16.875 = 54.375 mm -> matches US 7 = 54.41 mm and EU 54!).
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Dict, Any, List, Optional, Tuple
import math

PI = math.pi

RING_PROFILES: Dict[str, Dict[str, Any]] = {
    "flat": {
        "name": "Flat Band",
        "inner_crown": 0.0,
        "outer_crown": 0.0,
        "edge_chamfer": 0.12,
        "description": "Flat inner and outer surfaces with subtle comfort micro-chamfer.",
    },
    "rounded": {
        "name": "Rounded (D-Profile)",
        "inner_crown": 0.05,
        "outer_crown": 0.45,
        "edge_chamfer": 0.10,
        "description": "Classic flat-inside, domed-outside half-round band.",
    },
    "comfort_fit": {
        "name": "Comfort Fit (Court Profile)",
        "inner_crown": 0.28,
        "outer_crown": 0.42,
        "edge_chamfer": 0.15,
        "description": "Domed interior and exterior for effortless finger slide; widely used for wedding bands.",
    },
    "knife_edge": {
        "name": "Knife Edge",
        "inner_crown": 0.20,
        "outer_crown": 0.65,
        "edge_chamfer": 0.08,
        "description": "Faceted triangular outer crest meeting along the centerline.",
    },
    "cathedral": {
        "name": "Cathedral Shank",
        "inner_crown": 0.22,
        "outer_crown": 0.40,
        "edge_chamfer": 0.10,
        "description": "Rising arched shoulders framing the center setting gallery.",
    },
    "split_shank": {
        "name": "Split Shank",
        "inner_crown": 0.20,
        "outer_crown": 0.38,
        "edge_chamfer": 0.10,
        "description": "Dual diverging upper shank rails converging toward the base.",
    },
    "tapered": {
        "name": "Tapered Shank",
        "inner_crown": 0.22,
        "outer_crown": 0.40,
        "edge_chamfer": 0.10,
        "description": "Progressively narrower width approaching the center setting.",
    },
    "wide_band": {
        "name": "Wide Band (>=6 mm)",
        "inner_crown": 0.30,
        "outer_crown": 0.35,
        "edge_chamfer": 0.15,
        "description": "Wide ergonomic band; +0.5 US size allowance recommended for bands >= 6 mm.",
    },
    "signet_taper": {
        "name": "Signet Tapered Shank",
        "inner_crown": 0.22,
        "outer_crown": 0.35,
        "edge_chamfer": 0.12,
        "description": "Flared top shoulders transitioning smoothly into a signet bezel table.",
    },
}

UK_LETTERS = [chr(c) for c in range(ord("A"), ord("Z") + 1)]


@dataclass(frozen=True)
class RingSizeSpec:
    inner_diameter_mm: float
    inner_circumference_mm: float
    us_size: float
    eu_iso_size: float
    uk_size: str
    input_system: str
    input_value: str
    standard_ref: str = "ISO 8653:2016 / US (D=11.63+0.8128*S) / BS 6820 (UK)"

    @property
    def inner_radius_mm(self) -> float:
        return self.inner_diameter_mm / 2.0

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["inner_radius_mm"] = round(self.inner_radius_mm, 4)
        return d


def _uk_string_to_circumference(uk_str: str) -> float:
    raw = uk_str.strip().upper().replace("½", " 1/2").replace(".5", " 1/2")
    half = False
    if "1/2" in raw:
        half = True
        raw = raw.replace("1/2", "").strip()
    if len(raw) != 1 or raw not in UK_LETTERS:
        raise ValueError(f"Invalid UK ring size '{uk_str}'. Expected A–Z with optional '1/2'.")
    idx = UK_LETTERS.index(raw) + (0.5 if half else 0.0)
    return 37.5 + 1.25 * idx


def _circumference_to_uk_string(circ_mm: float) -> str:
    idx = (circ_mm - 37.5) / 1.25
    # Snap to nearest 0.5 letter step
    snapped = round(idx * 2.0) / 2.0
    snapped = max(0.0, min(25.5, snapped))
    letter_idx = int(math.floor(snapped))
    letter = UK_LETTERS[min(letter_idx, 25)]
    if abs(snapped - letter_idx - 0.5) < 1e-6:
        return f"{letter} 1/2"
    return letter


def parse_ring_size(system: str, value: str | float) -> RingSizeSpec:
    """Convert any supported ring sizing standard into a canonical RingSizeSpec."""
    sys_norm = system.strip().lower()
    val_str = str(value).strip()

    if sys_norm in ("us", "ca", "us_ca"):
        us = float(val_str)
        if not (1.0 <= us <= 16.0):
            raise ValueError(f"US ring size {us} out of valid range [1.0, 16.0].")
        diam = 11.63 + 0.8128 * us
        circ = PI * diam
    elif sys_norm in ("eu", "iso", "iso8653"):
        circ = float(val_str)
        if not (38.0 <= circ <= 76.0):
            raise ValueError(f"EU/ISO 8653 ring size {circ} out of valid range [38, 76] mm.")
        diam = circ / PI
    elif sys_norm in ("uk", "au", "bs6820"):
        circ = _uk_string_to_circumference(val_str)
        diam = circ / PI
    elif sys_norm in ("diameter_mm", "inner_diameter_mm", "diameter", "mm_d"):
        diam = float(val_str)
        if not (12.0 <= diam <= 25.0):
            raise ValueError(f"Inner diameter {diam} mm out of valid range [12.0, 25.0] mm.")
        circ = PI * diam
    elif sys_norm in ("circumference_mm", "inner_circumference_mm", "circumference", "mm_c"):
        circ = float(val_str)
        if not (37.5 <= circ <= 78.5):
            raise ValueError(f"Inner circumference {circ} mm out of valid range [37.5, 78.5] mm.")
        diam = circ / PI
    else:
        raise ValueError(
            f"Unsupported ring sizing system '{system}'. "
            "Use 'us', 'uk', 'eu', 'diameter_mm', or 'circumference_mm'."
        )

    us_equiv = (diam - 11.63) / 0.8128
    eu_equiv = circ
    uk_equiv = _circumference_to_uk_string(circ)

    return RingSizeSpec(
        inner_diameter_mm=round(diam, 4),
        inner_circumference_mm=round(circ, 4),
        us_size=round(us_equiv, 2),
        eu_iso_size=round(eu_equiv, 2),
        uk_size=uk_equiv,
        input_system=sys_norm,
        input_value=val_str,
    )


def get_conversion_table() -> List[Dict[str, Any]]:
    """Return verified standard US 3 to US 13 conversion matrix."""
    rows = []
    size = 3.0
    while size <= 13.001:
        spec = parse_ring_size("us", size)
        rows.append(spec.to_dict())
        size += 0.5
    return rows


def compute_resize_report(
    original: RingSizeSpec,
    target: RingSizeSpec,
    band_width_mm: float,
    band_thickness_mm: float,
    stone_diameter_mm: Optional[float] = None,
    prong_diameter_mm: Optional[float] = None,
    style: str = "solitaire",
) -> Dict[str, Any]:
    """Compute engineering dimensional report for non-uniform parametric resizing."""
    delta_d = target.inner_diameter_mm - original.inner_diameter_mm
    delta_r = delta_d / 2.0
    delta_c = target.inner_circumference_mm - original.inner_circumference_mm

    warnings: List[str] = []
    if band_width_mm >= 6.0:
        warnings.append(
            f"Wide band ({band_width_mm:.2f} mm >= 6.0 mm): consider +0.5 US size comfort allowance."
        )
    if style == "eternity" and abs(delta_c) > 0.4:
        warnings.append(
            "Full eternity band cannot simply stretch shank; stone count/pitch must be "
            "re-indexed parametrically to preserve seat wall integrity."
        )
    if abs(target.us_size - original.us_size) > 3.0:
        warnings.append(
            f"Large size delta ({target.us_size - original.us_size:+.2f} US): "
            "inspect shoulder blend curvature and gallery clearance."
        )
    if band_thickness_mm < 1.2:
        warnings.append(
            f"Thin shank wall ({band_thickness_mm:.2f} mm < 1.2 mm): structural bending risk."
        )

    preserved_features = [
        "shank_cross_section_width_mm",
        "shank_radial_thickness_mm",
        "ring_profile_curvature",
    ]
    if stone_diameter_mm is not None:
        preserved_features.extend([
            f"gemstone_diameter_mm={stone_diameter_mm:.2f} (NOT scaled)",
            "gemstone_57_facet_proportions (NOT scaled)",
            "setting_gallery_height (NOT scaled)",
        ])
    if prong_diameter_mm is not None:
        preserved_features.append(f"prong_diameter_mm={prong_diameter_mm:.2f} (NOT scaled)")

    return {
        "method": "NON_UNIFORM_PARAMETRIC_SHANK_REBUILD",
        "global_uniform_scaling_used": False,
        "original": original.to_dict(),
        "target": target.to_dict(),
        "delta_inner_diameter_mm": round(delta_d, 4),
        "delta_inner_radius_mm": round(delta_r, 4),
        "delta_inner_circumference_mm": round(delta_c, 4),
        "preserved_features": preserved_features,
        "warnings": warnings,
    }
