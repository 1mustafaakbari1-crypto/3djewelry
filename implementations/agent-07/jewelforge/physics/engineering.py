"""Engineering calculations: mass properties, structural screening, thermal.

Every number here comes from a documented formula applied to the real generated
geometry and published material data. All results are labelled
APPROXIMATE / SCREENING where a closed-form model is used instead of a solver.

What is deliberately NOT claimed
--------------------------------
* No finite-element solve is performed. A CalculiX adapter interface exists
  (`fea_adapter`) but no solver binary is present in this environment, so it
  returns NOT_AVAILABLE instead of pretending to have run.
* Stress numbers are closed-form thin-ring / cantilever estimates with all
  assumptions printed, suitable for design screening and for catching absurd
  proportions, not for certifying a setting.
"""
from __future__ import annotations

import math

import numpy as np

from ..materials import gem as gem_lookup, metal as metal_lookup


# ---------------------------------------------------------------------------
# mass properties
# ---------------------------------------------------------------------------
def mass_properties(assembly) -> dict:
    metal_mesh = assembly.metal_mesh()
    mp = {
        "method": "volume x published density per material; volumes from B-rep when "
                  "available, otherwise from the closed triangle mesh",
        "by_material": assembly.mass_report(),
    }
    try:
        vol = abs(metal_mesh.volume())
        com = metal_mesh.centroid()
        inertia = metal_mesh.inertia_tensor(density=1.0)
        density = _dominant_metal_density(assembly)
        mp.update({
            "metal_volume_mm3": round(vol, 4),
            "metal_surface_area_mm2": round(metal_mesh.area(), 4),
            "metal_centre_of_mass_mm": [round(float(x), 4) for x in com],
            "metal_inertia_g_mm2": (inertia * density).round(4).tolist() if density else None,
            "metal_density_g_cm3": density,
            "metal_mass_g": round(vol * density / 1000.0, 4) if density else None,
        })
    except Exception as exc:
        mp["error"] = str(exc)
    gems = []
    for c in assembly.gems:
        try:
            g = gem_lookup(c.material_id)
            v = abs(c.to_mesh().volume())
            gems.append({"component": c.id, "volume_mm3": round(v, 4),
                         "carat": round(v * g.density_g_mm3 / 0.2, 4),
                         "mass_g": round(v * g.density_g_mm3, 4)})
        except Exception as exc:
            gems.append({"component": c.id, "error": str(exc)})
    mp["gems"] = gems
    mp["total_carat"] = round(sum(g.get("carat", 0) for g in gems), 4)
    mp["bounds"] = assembly.bounds()
    return mp


def _dominant_metal_density(assembly) -> float | None:
    best, best_v = None, 0.0
    for c in assembly.metals:
        try:
            v = abs(c.volume_mm3())
        except Exception:
            continue
        d = metal_lookup(c.material_id).density_g_cm3
        if d and v > best_v:
            best, best_v = d, v
    return best


# ---------------------------------------------------------------------------
# structural screening
# ---------------------------------------------------------------------------
def ring_section_properties(assembly) -> dict:
    shank = None
    for c in assembly.metals:
        if c.kind == "shank":
            shank = c
            break
    if shank is None:
        return {}
    p = shank.params
    w = float(p.get("band_width_mm", 2.0))       # axial width
    t = float(p.get("band_thickness_mm", 1.5))   # radial thickness
    r_in = float(p.get("inner_diameter_mm", 17.0)) / 2
    area = w * t
    i_axial = w * t ** 3 / 12.0      # bending about the axis tangent (radial deflection)
    i_radial = t * w ** 3 / 12.0
    return {"width_mm": w, "thickness_mm": t, "inner_radius_mm": r_in,
            "section_area_mm2": round(area, 4),
            "second_moment_radial_mm4": round(i_axial, 4),
            "second_moment_axial_mm4": round(i_radial, 4),
            "section_modulus_radial_mm3": round(i_axial / (t / 2), 4)}


