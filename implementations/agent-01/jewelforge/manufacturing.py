"""Sourced Manufacturing Engineering Process Profiles (Section 13).

Supports 5 independent jewelry production profiles with machine/process-specific
limits, documented sources, and honest PASS / WARN / FAIL / REQUIRES_ENGINEERING_REVIEW
assessments. Never imposes one universal minimum thickness across all processes.
"""

from __future__ import annotations

from typing import Dict, Any, List, Optional
import math
import numpy as np

from jewelforge.cad.assemblies import JewelryAssembly
from jewelforge.validation import validate_assembly
from jewelforge.physics import compute_thermal_and_casting_physics


MANUFACTURING_PROFILES: Dict[str, Dict[str, Any]] = {
    "castable_wax_40": {
        "id": "castable_wax_40",
        "name": "Castable Resin SLA + Lost-Wax Casting (Formlabs Castable Wax 40 Resin)",
        "process_type": "SLA_CASTABLE_RESIN_INVESTMENT_CASTING",
        "machine_reference": "Formlabs Form 3 / Form 4 (25–50 um layer height)",
        "source": (
            "Formlabs: 'Introduction to Casting for 3D Printed Jewelry Patterns' (2021) & "
            "'Jewelry 3D Printing: Basic Design Parameters, Supports, Orientation' (2017)"
        ),
        "source_verified": True,
        "limits": {
            "min_structural_wall_mm": 0.50,
            "recommended_wall_mm": 0.75,
            "min_hollow_shell_wall_mm": 0.70,
            "min_filigree_wire_mm": 0.30,
            "min_prong_diameter_mm": 0.50,
            "recommended_prong_diameter_mm": 0.70,
            "max_solid_section_before_hollowing_mm": 4.00,
            "hard_max_solid_section_mm": 10.00,
            "min_engraving_depth_mm": 0.20,
        },
        "notes": [
            "Castable Wax 40 contains 40% liquid wax for clean burnout; thicker sections (>4 mm) require hollowing + drain holes.",
            "Fine filigree down to 0.30 mm wire is printable but requires multi-point sprue feeding to prevent metal freezing.",
            "Light-touch supports recommended to leave positive nubs rather than dimples.",
        ],
    },
    "dmls_precious_metal": {
        "id": "dmls_precious_metal",
        "name": "Direct Metal Laser Sintering (DMLS / SLM — 18K Gold / Pt950)",
        "process_type": "POWDER_BED_FUSION_PRECIOUS_METAL",
        "machine_reference": "EOS M 100 / Cooksongold Precious M 080 (20–40 um powder layer)",
        "source": "KD Hardware DMLS Production Guide & KingstarMold DMLS Design Guide (2025)",
        "source_verified": True,
        "limits": {
            "min_supported_wall_mm": 0.80,
            "min_unsupported_wall_mm": 1.00,
            "min_feature_gap_mm": 0.40,
            "min_hole_diameter_mm": 1.00,
            "min_powder_escape_hole_mm": 2.00,
            "min_prong_diameter_mm": 0.80,
            "min_engraving_depth_mm": 0.50,
            "max_overhang_angle_deg": 45.0,
        },
        "notes": [
            "Laser heat conduction closes engraved features narrower or shallower than 0.50 mm.",
            "Hollow cavities MUST include 2–5 mm powder-escape ports.",
            "Post-processing polishing allowance (~0.15–0.20 mm) and support removal on non-cosmetic surfaces required.",
        ],
    },
    "cnc_5axis": {
        "id": "cnc_5axis",
        "name": "5-Axis CNC Jewelry Milling (Direct Metal)",
        "process_type": "SUBTRACTIVE_5AXIS_CNC_MILLING",
        "machine_reference": "5-Axis Micro-Mill (min 0.5 mm ball-nose endmill, configurable)",
        "source": "CONFIGURABLE_WORKSHOP_PROFILE (verify against specific CAM tooling & fixture)",
        "source_verified": False,
        "limits": {
            "min_wall_thickness_mm": 0.65,
            "min_internal_corner_radius_mm": 0.25,
            "min_prong_diameter_mm": 0.80,
            "max_undercut_face_ratio": 0.12,
        },
        "notes": [
            "Internal cavities, undercut galleries, and interlocking chain links cannot be milled in one setup.",
            "Minimum internal corner radius is physically bounded by smallest cutter radius (0.25 mm for 0.5 mm cutter).",
        ],
    },
    "traditional_casting": {
        "id": "traditional_casting",
        "name": "Traditional Lost-Wax Investment Casting (Foundry Bench Standard)",
        "process_type": "INVESTMENT_CASTING",
        "machine_reference": "Vacuum-assist / Centrifugal precious metal casting flask",
        "source": "Santa Fe Symposium / Rio Grande & Hoover & Strong Casting Guidelines",
        "source_verified": True,
        "limits": {
            "min_structural_wall_mm": 0.60,
            "min_prong_diameter_mm": 0.70,
            "max_chvorinov_modulus_ratio": 2.80,
            "polishing_allowance_mm": 0.15,
            "max_solid_section_mm": 6.00,
        },
        "notes": [
            "Large thickness transitions (high Chvorinov modulus ratio) risk shrinkage porosity without riser/sprue feeding.",
            "Allow 0.15–0.25 mm extra thickness on prongs & bezels for post-casting tumbling and bench polishing.",
        ],
    },
    "wax_milling_4axis": {
        "id": "wax_milling_4axis",
        "name": "4-Axis Rotary Wax Milling (Direct Carving Wax Pattern)",
        "process_type": "SUBTRACTIVE_4AXIS_WAX_MILLING",
        "machine_reference": "4-Axis Rotary Jewelry Wax Mill (e.g., Revo / Mira — configurable)",
        "source": "CONFIGURABLE_WORKSHOP_PROFILE (verify against rotary cutter geometry)",
        "source_verified": False,
        "limits": {
            "min_wall_thickness_mm": 0.70,
            "min_prong_diameter_mm": 0.75,
            "min_groove_width_mm": 0.35,
        },
        "notes": [
            "Carving wax burns out cleanly with zero resin ash, ideal for heavy signet and classic bands.",
            "Deep undercut galleries and interlocking chains are unsuitable for 4-axis rotary milling.",
        ],
    },
}


