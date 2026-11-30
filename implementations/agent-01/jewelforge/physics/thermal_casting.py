"""Thermal Expansion & Analytical Investment Casting Physics (Marked APPROXIMATE)."""

from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Dict, List

from ..cad.builders import BuiltAssembly
from ..materials import get_metal
from ..models import EpistemicStatus


@dataclass
class ThermalCastingReport:
    epistemic_status: str
    metal_id: str
    solidus_c: float
    liquidus_c: float
    recommended_flask_temp_c: float
    linear_shrinkage_pct: float
    wax_compensation_scale_factor: float
    thermal_expansion_20_to_80C_um: float
    chvorinov_modulus_by_part_mm: Dict[str, float]
    modulus_variation_ratio: float
    hot_spot_risk: str
    recommended_min_sprue_diameter_mm: float
    notes: List[str]

    def to_dict(self) -> Dict:
        return asdict(self)


def analyze_thermal_and_casting(assembly: BuiltAssembly) -> ThermalCastingReport:
    metal = get_metal(assembly.design.metal_id)

    # Chvorinov thermal solidification modulus M = Volume / Surface Area (mm) per metal component
    moduli: Dict[str, float] = {}
    for p in assembly.parts:
        if p.spec.material_kind == "metal" and p.spec.surface_area_mm2 > 0:
            moduli[p.spec.component_id] = round(p.spec.volume_mm3 / p.spec.surface_area_mm2, 4)

    vals = list(moduli.values()) or [0.5]
    max_m = max(vals)
    min_m = max(min(vals), 1e-4)
    ratio = max_m / min_m

    # Directional solidification requires feeder sprue modulus >= 1.15 * thickest section modulus
    # For cylindrical sprue, M_cyl = d / 4 => d_sprue >= 4.6 * max_m
    rec_sprue_d = max(2.0, round(4.6 * max_m, 2))

    # Thermal expansion of characteristic length over 60 K service swing (20 C -> 80 C)
    char_len_mm = float(assembly.combined_all_mesh.extents.max()) if not assembly.combined_all_mesh.is_empty else 20.0
    delta_l_um = metal.cte_um_mk * (char_len_mm / 1000.0) * 60.0

    # Flask temperature heuristic based on alloy liquidus
    flask_temp = 550.0 if metal.liquidus_c < 1000 else (650.0 if metal.liquidus_c < 1200 else 850.0)
    comp_scale = 1.0 / (1.0 - metal.linear_casting_shrinkage_pct / 100.0)

    if ratio > 2.4:
        hot_spot = "HIGH (large thickness/modulus jump between thin prongs and thick shank; add auxiliary feed sprues)"
    elif ratio > 1.6:
        hot_spot = "MODERATE (attach main sprue to heaviest modulus section)"
    else:
        hot_spot = "LOW (uniform solidification modulus)"

    return ThermalCastingReport(
        epistemic_status=EpistemicStatus.APPROXIMATE.value,
        metal_id=metal.id,
        solidus_c=metal.solidus_c,
        liquidus_c=metal.liquidus_c,
        recommended_flask_temp_c=flask_temp,
        linear_shrinkage_pct=metal.linear_casting_shrinkage_pct,
        wax_compensation_scale_factor=round(comp_scale, 5),
        thermal_expansion_20_to_80C_um=round(delta_l_um, 3),
        chvorinov_modulus_by_part_mm=moduli,
        modulus_variation_ratio=round(ratio, 3),
        hot_spot_risk=hot_spot,
        recommended_min_sprue_diameter_mm=rec_sprue_d,
        notes=[
            "APPROXIMATE analytical Chvorinov modulus (M = V/A) and linear shrinkage model.",
            "Does NOT replace full 3D Navier-Stokes molten metal fill / solidification CFD simulation.",
        ],
    )
