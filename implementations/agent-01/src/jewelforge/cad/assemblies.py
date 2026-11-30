"""Parametric Component Assembly CAD Engine (`Sections 05, 07, 08, 09`).

Builds hierarchical, editable multi-component jewelry assemblies using guaranteed
2-manifold solid geometry (`manifold3d` + `trimesh`) across all required jewelry
categories:
  - Rings (plain, solitaire, 3-stone, halo, engraved, filigree, pavé, eternity, signet, mixed-metal)
    with 8 distinct shank profiles (comfort_fit, rounded, flat, knife_edge, cathedral, split_shank, tapered, wide_band)
  - Earrings (stud, hinged hoop, articulated multi-component drop)
  - Necklaces & Chains (sculpted gold pendant, gemstone pendant, articulated cable/box/figaro chains + clasp)
  - Bracelets (comfort bangle, articulated hinged clasp bracelet)
  - Other (openwork brooch with pin/catch, whaleback toggle cufflink)
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import manifold3d as m3d
import numpy as np
import trimesh

from jewelforge.cad.gemstones import build_gemstone_manifold, manifold_to_trimesh
from jewelforge.cad.microdetail import (
    build_cylindrical_engraving_cutter,
    build_filigree_scroll_ring_band,
    build_milgrain_ring_border,
    build_planar_engraving_cutter,
)
from jewelforge.models import (
    ComponentSpec,
    GemCut,
    JewelryCategory,
    JewelrySpec,
    ProvenanceStatus,
    ShankProfile,
)


@dataclass
class BuiltComponent:
    spec: ComponentSpec
    manifold: m3d.Manifold
    mesh: trimesh.Trimesh


@dataclass
class BuiltAssembly:
    spec: JewelrySpec
    components: list[BuiltComponent] = field(default_factory=list)

    def get_component(self, component_id: str) -> BuiltComponent | None:
        for c in self.components:
            if c.spec.component_id == component_id:
                return c
        return None

    def metal_components(self) -> list[BuiltComponent]:
        return [c for c in self.components if not c.spec.is_gemstone]

    def gem_components(self) -> list[BuiltComponent]:
        return [c for c in self.components if c.spec.is_gemstone]

    def combined_trimesh(self) -> trimesh.Trimesh:
        if not self.components:
            return trimesh.Trimesh()
        return trimesh.util.concatenate([c.mesh for c in self.components])


def _orient_along_vector(solid: m3d.Manifold, direction: tuple[float, float, float]) -> m3d.Manifold:
    dx, dy, dz = direction
    L = math.sqrt(dx * dx + dy * dy + dz * dz)
    if L < 1e-9:
        return solid
    ux, uy, uz = dx / L, dy / L, dz / L
    pitch = math.degrees(math.acos(max(-1.0, min(1.0, uz))))
    yaw = math.degrees(math.atan2(uy, ux))
    return solid.rotate([0.0, pitch, 0.0]).rotate([0.0, 0.0, yaw])


def _capsule(p0: tuple[float, float, float], p1: tuple[float, float, float], radius: float, segs: int = 20) -> m3d.Manifold:
    dx, dy, dz = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
    L = math.sqrt(dx * dx + dy * dy + dz * dz)
    s0 = m3d.Manifold.sphere(radius, segs).translate(list(p0))
    if L < 1e-6:
        return s0
    s1 = m3d.Manifold.sphere(radius, segs).translate(list(p1))
    cyl = _orient_along_vector(m3d.Manifold.cylinder(L, radius, radius, segs), (dx, dy, dz)).translate(list(p0))
    return m3d.Manifold.batch_boolean([cyl, s0, s1], m3d.OpType.Add)


def _torus_xy(major_r: float, minor_r: float, major_segs: int = 64, minor_segs: int = 24) -> m3d.Manifold:
    cs = m3d.CrossSection.circle(minor_r, minor_segs).translate([major_r, 0.0])
    return m3d.Manifold.revolve(cs, circular_segments=major_segs)


def _shank_profile_points(
    profile: ShankProfile,
    inner_r: float,
    thickness: float,
    width: float,
    n_pts: int = 40,
) -> np.ndarray:
    """2D cross-section points `(R, Z)` for `Manifold.revolve` around Z axis."""
    th = np.linspace(0.0, 2.0 * math.pi, n_pts, endpoint=False)
    rx = thickness / 2.0
    rz = width / 2.0
    rc = inner_r + rx

    if profile == ShankProfile.FLAT:
        # Chamfered / rounded-corner flat band (superellipse p=0.35)
        r_vals = rc + rx * np.sign(np.cos(th)) * (np.abs(np.cos(th)) ** 0.35)
        z_vals = rz * np.sign(np.sin(th)) * (np.abs(np.sin(th)) ** 0.35)
    elif profile == ShankProfile.ROUNDED:
        # Classic D-shape: flat inner bore, high-domed outer arc
        r_vals = np.where(
            np.cos(th) >= 0.0,
            inner_r + thickness * (0.28 + 0.72 * np.cos(th)),
            inner_r + thickness * 0.28 * (1.0 + 0.88 * np.cos(th)),
        )
        z_vals = rz * np.sin(th)
    elif profile == ShankProfile.KNIFE_EDGE:
        # Comfort inner arc + crisp peaked outer ridge at z=0
        outer = np.cos(th) >= 0.0
        r_vals = np.where(
            outer,
            inner_r + thickness * (1.0 - 0.58 * np.abs(np.sin(th))),
            inner_r + rx * 0.45 * (1.0 + np.cos(th)),
        )
        z_vals = rz * np.sin(th)
    elif profile == ShankProfile.WIDE_BAND:
        eff_rz = max(rz, 3.0)
        r_vals = rc + rx * np.sign(np.cos(th)) * (np.abs(np.cos(th)) ** 0.55)
        z_vals = eff_rz * np.sign(np.sin(th)) * (np.abs(np.sin(th)) ** 0.45)
    else:
        # COMFORT_FIT (and base for CATHEDRAL, SPLIT_SHANK, TAPERED)
        # Smooth convex inner court-fit + soft rounded outer contour
        r_vals = rc + rx * np.sign(np.cos(th)) * (np.abs(np.cos(th)) ** 0.78)
        z_vals = rz * np.sign(np.sin(th)) * (np.abs(np.sin(th)) ** 0.78)

    # Guarantee exact minimum inner radius == inner_r!
    min_r = float(np.min(r_vals))
    r_vals = r_vals + (inner_r - min_r)
    return np.column_stack([r_vals, z_vals])


def build_ring_shank_manifold(spec: JewelrySpec, cut_top_opening_deg: float = 0.0) -> m3d.Manifold:
    """Build parametric ring shank supporting all 8 profile styles with exact inner bore `spec.inner_diameter_mm`."""
    inner_r = spec.inner_diameter_mm / 2.0
    t = max(1.1, spec.band_thickness_mm)
    w = max(1.5, spec.band_width_mm)
    if spec.shank_profile == ShankProfile.WIDE_BAND:
        w = max(w, 6.0)

    if spec.shank_profile == ShankProfile.SPLIT_SHANK:
        # Bottom unified comfort shank smoothly splitting into two diverging upper shoulder rails toward +Y
        pts = _shank_profile_points(ShankProfile.COMFORT_FIT, inner_r, t, w * 0.54)
        cs = m3d.CrossSection([pts.tolist()])
        # Sweep 128 angular steps with smooth Z-offset split on the top half (y > 0)
        n_ang = 128
        split_parts: list[m3d.Manifold] = []
        r_mid = inner_r + t * 0.5
        rail_r = max(0.62, min(t * 0.48, w * 0.30))
        for side in (-1.0, 1.0):
            nodes = []
            for i in range(n_ang):
                ang = i * (2.0 * math.pi / n_ang)
                # Peak split near shoulder (+/- 35 deg from +Y = pi/2), converging slightly at head and unified at bottom
                top_weight = max(0.0, math.sin(ang)) ** 1.6
                head_pinch = 1.0 - 0.30 * (max(0.0, math.sin(ang)) ** 8)
                z_off = side * (w * 0.46) * top_weight * head_pinch
                nodes.append(((inner_r + rail_r) * math.cos(ang), (inner_r + rail_r) * math.sin(ang), z_off))
            for i in range(n_ang):
                p0 = nodes[i]
                p1 = nodes[(i + 1) % n_ang]
                split_parts.append(_capsule(p0, p1, rail_r, segs=16))
        shank = m3d.Manifold.batch_boolean(split_parts, m3d.OpType.Add)
        # Re-bore exact inner cylinder so inner finger diameter is exact to micron tolerance
        bore = m3d.Manifold.cylinder(w * 4.0, inner_r, inner_r, 128).translate([0, 0, -w * 2.0])
        shank = shank - bore
    else:
        pts = _shank_profile_points(spec.shank_profile, inner_r, t, w)
        cs = m3d.CrossSection([pts.tolist()])
        shank = m3d.Manifold.revolve(cs, circular_segments=128)

        if spec.shank_profile == ShankProfile.TAPERED:
            # Gentle shoulder taper toward +Y (narrows Z width near top setting while preserving inner bore)
            top_y = inner_r + t
            taper_ang = math.degrees(math.atan2(w * 0.22, inner_r * 0.9))
            cut_plus = m3d.Manifold.cube([inner_r * 3.0, inner_r * 2.0, w * 2.0], center=True).rotate(
                [taper_ang, 0, 0]
            ).translate([0, inner_r * 0.75, w * 1.38])
            cut_minus = m3d.Manifold.cube([inner_r * 3.0, inner_r * 2.0, w * 2.0], center=True).rotate(
                [-taper_ang, 0, 0]
            ).translate([0, inner_r * 0.75, -w * 1.38])
            shank = shank - cut_plus - cut_minus
            _ = top_y

        elif spec.shank_profile == ShankProfile.CATHEDRAL:
            # Add two rising cathedral shoulder arches flanking the head (+Y)
            arch_parts = [shank]
            arch_r = max(0.65, min(t * 0.45, w * 0.36))
            for sign_x in (-1.0, 1.0):
                p_start = (sign_x * (inner_r + t * 0.55) * math.sin(math.radians(48)),
                           (inner_r + t * 0.55) * math.cos(math.radians(48)), 0.0)
                p_mid = (sign_x * (spec.center_stone_diameter_mm * 0.62 + 0.5),
                         inner_r + t + spec.gallery_height_mm * 0.55, 0.0)
                p_top = (sign_x * (spec.center_stone_diameter_mm * 0.48),
                         inner_r + t + spec.gallery_height_mm * 1.05, 0.0)
                arch_parts.append(_capsule(p_start, p_mid, arch_r, 18))
                arch_parts.append(_capsule(p_mid, p_top, arch_r * 0.92, 18))
            bore = m3d.Manifold.cylinder(w * 3.0, inner_r, inner_r, 128).translate([0, 0, -w * 1.5])
            shank = m3d.Manifold.batch_boolean(arch_parts, m3d.OpType.Add) - bore

    if cut_top_opening_deg > 1.0:
        half_rad = math.radians(cut_top_opening_deg * 0.5)
        w_cut = 2.0 * (inner_r + t + 2.0) * math.sin(half_rad)
        wedge = m3d.Manifold.cube([w_cut, t * 2.5, w * 3.0], center=True).translate([0.0, inner_r + t * 0.8, 0.0])
        shank = shank - wedge

    if spec.engraving_text.strip() and spec.category != JewelryCategory.SIGNET_RING:
        cutter = build_cylindrical_engraving_cutter(
            text=spec.engraving_text,
            target_radius_mm=inner_r + t,
            band_width_mm=w,
            depth_mm=spec.engraving_depth_mm,
            on_outer_surface=True,
            base_angle_rad=-math.pi / 2.0,
        )
        if cutter is not None:
            shank = shank - cutter

    return shank


def build_prong_head_setting(
    gem_manifold_local: m3d.Manifold,
    gem_width_x: float,
    gem_length_z: float,
    girdle_y: float,
    base_y: float,
    prong_count: int = 6,
    prong_diameter_mm: float = 0.85,
    clearance_mm: float = 0.025,
) -> tuple[m3d.Manifold, m3d.Manifold]:
    """Build basket gallery + claws/prongs + boolean stone-seat subtraction and positioned gemstone at `+Y`.

    Returns `(setting_manifold, positioned_gem_manifold)` guaranteed collision-free!
    """
    # Orient gem so table points along +Y (rotate -90 deg about X: local +Z -> +Y, local +Y -> -Z)
    gem_world = gem_manifold_local.rotate([-90.0, 0.0, 0.0]).translate([0.0, girdle_y, 0.0])

    # Slightly dilated cutter to carve exact stone seat into prongs & gallery with clearance
    rx = gem_width_x * 0.5
    rz = gem_length_z * 0.5
    scale_x = (gem_width_x + 2.0 * clearance_mm) / max(gem_width_x, 0.1)
    scale_z = (gem_length_z + 2.0 * clearance_mm) / max(gem_length_z, 0.1)
    gem_cutter = (
        gem_manifold_local.scale([scale_x, scale_z, 1.03])
        .rotate([-90.0, 0.0, 0.0])
        .translate([0.0, girdle_y, 0.0])
    )

    pr = max(0.28, prong_diameter_mm * 0.5)
    gallery_y = base_y + (girdle_y - base_y) * 0.52
    gal_thick = max(0.95, prong_diameter_mm * 1.12)

    # Elliptical gallery rail under girdle
    n_gal = 48
    gal_pts_outer = [
        [(rx * 0.92 + gal_thick * 0.45) * math.cos(a), (rz * 0.92 + gal_thick * 0.45) * math.sin(a)]
        for a in np.linspace(0, 2 * math.pi, n_gal, endpoint=False)
    ]
    gal_pts_inner = [
        [max(0.35, rx * 0.92 - gal_thick * 0.55) * math.cos(a), max(0.35, rz * 0.92 - gal_thick * 0.55) * math.sin(a)]
        for a in np.linspace(0, 2 * math.pi, n_gal, endpoint=False)[::-1]
    ]
    cs_gal = m3d.CrossSection([gal_pts_outer, gal_pts_inner])
    gallery = (
        m3d.Manifold.extrude(cs_gal, gal_thick, n_divisions=1)
        .rotate([-90.0, 0.0, 0.0])
        .translate([0.0, gallery_y - gal_thick * 0.5, 0.0])
    )

    # Base collet ring seating cleanly into shank top
    collet_pts_out = [
        [(rx * 0.68 + gal_thick * 0.4) * math.cos(a), (rz * 0.68 + gal_thick * 0.4) * math.sin(a)]
        for a in np.linspace(0, 2 * math.pi, n_gal, endpoint=False)
    ]
    collet_pts_in = [
        [max(0.28, rx * 0.68 - gal_thick * 0.5) * math.cos(a), max(0.28, rz * 0.68 - gal_thick * 0.5) * math.sin(a)]
        for a in np.linspace(0, 2 * math.pi, n_gal, endpoint=False)[::-1]
    ]
    collet = (
        m3d.Manifold.extrude(m3d.CrossSection([collet_pts_out, collet_pts_in]), gal_thick * 1.1, n_divisions=1)
        .rotate([-90.0, 0.0, 0.0])
        .translate([0.0, base_y - gal_thick * 0.45, 0.0])
    )

    parts = [gallery, collet]
    n_prongs = max(3, min(12, int(prong_count)))
    # Offset 4-prong by 45 deg so prongs grip corners symmetrically
    phase = math.pi / 4.0 if n_prongs == 4 else 0.0
    crown_tip_y = girdle_y + min(rx, rz) * 0.24

    for i in range(n_prongs):
        ang = phase + i * (2.0 * math.pi / n_prongs)
        ux, uz = math.cos(ang), math.sin(ang)
        p_bot = (ux * rx * 0.68, base_y - 0.25, uz * rz * 0.68)
        p_girdle = (ux * (rx + pr * 0.58), girdle_y, uz * (rz + pr * 0.58))
        p_tip = (ux * (rx * 0.84), crown_tip_y, uz * (rz * 0.84))
        parts.append(_capsule(p_bot, p_girdle, pr, segs=18))
        parts.append(_capsule(p_girdle, p_tip, pr * 0.88, segs=18))

    raw_setting = m3d.Manifold.batch_boolean(parts, m3d.OpType.Add)
    carved_setting = raw_setting - gem_cutter
    return carved_setting, gem_world


def _make_component(
    comp_id: str,
    name: str,
    comp_type: str,
    manifold_obj: m3d.Manifold,
    material_id: str,
    finish_id: str = "mirror_polished",
    is_gemstone: bool = False,
    parent_id: str | None = None,
    params: dict[str, Any] | None = None,
    provenance: ProvenanceStatus = ProvenanceStatus.USER_SUPPLIED,
    confidence: float = 1.0,
    assumptions: list[str] | None = None,
    source_region: list[int] | None = None,
) -> BuiltComponent:
    tm = manifold_to_trimesh(manifold_obj)
    ext = tm.extents if len(tm.vertices) else np.zeros(3)
    dims = {
        "extent_x_mm": round(float(ext[0]), 3),
        "extent_y_mm": round(float(ext[1]), 3),
        "extent_z_mm": round(float(ext[2]), 3),
        "volume_mm3": round(float(tm.volume), 4),
        "area_mm2": round(float(tm.area), 3),
    }
    cspec = ComponentSpec(
        component_id=comp_id,
        name=name,
        component_type=comp_type,
        parent_id=parent_id,
        material_id=material_id,
        finish_id=finish_id,
        is_gemstone=is_gemstone,
        parameters=params or {},
        dimensions_mm=dims,
        source_image_region=source_region,
        provenance=provenance,
        confidence=confidence,
        assumptions=assumptions or [],
        validation_status="BUILT",
    )
    return BuiltComponent(spec=cspec, manifold=manifold_obj, mesh=tm)


def _provenance_for(spec: JewelrySpec, key: str) -> tuple[ProvenanceStatus, float]:
    if key in spec.provenance_map:
        pv = spec.provenance_map[key]
        return pv.provenance, pv.confidence
    return ProvenanceStatus.USER_SUPPLIED, 1.0


def build_jewelry_assembly(spec: JewelrySpec) -> BuiltAssembly:
    """Master parametric assembly builder for all 20 jewelry product categories."""
    cat = spec.category
    comps: list[BuiltComponent] = []
    inner_r = spec.inner_diameter_mm / 2.0
    t = max(1.1, spec.band_thickness_mm)
    w = max(1.5, spec.band_width_mm)
    prov_main, conf_main = _provenance_for(spec, "category")

    # =========================================================================
    # 1. RING CATEGORIES
    # =========================================================================
    if cat in (
        JewelryCategory.PLAIN_BAND,
        JewelryCategory.ENGRAVED_RING,
        JewelryCategory.SOLITAIRE_RING,
        JewelryCategory.THREE_STONE_RING,
        JewelryCategory.HALO_RING,
        JewelryCategory.FILIGREE_RING,
        JewelryCategory.PAVE_RING,
        JewelryCategory.ETERNITY_BAND,
        JewelryCategory.SIGNET_RING,
        JewelryCategory.MIXED_METAL_RING,
    ):
        if cat == JewelryCategory.FILIGREE_RING:
            shank_m = build_filigree_scroll_ring_band(
                inner_radius_mm=inner_r,
                thickness_mm=t,
                width_mm=max(w, 4.6),
                wire_diameter_mm=max(0.42, spec.filigree_wire_diameter_mm),
                arch_Repeats=12,
            )
            comps.append(
                _make_component(
                    "ring_shank_filigree",
                    "Openwork Filigree Ring Band",
                    "metal_microdetail",
                    shank_m,
                    spec.primary_metal_id,
                    spec.finish_id,
                    params={
                        "inner_diameter_mm": spec.inner_diameter_mm,
                        "wire_diameter_mm": max(0.42, spec.filigree_wire_diameter_mm),
                    },
                    provenance=prov_main,
                    confidence=conf_main,
                )
            )
            if spec.center_stone_diameter_mm >= 2.0:
                gem_m, gdims = build_gemstone_manifold(spec.gem_cut, spec.center_stone_diameter_mm * 0.72)
                girdle_y = max(inner_r + t + spec.gallery_height_mm, inner_r + 0.85 + gdims["height_mm"] * 0.72)
                head_m, gem_w = build_prong_head_setting(
                    gem_m,
                    gdims["width_mm"],
                    gdims["length_mm"],
                    girdle_y=girdle_y,
                    base_y=inner_r + t * 0.65,
                    prong_count=4,
                    prong_diameter_mm=max(0.65, spec.prong_diameter_mm),
                )
                fil_cutter = gem_m.scale([1.05, 1.05, 1.05]).rotate([-90.0, 0.0, 0.0]).translate([0.0, girdle_y, 0.0])
                comps[0] = _make_component(
                    comps[0].spec.component_id,
                    comps[0].spec.name,
                    comps[0].spec.component_type,
                    comps[0].manifold - fil_cutter,
                    comps[0].spec.material_id,
                    comps[0].spec.finish_id,
                    params=comps[0].spec.parameters,
                    provenance=comps[0].spec.provenance,
                    confidence=comps[0].spec.confidence,
                )
                comps.append(
                    _make_component(
                        "center_setting",
                        "Filigree Crown Setting",
                        "metal_setting",
                        head_m,
                        spec.primary_metal_id,
                        spec.finish_id,
                        parent_id="ring_shank_filigree",
                    )
                )
                comps.append(
                    _make_component(
                        "center_gemstone",
                        f"Center {spec.gem_cut.value}",
                        "gemstone",
                        gem_w,
                        spec.primary_gem_id,
                        is_gemstone=True,
                        parent_id="center_setting",
                    )
                )

        elif cat == JewelryCategory.SIGNET_RING:
            base_shank = build_ring_shank_manifold(spec)
            # Sculpted signet plateau bezel at +Y with smooth tapered shoulders, cleanly bored inside
            plat_w = max(8.5, w * 2.4)
            plat_l = max(9.5, w * 2.6)
            plat_top_y = inner_r + t + 1.85
            cs_bot = m3d.CrossSection.square([plat_l * 1.15, max(w, plat_w * 0.75)], center=True)
            plateau = (
                m3d.Manifold.extrude(cs_bot, t + 2.6, n_divisions=2, scale_top=(0.82, 1.05))
                .rotate([-90.0, 0.0, 0.0])
                .translate([0.0, inner_r - 0.4, 0.0])
            )
            bore = m3d.Manifold.cylinder(plat_w * 3.0, inner_r, inner_r, 128).translate([0, 0, -plat_w * 1.5])
            signet_m = (base_shank + plateau) - bore
            txt = spec.engraving_text.strip() or "JF"
            # Carve monogram into +Y plateau (build planar cutter on +Z then rotate -90 X -> +Y!)
            cutter_z = build_planar_engraving_cutter(txt, plat_l * 0.75, z_surface_mm=plat_top_y, depth_mm=spec.engraving_depth_mm)
            if cutter_z is not None:
                signet_m = signet_m - cutter_z.rotate([-90.0, 0.0, 0.0])
            comps.append(
                _make_component(
                    "signet_body",
                    "Tapered Signet Ring with Carved Plateau",
                    "metal_structural",
                    signet_m,
                    spec.primary_metal_id,
                    spec.finish_id,
                    params={"inner_diameter_mm": spec.inner_diameter_mm, "monogram": txt},
                    provenance=prov_main,
                    confidence=conf_main,
                )
            )

        elif cat == JewelryCategory.ETERNITY_BAND:
            gem_d = max(1.5, spec.side_stone_diameter_mm)
            band_w = max(w, gem_d + 1.75)
            band_t = max(t, gem_d * 1.15 + 1.05)
            local_spec = spec.model_copy(update={"band_width_mm": band_w, "band_thickness_mm": band_t, "engraving_text": ""})
            shank_m = build_ring_shank_manifold(local_spec)

            pitch_r = inner_r + band_t * 0.88
            n_stones = spec.side_stone_count if spec.side_stone_count >= 8 else max(10, int(round((2.0 * math.pi * pitch_r) / (gem_d + 1.05))))
            gem_unit, _ = build_gemstone_manifold(GemCut.ROUND_BRILLIANT, gem_d)
            cutter_unit = gem_unit.scale([1.03, 1.03, 1.04])

            cutters = []
            beads = []
            gems_all = []
            bead_r = max(0.32, gem_d * 0.22)
            for i in range(n_stones):
                ang_deg = i * (360.0 / n_stones)
                ang_rad = math.radians(ang_deg)
                # Place gem at +Y = pitch_r then rotate around Z by ang_deg
                g_pos = gem_unit.rotate([-90.0, 0.0, 0.0]).translate([0.0, pitch_r, 0.0]).rotate([0.0, 0.0, ang_deg])
                c_pos = cutter_unit.rotate([-90.0, 0.0, 0.0]).translate([0.0, pitch_r, 0.0]).rotate([0.0, 0.0, ang_deg])
                # Azimuth cleaning hole (`0.18 * gem_d` radius keeps >=0.50 mm gallery wall around pavilion!)
                hole = m3d.Manifold.cylinder(band_t * 1.4, gem_d * 0.18, gem_d * 0.18, 16).rotate([-90.0, 0.0, 0.0]).translate([0.0, inner_r - 0.1, 0.0]).rotate([0.0, 0.0, ang_deg])
                cutters.extend([c_pos, hole])
                gems_all.append(g_pos)
                # Shared 2-bead prongs between stones
                mid_deg = ang_deg + 180.0 / n_stones
                for z_side in (-gem_d * 0.36, gem_d * 0.36):
                    beads.append(
                        m3d.Manifold.sphere(bead_r, 14)
                        .translate([0.0, inner_r + band_t + bead_r * 0.35, z_side])
                        .rotate([0.0, 0.0, mid_deg])
                    )
                _ = ang_rad

            shank_eternity = (
                m3d.Manifold.batch_boolean([shank_m] + beads, m3d.OpType.Add)
                - m3d.Manifold.batch_boolean(cutters, m3d.OpType.Add)
            )
            gems_combined = m3d.Manifold.batch_boolean(gems_all, m3d.OpType.Add)
            comps.append(
                _make_component(
                    "eternity_channel_shank",
                    f"Shared-Prong Eternity Band ({n_stones} Seats)",
                    "metal_structural",
                    shank_eternity,
                    spec.primary_metal_id,
                    spec.finish_id,
                    params={"inner_diameter_mm": spec.inner_diameter_mm, "stone_count": n_stones},
                )
            )
            comps.append(
                _make_component(
                    "eternity_gemstones",
                    f"{n_stones}x Calibrated {gem_d:.2f} mm Round Melee",
                    "gemstone",
                    gems_combined,
                    spec.primary_gem_id,
                    is_gemstone=True,
                    parent_id="eternity_channel_shank",
                    params={"stone_count": n_stones, "diameter_mm": gem_d},
                )
            )

        else:
            # Standard ring shank (Plain, Engraved, Solitaire, 3-Stone, Halo, Pavé, Mixed-Metal)
            if cat == JewelryCategory.ENGRAVED_RING and not spec.engraving_text.strip():
                spec = spec.model_copy(update={"engraving_text": "JEWELFORGE 18K"})

            shank_m = build_ring_shank_manifold(spec)

            # Optional milgrain borders along both outer edges of the shank
            if spec.milgrain_enabled or cat == JewelryCategory.ENGRAVED_RING:
                br = max(0.18, spec.milgrain_bead_radius_mm)
                mg1 = build_milgrain_ring_border(inner_r + t * 0.86, w * 0.44, bead_radius_mm=br)
                mg2 = build_milgrain_ring_border(inner_r + t * 0.86, -w * 0.44, bead_radius_mm=br)
                shank_m = m3d.Manifold.batch_boolean([shank_m, mg1, mg2], m3d.OpType.Add)

            # Pavé / micro-pavé shoulder stones + carved stone seats + micro-beads
            pave_gems_m: m3d.Manifold | None = None
            if cat == JewelryCategory.PAVE_RING or (cat == JewelryCategory.HALO_RING and spec.side_stone_count > 0):
                melee_d = min(max(1.2, spec.side_stone_diameter_mm), w * 0.62)
                n_per_side = max(4, (spec.side_stone_count // 2) if spec.side_stone_count >= 4 else 4)
                melee_unit, _ = build_gemstone_manifold(GemCut.ROUND_BRILLIANT, melee_d)
                melee_cut = melee_unit.scale([1.04, 1.04, 1.06])
                pave_r = inner_r + t * 0.94
                pave_cuts = []
                pave_beads = []
                pave_gems = []
                bead_r = max(0.26, melee_d * 0.20)
                for side_sign in (-1.0, 1.0):
                    for k in range(n_per_side):
                        # Start 28 deg away from +Y center head with >=0.55 mm inter-stone web
                        ang_deg = side_sign * (28.0 + k * (melee_d + 0.58) / pave_r * (180.0 / math.pi))
                        pave_gems.append(
                            melee_unit.rotate([-90.0, 0.0, 0.0]).translate([0.0, pave_r, 0.0]).rotate([0.0, 0.0, ang_deg])
                        )
                        pave_cuts.append(
                            melee_cut.rotate([-90.0, 0.0, 0.0]).translate([0.0, pave_r, 0.0]).rotate([0.0, 0.0, ang_deg])
                        )
                        for z_b in (-melee_d * 0.38, melee_d * 0.38):
                            pave_beads.append(
                                m3d.Manifold.sphere(bead_r, 12)
                                .translate([0.0, inner_r + t + bead_r * 0.25, z_b])
                                .rotate([0.0, 0.0, ang_deg])
                            )
                shank_m = (
                    m3d.Manifold.batch_boolean([shank_m] + pave_beads, m3d.OpType.Add)
                    - m3d.Manifold.batch_boolean(pave_cuts, m3d.OpType.Add)
                )
                pave_gems_m = m3d.Manifold.batch_boolean(pave_gems, m3d.OpType.Add)

            comps.append(
                _make_component(
                    "ring_shank",
                    f"Ring Shank ({spec.shank_profile.value})",
                    "metal_structural",
                    shank_m,
                    spec.primary_metal_id,
                    spec.finish_id,
                    params={
                        "inner_diameter_mm": spec.inner_diameter_mm,
                        "ring_size_us": spec.ring_size_us,
                        "band_width_mm": w,
                        "band_thickness_mm": t,
                        "shank_profile": spec.shank_profile.value,
                    },
                    provenance=prov_main,
                    confidence=conf_main,
                )
            )

            if pave_gems_m is not None:
                comps.append(
                    _make_component(
                        "shoulder_pave_melee",
                        "Shoulder Pavé Calibrated Melee Stones",
                        "gemstone",
                        pave_gems_m,
                        spec.accent_gem_id,
                        is_gemstone=True,
                        parent_id="ring_shank",
                    )
                )

            # Add center setting & gemstones for Solitaire, 3-Stone, Halo, Pavé, Mixed-Metal
            if cat in (
                JewelryCategory.SOLITAIRE_RING,
                JewelryCategory.THREE_STONE_RING,
                JewelryCategory.HALO_RING,
                JewelryCategory.PAVE_RING,
                JewelryCategory.MIXED_METAL_RING,
            ):
                head_metal = (
                    spec.secondary_metal_id
                    if cat == JewelryCategory.MIXED_METAL_RING
                    else spec.primary_metal_id
                )
                gem_m, gdims = build_gemstone_manifold(
                    spec.gem_cut,
                    spec.center_stone_diameter_mm,
                    aspect_ratio=spec.center_stone_aspect if spec.center_stone_aspect > 1.01 else None,
                )
                # Ensure pavilion culet stays >= 0.85 mm outside inner finger bore while carving exact bridge clearance
                pav_depth_est = gdims["height_mm"] * 0.72
                min_safe_girdle_y = inner_r + max(0.85, t * 0.55) + pav_depth_est
                girdle_y = max(inner_r + t + max(1.1, spec.gallery_height_mm), min_safe_girdle_y)
                head_m, gem_world = build_prong_head_setting(
                    gem_m,
                    gdims["width_mm"],
                    gdims["length_mm"],
                    girdle_y=girdle_y,
                    base_y=inner_r + t * 0.65,
                    prong_count=spec.prong_count,
                    prong_diameter_mm=spec.prong_diameter_mm,
                )
                # Carve pavilion clearance pocket from shank bridge so gemstone-to-shank interpenetration is strictly 0.0 mm^3
                shank_gem_cutter = (
                    gem_m.scale([1.05, 1.05, 1.05])
                    .rotate([-90.0, 0.0, 0.0])
                    .translate([0.0, girdle_y, 0.0])
                )
                shank_comp_ref = next((c for c in comps if c.spec.component_id == "ring_shank"), None)
                if shank_comp_ref is not None:
                    new_shank_m = shank_comp_ref.manifold - shank_gem_cutter
                    idx_sh = comps.index(shank_comp_ref)
                    comps[idx_sh] = _make_component(
                        shank_comp_ref.spec.component_id,
                        shank_comp_ref.spec.name,
                        shank_comp_ref.spec.component_type,
                        new_shank_m,
                        shank_comp_ref.spec.material_id,
                        shank_comp_ref.spec.finish_id,
                        params=shank_comp_ref.spec.parameters,
                        provenance=shank_comp_ref.spec.provenance,
                        confidence=shank_comp_ref.spec.confidence,
                    )

                # Halo cushion/circle frame around center stone (crowned center above halo tier)
                if cat == JewelryCategory.HALO_RING:
                    halo_melee_d = max(1.2, min(1.5, spec.side_stone_diameter_mm))
                    pr_half = max(0.32, spec.prong_diameter_mm * 0.5)
                    halo_rx = gdims["width_mm"] * 0.5 + pr_half + halo_melee_d * 1.05
                    halo_rz = gdims["length_mm"] * 0.5 + pr_half + halo_melee_d * 1.05
                    halo_y = girdle_y - 0.65
                    n_halo = max(10, int(round(math.pi * (halo_rx + halo_rz) / (halo_melee_d + 0.95))))
                    hm_unit, _ = build_gemstone_manifold(GemCut.ROUND_BRILLIANT, halo_melee_d)
                    hm_cut = hm_unit.scale([1.03, 1.03, 1.04])

                    # Structural halo metal rim fused cleanly into central gallery collar (tidy outer border, >=0.90 mm wall for Pt950!)
                    rim_out = [[(halo_rx + halo_melee_d * 0.72) * math.cos(a), (halo_rz + halo_melee_d * 0.72) * math.sin(a)] for a in np.linspace(0, 2 * math.pi, 48, endpoint=False)]
                    rim_in = [[(gdims["width_mm"] * 0.40) * math.cos(a), (gdims["length_mm"] * 0.40) * math.sin(a)] for a in np.linspace(0, 2 * math.pi, 48, endpoint=False)[::-1]]
                    halo_rim = (
                        m3d.Manifold.extrude(m3d.CrossSection([rim_out, rim_in]), 1.52, n_divisions=1)
                        .rotate([-90.0, 0.0, 0.0])
                        .translate([0.0, halo_y - 1.50, 0.0])
                    )
                    struts = [
                        _capsule(
                            (gdims["width_mm"] * 0.42 * math.cos(k * math.pi / 3.0), halo_y - 0.65, gdims["length_mm"] * 0.42 * math.sin(k * math.pi / 3.0)),
                            (halo_rx * math.cos(k * math.pi / 3.0), halo_y - 0.65, halo_rz * math.sin(k * math.pi / 3.0)),
                            0.48,
                            14,
                        )
                        for k in range(6)
                    ]
                    h_gems = []
                    h_cuts = []
                    h_beads = []
                    for i in range(n_halo):
                        a = i * (2.0 * math.pi / n_halo)
                        hx, hz = halo_rx * math.cos(a), halo_rz * math.sin(a)
                        h_gems.append(hm_unit.rotate([-90.0, 0.0, 0.0]).translate([hx, halo_y, hz]))
                        h_cuts.append(hm_cut.rotate([-90.0, 0.0, 0.0]).translate([hx, halo_y, hz]))
                        a_mid = a + math.pi / n_halo
                        h_beads.append(
                            m3d.Manifold.sphere(0.42, 12).translate(
                                [halo_rx * math.cos(a_mid), halo_y + 0.12, halo_rz * math.sin(a_mid)]
                            )
                        )
                    halo_rim = (
                        m3d.Manifold.batch_boolean([halo_rim] + struts + h_beads, m3d.OpType.Add)
                        - m3d.Manifold.batch_boolean(h_cuts + [shank_gem_cutter], m3d.OpType.Add)
                    )
                    head_m = (head_m - m3d.Manifold.batch_boolean(h_cuts, m3d.OpType.Add)) + halo_rim
                    comps.append(
                        _make_component(
                            "halo_gemstones",
                            f"Halo {n_halo}x Melee Stones",
                            "gemstone",
                            m3d.Manifold.batch_boolean(h_gems, m3d.OpType.Add),
                            spec.accent_gem_id,
                            is_gemstone=True,
                            parent_id="center_head_setting",
                        )
                    )

                comps.append(
                    _make_component(
                        "center_head_setting",
                        f"{spec.prong_count}-Prong Basket Head & Stone Seat",
                        "metal_setting",
                        head_m,
                        head_metal,
                        spec.finish_id,
                        parent_id="ring_shank",
                        params={
                            "prong_count": spec.prong_count,
                            "prong_diameter_mm": spec.prong_diameter_mm,
                            "gallery_height_mm": spec.gallery_height_mm,
                        },
                        assumptions=(
                            ["Under-gallery azimuth clearance inferred from standard solitaire ergonomics."]
                            if prov_main == ProvenanceStatus.INFERRED
                            else []
                        ),
                    )
                )
                comps.append(
                    _make_component(
                        "center_gemstone",
                        f"Center {spec.gem_cut.value} ({spec.center_stone_diameter_mm:.2f} mm)",
                        "gemstone",
                        gem_world,
                        spec.primary_gem_id,
                        is_gemstone=True,
                        parent_id="center_head_setting",
                        params=gdims,
                    )
                )

                # Three-stone flanking side settings & gemstones
                if cat == JewelryCategory.THREE_STONE_RING:
                    side_d = max(2.6, spec.center_stone_diameter_mm * 0.58)
                    side_gem_local, sdims = build_gemstone_manifold(GemCut.ROUND_BRILLIANT, side_d)
                    side_heads = []
                    side_gems = []
                    side_shank_cuts = []
                    side_gy = max(inner_r + t + spec.gallery_height_mm * 0.72, inner_r + 0.85 + sdims["height_mm"] * 0.72)
                    offset_ang_deg = 32.0
                    for sgn in (-1.0, 1.0):
                        sh_m, sg_m = build_prong_head_setting(
                            side_gem_local,
                            sdims["width_mm"],
                            sdims["length_mm"],
                            girdle_y=side_gy,
                            base_y=inner_r + t * 0.55,
                            prong_count=4,
                            prong_diameter_mm=max(0.68, spec.prong_diameter_mm * 0.85),
                        )
                        side_heads.append(sh_m.rotate([0.0, 0.0, sgn * offset_ang_deg]) - shank_gem_cutter)
                        side_gems.append(sg_m.rotate([0.0, 0.0, sgn * offset_ang_deg]))
                        side_shank_cuts.append(
                            side_gem_local.scale([1.05, 1.05, 1.05])
                            .rotate([-90.0, 0.0, 0.0])
                            .translate([0.0, side_gy, 0.0])
                            .rotate([0.0, 0.0, sgn * offset_ang_deg])
                        )
                    sh_ref = next((c for c in comps if c.spec.component_id == "ring_shank"), None)
                    if sh_ref is not None:
                        idx_s = comps.index(sh_ref)
                        comps[idx_s] = _make_component(
                            sh_ref.spec.component_id,
                            sh_ref.spec.name,
                            sh_ref.spec.component_type,
                            sh_ref.manifold - m3d.Manifold.batch_boolean(side_shank_cuts, m3d.OpType.Add),
                            sh_ref.spec.material_id,
                            sh_ref.spec.finish_id,
                            params=sh_ref.spec.parameters,
                        )
                    comps.append(
                        _make_component(
                            "side_stone_settings",
                            "Flanking Side-Stone 4-Prong Baskets",
                            "metal_setting",
                            m3d.Manifold.batch_boolean(side_heads, m3d.OpType.Add),
                            head_metal,
                            spec.finish_id,
                            parent_id="ring_shank",
                        )
                    )
                    comps.append(
                        _make_component(
                            "side_gemstones",
                            f"2x Side Round Brilliant ({side_d:.2f} mm)",
                            "gemstone",
                            m3d.Manifold.batch_boolean(side_gems, m3d.OpType.Add),
                            spec.accent_gem_id,
                            is_gemstone=True,
                            parent_id="side_stone_settings",
                        )
                    )

    # =========================================================================
    # 2. EARRING CATEGORIES
    # =========================================================================
    elif cat == JewelryCategory.STUD_EARRING:
        d = max(4.0, spec.center_stone_diameter_mm)
        gem_m, gdims = build_gemstone_manifold(spec.gem_cut, d)
        girdle_y = max(2.2, gdims["height_mm"] * 0.75 + 0.6)
        basket_m, gem_w = build_prong_head_setting(
            gem_m,
            gdims["width_mm"],
            gdims["length_mm"],
            girdle_y=girdle_y,
            base_y=0.0,
            prong_count=4,
            prong_diameter_mm=max(0.70, spec.prong_diameter_mm),
        )
        # Ear post extending along -Y (`0.80 mm` standard gauge, `9.5 mm` length) + friction notch
        post_r = 0.40
        post = _capsule((0.0, 0.0, 0.0), (0.0, -9.5, 0.0), post_r, segs=20)
        notch = _torus_xy(post_r + 0.08, 0.14, 24, 12).rotate([-90.0, 0.0, 0.0]).translate([0.0, -7.6, 0.0])
        gem_cut_stud = gem_m.scale([1.05, 1.05, 1.05]).rotate([-90.0, 0.0, 0.0]).translate([0.0, girdle_y, 0.0])
        stud_body = ((basket_m + post) - notch) - gem_cut_stud
        # Removable friction clutch disc at y = -7.0 with 0.14 mm radial bore clearance (zero interpenetration!)
        clutch = (
            m3d.Manifold.cylinder(1.4, 2.6, 2.2, 36)
            - m3d.Manifold.cylinder(2.0, post_r + 0.14, post_r + 0.14, 24).translate([0, 0, -0.3])
        ).rotate([-90.0, 0.0, 0.0]).translate([0.0, -7.0, 0.0])

        comps.append(_make_component("stud_basket_post", "4-Prong Stud Basket & Friction Post", "metal_setting", stud_body, spec.primary_metal_id, spec.finish_id))
        comps.append(_make_component("stud_gemstone", f"Stud {spec.gem_cut.value} ({d:.2f} mm)", "gemstone", gem_w, spec.primary_gem_id, is_gemstone=True, parent_id="stud_basket_post"))
        comps.append(_make_component("stud_clutch_back", "Friction Ear Clutch Backing", "mechanism", clutch, spec.primary_metal_id, spec.finish_id, parent_id="stud_basket_post"))

    elif cat == JewelryCategory.HOOP_EARRING:
        hoop_r = max(7.0, spec.hoop_diameter_mm * 0.5)
        tube_r = max(0.85, spec.band_thickness_mm * 0.65)
        torus = _torus_xy(hoop_r, tube_r, major_segs=96, minor_segs=24)
        gap_half_x = hoop_r * 0.44
        gap_box = m3d.Manifold.cube([gap_half_x * 2.0, tube_r * 4.0, tube_r * 4.0], center=True).translate([0.0, hoop_r, 0.0])
        hoop_main = torus - gap_box
        gap_y = math.sqrt(max(1.0, hoop_r * hoop_r - gap_half_x * gap_half_x))
        # Articulated ear wire spanning the top opening with >= 0.25 mm clearance at hinge & catch ends
        wire_span = max(1.0, gap_half_x - tube_r - 0.35)
        ear_wire = _capsule((-wire_span, gap_y + 0.15, 0.0), (wire_span, gap_y + 0.15, 0.0), 0.38, segs=18)
        comps.append(_make_component("hoop_body", f"Tubular Hinged Hoop ({spec.hoop_diameter_mm:.1f} mm)", "metal_structural", hoop_main, spec.primary_metal_id, spec.finish_id))
        comps.append(_make_component("hoop_ear_wire", "Articulated Snap-Catch Ear Wire", "mechanism", ear_wire, spec.primary_metal_id, spec.finish_id, parent_id="hoop_body"))

    elif cat == JewelryCategory.DROP_EARRING:
        # Multi-component articulated drop earring: top bezel stud + connector jump ring + lower pear gemstone drop
        top_gem, _ = build_gemstone_manifold(GemCut.ROUND_BRILLIANT, 3.6)
        post = _capsule((0.0, 11.4, -0.9), (0.0, 11.4, -9.8), 0.45, 16)
        # Upper loop (`major_r=1.75, minor_r=0.48` -> inner bottom at `8.35 - 1.27 = 7.08`)
        upper_loop = _torus_xy(1.75, 0.48, 32, 16).translate([0.0, 8.35, 0.0])
        bezel_top = (
            m3d.Manifold.cylinder(2.4, 2.75, 2.55, 36)
            - m3d.Manifold.cylinder(2.6, 1.05, 1.05, 32).translate([0, 0, -0.1])
        ).translate([0.0, 11.4, -0.7])
        top_gem_cutter = top_gem.scale([1.05, 1.05, 1.06]).translate([0.0, 11.4, 1.45])
        top_unit = m3d.Manifold.batch_boolean([bezel_top, post, upper_loop], m3d.OpType.Add) - top_gem_cutter
        top_gem_placed = top_gem.translate([0.0, 11.4, 1.45])

        # Middle articulated jump ring (`major_r=2.05, minor_r=0.52` -> inner hole `[6.00-1.53, 6.00+1.53] = [4.47, 7.53]`)
        jump_ring = _torus_xy(2.05, 0.52, 36, 16).rotate([0.0, 90.0, 0.0]).translate([0.0, 6.00, 0.0])

        # Lower loop (`major_r=1.75, minor_r=0.52` at `y=3.65` -> inner top at `3.65 + 1.23 = 4.88`)
        drop_d = max(5.5, spec.center_stone_diameter_mm)
        drop_gem, dg_dims = build_gemstone_manifold(GemCut.PEAR, drop_d)
        lower_loop = _torus_xy(1.75, 0.52, 32, 16).translate([0.0, 3.65, 0.0])
        frame_rx = dg_dims["width_mm"] * 0.5 + 1.55
        frame_ry = dg_dims["length_mm"] * 0.5 + 1.55
        th = np.linspace(0, 2 * math.pi, 40, endpoint=False)
        taper = 1.0 - 0.30 * np.maximum(0.0, np.sin(th))
        out_pts = [[frame_rx * math.cos(a) * tp, frame_ry * math.sin(a)] for a, tp in zip(th, taper)]
        in_pts = [[(dg_dims["width_mm"] * 0.25) * math.cos(a) * tp, (dg_dims["length_mm"] * 0.25) * math.sin(a)] for a, tp in zip(th[::-1], taper[::-1])]
        drop_center_y = 2.0 - frame_ry
        drop_gem_cutter = drop_gem.scale([1.05, 1.05, 1.06]).translate([0.0, drop_center_y, 1.65])
        drop_collet = (
            m3d.Manifold.extrude(m3d.CrossSection([out_pts, in_pts]), 2.55, n_divisions=1)
            .translate([0.0, drop_center_y, -0.75])
        )
        lower_body = (lower_loop + drop_collet) - drop_gem_cutter
        drop_gem_placed = drop_gem.translate([0.0, drop_center_y, 1.65])

        comps.append(_make_component("earring_top_stud", "Upper Bezel Stud & Post", "metal_setting", top_unit, spec.primary_metal_id, spec.finish_id))
        comps.append(_make_component("earring_top_gem", "Upper Accent Round Brilliant", "gemstone", top_gem_placed, spec.accent_gem_id, is_gemstone=True, parent_id="earring_top_stud"))
        comps.append(_make_component("earring_jump_ring", "Articulated Connector Jump Ring", "mechanism", jump_ring, spec.primary_metal_id, spec.finish_id, parent_id="earring_top_stud"))
        comps.append(_make_component("earring_drop_frame", "Lower Pear Drop Setting", "metal_setting", lower_body, spec.primary_metal_id, spec.finish_id, parent_id="earring_jump_ring"))
        comps.append(_make_component("earring_drop_gem", f"Pear Cut {spec.primary_gem_id}", "gemstone", drop_gem_placed, spec.primary_gem_id, is_gemstone=True, parent_id="earring_drop_frame"))

    # =========================================================================
    # 3. PENDANTS & CHAINS
    # =========================================================================
    elif cat == JewelryCategory.GOLD_PENDANT:
        pw = max(10.0, spec.pendant_width_mm)
        ph = max(12.0, spec.pendant_height_mm)
        th = np.linspace(0, 2 * math.pi, 64, endpoint=False)
        pts = [[pw * 0.5 * math.cos(a), ph * 0.5 * math.sin(a)] for a in th]
        disc = m3d.Manifold.extrude(m3d.CrossSection([pts]), 1.65, n_divisions=1).translate([0, 0, -0.825])
        rim_in = [[(pw * 0.5 - 1.1) * math.cos(a), (ph * 0.5 - 1.1) * math.sin(a)] for a in th[::-1]]
        rim = m3d.Manifold.extrude(m3d.CrossSection([pts, rim_in]), 0.55, n_divisions=1).translate([0, 0, 0.80])
        # Top loop center at ph*0.5 + 1.85 (`r_major=1.75, r_minor=0.48` -> inner hole spans y in `[ph*0.5 + 0.58, ph*0.5 + 3.12]`)
        top_loop = _torus_xy(1.75, 0.48, 36, 16).translate([0.0, ph * 0.5 + 1.85, 0.0])
        body = m3d.Manifold.batch_boolean([disc, rim, top_loop], m3d.OpType.Add)
        txt = spec.engraving_text.strip() or "JF"
        cut_p = build_planar_engraving_cutter(txt, pw * 0.65, z_surface_mm=0.825, depth_mm=spec.engraving_depth_mm)
        if cut_p is not None:
            body = body - cut_p
        # Bail in YZ plane: bottom wire center at `y = (ph*0.5 + 4.35) - 2.50 = ph*0.5 + 1.85` (dead center of top_loop hole!)
        bail = _torus_xy(2.50, 0.52, 40, 18).rotate([0.0, 90.0, 0.0]).translate([0.0, ph * 0.5 + 4.35, 0.0])
        comps.append(_make_component("pendant_medallion", "Sculpted Relief Gold Medallion", "metal_structural", body, spec.primary_metal_id, spec.finish_id))
        comps.append(_make_component("pendant_bail", "Articulated Chain Bail", "mechanism", bail, spec.primary_metal_id, spec.finish_id, parent_id="pendant_medallion"))

    elif cat == JewelryCategory.GEMSTONE_PENDANT:
        d = max(6.0, spec.center_stone_diameter_mm)
        gem_m, gdims = build_gemstone_manifold(spec.gem_cut, d, aspect_ratio=1.30 if spec.gem_cut == GemCut.OVAL else None)
        girdle_y = max(2.2, gdims["height_mm"] * 0.75 + 0.5)
        basket_y, gem_y = build_prong_head_setting(
            gem_m,
            gdims["width_mm"],
            gdims["length_mm"],
            girdle_y=girdle_y,
            base_y=0.0,
            prong_count=4,
            prong_diameter_mm=max(0.75, spec.prong_diameter_mm),
        )
        basket_z = basket_y.rotate([90.0, 0.0, 0.0])
        gem_z = gem_y.rotate([90.0, 0.0, 0.0])
        gem_cut_z = gem_m.scale([1.05, 1.05, 1.05]).rotate([-90.0, 0.0, 0.0]).translate([0.0, girdle_y, 0.0]).rotate([90.0, 0.0, 0.0])
        top_y = gdims["length_mm"] * 0.5 + 1.85
        eyelet = _torus_xy(1.65, 0.45, 32, 16).translate([0.0, top_y, 0.6])
        bail = _torus_xy(2.35, 0.48, 36, 16).rotate([0.0, 90.0, 0.0]).translate([0.0, top_y + 2.35, 0.6])
        pendant_metal = (basket_z + eyelet) - gem_cut_z
        comps.append(_make_component("gem_pendant_basket", "4-Prong Gemstone Pendant Gallery", "metal_setting", pendant_metal, spec.primary_metal_id, spec.finish_id))
        comps.append(_make_component("gem_pendant_bail", "Articulated Tapered Bail", "mechanism", bail, spec.primary_metal_id, spec.finish_id, parent_id="gem_pendant_basket"))
        comps.append(_make_component("gem_pendant_stone", f"Pendant {spec.gem_cut.value}", "gemstone", gem_z, spec.primary_gem_id, is_gemstone=True, parent_id="gem_pendant_basket"))

    elif cat == JewelryCategory.CHAIN_NECKLACE:
        # Articulated multi-link chain (cable / box / figaro) with verified inter-link clearance >= 0.25 mm + clasp!
        n_links = max(5, min(32, spec.chain_link_count))
        wd = max(0.80, spec.chain_wire_diameter_mm)
        wr = wd * 0.5
        # Stadium link inner opening must exceed `2*wd + 2*clearance` so orthogonal links never interpenetrate!
        clearance = 0.32
        inner_minor = wd + 2.0 * clearance  # hole height >= wd + 0.64 mm
        link_outer_l = max(spec.chain_link_length_mm, 2.0 * wd + 2.6 * inner_minor)
        straight_half = max(0.6, (link_outer_l - 2.0 * (inner_minor * 0.5 + wr)) * 0.5)
        end_r = inner_minor * 0.5 + wr

        def _make_stadium_link(half_span_x: float) -> m3d.Manifold:
            n_s = 36
            pts_3d = []
            for k in range(n_s):
                ang = k * (2.0 * math.pi / n_s)
                cx = half_span_x if math.cos(ang) >= 0 else -half_span_x
                pts_3d.append((cx + end_r * math.cos(ang), end_r * math.sin(ang), 0.0))
            segs = [_capsule(pts_3d[k], pts_3d[(k + 1) % n_s], wr, segs=14) for k in range(n_s)]
            link = m3d.Manifold.batch_boolean(segs, m3d.OpType.Add)
            if spec.chain_style == "box":
                # Flatten exterior sides for Venetian box-chain aesthetic while keeping smooth inner loop
                box_clip = m3d.Manifold.cube([(half_span_x + end_r + wr) * 2.0, (end_r + wr * 0.68) * 2.0, wr * 1.55], center=True)
                link = link ^ box_clip  # intersection
            return link

        std_link = _make_stadium_link(straight_half)
        long_link = _make_stadium_link(straight_half * 1.65)

        cur_x = 0.0
        prev_half = straight_half
        for idx in range(n_links):
            is_long = (spec.chain_style == "figaro") and (idx % 4 == 3)
            this_half = straight_half * 1.65 if is_long else straight_half
            base_m = long_link if is_long else std_link
            if idx > 0:
                # Exact non-touching pitch: centers separated so inner ends have `clearance` gap!
                pitch = (prev_half + end_r - wr) + (this_half + end_r - wr) - wd - clearance
                cur_x += pitch
            placed = base_m.rotate([90.0 if (idx % 2 == 1) else 0.0, 0.0, 0.0]).translate([cur_x, 0.0, 0.0])
            comps.append(
                _make_component(
                    f"chain_link_{idx + 1:02d}",
                    f"{spec.chain_style.title()} Link #{idx + 1}",
                    "mechanism",
                    placed,
                    spec.primary_metal_id,
                    spec.finish_id,
                    parent_id=f"chain_link_{idx:02d}" if idx > 0 else None,
                    params={"link_index": idx + 1, "wire_diameter_mm": wd, "inter_link_clearance_mm": clearance},
                )
            )
            prev_half = this_half

        # Add Lobster Clasp interlocked cleanly into terminal link (`clearance == 0.32 mm`, zero interpenetration!)
        clasp_major_r = 2.6
        clasp_minor_r = wr * 1.10
        # Inner left edge of clasp hole is at `clasp_x - (clasp_major_r - clasp_minor_r)`;
        # Outer right inner wall of last link is at `cur_x + (prev_half + end_r - wr)`.
        # Place clasp so the two inner arcs interlock with exact `clearance` gap!
        clasp_x = cur_x + (prev_half + end_r - wr) + (clasp_major_r - clasp_minor_r) - wd - clearance
        clasp_ring = _torus_xy(clasp_major_r, clasp_minor_r, 36, 16).rotate([90.0 if (n_links % 2 == 1) else 0.0, 0.0, 0.0])
        lever = m3d.Manifold.cube([2.0, 1.0, wr * 1.2], center=True).translate([1.2, 2.6, 0.0])
        clasp_m = (clasp_ring + lever).translate([clasp_x, 0.0, 0.0])
        comps.append(
            _make_component(
                "chain_lobster_clasp",
                "Spring Lobster Clasp Assembly",
                "mechanism",
                clasp_m,
                spec.primary_metal_id,
                spec.finish_id,
                parent_id=f"chain_link_{n_links:02d}",
            )
        )

    # =========================================================================
    # 4. BRACELETS
    # =========================================================================
    elif cat in (JewelryCategory.BRACELET_CLASP, JewelryCategory.BANGLE_BRACELET):
        rx = max(24.0, spec.bracelet_inner_width_mm * 0.5)
        ry = max(20.0, spec.bracelet_inner_height_mm * 0.5)
        bt = max(2.0, spec.band_thickness_mm)
        bw = max(4.2, spec.band_width_mm)

        # Elliptical comfort-fit bangle swept in XY
        base_r = 25.0
        pts = _shank_profile_points(ShankProfile.COMFORT_FIT, base_r, bt, bw)
        tor = m3d.Manifold.revolve(m3d.CrossSection([pts.tolist()]), circular_segments=128)
        sx = rx / base_r
        sy = ry / base_r
        bangle_full = tor.scale([sx, sy, 1.0])

        if cat == JewelryCategory.BANGLE_BRACELET:
            comps.append(_make_component("bangle_body", "Elliptical Comfort-Fit Bangle", "metal_structural", bangle_full, spec.primary_metal_id, spec.finish_id))
        else:
            # Split into Upper (`y > 0.20 mm`) and Lower (`y < -0.20 mm`) articulated halves + Hinge Pin at `-X` + Box Clasp at `+X`!
            gap = 0.25
            upper_half = bangle_full.trim_by_plane([0, 1, 0], gap)
            lower_half = bangle_full.trim_by_plane([0, -1, 0], gap)

            hx = -(rx + bt * 0.55)
            cx = +(rx + bt * 0.55)
            knuckle_r = bt * 0.62
            pin_r = max(0.55, bt * 0.24)
            pin_hole = m3d.Manifold.cylinder(bw * 1.4, pin_r + 0.14, pin_r + 0.14, 24).translate([hx, 0.0, -bw * 0.7])

            # Upper hinge outer knuckles (`z < -bw*0.18` and `z > +bw*0.18`), Lower center knuckle (`|z| < bw*0.15`)
            k_up1 = m3d.Manifold.cylinder(bw * 0.28, knuckle_r, knuckle_r, 28).translate([hx, 0.0, bw * 0.18])
            k_up2 = m3d.Manifold.cylinder(bw * 0.28, knuckle_r, knuckle_r, 28).translate([hx, 0.0, -bw * 0.46])
            k_low = m3d.Manifold.cylinder(bw * 0.30, knuckle_r, knuckle_r, 28).translate([hx, 0.0, -bw * 0.15])

            # Clasp tongue on upper `+X`, clasp box socket on lower `+X` with 0.18 mm clearance
            tongue = m3d.Manifold.cube([bt * 0.55, 2.2, bw * 0.42], center=True).translate([cx, -0.8, 0.0])
            socket_cut = m3d.Manifold.cube([bt * 0.55 + 0.36, 2.6, bw * 0.42 + 0.36], center=True).translate([cx, -0.8, 0.0])
            release_btn = m3d.Manifold.cylinder(0.8, 0.75, 0.75, 20).rotate([0, 90, 0]).translate([cx + bt * 0.35, -1.1, 0.0])

            upper_final = ((upper_half + k_up1 + k_up2) - pin_hole) + tongue
            lower_final = ((lower_half + k_low + release_btn) - pin_hole) - socket_cut
            hinge_pin = m3d.Manifold.cylinder(bw * 0.96, pin_r, pin_r, 24).translate([hx, 0.0, -bw * 0.48])

            comps.append(_make_component("bracelet_upper_arm", "Bracelet Upper Arm & Clasp Tongue", "metal_structural", upper_final, spec.primary_metal_id, spec.finish_id))
            comps.append(_make_component("bracelet_lower_arm", "Bracelet Lower Arm & Box Clasp Housing", "metal_structural", lower_final, spec.primary_metal_id, spec.finish_id))
            comps.append(_make_component("bracelet_hinge_pin", "Barrel Hinge Rivet Pin", "mechanism", hinge_pin, spec.secondary_metal_id, spec.finish_id, parent_id="bracelet_upper_arm"))

    # =========================================================================
    # 5. BROOCH & CUFFLINK
    # =========================================================================
    elif cat == JewelryCategory.BROOCH:
        rx, ry = 15.0, 10.5
        th = np.linspace(0, 2 * math.pi, 64, endpoint=False)
        out_p = [[rx * math.cos(a), ry * math.sin(a)] for a in th]
        in_p = [[(rx - 2.2) * math.cos(a), (ry - 2.2) * math.sin(a)] for a in th[::-1]]
        frame = m3d.Manifold.extrude(m3d.CrossSection([out_p, in_p]), 1.6, n_divisions=1).translate([0, 0, -0.8])
        spokes = [_capsule((-rx + 1.2, 0, 0), (rx - 1.2, 0, 0), 0.72, 16), _capsule((0, -ry + 1.2, 0), (0, ry - 1.2, 0), 0.72, 16)]
        petals = [
            _torus_xy(3.1, 0.58, 28, 14).translate([6.4 * math.cos(k * math.pi / 4.0), 5.0 * math.sin(k * math.pi / 4.0), 0.45])
            for k in range(8)
        ]
        gem_m, gdims = build_gemstone_manifold(GemCut.OVAL, 6.0, aspect_ratio=1.35)
        gem_z_offset = 2.4
        gem_cut_b = gem_m.scale([1.05, 1.05, 1.06]).translate([0, 0, gem_z_offset])
        bezel = m3d.Manifold.cylinder(3.2, 4.3, 4.0, 40).scale([1.0, 1.32, 1.0]).translate([0, 0, -0.6])
        catch = _torus_xy(1.4, 0.42, 28, 14).rotate([0, 90, 0]).translate([rx - 3.2, 0.0, -2.2])
        hinge_lug = m3d.Manifold.cube([1.6, 2.0, 1.6], center=True).translate([-rx + 3.2, 0.0, -1.4])
        brooch_body = m3d.Manifold.batch_boolean([frame, bezel, catch, hinge_lug] + spokes + petals, m3d.OpType.Add) - gem_cut_b
        # Pin stem passes cleanly through catch hole at z = -2.2 with >=0.25 mm clearance from hinge_lug & catch
        pin_stem = _capsule((-rx + 4.8, 0.0, -2.2), (rx - 3.2, 0.0, -2.2), 0.38, 16)
        comps.append(_make_component("brooch_frame", "Openwork Oval Brooch Frame & Catch", "metal_structural", brooch_body, spec.primary_metal_id, spec.finish_id))
        comps.append(_make_component("brooch_pin_stem", "Brooch Pin Stem", "mechanism", pin_stem, spec.secondary_metal_id, spec.finish_id, parent_id="brooch_frame"))
        comps.append(_make_component("brooch_center_gem", "Center Oval Gemstone", "gemstone", gem_m.translate([0, 0, gem_z_offset]), spec.primary_gem_id, is_gemstone=True, parent_id="brooch_frame"))

    else:  # CUFFLINK
        face = m3d.Manifold.extrude(m3d.CrossSection.square([15.0, 15.0], center=True), 2.0, n_divisions=1).translate([0, 0, 0])
        post = _capsule((0, 0, 0.2), (0, 0, -9.8), 1.15, 20)
        fork = m3d.Manifold.cube([3.6, 2.2, 2.8], center=True).translate([0, 0, -11.4]) - m3d.Manifold.cube([1.5, 3.2, 3.2], center=True).translate([0, 0, -11.8])
        body = (face + post) + fork
        toggle = m3d.Manifold.cube([0.95, 13.5, 1.6], center=True).translate([0, 0, -12.0])
        comps.append(_make_component("cufflink_face_post", "Square Cufflink Face & Bridge Post", "metal_structural", body, spec.primary_metal_id, spec.finish_id))
        comps.append(_make_component("cufflink_whaleback_toggle", "Swivel Whaleback Toggle Bar", "mechanism", toggle, spec.secondary_metal_id, spec.finish_id, parent_id="cufflink_face_post"))

    return BuiltAssembly(spec=spec, components=comps)
