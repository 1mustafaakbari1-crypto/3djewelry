"""Structured jewellery specification produced by reconstruction.

Every value carries a provenance label so a downstream reader can tell a
measured millimetre from a plausible guess:

    OBSERVED        seen in the photograph (pixel evidence)
    MEASURED        converted to mm using an explicit, recorded scale reference
    USER_SUPPLIED   typed in by the user
    INFERRED        derived from a model/assumption
    UNKNOWN         not determinable from the input
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field

from .analysis import ImageAnalysis, analyse_image, classify

PROVENANCE = ("OBSERVED", "MEASURED", "USER_SUPPLIED", "INFERRED", "UNKNOWN")


@dataclass
class Measurement:
    name: str
    value: object
    units: str
    provenance: str
    confidence: float
    basis: str

    def as_dict(self) -> dict:
        return {"name": self.name, "value": self.value, "units": self.units,
                "provenance": self.provenance, "confidence": self.confidence,
                "basis": self.basis}


@dataclass
class JewelrySpec:
    category: str
    category_confidence: float
    images: list
    measurements: list
    components: list
    scale: dict
    unknowns: list
    assumptions: list
    evidence: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            "category": self.category,
            "category_confidence": self.category_confidence,
            "scale": self.scale,
            "images": [i.as_dict() if hasattr(i, "as_dict") else i for i in self.images],
            "measurements": [m.as_dict() for m in self.measurements],
            "components": self.components,
            "unknowns": self.unknowns,
            "assumptions": self.assumptions,
            "evidence": self.evidence,
            "provenance_legend": {
                "OBSERVED": "visible in the photograph, in pixels",
                "MEASURED": "converted to millimetres with the recorded scale",
                "USER_SUPPLIED": "entered by the user",
                "INFERRED": "derived from an assumption or model",
                "UNKNOWN": "not determinable from the current input",
            },
        }

    def digest(self) -> str:
        return hashlib.sha256(json.dumps(self.as_dict(), sort_keys=True).encode()).hexdigest()[:16]


def _scale_from_ring_size(analysis: ImageAnalysis, ring_size) -> dict | None:
    """Scale from a supplied ring size, using the finger opening as the reference.

    The opening must look like the finger hole: a near-circular internal void that
    is a plausible fraction of the silhouette. A small void between prongs is
    rejected rather than used as a scale reference.
    """
    if not analysis.holes or ring_size is None:
        return None
    hole = analysis.holes[0]
    hole_px = hole["diameter_px"]
    if hole_px <= 0:
        return None
    round_enough = 0.6 <= float(hole.get("aspect", 0)) <= 1.6
    big_enough = hole["area_px"] >= 0.05 * analysis.mask_area_px
    if not (round_enough and big_enough):
        return None
    mm_per_px = ring_size.inner_diameter_mm / hole_px
    return {
        "mm_per_px": round(mm_per_px, 6),
        "method": "ring size supplied -> known inner diameter / measured inner hole diameter",
        "reference": {"inner_diameter_mm": round(ring_size.inner_diameter_mm, 3),
                      "inner_hole_px": hole_px},
        "provenance": "MEASURED",
        "residual_risk": "if the photograph is not orthogonal to the ring plane, the hole is "
                         "foreshortened and every derived millimetre is underestimated",
    }


def _scale_from_known_dimension(analysis: ImageAnalysis, known_mm: float, which: str) -> dict | None:
    px = analysis.measurements_px.get(which, 0.0)
    if px <= 0 or known_mm <= 0:
        return None
    return {"mm_per_px": round(known_mm / px, 6),
            "method": f"user-supplied {which} / measured pixels",
            "reference": {"known_mm": known_mm, "pixels": px, "dimension": which},
            "provenance": "USER_SUPPLIED"}


def analyze(paths: list, ring_size=None, known_dimension_mm: float | None = None,
            known_dimension_px_key: str = "outer_width_px",
            sensitivity: float = 1.0, view_labels: list | None = None) -> JewelrySpec:
    """Analyse one or more photographs into a structured specification."""
    analyses = [analyse_image(p, sensitivity=sensitivity) for p in paths]
    primary = max(analyses, key=lambda a: a.mask_area_px)
    cls = classify(primary)

    scale = None
    if ring_size is not None:
        scale = _scale_from_ring_size(primary, ring_size)
    if scale is None and known_dimension_mm:
        scale = _scale_from_known_dimension(primary, known_dimension_mm, known_dimension_px_key)

    measurements: list[Measurement] = []
    unknowns: list[str] = []
    assumptions: list[str] = []

    def add(name, value, units, prov, conf, basis):
        measurements.append(Measurement(name, value, units, prov, conf, basis))

    px = primary.measurements_px
    add("silhouette_outer_width", px["outer_width_px"], "px", "OBSERVED", 0.9,
        "silhouette bounding box")
    add("silhouette_outer_height", px["outer_height_px"], "px", "OBSERVED", 0.9,
        "silhouette bounding box")
    if primary.holes:
        add("inner_hole_diameter", primary.holes[0]["diameter_px"], "px", "OBSERVED", 0.85,
            "largest internal void")
    if primary.stones:
        add("largest_stone_diameter", 2 * primary.stones[0]["radius_px"], "px", "INFERRED", 0.5,
            "Hough circle candidate - may be a reflection rather than a stone")

    if scale:
        k = scale["mm_per_px"]
        add("outer_width", round(px["outer_width_px"] * k, 3), "mm", "MEASURED", 0.7,
            f"pixels x {k:.5f} mm/px from scale reference")
        add("outer_height", round(px["outer_height_px"] * k, 3), "mm", "MEASURED", 0.7,
            f"pixels x {k:.5f} mm/px")
        if primary.holes:
            add("inner_diameter", round(primary.holes[0]["diameter_px"] * k, 3), "mm",
                "MEASURED", 0.75, "inner hole x scale (used to derive the ring size)")
        if primary.stones:
            add("stone_diameter", round(2 * primary.stones[0]["radius_px"] * k, 3), "mm",
                "MEASURED", 0.45, "inferred stone edge x scale")
        # multi-view: a second orthographic view constrains the out-of-plane extent
        if len(analyses) > 1:
            side = min(analyses[1:], key=lambda a: a.measurements_px["outer_width_px"])
            add("out_of_plane_extent", round(side.measurements_px["outer_width_px"] * k, 3),
                "mm", "MEASURED", 0.5,
                "second view: the narrowest silhouette across views bounds the depth")
            assumptions.append("multi-view fusion only compares silhouette extents; no camera "
                               "calibration, feature matching or bundle adjustment is performed")
    else:
        unknowns.append("No scale reference: every millimetre value is UNKNOWN. Supply a ring "
                        "size or one known dimension.")
        assumptions.append("Pixel measurements are exact for the photograph but cannot be "
                          "converted to millimetres without a reference.")
    unknowns.extend([
        "Band thickness in the radial direction (needs a side view or a user value)",
        "Pavilion / hidden geometry of the stones",
        "Metal composition (colour in a photograph does not identify an alloy)",
        "Prong count on the hidden side of the setting",
        "Setting type where it is occluded",
    ])
    assumptions.append("The subject is assumed to be photographed roughly orthogonally to the "
                       "camera; perspective error is not corrected.")

    # ---- components ------------------------------------------------------
    components = [{
        "id": "body_000", "type": cls["category"], "geometry_source": "silhouette",
        "parameters": {
            "outer_width": _mm(px["outer_width_px"], scale),
            "outer_height": _mm(px["outer_height_px"], scale),
            "inner_diameter": _mm(primary.holes[0]["diameter_px"], scale) if primary.holes else None,
        },
        "parent": None, "source_image_region": list(primary.bbox),
        "confidence": cls["confidence"], "provenance": "OBSERVED",
        "validation": "not yet validated",
    }]
    for i, s in enumerate(primary.stones[:6]):
        components.append({
            "id": f"stone_{i:03d}", "type": "gemstone", "geometry_source": "detected circle",
            "parameters": {"diameter": _mm(2 * s["radius_px"], scale)},
            "parent": "body_000",
            "source_image_region": [s["center_px"][0] - s["radius_px"],
                                    s["center_px"][1] - s["radius_px"],
                                    s["center_px"][0] + s["radius_px"],
                                    s["center_px"][1] + s["radius_px"]],
            "confidence": 0.4, "provenance": "INFERRED",
            "validation": "unverified - stone detection can pick up specular reflections",
        })

    return JewelrySpec(
        category=cls["category"], category_confidence=cls["confidence"],
        images=analyses, measurements=measurements, components=components,
        scale=scale or {"mm_per_px": None, "provenance": "UNKNOWN",
                        "method": "no scale reference supplied"},
        unknowns=unknowns, assumptions=assumptions,
        evidence={"classification": cls,
                  "view_labels": view_labels or [f"view_{i}" for i in range(len(analyses))]},
    )


def _mm(px: float, scale: dict | None):
    if not scale or not scale.get("mm_per_px"):
        return None
    return round(px * scale["mm_per_px"], 3)


def to_ring_spec(spec: JewelrySpec, defaults: dict | None = None) -> dict:
    """Convert a reconstruction spec into ring build parameters.

    Only values with a real basis are transferred. Everything else falls back to
    a documented default and is flagged as an assumption in the build request.
    """
    from ..cad import sizing
    d = {"metal_id": "gold_18k_yellow", "head": "solitaire", "band_width_mm": 2.2,
         "band_thickness_mm": 1.7, "band_profile": "domed", "prong_count": 4}
    d.update(defaults or {})
    params = dict(d)
    derived, assumptions = [], []

    inner = None
    for m in spec.measurements:
        if m.name == "inner_diameter" and m.provenance in ("MEASURED", "USER_SUPPLIED"):
            inner = float(m.value)
    if inner:
        size = sizing.from_diameter(inner)
        params.update(size_system="mm_diameter", size_value=round(inner, 3))
        derived.append(f"inner diameter {inner} mm -> US {size.us} / EU {size.eu}")
    else:
        params.update(size_system="us", size_value=7)
        assumptions.append("Ring size not measurable from the photographs: defaulted to US 7 "
                           "(user must confirm).")
    stone = None
    for m in spec.measurements:
        if m.name == "stone_diameter" and m.provenance == "MEASURED":
            stone = float(m.value)
    if stone:
        params.update(gem_width_mm=round(stone, 3), carat=None, head="solitaire")
        derived.append(f"centre stone diameter {stone} mm from a Hough circle (confidence 0.45)")
    else:
        params.update(carat=0.5)
        assumptions.append("No stone detected: defaulted to a 0.50 ct round brilliant.")
    if spec.category != "ring":
        assumptions.append(f"Detected category was '{spec.category}'; the ring builder is being "
                           f"applied anyway as a first approximation - geometry will not match.")
    return {"ring_spec": params, "derived": derived, "assumptions": assumptions,
            "spec_digest": spec.digest()}
