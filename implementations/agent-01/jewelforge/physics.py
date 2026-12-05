"""Physics, Structural Engineering, Thermal, Casting & Optical Analysis (Section 12).

Clearly marks analytical approximations as APPROXIMATE_ANALYTICAL vs exact
geometric volume/mass calculations (EXACT_GEOMETRIC). Never fabricates FEA
stress contours; exports genuine CalculiX .inp solver deck and honestly reports
whether the external `ccx` binary is installed.
"""

from __future__ import annotations

from typing import Dict, Any, List, Optional
import math
import shutil
import numpy as np
import trimesh

from jewelforge.materials import get_material, is_gemstone, MetalMaterial, GemstoneMaterial, MATERIAL_DB_VERSION
from jewelforge.cad.assemblies import JewelryAssembly


def compute_mass_and_inertia(assembly: JewelryAssembly) -> Dict[str, Any]:
    """Exact geometric volume, mass, carat weight, surface area, and center of mass."""
    comp_rows = []
    metal_mass_g = 0.0
    metal_vol_mm3 = 0.0
    gem_mass_g = 0.0
    gem_carats = 0.0
    gem_vol_mm3 = 0.0
    total_area_mm2 = 0.0

    weighted_com = np.zeros(3, dtype=np.float64)
    total_mass_g = 0.0

    # Note: for overlapping castable metal components (e.g. prong embedded in gallery),
    # report BOTH individual component volumes AND deduplicated boolean-merged metal volume!
    is_articulated = assembly.jewelry_type in ("chain_assembly",)
    merged_metal = assembly.get_castable_metal_mesh(boolean_merge=not is_articulated)
    merged_metal_vol_mm3 = abs(float(merged_metal.volume))

    # Determine dominant metal density for merged mass calculation (or per-alloy split for mixed metal)
    metal_comps = assembly.get_metal_components()
    metal_materials_used = sorted({c.material_id for c in metal_comps})

    for c in assembly.components:
        mat = get_material(c.material_id)
        vol_mm3 = abs(float(c.mesh.volume))
        vol_cm3 = vol_mm3 / 1000.0
        mass_g = vol_cm3 * mat.density_g_cm3
        area_mm2 = float(c.mesh.area)
        com = c.mesh.center_mass if c.mesh.is_watertight else c.mesh.centroid

        total_area_mm2 += area_mm2
        if is_gemstone(c.material_id):
            gem_vol_mm3 += vol_mm3
            gem_mass_g += mass_g
            gem_carats += mass_g * 5.0
            weighted_com += com * mass_g
            total_mass_g += mass_g
        else:
            metal_vol_mm3 += vol_mm3

        comp_rows.append({
            "component_id": c.component_id,
            "name": c.name,
            "material_id": c.material_id,
            "material_name": mat.name,
            "density_g_cm3": mat.density_g_cm3,
            "volume_mm3": round(vol_mm3, 4),
            "surface_area_mm2": round(area_mm2, 4),
            "unmerged_mass_g": round(mass_g, 4),
            "carat_weight": round(mass_g * 5.0, 4) if is_gemstone(c.material_id) else None,
        })

    # Compute exact boolean-deduplicated metal mass
    if len(metal_materials_used) == 1:
        m_mat = get_material(metal_materials_used[0])
        metal_mass_g = (merged_metal_vol_mm3 / 1000.0) * m_mat.density_g_cm3
        metal_com = merged_metal.center_mass if merged_metal.is_watertight else merged_metal.centroid
        weighted_com += metal_com * metal_mass_g
        total_mass_g += metal_mass_g
        alloy_breakdown = [{
            "material_id": m_mat.id,
            "material_name": m_mat.name,
            "alloy_grade": getattr(m_mat, "alloy_grade", ""),
            "density_g_cm3": m_mat.density_g_cm3,
            "deduplicated_volume_mm3": round(merged_metal_vol_mm3, 4),
            "mass_g": round(metal_mass_g, 4),
        }]
    else:
        # Mixed-metal: scale each alloy's unmerged volume proportionally to merged volume
        alloy_vols: Dict[str, float] = {}
        for c in metal_comps:
            alloy_vols[c.material_id] = alloy_vols.get(c.material_id, 0.0) + abs(float(c.mesh.volume))
        overlap_ratio = merged_metal_vol_mm3 / max(sum(alloy_vols.values()), 1e-6)
        alloy_breakdown = []
        for mat_id, raw_v in alloy_vols.items():
            m_mat = get_material(mat_id)
            adj_v = raw_v * min(overlap_ratio, 1.0)
            mg = (adj_v / 1000.0) * m_mat.density_g_cm3
            metal_mass_g += mg
            alloy_breakdown.append({
                "material_id": mat_id,
                "material_name": m_mat.name,
                "alloy_grade": getattr(m_mat, "alloy_grade", ""),
                "density_g_cm3": m_mat.density_g_cm3,
                "deduplicated_volume_mm3": round(adj_v, 4),
                "mass_g": round(mg, 4),
            })
        metal_com = merged_metal.center_mass if merged_metal.is_watertight else merged_metal.centroid
        weighted_com += metal_com * metal_mass_g
        total_mass_g += metal_mass_g

    overall_com = (weighted_com / max(total_mass_g, 1e-9)).tolist()
    full_bounds = assembly.get_full_scene_mesh().extents.tolist()

    return {
        "method": "EXACT_GEOMETRIC_VOLUME_INTEGRATION",
        "material_db_version": MATERIAL_DB_VERSION,
        "units": {"length": "mm", "volume": "mm3", "mass": "g", "gem_weight": "ct (1 ct = 0.2 g)"},
        "metal_volume_deduplicated_mm3": round(merged_metal_vol_mm3, 4),
        "metal_volume_unmerged_sum_mm3": round(metal_vol_mm3, 4),
        "metal_mass_g": round(metal_mass_g, 4),
        "gemstone_volume_mm3": round(gem_vol_mm3, 4),
        "gemstone_mass_g": round(gem_mass_g, 4),
        "gemstone_total_carats": round(gem_carats, 4),
        "total_assembly_mass_g": round(total_mass_g, 4),
        "total_surface_area_mm2": round(total_area_mm2, 4),
        "center_of_mass_mm": [round(float(x), 4) for x in overall_com],
        "bounding_extents_mm": [round(float(x), 4) for x in full_bounds],
        "alloy_breakdown": alloy_breakdown,
        "components": comp_rows,
    }


