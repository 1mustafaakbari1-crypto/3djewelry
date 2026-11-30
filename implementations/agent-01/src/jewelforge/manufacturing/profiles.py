"""Sourced Manufacturing Engineering Profiles & 5-Level Industrial Release Gates (Sections 13 & 25).

CRITICAL POLICY:
- Manufacturing limits are strictly tied to specific machines, materials, processes, and cited sources.
- Never enforce one universal minimum wall thickness across all processes.
- Never auto-certify Level 5 (Engineering-Reviewed); qualified human review is always required before production.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Dict, List

from ..cad.generators import Assembly
from ..schemas import (
    GeometryValidationReport,
    ManufacturingAssessment,
    ManufacturingCheck,
    ReleaseGateLevel,
)


@dataclass(frozen=True)
class ManufacturingProfileSpec:
    profile_id: str
    name: str
    version: str
    process_family: str
    source_citation: str
    verified_source: bool
    max_envelope_mm: tuple[float, float, float]
    min_wall_mm: float
    recommended_wall_mm: float
    min_filigree_wire_mm: float
    min_prong_mm: float
    max_solid_section_before_hollow_mm: float
    min_detail_mm: float
    min_drain_hole_mm: float
    notes: str

    def to_dict(self) -> Dict:
        return asdict(self)


MANUFACTURING_PROFILES: Dict[str, ManufacturingProfileSpec] = {
    "formlabs_castable_wax_40": ManufacturingProfileSpec(
        profile_id="formlabs_castable_wax_40",
        name="Castable Resin SLA + Lost-Wax Casting (Formlabs Castable Wax / Wax 40)",
        version="Formlabs-2021-2026-v1",
        process_family="castable_resin_lost_wax",
        source_citation=(
            "Formlabs 'Introduction to Casting for 3D Printed Jewelry Patterns' (2021) & "
            "'Jewelry 3D Printing: Basic Design Parameters' (2017); 3dx.info Castable Resin Guide (2026)"
        ),
        verified_source=True,
        max_envelope_mm=(145.0, 145.0, 185.0),
        min_wall_mm=0.50,
        recommended_wall_mm=0.75,
        min_filigree_wire_mm=0.30,
        min_prong_mm=0.50,
        max_solid_section_before_hollow_mm=4.0,
        min_detail_mm=0.30,
        min_drain_hole_mm=1.50,
        notes="Print supports are NOT casting sprues. Sections >4 mm must be shelled (0.7 mm walls) with drain holes for uncured resin.",
    ),
    "eos_precious_m080_dmls": ManufacturingProfileSpec(
        profile_id="eos_precious_m080_dmls",
        name="Direct Precious Metal Laser Sintering / DMLS (EOS Precious M080 / CooksonGold)",
        version="CooksonGold-EOS-M080-2024",
        process_family="direct_metal_printing",
        source_citation="CooksonGold / EOS Precious M080 specification (David Fletcher interview, 3DPrint.com, 2024)",
        verified_source=True,
        max_envelope_mm=(75.0, 75.0, 90.0),
        min_wall_mm=0.30,
        recommended_wall_mm=0.50,
        min_filigree_wire_mm=0.25,
        min_prong_mm=0.45,
        max_solid_section_before_hollow_mm=12.0,
        min_detail_mm=0.25,
        min_drain_hole_mm=1.50,
        notes="XY accuracy ±0.10 mm; add 0.15-0.25 mm polishing allowance; internal cavities require powder escape holes >=1.5 mm.",
    ),
    "traditional_lost_wax_imaterialise": ManufacturingProfileSpec(
        profile_id="traditional_lost_wax_imaterialise",
        name="Commercial Precious Metal Lost-Wax Casting (i.materialise Bureau Standard)",
        version="i.materialise-jewelry-guide-2021",
        process_family="traditional_casting",
        source_citation="i.materialise '5 Essential 3D Modeling Tips for 3D Printed Jewelry' (2019/2021)",
        verified_source=True,
        max_envelope_mm=(88.0, 88.0, 125.0),
        min_wall_mm=0.60,
        recommended_wall_mm=0.80,
        min_filigree_wire_mm=0.60,
        min_prong_mm=0.80,
        max_solid_section_before_hollow_mm=6.0,
        min_detail_mm=0.35,
        min_drain_hole_mm=1.50,
        notes="Small details >=0.35 mm width x 0.40 mm height; hollow models require >=3 release holes >=1.5 mm.",
    ),
    "cnc_5axis_milling": ManufacturingProfileSpec(
        profile_id="cnc_5axis_milling",
        name="CNC 4/5-Axis Wax or Precious Metal Milling (Workshop Baseline)",
        version="configurable-workshop-v1",
        process_family="cnc_milling",
        source_citation="CONFIGURABLE / UNVERIFIED — Workshop-specific tooling baseline (assumes 0.50 mm ball-end micro-mill).",
        verified_source=False,
        max_envelope_mm=(100.0, 100.0, 60.0),
        min_wall_mm=0.60,
        recommended_wall_mm=1.00,
        min_filigree_wire_mm=0.80,
        min_prong_mm=0.75,
        max_solid_section_before_hollow_mm=20.0,
        min_detail_mm=0.50,
        min_drain_hole_mm=1.00,
        notes="Undercuts, closed chain links, and deep internal stone galleries require 5-axis indexing or post-CNC bench fabrication.",
    ),
    "bench_fabrication_hybrid": ManufacturingProfileSpec(
        profile_id="bench_fabrication_hybrid",
        name="Traditional Bench Fabrication & Wax Milling (Goldsmith Review Profile)",
        version="configurable-bench-v1",
        process_family="bench_fabrication",
        source_citation="CONFIGURABLE / UNVERIFIED — Traditional goldsmith durability heuristics; requires master bench review.",
        verified_source=False,
        max_envelope_mm=(120.0, 120.0, 120.0),
        min_wall_mm=0.80,
        recommended_wall_mm=1.20,
        min_filigree_wire_mm=0.50,
        min_prong_mm=0.80,
        max_solid_section_before_hollow_mm=10.0,
        min_detail_mm=0.40,
        min_drain_hole_mm=1.50,
        notes="Prioritizes long-term wear resistance and stone-setting metal stock.",
    ),
}


def list_manufacturing_profiles() -> List[Dict]:
    return [p.to_dict() for p in MANUFACTURING_PROFILES.values()]


def assess_manufacturing(
    assembly: Assembly,
    validation: GeometryValidationReport,
    profile_id: str = "formlabs_castable_wax_40",
) -> ManufacturingAssessment:
    """Evaluate a validated 3D jewelry assembly against a specific manufacturing profile."""
    if profile_id not in MANUFACTURING_PROFILES:
        raise KeyError(f"Unknown manufacturing profile: {profile_id}")
    prof = MANUFACTURING_PROFILES[profile_id]
    checks: List[ManufacturingCheck] = []

    # 1. Geometry watertight & manifold gate
    checks.append(
        ManufacturingCheck(
            rule_id="MFG_GEOM_MANIFOLD",
            name="Watertight & 2-Manifold Solid Integrity",
            status="PASS" if (validation.is_watertight and validation.is_manifold) else "FAIL",
            measured=f"watertight={validation.is_watertight}, open_edges={validation.open_boundary_edges}, non_manifold={validation.non_manifold_edges}",
            requirement="watertight=True, open_edges=0, non_manifold=0",
            source=prof.source_citation,
        )
    )

    # 2. Build envelope check
    bx, by, bz = validation.bounding_box_mm["x"], validation.bounding_box_mm["y"], validation.bounding_box_mm["z"]
    ex, ey, ez = prof.max_envelope_mm
    env_ok = (bx <= ex) and (by <= ey) and (bz <= ez)
    checks.append(
        ManufacturingCheck(
            rule_id="MFG_BUILD_ENVELOPE",
            name="Machine Build Envelope Compliance",
            status="PASS" if env_ok else "FAIL",
            measured=f"{bx:.2f} x {by:.2f} x {bz:.2f} mm",
            requirement=f"<= {ex:.1f} x {ey:.1f} x {ez:.1f} mm",
            source=prof.source_citation,
        )
    )

    # 3. Minimum wall thickness (using 5th-percentile ray-cast to ignore sharp facet-tip grazing noise)
    wt_p5 = validation.wall_thickness_mm.get("p5_mm", 0.0)
    wt_max = validation.wall_thickness_mm.get("max_mm", 0.0)
    is_filigree = assembly.spec.archetype.value in ("filigree_ring", "decorative_detail")
    min_req = prof.min_filigree_wire_mm if is_filigree else prof.min_wall_mm
    if not prof.verified_source:
        wt_status = "CONFIGURABLE_UNVERIFIED" if wt_p5 >= min_req else "FAIL"
    elif wt_p5 >= prof.recommended_wall_mm:
        wt_status = "PASS"
    elif wt_p5 >= min_req:
        wt_status = "WARNING"
    else:
        wt_status = "FAIL"

    checks.append(
        ManufacturingCheck(
            rule_id="MFG_MIN_WALL_THICKNESS",
            name="Minimum Metal Wall / Wire Thickness (Ray-Cast P5)",
            status=wt_status,
            measured=f"P5={wt_p5:.3f} mm (min={validation.wall_thickness_mm.get('min_mm', 0.0):.3f} mm, median={validation.wall_thickness_mm.get('median_mm', 0.0):.3f} mm)",
            requirement=f">= {min_req:.2f} mm min ({prof.recommended_wall_mm:.2f} mm recommended)",
            source=prof.source_citation,
            notes="Ray-cast P5 metric mitigates grazing-angle noise at beveled prong tips.",
        )
    )

    # 4. Thick solid section / hollowing & shelling check (Formlabs >4 mm rule!)
    hollow_status = "PASS"
    hollow_note = "Within solid castable thickness limit."
    if wt_max > prof.max_solid_section_before_hollow_mm:
        hollow_status = "WARNING"
        hollow_note = (
            f"Max local section {wt_max:.2f} mm exceeds {prof.max_solid_section_before_hollow_mm:.1f} mm; "
            f"consider shelling (0.7 mm wall) with >= {prof.min_drain_hole_mm:.1f} mm drain holes to prevent burnout expansion/porosity."
        )
    checks.append(
        ManufacturingCheck(
            rule_id="MFG_THICK_SECTION_HOLLOWING",
            name="Maximum Solid Section / Burnout Expansion Risk",
            status=hollow_status,
            measured=f"max_section={wt_max:.2f} mm",
            requirement=f"<= {prof.max_solid_section_before_hollow_mm:.1f} mm solid (else hollow + drain holes)",
            source=prof.source_citation,
            notes=hollow_note,
        )
    )

    # 5. Prong diameter check (if ring/setting has prongs)
    if assembly.spec.ring and assembly.spec.ring.has_center_stone and assembly.spec.ring.setting_type in ("prong", "halo"):
        pd = assembly.spec.ring.prong_diameter_mm
        p_status = "PASS" if pd >= prof.min_prong_mm + 0.15 else ("WARNING" if pd >= prof.min_prong_mm else "FAIL")
        checks.append(
            ManufacturingCheck(
                rule_id="MFG_PRONG_DIAMETER",
                name="Stone-Setting Prong Diameter Allowance",
                status=p_status,
                measured=f"{pd:.2f} mm ({assembly.spec.ring.prong_count} prongs)",
                requirement=f">= {prof.min_prong_mm:.2f} mm minimum (+ polishing stock)",
                source=prof.source_citation,
            )
        )

    # 6. Process-specific geometry constraints (CNC undercuts, articulated chains, casting sprues)
    if prof.process_family == "cnc_milling":
        has_undercuts = assembly.spec.archetype.value in (
            "filigree_ring", "link_chain", "eternity_band", "pave_ring", "complex_assembly", "solitaire_ring"
        )
        checks.append(
            ManufacturingCheck(
                rule_id="MFG_CNC_UNDERCUT_ACCESS",
                name="CNC Cutter Accessibility & Undercuts",
                status="REQUIRES_ENGINEERING_REVIEW" if has_undercuts else "PASS",
                measured=f"archetype={assembly.spec.archetype.value}",
                requirement="Tool clearance >= 0.50 mm ball-end cutter; no inaccessible trapped internal galleries",
                source=prof.source_citation,
                notes="Multi-axis CAM toolpath verification required; interlocked chain links cannot be milled monolithically.",
            )
        )
    else:
        checks.append(
            ManufacturingCheck(
                rule_id="MFG_SPRUE_AND_SUPPORT_PLAN",
                name="Spruing, Tree Orientation & Stone-Setting Clearance",
                status="REQUIRES_ENGINEERING_REVIEW",
                measured=f"metal_components={len(assembly.metal_components())}, gemstones={len(assembly.gem_components())}",
                requirement="Print supports != casting sprues; foundry sprue placement & investment burnout schedule required",
                source=prof.source_citation,
                notes=prof.notes,
            )
        )

    # Determine overall status and strict 5-Level Release Gate
    has_fail = any(c.status == "FAIL" for c in checks)
    has_warn = any(c.status in ("WARNING", "CONFIGURABLE_UNVERIFIED") for c in checks)

    if not validation.passed:
        gate = ReleaseGateLevel.LEVEL_2_EDITABLE_DIGITAL_MODEL
        overall = "FAIL"
    elif has_fail:
        gate = ReleaseGateLevel.LEVEL_3_GEOMETRICALLY_VALID
        overall = "FAIL"
    elif has_warn:
        gate = ReleaseGateLevel.LEVEL_4_PROCESS_ASSESSED
        overall = "WARNINGS"
    else:
        # NEVER automatically issue LEVEL_5_ENGINEERING_REVIEWED!
        gate = ReleaseGateLevel.LEVEL_4_PROCESS_ASSESSED
        overall = "REQUIRES_ENGINEERING_REVIEW"

    return ManufacturingAssessment(
        profile_id=prof.profile_id,
        profile_name=prof.name,
        profile_version=prof.version,
        source_citation=prof.source_citation,
        overall_status=overall,
        release_gate=gate,
        human_review_required=True,
        checks=checks,
        limitations=[
            "Automated process assessment does NOT certify foundry safety, stone-setting security, or alloy metallurgy.",
            "LEVEL_5_ENGINEERING_REVIEWED requires explicit sign-off by a qualified jewelry CAD/casting engineer.",
            "Gemstones are exported separately or flagged as non-castable reference bodies — remove gemstones prior to resin printing/casting.",
        ],
    )
