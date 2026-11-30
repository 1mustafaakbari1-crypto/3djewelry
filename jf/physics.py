"""Engineering calculations on real geometry.

Everything here works from measured triangles plus a sourced material record. Where a
number is an estimate rather than a measurement, the record says so.

Implemented
-----------
* volume / mass / centre of mass / surface area per component and total
* metal mass by material, stone mass by carat
* thermal expansion to a target temperature
* a *first-order* structural screen: section modulus of the shank and the bending stress
  from a stated load. This is labelled APPROXIMATE because it uses a straight-beam
  approximation on a curved band and constant cross-section, and because the load case is
  a judgement call by the operator, not a measured service load.

NOT implemented (do not claim otherwise)
----------------------------------------
* finite element analysis (no CalculiX binary is available in this environment; see
  docs/environment.md). A real FEA run needs a solver, a meshed solid, boundary conditions
  and a validated result - that is future work, recorded in docs/roadmap.md.
* casting solidification / flow simulation.
* gemstone light transport.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np
import trimesh

from .data_access import gemstone, metal


def _material_entry(mat_id: str) -> dict:
    try:
        return metal(mat_id)
    except KeyError:
        return gemstone(mat_id)


def component_mass(parts, material_lookup=None) -> list[dict]:
    """Mass per component from measured volumes and the sourced density."""
    rows = []
    for p in parts:
        rec = (material_lookup or _material_entry)(p.material)
        vol = float(abs(p.mesh.volume))
        density = rec["density_g_cm3"]
        grams = vol / 1000.0 * density
        rows.append({
            "name": p.name,
            "role": p.role,
            "material": p.material,
            "volume_mm3": round(vol, 4),
            "density_g_cm3": density,
            "density_source": rec.get("source", ""),
            "density_flag": rec.get("density_flag", "typical"),
            "mass_g": round(grams, 5),
            "carat": round(grams / 0.2, 4) if rec.get("refractive_index") else None,
        })
    return rows


def mass_summary(parts) -> dict:
    rows = component_mass(parts)
    metal_rows = [r for r in rows if r["carat"] is None]
    stone_rows = [r for r in rows if r["carat"] is not None]
    total = sum(r["mass_g"] for r in rows)
    metal_g = sum(r["mass_g"] for r in metal_rows)
    stone_g = sum(r["mass_g"] for r in stone_rows)
    return {
        "components": rows,
        "metal_mass_g": round(metal_g, 4),
        "stone_mass_g": round(stone_g, 4),
        "stone_carat_total": round(sum(r["carat"] for r in stone_rows), 4),
        "total_mass_g": round(total, 4),
        "total_mass_dwt": round(total / 1.55517384, 4),   # 1 dwt = 1.55517384 g
        "method": "sum of measured component volumes x sourced density",
        "caveat": "density values are alloy-family typical values, not a measurement of the "
                  "customer's specific alloy; a melt-specific density would change the mass.",
    }


def geometry_summary(mesh: trimesh.Trimesh) -> dict:
    com = mesh.center_mass
    return {
        "volume_mm3": round(float(abs(mesh.volume)), 4),
        "surface_area_mm2": round(float(mesh.area), 3),
        "centre_of_mass_mm": [round(float(c), 4) for c in com],
        "bbox_mm": [round(float(d), 3) for d in (mesh.bounds[1] - mesh.bounds[0])],
        "method": "divergence theorem on the exported triangles",
    }


def thermal_expansion(mesh: trimesh.Trimesh, material_id: str,
                      delta_temp_C: float) -> dict:
    """Linear thermal expansion of the ring's inner diameter. APPROXIMATE for assemblies."""
    rec = metal(material_id)
    alpha = rec.get("thermal_expansion_um_mK")
    if alpha is None:
        return {"available": False, "reason": "no thermal expansion coefficient in the record"}
    dims = mesh.bounds[1] - mesh.bounds[0]
    d0 = float(dims[0])
    delta = d0 * alpha * 1e-6 * delta_temp_C
    return {
        "available": True,
        "material": material_id,
        "alpha_um_per_mK": alpha,
        "delta_temp_C": delta_temp_C,
        "reference_dimension_mm": round(d0, 3),
        "expansion_mm": round(delta, 4),
        "method": "linear: dL = L * alpha * dT on the measured bounding dimension",
        "caveat": "APPROXIMATE for a multi-part assembly: stones and metal expand differently "
                  "and the constrained setting develops stress that this calculation ignores.",
        "source": rec.get("source", ""),
    }


