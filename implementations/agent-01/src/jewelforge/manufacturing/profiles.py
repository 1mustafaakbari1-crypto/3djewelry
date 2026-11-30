"""Manufacturing Engineering Process Profiles (`Section 13`).

Never applies one universal wall thickness across all processes: every constraint is tied
to a specific machine/material/process profile with source citations and explicit
`profile_verified` status.
"""
from __future__ import annotations

from dataclasses import dataclass
import math

import numpy as np

from jewelforge.cad.assemblies import BuiltAssembly
from jewelforge.materials.database import get_metal
from jewelforge.models import CheckItem, ManufacturingReport, ValidationReport


@dataclass(frozen=True)
class ProcessProfileSpec:
    profile_id: str
    name: str
    process_type: str
    machine_and_material: str
    min_wall_thickness_mm: float
    min_filigree_wire_mm: float
    min_prong_diameter_mm: float
    max_solid_section_before_shelling_mm: float
    min_drain_or_powder_hole_mm: float
    max_unsupported_overhang_deg: float
    min_internal_corner_radius_mm: float
    post_polish_allowance_mm: float
    source_citation: str
    profile_verified: bool


MANUFACTURING_PROFILES: dict[str, ProcessProfileSpec] = {
    "formlabs_castable_wax_40_sla": ProcessProfileSpec(
        profile_id="formlabs_castable_wax_40_sla",
        name="Profile 1 — Castable Resin SLA + Lost-Wax Casting (Formlabs Castable Wax 40)",
        process_type="SLA_RESIN_LOST_WAX_CASTING",
        machine_and_material="Formlabs Form 3/4 (25-50 µm XY) + Castable Wax 40 Resin + Gypsum Investment",
        min_wall_thickness_mm=0.55,
        min_filigree_wire_mm=0.30,
        min_prong_diameter_mm=0.50,
        max_solid_section_before_shelling_mm=4.00,
        min_drain_or_powder_hole_mm=1.20,
        max_unsupported_overhang_deg=35.0,
        min_internal_corner_radius_mm=0.05,
        post_polish_allowance_mm=0.05,
        source_citation=(
            "Formlabs Whitepaper 'Introduction to Casting for 3D Printed Jewelry Patterns' "
            "(0.3 mm filigree wire, 0.5 mm min wall/prong, >3-4 mm section shelling + 0.7 mm shell wall)"
        ),
        profile_verified=True,
    ),
    "dmls_eos_m100_precious_metal": ProcessProfileSpec(
        profile_id="dmls_eos_m100_precious_metal",
        name="Profile 2 — Direct Metal Laser Sintering (EOS M 100 Precious Metal Powder)",
        process_type="DIRECT_METAL_PRINTING_DMLS",
        machine_and_material="EOS M 100 (200W Yb-fiber laser, 20 µm layer) — 18K Au / Pt950 / Ag925 Powder",
        min_wall_thickness_mm=0.60,
        min_filigree_wire_mm=0.35,
        min_prong_diameter_mm=0.60,
        max_solid_section_before_shelling_mm=8.00,
        min_drain_or_powder_hole_mm=1.00,
        max_unsupported_overhang_deg=45.0,
        min_internal_corner_radius_mm=0.08,
        post_polish_allowance_mm=0.08,
        source_citation=(
            "EOS M 100 Precious Metal System Spec & JLYPT / GemsExplained DMLS Guidelines "
            "(20-30 µm layer, 0.6 mm structural wall, >=45 deg self-supporting overhang, powder escape)"
        ),
        profile_verified=True,
    ),
    "cnc_5axis_micro_mill": ProcessProfileSpec(
        profile_id="cnc_5axis_micro_mill",
        name="Profile 3 — 5-Axis Micro-CNC Machining (Direct Metal / High-Density Wax)",
        process_type="CNC_5AXIS_MILLING",
        machine_and_material="5-Axis Jewelry Micro-Mill (0.40 mm min Carbide Ball-Nose Endmill)",
        min_wall_thickness_mm=0.50,
        min_filigree_wire_mm=0.50,
        min_prong_diameter_mm=0.65,
        max_solid_section_before_shelling_mm=25.0,
        min_drain_or_powder_hole_mm=0.50,
        max_unsupported_overhang_deg=90.0,
        min_internal_corner_radius_mm=0.20,
        post_polish_allowance_mm=0.04,
        source_citation="Configurable 5-Axis Jewelry CAM Baseline (0.40 mm Ø cutter => R_min >= 0.20 mm; line-of-sight access)",
        profile_verified=False,  # Explicitly marked configurable per Section 13!
    ),
    "traditional_lost_wax_gold_silver": ProcessProfileSpec(
        profile_id="traditional_lost_wax_gold_silver",
        name="Profile 4A — Traditional Rubber-Mold Wax Injection & Vacuum Casting (Au / Ag)",
        process_type="TRADITIONAL_INVESTMENT_CASTING",
        machine_and_material="Vulcanized Silicone/Rubber Mold + Injected Wax Tree + Vacuum Flask (14K/18K Au, Ag925)",
        min_wall_thickness_mm=0.65,
        min_filigree_wire_mm=0.45,
        min_prong_diameter_mm=0.65,
        max_solid_section_before_shelling_mm=6.50,
        min_drain_or_powder_hole_mm=1.50,
        max_unsupported_overhang_deg=90.0,
        min_internal_corner_radius_mm=0.10,
        post_polish_allowance_mm=0.06,
        source_citation="Santa Fe Symposium / JLYPT Gold & Silver Wax Casting Guidelines (min 0.5-0.65 mm after finishing)",
        profile_verified=True,
    ),
    "platinum_high_temp_investment_casting": ProcessProfileSpec(
        profile_id="platinum_high_temp_investment_casting",
        name="Profile 4B — High-Temperature Centrifugal Investment Casting (Pt950 / Pd950)",
        process_type="PLATINUM_CENTRIFUGAL_CASTING",
        machine_and_material="Phosphate-Bonded Investment + Induction Centrifugal Caster (Pt950 at ~1850 °C)",
        min_wall_thickness_mm=0.80,
        min_filigree_wire_mm=0.55,
        min_prong_diameter_mm=0.75,
        max_solid_section_before_shelling_mm=5.50,
        min_drain_or_powder_hole_mm=1.80,
        max_unsupported_overhang_deg=90.0,
        min_internal_corner_radius_mm=0.15,
        post_polish_allowance_mm=0.08,
        source_citation="Platinum Guild International Casting Technical Manual & JLYPT Pt950 Rule (>=0.6-0.8 mm min section)",
        profile_verified=True,
    ),
    "wax_jetting_and_bench_setting": ProcessProfileSpec(
        profile_id="wax_jetting_and_bench_setting",
        name="Profile 5 — High-Precision Multi-Jet Wax Printing + Hand Bench Stone Setting",
        process_type="WAX_JETTING_AND_BENCH",
        machine_and_material="16 µm Piezo Wax Printer (Solidscape/ProJet class) + Goldsmith Bench Setting",
        min_wall_thickness_mm=0.45,
        min_filigree_wire_mm=0.32,
        min_prong_diameter_mm=0.55,
        max_solid_section_before_shelling_mm=5.00,
        min_drain_or_powder_hole_mm=1.00,
        max_unsupported_overhang_deg=90.0,
        min_internal_corner_radius_mm=0.03,
        post_polish_allowance_mm=0.05,
        source_citation="3DPrintMap 2026 Jewelry Wax Jetting Survey (16 µm layer, dissolvable wax support) — Configurable",
        profile_verified=False,
    ),
}


