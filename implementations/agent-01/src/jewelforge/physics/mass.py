"""Multi-material mass, volume, carat weight, surface area, and center-of-mass engine."""

from __future__ import annotations

from typing import Dict, List

import numpy as np

from ..cad.generators import Assembly
from ..materials import GEMSTONES, METALS, get_material, is_gemstone


def compute_mass_properties(assembly: Assembly) -> Dict:
    """Compute verified per-component and total physical mass properties.

    Units:
    - Volume: mm^3 (1 cm^3 = 1000 mm^3)
    - Density: g/cm^3
    - Mass: grams (g), pennyweights (dwt = g / 1.55517384), gem carats (ct = g * 5.0)
    """
    comp_rows: List[Dict] = []
    metal_mass_g = 0.0
    metal_vol_mm3 = 0.0
    gem_mass_g = 0.0
    gem_carats = 0.0
    gem_vol_mm3 = 0.0
    total_area_mm2 = 0.0
    weighted_com = np.zeros(3, dtype=np.float64)
    total_mass_g = 0.0
    by_material: Dict[str, Dict] = {}

    for c in assembly.components:
        m = c.mesh
        vol_mm3 = abs(float(m.volume)) if (len(m.faces) > 0 and m.is_watertight) else 0.0
        area_mm2 = float(m.area) if len(m.faces) > 0 else 0.0
        com = np.asarray(m.center_mass, dtype=np.float64) if (len(m.faces) > 0 and m.is_watertight) else np.zeros(3)

        mat = get_material(c.material_id)
        if is_gemstone(c.material_id):
            density = GEMSTONES[c.material_id].specific_gravity
            mass_g = (vol_mm3 / 1000.0) * density
            carats = mass_g * 5.0
            gem_mass_g += mass_g
            gem_carats += carats
            gem_vol_mm3 += vol_mm3
        else:
            density = METALS[c.material_id].density_g_cm3
            mass_g = (vol_mm3 / 1000.0) * density
            carats = 0.0
            metal_mass_g += mass_g
            metal_vol_mm3 += vol_mm3

        total_area_mm2 += area_mm2
        total_mass_g += mass_g
        weighted_com += com * mass_g

        if c.material_id not in by_material:
            by_material[c.material_id] = {
                "material_name": mat.name,
                "kind": "gemstone" if is_gemstone(c.material_id) else "metal",
                "density_g_cm3": density,
                "source": mat.source,
                "volume_mm3": 0.0,
                "mass_g": 0.0,
                "carats": 0.0,
            }
        by_material[c.material_id]["volume_mm3"] = round(by_material[c.material_id]["volume_mm3"] + vol_mm3, 4)
        by_material[c.material_id]["mass_g"] = round(by_material[c.material_id]["mass_g"] + mass_g, 4)
        by_material[c.material_id]["carats"] = round(by_material[c.material_id]["carats"] + carats, 4)

        comp_rows.append({
            "component_id": c.component_id,
            "name": c.name,
            "material_id": c.material_id,
            "material_name": mat.name,
            "is_gem": c.is_gem,
            "density_g_cm3": density,
            "volume_mm3": round(vol_mm3, 4),
            "surface_area_mm2": round(area_mm2, 4),
            "mass_g": round(mass_g, 4),
            "carats": round(carats, 4) if c.is_gem else None,
            "center_of_mass_mm": [round(float(x), 3) for x in com],
        })

    overall_com = (weighted_com / total_mass_g) if total_mass_g > 1e-12 else np.zeros(3)
    combined = assembly.combined_trimesh(include_gems=True)
    ext = combined.extents if len(combined.vertices) > 0 else np.zeros(3)

    return {
        "units": {"volume": "mm^3", "mass": "g", "gem_weight": "ct (1 ct = 0.2 g)", "length": "mm"},
        "total_volume_mm3": round(metal_vol_mm3 + gem_vol_mm3, 4),
        "metal_volume_mm3": round(metal_vol_mm3, 4),
        "gemstone_volume_mm3": round(gem_vol_mm3, 4),
        "total_surface_area_mm2": round(total_area_mm2, 4),
        "total_mass_g": round(total_mass_g, 4),
        "metal_mass_g": round(metal_mass_g, 4),
        "metal_mass_dwt": round(metal_mass_g / 1.55517384, 4),
        "gemstone_mass_g": round(gem_mass_g, 4),
        "gemstone_total_carats": round(gem_carats, 4),
        "center_of_mass_mm": [round(float(x), 3) for x in overall_com],
        "bounding_dimensions_mm": {
            "x": round(float(ext[0]), 3),
            "y": round(float(ext[1]), 3),
            "z": round(float(ext[2]), 3),
        },
        "by_material": list(by_material.values()),
        "components": comp_rows,
    }
