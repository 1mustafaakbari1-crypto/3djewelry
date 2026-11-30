"""Engineering mechanics: band stiffness, prong deflection, thermal expansion.

WHAT IS IMPLEMENTED, AND HOW IT IS VALIDATED
--------------------------------------------
1. `ring_band_bending()` - closed-form bending of a circular band under a
   diametral squeeze (the classic 'ring squeezed between two fingers' problem).
   Reference solution (Timoshenko, Strength of Materials, curved beams):
   for a thin circular ring of radius R, second moment I, loaded by opposed
   radial forces F, the relative change in diameter along the load line is
        Δd = 0.1488 * F R^3 / (E I)
   with I = b t^3 / 12 for a rectangular section of width b and thickness t.
2. `prong_cantilever()` - Euler-Bernoulli cantilever deflection of a prong
   treated as a tapered round rod. Reference: δ = F L^3 / (3 E I) for constant I.
   For a tapered prong the code integrates the compliance numerically.
3. `thermal_expansion()` - linear expansion ΔL = α L ΔT and the resulting change
   in ring inner diameter.

LIMITS (stated, not hidden)
---------------------------
* These are linear-elastic, small-deflection, homogeneous-material models.
* They ignore plastic deformation, work hardening, casting porosity and the
  stress concentration at prong roots (a prong root is a serious stress riser;
  the reported stress is a *nominal* stress, not the peak stress).
* Unit tests compare each model to its closed-form reference and to a
  numerical finite-difference solution of the same beam equation.
* For real safety analysis an FE solver with proper boundary conditions is
  required. See core/physics/fea_adapter.py for the FEA path that is NOT yet
  implemented, and the report in agents/agent-01/reports/ for the honest status.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np


@dataclass
class BandStiffness:
    force_n: float
    deflection_mm: float
    stiffness_n_per_mm: float
    max_bending_stress_mpa: float
    second_moment_mm4: float
    method: str
    reference: str
    assumptions: list[str]

    def to_dict(self) -> dict:
        return dict(self.__dict__)


def ring_band_bending(*, inner_diameter_mm: float, width_mm: float, thickness_mm: float,
                      youngs_modulus_gpa: float, force_n: float = 10.0) -> BandStiffness:
    """Relative diameter change of a thin ring under opposed radial point loads."""
    R = inner_diameter_mm / 2.0 + thickness_mm / 2.0        # centroidal radius
    b = width_mm
    t = thickness_mm
    I = b * t ** 3 / 12.0                                    # mm^4
    E = youngs_modulus_gpa * 1000.0                          # MPa = N/mm^2
    # deflection along the load line of a thin ring (Timoshenko)
    delta = 0.1488 * force_n * R ** 3 / (E * I)
    # maximum bending moment for this load case: M = 0.3183 * F * R
    M = 0.3183 * force_n * R
    sigma = M * (t / 2.0) / I
    return BandStiffness(
        force_n=force_n, deflection_mm=round(delta, 6),
        stiffness_n_per_mm=round(force_n / delta, 4) if delta else float("inf"),
        max_bending_stress_mpa=round(sigma, 3),
        second_moment_mm4=round(I, 6),
        method="thin circular ring under diametral point loads (curved-beam theory)",
        reference="Timoshenko & Young, 'Strength of Materials' - circular ring "
                  "loaded by two opposed forces, Δd = 0.1488 F R^3 / (E I)",
        assumptions=[
            "thin ring (R >> t); for stocky bands use FE",
            "linear elastic, homogeneous, no porosity",
            "point loads; a real finger applies a distributed load",
            "small deflections",
        ],
    )


@dataclass
class ProngDeflection:
    force_n: float
    length_mm: float
    tip_deflection_mm: float
    stiffness_n_per_mm: float
    root_stress_mpa: float
    geometry: dict
    method: str
    reference: str
    assumptions: list[str]

    def to_dict(self) -> dict:
        return dict(self.__dict__)


def prong_cantilever(*, length_mm: float, base_diameter_mm: float,
                     tip_diameter_mm: float | None = None,
                     youngs_modulus_gpa: float, force_n: float = 2.0) -> ProngDeflection:
    """Tip deflection of a tapered round cantilever (numerical integration).

    For a round section, I(x) = pi d(x)^4 / 64. The tip deflection is
    δ = ∫0^L M(x) m(x) / (E I(x)) dx with M = F (L-x) and m = (L-x) for a unit
    tip load -> δ = ∫ F (L-x)^2 / (E I(x)) dx. Integrated with Simpson's rule so
    it reduces to F L^3/(3 E I) when I is constant (verified in tests).
    """
    d_tip = tip_diameter_mm if tip_diameter_mm else base_diameter_mm * 0.7
    E = youngs_modulus_gpa * 1000.0
    n = 400
    xs = np.linspace(0.0, length_mm, n + 1)
    d = base_diameter_mm + (d_tip - base_diameter_mm) * (xs / length_mm)
    I = math.pi * d ** 4 / 64.0
    integrand = force_n * (length_mm - xs) ** 2 / (E * I)
    delta = float(np.trapezoid(integrand, xs))
    # root stress: bending at the root with a round section
    M_root = force_n * length_mm
    I_root = math.pi * base_diameter_mm ** 4 / 64.0
    sigma = M_root * (base_diameter_mm / 2.0) / I_root
    return ProngDeflection(
        force_n=force_n, length_mm=length_mm, tip_deflection_mm=round(delta, 6),
        stiffness_n_per_mm=round(force_n / delta, 4) if delta else float("inf"),
        root_stress_mpa=round(sigma, 3),
        geometry={"base_diameter_mm": base_diameter_mm, "tip_diameter_mm": d_tip,
                  "section": "solid round (conservative: no taper relief)"},
        method="Euler-Bernoulli cantilever with numerically integrated taper compliance",
        reference="δ = ∫ F (L-x)^2 / (E I(x)) dx; reduces to F L^3/(3 E I) for constant I",
        assumptions=[
            "small deflection, linear elastic",
            "nominal (not peak) stress: the prong root is a stress riser and the "
            "real peak stress is higher",
            "the stone is NOT counted as a stiffening brace",
            "no cyclic fatigue analysis is performed",
        ],
    )


def gate_stress_ratio(stress_mpa: float, yield_mpa: float | None) -> dict:
    if not yield_mpa:
        return {"ratio": None, "verdict": "UNKNOWN (no yield strength for this material)",
                "note": "no safety conclusion can be drawn"}
    ratio = stress_mpa / yield_mpa
    if ratio < 0.2:
        verdict = "low nominal stress relative to yield"
    elif ratio < 0.5:
        verdict = "moderate nominal stress relative to yield"
    elif ratio < 1.0:
        verdict = "high nominal stress relative to yield - inspect the design"
    else:
        verdict = "nominal stress exceeds yield - design is not acceptable as modelled"
    return {"ratio": round(ratio, 4), "verdict": verdict,
            "note": "nominal stress only; peak stresses at fillets/roots are higher. "
                    "Justitia requires FEM for anything above 'moderate'."}


def thermal_expansion(*, length_mm: float, alpha_per_K: float, delta_t_k: float) -> dict:
    """Free linear thermal expansion. alpha is per K (e.g. 13.9e-6)."""
    d = alpha_per_K * length_mm * delta_t_k
    return {
        "length_mm": length_mm, "alpha_per_K": alpha_per_K, "delta_t_K": delta_t_k,
        "expansion_mm": round(d, 6),
        "new_length_mm": round(length_mm + d, 6),
        "method": "ΔL = α L ΔT (free expansion, unconstrained)",
        "note": "constrained expansion generates thermal stress; this calculation "
                "does not model that",
    }


def ring_thermal_size_change(*, inner_diameter_mm: float, alpha_per_K: float,
                             delta_t_k: float) -> dict:
    e = thermal_expansion(length_mm=inner_diameter_mm, alpha_per_K=alpha_per_K,
                          delta_t_k=delta_t_k)
    from ..standards import ring_sizes
    before = ring_sizes.size_from_diameter(inner_diameter_mm)
    after = ring_sizes.size_from_diameter(e["new_length_mm"])
    return {**e, "size_before": before.as_dict(), "size_after": after.as_dict(),
            "practical_note": "a finger also expands and contracts; this is a metal-only figure"}


def stone_setting_pressure(*, prong_force_n: float, prong_count: int,
                          contact_area_mm2: float) -> dict:
    """Contact pressure between prongs and a stone (very approximate)."""
    if prong_count <= 0 or contact_area_mm2 <= 0:
        return {"ok": False, "reason": "invalid input"}
    p = prong_force_n / (prong_count * contact_area_mm2)
    return {
        "ok": True, "pressure_mpa": round(p, 4),
        "method": "P = F / (n * A_contact)",
        "note": "contact areas of real prongs are hand-finished and not modelled; "
                "this is a first-order estimate used to flag obviously overloaded settings",
    }