def shank_bending_screen(inner_radius_mm: float, band_width_mm: float, band_thickness_mm: float,
                         material_id: str, load_N: float = 50.0,
                         span_deg: float = 180.0) -> dict:
    """First-order bending screen of the shank as a curved beam.

    Model: the shank is treated as a straight rectangular beam of width b and depth t
    spanning the gap between the two shoulders, loaded at mid-span with ``load_N``.
    That is the classic conservative screen used on the bench for "will this band bend".

    This is a SCREEN, not FEA: no stress concentration factors, no contact, no plasticity,
    no fatigue. Marked APPROXIMATE and REQUIRES ENGINEERING REVIEW for production use.
    """
    rec = metal(material_id)
    sigma_y = rec.get("yield_strength_MPa")
    E = rec.get("youngs_modulus_GPa")
    b = band_width_mm
    t = band_thickness_mm
    L = math.radians(span_deg) * inner_radius_mm
    I = b * t ** 3 / 12.0
    c = t / 2.0
    M = load_N * L / 4.0                       # simply supported, central load (N*mm)
    sigma = M * c / I if I else None           # MPa (N/mm2)
    deflection = (load_N * L ** 3) / (48 * E * 1000 * I) if (E and I) else None
    safety = (sigma_y / sigma) if (sigma and sigma_y) else None
    return {
        "approx": True,
        "model": "straight rectangular beam, simply supported, central point load",
        "load_N": load_N,
        "span_deg": span_deg,
        "span_mm": round(L, 3),
        "section_modulus_mm3": round(I / c, 4),
        "second_moment_mm4": round(I, 4),
        "max_bending_moment_Nmm": round(M, 3),
        "max_bending_stress_MPa": None if sigma is None else round(sigma, 3),
        "yield_strength_MPa": sigma_y,
        "yield_source": rec.get("source", ""),
        "safety_factor": None if safety is None else round(safety, 2),
        "deflection_mm": None if deflection is None else round(deflection, 5),
        "verdict": (
            "REQUIRES ENGINEERING REVIEW" if safety is None or safety < 2.0
            else "screened OK at the stated load case"
        ),
        "limitations": [
            "constant rectangular section assumed (profiled bands are stiffer)",
            "no stress concentration at the setting or the pave holes",
            "no fatigue, no plasticity, no contact with the finger",
            "50 N is a placeholder service load chosen by this implementation, not a measured value",
        ],
    }


def stone_setting_screen(stone_diameter_mm: float, prong_diameter_mm: float,
                         prong_count: int, material_id: str) -> dict:
    """Check the prong cross-section against the girdle grip, as a first-order screen.

    Rule used (published bench practice, not a simulation): the total prong metal in
    contact with the girdle should be at least ~18% of the girdle circumference for a
    four-prong setting, and each prong should be at least 0.30 mm at the tip.
    """
    rec = metal(material_id)
    tip = prong_diameter_mm
    circumference = math.pi * stone_diameter_mm
    contact = prong_count * tip * 0.55          # effective arc contact per prong
    ratio = contact / circumference
    return {
        "approx": True,
        "stone_diameter_mm": stone_diameter_mm,
        "prong_tip_diameter_mm": tip,
        "prong_count": prong_count,
        "girdle_circumference_mm": round(circumference, 3),
        "effective_contact_mm": round(contact, 3),
        "contact_ratio": round(ratio, 3),
        "min_tip_ok": tip >= 0.30,
        "contact_ok": ratio >= (0.18 if prong_count == 4 else 0.14),
        "verdict": ("REQUIRES ENGINEERING REVIEW"
                    if (tip < 0.30 or ratio < (0.18 if prong_count == 4 else 0.14))
                    else "screened OK"),
        "limitations": [
            "no load test, no stone strength model, no metal fatigue",
            "contact ratio uses a geometric approximation of the prong/girdle overlap",
        ],
    }


def assembly_clearance(stones, metal_mesh: trimesh.Trimesh) -> dict:
    """Report interference between stones and metal (should be zero after the seat cut)."""
    import manifold3d as m3
    mm = m3.Manifold(m3.Mesh(vert_properties=np.asarray(metal_mesh.vertices, dtype=np.float32),
                             tri_verts=np.asarray(metal_mesh.faces, dtype=np.uint32)))
    rows = []
    for s in stones:
        sm = m3.Manifold(m3.Mesh(vert_properties=np.asarray(s.mesh.vertices, dtype=np.float32),
                                 tri_verts=np.asarray(s.mesh.faces, dtype=np.uint32)))
        rows.append({"stone": s.name, "interference_mm3": round(float((mm ^ sm).volume()), 6)})
    total = sum(r["interference_mm3"] for r in rows)
    stone_volume = sum(abs(float(s.mesh.volume)) for s in stones) or 1.0
    fraction = total / stone_volume
    # A prong MUST intersect the stone slightly - that intersection IS the grip. The
    # failure mode is the stone being buried in the metal (a large fraction of its volume)
    # or a concentric overlap of the full pavilion.
    if fraction < 1e-7:
        status, verdict = "no_contact", "no stone-metal contact at all: the stones are not held"
    elif fraction <= 0.05:
        status, verdict = "seated", "prong/support grip only (expected)"
    else:
        status, verdict = "buried", "stone is substantially inside the metal"
    return {"per_stone": rows, "total_interference_mm3": round(total, 6),
            "stone_volume_mm3": round(stone_volume, 4),
            "interference_fraction_of_stone": round(fraction, 6),
            "status": status, "verdict": verdict,
            "threshold": "0.05 of the stone volume is the boundary between 'grip' and 'buried'",
            "method": "boolean intersection volume between each stone solid and the metal solid"}
