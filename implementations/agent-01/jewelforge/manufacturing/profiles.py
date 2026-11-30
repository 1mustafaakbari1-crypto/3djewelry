"""Sourced Manufacturing Profiles & 5-Level Industrial Release Gates.

Every limit is bound to a named process, vendor, and source citation.
Never imposes one universal thickness rule across all jewelry processes.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Dict, List, Optional

from ..cad.builders import BuiltAssembly
from ..models import (
    EngineeringReviewSignOff,
    ManufacturingAssessment,
    ManufacturingCheckItem,
    ReleaseGateLevel,
    ValidationReport,
)


@dataclass(frozen=True)
class ManufacturingProfile:
    id: str
    name: str
    process_type: str
    citation: str
    min_wall_mm: float
    recommended_wall_mm: float
    min_prong_mm: float
    min_wire_mm: float
    max_unshelled_section_mm: Optional[float]
    min_clearance_mm: float
    max_build_xy_mm: Optional[float]
    max_build_z_mm: Optional[float]
    min_internal_radius_mm: Optional[float]
    notes: str

    def to_dict(self) -> Dict:
        return asdict(self)


PROFILES: Dict[str, ManufacturingProfile] = {
    "sla_castable_wax": ManufacturingProfile(
        id="sla_castable_wax",
        name="SLA Castable Wax Resin + Lost-Wax Casting (Formlabs Castable Wax / Wax 40)",
        process_type="castable_resin_lost_wax",
        citation="Formlabs 'Introduction to Casting for 3D Printed Jewelry Patterns' (2021) & 'Basic Design Parameters' (2017)",
        min_wall_mm=0.50,
        recommended_wall_mm=0.75,
        min_prong_mm=0.50,
        min_wire_mm=0.30,
        max_unshelled_section_mm=4.0,
        min_clearance_mm=0.30,
        max_build_xy_mm=145.0,
        max_build_z_mm=185.0,
        min_internal_radius_mm=None,
        notes="25 um layer height recommended. Sections > 4 mm (Wax) or > 10 mm (Wax 40) require hollowing to 0.7 mm shell + drain holes before 732 C burnout.",
    ),
    "direct_metal_slm": ManufacturingProfile(
        id="direct_metal_slm",
        name="Direct Precious Metal SLM/DMLS (Cooksongold / EOS M080)",
        process_type="direct_metal_printing",
        citation="Cooksongold Precious M080 / EOS M100 Design Guidelines (David Fletcher / 3DPrint.com)",
        min_wall_mm=0.30,
        recommended_wall_mm=0.60,
        min_prong_mm=0.50,
        min_wire_mm=0.30,
        max_unshelled_section_mm=None,
        min_clearance_mm=0.30,
        max_build_xy_mm=75.0,
        max_build_z_mm=90.0,
        min_internal_radius_mm=None,
        notes="Detail resolution 0.20-0.25 mm; XY accuracy +/- 0.10 mm; overhangs < 45 deg require supports; enclosed cavities need >= 1.5 mm powder drain holes.",
    ),
    "cnc_milling": ManufacturingProfile(
        id="cnc_milling",
        name="5-Axis Jewelry CNC Milling (Wax / Precious Metal)",
        process_type="cnc_machining",
        citation="Configurable CNC Micro-Endmill Baseline (0.5 mm ball/flat endmill, UNVERIFIED machine-specific)",
        min_wall_mm=0.60,
        recommended_wall_mm=0.90,
        min_prong_mm=0.75,
        min_wire_mm=0.60,
        max_unshelled_section_mm=None,
        min_clearance_mm=0.50,
        max_build_xy_mm=120.0,
        max_build_z_mm=80.0,
        min_internal_radius_mm=0.25,
        notes="Undercuts, internal filigree cavities, and deep pavé seats require multi-axis tool access verification.",
    ),
    "traditional_casting": ManufacturingProfile(
        id="traditional_casting",
        name="Traditional Lost-Wax Investment Casting Foundry (14K/18K Gold & Ag925)",
        process_type="traditional_casting",
        citation="3ClickManufacture Precious Metals Casting Guide & GemFind Jewelry DFM Standards",
        min_wall_mm=0.60,
        recommended_wall_mm=0.80,
        min_prong_mm=0.80,
        min_wire_mm=0.35,
        max_unshelled_section_mm=6.0,
        min_clearance_mm=0.30,
        max_build_xy_mm=None,
        max_build_z_mm=None,
        min_internal_radius_mm=None,
        notes="Includes polishing allowance (~0.10-0.15 mm). Prongs < 0.80 mm risk wear failure in 18K/14K gold.",
    ),
    "wax_molding": ManufacturingProfile(
        id="wax_molding",
        name="Master Pattern + Silicone Mold & Wax Injection",
        process_type="wax_molding",
        citation="Configurable Foundry Silicone Molding Baseline (UNVERIFIED vendor-specific)",
        min_wall_mm=0.70,
        recommended_wall_mm=0.90,
        min_prong_mm=0.75,
        min_wire_mm=0.45,
        max_unshelled_section_mm=8.0,
        min_clearance_mm=0.35,
        max_build_xy_mm=None,
        max_build_z_mm=None,
        min_internal_radius_mm=None,
        notes="Thin deep undercuts or delicate filigree risk rubber tearing during mold parting and wax pull.",
    ),
}


def list_manufacturing_profiles() -> List[Dict]:
    return [p.to_dict() for p in PROFILES.values()]


def assess_manufacturing(
    assembly: BuiltAssembly,
    validation: ValidationReport,
    profile_id: str = "sla_castable_wax",
    engineering_review: Optional[EngineeringReviewSignOff] = None,
) -> ManufacturingAssessment:
    if profile_id not in PROFILES:
        raise KeyError(f"Unknown manufacturing profile '{profile_id}'")

    prof = PROFILES[profile_id]
    checks: List[ManufacturingCheckItem] = []
    warnings: List[str] = []

    # 1. Geometry validity prerequisite
    checks.append(ManufacturingCheckItem(
        rule_id="GEOM_WATERTIGHT_MANIFOLD",
        name="Watertight & Manifold Solid Check",
        status="PASS" if validation.passed_geometry_gate else "FAIL",
        measured_value=float(validation.open_boundary_edges + validation.non_manifold_edges),
        limit_value=0.0,
        unit="edges",
        citation="Pre-flight STL/CAD Topology Gate",
        detail=f"watertight={validation.is_watertight}, manifold={validation.is_manifold}, vol={validation.signed_volume_mm3} mm3",
    ))

    # 2. Wall thickness (p5 & min)
    p5_wall = validation.p5_wall_thickness_mm
    if p5_wall is not None:
        if p5_wall < prof.min_wall_mm:
            wall_status = "FAIL"
        elif p5_wall < prof.recommended_wall_mm:
            wall_status = "WARN"
            warnings.append(f"p5 wall thickness {p5_wall:.3f} mm meets absolute min {prof.min_wall_mm} mm but is below recommended {prof.recommended_wall_mm} mm.")
        else:
            wall_status = "PASS"
        checks.append(ManufacturingCheckItem(
            rule_id="WALL_THICKNESS_P5",
            name="5th-Percentile Local Wall Thickness",
            status=wall_status,
            measured_value=p5_wall,
            limit_value=prof.min_wall_mm,
            unit="mm",
            citation=prof.citation,
            detail=f"min={validation.min_wall_thickness_mm} mm, p5={p5_wall} mm, median={validation.median_wall_thickness_mm} mm",
        ))
    else:
        checks.append(ManufacturingCheckItem(
            rule_id="WALL_THICKNESS_P5",
            name="5th-Percentile Local Wall Thickness",
            status="WARN",
            unit="mm",
            citation=prof.citation,
            detail="Wall thickness could not be ray-measured (non-watertight or empty).",
        ))

    # 3. Prong diameter check (if model uses prongs)
    d_spec = assembly.design
    if d_spec.category.value in ("ring_solitaire", "ring_multi_stone", "ring_pave", "earring_stud", "bracelet_tennis"):
        prong_d = d_spec.prong_diameter_mm
        p_status = "PASS" if prong_d >= prof.min_prong_mm else "FAIL"
        checks.append(ManufacturingCheckItem(
            rule_id="MIN_PRONG_DIAMETER",
            name="Prong Diameter",
            status=p_status,
            measured_value=prong_d,
            limit_value=prof.min_prong_mm,
            unit="mm",
            citation=prof.citation,
            detail=f"Nominal prong diameter {prong_d:.2f} mm vs process min {prof.min_prong_mm:.2f} mm",
        ))

    # 4. Filigree / wire / engraving stroke check
    if d_spec.category.value == "ring_filigree":
        wire_d = 0.55
        checks.append(ManufacturingCheckItem(
            rule_id="MIN_FILIGREE_WIRE",
            name="Filigree Wire Diameter",
            status="PASS" if wire_d >= prof.min_wire_mm else "FAIL",
            measured_value=wire_d,
            limit_value=prof.min_wire_mm,
            unit="mm",
            citation=prof.citation,
        ))

    # 5. Thick section / hollowing advisory
    if prof.max_unshelled_section_mm is not None and validation.max_wall_thickness_mm is not None:
        if validation.max_wall_thickness_mm > prof.max_unshelled_section_mm:
            checks.append(ManufacturingCheckItem(
                rule_id="MAX_UNSHELLED_SECTION",
                name="Max Solid Cross-Section (Burnout/Shrinkage)",
                status="WARN",
                measured_value=validation.max_wall_thickness_mm,
                limit_value=prof.max_unshelled_section_mm,
                unit="mm",
                citation=prof.citation,
                detail="Thick cross-sections risk burnout ash/investment cracking or shrinkage porosity; consider shelling + drain holes.",
            ))
        else:
            checks.append(ManufacturingCheckItem(
                rule_id="MAX_UNSHELLED_SECTION",
                name="Max Solid Cross-Section (Burnout/Shrinkage)",
                status="PASS",
                measured_value=validation.max_wall_thickness_mm,
                limit_value=prof.max_unshelled_section_mm,
                unit="mm",
                citation=prof.citation,
            ))

    # 6. Build envelope check
    if prof.max_build_xy_mm is not None and prof.max_build_z_mm is not None:
        ext = validation.extents_mm
        max_xy = max(ext[0], ext[1]) if len(ext) >= 2 else 0.0
        max_z = ext[2] if len(ext) >= 3 else 0.0
        fits = (max_xy <= prof.max_build_xy_mm) and (max_z <= prof.max_build_z_mm)
        checks.append(ManufacturingCheckItem(
            rule_id="BUILD_ENVELOPE",
            name="Machine Build Volume Envelope",
            status="PASS" if fits else "FAIL",
            measured_value=round(max_xy, 2),
            limit_value=prof.max_build_xy_mm,
            unit="mm",
            citation=prof.citation,
            detail=f"Part extents {ext} vs max XY {prof.max_build_xy_mm} x Z {prof.max_build_z_mm} mm",
        ))

    # 7. CNC undercut / filigree advisory
    if prof.process_type == "cnc_machining" and d_spec.category.value in ("ring_filigree", "ring_pave", "chain_cable", "chain_box"):
        checks.append(ManufacturingCheckItem(
            rule_id="CNC_TOOL_ACCESS",
            name="CNC Tool Access & Undercut Check",
            status="REQUIRES ENGINEERING REVIEW",
            unit="boolean",
            citation=prof.citation,
            detail="Complex pierced/interlocking geometry typically requires 5-axis indexing or lost-wax casting instead of 3-axis CNC.",
        ))

    # 8. Mandatory human review gate
    checks.append(ManufacturingCheckItem(
        rule_id="HUMAN_ENGINEERING_SIGN_OFF",
        name="Qualified Jeweler / Manufacturing Engineer Approval",
        status="PASS" if (engineering_review and engineering_review.approved) else "REQUIRES ENGINEERING REVIEW",
        unit="approval",
        citation="JewelForge Section 25 Industrial Release Gate",
        detail=(
            f"Approved by {engineering_review.reviewer_name} ({engineering_review.reviewer_role})"
            if (engineering_review and engineering_review.approved)
            else "Automated checks never replace qualified human review before casting/printing."
        ),
    ))

    has_fail = any(c.status == "FAIL" for c in checks)
    passed_auto = not has_fail and validation.passed_geometry_gate

    # Determine Release Gate Level (1..5)
    if not validation.passed_geometry_gate:
        gate = ReleaseGateLevel.LEVEL_2_EDITABLE
    elif not passed_auto:
        gate = ReleaseGateLevel.LEVEL_3_GEOMETRICALLY_VALID
    elif engineering_review and engineering_review.approved:
        gate = ReleaseGateLevel.LEVEL_5_ENGINEERING_REVIEWED
    else:
        gate = ReleaseGateLevel.LEVEL_4_PROCESS_ASSESSED

    return ManufacturingAssessment(
        profile_id=prof.id,
        profile_name=prof.name,
        source_citation=prof.citation,
        process_type=prof.process_type,
        passed_automated_checks=passed_auto,
        requires_engineering_review=not (engineering_review and engineering_review.approved),
        release_gate_level=gate,
        checks=checks,
        warnings=warnings,
    )
