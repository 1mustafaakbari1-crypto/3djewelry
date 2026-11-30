"""Full parametric jewelry assembly generators covering all 5 categories & 18 benchmark archetypes."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import manifold3d as m3d
import numpy as np
import trimesh

from ..materials import is_gemstone
from ..schemas import (
    BraceletParams,
    ComponentSpec,
    EarringParams,
    EpistemicTag,
    GemstoneCut,
    JewelryArchetype,
    JewelryCategory,
    JewelrySpec,
    NecklaceParams,
    OtherParams,
    RingParams,
    RingProfile,
    SurfaceFinish,
)
from .primitives import (
    build_bezel_head,
    build_engraving_cutter_planar,
    build_engraving_cutter_ring,
    build_filigree_band,
    build_gemstone,
    build_lobster_clasp,
    build_lofted_closed_tube,
    build_marquise_filigree_dome_parts,
    build_milgrain_ring,
    build_pendant_bail,
    build_prong_head,
    build_ring_shank,
    build_stadium_link,
    build_swept_wire,
    manifold_to_trimesh,
    union_all,
)


@dataclass
class ComponentGeometry:
    component_id: str
    name: str
    component_type: str
    material_id: str
    finish: SurfaceFinish
    parent_id: Optional[str]
    mesh: trimesh.Trimesh
    manifold: Optional[m3d.Manifold] = None
    parameters: Dict = field(default_factory=dict)
    epistemic_tag: EpistemicTag = EpistemicTag.USER_SUPPLIED
    confidence: float = 1.0

    @property
    def is_gem(self) -> bool:
        return is_gemstone(self.material_id)


@dataclass
class Assembly:
    spec: JewelrySpec
    components: List[ComponentGeometry]

    def metal_components(self) -> List[ComponentGeometry]:
        return [c for c in self.components if not c.is_gem]

    def gem_components(self) -> List[ComponentGeometry]:
        return [c for c in self.components if c.is_gem]

    def combined_trimesh(self, include_gems: bool = True) -> trimesh.Trimesh:
        meshes = [c.mesh for c in self.components if include_gems or not c.is_gem]
        if not meshes:
            return trimesh.Trimesh()
        return trimesh.util.concatenate(meshes)

    def sync_spec_components(self) -> None:
        comp_specs: List[ComponentSpec] = []
        for c in self.components:
            ext = c.mesh.extents if len(c.mesh.vertices) else np.zeros(3)
            comp_specs.append(
                ComponentSpec(
                    component_id=c.component_id,
                    name=c.name,
                    component_type=c.component_type,
                    material_id=c.material_id,
                    finish=c.finish,
                    parent_id=c.parent_id,
                    dimensions_mm={
                        "x": round(float(ext[0]), 3),
                        "y": round(float(ext[1]), 3),
                        "z": round(float(ext[2]), 3),
                    },
                    parameters=c.parameters,
                    epistemic_tag=c.epistemic_tag,
                    confidence=c.confidence,
                    validation_status="GENERATED",
                )
            )
        self.spec.components = comp_specs


def _add_comp(
    comps: List[ComponentGeometry],
    cid: str,
    name: str,
    ctype: str,
    material_id: str,
    finish: SurfaceFinish,
    parent_id: Optional[str],
    solid: m3d.Manifold,
    params: Optional[Dict] = None,
    tag: EpistemicTag = EpistemicTag.USER_SUPPLIED,
    confidence: float = 1.0,
) -> None:
    if solid.is_empty():
        return
    tm = manifold_to_trimesh(solid)
    comps.append(
        ComponentGeometry(
            component_id=cid,
            name=name,
            component_type=ctype,
            material_id=material_id,
            finish=finish,
            parent_id=parent_id,
            mesh=tm,
            manifold=solid,
            parameters=params or {},
            epistemic_tag=tag,
            confidence=confidence,
        )
    )


def _place_on_ring_crown(solid: m3d.Manifold, y_base: float, theta_rad: float = math.pi / 2.0) -> m3d.Manifold:
    """Transform a Z-up setting/stone solid onto the ring rail at angle theta_rad (default +Y crown)."""
    # Rotate local +Z -> +Y (rotate -90 deg around X), then translate to (0, y_base, 0), then rotate around Z
    s = solid.rotate((-90.0, 0.0, 0.0)).translate((0.0, y_base, 0.0))
    if abs(theta_rad - math.pi / 2.0) > 1e-6:
        deg = math.degrees(theta_rad - math.pi / 2.0)
        s = s.rotate((0.0, 0.0, deg))
    return s


# ---------------------------------------------------------------------------
# Default Parametric Presets for All 18 Benchmark Archetypes
# ---------------------------------------------------------------------------

def create_default_spec(archetype: JewelryArchetype, spec_id: Optional[str] = None) -> JewelrySpec:
    sid = spec_id or f"jf_{archetype.value}"

    if archetype == JewelryArchetype.PLAIN_BAND:
        return JewelrySpec(
            spec_id=sid,
            name="Classic Comfort-Fit Wedding Band",
            category=JewelryCategory.RING,
            archetype=archetype,
            primary_metal_id="au_18k_yellow",
            ring=RingParams(
                size_standard="US", size_value="7", inner_diameter_mm=17.32,
                band_width_mm=4.0, band_thickness_mm=1.9, profile=RingProfile.COMFORT_FIT,
                has_center_stone=False, setting_type="none",
            ),
        )

    if archetype == JewelryArchetype.SOLITAIRE_RING:
        return JewelrySpec(
            spec_id=sid,
            name="Classic 6-Prong Solitaire Diamond Ring",
            category=JewelryCategory.RING,
            archetype=archetype,
            primary_metal_id="au_18k_yellow",
            ring=RingParams(
                size_standard="US", size_value="7", inner_diameter_mm=17.32,
                band_width_mm=2.4, band_thickness_mm=1.85, profile=RingProfile.CATHEDRAL,
                cathedral_lift_mm=1.8, has_center_stone=True, stone_material_id="diamond",
                stone_cut=GemstoneCut.ROUND_BRILLIANT, stone_diameter_mm=6.5,
                setting_type="prong", prong_count=6, prong_diameter_mm=0.95, gallery_height_mm=4.8,
            ),
        )

    if archetype == JewelryArchetype.MULTI_STONE_RING:
        return JewelrySpec(
            spec_id=sid,
            name="Three-Stone Trilogy Engagement Ring",
            category=JewelryCategory.RING,
            archetype=archetype,
            primary_metal_id="pt_950_ru",
            ring=RingParams(
                size_standard="US", size_value="6.5", inner_diameter_mm=16.92,
                band_width_mm=2.5, band_thickness_mm=1.85, profile=RingProfile.TAPERED,
                has_center_stone=True, stone_material_id="diamond",
                stone_cut=GemstoneCut.ROUND_BRILLIANT, stone_diameter_mm=6.4,
                setting_type="prong", prong_count=4, prong_diameter_mm=0.95, gallery_height_mm=4.6,
                side_stone_count=2, side_stone_diameter_mm=4.0, side_stone_material_id="sapphire",
            ),
        )

    if archetype == JewelryArchetype.ENGRAVED_RING:
        return JewelrySpec(
            spec_id=sid,
            name="Milgrain & Geometric Engraved Band",
            category=JewelryCategory.RING,
            archetype=archetype,
            primary_metal_id="au_18k_rose",
            ring=RingParams(
                size_standard="US", size_value="8", inner_diameter_mm=18.14,
                band_width_mm=5.2, band_thickness_mm=2.1, profile=RingProfile.FLAT,
                has_center_stone=False, setting_type="none",
                engraving_text="JEWELFORGE", engraving_depth_mm=0.40, engraving_location="outer",
                has_milgrain=True, milgrain_bead_mm=0.42,
            ),
        )

    if archetype == JewelryArchetype.FILIGREE_RING:
        return JewelrySpec(
            spec_id=sid,
            name="Openwork Scroll Filigree Sapphire Ring",
            category=JewelryCategory.RING,
            archetype=archetype,
            primary_metal_id="au_18k_yellow",
            ring=RingParams(
                size_standard="US", size_value="7", inner_diameter_mm=17.32,
                band_width_mm=5.6, band_thickness_mm=1.8, profile=RingProfile.FLAT,
                has_center_stone=True, stone_material_id="sapphire",
                stone_cut=GemstoneCut.OVAL, stone_diameter_mm=5.2, stone_length_ratio=1.3,
                setting_type="bezel", gallery_height_mm=3.6,
                has_filigree=True, filigree_wire_mm=0.58,
            ),
        )

    if archetype == JewelryArchetype.MARQUISE_FILIGREE_RING:
        return JewelrySpec(
            spec_id=sid,
            name="22K Gold Domed Marquise Openwork Filigree Ring",
            category=JewelryCategory.RING,
            archetype=archetype,
            primary_metal_id="au_22k_yellow",
            primary_finish=SurfaceFinish.POLISHED,
            ring=RingParams(
                size_standard="US", size_value="7", inner_diameter_mm=17.32,
                band_width_mm=2.7, band_thickness_mm=1.38, profile=RingProfile.COMFORT_FIT,
                has_center_stone=False, setting_type="none",
                has_filigree=True, filigree_wire_mm=0.66,
                has_milgrain=True, milgrain_bead_mm=0.60,
                navette_length_mm=31.6, navette_width_mm=16.6, navette_dome_height_mm=3.2,
            ),
        )

    if archetype == JewelryArchetype.PAVE_RING:
        return JewelrySpec(
            spec_id=sid,
            name="Micro-Pavé Shoulder Solitaire Ring",
            category=JewelryCategory.RING,
            archetype=archetype,
            primary_metal_id="au_18k_white_pd",
            primary_finish=SurfaceFinish.RHODIUM_PLATED,
            ring=RingParams(
                size_standard="US", size_value="6.5", inner_diameter_mm=16.92,
                band_width_mm=2.4, band_thickness_mm=1.9, profile=RingProfile.ROUNDED,
                has_center_stone=True, stone_material_id="diamond",
                stone_cut=GemstoneCut.ROUND_BRILLIANT, stone_diameter_mm=6.2,
                setting_type="prong", prong_count=4, prong_diameter_mm=0.90, gallery_height_mm=4.6,
                side_stone_count=10, side_stone_diameter_mm=1.6, side_stone_material_id="diamond",
            ),
        )

    if archetype == JewelryArchetype.ETERNITY_BAND:
        return JewelrySpec(
            spec_id=sid,
            name="Full Shared-Prong Diamond Eternity Band",
            category=JewelryCategory.RING,
            archetype=archetype,
            primary_metal_id="pt_950_ru",
            ring=RingParams(
                size_standard="US", size_value="7", inner_diameter_mm=17.32,
                band_width_mm=3.1, band_thickness_mm=2.0, profile=RingProfile.FLAT,
                has_center_stone=False, setting_type="prong",
                side_stone_count=20, side_stone_diameter_mm=2.4, side_stone_material_id="diamond",
            ),
        )

    if archetype == JewelryArchetype.SIGNET_RING:
        return JewelrySpec(
            spec_id=sid,
            name="Beveled Cushion Monogram Signet Ring",
            category=JewelryCategory.RING,
            archetype=archetype,
            primary_metal_id="au_18k_yellow",
            ring=RingParams(
                size_standard="US", size_value="10", inner_diameter_mm=19.76,
                band_width_mm=5.0, band_thickness_mm=2.1, profile=RingProfile.COMFORT_FIT,
                has_center_stone=False, setting_type="none",
                engraving_text="JF", engraving_depth_mm=0.45, engraving_location="signet_face",
                signet_face_width_mm=11.5, signet_face_length_mm=13.5,
            ),
        )

    if archetype == JewelryArchetype.MIXED_METAL_RING:
        return JewelrySpec(
            spec_id=sid,
            name="Two-Tone 18K Yellow Gold & Platinum 950 Solitaire",
            category=JewelryCategory.RING,
            archetype=archetype,
            primary_metal_id="au_18k_yellow",
            ring=RingParams(
                size_standard="US", size_value="7", inner_diameter_mm=17.32,
                band_width_mm=2.8, band_thickness_mm=1.9, profile=RingProfile.SPLIT_SHANK,
                split_gap_mm=1.7, has_center_stone=True, stone_material_id="ruby",
                stone_cut=GemstoneCut.CUSHION, stone_diameter_mm=6.4,
                setting_type="prong", prong_count=4, prong_diameter_mm=0.95, gallery_height_mm=4.7,
                secondary_metal_id="pt_950_ru",
            ),
        )

    if archetype == JewelryArchetype.COCKTAIL_RING:
        return JewelrySpec(
            spec_id=sid,
            name="Halo Emerald-Cut Cocktail Ring",
            category=JewelryCategory.RING,
            archetype=archetype,
            primary_metal_id="au_18k_yellow",
            ring=RingParams(
                size_standard="US", size_value="7", inner_diameter_mm=17.32,
                band_width_mm=2.8, band_thickness_mm=1.9, profile=RingProfile.SPLIT_SHANK,
                has_center_stone=True, stone_material_id="emerald",
                stone_cut=GemstoneCut.EMERALD, stone_diameter_mm=7.0, stone_length_ratio=1.35,
                setting_type="halo", prong_count=4, prong_diameter_mm=0.95, gallery_height_mm=5.0,
                side_stone_count=14, side_stone_diameter_mm=1.5, side_stone_material_id="diamond",
            ),
        )

    if archetype == JewelryArchetype.GOLD_PENDANT:
        return JewelrySpec(
            spec_id=sid,
            name="Sculpted 18K Gold Relief Medallion Pendant",
            category=JewelryCategory.NECKLACE,
            archetype=archetype,
            primary_metal_id="au_18k_yellow",
            necklace=NecklaceParams(
                style="gold_pendant", pendant_width_mm=16.0, pendant_height_mm=20.0,
                pendant_thickness_mm=2.2, bail_inner_diameter_mm=4.0,
            ),
        )

    if archetype == JewelryArchetype.GEMSTONE_PENDANT:
        return JewelrySpec(
            spec_id=sid,
            name="4-Prong Blue Sapphire Teardrop Pendant",
            category=JewelryCategory.NECKLACE,
            archetype=archetype,
            primary_metal_id="au_18k_white_pd",
            primary_finish=SurfaceFinish.RHODIUM_PLATED,
            necklace=NecklaceParams(
                style="gemstone_pendant", pendant_width_mm=11.0, pendant_height_mm=15.0,
                pendant_thickness_mm=2.2, bail_inner_diameter_mm=3.8,
                stone_material_id="sapphire", stone_cut=GemstoneCut.OVAL, stone_diameter_mm=7.2,
            ),
        )

    if archetype == JewelryArchetype.LINK_CHAIN:
        return JewelrySpec(
            spec_id=sid,
            name="Interlocking 18K Cable Link Chain Segment",
            category=JewelryCategory.NECKLACE,
            archetype=archetype,
            primary_metal_id="au_18k_yellow",
            necklace=NecklaceParams(
                style="link_chain", chain_style="cable", link_count=12,
                link_length_mm=6.2, link_width_mm=3.8, wire_diameter_mm=0.95,
            ),
        )

    if archetype == JewelryArchetype.CLASP_BRACELET:
        return JewelrySpec(
            spec_id=sid,
            name="Hinged Oval Link Bracelet with Lobster Clasp",
            category=JewelryCategory.BRACELET,
            archetype=archetype,
            primary_metal_id="au_14k_yellow",
            bracelet=BraceletParams(
                style="clasp_bracelet", inner_diameter_x_mm=58.0, inner_diameter_y_mm=48.0,
                band_width_mm=4.2, band_thickness_mm=2.2, link_count=12,
                include_clasp=True, include_hinge=True,
            ),
        )

    if archetype == JewelryArchetype.TENNIS_BRACELET:
        return JewelrySpec(
            spec_id=sid,
            name="Articulated Diamond Tennis Bracelet Segment",
            category=JewelryCategory.BRACELET,
            archetype=archetype,
            primary_metal_id="pt_950_ru",
            bracelet=BraceletParams(
                style="tennis_bracelet", link_count=10, stone_material_id="diamond", stone_diameter_mm=3.2,
            ),
        )

    if archetype == JewelryArchetype.BANGLE:
        return JewelrySpec(
            spec_id=sid,
            name="Hinged Comfort-Fit Oval Gold Bangle",
            category=JewelryCategory.BRACELET,
            archetype=archetype,
            primary_metal_id="au_18k_rose",
            bracelet=BraceletParams(
                style="bangle", inner_diameter_x_mm=60.0, inner_diameter_y_mm=50.0,
                band_width_mm=5.0, band_thickness_mm=2.4, include_hinge=True, include_clasp=True,
            ),
        )

    if archetype == JewelryArchetype.HOOP_EARRING:
        return JewelrySpec(
            spec_id=sid,
            name="18K Gold Sculpted Click-Top Hoop Earrings",
            category=JewelryCategory.EARRING,
            archetype=archetype,
            primary_metal_id="au_18k_yellow",
            earring=EarringParams(
                style="hoop", outer_diameter_mm=22.0, tube_diameter_mm=2.4,
                post_diameter_mm=0.85, post_length_mm=8.5,
            ),
        )

    if archetype == JewelryArchetype.STUD_EARRING:
        return JewelrySpec(
            spec_id=sid,
            name="4-Prong Diamond Solitaire Stud Earrings",
            category=JewelryCategory.EARRING,
            archetype=archetype,
            primary_metal_id="pt_950_ru",
            earring=EarringParams(
                style="stud", stone_material_id="diamond", stone_diameter_mm=5.2,
                prong_count=4, post_diameter_mm=0.85, post_length_mm=10.5,
            ),
        )

    if archetype == JewelryArchetype.DROP_EARRING:
        return JewelrySpec(
            spec_id=sid,
            name="Articulated Ruby Drop Earrings",
            category=JewelryCategory.EARRING,
            archetype=archetype,
            primary_metal_id="au_18k_yellow",
            earring=EarringParams(
                style="drop", stone_material_id="ruby", stone_diameter_mm=6.0,
                stone_cut=GemstoneCut.PEAR, drop_length_mm=18.0,
            ),
        )

    if archetype == JewelryArchetype.COMPLEX_ASSEMBLY:
        return JewelrySpec(
            spec_id=sid,
            name="Multi-Component Mixed-Metal Emerald & Diamond Brooch Assembly",
            category=JewelryCategory.OTHER,
            archetype=archetype,
            primary_metal_id="au_18k_yellow",
            other=OtherParams(
                style="complex_assembly", width_mm=22.0, height_mm=26.0, thickness_mm=2.4,
                stone_material_id="emerald", stone_diameter_mm=7.0, secondary_metal_id="pt_950_ru",
            ),
        )

    if archetype == JewelryArchetype.DECORATIVE_DETAIL:
        return JewelrySpec(
            spec_id=sid,
            name="Micro-Detail Filigree Rosette & Milgrain Specimen",
            category=JewelryCategory.OTHER,
            archetype=archetype,
            primary_metal_id="au_18k_rose",
            other=OtherParams(
                style="decorative_detail", width_mm=14.0, height_mm=14.0, thickness_mm=1.8,
                stone_material_id="diamond", stone_diameter_mm=3.6, secondary_metal_id="au_18k_rose",
            ),
        )

    # Cufflink fallback
    return JewelrySpec(
        spec_id=sid,
        name="Beveled Sterling Silver T-Bar Cufflink",
        category=JewelryCategory.OTHER,
        archetype=JewelryArchetype.CUFFLINK,
        primary_metal_id="ag_925_sterling",
        other=OtherParams(
            style="cufflink", width_mm=16.0, height_mm=12.0, thickness_mm=2.4,
            stone_material_id="sapphire", stone_diameter_mm=3.5, secondary_metal_id="ag_925_sterling",
        ),
    )


# ---------------------------------------------------------------------------
# Category Generators
# ---------------------------------------------------------------------------

def _generate_ring(spec: JewelrySpec) -> List[ComponentGeometry]:
    rp = spec.ring or RingParams()
    comps: List[ComponentGeometry] = []
    r_in = rp.inner_diameter_mm / 2.0
    metal = spec.primary_metal_id
    head_metal = rp.secondary_metal_id or metal
    finish = spec.primary_finish

    # --- Special Case 0: Domed Marquise / Navette Openwork Filigree Cocktail Ring ---
    if spec.archetype == JewelryArchetype.MARQUISE_FILIGREE_RING:
        shank_and_wings, openwork_dome, rosette_and_plaques = build_marquise_filigree_dome_parts(
            inner_diameter_mm=rp.inner_diameter_mm,
            band_thickness_mm=rp.band_thickness_mm,
            navette_length_mm=rp.navette_length_mm,
            navette_width_mm=rp.navette_width_mm,
            dome_height_mm=rp.navette_dome_height_mm,
        )
        _add_comp(
            comps, "marquise_shank_wings", "Slim Open-Crown Gold Band & Flared Diamond-Cut Wing Shoulders",
            "shank", metal, finish, None, shank_and_wings,
            {"inner_diameter_mm": rp.inner_diameter_mm, "band_width_mm": rp.band_width_mm},
            tag=spec.epistemic_summary.get("inner_diameter_mm", EpistemicTag.USER_SUPPLIED),
        )
        _add_comp(
            comps, "marquise_filigree_dome", "Domed Navette Openwork Lattice & Circular Ringlets",
            "filigree", metal, finish, "marquise_shank_wings", openwork_dome,
            {"navette_length_mm": rp.navette_length_mm, "navette_width_mm": rp.navette_width_mm, "dome_height_mm": rp.navette_dome_height_mm},
            tag=EpistemicTag.OBSERVED,
        )
        _add_comp(
            comps, "marquise_rosette_plaques", "Central Floral Rosette Medallion & Carved Leaf Tip Plaques",
            "ornament", metal, SurfaceFinish.POLISHED, "marquise_filigree_dome", rosette_and_plaques,
            {"petals": 8, "tip_plaques": 2},
            tag=EpistemicTag.OBSERVED,
        )
        return comps

    # --- Special Case 1: Filigree Ring ---
    if spec.archetype == JewelryArchetype.FILIGREE_RING or rp.has_filigree:
        shank = build_filigree_band(
            rp.inner_diameter_mm, rp.band_width_mm, rp.band_thickness_mm,
            wire_diameter_mm=rp.filigree_wire_mm,
        )
        _add_comp(comps, "shank_filigree", "Openwork Filigree Shank", "filigree", metal, finish, None, shank,
                  {"inner_diameter_mm": rp.inner_diameter_mm, "wire_diameter_mm": rp.filigree_wire_mm})

    # --- Special Case 2: Signet Ring ---
    elif spec.archetype == JewelryArchetype.SIGNET_RING:
        # Heavy tapered shank + smoothly integrated beveled oval/cushion signet head + real Boolean engraving
        thetas = np.linspace(0.0, 2.0 * math.pi, 96, endpoint=False)
        rings = []
        n_sec = 28
        t_ang = np.linspace(0.0, 2.0 * math.pi, n_sec, endpoint=False)
        cu = np.sign(np.cos(t_ang)) * (np.abs(np.cos(t_ang)) ** 0.85)
        cv = np.sign(np.sin(t_ang)) * (np.abs(np.sin(t_ang)) ** 0.85)
        u_norm = 0.5 * (1.0 + cu)
        for th in thetas:
            top_w = max(0.0, math.sin(th)) ** 2.4
            w_loc = rp.band_width_mm + (rp.signet_face_width_mm - rp.band_width_mm) * top_w
            t_loc = rp.band_thickness_mm + 2.6 * top_w
            rad = r_in + u_norm * t_loc
            z = (w_loc / 2.0) * cv
            rings.append(np.column_stack([rad * math.cos(th), rad * math.sin(th), z]))
        shank = build_lofted_closed_tube(rings, closed_loop=True)
        # Flush beveled signet table blended smoothly into upper shank crown (no overhang step!)
        y_face = r_in + rp.band_thickness_mm + 2.35
        table = m3d.Manifold.cylinder(
            2.4,
            radius_low=rp.signet_face_width_mm * 0.44,
            radius_high=rp.signet_face_width_mm * 0.46,
            circular_segments=36,
        ).scale((rp.signet_face_length_mm / max(rp.signet_face_width_mm, 1.0), 1.0, 1.0))
        table = table.rotate((-90.0, 0.0, 0.0)).translate((0.0, y_face - 2.0, 0.0))
        signet = shank + table
        # Flatten top signet plane cleanly at y_face + 0.35 for a crisp polished bezel table
        top_trim = m3d.Manifold.cube([30.0, 10.0, 30.0], center=True).translate((0.0, y_face + 5.35, 0.0))
        signet = signet - top_trim
        # Clean inner bore so finger hole stays exact!
        bore = m3d.Manifold.cylinder(rp.signet_face_width_mm * 3.0, r_in, r_in, circular_segments=72, center=True)
        signet = signet - bore
        # Real Boolean geometric monogram engraving on signet face
        if rp.engraving_text:
            eng = build_engraving_cutter_planar(
                rp.engraving_text,
                char_height_mm=min(5.0, rp.signet_face_width_mm * 0.44),
                stroke_radius_mm=0.34,
                depth_mm=rp.engraving_depth_mm,
            )
            eng = eng.rotate((-90.0, 0.0, 0.0)).translate((0.0, y_face + 0.35 - rp.engraving_depth_mm * 0.35, 0.0))
            signet = signet - eng
        _add_comp(comps, "signet_body", "Sculpted Signet Shank & Engraved Table", "shank", metal, finish, None, signet,
                  {"inner_diameter_mm": rp.inner_diameter_mm, "engraving_text": rp.engraving_text})
        return comps

    # --- Special Case 3: Full Eternity Band ---
    elif spec.archetype == JewelryArchetype.ETERNITY_BAND:
        stone_d = rp.side_stone_diameter_mm
        count = max(10, rp.side_stone_count)
        # Dual structural inner gallery rails
        r_rail = r_in + 0.55
        z_rail = max(0.85, (rp.band_width_mm - 0.8) / 2.0)
        thetas = np.linspace(0.0, 2.0 * math.pi, 96, endpoint=False)
        rail_parts = []
        for sgn in (-1.0, 1.0):
            pts = np.column_stack([r_rail * np.cos(thetas), r_rail * np.sin(thetas), np.full_like(thetas, sgn * z_rail)])
            rail_parts.append(build_swept_wire(pts, 0.55, radial_segments=12, closed_loop=True))
        # Shared prongs and bridges around all 360 degrees
        prong_r = max(0.36, stone_d * 0.17)
        y_girdle = r_in + rp.band_thickness_mm * 0.72
        for i in range(count):
            a_mid = 2.0 * math.pi * (i + 0.5) / count
            ca, sa = math.cos(a_mid), math.sin(a_mid)
            # Transverse gallery bridge bar
            rail_parts.append(
                build_swept_wire(
                    np.array([[r_rail * ca, r_rail * sa, -z_rail], [r_rail * ca, r_rail * sa, z_rail]]),
                    0.42, radial_segments=10, cap_spheres=True,
                )
            )
            # Shared pair of prongs on +-Z sides
            for sgn in (-1.0, 1.0):
                p_pts = np.array([
                    [r_rail * ca, r_rail * sa, sgn * z_rail],
                    [(y_girdle + 0.35) * ca, (y_girdle + 0.35) * sa, sgn * (stone_d * 0.44)],
                ])
                rail_parts.append(build_swept_wire(p_pts, prong_r, radial_segments=10, cap_spheres=True))
        frame = union_all(rail_parts)
        # Cut exact stone seats and place each discrete faceted diamond
        base_gem = build_gemstone(GemstoneCut.ROUND_BRILLIANT, stone_d)
        seat_cutters = []
        for i in range(count):
            ang = 2.0 * math.pi * i / count
            gem_placed = _place_on_ring_crown(base_gem, y_girdle, ang)
            seat_cutters.append(gem_placed)
            _add_comp(
                comps, f"eternity_gem_{i+1:02d}", f"Eternity Diamond #{i+1}", "gemstone",
                rp.side_stone_material_id, SurfaceFinish.POLISHED, "eternity_frame", gem_placed,
                {"diameter_mm": stone_d, "angle_deg": round(math.degrees(ang), 1)},
            )
        frame = frame - union_all(seat_cutters)
        # Insert frame as first component
        comps.insert(0, ComponentGeometry(
            component_id="eternity_frame", name="Shared-Prong Eternity Gallery Frame",
            component_type="gallery", material_id=metal, finish=finish, parent_id=None,
            mesh=manifold_to_trimesh(frame), manifold=frame,
            parameters={"inner_diameter_mm": rp.inner_diameter_mm, "stone_count": count},
        ))
        return comps

    # --- Standard / Solitaire / Multi-Stone / Engraved / Pavé / Mixed-Metal / Cocktail ---
    else:
        shank = build_ring_shank(
            inner_diameter_mm=rp.inner_diameter_mm,
            band_width_mm=rp.band_width_mm,
            band_thickness_mm=rp.band_thickness_mm,
            profile=rp.profile,
            taper_ratio=rp.taper_ratio,
            cathedral_lift_mm=rp.cathedral_lift_mm,
            split_gap_mm=rp.split_gap_mm,
        )

        # Optional real 3D milgrain bead borders
        if rp.has_milgrain:
            r_outer = r_in + rp.band_thickness_mm * 0.92
            z_edge = rp.band_width_mm / 2.0 - rp.milgrain_bead_mm * 0.35
            m_pos = build_milgrain_ring(r_outer, z_edge, rp.milgrain_bead_mm)
            m_neg = build_milgrain_ring(r_outer, -z_edge, rp.milgrain_bead_mm)
            shank = union_all([shank, m_pos, m_neg])

        # Optional real 3D Boolean geometric engraving
        if rp.engraving_text:
            is_outer = rp.engraving_location == "outer"
            r_eng = (r_in + rp.band_thickness_mm) if is_outer else r_in
            eng_cutter = build_engraving_cutter_ring(
                rp.engraving_text,
                radius_mm=r_eng,
                char_height_mm=min(rp.band_width_mm * 0.56, 2.8),
                stroke_radius_mm=max(0.20, rp.engraving_depth_mm * 0.55),
                depth_mm=rp.engraving_depth_mm,
                is_outer=is_outer,
            )
            shank = shank - eng_cutter

        # Mixed-metal secondary inner accent liner if mixed_metal_ring
        if spec.archetype == JewelryArchetype.MIXED_METAL_RING and rp.secondary_metal_id:
            liner = build_ring_shank(
                inner_diameter_mm=rp.inner_diameter_mm,
                band_width_mm=rp.band_width_mm * 0.62,
                band_thickness_mm=0.85,
                profile=RingProfile.FLAT,
                azimuth_segments=72,
                section_segments=18,
            )
            _add_comp(comps, "shank_accent_liner", "Secondary Metal Inner Accent Rail", "shank",
                      rp.secondary_metal_id, finish, "ring_shank", liner,
                      {"material_role": "mixed_metal_accent"})

        # Shoulder pavé stones & Boolean seats (for PAVE_RING)
        if spec.archetype == JewelryArchetype.PAVE_RING and rp.side_stone_count > 0:
            n_per_side = max(2, rp.side_stone_count // 2)
            melee_d = rp.side_stone_diameter_mm
            melee_gem = build_gemstone(GemstoneCut.ROUND_BRILLIANT, melee_d)
            r_surface = r_in + rp.band_thickness_mm
            start_deg = 24.0
            step_deg = max(8.5, math.degrees((melee_d + 0.55) / r_surface))
            cutters = []
            micro_prongs = []
            for side_idx, sign in enumerate((-1.0, 1.0)):
                for j in range(n_per_side):
                    ang = math.pi / 2.0 + sign * math.radians(start_deg + j * step_deg)
                    g_placed = _place_on_ring_crown(melee_gem, r_surface - 0.12, ang)
                    cutters.append(g_placed)
                    _add_comp(
                        comps, f"pave_gem_{side_idx}_{j+1}", f"Pavé Melee Diamond {side_idx+1}-{j+1}",
                        "gemstone", rp.side_stone_material_id, SurfaceFinish.POLISHED, "ring_shank",
                        g_placed, {"diameter_mm": melee_d},
                    )
                    # Add 2 flanking micro-beads per melee stone
                    for dz in (-melee_d * 0.45, melee_d * 0.45):
                        bead = m3d.Manifold.sphere(0.32, 10).translate((
                            (r_surface + 0.10) * math.cos(ang),
                            (r_surface + 0.10) * math.sin(ang),
                            dz,
                        ))
                        micro_prongs.append(bead)
            shank = (shank - union_all(cutters)) + union_all(micro_prongs)

        _add_comp(
            comps, "ring_shank", f"Parametric Ring Shank ({rp.profile.value})", "shank",
            metal, finish, None, shank,
            {"inner_diameter_mm": rp.inner_diameter_mm, "band_width_mm": rp.band_width_mm,
             "band_thickness_mm": rp.band_thickness_mm, "profile": rp.profile.value},
        )

    # --- Center Stone & Setting Head ---
    if rp.has_center_stone and rp.setting_type != "none":
        y_head_base = r_in + rp.band_thickness_mm * 0.65
        if rp.setting_type == "bezel":
            head_local, girdle_z = build_bezel_head(
                rp.stone_diameter_mm, wall_thickness_mm=0.85, gallery_height_mm=rp.gallery_height_mm,
                cut=rp.stone_cut, length_ratio=rp.stone_length_ratio,
            )
        else:
            head_local, girdle_z = build_prong_head(
                rp.stone_diameter_mm, prong_count=rp.prong_count,
                prong_diameter_mm=rp.prong_diameter_mm, gallery_height_mm=rp.gallery_height_mm,
            )

        # Halo ring around center stone if setting_type == halo
        if rp.setting_type == "halo":
            r_halo = rp.stone_diameter_mm * 0.5 + 1.35
            h_pts = np.array([
                [r_halo * math.cos(a), r_halo * rp.stone_length_ratio * math.sin(a), girdle_z - 0.35]
                for a in np.linspace(0, 2 * math.pi, 40, endpoint=False)
            ])
            halo_ring = build_swept_wire(h_pts, 0.72, radial_segments=12, closed_loop=True)
            head_local = head_local + halo_ring
            n_halo = max(10, rp.side_stone_count or 12)
            h_gem = build_gemstone(GemstoneCut.ROUND_BRILLIANT, rp.side_stone_diameter_mm)
            for k in range(n_halo):
                a = 2.0 * math.pi * k / n_halo
                gx = r_halo * math.cos(a)
                gy = r_halo * rp.stone_length_ratio * math.sin(a)
                placed_hg = _place_on_ring_crown(h_gem.translate((gx, gy, girdle_z + 0.15)), y_head_base)
                _add_comp(
                    comps, f"halo_gem_{k+1:02d}", f"Halo Accent Stone #{k+1}", "gemstone",
                    rp.side_stone_material_id, SurfaceFinish.POLISHED, "center_setting", placed_hg,
                    {"diameter_mm": rp.side_stone_diameter_mm},
                )

        head_placed = _place_on_ring_crown(head_local, y_head_base)
        # Ensure head does not protrude into inner finger bore
        bore = m3d.Manifold.cylinder(20.0, r_in - 0.01, r_in - 0.01, circular_segments=72, center=True)
        head_placed = head_placed - bore

        _add_comp(
            comps, "center_setting", f"{rp.setting_type.title()} Setting Head ({rp.prong_count}-Prong)",
            "setting", head_metal, finish, comps[0].component_id, head_placed,
            {"setting_type": rp.setting_type, "prong_count": rp.prong_count,
             "prong_diameter_mm": rp.prong_diameter_mm, "gallery_height_mm": rp.gallery_height_mm},
        )

        # Place Center Gemstone
        gem_local = build_gemstone(rp.stone_cut, rp.stone_diameter_mm, length_ratio=rp.stone_length_ratio)
        gem_placed = _place_on_ring_crown(gem_local.translate((0.0, 0.0, girdle_z)), y_head_base)
        _add_comp(
            comps, "center_gemstone", f"Center {rp.stone_material_id.title()} ({rp.stone_cut.value})",
            "gemstone", rp.stone_material_id, SurfaceFinish.POLISHED, "center_setting", gem_placed,
            {"cut": rp.stone_cut.value, "diameter_mm": rp.stone_diameter_mm, "length_ratio": rp.stone_length_ratio},
        )

    # --- Flanking Trilogy Side Stones (MULTI_STONE_RING) ---
    if spec.archetype == JewelryArchetype.MULTI_STONE_RING and rp.side_stone_count >= 2:
        side_d = rp.side_stone_diameter_mm
        side_head_local, s_girdle = build_prong_head(side_d, prong_count=4, prong_diameter_mm=0.78, gallery_height_mm=3.6)
        side_gem_local = build_gemstone(GemstoneCut.ROUND_BRILLIANT, side_d)
        r_surface = r_in + rp.band_thickness_mm * 0.72
        offset_rad = math.radians(28.0)
        for idx, sign in enumerate((-1.0, 1.0)):
            ang = math.pi / 2.0 + sign * offset_rad
            sh = _place_on_ring_crown(side_head_local, r_surface, ang)
            bore = m3d.Manifold.cylinder(20.0, r_in - 0.01, r_in - 0.01, circular_segments=64, center=True)
            sh = sh - bore
            _add_comp(
                comps, f"side_setting_{idx+1}", f"Side Stone Setting #{idx+1}", "setting",
                head_metal, finish, comps[0].component_id, sh, {"prong_count": 4, "stone_diameter_mm": side_d},
            )
            sg = _place_on_ring_crown(side_gem_local.translate((0.0, 0.0, s_girdle)), r_surface, ang)
            _add_comp(
                comps, f"side_gemstone_{idx+1}", f"Side {rp.side_stone_material_id.title()} #{idx+1}",
                "gemstone", rp.side_stone_material_id, SurfaceFinish.POLISHED, f"side_setting_{idx+1}", sg,
                {"diameter_mm": side_d},
            )

    return comps


def _generate_necklace(spec: JewelrySpec) -> List[ComponentGeometry]:
    np_p = spec.necklace or NecklaceParams()
    comps: List[ComponentGeometry] = []
    metal = spec.primary_metal_id
    finish = spec.primary_finish

    if spec.archetype == JewelryArchetype.LINK_CHAIN or np_p.style == "link_chain":
        # Interlocking chain links alternating 90 degrees with guaranteed clearance!
        step = np_p.link_length_mm - 2.35 * np_p.wire_diameter_mm
        step = max(np_p.wire_diameter_mm * 2.2, step)
        base_link = build_stadium_link(np_p.link_length_mm, np_p.link_width_mm, np_p.wire_diameter_mm)
        for i in range(np_p.link_count):
            lnk = base_link
            if np_p.chain_style == "figaro" and (i % 4 == 0):
                lnk = build_stadium_link(np_p.link_length_mm * 1.45, np_p.link_width_mm, np_p.wire_diameter_mm)
            if i % 2 == 1:
                lnk = lnk.rotate((90.0, 0.0, 0.0))
            lnk = lnk.translate((i * step, 0.0, 0.0))
            _add_comp(
                comps, f"chain_link_{i+1:02d}", f"Chain Link #{i+1} ({np_p.chain_style})",
                "link", metal, finish, None if i == 0 else f"chain_link_{i:02d}", lnk,
                {"link_length_mm": np_p.link_length_mm, "wire_diameter_mm": np_p.wire_diameter_mm},
            )
        return comps

    if spec.archetype == JewelryArchetype.GOLD_PENDANT or np_p.style == "gold_pendant":
        # Sculpted oval medallion with raised rim, sunburst relief, engraved monogram, and teardrop bail
        rx = np_p.pendant_width_mm / 2.0
        ry = np_p.pendant_height_mm / 2.0
        th = np_p.pendant_thickness_mm
        disc = m3d.Manifold.cylinder(th, rx, rx, circular_segments=56, center=True).scale((1.0, ry / rx, 1.0))
        # Raised outer frame rim
        rim_pts = np.array([
            [(rx - 0.65) * math.cos(a), (ry - 0.65) * math.sin(a), 0.0]
            for a in np.linspace(0, 2 * math.pi, 56, endpoint=False)
        ])
        rim = build_swept_wire(rim_pts, th * 0.68, radial_segments=14, closed_loop=True)
        # Inner decorative filigree ring + relief star rays
        inner_pts = np.array([
            [rx * 0.58 * math.cos(a), ry * 0.58 * math.sin(a), th * 0.45]
            for a in np.linspace(0, 2 * math.pi, 40, endpoint=False)
        ])
        inner_relief = build_swept_wire(inner_pts, 0.42, radial_segments=10, closed_loop=True)
        body = union_all([disc, rim, inner_relief])
        # Real geometric relief monogram on front face
        eng = build_engraving_cutter_planar("JF", char_height_mm=5.5, stroke_radius_mm=0.38, depth_mm=0.45)
        body = body - eng.translate((0.0, 0.0, th * 0.5))
        _add_comp(comps, "pendant_medallion", "Sculpted Gold Medallion Body", "pendant", metal, finish, None, body,
                  {"width_mm": np_p.pendant_width_mm, "height_mm": np_p.pendant_height_mm})
        bail = build_pendant_bail(np_p.bail_inner_diameter_mm, 1.15, 2.4).translate((0.0, ry + np_p.bail_inner_diameter_mm * 0.72, 0.0))
        _add_comp(comps, "pendant_bail", "Tapered Teardrop Bail", "bail", metal, finish, "pendant_medallion", bail,
                  {"bail_inner_diameter_mm": np_p.bail_inner_diameter_mm})
        return comps

    # Gemstone Pendant
    head, girdle_z = build_prong_head(np_p.stone_diameter_mm, prong_count=4, prong_diameter_mm=0.90, gallery_height_mm=4.4)
    # Scale setting slightly for oval stone
    ratio = 1.32 if np_p.stone_cut == GemstoneCut.OVAL else 1.0
    head = head.scale((1.0, ratio, 1.0))
    _add_comp(comps, "pendant_setting", "4-Prong Pendant Gallery Basket", "setting", metal, finish, None, head,
              {"stone_diameter_mm": np_p.stone_diameter_mm})
    bail = build_pendant_bail(np_p.bail_inner_diameter_mm, 1.1, 2.2)
    bail = bail.translate((0.0, np_p.stone_diameter_mm * 0.5 * ratio + np_p.bail_inner_diameter_mm * 0.85, 1.5))
    _add_comp(comps, "pendant_bail", "Pendant Bail Loop", "bail", metal, finish, "pendant_setting", bail,
              {"bail_inner_diameter_mm": np_p.bail_inner_diameter_mm})
    gem = build_gemstone(np_p.stone_cut, np_p.stone_diameter_mm, length_ratio=ratio).translate((0.0, 0.0, girdle_z))
    _add_comp(comps, "pendant_gemstone", f"Pendant {np_p.stone_material_id.title()}", "gemstone",
              np_p.stone_material_id, SurfaceFinish.POLISHED, "pendant_setting", gem,
              {"cut": np_p.stone_cut.value, "diameter_mm": np_p.stone_diameter_mm})
    return comps


def _generate_bracelet(spec: JewelrySpec) -> List[ComponentGeometry]:
    bp = spec.bracelet or BraceletParams()
    comps: List[ComponentGeometry] = []
    metal = spec.primary_metal_id
    finish = spec.primary_finish

    if bp.style == "tennis_bracelet":
        pitch = bp.stone_diameter_mm + 1.45
        for i in range(bp.link_count):
            x = (i - (bp.link_count - 1) / 2.0) * pitch
            # Individual articulated 4-prong tennis link box
            head, gz = build_prong_head(bp.stone_diameter_mm, prong_count=4, prong_diameter_mm=0.68, gallery_height_mm=2.8)
            bar = m3d.Manifold.cube([pitch * 0.45, 1.2, 1.1], center=True).translate((pitch * 0.48, 0.0, 0.9))
            link_solid = (head + bar) if i < bp.link_count - 1 else head
            _add_comp(comps, f"tennis_link_{i+1:02d}", f"Tennis Link Basket #{i+1}", "link", metal, finish,
                      None if i == 0 else f"tennis_link_{i:02d}", link_solid.translate((x, 0.0, 0.0)))
            gem = build_gemstone(GemstoneCut.ROUND_BRILLIANT, bp.stone_diameter_mm).translate((x, 0.0, gz))
            _add_comp(comps, f"tennis_gem_{i+1:02d}", f"Tennis Diamond #{i+1}", "gemstone",
                      bp.stone_material_id, SurfaceFinish.POLISHED, f"tennis_link_{i+1:02d}", gem)
        return comps

    # Oval Hinged Bangle or Clasp Bracelet
    rx = bp.inner_diameter_x_mm / 2.0 + bp.band_thickness_mm / 2.0
    ry = bp.inner_diameter_y_mm / 2.0 + bp.band_thickness_mm / 2.0

    # Upper & lower C-halves leaving crisp hinge and clasp zones
    for half_idx, (a0, a1) in enumerate([(0.08, math.pi - 0.14), (math.pi + 0.14, 2.0 * math.pi - 0.08)]):
        angs = np.linspace(a0, a1, 48)
        pts = np.column_stack([rx * np.cos(angs), ry * np.sin(angs), np.zeros_like(angs)])
        arc = build_swept_wire(pts, bp.band_thickness_mm / 2.0, radial_segments=16, closed_loop=False, cap_spheres=True)
        arc = arc.scale((1.0, 1.0, bp.band_width_mm / max(bp.band_thickness_mm, 1.0)))
        _add_comp(comps, f"bracelet_arm_{half_idx+1}", f"Oval Bracelet Arm #{half_idx+1}", "shank", metal, finish, None, arc)

    # Physical Hinge Knuckle at +X
    hinge_barrel = m3d.Manifold.cylinder(bp.band_width_mm * 1.15, 1.65, 1.65, circular_segments=24, center=True).translate((rx, 0.0, 0.0))
    _add_comp(comps, "bracelet_hinge", "Articulated Hinge Knuckle", "hinge", metal, finish, "bracelet_arm_1", hinge_barrel)

    # Lobster Clasp + Jump Ring at -X
    clasp = build_lobster_clasp(9.5).rotate((0.0, 0.0, 90.0)).translate((-rx - 1.2, 0.0, 0.0))
    _add_comp(comps, "bracelet_clasp", "Lobster Clasp Mechanism", "clasp", metal, finish, "bracelet_arm_2", clasp)
    return comps


def _generate_earring(spec: JewelrySpec) -> List[ComponentGeometry]:
    ep = spec.earring or EarringParams()
    comps: List[ComponentGeometry] = []
    metal = spec.primary_metal_id
    finish = spec.primary_finish

    if ep.style == "stud":
        for idx, x_off in enumerate((-7.5, 7.5)):
            head, gz = build_prong_head(ep.stone_diameter_mm, prong_count=ep.prong_count, prong_diameter_mm=0.80, gallery_height_mm=3.8)
            post = m3d.Manifold.cylinder(ep.post_length_mm, ep.post_diameter_mm / 2.0, ep.post_diameter_mm / 2.0, circular_segments=16).translate((0.0, 0.0, -ep.post_length_mm))
            stud_metal = (head + post).translate((x_off, 0.0, 0.0))
            _add_comp(comps, f"stud_setting_{idx+1}", f"Stud Earring Setting #{idx+1}", "setting", metal, finish, None, stud_metal)
            gem = build_gemstone(ep.stone_cut, ep.stone_diameter_mm).translate((x_off, 0.0, gz))
            _add_comp(comps, f"stud_gem_{idx+1}", f"Stud Gemstone #{idx+1}", "gemstone", ep.stone_material_id, SurfaceFinish.POLISHED, f"stud_setting_{idx+1}", gem)
        return comps

    if ep.style == "drop":
        for idx, x_off in enumerate((-9.0, 9.0)):
            # Hook + jump ring + suspended pear drop gemstone in 4-prong basket
            hook_a = np.linspace(math.radians(-40), math.radians(210), 28)
            h_pts = np.column_stack([np.zeros_like(hook_a), 5.5 + 3.2 * np.sin(hook_a), 3.2 * np.cos(hook_a)])
            hook = build_swept_wire(h_pts, ep.post_diameter_mm / 2.0, radial_segments=12, cap_spheres=True)
            head, gz = build_prong_head(ep.stone_diameter_mm, prong_count=4, prong_diameter_mm=0.82, gallery_height_mm=4.0)
            head = head.scale((1.0, 1.35, 1.0)).translate((0.0, -5.5, 0.0))
            link = build_stadium_link(4.0, 2.8, 0.72).rotate((0.0, 90.0, 0.0)).translate((0.0, 0.5, 0.0))
            _add_comp(comps, f"drop_frame_{idx+1}", f"Drop Earring Frame #{idx+1}", "earring", metal, finish, None,
                      union_all([hook, link, head]).translate((x_off, 0.0, 0.0)))
            gem = build_gemstone(ep.stone_cut, ep.stone_diameter_mm, length_ratio=1.35).translate((x_off, -5.5, gz))
            _add_comp(comps, f"drop_gem_{idx+1}", f"Drop Gemstone #{idx+1}", "gemstone", ep.stone_material_id, SurfaceFinish.POLISHED, f"drop_frame_{idx+1}", gem)
        return comps

    # Default: Sculpted Pair of Click-Top Hoop Earrings
    r = (ep.outer_diameter_mm - ep.tube_diameter_mm) / 2.0
    for idx, x_off in enumerate((-14.0, 14.0)):
        angs = np.linspace(math.radians(38), math.radians(340), 56)
        pts = np.column_stack([r * np.cos(angs), r * np.sin(angs), np.zeros_like(angs)])
        hoop = build_swept_wire(pts, ep.tube_diameter_mm / 2.0, radial_segments=18, closed_loop=False, cap_spheres=True)
        # Articulated click-top ear post spanning gap
        p_start = np.array([r * math.cos(math.radians(340)), r * math.sin(math.radians(340)), 0.0])
        p_end = np.array([r * math.cos(math.radians(32)), r * math.sin(math.radians(32)), 0.0])
        p_mid = 0.5 * (p_start + p_end) + np.array([0.8, 0.6, 0.0])
        post = build_swept_wire(np.vstack([p_start, p_mid, p_end]), ep.post_diameter_mm / 2.0, radial_segments=12, cap_spheres=True)
        hinge = m3d.Manifold.cylinder(ep.tube_diameter_mm * 1.1, ep.tube_diameter_mm * 0.55, ep.tube_diameter_mm * 0.55, circular_segments=16, center=True).translate(tuple(p_start))
        ear = union_all([hoop, post, hinge]).translate((x_off, 0.0, 0.0))
        _add_comp(comps, f"hoop_earring_{idx+1}", f"Click-Top Hoop Earring #{idx+1}", "hoop", metal, finish, None, ear,
                  {"outer_diameter_mm": ep.outer_diameter_mm, "tube_diameter_mm": ep.tube_diameter_mm})
    return comps


def _generate_other(spec: JewelrySpec) -> List[ComponentGeometry]:
    op = spec.other or OtherParams()
    comps: List[ComponentGeometry] = []
    metal = spec.primary_metal_id
    sec_metal = op.secondary_metal_id or metal
    finish = spec.primary_finish

    if spec.archetype == JewelryArchetype.DECORATIVE_DETAIL or op.style == "decorative_detail":
        # High-detail filigree rosette + milgrain ring + central diamond bezel
        r_outer = op.width_mm / 2.0
        parts = []
        # 8 filigree scroll petals
        for i in range(8):
            a = i * math.pi / 4.0
            ts = np.linspace(0.0, 1.0, 20)
            rad = 2.4 + (r_outer - 2.6) * np.sin(ts * math.pi)
            ang = a + 0.34 * np.sin(ts * 2.0 * math.pi)
            z = 0.35 * np.sin(ts * math.pi)
            pts = np.column_stack([rad * np.cos(ang), rad * np.sin(ang), z])
            parts.append(build_swept_wire(pts, 0.32, radial_segments=10, cap_spheres=True))
        # Outer rim + milgrain beads
        rim_a = np.linspace(0, 2 * math.pi, 64, endpoint=False)
        rim = build_swept_wire(np.column_stack([r_outer * np.cos(rim_a), r_outer * np.sin(rim_a), np.zeros_like(rim_a)]), 0.52, radial_segments=12, closed_loop=True)
        milgrain = build_milgrain_ring(r_outer, 0.48, bead_diameter_mm=0.40)
        bezel, gz = build_bezel_head(op.stone_diameter_mm, wall_thickness_mm=0.65, gallery_height_mm=2.6)
        rosette = union_all(parts + [rim, milgrain, bezel.translate((0.0, 0.0, -0.8))])
        _add_comp(comps, "filigree_rosette", "Micro-Detail Filigree & Milgrain Rosette", "filigree", metal, finish, None, rosette,
                  {"wire_diameter_mm": 0.64, "milgrain_bead_mm": 0.40})
        gem = build_gemstone(GemstoneCut.ROUND_BRILLIANT, op.stone_diameter_mm).translate((0.0, 0.0, gz - 0.8))
        _add_comp(comps, "rosette_center_gem", "Center Micro-Set Diamond", "gemstone", op.stone_material_id, SurfaceFinish.POLISHED, "filigree_rosette", gem)
        return comps

    if spec.archetype == JewelryArchetype.CUFFLINK or op.style == "cufflink":
        face = m3d.Manifold.cylinder(op.thickness_mm, op.width_mm * 0.5, op.width_mm * 0.44, circular_segments=32).scale((1.0, op.height_mm / op.width_mm, 1.0))
        post = m3d.Manifold.cylinder(11.0, 1.1, 1.1, circular_segments=18).translate((0.0, 0.0, -11.0))
        tbar = m3d.Manifold.cylinder(14.0, 1.35, 1.35, circular_segments=18, center=True).rotate((0.0, 90.0, 0.0)).translate((0.0, 0.0, -11.0))
        _add_comp(comps, "cufflink_body", "T-Bar Cufflink Body", "cufflink", metal, finish, None, union_all([face, post, tbar]))
        return comps

    # Complex Multi-Component Assembly (Category N): Brooch / Halo Medallion with mixed metals + 9 stones + rear pin
    rx, ry = op.width_mm / 2.0, op.height_mm / 2.0
    frame_a = np.linspace(0, 2 * math.pi, 64, endpoint=False)
    outer_frame = build_swept_wire(np.column_stack([rx * np.cos(frame_a), ry * np.sin(frame_a), np.zeros_like(frame_a)]), 1.15, radial_segments=14, closed_loop=True)
    # 8 Radial structural ribs connecting outer frame to inner gallery
    ribs = []
    for k in range(8):
        a = k * math.pi / 4.0
        ribs.append(build_swept_wire(
            np.array([[rx * 0.42 * math.cos(a), ry * 0.42 * math.sin(a), -0.4],
                      [rx * 0.98 * math.cos(a), ry * 0.98 * math.sin(a), 0.0]]),
            0.55, radial_segments=10, cap_spheres=True,
        ))
    pin_bar = build_swept_wire(np.array([[-rx * 0.78, 0.0, -2.4], [rx * 0.78, 0.0, -2.4]]), 0.55, radial_segments=10, cap_spheres=True)
    pin_hinge = m3d.Manifold.cylinder(2.4, 1.1, 1.1, circular_segments=16).translate((-rx * 0.78, 0.0, -2.6))
    pin_catch = m3d.Manifold.cylinder(2.4, 1.1, 1.1, circular_segments=16).translate((rx * 0.78, 0.0, -2.6))
    gold_frame = union_all([outer_frame, pin_bar, pin_hinge, pin_catch] + ribs)
    _add_comp(comps, "brooch_gold_frame", "18K Gold Sculpted Frame & Pin Mechanism", "frame", metal, finish, None, gold_frame)

    # Secondary Metal (Platinum 950) Center Setting Basket
    center_head, gz = build_prong_head(op.stone_diameter_mm, prong_count=4, prong_diameter_mm=0.95, gallery_height_mm=4.6)
    center_head = center_head.scale((1.0, 1.28, 1.0)).translate((0.0, 0.0, -0.8))
    _add_comp(comps, "brooch_pt_basket", "Platinum 950 Center Emerald Basket", "setting", sec_metal, finish, "brooch_gold_frame", center_head)

    center_gem = build_gemstone(GemstoneCut.EMERALD, op.stone_diameter_mm, length_ratio=1.28).translate((0.0, 0.0, gz - 0.8))
    _add_comp(comps, "brooch_center_emerald", "Center Emerald-Cut Emerald", "gemstone", op.stone_material_id, SurfaceFinish.POLISHED, "brooch_pt_basket", center_gem)

    # 8 Satellite Diamonds in micro-bezels around outer frame
    sat_bezel, s_gz = build_bezel_head(2.4, wall_thickness_mm=0.72, gallery_height_mm=2.5)
    sat_gem = build_gemstone(GemstoneCut.ROUND_BRILLIANT, 2.4)
    sat_bezels = []
    for k in range(8):
        a = k * math.pi / 4.0
        px, py = rx * math.cos(a), ry * math.sin(a)
        sat_bezels.append(sat_bezel.translate((px, py, -0.4)))
        _add_comp(comps, f"brooch_sat_diamond_{k+1}", f"Satellite Diamond #{k+1}", "gemstone", "diamond",
                  SurfaceFinish.POLISHED, "brooch_sat_settings", sat_gem.translate((px, py, s_gz - 0.4)))
    _add_comp(comps, "brooch_sat_settings", "Platinum 950 Satellite Bezel Settings (x8)", "setting", sec_metal, finish, "brooch_gold_frame", union_all(sat_bezels))
    return comps


def generate_jewelry_assembly(spec: JewelrySpec) -> Assembly:
    """Main entry point: build a complete, parametric, multi-component 3D jewelry Assembly."""
    if spec.category == JewelryCategory.RING:
        comps = _generate_ring(spec)
    elif spec.category == JewelryCategory.NECKLACE:
        comps = _generate_necklace(spec)
    elif spec.category == JewelryCategory.BRACELET:
        comps = _generate_bracelet(spec)
    elif spec.category == JewelryCategory.EARRING:
        comps = _generate_earring(spec)
    else:
        comps = _generate_other(spec)

    asm = Assembly(spec=spec, components=comps)
    asm.sync_spec_components()
    return asm
