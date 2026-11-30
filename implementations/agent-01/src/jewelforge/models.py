"""Core domain schemas with strict epistemic provenance and release-gate traceability."""
from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class ProvenanceStatus(str, Enum):
    OBSERVED = "OBSERVED"
    MEASURED = "MEASURED"
    USER_SUPPLIED = "USER-SUPPLIED"
    INFERRED = "INFERRED"
    UNKNOWN = "UNKNOWN"


class ReleaseGateLevel(str, Enum):
    LEVEL_0_INVALID = "LEVEL 0 — FAILED / UNBUILT"
    LEVEL_1_VISUAL = "LEVEL 1 — VISUAL RECONSTRUCTION"
    LEVEL_2_EDITABLE = "LEVEL 2 — EDITABLE DIGITAL MODEL"
    LEVEL_3_GEOMETRICALLY_VALID = "LEVEL 3 — GEOMETRICALLY VALID MODEL"
    LEVEL_4_PROCESS_ASSESSED = "LEVEL 4 — PROCESS-ASSESSED MODEL"
    LEVEL_5_ENGINEERING_REVIEWED = "LEVEL 5 — ENGINEERING-REVIEWED MODEL"


class JewelryCategory(str, Enum):
    PLAIN_BAND = "plain_band"
    SOLITAIRE_RING = "solitaire_ring"
    THREE_STONE_RING = "three_stone_ring"
    HALO_RING = "halo_ring"
    ENGRAVED_RING = "engraved_ring"
    FILIGREE_RING = "filigree_ring"
    PAVE_RING = "pave_ring"
    ETERNITY_BAND = "eternity_band"
    SIGNET_RING = "signet_ring"
    MIXED_METAL_RING = "mixed_metal_ring"
    STUD_EARRING = "stud_earring"
    HOOP_EARRING = "hoop_earring"
    DROP_EARRING = "drop_earring"
    GOLD_PENDANT = "gold_pendant"
    GEMSTONE_PENDANT = "gemstone_pendant"
    CHAIN_NECKLACE = "chain_necklace"
    BRACELET_CLASP = "bracelet_clasp"
    BANGLE_BRACELET = "bangle_bracelet"
    BROOCH = "brooch"
    CUFFLINK = "cufflink"


class ShankProfile(str, Enum):
    COMFORT_FIT = "comfort_fit"
    ROUNDED = "rounded"
    FLAT = "flat"
    KNIFE_EDGE = "knife_edge"
    CATHEDRAL = "cathedral"
    SPLIT_SHANK = "split_shank"
    TAPERED = "tapered"
    WIDE_BAND = "wide_band"


class GemCut(str, Enum):
    ROUND_BRILLIANT = "round_brilliant"
    PRINCESS = "princess"
    EMERALD_CUT = "emerald_cut"
    ASSCHER = "asscher"
    OVAL = "oval"
    PEAR = "pear"
    MARQUISE = "marquise"
    CUSHION = "cushion"
    RADIANT = "radiant"
    BAGUETTE = "baguette"
    HEART = "heart"
    CABOCHON = "cabochon"
    PEARL_SPHERE = "pearl_sphere"


class ProvenancedValue(BaseModel):
    value: Any
    unit: str = ""
    provenance: ProvenanceStatus = ProvenanceStatus.USER_SUPPLIED
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    note: str = ""


class ComponentSpec(BaseModel):
    component_id: str
    name: str
    component_type: str  # metal_structural | metal_setting | metal_microdetail | gemstone | mechanism
    parent_id: str | None = None
    material_id: str
    finish_id: str = "mirror_polished"
    is_gemstone: bool = False
    parameters: dict[str, Any] = Field(default_factory=dict)
    dimensions_mm: dict[str, float] = Field(default_factory=dict)
    source_image_region: list[int] | None = None  # [x, y, w, h] in pixels when reconstructed
    provenance: ProvenanceStatus = ProvenanceStatus.USER_SUPPLIED
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    assumptions: list[str] = Field(default_factory=list)
    validation_status: str = "PENDING"


