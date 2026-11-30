"""Core Pydantic data models, provenance enums, and 5-level Release Gates."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class ProvenanceTag(str, Enum):
    OBSERVED = "OBSERVED"
    MEASURED = "MEASURED"
    USER_SUPPLIED = "USER-SUPPLIED"
    INFERRED = "INFERRED"
    UNKNOWN = "UNKNOWN"


class EpistemicStatus(str, Enum):
    EXACT = "EXACT"
    APPROXIMATE = "APPROXIMATE"
    INCOMPLETE = "INCOMPLETE"
    REQUIRES_ENGINEERING_REVIEW = "REQUIRES ENGINEERING REVIEW"


class ReleaseGateLevel(int, Enum):
    LEVEL_0_FAILED = 0
    LEVEL_1_VISUAL = 1
    LEVEL_2_EDITABLE = 2
    LEVEL_3_GEOMETRICALLY_VALID = 3
    LEVEL_4_PROCESS_ASSESSED = 4
    LEVEL_5_ENGINEERING_REVIEWED = 5


class JewelryCategory(str, Enum):
    # Rings
    RING_PLAIN_BAND = "ring_plain_band"
    RING_SOLITAIRE = "ring_solitaire"
    RING_MULTI_STONE = "ring_multi_stone"
    RING_ENGRAVED = "ring_engraved"
    RING_FILIGREE = "ring_filigree"
    RING_MARQUISE_FILIGREE = "ring_marquise_filigree"
    RING_PAVE = "ring_pave"
    RING_ETERNITY = "ring_eternity"
    RING_SIGNET = "ring_signet"
    # Earrings
    EARRING_HOOP = "earring_hoop"
    EARRING_STUD = "earring_stud"
    EARRING_DROP = "earring_drop"
    # Necklaces & Chains
    PENDANT_GOLD = "pendant_gold"
    PENDANT_GEMSTONE = "pendant_gemstone"
    CHAIN_CABLE = "chain_cable"
    CHAIN_BOX = "chain_box"
    # Bracelets
    BRACELET_BANGLE = "bracelet_bangle"
    BRACELET_TENNIS = "bracelet_tennis"
    # Other
    CUFFLINK = "cufflink"
    BROOCH = "brooch"


class RingProfile(str, Enum):
    COMFORT_FIT = "comfort_fit"
    FLAT = "flat"
    ROUNDED = "rounded"
    KNIFE_EDGE = "knife_edge"
    D_SHAPE = "d_shape"
    CATHEDRAL = "cathedral"
    SPLIT_SHANK = "split_shank"
    TAPERED = "tapered"


class GemstoneCut(str, Enum):
    ROUND_BRILLIANT = "round_brilliant"
    PRINCESS = "princess"
    EMERALD = "emerald"
    OVAL = "oval"
    CUSHION = "cushion"
    PEAR = "pear"
    BAGUETTE = "baguette"


class ParameterRecord(BaseModel):
    name: str
    value: Any
    unit: str = ""
    provenance: ProvenanceTag = ProvenanceTag.USER_SUPPLIED
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    note: str = ""


class ComponentSpec(BaseModel):
    component_id: str
    component_type: str  # shank, head, prong, bezel, gallery, gemstone, link, clasp, bail, relief
    parent_id: Optional[str] = None
    material_id: str
    material_kind: str  # "metal" | "gemstone"
    dimensions_mm: Dict[str, float] = Field(default_factory=dict)
    volume_mm3: float = 0.0
    surface_area_mm2: float = 0.0
    bounds_mm: List[List[float]] = Field(default_factory=list)
    provenance: ProvenanceTag = ProvenanceTag.USER_SUPPLIED
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    assumptions: List[str] = Field(default_factory=list)
    validation_status: str = "PENDING"


class JewelryDesignSpec(BaseModel):
    category: JewelryCategory = JewelryCategory.RING_SOLITAIRE
    metal_id: str = "gold_18k_yellow"
    secondary_metal_id: Optional[str] = None
    metal_finish: str = "polished"  # polished | brushed | blackened
    gemstone_id: str = "diamond"
    gemstone_cut: GemstoneCut = GemstoneCut.ROUND_BRILLIANT
    # Ring sizing
    ring_size_system: str = "US"  # US | UK | EU | JP | DIAMETER_MM | CIRCUMFERENCE_MM
    ring_size_value: str = "7"
    # Parametric geometry controls (mm)
    band_width_mm: float = Field(default=2.4, ge=0.8, le=16.0)
    band_thickness_mm: float = Field(default=1.8, ge=0.6, le=6.0)
    ring_profile: RingProfile = RingProfile.COMFORT_FIT
    cathedral_shoulder: bool = True
    split_shank: bool = False
    taper_ratio: float = Field(default=0.85, ge=0.4, le=1.2)
    # Stone & setting controls (mm)
    stone_diameter_mm: float = Field(default=6.5, ge=1.0, le=20.0)
    stone_aspect_ratio: float = Field(default=1.35, ge=1.0, le=2.2)
    prong_count: int = Field(default=6, ge=0, le=12)
    prong_diameter_mm: float = Field(default=0.95, ge=0.4, le=3.0)
    bezel_wall_mm: float = Field(default=0.75, ge=0.3, le=2.5)
    gallery_height_mm: float = Field(default=4.2, ge=1.5, le=12.0)
    side_stone_diameter_mm: float = Field(default=3.0, ge=1.0, le=8.0)
    pave_stone_diameter_mm: float = Field(default=1.5, ge=0.8, le=3.0)
    pave_count_per_side: int = Field(default=5, ge=0, le=14)
    # Micro-detail controls
    enable_milgrain: bool = False
    milgrain_bead_mm: float = Field(default=0.45, ge=0.25, le=1.0)
    enable_engraving: bool = False
    engraving_depth_mm: float = Field(default=0.35, ge=0.15, le=1.0)
    engraving_motif: str = "greek_key"  # greek_key | fluted | botanical_wave
    # Non-ring item dimensions (mm)
    hoop_outer_diameter_mm: float = Field(default=22.0, ge=8.0, le=80.0)
    hoop_tube_diameter_mm: float = Field(default=2.4, ge=0.8, le=8.0)
    pendant_diameter_mm: float = Field(default=18.0, ge=6.0, le=60.0)
    pendant_thickness_mm: float = Field(default=2.2, ge=0.7, le=8.0)
    chain_link_count: int = Field(default=12, ge=3, le=60)
    chain_link_length_mm: float = Field(default=6.5, ge=2.5, le=20.0)
    chain_wire_diameter_mm: float = Field(default=1.1, ge=0.4, le=4.0)
    bracelet_inner_width_mm: float = Field(default=58.0, ge=40.0, le=80.0)
    bracelet_inner_height_mm: float = Field(default=48.0, ge=32.0, le=70.0)
    bracelet_thickness_mm: float = Field(default=2.6, ge=0.8, le=8.0)
    # Optional 2D logo/emblem contours (normalized mm polygons) for raised 3D relief pendants
    custom_relief_contours: List[List[List[float]]] = Field(default_factory=list)
    # Provenance tracking
    parameter_provenance: Dict[str, ParameterRecord] = Field(default_factory=dict)
    assumptions: List[str] = Field(default_factory=list)


class DefectSeverity(str, Enum):
    CRITICAL = "CRITICAL"
    MAJOR = "MAJOR"
    MINOR = "MINOR"
    INFO = "INFO"


class GeometryDefect(BaseModel):
    defect_id: str
    severity: DefectSeverity
    category: str
    location: str
    description: str
    measured_value: Optional[float] = None
    threshold_value: Optional[float] = None


class RepairRecord(BaseModel):
    defect_id: str
    location: str
    original_status: str
    repair_method: str
    changes_made: str
    validation_after: str
    preserved_micro_details: bool = True


class ValidationReport(BaseModel):
    source_file: Optional[str] = None
    is_watertight: bool
    is_manifold: bool
    is_winding_consistent: bool
    open_boundary_edges: int
    non_manifold_edges: int
    degenerate_faces: int
    duplicate_faces: int
    euler_number: int
    body_count: int
    expected_body_count: int
    signed_volume_mm3: float
    surface_area_mm2: float
    extents_mm: List[float]
    min_wall_thickness_mm: Optional[float] = None
    p5_wall_thickness_mm: Optional[float] = None
    median_wall_thickness_mm: Optional[float] = None
    max_wall_thickness_mm: Optional[float] = None
    clearance_min_mm: Optional[float] = None
    defects: List[GeometryDefect] = Field(default_factory=list)
    repairs: List[RepairRecord] = Field(default_factory=list)
    passed_geometry_gate: bool = False
    notes: List[str] = Field(default_factory=list)


class ManufacturingCheckItem(BaseModel):
    rule_id: str
    name: str
    status: str  # PASS | WARN | FAIL | REQUIRES ENGINEERING REVIEW
    measured_value: Optional[float] = None
    limit_value: Optional[float] = None
    unit: str = "mm"
    citation: str = ""
    detail: str = ""


class ManufacturingAssessment(BaseModel):
    profile_id: str
    profile_name: str
    source_citation: str
    process_type: str
    passed_automated_checks: bool
    requires_engineering_review: bool = True
    release_gate_level: ReleaseGateLevel
    checks: List[ManufacturingCheckItem] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)


class EngineeringReviewSignOff(BaseModel):
    reviewer_name: str
    reviewer_role: str
    approved: bool
    notes: str
    reviewed_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