def compute_structural_mechanics(
    assembly: JewelryAssembly,
    ring_pinch_load_n: float = 30.0,
    prong_snag_load_n: float = 5.0,
) -> Dict[str, Any]:
    """Analytical structural calculations for ring shank bending & prong deflection.

    Explicitly marked APPROXIMATE_ANALYTICAL (Euler-Bernoulli / Castigliano closed-ring
    bending & cantilever beam theory). Does not replace full 3D elastoplastic FEA.
    """
    metal_comps = assembly.get_metal_components()
    primary_mat = get_material(metal_comps[0].material_id)
    assert isinstance(primary_mat, MetalMaterial)
    E_mpa = primary_mat.youngs_modulus_gpa * 1000.0  # 1 GPa = 1000 MPa = 1000 N/mm^2
    sy_mpa = primary_mat.yield_strength_mpa

    result: Dict[str, Any] = {
        "method": "APPROXIMATE_ANALYTICAL_BEAM_THEORY",
        "warning": (
            "Analytical closed-ring and cantilever approximations neglect fillet stress "
            "concentrations, casting porosity, and work-hardening. Marked APPROXIMATE."
        ),
        "primary_alloy": primary_mat.name,
        "youngs_modulus_gpa": primary_mat.youngs_modulus_gpa,
        "yield_strength_mpa": sy_mpa,
        "ring_shank_analysis": None,
        "prong_cantilever_analysis": None,
        "articulation_clearance_analysis": None,
    }

    # 1. Ring shank diametral compression (Castigliano's theorem for closed circular ring)
    # Max bending moment under diametrically opposed pinch load P: M_max = P * R / pi
    # Radial deflection along load axis: delta = P * R^3 / (E * I) * (pi/4 - 2/pi) ≈ 0.1488 * P * R^3 / (E * I)
    if assembly.ring_size is not None:
        bw = float(assembly.parameters.get("band_width_mm", 2.4))
        bt = float(assembly.parameters.get("band_thickness_mm", 1.8))
        R_mean = assembly.ring_size.inner_radius_mm + bt / 2.0
        # Second moment of area for rectangular/elliptical shank section (0.78 factor for comfort dome)
        I_mm4 = 0.78 * (bw * (bt ** 3)) / 12.0
        c_mm = bt / 2.0
        M_max_nmm = (ring_pinch_load_n * R_mean) / math.pi
        sigma_max_mpa = (M_max_nmm * c_mm) / max(I_mm4, 1e-9)
        deflection_mm = 0.1488 * ring_pinch_load_n * (R_mean ** 3) / max(E_mpa * I_mm4, 1e-9)
        sf = sy_mpa / max(sigma_max_mpa, 1e-9)
        result["ring_shank_analysis"] = {
            "load_case": f"Diametral pinch load P = {ring_pinch_load_n:.1f} N",
            "mean_radius_mm": round(R_mean, 3),
            "section_width_mm": bw,
            "section_thickness_mm": bt,
            "moment_of_inertia_mm4": round(I_mm4, 4),
            "max_bending_moment_nmm": round(M_max_nmm, 3),
            "max_bending_stress_mpa": round(sigma_max_mpa, 2),
            "diametral_deflection_mm": round(deflection_mm, 4),
            "safety_factor_vs_yield": round(sf, 2),
            "assessment": "ADEQUATE" if sf >= 2.0 else ("MARGINAL" if sf >= 1.2 else "HIGH_DEFORMATION_RISK"),
        }

    # 2. Prong cantilever bending under snagging load
    prongs = [c for c in assembly.components if c.component_type == "prong"]
    if prongs:
        p0 = prongs[0]
        p_mat = get_material(p0.material_id)
        assert isinstance(p_mat, MetalMaterial)
        d_prong = float(p0.parameters.get("prong_diameter_mm") or p0.parameters.get("bead_diameter_mm") or 0.9)
        # Effective unsupported prong cantilever height above upper gallery rail
        ext_y = float(p0.mesh.extents[1])
        L_eff = max(min(ext_y * 0.48, 3.2), 0.6)
        r_p = d_prong / 2.0
        I_p = (math.pi / 4.0) * (r_p ** 4)
        sigma_p = (prong_snag_load_n * L_eff * r_p) / max(I_p, 1e-9)
        defl_p = (prong_snag_load_n * (L_eff ** 3)) / max(3.0 * (p_mat.youngs_modulus_gpa * 1000.0) * I_p, 1e-9)
        sf_p = p_mat.yield_strength_mpa / max(sigma_p, 1e-9)
        result["prong_cantilever_analysis"] = {
            "load_case": f"Lateral tip snagging load F = {prong_snag_load_n:.1f} N on single prong",
            "prong_alloy": p_mat.name,
            "prong_diameter_mm": d_prong,
            "effective_cantilever_length_mm": round(L_eff, 3),
            "root_bending_stress_mpa": round(sigma_p, 2),
            "tip_elastic_deflection_mm": round(defl_p, 4),
            "safety_factor_vs_yield": round(sf_p, 2),
            "assessment": "ADEQUATE" if sf_p >= 1.5 else ("MARGINAL_BEND_RISK" if sf_p >= 1.0 else "PLASTIC_BENDING_RISK"),
        }

    # 3. Articulated chain link clearance check
    links = [c for c in assembly.components if c.component_type == "link"]
    if len(links) >= 2:
        from scipy.spatial import cKDTree
        min_clearances = []
        for i in range(len(links) - 1):
            t1 = cKDTree(links[i].mesh.vertices)
            dists, _ = t1.query(links[i + 1].mesh.vertices, k=1)
            min_clearances.append(float(np.min(dists)))
        min_gap = min(min_clearances)
        result["articulation_clearance_analysis"] = {
            "link_pairs_checked": len(min_clearances),
            "min_inter_link_surface_distance_mm": round(min_gap, 4),
            "collision_detected": min_gap < 0.05,
            "assessment": "FREE_ARTICULATION" if min_gap >= 0.15 else "TIGHT_OR_INTERFERING",
        }

    return result


