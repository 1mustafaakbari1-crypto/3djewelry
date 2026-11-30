"""Reconstruction: from an analysed image (or a short multi-view set) to a CAD design.

The design decision this module encodes
---------------------------------------
A single photograph cannot determine hidden geometry. So this module does not attempt a
surface reconstruction. It produces a **parametric constraint set** which is then realised
by the CAD kernel, exactly like a jewellery CAD technician would work from a photo:

    measured silhouette + measured scale  ->  band width / inner diameter / outer diameter
    detected stone candidates            ->  centre stone size (with confidence)
    detected interior void shape         ->  finger opening (the ring's inner diameter)
    unknown third dimension (band depth) ->  INFERRED, from profile defaults

Multi-view input is supported in the only way that is honest without a full SfM pipeline:
several views of the *same* object are analysed independently and their measurements are
fused (median with an outlier report). Fusion reduces perspective noise; it does not
reconstruct hidden surfaces.

Every parameter in the output carries an Evidence tag, so the UI can show the user exactly
which numbers came from their photo, which they typed, and which the software assumed.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from ..cad import profiles as profile_lib
from ..cad.rings import PROFILE_DEFAULT, RingDesign, StoneSpec
from ..evidence import Confidence, Evidence, Quant
from . import analyse as cv


@dataclass
class ReconstructedParam:
    name: str
    value: float | None
    unit: str
    evidence: Evidence
    confidence: Confidence
    note: str = ""

    def as_dict(self) -> dict:
        return {
            "name": self.name,
            "value": None if self.value is None else round(float(self.value), 3),
            "unit": self.unit,
            "evidence": self.evidence.value,
            "confidence": self.confidence.value,
            "note": self.note,
        }


@dataclass
class Reconstruction:
    category: str
    category_confidence: str
    params: dict[str, ReconstructedParam]
    design: RingDesign
    images: list[dict] = field(default_factory=list)
    fusion: dict = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    source_images: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "category": self.category,
            "category_confidence": self.category_confidence,
            "parameters": {k: v.as_dict() for k, v in self.params.items()},
            "design": self.design.as_dict(),
            "images": self.images,
            "fusion": self.fusion,
            "warnings": self.warnings,
            "source_images": self.source_images,
            "method": "parametric constraint reconstruction from measured image features; "
                      "hidden geometry is inferred from symmetry and profile defaults",
        }

    def unknowns(self) -> list[str]:
        return [k for k, v in self.params.items() if v.evidence is Evidence.UNKNOWN]


# ---------------------------------------------------------------------------
# stone size from the trade diameter/carat relation
# ---------------------------------------------------------------------------

_ROUND_BRILLIANT_REGRESSION = (0.0101, 0.0001)   # carat ~ a*d^b from the published curve


def carat_to_diameter(carat: float) -> float:
    """Round-brilliant diameter from carat using the published trade curve (n=8 samples)."""
    ds = np.array([4.0, 5.0, 5.5, 6.0, 6.5, 7.0, 7.5, 8.0, 9.0, 10.0])
    cs = np.array([0.25, 0.50, 0.66, 0.84, 1.00, 1.28, 1.67, 2.00, 2.75, 3.87])
    a, b = np.polyfit(np.log(ds), np.log(cs), 1)
    return float(np.exp((math.log(max(carat, 1e-6)) - b) / a))


def diameter_to_carat(diameter_mm: float) -> float:
    ds = np.array([4.0, 5.0, 5.5, 6.0, 6.5, 7.0, 7.5, 8.0, 9.0, 10.0])
    cs = np.array([0.25, 0.50, 0.66, 0.84, 1.00, 1.28, 1.67, 2.00, 2.75, 3.87])
    a, b = np.polyfit(np.log(ds), np.log(cs), 1)
    return float(np.exp(a * math.log(max(diameter_mm, 1e-6)) + b))


# ---------------------------------------------------------------------------
# single-image reconstruction
# ---------------------------------------------------------------------------

def _pick_profile(sil: dict) -> tuple[str, str]:
    """Choose a band profile from silhouette evidence, stating why."""
    aspect = sil.get("aspect_ratio") or 1.0
    if aspect > 0.98:
        return "flat", "silhouette is round: a flat or domed band is not distinguishable"
    return "flat", "no profile evidence in a single view: flat section assumed"


def from_image(path: str, known_inner_diameter_mm: float | None = None,
               known_band_width_mm: float | None = None,
               known_stone_mm: float | None = None,
               metal: str = "gold_18k_yellow",
               size_system: str = "diameter",
               size_value: float | None = None) -> Reconstruction:
    """Build a parametric design from one photograph."""
    ana = cv.analyse(path, known_length_mm=known_inner_diameter_mm)
    sil = ana["silhouette"]
    calib = ana["calibration"]
    params: dict[str, ReconstructedParam] = {}
    warnings: list[str] = list(ana["limits"])

    # ---- inner diameter ---------------------------------------------------
    if known_inner_diameter_mm is not None:
        params["inner_diameter_mm"] = ReconstructedParam(
            "inner_diameter_mm", known_inner_diameter_mm, "mm", Evidence.USER_SUPPLIED,
            Confidence.HIGH, "supplied by the operator and used as the scale reference")
    else:
        params["inner_diameter_mm"] = ReconstructedParam(
            "inner_diameter_mm", None, "mm", Evidence.UNKNOWN, Confidence.LOW,
            "no scale reference: the finger opening cannot be measured from pixels alone")

    # ---- band width -------------------------------------------------------
    if known_band_width_mm is not None:
        params["band_width_mm"] = ReconstructedParam(
            "band_width_mm", known_band_width_mm, "mm", Evidence.USER_SUPPLIED,
            Confidence.HIGH, "supplied by the operator")
    elif calib and "band_width_mm" in ana["measurements"]:
        bw = ana["measurements"]["band_width_mm"]["value"]
        params["band_width_mm"] = ReconstructedParam(
            "band_width_mm", bw, "mm", Evidence.MEASURED, Confidence.LOW,
            "measured from silhouette thickness; a single view under-reports the width of a "
            "tilted ring, so this is a starting value")
    else:
        params["band_width_mm"] = ReconstructedParam(
            "band_width_mm", None, "mm", Evidence.UNKNOWN, Confidence.LOW,
            "no scale and no operator value")

    # ---- band thickness (the third dimension: never observable face-on) ----
    bw = params["band_width_mm"].value
    inferred_t = None if bw is None else round(max(1.6, bw * 0.34), 2)
    params["band_thickness_mm"] = ReconstructedParam(
        "band_thickness_mm", inferred_t, "mm", Evidence.INFERRED, Confidence.LOW,
        "the band's radial thickness faces the camera and is not visible in a face-on photo; "
        "inferred from the band width (0.34x) using typical proportions")

    # ---- stone ------------------------------------------------------------
    stones = ana["stones"]
    stone_mm = None
    stone_evidence = Evidence.UNKNOWN
    stone_conf = Confidence.LOW
    stone_note = "no stone detected in the image"
    if known_stone_mm is not None:
        stone_mm = known_stone_mm
        stone_evidence = Evidence.USER_SUPPLIED
        stone_conf = Confidence.HIGH
        stone_note = "supplied by the operator"
    elif calib and stones["count"]:
        cand = stones["candidates"][0]
        stone_mm = round(cand["diameter_px"] * calib["mm_per_px"], 2)
        stone_evidence = Evidence.MEASURED
        stone_conf = Confidence(cand["confidence"])
        stone_note = (f"largest Hough circle candidate ({cand['diameter_px']} px) scaled by the "
                      f"calibration; verify against the real stone, metal highlights can be "
                      f"mistaken for stones")
    elif stones["count"]:
        stone_note = ("stone candidate found but no scale reference, so its size is UNKNOWN")
    params["centre_stone_mm"] = ReconstructedParam(
        "centre_stone_mm", stone_mm, "mm", stone_evidence, stone_conf, stone_note)
    if stone_mm:
        params["centre_stone_carat_estimate"] = ReconstructedParam(
            "centre_stone_carat_estimate", round(diameter_to_carat(stone_mm), 3), "ct",
            Evidence.INFERRED, Confidence.LOW,
            "from the published round-brilliant carat/diameter curve, for a diamond; "
            "other materials have different densities")

    # ---- tone -------------------------------------------------------------
    params["metal_tone"] = ReconstructedParam(
        "metal_tone", None, "tone", Evidence.OBSERVED, Confidence.MEDIUM,
        f"observed appearance: {ana['metal_tone'].get('tone', 'n/a')}; tone does not "
        f"prove alloy composition")

    # ---- design -----------------------------------------------------------
    profile_id, why = _pick_profile(sil)
    inner_d = params["inner_diameter_mm"].value
    if inner_d is None:
        inner_d = 17.3
        warnings.append(
            "No scale reference was supplied. The model is built at a default US 7 / 17.3 mm "
            "inner diameter and the user MUST correct the size before manufacturing.")
    width = params["band_width_mm"].value if params["band_width_mm"].value else None
    thickness = params["band_thickness_mm"].value if params["band_thickness_mm"].value else None
    head = "prong4" if (stones["count"] or stone_mm) else "none"
    stone_len = stone_mm if stone_mm else 6.5
    if stone_mm is None and stones["count"]:
        warnings.append("A stone was detected but its size is unknown; 6.5 mm (1 ct diamond "
                        "equivalent) is used and marked INFERRED.")

    design = RingDesign(
        size_system="diameter",
        size=round(inner_d, 3),
        profile=profile_id,
        band_width_mm=width,
        band_thickness_mm=thickness,
        metal=metal,
        head=head,
        stone=StoneSpec(cut="round_brilliant", length_mm=round(stone_len, 2),
                        material="diamond"),
    )

    warnings.append("Profile selection: " + why)
    warnings.append(
        "This is a parametric reconstruction, not a photogrammetric one. The hidden side of "
        "the band is generated by revolving the visible section, which is a stated inference.")

    recon = Reconstruction(
        category=ana["category"]["category"],
        category_confidence=ana["category"]["confidence"],
        params=params,
        design=design,
        images=[ana],
        warnings=warnings,
        source_images=[path],
    )
    recon.fusion = {"views": 1, "method": "single view"}
    return recon


# ---------------------------------------------------------------------------
# multi-view fusion
# ---------------------------------------------------------------------------

def from_images(paths: list[str], known_inner_diameter_mm: float | None = None,
                **kwargs) -> Reconstruction:
    """Analyse several views and fuse their measurements.

    Fusion is a median with an outlier report. With fewer than three views the median is
    reported as weak evidence and the spread is shown, because two views cannot distinguish
    a real disagreement from a measurement error.
    """
    if not paths:
        raise ValueError("at least one image is required")
    if len(paths) == 1:
        return from_image(paths[0], known_inner_diameter_mm=known_inner_diameter_mm, **kwargs)

    analyses = []
    for p in paths:
        try:
            analyses.append(cv.analyse(p, known_length_mm=known_inner_diameter_mm))
        except Exception as exc:
            analyses.append({"source": p, "error": f"{type(exc).__name__}: {exc}"})
    good = [a for a in analyses if "error" not in a]
    if not good:
        raise cv.ImageError("none of the supplied images could be analysed")

    def fuse(key: str, sub: str | None = None) -> dict:
        vals = []
        for a in good:
            node = a["measurements"].get(key, {}) if sub is None else a.get(sub, {}).get(key, {})
            if isinstance(node, dict) and node.get("value") is not None:
                vals.append(float(node["value"]))
        if not vals:
            return {"value": None, "n": 0}
        med = float(np.median(vals))
        spread = float(np.max(vals) - np.min(vals))
        return {"value": round(med, 3), "n": len(vals), "min": round(min(vals), 3),
                "max": round(max(vals), 3), "spread": round(spread, 3),
                "outlier_view_indices": [i for i, v in enumerate(vals) if abs(v - med) > max(0.5, 0.15 * med)]}

    fusion = {"views": len(good), "failed_views": len(analyses) - len(good),
              "band_width_mm": fuse("band_width_mm"),
              "outer_diameter_mm": fuse("outer_diameter_mm"),
              "category_votes": {}}
    for a in good:
        c = a["category"]["category"]
        fusion["category_votes"][c] = fusion["category_votes"].get(c, 0) + 1

    base = from_image(paths[0], known_inner_diameter_mm=known_inner_diameter_mm, **kwargs)
    bw = fusion["band_width_mm"]
    if bw["value"] is not None and base.params["band_width_mm"].evidence is not Evidence.USER_SUPPLIED:
        base.params["band_width_mm"] = ReconstructedParam(
            "band_width_mm", bw["value"], "mm", Evidence.MEASURED,
            Confidence.MEDIUM if bw["n"] >= 3 and bw["spread"] < 1.0 else Confidence.LOW,
            f"median of {bw['n']} views (spread {bw['spread']} mm)")
        base.design.band_width_mm = bw["value"]
        t = round(max(1.6, bw["value"] * 0.34), 2)
        base.design.band_thickness_mm = t
        base.params["band_thickness_mm"] = ReconstructedParam(
            "band_thickness_mm", t, "mm", Evidence.INFERRED, Confidence.LOW,
            "inferred from the fused band width; never directly observable face-on")

    base.images = analyses
    base.source_images = paths
    base.fusion = fusion
    base.warnings.append(
        f"Fused {len(good)} views by median. This reduces perspective noise; it does NOT "
        f"reconstruct hidden surfaces (no bundle adjustment / SfM is run).")
    if len(good) == 2:
        base.warnings.append("Only two views: the median of two samples is weak evidence.")
    return base
