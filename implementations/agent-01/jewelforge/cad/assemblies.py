"""Complete Parametric Jewelry Assembly Builders (Sections 5, 7, 8, 9).

Covers all industrial jewelry categories:
- Rings: plain_band, solitaire, multi_stone, engraved_ring, filigree_ring,
         pave_ring, eternity_band, signet_ring, mixed_metal_ring, micro_detail_ring
- Necklaces & Chains: gold_pendant, gemstone_pendant, chain_assembly (cable/box/figaro/curb)
- Bracelets: bracelet_assembly (hinged bangle / cuff / tennis bracelet with box clasp)
- Earrings: earring_assembly (hoop with click clasp / huggie / stud with post)
- Complex Assemblies: complex_halo_ring (halo cathedral with under-gallery, center & melee)
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Dict, Any, List, Optional, Tuple
import math
import copy
import numpy as np
import trimesh

from jewelforge.sizing import parse_ring_size, RingSizeSpec, compute_resize_report, RING_PROFILES
from jewelforge.materials import get_material, is_gemstone, METALS, GEMSTONES
from jewelforge.cad.gemstones import create_gemstone_mesh
from jewelforge.cad.primitives import (
    csg_union,
    csg_difference,
    sweep_ring_shank,
    build_curved_tube,
    build_torus_ring,
    build_prong_setting_basket,
    build_bezel_setting,
    build_milgrain_beads,
    build_engraving_grooves,
    build_filigree_scrolls,
    build_stadium_link,
    orient_gemstone_y_up,
    TWO_PI,
)

PI = math.pi


@dataclass
class ComponentNode:
    component_id: str
    name: str
    component_type: str  # shank | gallery | prong | bezel | gemstone | milgrain | filigree | bail | link | clasp | hoop | post | bangle | medallion
    material_id: str
    mesh: trimesh.Trimesh
    parent_id: Optional[str] = None
    parameters: Dict[str, Any] = field(default_factory=dict)
    provenance: str = "USER_SUPPLIED"  # OBSERVED | MEASURED | USER_SUPPLIED | INFERRED | UNKNOWN
    confidence: float = 1.0
    castable: bool = True  # False for gemstones (set after casting)

    def metadata(self) -> Dict[str, Any]:
        extents = self.mesh.extents.tolist() if self.mesh is not None else [0, 0, 0]
        return {
            "component_id": self.component_id,
            "name": self.name,
            "component_type": self.component_type,
            "material_id": self.material_id,
            "parent_id": self.parent_id,
            "parameters": self.parameters,
            "provenance": self.provenance,
            "confidence": round(float(self.confidence), 3),
            "castable": self.castable,
            "vertices": int(len(self.mesh.vertices)),
            "faces": int(len(self.mesh.faces)),
            "volume_mm3": round(abs(float(self.mesh.volume)), 4),
            "surface_area_mm2": round(float(self.mesh.area), 4),
            "extents_mm": [round(float(x), 4) for x in extents],
            "is_watertight": bool(self.mesh.is_watertight),
        }


@dataclass
class JewelryAssembly:
    jewelry_type: str
    category: str  # ring | earring | necklace_chain | bracelet | complex_assembly
    parameters: Dict[str, Any]
    components: List[ComponentNode]
    ring_size: Optional[RingSizeSpec] = None
    assumptions: List[str] = field(default_factory=list)
    design_notes: List[str] = field(default_factory=list)

    def get_metal_components(self) -> List[ComponentNode]:
        return [c for c in self.components if c.castable and not is_gemstone(c.material_id)]

    def get_gemstone_components(self) -> List[ComponentNode]:
        return [c for c in self.components if is_gemstone(c.material_id)]

    def get_castable_metal_mesh(self, boolean_merge: bool = True) -> trimesh.Trimesh:
        """Return unified castable metal geometry (excluding gemstones).

        For articulated multi-link assemblies (chains/clasp hinges) where components
        must remain separate moving parts, boolean_merge merges intersecting parts
        while preserving clearances between non-touching links.
        """
        metals = [c.mesh for c in self.get_metal_components()]
        if not metals:
            raise ValueError("Assembly contains no castable metal components.")
        if not boolean_merge or len(metals) == 1:
            return trimesh.util.concatenate(metals)
        return csg_union(metals)

    def get_full_scene_mesh(self) -> trimesh.Trimesh:
        """Concatenate all components (metals + stones) for bounding/overview inspection."""
        return trimesh.util.concatenate([c.mesh for c in self.components])

    def to_metadata(self) -> Dict[str, Any]:
        full = self.get_full_scene_mesh()
        return {
            "jewelry_type": self.jewelry_type,
            "category": self.category,
            "parameters": self.parameters,
            "ring_size": self.ring_size.to_dict() if self.ring_size else None,
            "component_count": len(self.components),
            "metal_component_count": len(self.get_metal_components()),
            "gemstone_component_count": len(self.get_gemstone_components()),
            "overall_extents_mm": [round(float(x), 4) for x in full.extents.tolist()],
            "overall_bounds_mm": {
                "min": [round(float(x), 4) for x in full.bounds[0].tolist()],
                "max": [round(float(x), 4) for x in full.bounds[1].tolist()],
            },
            "components": [c.metadata() for c in self.components],
            "assumptions": self.assumptions,
            "design_notes": self.design_notes,
        }


def _resolve_ring_size(params: Dict[str, Any]) -> RingSizeSpec:
    system = params.get("size_system", "us")
    value = params.get("size_value", 7.0)
    return parse_ring_size(system, value)


def _build_shank_for_profile(
    r_inner: float,
    band_width: float,
    band_thickness: float,
    profile: str,
    cathedral_lift_mm: float = 0.0,
    taper_ratio: float = 1.0,
    split_gap_mm: float = 0.0,
    n_loop: int = 96,
) -> trimesh.Trimesh:
    """Build any of the 9 ring shank profiles with exact inner bore radius."""
    # Angular distance from top (+Y, theta = pi/2)
    def top_proximity(th: float) -> float:
        d = abs(math.atan2(math.sin(th - PI / 2), math.cos(th - PI / 2)))
        return max(0.0, math.cos(d)) ** 2.2

    if profile == "split_shank" or split_gap_mm > 0.05:
        gap = split_gap_mm if split_gap_mm > 0.05 else max(band_width * 0.55, 1.4)
        rail_w = max(band_width * 0.52, 1.1)

        def dz_pos(th: float) -> float:
            return 0.5 * gap * top_proximity(th)

        def dz_neg(th: float) -> float:
            return -0.5 * gap * top_proximity(th)

        def w_fn(th: float) -> float:
            p = top_proximity(th)
            return band_width * (1.0 - p) + rail_w * p

        def dr_fn(th: float) -> float:
            return cathedral_lift_mm * (top_proximity(th) ** 1.3)

        rail_a = sweep_ring_shank(
            r_inner, band_width, band_thickness, "comfort_fit",
            n_loop=n_loop, width_fn=w_fn, radial_offset_fn=dr_fn, z_offset_fn=dz_pos,
        )
        rail_b = sweep_ring_shank(
            r_inner, band_width, band_thickness, "comfort_fit",
            n_loop=n_loop, width_fn=w_fn, radial_offset_fn=dr_fn, z_offset_fn=dz_neg,
        )
        return csg_union([rail_a, rail_b])

    if profile == "cathedral" or cathedral_lift_mm > 0.05:
        lift = cathedral_lift_mm if cathedral_lift_mm > 0.05 else 1.8
        # Continuous inner finger rail guarantees exact ISO bore, while rising cathedral
        # shoulder arches merge smoothly into the setting gallery!
        inner_rail = sweep_ring_shank(
            r_inner, band_width * 0.92, band_thickness * 0.72, "comfort_fit",
            n_loop=n_loop,
        )

        def dr_cath(th: float) -> float:
            d = abs(math.atan2(math.sin(th - PI / 2), math.cos(th - PI / 2)))
            if d > 1.25:
                return 0.0
            # Smooth bell arch rising toward shoulders around d ~ 0.25..0.5 rad
            return lift * (math.cos(d * (PI / 2.5)) ** 1.8)

        def w_cath(th: float) -> float:
            return band_width * (1.0 - (1.0 - taper_ratio) * top_proximity(th))

        outer_arch = sweep_ring_shank(
            r_inner + band_thickness * 0.15, band_width, band_thickness * 0.85,
            "comfort_fit", n_loop=n_loop, width_fn=w_cath, radial_offset_fn=dr_cath,
        )
        return csg_union([inner_rail, outer_arch])

    if profile == "tapered" or abs(taper_ratio - 1.0) > 0.02:
        tr = taper_ratio if abs(taper_ratio - 1.0) > 0.02 else 0.72

        def w_tap(th: float) -> float:
            return band_width * (1.0 - (1.0 - tr) * top_proximity(th))

        return sweep_ring_shank(
            r_inner, band_width, band_thickness, "comfort_fit",
            n_loop=n_loop, width_fn=w_tap,
        )

    if profile == "signet_taper":
        def w_sig(th: float) -> float:
            return band_width * (1.0 + 1.85 * top_proximity(th))

        def t_sig(th: float) -> float:
            return band_thickness * (1.0 + 0.95 * top_proximity(th))

        return sweep_ring_shank(
            r_inner, band_width, band_thickness, "comfort_fit",
            n_loop=n_loop, width_fn=w_sig, thickness_fn=t_sig,
        )

    return sweep_ring_shank(
        r_inner, band_width, band_thickness, profile, n_loop=n_loop
    )


# ---------------------------------------------------------------------------
# 1. RING BUILDERS (Benchmarks A–H, N, O, P, Q)
# ---------------------------------------------------------------------------

def build_plain_band(params: Dict[str, Any]) -> JewelryAssembly:
    """Benchmark A: Parametric plain wedding band across all standard profiles."""
    p = {
        "size_system": "us",
        "size_value": 7.0,
        "band_width_mm": 4.0,
        "band_thickness_mm": 1.9,
        "profile": "comfort_fit",
        "metal_material": "gold_18k_yellow_polished",
        **params,
    }
    size_spec = _resolve_ring_size(p)
    shank = _build_shank_for_profile(
        r_inner=size_spec.inner_radius_mm,
        band_width=float(p["band_width_mm"]),
        band_thickness=float(p["band_thickness_mm"]),
        profile=str(p["profile"]),
    )
    comp = ComponentNode(
        component_id="shank_main",
        name=f"Ring Shank ({p['profile']})",
        component_type="shank",
        material_id=str(p["metal_material"]),
        mesh=shank,
        parameters={
            "inner_diameter_mm": size_spec.inner_diameter_mm,
            "band_width_mm": float(p["band_width_mm"]),
            "band_thickness_mm": float(p["band_thickness_mm"]),
            "profile": str(p["profile"]),
        },
    )
    return JewelryAssembly(
        jewelry_type="plain_band",
        category="ring",
        parameters=p,
        components=[comp],
        ring_size=size_spec,
        design_notes=[f"Exact inner bore {size_spec.inner_diameter_mm:.2f} mm (US {size_spec.us_size}, EU {size_spec.eu_iso_size:.1f}, UK {size_spec.uk_size})."],
    )


def build_solitaire_ring(params: Dict[str, Any]) -> JewelryAssembly:
    """Benchmark B: Parametric Solitaire Engagement Ring with 57-facet gemstone & real prongs."""
    p = {
        "size_system": "us",
        "size_value": 7.0,
        "band_width_mm": 2.3,
        "band_thickness_mm": 1.85,
        "profile": "cathedral",
        "metal_material": "gold_18k_yellow_polished",
        "head_metal_material": None,  # Defaults to metal_material (set platinum for two-tone)
        "gemstone_material": "diamond",
        "gemstone_cut": "round_brilliant",
        "stone_diameter_mm": 6.5,  # ~1.0 ct round brilliant
        "prong_count": 6,
        "prong_diameter_mm": 0.95,
        "setting_style": "prong",  # prong | bezel
        "gallery_height_mm": 2.6,
        **params,
    }
    size_spec = _resolve_ring_size(p)
    r_inner = size_spec.inner_radius_mm
    bw = float(p["band_width_mm"])
    bt = float(p["band_thickness_mm"])
    stone_d = float(p["stone_diameter_mm"])
    prong_count = int(p["prong_count"])
    prong_d = float(p["prong_diameter_mm"])
    gal_h = float(p["gallery_height_mm"])
    head_mat = str(p["head_metal_material"] or p["metal_material"])

    cathedral_lift = 1.6 if p["profile"] == "cathedral" else 0.0
    shank = _build_shank_for_profile(
        r_inner=r_inner,
        band_width=bw,
        band_thickness=bt,
        profile=str(p["profile"]),
        cathedral_lift_mm=cathedral_lift,
        taper_ratio=0.82,
    )

    # Anchor gallery cleanly on top of the shank (independent of global ring scale!)
    gallery_base_y = r_inner + bt * 0.72
    gem_raw = create_gemstone_mesh(cut=str(p["gemstone_cut"]), diameter_mm=stone_d)
    gem = orient_gemstone_y_up(gem_raw)
    pav_depth = abs(float(gem.bounds[0][1]))  # Pavilion extends below girdle (y=0)
    stone_girdle_y = gallery_base_y + max(gal_h, pav_depth + 0.55)
    gem.apply_translation([0.0, stone_girdle_y, 0.0])

    # Open under-gallery seat cutout in top of shank ONLY if needed, keep bore intact
    components: List[ComponentNode] = [
        ComponentNode(
            component_id="shank_main",
            name=f"Ring Shank ({p['profile']})",
            component_type="shank",
            material_id=str(p["metal_material"]),
            mesh=shank,
            parameters={"inner_diameter_mm": size_spec.inner_diameter_mm, "band_width_mm": bw, "band_thickness_mm": bt, "profile": p["profile"]},
        )
    ]

    if p["setting_style"] == "bezel":
        bezel = build_bezel_setting(
            stone_diameter_mm=stone_d,
            stone_girdle_y=stone_girdle_y,
            gallery_base_y=gallery_base_y,
            wall_thickness_mm=max(0.8, prong_d * 0.85),
        )
        components.append(
            ComponentNode(
                component_id="bezel_head",
                name="Center Bezel Setting",
                component_type="bezel",
                material_id=head_mat,
                parent_id="shank_main",
                mesh=bezel,
                parameters={"stone_diameter_mm": stone_d, "wall_thickness_mm": max(0.8, prong_d * 0.85)},
            )
        )
    else:
        gallery_mesh, prongs = build_prong_setting_basket(
            stone_diameter_mm=stone_d,
            stone_girdle_y=stone_girdle_y,
            gallery_base_y=gallery_base_y,
            prong_count=prong_count,
            prong_diameter_mm=prong_d,
            stone_mesh_for_seat=gem,
        )
        components.append(
            ComponentNode(
                component_id="gallery_basket",
                name="Center Setting Gallery",
                component_type="gallery",
                material_id=head_mat,
                parent_id="shank_main",
                mesh=gallery_mesh,
                parameters={"gallery_base_y_mm": round(gallery_base_y, 3), "stone_girdle_y_mm": round(stone_girdle_y, 3)},
            )
        )
        for idx, pm in enumerate(prongs, start=1):
            components.append(
                ComponentNode(
                    component_id=f"prong_{idx}",
                    name=f"Sculpted Claw Prong #{idx}",
                    component_type="prong",
                    material_id=head_mat,
                    parent_id="gallery_basket",
                    mesh=pm,
                    parameters={"prong_diameter_mm": prong_d, "index": idx},
                )
            )

    components.append(
        ComponentNode(
            component_id="center_gemstone",
            name=f"Center {p['gemstone_material'].title()} ({p['gemstone_cut']})",
            component_type="gemstone",
            material_id=str(p["gemstone_material"]),
            parent_id="gallery_basket" if p["setting_style"] == "prong" else "bezel_head",
            mesh=gem,
            castable=False,
            parameters={"cut": p["gemstone_cut"], "diameter_mm": stone_d, "girdle_y_mm": round(stone_girdle_y, 3)},
        )
    )

    return JewelryAssembly(
        jewelry_type="solitaire_ring",
        category="ring",
        parameters=p,
        components=components,
        ring_size=size_spec,
        design_notes=[
            "Non-uniform parametric architecture: gemstone, gallery, and prongs remain invariant under ring resizing.",
            "Prong inner seats notched to match gemstone girdle profile.",
        ],
    )


def build_multi_stone_ring(params: Dict[str, Any]) -> JewelryAssembly:
    """Benchmark C: Three-stone engagement ring with center stone + flanking side stones."""
    p = {
        "size_system": "us",
        "size_value": 6.5,
        "band_width_mm": 2.4,
        "band_thickness_mm": 1.85,
        "profile": "tapered",
        "metal_material": "gold_18k_white_rhodium",
        "gemstone_material": "diamond",
        "side_gemstone_material": "sapphire",
        "gemstone_cut": "round_brilliant",
        "stone_diameter_mm": 6.2,
        "side_stone_diameter_mm": 3.8,
        "prong_count": 4,
        "prong_diameter_mm": 0.90,
        **params,
    }
    base = build_solitaire_ring({
        **p,
        "profile": p["profile"],
        "gallery_height_mm": 2.5,
    })
    size_spec = base.ring_size
    assert size_spec is not None
    r_inner = size_spec.inner_radius_mm
    bt = float(p["band_thickness_mm"])
    center_d = float(p["stone_diameter_mm"])
    side_d = float(p["side_stone_diameter_mm"])
    side_mat = str(p["side_gemstone_material"])
    prong_d = max(0.75, float(p["prong_diameter_mm"]) * 0.88)

    # Angular offset along shoulder so side stones nest tightly without colliding with center stone
    arc_sep = (center_d / 2.0 + side_d / 2.0 + 0.95)
    r_seat = r_inner + bt + 1.5
    ang_off = arc_sep / r_seat

    for side_label, sign in (("left", -1.0), ("right", 1.0)):
        th = PI / 2.0 + sign * ang_off
        tilt = th - PI / 2.0  # Rotate around Z so setting radial aligns with shank normal

        # Build local side stone + 4-prong basket at origin along +Y, then rotate around Z
        local_base_y = r_inner + bt * 0.72
        sg = orient_gemstone_y_up(create_gemstone_mesh("round_brilliant", side_d))
        sg_pav = abs(float(sg.bounds[0][1]))
        sg_girdle_y = local_base_y + max(1.7, sg_pav + 0.45)
        sg.apply_translation([0.0, sg_girdle_y, 0.0])

        s_gal, s_prongs = build_prong_setting_basket(
            stone_diameter_mm=side_d,
            stone_girdle_y=sg_girdle_y,
            gallery_base_y=local_base_y,
            prong_count=4,
            prong_diameter_mm=prong_d,
            stone_mesh_for_seat=sg,
        )
        rot_z = trimesh.transformations.rotation_matrix(tilt, [0, 0, 1])
        s_gal.apply_transform(rot_z)
        sg.apply_transform(rot_z)

        base.components.append(
            ComponentNode(
                component_id=f"side_gallery_{side_label}",
                name=f"{side_label.title()} Side Setting Gallery",
                component_type="gallery",
                material_id=str(p["metal_material"]),
                parent_id="shank_main",
                mesh=s_gal,
                parameters={"side": side_label, "angle_deg": round(math.degrees(tilt), 2)},
            )
        )
        for idx, sp in enumerate(s_prongs, start=1):
            sp.apply_transform(rot_z)
            base.components.append(
                ComponentNode(
                    component_id=f"side_prong_{side_label}_{idx}",
                    name=f"{side_label.title()} Side Prong #{idx}",
                    component_type="prong",
                    material_id=str(p["metal_material"]),
                    parent_id=f"side_gallery_{side_label}",
                    mesh=sp,
                    parameters={"prong_diameter_mm": prong_d},
                )
            )
        base.components.append(
            ComponentNode(
                component_id=f"side_gemstone_{side_label}",
                name=f"{side_label.title()} Side {side_mat.title()}",
                component_type="gemstone",
                material_id=side_mat,
                parent_id=f"side_gallery_{side_label}",
                mesh=sg,
                castable=False,
                parameters={"diameter_mm": side_d, "cut": "round_brilliant"},
            )
        )

    base.jewelry_type = "multi_stone_ring"
    base.parameters = p
    return base


def build_engraved_ring(params: Dict[str, Any]) -> JewelryAssembly:
    """Benchmark D: Ring with REAL boolean-subtracted geometric surface engraving."""
    p = {
        "size_system": "us",
        "size_value": 8.0,
        "band_width_mm": 5.5,
        "band_thickness_mm": 2.1,
        "profile": "flat",
        "metal_material": "gold_18k_yellow_polished",
        "engraving_pattern": "double_channel_wave",  # double_channel_wave | channels | wave | fluted
        "groove_depth_mm": 0.35,
        "groove_width_mm": 0.42,
        **params,
    }
    size_spec = _resolve_ring_size(p)
    r_inner = size_spec.inner_radius_mm
    bw = float(p["band_width_mm"])
    bt = float(p["band_thickness_mm"])

    raw_shank = _build_shank_for_profile(r_inner, bw, bt, str(p["profile"]), n_loop=112)
    cutters = build_engraving_grooves(
        outer_radius_mm=r_inner + bt,
        band_width_mm=bw,
        groove_depth_mm=float(p["groove_depth_mm"]),
        groove_width_mm=float(p["groove_width_mm"]),
        pattern=str(p["engraving_pattern"]),
    )
    engraved_shank = csg_difference(raw_shank, cutters)

    comp = ComponentNode(
        component_id="shank_engraved",
        name=f"Engraved Shank ({p['engraving_pattern']})",
        component_type="shank",
        material_id=str(p["metal_material"]),
        mesh=engraved_shank,
        parameters={
            "engraving_pattern": p["engraving_pattern"],
            "groove_depth_mm": float(p["groove_depth_mm"]),
            "physical_geometry_engraving": True,
        },
    )
    return JewelryAssembly(
        jewelry_type="engraved_ring",
        category="ring",
        parameters=p,
        components=[comp],
        ring_size=size_spec,
        design_notes=[
            "Engraving exists as real boolean-subtracted physical geometry, not a visual normal map.",
        ],
    )


def build_filigree_ring(params: Dict[str, Any]) -> JewelryAssembly:
    """Benchmark E: Openwork pierced filigree band with twin border rails & scroll lattice."""
    p = {
        "size_system": "us",
        "size_value": 7.0,
        "band_width_mm": 5.2,
        "band_thickness_mm": 1.65,
        "metal_material": "gold_18k_rose_polished",
        "wire_diameter_mm": 0.62,
        "n_arches": 14,
        **params,
    }
    size_spec = _resolve_ring_size(p)
    r_inner = size_spec.inner_radius_mm
    bw = float(p["band_width_mm"])
    bt = float(p["band_thickness_mm"])
    wire_d = float(p["wire_diameter_mm"])

    rail_w = 0.85
    rail_a = sweep_ring_shank(
        r_inner, rail_w, bt, "rounded", n_loop=84, z_offset_fn=lambda _: (bw - rail_w) / 2.0
    )
    rail_b = sweep_ring_shank(
        r_inner, rail_w, bt, "rounded", n_loop=84, z_offset_fn=lambda _: -(bw - rail_w) / 2.0
    )
    scrolls = build_filigree_scrolls(
        inner_radius_mm=r_inner,
        band_thickness_mm=bt,
        band_width_mm=bw,
        wire_diameter_mm=wire_d,
        n_arches=int(p["n_arches"]),
    )
    filigree_mesh = csg_union(scrolls)

    components = [
        ComponentNode("border_rail_front", "Front Border Rail", "shank", str(p["metal_material"]), rail_a),
        ComponentNode("border_rail_back", "Back Border Rail", "shank", str(p["metal_material"]), rail_b),
        ComponentNode(
            "filigree_lattice",
            f"Pierced Filigree Scrollwork ({p['n_arches']} arches)",
            "filigree",
            str(p["metal_material"]),
            filigree_mesh,
            parent_id="border_rail_front",
            parameters={"wire_diameter_mm": wire_d, "n_arches": int(p["n_arches"])},
        ),
    ]
    return JewelryAssembly(
        jewelry_type="filigree_ring",
        category="ring",
        parameters=p,
        components=components,
        ring_size=size_spec,
        design_notes=[f"Openwork filigree wire diameter {wire_d:.2f} mm; verify castable wax sprue feeding."],
    )


def build_pave_ring(params: Dict[str, Any]) -> JewelryAssembly:
    """Benchmark F: Micro-pavé ring with melee stone row, drilled pavé seats & shared beads."""
    p = {
        "size_system": "us",
        "size_value": 6.5,
        "band_width_mm": 2.4,
        "band_thickness_mm": 1.85,
        "profile": "comfort_fit",
        "metal_material": "gold_18k_white_rhodium",
        "gemstone_material": "diamond",
        "melee_diameter_mm": 1.6,
        "melee_count": 13,
        "bead_diameter_mm": 0.55,
        **params,
    }
    size_spec = _resolve_ring_size(p)
    r_inner = size_spec.inner_radius_mm
    bw = float(p["band_width_mm"])
    bt = float(p["band_thickness_mm"])
    melee_d = float(p["melee_diameter_mm"])
    n_melee = int(p["melee_count"])
    bead_r = float(p["bead_diameter_mm"]) / 2.0

    shank = _build_shank_for_profile(r_inner, bw, bt, str(p["profile"]), n_loop=96)
    r_outer = r_inner + bt

    # Distribute melee stones across top 170-degree arc
    pitch_rad = (melee_d + 0.35) / r_outer
    total_arc = pitch_rad * (n_melee - 1)
    start_th = PI / 2.0 - total_arc / 2.0

    seat_cutters: List[trimesh.Trimesh] = []
    beads: List[trimesh.Trimesh] = []
    stones: List[ComponentNode] = []

    base_gem = orient_gemstone_y_up(create_gemstone_mesh("round_brilliant", melee_d))
    base_bead = trimesh.creation.icosphere(subdivisions=1, radius=bead_r)

    for k in range(n_melee):
        th = start_th + k * pitch_rad
        tilt = th - PI / 2.0
        rot_z = trimesh.transformations.rotation_matrix(tilt, [0, 0, 1])

        # Drill conical pavé seat into shank
        cone = trimesh.creation.cylinder(radius=melee_d * 0.46, height=1.25, sections=16)
        cone.apply_transform(trimesh.transformations.rotation_matrix(-PI / 2.0, [1, 0, 0]))
        cone.apply_translation([0.0, r_outer - 0.35, 0.0])
        cone.apply_transform(rot_z)
        seat_cutters.append(cone)

        # Place melee diamond
        g = base_gem.copy()
        g.apply_translation([0.0, r_outer + 0.06, 0.0])
        g.apply_transform(rot_z)
        stones.append(
            ComponentNode(
                component_id=f"pave_stone_{k+1}",
                name=f"Pavé Melee #{k+1}",
                component_type="gemstone",
                material_id=str(p["gemstone_material"]),
                parent_id="shank_pave",
                mesh=g,
                castable=False,
                parameters={"diameter_mm": melee_d, "index": k + 1},
            )
        )

        # Four rooted micro-pavé shared bead prongs extending cleanly from shank interior
        for s_z in (-1.0, 1.0):
            for s_t in (-0.48, 0.48):
                b_th = th + s_t * pitch_rad
                z_pos = s_z * (melee_d * 0.40)
                r_root = r_inner + bt * 0.55
                r_tip = r_outer + bead_r * 0.45
                pts = np.array([
                    [r_root * math.cos(b_th), r_root * math.sin(b_th), z_pos],
                    [r_tip * math.cos(b_th), r_tip * math.sin(b_th), z_pos],
                ])
                beads.append(build_curved_tube(pts, bead_r, n_radial=10, closed_loop=False, cap_ends=True, round_caps=True))

    shank_drilled = csg_difference(shank, seat_cutters)
    beads_mesh = csg_union(beads)

    components = [
        ComponentNode("shank_pave", "Drilled Pavé Shank", "shank", str(p["metal_material"]), shank_drilled),
        ComponentNode(
            "pave_beads",
            f"Shared Pavé Micro-Beads ({len(beads)} beads)",
            "prong",
            str(p["metal_material"]),
            beads_mesh,
            parent_id="shank_pave",
            parameters={"bead_diameter_mm": float(p["bead_diameter_mm"])},
        ),
        *stones,
    ]
    return JewelryAssembly(
        jewelry_type="pave_ring",
        category="ring",
        parameters=p,
        components=components,
        ring_size=size_spec,
        design_notes=["Actual boolean-drilled pavé seats and raised physical micro-beads."],
    )


def build_eternity_band(params: Dict[str, Any]) -> JewelryAssembly:
    """Benchmark G: Full-circle eternity band with parametrically indexed stone count."""
    p = {
        "size_system": "us",
        "size_value": 7.0,
        "band_width_mm": 2.8,
        "band_thickness_mm": 1.9,
        "metal_material": "platinum_950_polished",
        "gemstone_material": "diamond",
        "stone_diameter_mm": 2.4,
        "prong_diameter_mm": 0.65,
        **params,
    }
    size_spec = _resolve_ring_size(p)
    r_inner = size_spec.inner_radius_mm
    bt = float(p["band_thickness_mm"])
    stone_d = float(p["stone_diameter_mm"])
    r_outer = r_inner + bt

    # Parametric integer stone count around full outer circumference (preserves stone size on resize!)
    circ_outer = TWO_PI * r_outer
    n_stones = max(12, int(round(circ_outer / (stone_d + 0.42))))
    p["computed_stone_count"] = n_stones

    # Inner comfort gallery ring
    gallery_rail = sweep_ring_shank(r_inner, float(p["band_width_mm"]) * 0.85, bt * 0.68, "comfort_fit", n_loop=96)

    prongs: List[trimesh.Trimesh] = []
    stones: List[ComponentNode] = []
    base_gem = orient_gemstone_y_up(create_gemstone_mesh("round_brilliant", stone_d))
    prong_r = float(p["prong_diameter_mm"]) / 2.0
    z_off = stone_d * 0.44

    for k in range(n_stones):
        th = k * (TWO_PI / n_stones)
        rot_z = trimesh.transformations.rotation_matrix(th - PI / 2.0, [0, 0, 1])

        g = base_gem.copy()
        g.apply_translation([0.0, r_outer + 0.18, 0.0])
        g.apply_transform(rot_z)
        stones.append(
            ComponentNode(
                component_id=f"eternity_stone_{k+1}",
                name=f"Eternity Stone #{k+1}",
                component_type="gemstone",
                material_id=str(p["gemstone_material"]),
                parent_id="eternity_gallery",
                mesh=g,
                castable=False,
                parameters={"diameter_mm": stone_d},
            )
        )

        # Shared U-prongs positioned midway between stones on front & back edges
        th_mid = (k + 0.5) * (TWO_PI / n_stones)
        for sz in (-1.0, 1.0):
            pts = np.array([
                [(r_inner + bt * 0.40) * math.cos(th_mid), (r_inner + bt * 0.40) * math.sin(th_mid), sz * z_off],
                [(r_outer + 0.48) * math.cos(th_mid), (r_outer + 0.48) * math.sin(th_mid), sz * z_off * 0.92],
            ])
            prongs.append(build_curved_tube(pts, prong_r, n_radial=10, closed_loop=False, cap_ends=True, round_caps=True))

    prongs_mesh = csg_union(prongs)
    components = [
        ComponentNode("eternity_gallery", "Eternity Inner Gallery Rail", "shank", str(p["metal_material"]), gallery_rail),
        ComponentNode(
            "eternity_shared_prongs",
            f"Shared Eternity Prongs ({2 * n_stones} claws)",
            "prong",
            str(p["metal_material"]),
            prongs_mesh,
            parent_id="eternity_gallery",
            parameters={"prong_diameter_mm": float(p["prong_diameter_mm"]), "stone_count": n_stones},
        ),
        *stones,
    ]
    return JewelryAssembly(
        jewelry_type="eternity_band",
        category="ring",
        parameters=p,
        components=components,
        ring_size=size_spec,
        design_notes=[f"Parametrically indexed {n_stones} stones of exact {stone_d:.2f} mm diameter for size US {size_spec.us_size}."],
    )


def build_signet_ring(params: Dict[str, Any]) -> JewelryAssembly:
    """Benchmark H: Tapered signet ring with flat oval table, geometric recessed emblem & optional hollow underside."""
    p = {
        "size_system": "us",
        "size_value": 10.0,
        "band_width_mm": 4.2,
        "band_thickness_mm": 2.0,
        "table_length_mm": 12.5,
        "table_width_mm": 10.5,
        "metal_material": "gold_18k_yellow_polished",
        "hollow_underside": True,
        **params,
    }
    size_spec = _resolve_ring_size(p)
    r_inner = size_spec.inner_radius_mm
    bw = float(p["band_width_mm"])
    bt = float(p["band_thickness_mm"])
    tl = float(p["table_length_mm"])
    tw = float(p["table_width_mm"])

    shank = _build_shank_for_profile(r_inner, bw, bt, "signet_taper", n_loop=96)

    # Sculpted oval bezel head pad sitting seamlessly atop flared shoulders
    pad_h = 3.2
    pad = trimesh.creation.cylinder(radius=1.0, height=pad_h, sections=48)
    pad.apply_transform(trimesh.transformations.rotation_matrix(-PI / 2.0, [1, 0, 0]))
    # Scale into oval in XZ plane
    pad.vertices[:, 0] *= (tl / 2.0)
    pad.vertices[:, 2] *= (tw / 2.0)
    top_y = r_inner + bt * 1.95
    pad.apply_translation([0.0, top_y - pad_h * 0.48, 0.0])

    body = csg_union([shank, pad])

    # Keep bore cleanly open (subtract exact inner finger cylinder!)
    bore_cutter = trimesh.creation.cylinder(radius=r_inner, height=tw + 10.0, sections=72)
    cutters = [bore_cutter]

    # Geometric recessed border bezel groove + central diamond emblem on signet face
    face_y = float(body.bounds[1][1])
    oval_pts = []
    for a in np.linspace(0.0, TWO_PI, 48, endpoint=False):
        oval_pts.append([(tl * 0.38) * math.cos(a), face_y - 0.12, (tw * 0.38) * math.sin(a)])
    cutters.append(build_curved_tube(np.asarray(oval_pts), 0.28, n_radial=8, closed_loop=True))

    # Central geometric lozenge crest recess
    crest_pts = np.array([
        [0.0, face_y - 0.14, tw * 0.24],
        [tl * 0.20, face_y - 0.14, 0.0],
        [0.0, face_y - 0.14, -tw * 0.24],
        [-tl * 0.20, face_y - 0.14, 0.0],
    ])
    cutters.append(build_curved_tube(crest_pts, 0.26, n_radial=8, closed_loop=True))

    # Optional weight-reduction & castable-resin burnout scoop underneath signet head
    if p["hollow_underside"]:
        scoop = trimesh.creation.icosphere(subdivisions=2, radius=1.0)
        scoop.vertices[:, 0] *= (tl * 0.30)
        scoop.vertices[:, 1] *= 1.9
        scoop.vertices[:, 2] *= (tw * 0.28)
        scoop.apply_translation([0.0, r_inner + 0.55, 0.0])
        cutters.append(scoop)

    signet_mesh = csg_difference(body, cutters)

    return JewelryAssembly(
        jewelry_type="signet_ring",
        category="ring",
        parameters=p,
        components=[
            ComponentNode(
                component_id="signet_body",
                name="Signet Ring Body & Engraved Table",
                component_type="shank",
                material_id=str(p["metal_material"]),
                mesh=signet_mesh,
                parameters={"table_length_mm": tl, "table_width_mm": tw, "hollow_underside": bool(p["hollow_underside"])},
            )
        ],
        ring_size=size_spec,
        design_notes=[
            "Underside hollowed to prevent casting porosity & Castable Wax 40 burnout expansion (>4 mm wall limit)."
            if p["hollow_underside"]
            else "Solid heavy signet head — verify casting shrinkage & sprue feed."
        ],
    )


def build_mixed_metal_ring(params: Dict[str, Any]) -> JewelryAssembly:
    """Benchmark O: Two-tone mixed-metal solitaire (18K Rose/Yellow shank + Pt950 head & prongs)."""
    p = {
        "size_system": "us",
        "size_value": 6.5,
        "band_width_mm": 2.4,
        "band_thickness_mm": 1.85,
        "profile": "split_shank",
        "metal_material": "gold_18k_yellow_polished",
        "head_metal_material": "platinum_950_polished",
        "gemstone_material": "emerald",
        "gemstone_cut": "emerald_cut",
        "stone_diameter_mm": 6.0,
        "prong_count": 4,
        "prong_diameter_mm": 0.95,
        **params,
    }
    asm = build_solitaire_ring(p)
    asm.jewelry_type = "mixed_metal_ring"
    asm.design_notes.append(
        "Mixed-metal two-part casting assembly: cast shank and Pt950 setting head separately, then laser-weld."
    )
    return asm


def build_micro_detail_ring(params: Dict[str, Any]) -> JewelryAssembly:
    """Benchmark P: Micro-detail vintage ring with dual physical milgrain rows & fine claw solitaire."""
    p = {
        "size_system": "us",
        "size_value": 6.5,
        "band_width_mm": 2.5,
        "band_thickness_mm": 1.85,
        "profile": "knife_edge",
        "metal_material": "gold_18k_rose_polished",
        "gemstone_material": "ruby",
        "gemstone_cut": "oval",
        "stone_diameter_mm": 5.8,
        "prong_count": 6,
        "prong_diameter_mm": 0.85,
        "milgrain_bead_radius_mm": 0.28,
        **params,
    }
    asm = build_solitaire_ring(p)
    size_spec = asm.ring_size
    assert size_spec is not None
    r_bead_ring = size_spec.inner_radius_mm + float(p["band_thickness_mm"]) * 0.72
    bw = float(p["band_width_mm"])
    br = float(p["milgrain_bead_radius_mm"])

    # Physical milgrain rows along both edges (excluding very top gallery zone)
    beads_front = build_milgrain_beads(r_bead_ring, bw * 0.44, br, (PI * 0.65, PI * 2.35))
    beads_back = build_milgrain_beads(r_bead_ring, -bw * 0.44, br, (PI * 0.65, PI * 2.35))
    milgrain_mesh = csg_union(beads_front + beads_back)

    asm.components.append(
        ComponentNode(
            component_id="milgrain_trim",
            name=f"Physical Milgrain Beading ({len(beads_front) + len(beads_back)} beads)",
            component_type="milgrain",
            material_id=str(p["metal_material"]),
            parent_id="shank_main",
            mesh=milgrain_mesh,
            parameters={"bead_radius_mm": br, "bead_count": len(beads_front) + len(beads_back)},
        )
    )
    asm.jewelry_type = "micro_detail_ring"
    asm.parameters = p
    return asm


def build_complex_halo_ring(params: Dict[str, Any]) -> JewelryAssembly:
    """Benchmark N: Complex multi-component halo engagement ring (cathedral shank + under-gallery + center stone + 14-stone melee halo)."""
    p = {
        "size_system": "us",
        "size_value": 6.5,
        "band_width_mm": 2.3,
        "band_thickness_mm": 1.85,
        "profile": "cathedral",
        "metal_material": "gold_18k_white_rhodium",
        "gemstone_material": "sapphire",
        "halo_gemstone_material": "diamond",
        "gemstone_cut": "round_brilliant",
        "stone_diameter_mm": 6.2,
        "halo_stone_diameter_mm": 1.45,
        "halo_count": 14,
        "prong_count": 4,
        "prong_diameter_mm": 0.90,
        **params,
    }
    asm = build_solitaire_ring(p)
    size_spec = asm.ring_size
    assert size_spec is not None
    r_inner = size_spec.inner_radius_mm
    bt = float(p["band_thickness_mm"])
    center_d = float(p["stone_diameter_mm"])
    halo_d = float(p["halo_stone_diameter_mm"])
    n_halo = int(p["halo_count"])

    # Halo ring radius encircling center stone with clearance
    halo_r = center_d / 2.0 + halo_d * 0.72 + 0.55
    center_gem = [c for c in asm.components if c.component_id == "center_gemstone"][0]
    halo_y = float(center_gem.parameters["girdle_y_mm"]) - 0.35

    halo_frame = build_torus_ring(
        major_radius_mm=halo_r,
        minor_radius_mm=halo_d * 0.52,
        center=(0.0, halo_y - 0.32, 0.0),
        axis="y",
        n_major=56,
        n_minor=14,
    )
    # Four radial gallery struts connecting halo frame to center gallery
    struts = []
    for k in range(4):
        a = k * (PI / 2.0)
        pts = np.array([
            [(center_d * 0.35) * math.cos(a), halo_y - 1.3, (center_d * 0.35) * math.sin(a)],
            [halo_r * math.cos(a), halo_y - 0.35, halo_r * math.sin(a)],
        ])
        struts.append(build_curved_tube(pts, 0.42, n_radial=10))

    halo_metal = csg_union([halo_frame, *struts])

    # Place halo melee stones & micro-prongs
    base_halo_gem = orient_gemstone_y_up(create_gemstone_mesh("round_brilliant", halo_d))
    halo_prongs = []
    for k in range(n_halo):
        a = k * (TWO_PI / n_halo)
        gx, gz = halo_r * math.cos(a), halo_r * math.sin(a)
        hg = base_halo_gem.copy()
        hg.apply_translation([gx, halo_y + 0.12, gz])
        asm.components.append(
            ComponentNode(
                component_id=f"halo_stone_{k+1}",
                name=f"Halo Melee #{k+1}",
                component_type="gemstone",
                material_id=str(p["halo_gemstone_material"]),
                parent_id="halo_frame",
                mesh=hg,
                castable=False,
                parameters={"diameter_mm": halo_d},
            )
        )
        # Shared halo bead between adjacent stones
        a_mid = (k + 0.5) * (TWO_PI / n_halo)
        for dr in (-halo_d * 0.38, halo_d * 0.38):
            b = trimesh.creation.icosphere(subdivisions=1, radius=0.28)
            b.apply_translation([(halo_r + dr) * math.cos(a_mid), halo_y + 0.20, (halo_r + dr) * math.sin(a_mid)])
            halo_prongs.append(b)

    halo_full_metal = csg_union([halo_metal, *halo_prongs])
    asm.components.append(
        ComponentNode(
            component_id="halo_frame",
            name=f"Halo Frame & Micro-Prongs ({n_halo} melee)",
            component_type="gallery",
            material_id=str(p["metal_material"]),
            parent_id="gallery_basket",
            mesh=halo_full_metal,
            parameters={"halo_radius_mm": round(halo_r, 3), "halo_count": n_halo},
        )
    )
    asm.jewelry_type = "complex_halo_ring"
    asm.category = "complex_assembly"
    asm.parameters = p
    return asm


# ---------------------------------------------------------------------------
# 2. NECKLACES, PENDANTS & CHAINS (Benchmarks I, J, K)
# ---------------------------------------------------------------------------

def build_gold_pendant(params: Dict[str, Any]) -> JewelryAssembly:
    """Benchmark I: Sculpted gold medallion pendant with raised relief rim & articulated bail."""
    p = {
        "diameter_mm": 18.0,
        "thickness_mm": 2.2,
        "bail_height_mm": 6.5,
        "bail_width_mm": 3.4,
        "metal_material": "gold_18k_yellow_polished",
        **params,
    }
    d = float(p["diameter_mm"])
    r = d / 2.0
    th = float(p["thickness_mm"])
    bh = float(p["bail_height_mm"])
    bw = float(p["bail_width_mm"])

    # Medallion disc facing +Z (hanging vertically in XY plane)
    disc = trimesh.creation.cylinder(radius=r, height=th * 0.72, sections=64)
    # Raised outer beaded/rope bezel rim
    rim = build_torus_ring(r - 0.55, th * 0.55, center=(0, 0, 0), axis="z", n_major=64, n_minor=16)
    # Raised geometric starburst relief motif on front face (+Z)
    rays = []
    for k in range(8):
        a = k * (PI / 4.0)
        ray_len = r * (0.64 if k % 2 == 0 else 0.44)
        pts = np.array([
            [0.0, 0.0, th * 0.34],
            [ray_len * math.cos(a), ray_len * math.sin(a), th * 0.34],
        ])
        rays.append(build_curved_tube(pts, [0.55, 0.24], n_radial=10, cap_ends=True, round_caps=True))
    center_boss = trimesh.creation.icosphere(subdivisions=2, radius=1.6)
    center_boss.vertices[:, 2] *= 0.48
    center_boss.apply_translation([0.0, 0.0, th * 0.34])

    medallion = csg_union([disc, rim, center_boss, *rays])

    # Connector jump ring at top of medallion (+Y)
    jump_ring = build_torus_ring(1.8, 0.55, center=(0.0, r + 1.0, 0.0), axis="z", n_major=32, n_minor=12)

    # Articulated teardrop bail oriented along X (chain passes through along X)
    bail_pts = []
    for a in np.linspace(0.0, TWO_PI, 36, endpoint=False):
        by = r + 1.6 + bh * 0.5 * (1.0 - math.cos(a))
        bz = (bw * 0.62) * math.sin(a) * (0.55 + 0.45 * (1.0 - math.cos(a)) * 0.5)
        bail_pts.append([0.0, by, bz])
    bail = build_curved_tube(np.asarray(bail_pts), 0.72, n_radial=14, closed_loop=True)

    return JewelryAssembly(
        jewelry_type="gold_pendant",
        category="necklace_chain",
        parameters=p,
        components=[
            ComponentNode("pendant_medallion", "Sculpted Relief Medallion", "medallion", str(p["metal_material"]), medallion),
            ComponentNode("pendant_jump_ring", "Connector Jump Ring", "link", str(p["metal_material"]), jump_ring, parent_id="pendant_medallion"),
            ComponentNode("pendant_bail", "Articulated Chain Bail", "bail", str(p["metal_material"]), bail, parent_id="pendant_jump_ring"),
        ],
        design_notes=["Medallion relief motif is physical raised geometry; bail accepts chains up to 3.5 mm diameter."],
    )


def build_gemstone_pendant(params: Dict[str, Any]) -> JewelryAssembly:
    """Benchmark J: Solitaire gemstone pendant with sculpted gallery basket & V-bail."""
    p = {
        "stone_diameter_mm": 7.5,
        "gemstone_cut": "pear",
        "gemstone_material": "emerald",
        "metal_material": "gold_18k_yellow_polished",
        "prong_count": 5,
        "prong_diameter_mm": 0.90,
        **params,
    }
    stone_d = float(p["stone_diameter_mm"])
    # Create gemstone oriented facing +Z (crown toward +Z, pavilion toward -Z)
    gem = create_gemstone_mesh(cut=str(p["gemstone_cut"]), diameter_mm=stone_d)
    # Build prong basket in Y-up then rotate +90 deg around X so crown points +Z!
    gem_yup = orient_gemstone_y_up(gem)
    pav_d = abs(float(gem_yup.bounds[0][1]))
    gem_yup.apply_translation([0.0, pav_d + 0.55, 0.0])
    gal_mesh, prongs = build_prong_setting_basket(
        stone_diameter_mm=stone_d,
        stone_girdle_y=pav_d + 0.55,
        gallery_base_y=0.0,
        prong_count=int(p["prong_count"]),
        prong_diameter_mm=float(p["prong_diameter_mm"]),
        stone_mesh_for_seat=gem_yup,
    )

    # Rotate +90 deg around X so +Y -> +Z (pendant faces viewer along +Z)
    rot_x = trimesh.transformations.rotation_matrix(PI / 2.0, [1, 0, 0])
    gal_mesh.apply_transform(rot_x)
    gem_yup.apply_transform(rot_x)
    for pm in prongs:
        pm.apply_transform(rot_x)

    # Tapered rabbit-ear / V-bail attached cleanly at top (+Y) of gallery
    top_y = float(gal_mesh.bounds[1][1])
    bail_pts = []
    for a in np.linspace(0.0, TWO_PI, 36, endpoint=False):
        by = top_y - 0.4 + 3.6 * (1.0 - math.cos(a))
        bz = 2.0 * math.sin(a) + 1.5
        bail_pts.append([0.0, by, bz])
    bail = build_curved_tube(np.asarray(bail_pts), 0.72, n_radial=14, closed_loop=True)

    components = [
        ComponentNode("pendant_gallery", "Pendant Gallery Basket", "gallery", str(p["metal_material"]), gal_mesh),
        *[
            ComponentNode(f"pendant_prong_{i}", f"Pendant Prong #{i}", "prong", str(p["metal_material"]), pm, parent_id="pendant_gallery")
            for i, pm in enumerate(prongs, start=1)
        ],
        ComponentNode("pendant_bail", "Suspended Chain Bail", "bail", str(p["metal_material"]), bail, parent_id="pendant_gallery"),
        ComponentNode("pendant_gemstone", f"Pendant {p['gemstone_material'].title()} ({p['gemstone_cut']})", "gemstone", str(p["gemstone_material"]), gem_yup, parent_id="pendant_gallery", castable=False),
    ]
    return JewelryAssembly(
        jewelry_type="gemstone_pendant",
        category="necklace_chain",
        parameters=p,
        components=components,
        design_notes=["Open pavilion back gallery maximizes light return."],
    )


def build_chain_assembly(params: Dict[str, Any]) -> JewelryAssembly:
    """Benchmark K: True interlocking multi-link jewelry chain (cable / figaro / curb / box) with clearance."""
    p = {
        "chain_style": "cable",  # cable | figaro | curb | box
        "link_count": 9,
        "link_length_mm": 8.0,
        "link_width_mm": 4.8,
        "wire_diameter_mm": 1.15,
        "metal_material": "gold_18k_yellow_polished",
        **params,
    }
    style = str(p["chain_style"])
    n_links = int(p["link_count"])
    L = float(p["link_length_mm"])
    W = float(p["link_width_mm"])
    wd = float(p["wire_diameter_mm"])

    components: List[ComponentNode] = []
    x_cursor = 0.0
    for k in range(n_links):
        # Figaro alternates 1 elongated link every 4th link
        cur_L = L * 1.65 if (style == "figaro" and k % 4 == 0) else L
        link = build_stadium_link(length_mm=cur_L, width_mm=W, wire_diameter_mm=wd)

        # Interlock alternating links by 90 deg (cable/figaro) or 35 deg twisted curb
        if style == "curb":
            rot = trimesh.transformations.rotation_matrix(math.radians(32.0 if k % 2 == 0 else -32.0), [1, 0, 0])
            link.apply_transform(rot)
        elif k % 2 == 1:
            rot = trimesh.transformations.rotation_matrix(PI / 2.0, [1, 0, 0])
            link.apply_transform(rot)

        link.apply_translation([x_cursor, 0.0, 0.0])
        components.append(
            ComponentNode(
                component_id=f"chain_link_{k+1}",
                name=f"{style.title()} Chain Link #{k+1}",
                component_type="link",
                material_id=str(p["metal_material"]),
                parent_id=f"chain_link_{k}" if k > 0 else None,
                mesh=link,
                parameters={"length_mm": cur_L, "width_mm": W, "wire_diameter_mm": wd},
            )
        )
        # Advance cursor preserving physical clearance between adjacent non-touching wire loops
        clearance = 0.35
        next_L = L * 1.65 if (style == "figaro" and (k + 1) % 4 == 0) else L
        step = (cur_L / 2.0 - wd - clearance) + (next_L / 2.0 - wd - clearance)
        x_cursor += max(step, wd * 1.6)

    # Center chain around X=0
    shift_x = -0.5 * (components[0].mesh.centroid[0] + components[-1].mesh.centroid[0])
    for c in components:
        c.mesh.apply_translation([shift_x, 0.0, 0.0])

    return JewelryAssembly(
        jewelry_type="chain_assembly",
        category="necklace_chain",
        parameters=p,
        components=components,
        design_notes=[
            f"{n_links} physically interlocking {style} links with 0.35 mm articulated inter-link clearance.",
            "Do NOT boolean-fuse moving chain links during castable export; preserve clearance for articulation.",
        ],
    )


# ---------------------------------------------------------------------------
# 3. BRACELETS (Benchmark L)
# ---------------------------------------------------------------------------

def build_bracelet_assembly(params: Dict[str, Any]) -> JewelryAssembly:
    """Benchmark L: Oval hinged bangle bracelet with functional box clasp & safety hinge."""
    p = {
        "wrist_major_mm": 60.0,  # Standard medium oval bangle inner major axis
        "wrist_minor_mm": 50.0,  # Inner minor axis
        "band_width_mm": 5.5,
        "band_thickness_mm": 2.6,
        "metal_material": "gold_18k_rose_polished",
        "accent_gemstone": "diamond",
        "accent_count": 5,
        **params,
    }
    a_in = float(p["wrist_major_mm"]) / 2.0
    b_in = float(p["wrist_minor_mm"]) / 2.0
    bw = float(p["band_width_mm"])
    bt = float(p["band_thickness_mm"])

    # Sweep two oval halves (upper & lower) separated by hinge at -X and box clasp at +X
    def build_oval_arc(th_start: float, th_end: float, n_seg: int = 56) -> trimesh.Trimesh:
        ths = np.linspace(th_start, th_end, n_seg)
        pts = np.column_stack([
            (a_in + bt / 2.0) * np.cos(ths),
            (b_in + bt / 2.0) * np.sin(ths),
            np.zeros(n_seg),
        ])
        # Build elliptical cross-section tube then scale Z to match band_width
        tube = build_curved_tube(pts, bt / 2.0, n_radial=16, closed_loop=False, cap_ends=True)
        tube.vertices[:, 2] *= (bw / bt)
        return tube

    upper_arc = build_oval_arc(0.06, PI - 0.06)
    lower_arc = build_oval_arc(PI + 0.06, TWO_PI - 0.06)

    # Articulated hinge knuckle barrel at (-a_in - bt/2, 0, 0)
    hinge_x = -(a_in + bt / 2.0)
    hinge_barrel = trimesh.creation.cylinder(radius=bt * 0.72, height=bw * 1.05, sections=24)
    hinge_barrel.apply_translation([hinge_x, 0.0, 0.0])

    # Box clasp housing + push-button release tongue at (+a_in + bt/2, 0, 0)
    clasp_x = a_in + bt / 2.0
    clasp_box = trimesh.creation.box(extents=[bt * 1.45, 7.5, bw * 1.15])
    clasp_box.apply_translation([clasp_x, 0.0, 0.0])
    push_btn = trimesh.creation.cylinder(radius=1.1, height=2.2, sections=16)
    push_btn.apply_transform(trimesh.transformations.rotation_matrix(PI / 2.0, [0, 1, 0]))
    push_btn.apply_translation([clasp_x + bt * 0.75, 0.0, 0.0])
    clasp_mesh = csg_union([clasp_box, push_btn])

    components = [
        ComponentNode("bangle_upper_arc", "Upper Bangle Half", "bangle", str(p["metal_material"]), upper_arc),
        ComponentNode("bangle_lower_arc", "Lower Bangle Half", "bangle", str(p["metal_material"]), lower_arc),
        ComponentNode("bangle_hinge", "Articulated Hinge Knuckle", "clasp", str(p["metal_material"]), hinge_barrel, parent_id="bangle_upper_arc"),
        ComponentNode("bangle_box_clasp", "Box Clasp & Release Button", "clasp", str(p["metal_material"]), clasp_mesh, parent_id="bangle_upper_arc"),
    ]

    # Flush-set accent stones across top of upper bangle arc
    n_acc = int(p["accent_count"])
    base_gem = orient_gemstone_y_up(create_gemstone_mesh("round_brilliant", 2.2))
    for k in range(n_acc):
        th = PI / 2.0 + (k - (n_acc - 1) / 2.0) * 0.24
        gx = (a_in + bt + 0.1) * math.cos(th)
        gy = (b_in + bt + 0.1) * math.sin(th)
        g = base_gem.copy()
        g.apply_transform(trimesh.transformations.rotation_matrix(th - PI / 2.0, [0, 0, 1]))
        g.apply_translation([gx, gy, 0.0])
        components.append(
            ComponentNode(
                component_id=f"bangle_stone_{k+1}",
                name=f"Flush Accent {p['accent_gemstone'].title()} #{k+1}",
                component_type="gemstone",
                material_id=str(p["accent_gemstone"]),
                parent_id="bangle_upper_arc",
                mesh=g,
                castable=False,
            )
        )

    return JewelryAssembly(
        jewelry_type="bracelet_assembly",
        category="bracelet",
        parameters=p,
        components=components,
        design_notes=[
            f"Oval wrist opening {p['wrist_major_mm']} x {p['wrist_minor_mm']} mm with articulated hinge & push-button box clasp."
        ],
    )


# ---------------------------------------------------------------------------
# 4. EARRINGS (Benchmark M)
# ---------------------------------------------------------------------------

def build_earring_assembly(params: Dict[str, Any]) -> JewelryAssembly:
    """Benchmark M: Hinged hoop / huggie earring pair (or stud earring) with click-in ear post."""
    p = {
        "earring_style": "hoop",  # hoop | huggie | stud
        "outer_diameter_mm": 22.0,
        "tube_width_mm": 2.8,
        "tube_thickness_mm": 2.2,
        "post_diameter_mm": 0.85,
        "metal_material": "gold_18k_yellow_polished",
        "gemstone_material": "diamond",
        "pair": True,
        **params,
    }
    style = str(p["earring_style"])
    d_out = float(p["outer_diameter_mm"])
    tw = float(p["tube_width_mm"])
    tt = float(p["tube_thickness_mm"])
    post_d = float(p["post_diameter_mm"])

    def build_single_earring(x_shift: float, suffix: str) -> List[ComponentNode]:
        nodes: List[ComponentNode] = []
        if style == "stud":
            stone_d = min(d_out * 0.3, 6.0)
            gem = orient_gemstone_y_up(create_gemstone_mesh("round_brilliant", stone_d))
            pav_d = abs(float(gem.bounds[0][1]))
            gal, prongs = build_prong_setting_basket(
                stone_diameter_mm=stone_d,
                stone_girdle_y=pav_d + 0.5,
                gallery_base_y=0.0,
                prong_count=4,
                prong_diameter_mm=0.85,
                stone_mesh_for_seat=gem,
            )
            gem.apply_translation([0.0, pav_d + 0.5, 0.0])
            post = trimesh.creation.cylinder(radius=post_d / 2.0, height=10.5, sections=16)
            post.apply_transform(trimesh.transformations.rotation_matrix(-PI / 2.0, [1, 0, 0]))
            post.apply_translation([0.0, -5.2, 0.0])
            # Rotate so stone faces +Z and post extends -Z
            rot_x = trimesh.transformations.rotation_matrix(PI / 2.0, [1, 0, 0])
            head = csg_union([gal, *prongs, post])
            head.apply_transform(rot_x)
            gem.apply_transform(rot_x)
            head.apply_translation([x_shift, 0.0, 0.0])
            gem.apply_translation([x_shift, 0.0, 0.0])
            nodes.append(ComponentNode(f"stud_head_{suffix}", f"Stud Setting & Post ({suffix})", "post", str(p["metal_material"]), head))
            nodes.append(ComponentNode(f"stud_gem_{suffix}", f"Stud Gemstone ({suffix})", "gemstone", str(p["gemstone_material"]), gem, parent_id=f"stud_head_{suffix}", castable=False))
            return nodes

        # Hoop or Huggie with hinged ear post & catch saddle
        r_mid = d_out / 2.0 - tt / 2.0
        # C-shaped hoop leaving top opening for ear post
        ths = np.linspace(PI * 0.65, TWO_PI + PI * 0.35, 72)
        pts = np.column_stack([r_mid * np.cos(ths), r_mid * np.sin(ths), np.zeros(len(ths))])
        hoop = build_curved_tube(pts, tt / 2.0, n_radial=16, closed_loop=False, cap_ends=True, round_caps=True)
        hoop.vertices[:, 2] *= (tw / tt)

        # Curved ear post spanning the top gap from back (-X, +Y) to front catch (+X, +Y)
        post_ths = np.linspace(PI * 0.66, PI * 0.34, 16)
        post_pts = np.column_stack([r_mid * np.cos(post_ths), r_mid * np.sin(post_ths), np.zeros(len(post_ths))])
        ear_post = build_curved_tube(post_pts, post_d / 2.0, n_radial=12, closed_loop=False, cap_ends=True, round_caps=True)

        # Hinge pivot cylinder at bottom of hoop (-Y)
        hinge = trimesh.creation.cylinder(radius=tt * 0.65, height=tw * 1.05, sections=18)
        hinge.apply_translation([0.0, -r_mid, 0.0])

        hoop.apply_translation([x_shift, 0.0, 0.0])
        ear_post.apply_translation([x_shift, 0.0, 0.0])
        hinge.apply_translation([x_shift, 0.0, 0.0])

        nodes.append(ComponentNode(f"hoop_body_{suffix}", f"Hoop Earring Body ({suffix})", "hoop", str(p["metal_material"]), hoop))
        nodes.append(ComponentNode(f"ear_post_{suffix}", f"Snap-In Ear Post ({suffix})", "post", str(p["metal_material"]), ear_post, parent_id=f"hoop_body_{suffix}"))
        nodes.append(ComponentNode(f"hoop_hinge_{suffix}", f"Bottom Hinge ({suffix})", "clasp", str(p["metal_material"]), hinge, parent_id=f"hoop_body_{suffix}"))
        return nodes

    components: List[ComponentNode] = []
    if p["pair"]:
        sep = d_out * 0.72
        components.extend(build_single_earring(-sep, "L"))
        components.extend(build_single_earring(sep, "R"))
    else:
        components.extend(build_single_earring(0.0, "single"))

    return JewelryAssembly(
        jewelry_type="earring_assembly",
        category="earring",
        parameters=p,
        components=components,
        design_notes=[f"Ear post diameter {post_d:.2f} mm (standard piercing gauge 20G = 0.81 mm)."],
    )


# ---------------------------------------------------------------------------
# 17. MARQUISE / NAVETTE OPENWORK FILIGREE SHIELD RING (22K Gold Lace Dome)
# ---------------------------------------------------------------------------

def build_marquise_filigree_ring(params: Dict[str, Any]) -> JewelryAssembly:
    """Ergonomic curved Marquise/Navette openwork filigree statement shield ring.

    Features ALL physical 3D geometry (zero normal-map fakes):
    - Curved ergonomic marquise/navette dome wrapping across the finger and tapering north-south
    - Continuous solid outer marquise frame with granulation/scallop edge trim
    - Dense hexagonal lattice of fused 3D openwork filigree eyelet rings (real pierced circular holes)
    - Diagonal crisscross diamond-cut gold ribs spanning the dome quadrants
    - Raised central circular cabochon boss inside a bezel cup + 8-petal openwork floral rosette
    - North & South pointed-tip teardrop leaf medallions with boolean-carved diamond-cut veins
    - Symmetrical left & right flared diamond-cut wing shoulder panels joining the open-top shank
    - Smooth comfort-fit gold shank sized accurately to target ISO/US/UK/mm finger bore
    """
    p = {
        "size_system": "us",
        "size_value": 7.0,
        "band_width_mm": 2.4,
        "band_thickness_mm": 1.25,
        "shield_length_mm": 32.0,
        "shield_width_mm": 17.2,
        "dome_height_mm": 1.9,
        "wire_diameter_mm": 0.64,
        "eyelet_outer_radius_mm": 0.84,
        "metal_material": "gold_22k_yellow_polished",
    }
    p.update(params)

    rs = parse_ring_size(p["size_system"], p["size_value"])
    r_in = rs.inner_radius_mm
    bw = float(p["band_width_mm"])
    bt = float(p["band_thickness_mm"])
    half_L = float(p["shield_length_mm"]) * 0.5
    half_W = float(p["shield_width_mm"]) * 0.5
    dome_h = float(p["dome_height_mm"])
    wire_r = max(0.26, float(p["wire_diameter_mm"]) * 0.5)
    eyelet_R = float(p["eyelet_outer_radius_mm"])
    mat_id = p["metal_material"]

    # Dome arch radius wrapping ergonomically over the finger bore
    R_arch = r_in + max(1.35, bt * 1.1)

    def marquise_half_w(zf: float) -> float:
        u = min(0.9999, abs(zf) / max(half_L, 1e-6))
        return half_W * ((1.0 - u * u) ** 0.82)

    def dome_pos(xf: float, zf: float, h_off: float = 0.0) -> np.ndarray:
        u = max(-1.0, min(1.0, zf / max(half_L, 1e-6)))
        lift = dome_h * (1.0 - u * u)
        th = xf / R_arch
        r_eff = R_arch + lift + h_off
        return np.array([r_eff * math.sin(th), r_eff * math.cos(th), zf], dtype=np.float64)

    def dome_frame(xf: float, zf: float) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        eps = 0.05
        p0 = dome_pos(xf, zf, 0.0)
        tx = dome_pos(xf + eps, zf, 0.0) - dome_pos(xf - eps, zf, 0.0)
        tz = dome_pos(xf, zf + eps, 0.0) - dome_pos(xf, zf - eps, 0.0)
        tx = tx / max(np.linalg.norm(tx), 1e-12)
        tz = tz / max(np.linalg.norm(tz), 1e-12)
        # Ensure right-handed outward normal (+Y at top: tz x tx -> +Y since tz=(0,0,1), tx=(1,0,0) => (0,1,0))
        n = np.cross(tz, tx)
        n = n / max(np.linalg.norm(n), 1e-12)
        tz = np.cross(tx, n)
        tz = tz / max(np.linalg.norm(tz), 1e-12)
        return p0, tx, tz, n

    def make_dome_patch_solid(
        x_grid: np.ndarray,
        z_grid: np.ndarray,
        h_bottom: float,
        h_top: float,
    ) -> trimesh.Trimesh:
        """Build a guaranteed watertight curved 3D shell slab over a structured (nu, nv) parameter grid."""
        nu, nv = x_grid.shape
        top_v = np.zeros((nu, nv, 3), dtype=np.float64)
        bot_v = np.zeros((nu, nv, 3), dtype=np.float64)
        for i in range(nu):
            for j in range(nv):
                top_v[i, j] = dome_pos(float(x_grid[i, j]), float(z_grid[i, j]), h_top)
                bot_v[i, j] = dome_pos(float(x_grid[i, j]), float(z_grid[i, j]), h_bottom)

        n_surf = nu * nv
        verts = np.vstack([top_v.reshape(-1, 3), bot_v.reshape(-1, 3)])
        faces: List[List[int]] = []

        def tid(i: int, j: int) -> int:
            return i * nv + j

        def bid(i: int, j: int) -> int:
            return n_surf + i * nv + j

        # Top & bottom faces
        for i in range(nu - 1):
            for j in range(nv - 1):
                faces.append([tid(i, j), tid(i + 1, j), tid(i + 1, j + 1)])
                faces.append([tid(i, j), tid(i + 1, j + 1), tid(i, j + 1)])
                faces.append([bid(i, j), bid(i + 1, j + 1), bid(i + 1, j)])
                faces.append([bid(i, j), bid(i, j + 1), bid(i + 1, j + 1)])

        # 4 boundary walls
        for i in range(nu - 1):
            # j = 0 edge
            faces.append([tid(i, 0), bid(i, 0), bid(i + 1, 0)])
            faces.append([tid(i, 0), bid(i + 1, 0), tid(i + 1, 0)])
            # j = nv - 1 edge
            faces.append([tid(i, nv - 1), tid(i + 1, nv - 1), bid(i + 1, nv - 1)])
            faces.append([tid(i, nv - 1), bid(i + 1, nv - 1), bid(i, nv - 1)])
        for j in range(nv - 1):
            # i = 0 edge
            faces.append([tid(0, j), tid(0, j + 1), bid(0, j + 1)])
            faces.append([tid(0, j), bid(0, j + 1), bid(0, j)])
            # i = nu - 1 edge
            faces.append([tid(nu - 1, j), bid(nu - 1, j), bid(nu - 1, j + 1)])
            faces.append([tid(nu - 1, j), bid(nu - 1, j + 1), tid(nu - 1, j + 1)])

        m = trimesh.Trimesh(vertices=verts, faces=np.asarray(faces, dtype=np.int64), process=True)
        if m.volume < 0:
            m.invert()
        trimesh.repair.fix_normals(m)
        return m

    def make_dome_torus(xf: float, zf: float, maj_r: float, min_r: float, n_maj: int = 14, n_min: int = 8, h_off: float = 0.0) -> trimesh.Trimesh:
        """Create a 3D gold eyelet ring lying flush on the curved dome surface."""
        p0, tx, tz, n = dome_frame(xf, zf)
        base = trimesh.creation.torus(major_radius=maj_r, minor_radius=min_r, major_sections=n_maj, minor_sections=n_min)
        # Torus lies in XY with hole along Z -> map local (X->tx, Y->tz, Z->n)
        T = np.eye(4)
        T[:3, 0] = tx
        T[:3, 1] = tz
        T[:3, 2] = n
        T[:3, 3] = p0 + n * h_off
        base.apply_transform(T)
        if base.volume < 0:
            base.invert()
        return base

    shank_parts: List[trimesh.Trimesh] = []
    shield_parts: List[trimesh.Trimesh] = []
    rosette_parts: List[trimesh.Trimesh] = []

    # 1. OPEN-TOP COMFORT-FIT RING SHANK (sweeping from left wing waist around bottom to right wing waist)
    # In XY plane, +Y is theta = pi/2. Left wing waist is around theta = pi/2 + th_edge, right is pi/2 - th_edge.
    th_edge = (half_W * 0.92) / R_arch
    th_start = PI * 0.5 + th_edge * 0.78   # penetrates deeply into left wing shoulder bridge
    th_end = PI * 2.5 - th_edge * 0.78     # sweeps counter-clockwise around bottom (-Y) to right wing shoulder
    n_shank = 72
    thetas = np.linspace(th_start, th_end, n_shank)
    # Build smooth elliptical-profile comfort-fit arc by sweeping custom cross-section
    from jewelforge.cad.primitives import _profile_section_2d
    sec = _profile_section_2d("comfort_fit", 1.0, 1.0, n_pts=18)
    area2d = 0.5 * np.sum(sec[:, 0] * np.roll(sec[:, 1], -1) - np.roll(sec[:, 0], -1) * sec[:, 1])
    if area2d < 0:
        sec = sec[::-1].copy()
    n_prof = len(sec)
    s_verts = np.zeros((n_shank * n_prof + 2, 3), dtype=np.float64)
    for i, th in enumerate(thetas):
        # Flare width & sweep radially outward slightly into the curved marquise wing shoulders
        t_norm = i / (n_shank - 1)  # 0 at left wing, 0.5 at bottom, 1 at right wing
        shoulder_flare = max(0.0, (abs(t_norm - 0.5) * 2.0 - 0.52) / 0.48) ** 1.4
        w_loc = bw + 1.8 * shoulder_flare
        t_loc = bt + 0.35 * shoulder_flare
        dr_lift = (dome_h + 0.55) * (shoulder_flare ** 1.35)
        ct, st = math.cos(th), math.sin(th)
        r_vals = r_in + dr_lift + sec[:, 0] * t_loc
        z_vals = sec[:, 1] * w_loc
        off = i * n_prof
        s_verts[off : off + n_prof, 0] = r_vals * ct
        s_verts[off : off + n_prof, 1] = r_vals * st
        s_verts[off : off + n_prof, 2] = z_vals
    s_verts[-2] = np.mean(s_verts[0:n_prof], axis=0)
    s_verts[-1] = np.mean(s_verts[(n_shank - 1) * n_prof : n_shank * n_prof], axis=0)
    s_faces: List[List[int]] = []
    for i in range(n_shank - 1):
        o0, o1 = i * n_prof, (i + 1) * n_prof
        for j in range(n_prof):
            jn = (j + 1) % n_prof
            s_faces.append([o0 + j, o1 + j, o1 + jn])
            s_faces.append([o0 + j, o1 + jn, o0 + jn])
    c_start, c_end = n_shank * n_prof, n_shank * n_prof + 1
    for j in range(n_prof):
        jn = (j + 1) % n_prof
        s_faces.append([c_start, jn, j])
        o_last = (n_shank - 1) * n_prof
        s_faces.append([c_end, o_last + j, o_last + jn])
    shank_mesh = trimesh.Trimesh(vertices=s_verts, faces=np.asarray(s_faces, dtype=np.int64), process=True)
    if shank_mesh.volume < 0:
        shank_mesh.invert()
    trimesh.repair.fix_normals(shank_mesh)
    shank_parts.append(shank_mesh)

    # 2. CONTINUOUS OUTER MARQUISE BORDER FRAME + SCALLOP BEADING
    n_edge = 56
    z_up = np.linspace(-half_L * 0.995, half_L * 0.995, n_edge)
    right_pts = [dome_pos(marquise_half_w(z), z, 0.0) for z in z_up]
    left_pts = [dome_pos(-marquise_half_w(z), z, 0.0) for z in z_up[::-1]]
    rim_loop = np.asarray(right_pts[:-1] + left_pts[:-1], dtype=np.float64)
    shield_parts.append(build_curved_tube(rim_loop, radii=max(0.42, wire_r * 1.32), n_radial=12, closed_loop=True))

    # Inner reinforcement border rail just inside the rim for extra filigree crispness
    right_in = [dome_pos(marquise_half_w(z) * 0.91, z * 0.94, 0.0) for z in z_up[2:-2]]
    left_in = [dome_pos(-marquise_half_w(z) * 0.91, z * 0.94, 0.0) for z in z_up[2:-2][::-1]]
    inner_loop = np.asarray(right_in + left_in, dtype=np.float64)
    shield_parts.append(build_curved_tube(inner_loop, radii=max(0.28, wire_r * 0.90), n_radial=10, closed_loop=True))

    # 3. SYMMETRICAL LEFT & RIGHT FLARED DIAMOND-CUT WING SHOULDER PANELS
    # Connect shank smoothly into the marquise waist, with diamond-cut X facets & beaded edge trim
    for side in (-1.0, 1.0):
        nu, nv = 10, 10
        xg = np.zeros((nu, nv))
        zg = np.zeros((nu, nv))
        for i in range(nu):
            s = i / (nu - 1)  # 0 at shank join (outer edge) -> 1 inside marquise waist
            xf_val = side * (half_W * (1.06 - 0.28 * s))
            # Fan flares gracefully from narrow shank width (1.45mm half-w) to marquise waist (3.9mm half-w)
            z_span = 1.45 + 2.45 * (s ** 0.85)
            for j in range(nv):
                t = -1.0 + 2.0 * j / (nv - 1)
                xg[i, j] = xf_val
                zg[i, j] = t * z_span
        wing_plate = make_dome_patch_solid(xg, zg, h_bottom=-0.52, h_top=0.41)

        # Carve diamond-cut diagonal X bright-cut grooves into each wing panel
        cutters_w: List[trimesh.Trimesh] = []
        for diag_sign in (-1.0, 1.0):
            pts_c = []
            for k in range(10):
                a = k / 9.0
                xf_c = side * (half_W * (1.03 - 0.22 * a))
                zf_c = diag_sign * (-2.3 + 4.6 * a)
                pts_c.append(dome_pos(xf_c, zf_c, 0.43))
            cutters_w.append(build_curved_tube(np.asarray(pts_c), radii=0.26, n_radial=6, closed_loop=False))
        wing_carved = csg_difference(wing_plate, cutters_w)
        shank_parts.append(wing_carved)

        # Raised beaded wing edge wires
        for z_sign in (-1.0, 1.0):
            edge_pts = []
            for k in range(12):
                s = k / 11.0
                xf_e = side * (half_W * (1.06 - 0.28 * s))
                zf_e = z_sign * (1.45 + 2.45 * (s ** 0.85))
                edge_pts.append(dome_pos(xf_e, zf_e, 0.10))
            shank_parts.append(build_curved_tube(np.asarray(edge_pts), radii=0.32, n_radial=8, closed_loop=False))

    # 4. NORTH & SOUTH POINTED TIP TEARDROP LEAF MEDALLIONS (with diamond-cut leaf veins!)
    for z_dir in (-1.0, 1.0):
        nu, nv = 12, 10
        xg = np.zeros((nu, nv))
        zg = np.zeros((nu, nv))
        z0 = z_dir * (half_L * 0.65)
        z1 = z_dir * (half_L * 0.985)
        for i in range(nu):
            s = i / (nu - 1)
            zv = z0 + (z1 - z0) * s
            # Teardrop contour inside marquise tip
            mw = max(0.32, marquise_half_w(zv) * 0.92)
            # Round bottom of teardrop near z0
            if s < 0.25:
                mw *= math.sin((s / 0.25) * (PI * 0.5)) * 0.55 + 0.45
            for j in range(nv):
                t = -1.0 + 2.0 * j / (nv - 1)
                xg[i, j] = t * mw
                zg[i, j] = zv
        tip_plate = make_dome_patch_solid(xg, zg, h_bottom=-0.38, h_top=0.52)

        # Carve diamond-cut central leaf vein & chevron V-flutes
        tip_cutters: List[trimesh.Trimesh] = []
        vein_pts = [dome_pos(0.0, z0 + (z1 - z0) * (0.14 + 0.72 * k / 8.0), 0.55) for k in range(9)]
        tip_cutters.append(build_curved_tube(np.asarray(vein_pts), radii=0.28, n_radial=6, closed_loop=False))
        for chev in (0.30, 0.52):
            zc_base = z0 + (z1 - z0) * chev
            zc_tip = z0 + (z1 - z0) * (chev + 0.22)
            for sgn in (-1.0, 1.0):
                p_a = dome_pos(0.0, zc_base, 0.55)
                p_b = dome_pos(sgn * marquise_half_w(zc_tip) * 0.62, zc_tip, 0.55)
                tip_cutters.append(build_curved_tube(np.asarray([p_a, p_b]), radii=0.24, n_radial=6, closed_loop=False))
        shield_parts.append(csg_difference(tip_plate, tip_cutters))

        # Raised rim wire framing the teardrop tip medallion
        rim_tip_pts = []
        for k in range(12):
            s = k / 11.0
            zv = z0 + (z1 - z0) * s
            mw = max(0.28, marquise_half_w(zv) * 0.92)
            if s < 0.25:
                mw *= math.sin((s / 0.25) * (PI * 0.5)) * 0.55 + 0.45
            rim_tip_pts.append(dome_pos(mw, zv, 0.36))
        for k in range(11, -1, -1):
            s = k / 11.0
            zv = z0 + (z1 - z0) * s
            mw = max(0.28, marquise_half_w(zv) * 0.92)
            if s < 0.25:
                mw *= math.sin((s / 0.25) * (PI * 0.5)) * 0.55 + 0.45
            rim_tip_pts.append(dome_pos(-mw, zv, 0.36))
        shield_parts.append(build_curved_tube(np.asarray(rim_tip_pts), radii=0.30, n_radial=8, closed_loop=True))

    # 5. CENTRAL RAISED CIRCULAR CABOCHON BOSS + 8-PETAL FLORAL FILIGREE ROSETTE
    rosette_r = min(4.35, half_W * 0.52)
    p_ctr, tx_c, tz_c, n_c = dome_frame(0.0, 0.0)
    T_ctr = np.eye(4)
    T_ctr[:3, 0], T_ctr[:3, 1], T_ctr[:3, 2], T_ctr[:3, 3] = tx_c, tz_c, n_c, p_ctr

    # Outer floral rosette structural ring
    rosette_ring_pts = [
        dome_pos(rosette_r * math.cos(a), rosette_r * math.sin(a), 0.14)
        for a in np.linspace(0.0, TWO_PI, 36, endpoint=False)
    ]
    rosette_parts.append(build_curved_tube(np.asarray(rosette_ring_pts), radii=0.36, n_radial=10, closed_loop=True))

    # Central raised bezel collar + domed gold cabochon button (characteristic circular eye in photo)
    bezel_ring = make_dome_torus(0.0, 0.0, maj_r=1.58, min_r=0.44, n_maj=24, n_min=10, h_off=0.72)
    rosette_parts.append(bezel_ring)
    # Recessed cup floor + subtle domed cabochon boss inside bezel
    boss_cyl = trimesh.creation.cylinder(radius=1.55, height=1.05, sections=24)
    boss_cyl.apply_translation([0.0, 0.0, 0.22])
    boss_cyl.apply_transform(T_ctr)
    rosette_parts.append(boss_cyl)
    boss_dome = trimesh.creation.icosphere(subdivisions=2, radius=1.18)
    boss_dome.apply_scale([1.0, 1.0, 0.55])
    boss_dome.apply_translation([0.0, 0.0, 0.65])
    boss_dome.apply_transform(T_ctr)
    rosette_parts.append(boss_dome)

    # 8 delicate openwork floral filigree petal loops radiating from bezel to rosette ring
    n_petals = 8
    for k in range(n_petals):
        a0 = k * TWO_PI / n_petals
        petal_pts = []
        for s in np.linspace(0.0, TWO_PI, 18, endpoint=False):
            # Teardrop/oval petal loop spanning r=1.45 to r=rosette_r
            rad_local = 1.45 + (rosette_r - 1.45) * (0.5 - 0.5 * math.cos(s))
            ang_local = a0 + 0.30 * math.sin(s) * (0.4 + 0.6 * (0.5 - 0.5 * math.cos(s)))
            lift_p = 0.25 + 0.30 * (1.0 - (rad_local - 1.45) / max(rosette_r - 1.45, 0.1))
            petal_pts.append(dome_pos(rad_local * math.cos(ang_local), rad_local * math.sin(ang_local), lift_p))
        rosette_parts.append(build_curved_tube(np.asarray(petal_pts), radii=0.30, n_radial=8, closed_loop=True))
        # Granulation gold bead at outer petal crest
        bx = (rosette_r - 0.15) * math.cos(a0)
        bz = (rosette_r - 0.15) * math.sin(a0)
        bead = trimesh.creation.icosphere(subdivisions=1, radius=0.40)
        bead.apply_translation(dome_pos(bx, bz, 0.36))
        rosette_parts.append(bead)

    # 6. DIAGONAL CRISSCROSS DIAMOND-CUT GOLD RIBS (signature gleaming diagonal bars across the dome)
    rib_spacing = 3.25
    slope = 0.78
    for sign in (-1.0, 1.0):
        for offset in np.arange(-16.0, 16.5, rib_spacing):
            # Line: xf = sign * slope * zf + offset -> sample segments inside marquise outside rosette & tip plates
            z_samples = np.linspace(-half_L * 0.72, half_L * 0.72, 64)
            seg_pts: List[np.ndarray] = []
            for zf in z_samples:
                xf = sign * slope * zf + offset
                hw = marquise_half_w(zf)
                inside_marquise = abs(xf) <= hw * 1.01
                outside_rosette = (xf * xf + zf * zf) >= ((rosette_r - 0.25) ** 2)
                if inside_marquise and outside_rosette:
                    seg_pts.append(dome_pos(xf, zf, 0.18))
                else:
                    if len(seg_pts) >= 3:
                        shield_parts.append(build_curved_tube(np.asarray(seg_pts), radii=0.32, n_radial=6, closed_loop=False))
                    seg_pts = []
            if len(seg_pts) >= 3:
                shield_parts.append(build_curved_tube(np.asarray(seg_pts), radii=0.32, n_radial=6, closed_loop=False))

    # 7. DENSE OPENWORK FILIGREE EYELET LACE LATTICE (real pierced circular gold rings!)
    # Hexagonal lattice spacing so adjacent rings gently fuse (~0.18 mm overlap) into continuous lace
    dx = eyelet_R * 2.04
    dz = eyelet_R * 1.78
    z_lim = half_L * 0.67
    row_idx = 0
    zf = -z_lim
    while zf <= z_lim + 1e-6:
        hw = marquise_half_w(zf)
        x_shift = (dx * 0.5) if (row_idx % 2 == 1) else 0.0
        n_cols = int(math.ceil(hw / dx)) + 1
        for col in range(-n_cols, n_cols + 1):
            xf = col * dx + x_shift
            # Must sit inside marquise rim (with slight overlap into rim to guarantee structural fusion)
            if abs(xf) + eyelet_R * 0.55 > hw:
                continue
            # Exclude central rosette interior so floral medallion stays open & proud
            r_ctr = math.hypot(xf, zf)
            if r_ctr < rosette_r + eyelet_R * 0.42:
                continue
            shield_parts.append(make_dome_torus(xf, zf, maj_r=eyelet_R, min_r=wire_r, n_maj=12, n_min=6, h_off=0.0))
        zf += dz
        row_idx += 1

    # 8. BUILD 3 CLEAN WATERTIGHT EDITABLE COMPONENT NODES (WHOSE CASTABLE UNION IS 1 SINGLE SOLID)
    shank_solid = csg_union(shank_parts)
    shield_solid = csg_union(shield_parts)
    rosette_solid = csg_union(rosette_parts)

    # Keep only connected body on shield if any single eyelet sat detached near a corner
    s_bodies = shield_solid.split(only_watertight=False)
    if len(s_bodies) > 1:
        s_bodies.sort(key=lambda m: abs(float(m.volume)), reverse=True)
        shield_solid = s_bodies[0]

    return JewelryAssembly(
        jewelry_type="marquise_filigree_ring",
        category="ring",
        parameters=p,
        ring_size=rs,
        components=[
            ComponentNode(
                component_id="shank_and_wing_shoulders",
                name="Comfort-Fit Shank & Diamond-Cut Wing Shoulders",
                component_type="shank",
                material_id=mat_id,
                mesh=shank_solid,
                parameters={
                    "band_width_mm": bw,
                    "band_thickness_mm": bt,
                    "inner_diameter_mm": rs.inner_diameter_mm,
                },
            ),
            ComponentNode(
                component_id="marquise_openwork_shield",
                name="Marquise Filigree Lace Dome, Diagonal Ribs & Carved Tip Leaves",
                component_type="filigree",
                material_id=mat_id,
                mesh=shield_solid,
                parent_id="shank_and_wing_shoulders",
                parameters={
                    "shield_length_mm": p["shield_length_mm"],
                    "shield_width_mm": p["shield_width_mm"],
                    "wire_diameter_mm": p["wire_diameter_mm"],
                    "eyelet_outer_radius_mm": p["eyelet_outer_radius_mm"],
                },
            ),
            ComponentNode(
                component_id="center_floral_rosette",
                name="Central Cabochon Boss & 8-Petal Floral Filigree Rosette",
                component_type="medallion",
                material_id=mat_id,
                mesh=rosette_solid,
                parent_id="marquise_openwork_shield",
                parameters={
                    "rosette_radius_mm": round(rosette_r, 3),
                    "petals": n_petals,
                },
            ),
        ],
        design_notes=[
            "Real physical 3D openwork filigree eyelet lattice, diagonal diamond-cut ribs, 8-petal floral rosette, and teardrop leaf tip medallions — zero fake normal maps.",
            "Open-top curved marquise shield fused to flared diamond-cut wing shoulders and comfort-fit shank for ergonomic wear and unobstructed light transmission through lace perforations.",
            "Fine filigree wire (0.64 mm nominal) requires careful resin support placement and investment casting sprue strategy.",
        ],
    )


# ---------------------------------------------------------------------------
# REGISTRY, DISPATCH & NON-UNIFORM RING RESIZING ENGINE (Section 8)
# ---------------------------------------------------------------------------

BUILDERS = {
    "plain_band": build_plain_band,
    "solitaire_ring": build_solitaire_ring,
    "multi_stone_ring": build_multi_stone_ring,
    "engraved_ring": build_engraved_ring,
    "filigree_ring": build_filigree_ring,
    "marquise_filigree_ring": build_marquise_filigree_ring,
    "pave_ring": build_pave_ring,
    "eternity_band": build_eternity_band,
    "signet_ring": build_signet_ring,
    "gold_pendant": build_gold_pendant,
    "gemstone_pendant": build_gemstone_pendant,
    "chain_assembly": build_chain_assembly,
    "bracelet_assembly": build_bracelet_assembly,
    "earring_assembly": build_earring_assembly,
    "complex_halo_ring": build_complex_halo_ring,
    "mixed_metal_ring": build_mixed_metal_ring,
    "micro_detail_ring": build_micro_detail_ring,
}

RING_TYPES = {
    "plain_band", "solitaire_ring", "multi_stone_ring", "engraved_ring",
    "filigree_ring", "marquise_filigree_ring", "pave_ring", "eternity_band",
    "signet_ring", "complex_halo_ring", "mixed_metal_ring", "micro_detail_ring",
}


def build_jewelry_assembly(jewelry_type: str, params: Optional[Dict[str, Any]] = None) -> JewelryAssembly:
    jtype = jewelry_type.strip().lower()
    if jtype not in BUILDERS:
        raise ValueError(f"Unknown jewelry_type '{jewelry_type}'. Available: {sorted(BUILDERS.keys())}")
    return BUILDERS[jtype](copy.deepcopy(params or {}))


def resize_ring_assembly(
    jewelry_type: str,
    original_params: Dict[str, Any],
    target_system: str,
    target_value: str | float,
) -> Tuple[JewelryAssembly, Dict[str, Any]]:
    """Non-uniform parametric ring resizer (Section 8).

    Rebuilds the shank at exact target ISO/US/UK/mm bore while preserving gemstone
    diameter, facet geometry, prong dimensions, gallery proportions, and band profile.
    """
    if jewelry_type not in RING_TYPES:
        raise ValueError(f"'{jewelry_type}' is not a ring type and cannot be ring-resized.")

    orig_asm = build_jewelry_assembly(jewelry_type, original_params)
    assert orig_asm.ring_size is not None
    orig_size = orig_asm.ring_size
    target_size = parse_ring_size(target_system, target_value)

    new_params = copy.deepcopy(orig_asm.parameters)
    new_params["size_system"] = target_system
    new_params["size_value"] = target_value
    resized_asm = build_jewelry_assembly(jewelry_type, new_params)

    # Measure actual inner bore before/after & verify gemstone invariance!
    report = compute_resize_report(
        original=orig_size,
        target=target_size,
        band_width_mm=float(new_params.get("band_width_mm", 2.4)),
        band_thickness_mm=float(new_params.get("band_thickness_mm", 1.85)),
        stone_diameter_mm=float(new_params["stone_diameter_mm"]) if "stone_diameter_mm" in new_params else None,
        prong_diameter_mm=float(new_params["prong_diameter_mm"]) if "prong_diameter_mm" in new_params else None,
        style="eternity" if jewelry_type == "eternity_band" else "solitaire",
    )

    # Objective geometry verification: compare center stone bounding extents before vs after
    orig_gems = orig_asm.get_gemstone_components()
    new_gems = resized_asm.get_gemstone_components()
    if orig_gems and new_gems:
        orig_ext = orig_gems[0].mesh.extents
        new_ext = new_gems[0].mesh.extents
        max_stone_delta = float(np.max(np.abs(orig_ext - new_ext)))
        report["verified_gemstone_invariance_max_delta_mm"] = round(max_stone_delta, 6)
        report["gemstone_preserved_exact"] = max_stone_delta < 1e-4

    # Measure outer X span delta (should match delta_inner_diameter_mm within tolerance!)
    orig_shank_x = float(orig_asm.components[0].mesh.extents[0])
    new_shank_x = float(resized_asm.components[0].mesh.extents[0])
    actual_delta_d = new_shank_x - orig_shank_x
    report["measured_shank_outer_x_before_mm"] = round(orig_shank_x, 4)
    report["measured_shank_outer_x_after_mm"] = round(new_shank_x, 4)
    report["measured_diameter_delta_mm"] = round(actual_delta_d, 4)
    report["diameter_delta_error_mm"] = round(abs(actual_delta_d - report["delta_inner_diameter_mm"]), 4)

    return resized_asm, report


def generate_ring_size_family(
    jewelry_type: str,
    base_params: Dict[str, Any],
    size_system: str = "us",
    sizes: List[float | str] | None = None,
) -> List[Dict[str, Any]]:
    """Generate a verified family of ring sizes from one parametric design."""
    if sizes is None:
        sizes = [5.0, 6.0, 7.0, 8.0, 9.0, 10.0]
    family = []
    for sz in sizes:
        asm, rep = resize_ring_assembly(jewelry_type, base_params, size_system, sz)
        metal_vol = sum(abs(float(c.mesh.volume)) for c in asm.get_metal_components())
        family.append({
            "size_system": size_system,
            "size_value": sz,
            "ring_size": asm.ring_size.to_dict() if asm.ring_size else None,
            "metal_volume_mm3": round(metal_vol, 3),
            "component_count": len(asm.components),
            "diameter_delta_error_mm": rep["diameter_delta_error_mm"],
            "gemstone_preserved_exact": rep.get("gemstone_preserved_exact", True),
            "assembly": asm,
        })
    return family