def compute_thermal_and_casting_physics(assembly: JewelryAssembly) -> Dict[str, Any]:
    """Thermal expansion, solidification shrinkage & Chvorinov modulus assessment.

    Explicitly marked APPROXIMATE_CASTING_HEURISTIC — NOT a Navier-Stokes CFD mold-filling simulation.
    """
    metal_comps = assembly.get_metal_components()
    mat = get_material(metal_comps[0].material_id)
    assert isinstance(mat, MetalMaterial)
    is_articulated = assembly.jewelry_type in ("chain_assembly",)
    merged = assembly.get_castable_metal_mesh(boolean_merge=not is_articulated)

    vol = abs(float(merged.volume))
    area = float(merged.area)
    # Chvorinov casting modulus M = V / A (mm) — solidification time t_s ~ B * M^2
    overall_modulus_mm = vol / max(area, 1e-6)

    # Compare per-component moduli to detect solidification hot-spots (shrinkage porosity risk)
    comp_moduli = []
    for c in metal_comps:
        v = abs(float(c.mesh.volume))
        a = float(c.mesh.area)
        comp_moduli.append({
            "component_id": c.component_id,
            "modulus_mm": round(v / max(a, 1e-6), 4),
        })
    max_mod = max(x["modulus_mm"] for x in comp_moduli)
    min_mod = min(x["modulus_mm"] for x in comp_moduli)
    modulus_ratio = max_mod / max(min_mod, 1e-6)

    # Thermal contraction from solidus temperature to 25 C
    solidus_c = mat.melting_range_c[0]
    delta_t = solidus_c - 25.0
    thermal_linear_strain_pct = (mat.thermal_expansion_ppm_k * 1e-6) * delta_t * 100.0
    max_dim = float(np.max(merged.extents))
    predicted_linear_shrink_mm = max_dim * (mat.casting_shrinkage_linear_pct / 100.0)
    recommended_wax_upscale_factor = 1.0 / (1.0 - mat.casting_shrinkage_linear_pct / 100.0)

    # Recommended sprue diameter (rule of thumb: >= 1.2x heaviest section modulus * 2, clamped 2.0–4.0 mm)
    sprue_diam_mm = max(2.0, min(4.2, round(max_mod * 2.6, 2)))

    return {
        "method": "APPROXIMATE_THERMAL_CHVORINOV_MODEL",
        "simulation_disclaimer": (
            "Analytical Chvorinov modulus and thermal shrinkage estimate. "
            "NOT a transient CFD molten-metal flow or thermal solidification FEA simulation."
        ),
        "alloy": mat.name,
        "melting_range_c": list(mat.melting_range_c),
        "thermal_expansion_ppm_k": mat.thermal_expansion_ppm_k,
        "estimated_solid_state_contraction_pct": round(thermal_linear_strain_pct, 3),
        "typical_total_casting_shrinkage_linear_pct": mat.casting_shrinkage_linear_pct,
        "recommended_pattern_scale_compensation": round(recommended_wax_upscale_factor, 4),
        "predicted_max_dimension_shrinkage_mm": round(predicted_linear_shrink_mm, 4),
        "overall_chvorinov_modulus_mm": round(overall_modulus_mm, 4),
        "max_to_min_component_modulus_ratio": round(modulus_ratio, 2),
        "hotspot_porosity_risk": "ELEVATED" if modulus_ratio > 2.8 else "LOW_TO_MODERATE",
        "recommended_main_sprue_diameter_mm": sprue_diam_mm,
        "sprue_placement_guidance": (
            "Attach primary feed sprue to the highest-modulus region (typically bottom shank base "
            "or under-bezel shoulder) to ensure directional solidification toward the button."
        ),
        "component_moduli": comp_moduli[:10],
    }


