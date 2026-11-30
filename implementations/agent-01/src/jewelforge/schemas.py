"""Core data models, epistemic provenance tags, and 5-level industrial release gates."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field


class EpistemicTag(str, Enum):
    OBSERVED = "OBSERVED"
    MEASURED = "MEASURED"
    USER_SUPPLIED = "USER-SUPPLIED"
    INFERRED = "INFERRED"
    UNKNOWN = "UNKNOWN"


class ReleaseGateLevel(str, Enum):
    LEVEL_0_UNVALIDATED = "LEVEL_0_UNVALIDATED"
    LEVEL_1_VISUAL_RECONSTRUCTION = "LEVEL_1_VISUAL_RECONSTRUCTION"
    LEVEL_2_EDITABLE_DIGITAL_MODEL = "LEVEL_2_EDITABLE_DIGITAL_MODEL"
    LEVEL_3_GEOMETRICALLY_VALID = "LEVEL_3_GEOMETRICALLY_VALID"
    LEVEL_4_PROCESS_ASSESSED = "LEVEL_4_PROCESS_ASSESSED"
    LEVEL_5_ENGINEERING_REVIEWED = "LEVEL_5_ENGINEERING_REVIEWED"


class JewelryCategory(str, Enum):
    RING = "ring"
    EARRING = "earring"
    NECKLACE = "necklace"
    BRACELET = "bracelet"
    OTHER = "other"


class JewelryArchetype(str, Enum):
    # Rings
    PLAIN_BAND = "plain_band"
    SOLITAIRE_RING = "solitaire_ring"
    MULTI_STONE_RING = "multi_stone_ring"
    ENGRAVED_RING = "engraved_ring"
    FILIGREE_RING = "filigree_ring"
    PAVE_RING = "pave_ring"
    ETERNITY_BAND = "eternity_band"
    SIGNET_RING = "signet_ring"
    MIXED_METAL_RING = "mixed_metal_ring"
    COCKTAIL_RING = "cocktail_ring"
    MARQUISE_FILIGREE_RING = "marquise_filigree_ring"
    # Earrings
    HOOP_EARRING = "hoop_earring"
    STUD_EARRING = "stud_earring"
    DROP_EARRING = "drop_earring"
    # Necklaces & Chains
    GOLD_PENDANT = "gold_pendant"
    GEMSTONE_PENDANT = "gemstone_pendant"
    LINK_CHAIN = "link_chain"
    # Bracelets
    CLASP_BRACELET = "clasp_bracelet"
    TENNIS_BRACELET = "tennis_bracelet"
    BANGLE = "bangle"
    # Other / Multi-component / Detail
    COMPLEX_ASSEMBLY = "complex_assembly"
    DECORATIVE_DETAIL = "decorative_detail"
    CUFFLINK = "cufflink"


class RingProfile(str, Enum):
    FLAT = "flat"
    ROUNDED = "rounded"
    COMFORT_FIT = "comfort_fit"
    KNIFE_EDGE = "knife_edge"
    CATHEDRAL = "cathedral"
    SPLIT_SHANK = "split_shank"
    TAPERED = "tapered"
    WIDE_BAND = "wide_band"
    CUSTOM = "custom"


class GemstoneCut(str, Enum):
    ROUND_BRILLIANT = "round_brilliant"
    PRINCESS = "princess"
    EMERALD = "emerald"
    OVAL = "oval"
    PEAR = "pear"
    MARQUISE = "marquise"
    CUSHION = "cushion"
    RADIANT = "radiant"
    ASSCHER = "asscher"
    HEART = "heart"
    BAGUETTE = "baguette"
    CABOCHON = "cabochon"


class SurfaceFinish(str, Enum):
    POLISHED = "polished"
    BRUSHED = "brushed"
    SATIN = "satin"
    MATTE = "matte"
    BLACKENED = "blackened"
    RHODIUM_PLATED = "rhodium_plated"


class ComponentSpec(BaseModel):
    component_id: str
    name: str
    component_type: str  # shank, head, gallery, prong, bezel, gemstone, engraving, filigree, milgrain, bail, link, clasp, post, hoop, cuff_bar
    material_id: str
    finish: SurfaceFinish = SurfaceFinish.POLISHED
    parent_id: Optional[str] = None
    dimensions_mm: Dict[str, float] = Field(default_factory=dict)
    parameters: Dict[str, Any] = Field(default_factory=dict)
    source_image_region: Optional[Dict[str, float]] = None
    epistemic_tag: EpistemicTag = EpistemicTag.USER_SUPPLIED
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    assumptions: List[str] = Field(default_factory=list)
    validation_status: str = "PENDING"


class RingParams(BaseModel):
    size_standard: Literal["US", "UK", "EU", "DIAMETER_MM", "CIRCUMFERENCE_MM"] = "US"
    size_value: str = "7"
    inner_diameter_mm: float = 17.32
    band_width_mm: float = 2.6
    band_thickness_mm: float = 1.85
    profile: RingProfile = RingProfile.COMFORT_FIT
    taper_ratio: float = 0.78  # width at top shoulder vs bottom shank for tapered/cathedral
    cathedral_lift_mm: float = 2.2
    split_gap_mm: float = 1.6
    # Center stone / setting
    has_center_stone: bool = True
    stone_material_id: str = "diamond"
    stone_cut: GemstoneCut = GemstoneCut.ROUND_BRILLIANT
    stone_diameter_mm: float = 6.5  # ~1.0 ct round brilliant
    stone_length_ratio: float = 1.0
    setting_type: Literal["prong", "bezel", "halo", "channel", "none"] = "prong"
    prong_count: int = 6
    prong_diameter_mm: float = 0.95
    gallery_height_mm: float = 4.8
    # Side stones / pave / eternity
    side_stone_count: int = 0
    side_stone_diameter_mm: float = 1.8
    side_stone_material_id: str = "diamond"
    # Micro-details (actual 3D geometry!)
    engraving_text: Optional[str] = None
    engraving_depth_mm: float = 0.35
    engraving_location: Literal["inner", "outer", "signet_face"] = "outer"
    has_milgrain: bool = False
    milgrain_bead_mm: float = 0.35
    has_filigree: bool = False
    filigree_wire_mm: float = 0.55
    # Mixed metal
    secondary_metal_id: Optional[str] = None
    # Signet specific
    signet_face_width_mm: float = 11.0
    signet_face_length_mm: float = 13.0
    # Marquise / Navette dome filigree cocktail ring specific
    navette_length_mm: float = 31.6
    navette_width_mm: float = 16.6
    navette_dome_height_mm: float = 4.0


class EarringParams(BaseModel):
    style: Literal["hoop", "stud", "drop"] = "hoop"
    outer_diameter_mm: float = 22.0
    tube_diameter_mm: float = 2.4
    post_diameter_mm: float = 0.85
    post_length_mm: float = 10.5
    stone_material_id: str = "diamond"
    stone_diameter_mm: float = 5.0
    stone_cut: GemstoneCut = GemstoneCut.ROUND_BRILLIANT
    prong_count: int = 4
    drop_length_mm: float = 18.0


class NecklaceParams(BaseModel):
    style: Literal["gold_pendant", "gemstone_pendant", "link_chain"] = "gemstone_pendant"
    pendant_width_mm: float = 14.0
    pendant_height_mm: float = 19.0
    pendant_thickness_mm: float = 2.4
    bail_inner_diameter_mm: float = 3.8
    stone_material_id: str = "sapphire"
    stone_cut: GemstoneCut = GemstoneCut.OVAL
    stone_diameter_mm: float = 7.0
    chain_style: Literal["cable", "box", "figaro", "rope"] = "cable"
    link_count: int = 12
    link_length_mm: float = 5.5
    link_width_mm: float = 3.2
    wire_diameter_mm: float = 0.85


class BraceletParams(BaseModel):
    style: Literal["clasp_bracelet", "tennis_bracelet", "bangle"] = "clasp_bracelet"
    inner_diameter_x_mm: float = 60.0
    inner_diameter_y_mm: float = 50.0
    band_width_mm: float = 4.2
    band_thickness_mm: float = 2.2
    link_count: int = 14
    include_clasp: bool = True
    include_hinge: bool = True
    stone_material_id: str = "diamond"
    stone_diameter_mm: float = 3.0


class OtherParams(BaseModel):
    style: Literal["complex_assembly", "decorative_detail", "cufflink"] = "complex_assembly"
    width_mm: float = 16.0
    height_mm: float = 16.0
    thickness_mm: float = 2.4
    stone_material_id: str = "emerald"
    stone_diameter_mm: float = 5.5
    secondary_metal_id: str = "pt_950_ru"


class JewelrySpec(BaseModel):
    spec_id: str
    name: str
    category: JewelryCategory
    archetype: JewelryArchetype
    primary_metal_id: str = "au_18k_yellow"
    primary_finish: SurfaceFinish = SurfaceFinish.POLISHED
    ring: Optional[RingParams] = None
    earring: Optional[EarringParams] = None
    necklace: Optional[NecklaceParams] = None
    bracelet: Optional[BraceletParams] = None
    other: Optional[OtherParams] = None
    components: List[ComponentSpec] = Field(default_factory=list)
    epistemic_summary: Dict[str, EpistemicTag] = Field(default_factory=dict)
    assumptions: List[str] = Field(default_factory=list)
    known_limitations: List[str] = Field(default_factory=list)
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class RepairRecord(BaseModel):
    repair_id: str
    component_id: str
    defect_type: str
    location: str
    original_status: Dict[str, Any]
    repair_method: str
    changes_made: str
    post_repair_status: Dict[str, Any]
    micro_details_preserved: bool
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class ValidationIssue(BaseModel):
    code: str
    severity: Literal["INFO", "WARNING", "ERROR", "CRITICAL"]
    component_id: str
    message: str
    measured_value: Optional[float] = None
    threshold_value: Optional[float] = None
    unit: Optional[str] = None


class GeometryValidationReport(BaseModel):
    passed: bool
    validator_engine: str = "trimesh+manifold3d+scipy-raycast"
    is_watertight: bool
    is_manifold: bool
    open_boundary_edges: int
    non_manifold_edges: int
    degenerate_triangles: int
    duplicate_faces: int
    duplicate_vertices: int
    inverted_normals_count: int
    connected_components: int
    floating_fragments: int
    interpenetration_pairs: List[Dict[str, Any]] = Field(default_factory=list)
    bounding_box_mm: Dict[str, float]
    total_vertices: int
    total_triangles: int
    total_volume_mm3: float
    total_surface_area_mm2: float
    wall_thickness_mm: Dict[str, float]  # min, p5, median, max, method
    component_reports: List[Dict[str, Any]] = Field(default_factory=list)
    issues: List[ValidationIssue] = Field(default_factory=list)


class ManufacturingCheck(BaseModel):
    rule_id: str
    name: str
    status: Literal["PASS", "WARNING", "FAIL", "REQUIRES_ENGINEERING_REVIEW", "CONFIGURABLE_UNVERIFIED"]
    measured: str
    requirement: str
    source: str
    notes: str = ""


class ManufacturingAssessment(BaseModel):
    profile_id: str
    profile_name: str
    profile_version: str
    source_citation: str
    overall_status: Literal["PASS_PRELIMINARY", "WARNINGS", "FAIL", "REQUIRES_ENGINEERING_REVIEW"]
    release_gate: ReleaseGateLevel
    human_review_required: bool = True
    checks: List[ManufacturingCheck]
    limitations: List[str]


class PhysicsReport(BaseModel):
    mass_analysis: Dict[str, Any]
    mechanical_fea: Dict[str, Any]
    thermal_casting: Dict[str, Any]
    optical_physics: Dict[str, Any]
    assembly_clearance: Dict[str, Any]
    assumptions_and_units: List[str]


class CriticIteration(BaseModel):
    iteration: int
    geometry_passed: bool
    visual_metrics: Dict[str, Any]
    defects_found: List[str]
    severity_summary: Dict[str, int]
    repairs_applied: List[RepairRecord]
    render_paths: List[str] = Field(default_factory=list)


class ExportVerification(BaseModel):
    format: str
    file_path: str
    file_size_bytes: int
    sha256: str
    independent_reader: str
    reload_verified: bool
    reload_details: Dict[str, Any]
    notes: str = ""