class JewelrySpec(BaseModel):
    spec_id: str
    category: JewelryCategory = JewelryCategory.SOLITAIRE_RING
    title: str = "Solitaire Engagement Ring"
    primary_metal_id: str = "gold_18k_yellow"
    secondary_metal_id: str = "platinum_950_ru"
    finish_id: str = "mirror_polished"
    primary_gem_id: str = "diamond"
    accent_gem_id: str = "diamond"
    gem_cut: GemCut = GemCut.ROUND_BRILLIANT
    ring_size_us: float = 7.0
    inner_diameter_mm: float = 17.32
    shank_profile: ShankProfile = ShankProfile.COMFORT_FIT
    band_width_mm: float = 2.30
    band_thickness_mm: float = 1.80
    center_stone_diameter_mm: float = 6.50
    center_stone_aspect: float = 1.0
    prong_count: int = 6
    prong_diameter_mm: float = 0.85
    gallery_height_mm: float = 1.60
    side_stone_count: int = 0
    side_stone_diameter_mm: float = 1.80
    milgrain_enabled: bool = False
    milgrain_bead_radius_mm: float = 0.36
    filigree_enabled: bool = False
    filigree_wire_diameter_mm: float = 0.72
    engraving_text: str = ""
    engraving_depth_mm: float = 0.28
    chain_link_count: int = 12
    chain_style: str = "cable"
    chain_wire_diameter_mm: float = 1.20
    chain_link_length_mm: float = 6.20
    bracelet_inner_width_mm: float = 58.0
    bracelet_inner_height_mm: float = 48.0
    hoop_diameter_mm: float = 22.0
    pendant_width_mm: float = 14.0
    pendant_height_mm: float = 18.0
    provenance_map: dict[str, ProvenancedValue] = Field(default_factory=dict)
    components: list[ComponentSpec] = Field(default_factory=list)
    reconstruction_notes: list[str] = Field(default_factory=list)
    known_limitations: list[str] = Field(default_factory=list)


class RepairRecord(BaseModel):
    defect_type: str
    severity: str
    component_id: str
    location_xyz_mm: list[float]
    original_status: str
    repair_method: str
    changes_made: str
    volume_before_mm3: float
    volume_after_mm3: float
    revalidation_passed: bool


class CheckItem(BaseModel):
    check_id: str
    name: str
    passed: bool
    severity: str  # CRITICAL | MAJOR | MINOR | INFO
    measured_value: Any
    threshold: str
    status_flag: str = "VERIFIED"  # VERIFIED | APPROXIMATE | REQUIRES ENGINEERING REVIEW
    detail: str = ""


class ValidationReport(BaseModel):
    timestamp_utc: str = Field(default_factory=utc_now_iso)
    overall_geometry_valid: bool
    watertight_all_components: bool
    manifold_all_components: bool
    total_vertices: int
    total_faces: int
    component_count: int
    min_wall_thickness_mm: float
    p10_wall_thickness_mm: float
    median_wall_thickness_mm: float
    min_prong_diameter_mm: float | None = None
    unintended_interpenetration_mm3: float = 0.0
    checks: list[CheckItem] = Field(default_factory=list)
    repairs_applied: list[RepairRecord] = Field(default_factory=list)


class ManufacturingReport(BaseModel):
    profile_id: str
    profile_name: str
    process_type: str
    machine_and_material: str
    source_citation: str
    profile_verified: bool
    overall_compliant: bool
    requires_human_review: bool = True
    recommended_orientation_deg: list[float] = Field(default_factory=lambda: [35.0, 0.0, 0.0])
    recommended_sprue_locations_mm: list[list[float]] = Field(default_factory=list)
    shrinkage_allowance_pct: float = 1.6
    checks: list[CheckItem] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class HumanEngineeringSignoff(BaseModel):
    approved: bool = False
    reviewer_name: str = ""
    reviewer_qualification: str = ""
    reviewed_at_utc: str = ""
    review_notes: str = ""


class VersionSnapshot(BaseModel):
    version: int
    created_at_utc: str = Field(default_factory=utc_now_iso)
    change_summary: str
    spec: JewelrySpec
    cad_engine_version: str = "OpenCascade-8.0.1 + Manifold3D-3.5.5"
    material_db_version: str = "2026.11-v1"
    release_gate: ReleaseGateLevel = ReleaseGateLevel.LEVEL_1_VISUAL
    validation_report: ValidationReport | None = None
    manufacturing_report: ManufacturingReport | None = None
    physics_summary: dict[str, Any] = Field(default_factory=dict)
    critic_summary: dict[str, Any] = Field(default_factory=dict)
    export_hashes_sha256: dict[str, str] = Field(default_factory=dict)
    human_signoff: HumanEngineeringSignoff = Field(default_factory=HumanEngineeringSignoff)


class ProjectRecord(BaseModel):
    project_id: str
    name: str
    created_at_utc: str = Field(default_factory=utc_now_iso)
    updated_at_utc: str = Field(default_factory=utc_now_iso)
    private_project: bool = True
    retention_days: int = 90
    reference_images: list[dict[str, Any]] = Field(default_factory=list)
    current_version: int = 1
    versions: list[VersionSnapshot] = Field(default_factory=list)
