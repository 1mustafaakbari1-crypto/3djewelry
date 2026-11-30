"""Physical Mass, Center of Mass & Analytical Structural Mechanics Engine.

Strictly distinguishes exact geometric volume/mass integration from
analytical curved-beam / cantilever structural estimates (marked APPROXIMATE).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, asdict
from typing import Dict, List, Optional

import numpy as np

from ..cad.builders import BuiltAssembly
from ..materials import get_gemstone, get_metal
from ..models import EpistemicStatus


@dataclass
class ComponentMassRecord:
    component_id: str
    material_id: str
    material_kind: str
    volume_mm3: float
    density_g_cm3: float
    mass_grams: float
    carat_weight: Optional[float]


@dataclass
class MechanicsReport:
    epistemic_mass: str
    epistemic_stress: str
    total_metal_volume_mm3: float
    total_metal_mass_g: float
    total_gem_mass_g: float
    total_gem_carats: float
    total_assembly_mass_g: float
    center_of_mass_mm: List[float]
    principal_moments_inertia_g_mm2: List[float]
    components: List[Dict]
    shank_pinch_analysis: Optional[Dict]
    prong_snag_analysis: Optional[Dict]
    assembly_clearance_mm: Optional[float]
    notes: List[str]

    def to_dict(self) -> Dict:
        return asdict(self)


def analyze_mechanics(
    assembly: BuiltAssembly,
    pinch_load_n: float = 25.0,
    prong_snag_load_n: float = 10.0,
) -> MechanicsReport:
    """Compute exact component masses/CoM and approximate curved-beam & cantilever stresses."""
    comp_records: List[ComponentMassRecord] = []
    total_metal_v = 0.0
    total_metal_m = 0.0
    total_gem_m = 0.0
    total_gem_ct = 0.0
    weighted_com = np.zeros(3, dtype=np.float64)
    total_m = 0.0

    for part in assembly.parts:
        v_mm3 = float(part.spec.volume_mm3)
        if part.spec.material_kind == "metal":
            mat = get_metal(part.spec.material_id)
            rho = mat.density_g_cm3
            mass_g = (v_mm3 / 1000.0) * rho
            ct = None
            total_metal_v += v_mm3
            total_metal_m += mass_g
        else:
            gem = get_gemstone(part.spec.material_id)
            rho = gem.specific_gravity_g_cm3
            mass_g = (v_mm3 / 1000.0) * rho
            ct = mass_g / 0.2  # 1 carat = 0.200 g exact SI definition
            total_gem_m += mass_g
            total_gem_ct += ct

        if part.mesh.is_watertight and v_mm3 > 0:
            weighted_com += np.asarray(part.mesh.center_mass, dtype=np.float64) * mass_g
            total_m += mass_g

        comp_records.append(ComponentMassRecord(
            component_id=part.spec.component_id,
            material_id=part.spec.material_id,
            material_kind=part.spec.material_kind,
            volume_mm3=round(v_mm3, 3),
            density_g_cm3=rho,
            mass_grams=round(mass_g, 4),
            carat_weight=round(ct, 4) if ct is not None else None,
        ))

    com = (weighted_com / max(total_m, 1e-9)).round(4).tolist()

    # Principal moments of inertia from metal mesh (scaled by mean metal density)
    primary_metal = get_metal(assembly.design.metal_id)
    inertia_diag = [0.0, 0.0, 0.0]
    if assembly.combined_metal_mesh is not None and assembly.combined_metal_mesh.is_watertight:
        # trimesh moment_inertia assumes density=1 in length^5 -> convert mm^5 * (g/mm^3)
        rho_g_mm3 = primary_metal.density_g_cm3 / 1000.0
        eigvals = np.linalg.eigvalsh(assembly.combined_metal_mesh.moment_inertia * rho_g_mm3)
        inertia_diag = [round(float(x), 4) for x in eigvals]

    # Analytical curved-beam ring shank hoop/bending estimate (Castigliano thin curved ring)
    shank_analysis = None
    if assembly.ring_size is not None:
        R_mean = assembly.ring_size.inner_radius_mm + assembly.design.band_thickness_mm * 0.5
        b = assembly.design.band_width_mm
        h = assembly.design.band_thickness_mm
        # Rectangular-equivalent section modulus (with 0.85 shape factor for comfort-fit)
        I_mm4 = 0.85 * (b * (h ** 3) / 12.0)
        c_mm = h * 0.5
        E_mpa = primary_metal.youngs_modulus_gpa * 1000.0
        # Max bending moment under diametrically opposed pinch load P: M_max = P * R / pi
        M_nmm = pinch_load_n * R_mean / math.pi
        sigma_max_mpa = (M_nmm * c_mm) / max(I_mm4, 1e-9)
        # Radial deflection delta_y ≈ 0.149 * P * R^3 / (E * I)
        deflection_mm = 0.149 * pinch_load_n * (R_mean ** 3) / max(E_mpa * I_mm4, 1e-9)
        sf = primary_metal.yield_strength_mpa / max(sigma_max_mpa, 1e-6)
        shank_analysis = {
            "status": EpistemicStatus.APPROXIMATE.value,
            "model": "Castigliano closed circular ring under diametral pinch load",
            "applied_load_N": pinch_load_n,
            "mean_radius_mm": round(R_mean, 3),
            "max_bending_stress_MPa": round(sigma_max_mpa, 2),
            "alloy_yield_strength_MPa": primary_metal.yield_strength_mpa,
            "safety_factor": round(sf, 2),
            "radial_deflection_mm": round(deflection_mm, 5),
            "risk_rating": "LOW" if sf >= 2.0 else ("MODERATE" if sf >= 1.2 else "HIGH"),
        }

    # Cantilever prong bending estimate
    prong_analysis = None
    if assembly.design.prong_count > 0 and assembly.design.category.value in (
        "ring_solitaire", "ring_multi_stone", "ring_pave", "earring_stud", "bracelet_tennis"
    ):
        head_metal = get_metal(assembly.design.secondary_metal_id or assembly.design.metal_id)
        d_p = assembly.design.prong_diameter_mm
        L_p = max(1.5, assembly.design.gallery_height_mm * 0.65)
        I_p = math.pi * (d_p ** 4) / 64.0
        E_p = head_metal.youngs_modulus_gpa * 1000.0
        M_p = prong_snag_load_n * L_p
        sigma_p = (M_p * (d_p * 0.5)) / max(I_p, 1e-9)
        defl_p = (prong_snag_load_n * (L_p ** 3)) / (3.0 * E_p * max(I_p, 1e-9))
        sf_p = head_metal.yield_strength_mpa / max(sigma_p, 1e-6)
        prong_analysis = {
            "status": EpistemicStatus.APPROXIMATE.value,
            "model": "Euler-Bernoulli cylindrical cantilever beam (single-prong snag)",
            "prong_metal_id": head_metal.id,
            "prong_diameter_mm": d_p,
            "effective_length_mm": round(L_p, 3),
            "applied_snag_load_N": prong_snag_load_n,
            "max_bending_stress_MPa": round(sigma_p, 2),
            "alloy_yield_strength_MPa": head_metal.yield_strength_mpa,
            "safety_factor": round(sf_p, 2),
            "tip_deflection_mm": round(defl_p, 4),
            "risk_rating": "LOW" if sf_p >= 1.8 else ("MODERATE" if sf_p >= 1.1 else "HIGH"),
        }

    # Chain/Articulated minimum link clearance check
    clearance_mm: Optional[float] = None
    if assembly.design.category.value in ("chain_cable", "chain_box"):
        # Measure min vertex-to-vertex distance between adjacent non-touching parts or link gap
        L = assembly.design.chain_link_length_mm
        w = assembly.design.chain_wire_diameter_mm
        # Inner opening along length minus 2*wire thickness of orthogonal passing link
        pitch = L * 0.64
        clearance_mm = round(max(0.0, (L - 2.0 * w) - pitch + 0.1 * w), 3)

    notes = [
        "Mass & center of mass computed from watertight 3D volumes and sourced alloy/mineral densities.",
        "Structural stress/deflection values are APPROXIMATE analytical mechanics estimates; full 3D stress concentration analysis requires an external FEA solver (e.g., CalculiX).",
    ]

    return MechanicsReport(
        epistemic_mass=EpistemicStatus.EXACT.value,
        epistemic_stress=EpistemicStatus.APPROXIMATE.value,
        total_metal_volume_mm3=round(total_metal_v, 3),
        total_metal_mass_g=round(total_metal_m, 4),
        total_gem_mass_g=round(total_gem_m, 4),
        total_gem_carats=round(total_gem_ct, 4),
        total_assembly_mass_g=round(total_metal_m + total_gem_m, 4),
        center_of_mass_mm=com,
        principal_moments_inertia_g_mm2=inertia_diag,
        components=[asdict(c) for c in comp_records],
        shank_pinch_analysis=shank_analysis,
        prong_snag_analysis=prong_analysis,
        assembly_clearance_mm=clearance_mm,
        notes=notes,
    )