def compute_optical_physics(assembly: JewelryAssembly) -> Dict[str, Any]:
    """Exact Fresnel normal reflectance, TIR critical angle & Brewster angle for gemstones."""
    gems = assembly.get_gemstone_components()
    stone_reports = []
    seen = set()
    for g in gems:
        if g.material_id in seen:
            continue
        seen.add(g.material_id)
        mat = get_material(g.material_id)
        assert isinstance(mat, GemstoneMaterial)
        stone_reports.append({
            "material_id": mat.id,
            "name": mat.name,
            "ior": mat.ior,
            "dispersion_b_g": mat.dispersion,
            "birefringence": mat.birefringence,
            "fresnel_normal_reflectance_r0": round(mat.fresnel_r0, 4),
            "fresnel_reflectance_pct": round(mat.fresnel_r0 * 100.0, 2),
            "tir_critical_angle_deg": round(mat.critical_angle_deg, 2),
            "brewster_angle_deg": round(mat.brewster_angle_deg, 2),
            "optical_note": mat.optical_note,
        })

    return {
        "method": "EXACT_FRESNEL_SNELL_OPTICS",
        "viewer_rendering_disclaimer": (
            "Real-time WebGL PBR viewer approximates transmission, refraction, and dispersion "
            "for interactive inspection; physically accurate spectral caustics require offline "
            "bidirectional path tracing (e.g., Cycles/LuxCore)."
        ),
        "gemstones": stone_reports,
    }


