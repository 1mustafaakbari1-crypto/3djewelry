"""Ring assembly builders (spec §04, §07, stage 4): editable parametric
ring with realistic gemstone and actual prong geometry.

Builds an Assembly with separate components (shank, head/basket, prongs,
stone, optional pave) so resizing rebuilds only the shank (spec §08).
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from typing import List, Optional

import numpy as np
import trimesh

from jewelforge.core.assembly import (Assembly, Component, ComponentType,
                                      Dimensions, Provenance, new_id)
from jewelforge.core.mesh import boolean_difference, boolean_union, transform
from jewelforge.cad.gemstone import GemSpec, build_gem, gem_weight_carat
from jewelforge.cad.settings import (ProngSpec, build_basket, build_bezel,
                                     build_prong_ring, build_stone_seat)
from jewelforge.cad.shank import ShankSpec, build_shank
from jewelforge.sizing.standards import resolve as resolve_size


@dataclass
class SolitaireSpec:
    # sizing
    size_system: str = "us"
    size_value: float = 6.0
    # shank
    shank_width_mm: float = 2.4
    shank_thickness_mm: float = 1.8
    shank_profile: str = "comfort_fit"
    # stone
    stone_cut: str = "round_brilliant"
    stone_diameter_mm: float = 6.5
    stone_material: str = "diamond"
    stone_depth_pct: float = 61.0
    # setting
    setting: str = "prong"             # prong | bezel
    prong_count: int = 4
    prong_diameter_mm: float = 0.9
    prong_angular_offset_deg: float = 45.0
    # metal
    metal: str = "gold_18k_yellow"
    head_metal: Optional[str] = None   # defaults to metal
    # style
    cathedral: bool = False
    accent_stones: int = 0             # pave count on shoulders
    accent_stone_diameter_mm: float = 1.5
    name: str = "Solitaire Ring"


def _size_dims(spec: SolitaireSpec):
    return resolve_size(spec.size_system, spec.size_value)


def build_solitaire(spec: SolitaireSpec) -> Assembly:
    size = _size_dims(spec)
    inner_d = size.diameter_mm

    asm = Assembly(id=new_id("asm"), name=spec.name, category="ring",
                   parameters={
                       "size_system": spec.size_system,
                       "size_value": spec.size_value,
                       "inner_diameter_mm": inner_d,
                       "circumference_mm": size.circumference_mm,
                       "shank_profile": spec.shank_profile,
                       "shank_width_mm": spec.shank_width_mm,
                       "shank_thickness_mm": spec.shank_thickness_mm,
                       "stone_cut": spec.stone_cut,
                       "stone_diameter_mm": spec.stone_diameter_mm,
                       "setting": spec.setting,
                       "prong_count": spec.prong_count,
                       "metal": spec.metal,
                       "cathedral": spec.cathedral,
                   },
                   metadata={"size_table": size.to_dict(),
                             "builder": "build_solitaire",
                             "builder_version": "1.0"})

    # ---- stone ------------------------------------------------------------
    gem = GemSpec(cut=spec.stone_cut, diameter_mm=spec.stone_diameter_mm,
                  depth_pct=spec.stone_depth_pct, material=spec.stone_material)
    stone_mesh = build_gem(gem)
    gr = spec.stone_diameter_mm / 2.0
    # stone sits with girdle at z=0 locally; raise it above the shank:
    # shank outer top ≈ inner_r + thickness; head height below girdle ~ 3mm
    shank_top_z = inner_d / 2.0 + spec.shank_thickness_mm  # not used as z;
    # In our ring frame: ring axis = Z? NO — jewelry frame used here:
    # ring lies with its hole axis along Z? Standard: ring plane = XY would
    # put finger along Z. We keep ring axis = Z, rail circle in XY plane.
    # The head sits at +X side of the rail (at angle 0), stone table points
    # radially OUTWARD (+X)? That is unusual for CAD; most engines place the
    # ring flat (hole vertical). We adopt: rail in XY plane (finger along Z),
    # head at +Y, stone table pointing +Z (away from finger). This matches
    # how a ring is viewed face-up on a table.
    rail_r = inner_d / 2.0 + spec.shank_thickness_mm / 2.0
    head_z = rail_r + 1.2   # girdle plane height above ring center plane...
    # Actually with finger along Z, "up" from the ring's top (+Y side) is +Y
    # not +Z. To keep the stone table pointing +Z we would need the rail in
    # the XZ plane. Choose: rail in XY plane (hole axis Z), head at +X,
    # stone axis along +X outward — a ring standing on its band. Viewers
    # handle any orientation; we choose the convention:
    #   **Ring axis = Z (finger through Z), head at +Y, stone table +Z.**
    # Then the rail circle is in the XY plane, and the stone must be rotated
    # so its axis (local +Z) points along +Z — which is ALREADY the case if
    # the stone sits on top of the band at +Y with axis +Z... but the stone's
    # pavilion would then poke through the band radially? No: pavilion points
    # DOWN (-Z) into the band region near +Y. The band at +Y occupies
    # z ∈ [-w/2, w/2]; the stone's girdle plane must be at z such that the
    # pavilion sits above the band? This gets confusing.
    #
    # Simpler physical frame used by this builder:
    #   Ring axis = Y (finger through Y). Rail circle in XZ plane.
    #   Head at +Z (top of ring), stone table = +Z. Shank width along Y.
    # This is the classic "ring upright" frame: look at the ring from the
    # front (+X), the stone is at the top.
    rail_r = inner_d / 2.0 + spec.shank_thickness_mm / 2.0

    # ---- shank (rebuilt on resize; never scaled) --------------------------
    shank = build_shank(ShankSpec(
        inner_diameter_mm=inner_d,
        width_mm=spec.shank_width_mm,
        thickness_mm=spec.shank_thickness_mm,
        profile=spec.shank_profile,
    ))
    # shank built around Z axis with width along Z → rotate so rail plane
    # becomes XZ and width along Y: rotate -90° about X.
    shank = transform(shank, rotate_deg=(-90, 0, 0))
    # cut the seat opening at top (+Z) where the head will sit
    top_open_w = max(spec.stone_diameter_mm * 0.75, 4.0)
    cutter = trimesh.creation.box(
        extents=(top_open_w, spec.stone_diameter_mm * 0.9, rail_r * 2),
        transform=trimesh.transformations.translation_matrix(
            (0, 0, rail_r + spec.shank_thickness_mm)))
    # only cut the upper portion of the shank for the head opening
    shank = boolean_difference(shank, cutter)
    shank_c = Component(id=new_id("cmp"), type=ComponentType.SHANK,
                        name="Shank",
                        parameters={"profile": spec.shank_profile,
                                    "inner_diameter_mm": inner_d,
                                    "width_mm": spec.shank_width_mm,
                                    "thickness_mm": spec.shank_thickness_mm},
                        dimensions=Dimensions(
                            diameter_mm=inner_d,
                            width_mm=spec.shank_width_mm,
                            thickness_mm=spec.shank_thickness_mm),
                        material=spec.metal,
                        provenance={"geometry": Provenance.USER_SUPPLIED,
                                    "size": Provenance.USER_SUPPLIED
                                    if spec.size_system != "us" or spec.size_value != 6.0
                                    else Provenance.MEASURED},
                        confidence=1.0,
                        assumptions=["shank cross-section is uniform except "
                                     "at the head opening (parametric profile)"],
                        mesh=shank)
    asm.add(shank_c)

    # ---- head -------------------------------------------------------------
    head_metal = spec.head_metal or spec.metal
    girdle_z = rail_r + 3.2   # girdle plane height (stone axis = +Z at +? )
    # Stone center: above the band top at (0, 0, z) with axis +Z.
    # Band top surface near +Z at x=0? With rail in XZ... let's finalize:
    # After rotate -90 about X: original ring had rail in XY, width along Z.
    # Rotating -90 about X maps: y→z, z→-y. So rail now in XZ plane, width
    # along Y. Top of ring = +Z. Good: stone at (0, 0, rail_r + head_h).
    stone_z = rail_r + 3.0
    stone_mesh_w = transform(stone_mesh, translate=(0, 0, stone_z))

    if spec.setting == "prong":
        # base ring must land near the shank shoulder top (global z≈
        # outer_r) — NOT follow stone_depth into the finger hole.
        outer_r = inner_d / 2.0 + spec.shank_thickness_mm
        target_base_z = outer_r - 0.45
        bottom_local = target_base_z - stone_z
        basket = build_basket(gr, stone_depth=gem.depth,
                              bottom_z=bottom_local)
        basket = transform(basket, translate=(0, 0, stone_z))
        # prong free length: from basket seat (z≈-0.2 local) to just above
        # the table edge. crown height for Tolkowsky-ish proportions:
        table_r = gr * (spec.stone_table_pct if hasattr(spec, "stone_table_pct") else 0.56)
        crown_h = (gr - table_r) * math.tan(math.radians(34.5))
        prong_len = crown_h + 1.1   # tip reaches ~table level + margin
        prong_spec = ProngSpec(count=spec.prong_count,
                               diameter_mm=spec.prong_diameter_mm,
                               tip_diameter_mm=spec.prong_diameter_mm * 0.85,
                               height_mm=max(prong_len, 2.0),
                               angular_offset_deg=spec.prong_angular_offset_deg)
        prongs = build_prong_ring(gr, prong_spec)
        prongs = transform(prongs, translate=(0, 0, stone_z))
        # cut stone seat into basket+prongs union? keep separate components
        metal_parts = [basket, prongs]
        # Structural shoulder bridges: the shank top is cut away for the
        # head opening, so WITHOUT bridges the metal union is disconnected
        # (found by E2E validation). Two tubes embed into the shank
        # shoulders and the basket base.
        opening_half = max(spec.stone_diameter_mm * 0.75, 4.0) / 2.0
        bx = opening_half + 1.0
        z_sh = outer_r * 0.86          # inside shank material (7.5..9.5 band)
        z_base = stone_z + bottom_local
        for sx in (-1, 1):
            pts = np.array([
                (sx * bx, 0.0, z_sh),
                (sx * (bx + 0.6), 0.0, z_sh + 0.9),
                (sx * 2.35, 0.0, z_base + 0.55),
                (sx * 1.6, 0.0, z_base + 0.35),
            ])
            from jewelforge.core.mesh import tube_along_polyline
            for sy in (-0.55, 0.55):
                b = tube_along_polyline(
                    pts + np.array([0, sy, 0]), 0.7, segments=14)
                metal_parts.append(b)
        if spec.cathedral:
            # cathedral arches: two ramps from shank shoulders to basket
            for sx in (-1, 1):
                pts = np.array([
                    (sx * (gr + 3.5), 0, rail_r - 1.0),
                    (sx * (gr + 2.2), 0, rail_r + 1.4),
                    (sx * (gr + 0.8), 0, stone_z - 1.0),
                    (sx * (gr + 0.3), 0, stone_z + 0.4),
                ])
                from jewelforge.core.mesh import tube_along_polyline
                arch = tube_along_polyline(pts, 0.8, segments=14)
                arch2 = arch.copy()
                arch2.apply_transform(
                    trimesh.transformations.translation_matrix((0, 0.9, 0)))
                arch3 = arch.copy()
                arch3.apply_transform(
                    trimesh.transformations.translation_matrix((0, -0.9, 0)))
                metal_parts += [arch, arch2, arch3]
        head_mesh = boolean_union(metal_parts)
        head_type = ComponentType.HEAD
        prong_comp = Component(
            id=new_id("cmp"), type=ComponentType.PRONG,
            name=f"Prongs ({spec.prong_count})",
            parameters={"count": spec.prong_count,
                        "diameter_mm": spec.prong_diameter_mm,
                        "angular_offset_deg": spec.prong_angular_offset_deg},
            dimensions=Dimensions(diameter_mm=spec.prong_diameter_mm),
            material=head_metal, parent=None,
            provenance={"geometry": Provenance.INFERRED},
            confidence=0.85,
            assumptions=["prong lean and tip geometry follow common 4-prong "
                         "solitaire practice; exact overlap is a design choice"],
            mesh=None)  # merged into head
    else:  # bezel
        outer_r = inner_d / 2.0 + spec.shank_thickness_mm
        bottom_local = (outer_r - 0.45) - stone_z
        bezel = build_bezel(gr, wall_mm=0.6, height_mm=1.6,
                            stone_depth=gem.depth,
                            bottom_z=bottom_local)
        bezel = transform(bezel, translate=(0, 0, stone_z))
        head_mesh = bezel
        head_type = ComponentType.BEZEL
        prong_comp = None

    head_c = Component(id=new_id("cmp"), type=head_type,
                       name="Head",
                       parameters={"setting": spec.setting,
                                   "girdle_radius_mm": gr},
                       dimensions=Dimensions(
                           diameter_mm=spec.stone_diameter_mm,
                           height_mm=gem.depth),
                       material=head_metal,
                       provenance={"geometry": Provenance.INFERRED},
                       confidence=0.85,
                       assumptions=["head sized to stone girdle with standard "
                                    "seat clearance; basket style is a "
                                    "design prior, not observed from an image"],
                       mesh=head_mesh)
    asm.add(head_c)

    stone_c = Component(id=new_id("cmp"), type=ComponentType.STONE,
                        name=f"{spec.stone_material} {spec.stone_cut}",
                        parameters={"cut": spec.stone_cut,
                                    "diameter_mm": spec.stone_diameter_mm,
                                    "depth_pct": spec.stone_depth_pct,
                                    "carat": round(gem_weight_carat(gem), 3)},
                        dimensions=Dimensions(
                            diameter_mm=spec.stone_diameter_mm,
                            height_mm=gem.depth),
                        material=spec.stone_material,
                        parent=head_c.id,
                        provenance={"dimensions": Provenance.USER_SUPPLIED},
                        confidence=1.0,
                        assumptions=[],
                        mesh=stone_mesh_w)
    asm.add(stone_c)

    # ---- accent (pave) stones on shoulders --------------------------------
    if spec.accent_stones > 0:
        n = spec.accent_stones
        a_r = spec.accent_stone_diameter_mm / 2.0
        a_gem = GemSpec(cut="round_brilliant",
                        diameter_mm=spec.accent_stone_diameter_mm,
                        material=spec.stone_material)
        a_mesh_base = build_gem(a_gem)
        half = n // 2
        for side in (-1, 1):
            for i in range(half if side > 0 else n - half):
                idx = i if side > 0 else i + half
                # place along shoulder arc from top opening outward
                frac = (idx + 1) / (n + 1)
                ang = math.radians(18 + frac * 55) * side  # from +Z toward sides
                # shoulder position on the rail (XZ circle, width along Y)
                r_place = rail_r + spec.shank_thickness_mm * 0.15
                x = r_place * math.sin(ang) * 0  # keep on top arc: angle from Z
                # parametrize: top opening spans ±; walk angle from vertical
                theta = math.radians(20 + frac * 50)  # from +Z axis toward +X
                px = r_place * math.sin(theta) * (1 if side > 0 else -1)
                pz = r_place * math.cos(theta)
                m = transform(a_mesh_base,
                              translate=(px, 0.0, pz + 0.15))
                c = Component(id=new_id("cmp"),
                              type=ComponentType.PAVE_STONE,
                              name=f"Accent stone {idx + 1}",
                              parameters={"diameter_mm":
                                          spec.accent_stone_diameter_mm},
                              dimensions=Dimensions(
                                  diameter_mm=spec.accent_stone_diameter_mm),
                              material=spec.stone_material,
                              parent=shank_c.id,
                              provenance={"geometry": Provenance.INFERRED},
                              confidence=0.7,
                              assumptions=["pave spacing estimated; seats not "
                                           "cut in shank in this version "
                                           "(accent stones sit proud)"],
                              mesh=m)
                asm.add(c)
                shank_c.assumptions.append(
                    "accent stones are surface-mounted (no seat cut) — "
                    "INCOMPLETE: seat milling planned")

    asm.metadata["stone_carat_total"] = round(
        sum(float(c.parameters.get("carat", 0))
            for c in asm.by_type(ComponentType.STONE)
            + asm.by_type(ComponentType.PAVE_STONE)), 3)
    asm.metadata["builder_frame"] = ("ring axis = Y (finger through Y); "
                                     "rail in XZ plane; stone table = +Z")
    return asm


@dataclass
class PlainBandSpec:
    size_system: str = "us"
    size_value: float = 7.0
    width_mm: float = 4.0
    thickness_mm: float = 1.8
    profile: str = "comfort_fit"
    metal: str = "gold_18k_yellow"
    engraving_text: str = ""
    name: str = "Plain Band"


def build_plain_band(spec: PlainBandSpec) -> Assembly:
    size = resolve_size(spec.size_system, spec.size_value)
    inner_d = size.diameter_mm
    asm = Assembly(id=new_id("asm"), name=spec.name, category="ring",
                   parameters={"inner_diameter_mm": inner_d,
                               "width_mm": spec.width_mm,
                               "thickness_mm": spec.thickness_mm,
                               "profile": spec.profile,
                               "metal": spec.metal},
                   metadata={"size_table": size.to_dict(),
                             "builder": "build_plain_band",
                             "builder_version": "1.0"})
    shank = build_shank(ShankSpec(inner_diameter_mm=inner_d,
                                  width_mm=spec.width_mm,
                                  thickness_mm=spec.thickness_mm,
                                  profile=spec.profile))
    c = Component(id=new_id("cmp"), type=ComponentType.SHANK,
                  name="Band",
                  parameters={"profile": spec.profile},
                  dimensions=Dimensions(diameter_mm=inner_d,
                                        width_mm=spec.width_mm,
                                        thickness_mm=spec.thickness_mm),
                  material=spec.metal,
                  provenance={"size": Provenance.USER_SUPPLIED},
                  confidence=1.0, mesh=shank)
    asm.add(c)
    return asm
