"""Optical Physics Calculator for Metals & Faceted Gemstones.

Clearly distinguishes real-time WebGL PBR preview from physically accurate
offline multi-bounce ray tracing / caustic simulation.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, asdict
from typing import Dict, List

from ..materials import get_gemstone, get_metal


@dataclass
class OpticalPhysicsReport:
    metal_id: str
    metal_fresnel_preview_rgb: List[float]
    gemstone_id: str
    refractive_index: float
    critical_angle_tir_deg: float
    fresnel_normal_reflectance_r0: float
    brewster_angle_deg: float
    dispersion_bg: float
    beer_lambert_transmission_at_3mm: float
    preview_vs_ground_truth_note: str

    def to_dict(self) -> Dict:
        return asdict(self)


def analyze_optics(metal_id: str, gemstone_id: str) -> OpticalPhysicsReport:
    metal = get_metal(metal_id)
    gem = get_gemstone(gemstone_id)

    n = gem.refractive_index
    critical_deg = math.degrees(math.asin(1.0 / n))
    r0 = ((n - 1.0) / (n + 1.0)) ** 2
    brewster_deg = math.degrees(math.atan(n))
    # Beer-Lambert T = exp(-alpha * d)
    t_3mm = math.exp(-gem.absorption_coeff_per_mm * 3.0)

    return OpticalPhysicsReport(
        metal_id=metal.id,
        metal_fresnel_preview_rgb=list(metal.rgb_linear),
        gemstone_id=gem.id,
        refractive_index=n,
        critical_angle_tir_deg=round(critical_deg, 2),
        fresnel_normal_reflectance_r0=round(r0, 4),
        brewster_angle_deg=round(brewster_deg, 2),
        dispersion_bg=gem.dispersion_bg,
        beer_lambert_transmission_at_3mm=round(t_3mm, 4),
        preview_vs_ground_truth_note=(
            "WebGL Three.js MeshPhysicalMaterial provides real-time screen-space refraction & dispersion preview. "
            "Multi-bounce Total Internal Reflection (TIR) fire and refractive caustics require offline spectral path tracing (e.g., Cycles/LuxCore)."
        ),
    )