def _check_item(
    check_id: str,
    title: str,
    status: str,  # PASS | WARN | FAIL | REQUIRES_ENGINEERING_REVIEW
    measured: Any,
    limit: Any,
    detail: str,
) -> Dict[str, Any]:
    return {
        "check_id": check_id,
        "title": title,
        "status": status,
        "measured": measured,
        "limit": limit,
        "detail": detail,
    }


def assess_manufacturing(
    assembly: JewelryAssembly,
    profile_id: str = "castable_wax_40",
    validation_report: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Run process-specific manufacturing feasibility checks against a chosen profile."""
    if profile_id not in MANUFACTURING_PROFILES:
        raise ValueError(f"Unknown manufacturing profile '{profile_id}'. Available: {list(MANUFACTURING_PROFILES.keys())}")

    prof = MANUFACTURING_PROFILES[profile_id]
    lim = prof["limits"]
    val = validation_report or validate_assembly(assembly)
    cast_rep = val["castable_metal_report"]
    thick = cast_rep.get("wall_thickness_mm") or {}
    p5_wall = thick.get("p5_mm")
    p95_wall = thick.get("p95_mm")
    thermal = compute_thermal_and_casting_physics(assembly)

    checks: List[Dict[str, Any]] = []

    # 1. Geometry watertightness prerequisite (mandatory for ALL manufacturing processes)
    if cast_rep["is_watertight"] and cast_rep["passed"]:
        checks.append(_check_item(
            "GEO_WATERTIGHT", "Watertight Manifold Solid", "PASS",
            "Watertight & Manifold", "Required",
            "Castable metal geometry passed watertight and 2-manifold topology verification.",
        ))
    else:
        checks.append(_check_item(
            "GEO_WATERTIGHT", "Watertight Manifold Solid", "FAIL",
            f"watertight={cast_rep['is_watertight']}", "Watertight required",
            "Mesh contains critical topological defects; must be repaired prior to slicing/CAM.",
        ))

    # 2. Minimum wall thickness check (process-specific)
    min_wall_req = lim.get("min_structural_wall_mm") or lim.get("min_supported_wall_mm") or lim.get("min_wall_thickness_mm", 0.6)
    is_filigree = assembly.jewelry_type == "filigree_ring"
    effective_min = lim.get("min_filigree_wire_mm", min_wall_req) if is_filigree else min_wall_req
    if p5_wall is not None:
        if p5_wall >= effective_min:
            checks.append(_check_item(
                "WALL_MIN", "Minimum Wall Thickness (p5 ray-cast)", "PASS",
                f"{p5_wall:.3f} mm", f">= {effective_min:.2f} mm",
                "Measured 5th-percentile local wall thickness satisfies process minimum.",
            ))
        elif p5_wall >= effective_min * 0.78:
            checks.append(_check_item(
                "WALL_MIN", "Minimum Wall Thickness (p5 ray-cast)", "WARN",
                f"{p5_wall:.3f} mm", f">= {effective_min:.2f} mm",
                "Localized thin regions detected (e.g. tapered claw tips or edge bevels); inspect close-ups.",
            ))
        else:
            checks.append(_check_item(
                "WALL_MIN", "Minimum Wall Thickness (p5 ray-cast)", "FAIL",
                f"{p5_wall:.3f} mm", f">= {effective_min:.2f} mm",
                f"Wall thickness below {prof['name']} threshold; risk of incomplete fill, warping, or fracture.",
            ))
    else:
        checks.append(_check_item(
            "WALL_MIN", "Minimum Wall Thickness", "REQUIRES_ENGINEERING_REVIEW",
            "Unavailable", f">= {effective_min:.2f} mm",
            "Ray-cast thickness measurement unavailable on non-watertight geometry.",
        ))

    # 3. Thick section / hollowing & burnout check (Castable Wax & Traditional Casting)
    if "max_solid_section_before_hollowing_mm" in lim and p95_wall is not None:
        max_sec = lim["max_solid_section_before_hollowing_mm"]
        hard_max = lim.get("hard_max_solid_section_mm", 10.0)
        if p95_wall <= max_sec:
            checks.append(_check_item(
                "WALL_MAX_BURNOUT", "Max Solid Section (Burnout Expansion)", "PASS",
                f"{p95_wall:.2f} mm", f"<= {max_sec:.2f} mm",
                "Cross sections within Castable Wax 40 standard burnout envelope.",
            ))
        elif p95_wall <= hard_max:
            checks.append(_check_item(
                "WALL_MAX_BURNOUT", "Max Solid Section (Burnout Expansion)", "WARN",
                f"{p95_wall:.2f} mm", f"<= {max_sec:.2f} mm recommended",
                "Thick cross sections (>4 mm): shell interior to 0.7 mm wall with drain hole or add extra wax sprues.",
            ))
        else:
            checks.append(_check_item(
                "WALL_MAX_BURNOUT", "Max Solid Section (Burnout Expansion)", "FAIL",
                f"{p95_wall:.2f} mm", f"<= {hard_max:.2f} mm",
                "Exceeds 10 mm solid resin burnout limit; high investment cracking / ash defect risk.",
            ))

    # 4. Prong / thin wire diameter check
    prong_min = lim.get("min_prong_diameter_mm", 0.6)
    prongs = [c for c in assembly.components if c.component_type in ("prong", "filigree")]
    if prongs:
        diams = [
            float(c.parameters.get("prong_diameter_mm") or c.parameters.get("bead_diameter_mm") or c.parameters.get("wire_diameter_mm") or 0.9)
            for c in prongs
        ]
        min_d = min(diams)
        if min_d >= prong_min:
            checks.append(_check_item(
                "PRONG_DIAM", "Minimum Prong / Wire Diameter", "PASS",
                f"{min_d:.2f} mm", f">= {prong_min:.2f} mm",
                "Prongs/wires satisfy minimum printable/castable diameter.",
            ))
        else:
            checks.append(_check_item(
                "PRONG_DIAM", "Minimum Prong / Wire Diameter", "WARN" if min_d >= 0.45 else "FAIL",
                f"{min_d:.2f} mm", f">= {prong_min:.2f} mm",
                "Fine prongs/beads are below process recommendation; increase diameter or verify polishing loss.",
            ))

    # 5. Process-specific geometry constraints (CNC undercuts, DMLS overhangs/engraving, Casting modulus)
    if profile_id == "dmls_precious_metal":
        # Check overhang faces (downward normals > 45 deg from vertical)
        cast_mesh = assembly.get_castable_metal_mesh(boolean_merge=(assembly.jewelry_type != "chain_assembly"))
        nz = cast_mesh.face_normals[:, 1]  # Y-up build orientation
        overhang_ratio = float(np.mean(nz < -math.cos(math.radians(45.0))))
        checks.append(_check_item(
            "DMLS_OVERHANG", "Downward Overhang Area (>45 deg)", "WARN" if overhang_ratio > 0.15 else "PASS",
            f"{overhang_ratio * 100:.1f}% surface area", "<= 15% unsupported",
            "Overhangs require metallic support structures and post-build removal/polishing.",
        ))
        if assembly.jewelry_type == "engraved_ring":
            gd = float(assembly.parameters.get("groove_depth_mm", 0.35))
            checks.append(_check_item(
                "DMLS_ENGRAVE", "Engraving Depth vs Powder Sintering Closure",
                "PASS" if gd >= 0.50 else "WARN",
                f"{gd:.2f} mm", ">= 0.50 mm",
                "Engravings shallower than 0.50 mm may fuse closed during DMLS laser sintering.",
            ))

    if profile_id in ("cnc_5axis", "wax_milling_4axis"):
        if assembly.jewelry_type in ("chain_assembly", "filigree_ring", "complex_halo_ring"):
            checks.append(_check_item(
                "CAM_ACCESS", "Tool Accessibility & Undercuts", "FAIL",
                assembly.jewelry_type, "Accessible 4/5-axis surfaces",
                "Interlocking links, pierced filigree, or deep halo under-galleries cannot be machined without tool collision.",
            ))
        else:
            checks.append(_check_item(
                "CAM_ACCESS", "Tool Accessibility & Undercuts", "REQUIRES_ENGINEERING_REVIEW",
                "Standard geometry", "CAM toolpath simulation required",
                "Verify internal stone-seat corner radii >= 0.25 mm cutter radius and fixture clamping in CAM.",
            ))

    if profile_id in ("castable_wax_40", "traditional_casting"):
        ratio = thermal["max_to_min_component_modulus_ratio"]
        checks.append(_check_item(
            "CAST_FEEDING", "Chvorinov Modulus Ratio (Solidification Feeding)",
            "PASS" if ratio <= 2.8 else "WARN",
            f"{ratio:.2f}x", "<= 2.80x",
            f"Recommended main sprue diameter {thermal['recommended_main_sprue_diameter_mm']} mm. "
            f"Apply {thermal['recommended_pattern_scale_compensation']:.4f}x shrinkage compensation.",
        ))

    # 6. Mixed-metal two-part fabrication notice
    metal_mats = sorted({c.material_id for c in assembly.get_metal_components()})
    if len(metal_mats) > 1:
        checks.append(_check_item(
            "MIXED_METAL", "Multi-Alloy Fabrication Split", "REQUIRES_ENGINEERING_REVIEW",
            ", ".join(metal_mats), "Separate alloy castings + laser weld",
            "Mixed-metal piece MUST be exported and cast as separate alloy sub-assemblies, then assembled/welded.",
        ))

    # 7. Mandatory qualified engineering review gate
    checks.append(_check_item(
        "HUMAN_SIGN_OFF", "Qualified Bench / Foundry Sign-Off", "REQUIRES_ENGINEERING_REVIEW",
        "Pending", "Required for Level 5 release",
        "Automated geometric checks do not certify stone-setting security, foundry burnout schedule, or assay compliance.",
    ))

    has_fail = any(c["status"] == "FAIL" for c in checks)
    has_warn = any(c["status"] == "WARN" for c in checks)
    if has_fail:
        overall = "FAIL"
    elif has_warn:
        overall = "WARN_REQUIRES_REVIEW"
    else:
        overall = "PASS_WITH_REVIEW"

    return {
        "profile_id": profile_id,
        "profile_name": prof["name"],
        "process_type": prof["process_type"],
        "machine_reference": prof["machine_reference"],
        "source": prof["source"],
        "source_verified": prof["source_verified"],
        "overall_status": overall,
        "checks": checks,
        "profile_notes": prof["notes"],
        "casting_summary": {
            "recommended_sprue_diameter_mm": thermal["recommended_main_sprue_diameter_mm"],
            "shrinkage_compensation_factor": thermal["recommended_pattern_scale_compensation"],
        },
    }


def list_manufacturing_profiles() -> List[Dict[str, Any]]:
    return list(MANUFACTURING_PROFILES.values())