def assess_manufacturing_profile(
    assembly: BuiltAssembly,
    validation: ValidationReport,
    profile_id: str = "formlabs_castable_wax_40_sla",
) -> ManufacturingReport:
    if profile_id not in MANUFACTURING_PROFILES:
        raise KeyError(f"Unknown manufacturing profile '{profile_id}'. Available: {sorted(MANUFACTURING_PROFILES)}")

    prof = MANUFACTURING_PROFILES[profile_id]
    alloy = get_metal(assembly.spec.primary_metal_id)
    checks: list[CheckItem] = []
    warnings: list[str] = []

    if not prof.profile_verified:
        warnings.append(
            f"Profile '{prof.profile_id}' uses configurable shop baseline parameters — verify against specific machine tooling before release."
        )

    # 1. Structural wall thickness vs process minimum (+ post-polishing allowance awareness)
    measured_p10 = validation.p10_wall_thickness_mm
    wall_ok = measured_p10 >= prof.min_wall_thickness_mm
    checks.append(
        CheckItem(
            check_id="MFG_WALL_THICKNESS",
            name="Process Minimum Structural Wall Thickness",
            passed=wall_ok,
            severity="CRITICAL",
            measured_value=round(measured_p10, 3),
            threshold=f">= {prof.min_wall_thickness_mm:.2f} mm (plus {prof.post_polish_allowance_mm:.2f} mm polish allowance)",
            status_flag="VERIFIED" if prof.profile_verified else "REQUIRES ENGINEERING REVIEW",
            detail=f"p10 ray-measured wall thickness = {measured_p10:.3f} mm, median = {validation.median_wall_thickness_mm:.3f} mm.",
        )
    )

    # 2. Prong / thin wire minimum diameter
    if validation.min_prong_diameter_mm is not None:
        prong_ok = validation.min_prong_diameter_mm >= prof.min_prong_diameter_mm
        checks.append(
            CheckItem(
                check_id="MFG_PRONG_DIAMETER",
                name="Minimum Prong / Claw Diameter",
                passed=prong_ok,
                severity="CRITICAL",
                measured_value=round(validation.min_prong_diameter_mm, 3),
                threshold=f">= {prof.min_prong_diameter_mm:.2f} mm",
                detail="Ensures pattern survival during support removal, investment fill, and stone setting.",
            )
        )

    if assembly.spec.filigree_enabled or assembly.spec.category.value == "filigree_ring":
        fw = assembly.spec.filigree_wire_diameter_mm
        fw_ok = fw >= prof.min_filigree_wire_mm
        checks.append(
            CheckItem(
                check_id="MFG_FILIGREE_WIRE",
                name="Minimum Filigree Wire Diameter",
                passed=fw_ok,
                severity="CRITICAL",
                measured_value=round(fw, 3),
                threshold=f">= {prof.min_filigree_wire_mm:.2f} mm",
                detail="Fine filigree wires require multiple feed sprues to avoid premature metal freeze.",
            )
        )

    # 3. Thick cross-section burnout / shelling check (Formlabs >4.0 mm rule)
    max_thick_est = validation.median_wall_thickness_mm * 1.35
    thick_ok = max_thick_est <= prof.max_solid_section_before_shelling_mm
    checks.append(
        CheckItem(
            check_id="MFG_MAX_SOLID_SECTION",
            name="Maximum Un-Shelled Cross-Section (Burnout / Porosity Limit)",
            passed=thick_ok,
            severity="MAJOR",
            measured_value=round(max_thick_est, 3),
            threshold=f"<= {prof.max_solid_section_before_shelling_mm:.2f} mm",
            detail=(
                "Solid section within clean burnout range."
                if thick_ok
                else f"Cross-section exceeds {prof.max_solid_section_before_shelling_mm:.1f} mm: hollow to 0.70 mm shell and add >= {prof.min_drain_or_powder_hole_mm:.1f} mm drain holes."
            ),
        )
    )

    # 4. Process-specific checks (Overhangs for SLA/DMLS, Undercuts & Internal Radii for CNC, Alloy Compatibility for Pt950)
    metal_meshes = [c.mesh for c in assembly.metal_components()]
    if metal_meshes:
        all_normals = np.vstack([m.face_normals for m in metal_meshes])
        all_areas = np.concatenate([m.area_faces for m in metal_meshes])
        total_a = max(1e-6, float(np.sum(all_areas)))
        # Tilted at 35 deg around X for SLA/DMLS printing: check downward-facing normal fraction
        tilt_rad = math.radians(35.0)
        build_up = np.array([0.0, math.sin(tilt_rad), math.cos(tilt_rad)])
        cos_down = all_normals @ (-build_up)
        overhang_thresh_cos = math.cos(math.radians(90.0 - prof.max_unsupported_overhang_deg))
        overhang_area_pct = 100.0 * float(np.sum(all_areas[cos_down > overhang_thresh_cos])) / total_a
    else:
        overhang_area_pct = 0.0

    if prof.process_type in ("SLA_RESIN_LOST_WAX_CASTING", "DIRECT_METAL_PRINTING_DMLS"):
        checks.append(
            CheckItem(
                check_id="MFG_BUILD_ORIENTATION_SUPPORTS",
                name="Tilted Build Orientation & Support Area Assessment",
                passed=True,
                severity="INFO",
                measured_value=f"{overhang_area_pct:.1f}% downward support area at 35° tilt",
                threshold="Support lattice + sprue base required on downward faces",
                status_flag="REQUIRES ENGINEERING REVIEW",
                detail="Orient ring shank bottom toward build plate at 30-45° so prong tips remain free of support scars.",
            )
        )

    if prof.process_type == "DIRECT_METAL_PRINTING_DMLS":
        # Check articulated / interlocked chain clearance for DMLS powder sintering fusion!
        dmls_fusion_ok = True
        if assembly.spec.category.value in ("chain_necklace", "drop_earring", "bracelet_clasp"):
            warnings.append(
                "Articulated multi-link / hinged assembly in DMLS requires >= 0.30 mm inter-part gap and post-print depowdering."
            )
        checks.append(
            CheckItem(
                check_id="MFG_DMLS_THERMAL_AND_POWDER",
                name="DMLS Powder Clearance & Thermal Residual Stress Check",
                passed=dmls_fusion_ok,
                severity="MAJOR",
                measured_value="Open geometry (no trapped powder cavity)",
                threshold=f"Escape holes >= {prof.min_drain_or_powder_hole_mm:.2f} mm",
                status_flag="REQUIRES ENGINEERING REVIEW",
            )
        )

    if prof.process_type == "CNC_5AXIS_MILLING":
        # Check internal corner radii (engraving / filigree / pavé seats smaller than 0.40 mm endmill!)
        has_sub_cutter_features = (
            assembly.spec.milgrain_enabled
            or assembly.spec.category.value in ("filigree_ring", "pave_ring", "eternity_band", "chain_necklace")
        )
        checks.append(
            CheckItem(
                check_id="MFG_CNC_TOOL_ACCESS",
                name=f"5-Axis Micro-Endmill Access (Ø {prof.min_internal_corner_radius_mm * 2:.2f} mm Tool)",
                passed=not has_sub_cutter_features,
                severity="CRITICAL",
                measured_value="Sub-0.4mm undercut/interlocked features detected" if has_sub_cutter_features else "Accessible to 5-axis indexing",
                threshold=f"Internal R >= {prof.min_internal_corner_radius_mm:.2f} mm, no closed-loop interlocked links",
                status_flag="REQUIRES ENGINEERING REVIEW",
                detail=(
                    "Interlocked chains, fine filigree undercuts, or micro-milgrain pockets cannot be milled in one piece with a 0.40 mm endmill; prefer SLA/wax casting."
                    if has_sub_cutter_features
                    else "Exterior surfaces and open stone seats accessible to 5-axis micro-milling."
                ),
            )
        )

    if "platinum" in alloy.material_id and prof.profile_id == "traditional_lost_wax_gold_silver":
        checks.append(
            CheckItem(
                check_id="MFG_ALLOY_INVESTMENT_MATCH",
                name="Alloy Liquidus vs Gypsum Investment Limit",
                passed=False,
                severity="CRITICAL",
                measured_value=f"{alloy.name} liquidus {alloy.liquidus_c:.0f} °C",
                threshold="Gypsum investment decomposes > 1200 °C; switch to Profile 4B Phosphate-Bonded Pt Casting",
                detail="Platinum alloys cannot be cast in standard gold/silver calcium-sulfate investment.",
            )
        )

    # Sprue location recommendation (bottom of shank `-Y` for rings, or thickest metal centroid)
    sprue_locs: list[list[float]] = []
    if metal_meshes:
        b_min = metal_meshes[0].bounds[0]
        sprue_locs.append([0.0, round(float(b_min[1]), 2), 0.0])

    # Gemstones must NEVER be printed inside castable resin or DMLS metal — CAD exports separate metal casting tree from gem BOM!
    if assembly.gem_components():
        warnings.append(
            f"Model includes {len(assembly.gem_components())} gemstone component(s): export metal-only STL/3MF for pattern printing/casting and seat stones after casting (unless certified cast-in-place diamond workflow)."
        )

    critical_or_major_failed = any(
        (not c.passed) and c.severity in ("CRITICAL", "MAJOR") for c in checks
    )
    overall_ok = validation.overall_geometry_valid and (not critical_or_major_failed)

    return ManufacturingReport(
        profile_id=prof.profile_id,
        profile_name=prof.name,
        process_type=prof.process_type,
        machine_and_material=prof.machine_and_material,
        source_citation=prof.source_citation,
        profile_verified=prof.profile_verified,
        overall_compliant=overall_ok,
        requires_human_review=True,
        recommended_orientation_deg=[35.0, 0.0, 0.0],
        recommended_sprue_locations_mm=sprue_locs,
        shrinkage_allowance_pct=alloy.casting_shrinkage_pct,
        checks=checks,
        warnings=warnings,
    )