def band_hoop_stress(assembly, load_n: float = 50.0) -> dict:
    """Screening estimate for a band squeezed across a diameter (thin-ring theory).

    For a closed circular ring of radius R under a diametral point load F:
        max bending moment  M = F R / pi          (0.318 F R)
        hoop (bending) stress sigma = M / Z
    Thin-ring theory ignores curved-beam correction and the section taper, so the
    result is a screening value only.
    """
    sec = ring_section_properties(assembly)
    if not sec:
        return {"available": False, "reason": "no shank component"}
    metal = _dominant_metal(assembly)
    E = (metal.record.get("youngs_modulus_gpa") or 0) * 1000.0  # MPa
    yield_mpa = metal.record.get("yield_strength_mpa")
    M = load_n * sec["inner_radius_mm"] / math.pi
    Z = sec["section_modulus_radial_mm3"]
    sigma = M / Z  # N*mm / mm^3 = MPa
    deflection = (load_n * sec["inner_radius_mm"] ** 3) / (E * sec["second_moment_radial_mm4"]) if E else None
    return {
        "model": "thin circular ring, diametral point load - APPROXIMATE SCREENING",
        "assumptions": ["rectangular section w x t", "thin-ring theory (no curved-beam factor)",
                        "linear elastic", "single static load, no fatigue"],
        "inputs": {"load_n": load_n, "section": sec, "E_mpa": E,
                   "yield_mpa": yield_mpa, "alloy": metal.id},
        "max_bending_moment_nmm": round(M, 3),
        "max_stress_mpa": round(sigma, 3),
        "safety_factor_vs_yield": None if not yield_mpa else round(yield_mpa / sigma, 2),
        "elastic_radial_deflection_mm": None if deflection is None else round(deflection, 5),
        "verdict": _screening_verdict(sigma, yield_mpa),
    }


def prong_deflection(assembly, load_n: float = 10.0) -> dict:
    """Cantilever prong model: delta = F L^3 / (3 E I), sigma = F L c / I."""
    prongs = assembly.by_kind("prong")
    if not prongs:
        return {"available": False, "reason": "no prong components"}
    metal = _dominant_metal(assembly)
    E = (metal.record.get("youngs_modulus_gpa") or 0) * 1000.0
    yield_mpa = metal.record.get("yield_strength_mpa")
    rows = []
    for c in prongs:
        d = float(c.params.get("diameter_mm", 0.7))
        tip_y = float(c.params.get("tip_y_mm", 0.0))
        girdle = None
        for g in assembly.gems:
            if g.id == "center_stone":
                girdle = float(g.params.get("position_y_mm", tip_y))
        L = max(abs(tip_y - (girdle or tip_y)) * 3.0, 1.0)  # free length approximation
        I = math.pi * d ** 4 / 64.0
        c_ = d / 2
        M = load_n * L
        sigma = M * c_ / I
        delta = (load_n * L ** 3) / (3 * E * I) if E else None
        rows.append({"prong": c.id, "diameter_mm": d, "free_length_mm": round(L, 3),
                     "stress_mpa": round(sigma, 2),
                     "deflection_mm": None if delta is None else round(delta, 5),
                     "safety_factor": None if not yield_mpa else round(yield_mpa / sigma, 2)})
    worst = max(rows, key=lambda r: r["stress_mpa"])
    return {
        "model": "cantilever beam with circular section - APPROXIMATE SCREENING",
        "assumptions": ["prong treated as a straight cantilever (curvature ignored)",
                        "free length taken as 3x the distance from tip to girdle plane",
                        "load applied at the tip perpendicular to the prong axis",
                        "no plastic deformation, no fatigue, no stone/prong contact stiffness"],
        "load_n": load_n,
        "prongs": rows,
        "worst_prong": worst["prong"],
        "max_stress_mpa": worst["stress_mpa"],
        "verdict": _screening_verdict(worst["stress_mpa"], yield_mpa),
    }


def stone_retention(assembly) -> dict:
    """Geometric retention check: how much of the girdle do the prongs cover?"""
    gems = [g for g in assembly.gems if g.id == "center_stone"]
    prongs = assembly.by_kind("prong")
    if not gems or not prongs:
        return {"available": False, "reason": "no centre stone or no prongs"}
    g = gems[0]
    w = float(g.params.get("width_mm", 1.0))
    d = float(prongs[0].params.get("diameter_mm", 0.7))
    n = len(prongs)
    coverage = n * d / (math.pi * w)
    return {
        "method": "geometric coverage of the girdle circumference by prong contact width",
        "prong_count": n, "prong_diameter_mm": d, "girdle_diameter_mm": w,
        "coverage_fraction": round(coverage, 4),
        "guideline": ">= 0.10 is a common bench rule of thumb; not a certification",
        "verdict": "PASS" if coverage >= 0.10 else "REQUIRES_ENGINEERING_REVIEW",
        "note": "Contact area, metal hardness and setting quality are not modelled. "
                "A qualified setter must confirm retention.",
    }