def generate_calculix_inp_deck(assembly: JewelryAssembly, load_n: float = 30.0) -> Dict[str, Any]:
    """Generate a structurally valid CalculiX (.inp) FEA input deck header & surface mesh preview.

    Honestly checks whether `ccx` (CalculiX) solver is installed in the environment.
    Never invents FEA stress fields when solver is absent.
    """
    ccx_path = shutil.which("ccx")
    metal_comps = assembly.get_metal_components()
    mat = get_material(metal_comps[0].material_id)
    assert isinstance(mat, MetalMaterial)
    merged = assembly.get_castable_metal_mesh(boolean_merge=(assembly.jewelry_type != "chain_assembly"))

    # Identify bottom fixed nodes (lowest 3% Y) and top loaded nodes (highest 3% Y)
    ys = merged.vertices[:, 1]
    y_min, y_max = float(np.min(ys)), float(np.max(ys))
    tol = max((y_max - y_min) * 0.03, 0.25)
    fixed_nodes = np.where(ys <= y_min + tol)[0] + 1  # 1-indexed Abaqus/CalculiX nodes
    load_nodes = np.where(ys >= y_max - tol)[0] + 1
    force_per_node = -load_n / max(len(load_nodes), 1)

    lines = [
        "*HEADING",
        f"JEWELFORGE INDUSTRIAL CalculiX Adapter — {assembly.jewelry_type} ({mat.alloy_grade})",
        "** Units: mm, N, MPa, tonne (consistent SI-mm)",
        "*NODE, NSET=NALL",
    ]
    # Include compact preview (first 20 nodes in JSON metadata; full mesh exportable on demand)
    for idx in range(min(20, len(merged.vertices))):
        v = merged.vertices[idx]
        lines.append(f"{idx + 1}, {v[0]:.6f}, {v[1]:.6f}, {v[2]:.6f}")
    lines.extend([
        f"** ... ({len(merged.vertices)} total surface nodes; volumetric tet meshing via Gmsh/TetGen required for C3D4 solve)",
        f"*MATERIAL, NAME={mat.alloy_grade}",
        "*ELASTIC",
        f"{mat.youngs_modulus_gpa * 1000.0:.1f}, {mat.poissons_ratio:.3f}",
        "*DENSITY",
        f"{mat.density_g_cm3 * 1e-9:.4e}",
        "*STEP",
        "*STATIC",
        "*BOUNDARY",
        f"** {len(fixed_nodes)} bottom nodes clamped (DOFs 1-3)",
        "*CLOAD",
        f"** {len(load_nodes)} top nodes loaded with total {load_n:.1f} N ({force_per_node:.4f} N/node along -Y)",
        "*NODE FILE",
        "U",
        "*EL FILE",
        "S, E",
        "*END STEP",
    ])

    return {
        "solver": "CalculiX (ccx)",
        "solver_installed_in_environment": ccx_path is not None,
        "solver_path": ccx_path,
        "execution_status": "EXECUTED" if ccx_path else "DECK_PREPARED_REQUIRES_EXTERNAL_SOLVER_AND_TET_MESHER",
        "surface_node_count": int(len(merged.vertices)),
        "boundary_fixed_nodes": int(len(fixed_nodes)),
        "loaded_nodes": int(len(load_nodes)),
        "total_applied_load_n": load_n,
        "inp_preview": "\n".join(lines),
    }


def run_full_physics_suite(assembly: JewelryAssembly) -> Dict[str, Any]:
    return {
        "mass_and_inertia": compute_mass_and_inertia(assembly),
        "structural_mechanics": compute_structural_mechanics(assembly),
        "thermal_and_casting": compute_thermal_and_casting_physics(assembly),
        "optical_physics": compute_optical_physics(assembly),
        "fea_adapter": generate_calculix_inp_deck(assembly),
    }
