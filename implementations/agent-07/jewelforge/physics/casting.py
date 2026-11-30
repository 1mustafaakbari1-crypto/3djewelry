"""Casting-oriented calculations (Chvorinov modulus screening) and optics.

This is a rule-based assessment, NOT a casting simulation. There is no melt-flow,
no thermal field, no porosity prediction.
"""
from __future__ import annotations

import math


def chvorinov(volume_mm3: float, surface_area_mm2: float, k_s_per_mm2: float = 1.0) -> dict:
    """Solidification modulus M = V/A, solidification time t = k * M^2."""
    if surface_area_mm2 <= 0:
        return {"available": False}
    m = volume_mm3 / surface_area_mm2
    return {
        "model": "Chvorinov's rule (screening)",
        "modulus_mm": round(m, 4),
        "relative_solidification_time_s_per_k": round(k_s_per_mm2 * m ** 2, 4),
        "interpretation": "larger modulus = slower solidification = last region to freeze; "
                          "the feed path must stay liquid longer than the part",
    }


def sprue_check(part_volume_mm3: float, part_area_mm2: float, sprue_diameter_mm: float,
                sprue_length_mm: float) -> dict:
    sprue_v = math.pi * (sprue_diameter_mm / 2) ** 2 * sprue_length_mm
    sprue_a = 2 * math.pi * (sprue_diameter_mm / 2) * sprue_length_mm + \
        2 * math.pi * (sprue_diameter_mm / 2) ** 2
    part = chvorinov(part_volume_mm3, part_area_mm2)
    sprue = chvorinov(sprue_v, sprue_a)
    ok = sprue["modulus_mm"] > part["modulus_mm"]
    return {
        "model": "Chvorinov modulus comparison (screening) - NOT a feed-path simulation",
        "part": part, "sprue": sprue,
        "sprue_modulus_mm": sprue["modulus_mm"],
        "verdict": "PASS (screening)" if ok else "REQUIRES_ENGINEERING_REVIEW",
        "detail": "sprue modulus should exceed the part modulus so the sprue feeds the casting",
        "inputs": {"sprue_diameter_mm": sprue_diameter_mm, "sprue_length_mm": sprue_length_mm},
    }


def casting_checklist() -> list[dict]:
    return [
        {"item": "Sprue placement and feed paths", "status": "NOT_IMPLEMENTED",
         "detail": "Sprue position optimisation is not automated; a heuristic diameter is "
                   "suggested in the manufacturing assessment."},
        {"item": "Melt flow / turbulence", "status": "NOT_IMPLEMENTED",
         "detail": "Requires a CFD or casting simulation package. A checklist is not a simulation."},
        {"item": "Solidification / shrinkage porosity", "status": "APPROXIMATE",
         "detail": "Only Chvorinov modulus screening is available."},
        {"item": "Mold expansion and alloy shrinkage compensation", "status": "APPROXIMATE",
         "detail": "A single linear shrinkage factor is provided; real values depend on alloy "
                   "and section thickness."},
        {"item": "Burnout schedule compatibility", "status": "REQUIRES_ENGINEERING_REVIEW",
         "detail": "Depends on resin and investment manufacturer data; not modelled."},
        {"item": "Feed distance from sprue", "status": "NOT_IMPLEMENTED"},
    ]


def optics(gem_record: dict) -> dict:
    """Optical constants and what the renderer can/cannot do with them."""
    n = gem_record.get("refractive_index")
    disp = gem_record.get("dispersion_abbe")
    out = {"gem": gem_record.get("id"), "refractive_index": n}
    if n:
        out["critical_angle_deg"] = round(math.degrees(math.asin(1.0 / n)), 3)
        out["fresnel_r0_normal_incidence"] = round(((n - 1) / (n + 1)) ** 2, 4)
    out["dispersion"] = disp
    out["fire_note"] = ("Dispersion is rendered as a material parameter (chromatic spread in "
                        "the PBR transmission approximation). No spectral ray tracing, no "
                        "caustics, no facet-to-facet internal path is computed.")
    out["renderer_class"] = "real-time PBR preview (three.js MeshPhysicalMaterial)"
    out["physical_optics"] = "NOT_IMPLEMENTED (no path tracer / no caustic solver)"
    return out