def _dominant_metal(assembly):
    best, best_v = None, -1
    for c in assembly.metals:
        try:
            v = abs(c.volume_mm3())
        except Exception:
            continue
        if v > best_v:
            best, best_v = c, v
    return metal_lookup(best.material_id) if best else None


def _screening_verdict(sigma: float, yield_mpa: float | None) -> str:
    if not yield_mpa:
        return "UNKNOWN (no yield data)"
    sf = yield_mpa / sigma
    if sf >= 3:
        return "PASS (screening only)"
    if sf >= 1.5:
        return "REQUIRES_ENGINEERING_REVIEW"
    return "FAIL (screening)"


# ---------------------------------------------------------------------------
# thermal
# ---------------------------------------------------------------------------
def thermal_expansion(assembly, delta_t_k: float = 30.0) -> dict:
    """Ring size drift from thermal expansion (real, small, and worth knowing)."""
    sec = ring_section_properties(assembly)
    metal = _dominant_metal(assembly)
    if not sec or metal is None:
        return {"available": False}
    alpha = metal.record.get("thermal_expansion_per_k")
    if not alpha:
        return {"available": False, "reason": "no expansion coefficient for this alloy"}
    d0 = sec["inner_radius_mm"] * 2
    d1 = d0 * (1 + alpha * delta_t_k)
    circ0, circ1 = math.pi * d0, math.pi * d1
    return {
        "alloy": metal.id, "alpha_per_k": alpha, "delta_t_k": delta_t_k,
        "inner_diameter_mm_before": round(d0, 4), "inner_diameter_mm_after": round(d1, 4),
        "delta_diameter_mm": round(d1 - d0, 5),
        "circumference_mm_before": round(circ0, 4), "circumference_mm_after": round(circ1, 4),
        "us_size_before": round((circ0 - 36.54) / 2.55, 3),
        "us_size_after": round((circ1 - 36.54) / 2.55, 3),
        "method": "linear thermal expansion applied to the inner diameter; stone and "
                  "setting expansion not included (different material)",
        "model": "APPROXIMATE",
    }


def casting_shrinkage(assembly, linear_shrinkage_pct: float = 1.4) -> dict:
    """Pattern oversize needed for alloy shrinkage (a design input, not a check)."""
    return {
        "model": "APPROXIMATE - uniform linear shrinkage assumption",
        "assumed_linear_shrinkage_pct": linear_shrinkage_pct,
        "pattern_scale_factor": round(1.0 + linear_shrinkage_pct / 100.0, 5),
        "note": "Real shrinkage depends on alloy, section thickness, mold temperature and "
                "feeding. Supplying a single percentage is a starting point for pattern "
                "compensation, not a manufacturing instruction.",
        "requires_engineering_review": True,
    }


# ---------------------------------------------------------------------------
# FEA adapter (honest NOT_AVAILABLE)
# ---------------------------------------------------------------------------
def fea_adapter() -> dict:
    import shutil
    ccx = shutil.which("ccx") or shutil.which("calculix")
    return {
        "solver": "CalculiX (ccx)",
        "available": bool(ccx),
        "path": ccx,
        "status": "NOT_IMPLEMENTED" if not ccx else "INTERFACE_ONLY",
        "detail": "A mesh->INP writer and result reader are specified but no solver binary "
                  "exists in this environment, so no FEA result is produced. Structural "
                  "numbers in this module are closed-form screening estimates.",
    }


def full_report(assembly) -> dict:
    return {
        "mass_properties": mass_properties(assembly),
        "band_screening": band_hoop_stress(assembly),
        "prong_screening": prong_deflection(assembly),
        "stone_retention": stone_retention(assembly),
        "thermal": thermal_expansion(assembly),
        "casting_shrinkage": casting_shrinkage(assembly),
        "fea": fea_adapter(),
        "units": "mm, g, MPa, N",
        "disclaimer": "Closed-form screening only. No FEA was run. Results must not be used "
                      "as a structural certification.",
    }
