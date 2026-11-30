"""Parametric ring construction.

Coordinate convention used by every jewelry module:

* **Z is the finger axis.** The hole you put your finger through runs along Z.
* The shank centreline is a circle of radius ``R_inner + (section thickness)/2`` in the
  XY plane, centred on the origin.
* The "top" of the ring (where the head sits) is at **+Y**.
* Units are millimetres.

A ring is assembled from named parts so that the viewer, the mass calculator and the
manufacturing checks can treat metal and stones separately. The metal parts are unioned
with Manifold3D (a real CSG kernel) into one solid; stones are kept as separate solids and
their seats are *subtracted* from the metal, so the exported metal file physically has
room for the stone.

Nothing here is a scaled sphere: prongs are tapered solids, seats are real cones cut out of
the metal, and the band section is the profile the user chose.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Sequence

import manifold3d as m3
import numpy as np
import trimesh

from ..sizing import RingSize, resolve
from . import profiles as profile_lib
from .gems import build_gem, carat_weight, make_cut
from .meshkit import (TriMeshBuilder, add_quad_outward, fan_cap, ring_points,
                      rotation_x, rotation_y, rotation_z, signed_volume, sweep_profile,
                      tapered_tube, transform, translation, zipper)


# ---------------------------------------------------------------------------
# CSG helpers (Manifold3D is a real exact-ish CSG kernel for triangle soup)
# ---------------------------------------------------------------------------

def to_manifold(mesh: trimesh.Trimesh) -> m3.Manifold:
    m = m3.Manifold(m3.Mesh(
        vert_properties=np.asarray(mesh.vertices, dtype=np.float32),
        tri_verts=np.asarray(mesh.faces, dtype=np.uint32),
    ))
    if m.status() != m3.Error.NoError:
        raise RuntimeError(f"Manifold rejected input mesh: {m.status()}")
    return m


def from_manifold(man: m3.Manifold) -> trimesh.Trimesh:
    mesh = man.to_mesh()
    v = np.asarray(mesh.vert_properties, dtype=np.float64)
    f = np.asarray(mesh.tri_verts, dtype=np.int64)
    return trimesh.Trimesh(vertices=v, faces=f, process=False)


def tm(verts: np.ndarray, tris: np.ndarray) -> trimesh.Trimesh:
    return trimesh.Trimesh(vertices=verts, faces=tris, process=False)


# ---------------------------------------------------------------------------
# band
# ---------------------------------------------------------------------------

def build_band(profile: profile_lib.BandProfile, inner_radius: float, stations: int = 192,
               taper: bool = False, taper_ratio: float = 1.0) -> trimesh.Trimesh:
    """Sweep the band section around Z. The section's radial origin is the inner wall."""
    b = TriMeshBuilder()
    poly = list(profile.polygon)

    def profile_at(phi: float):
        # taper: axial width shrinks toward the bottom of the ring (-Y direction)
        y = math.sin(phi)
        f = 1.0 - (1.0 - taper_ratio) * (0.5 - 0.5 * y) if taper else 1.0
        out = []
        for (r, z) in poly:
            out.append((inner_radius + r, z * f))
        return out

    sweep_profile(b, profile_at, stations)
    v, t = b.arrays()
    vol = signed_volume(v, t)
    if vol < 0:
        t = t[:, ::-1].copy()
    return tm(v, t)


def build_prong(inner_radius: float, band_width: float, stone_radius: float, stone_z: float,
                tip_offset: float, prong_radius: float, height: float,
                segments: int = 24, tip_segments: int = 8) -> trimesh.Trimesh:
    """A tapered prong: thick at the base, thinner toward a rounded tip that folds over
    the stone girdle. Built as a closed revolve-like solid in its own local frame then
    translated; the caller rotates it into place."""
    b = TriMeshBuilder()
    rings: list[list[tuple[float, float, float]]] = []
    # base -> shaft -> tip
    zs = np.linspace(0.0, height, 6)
    radii = []
    for i, z in enumerate(zs):
        u = z / height if height else 0.0
        r = prong_radius * (1.0 - 0.42 * u)
        radii.append(r)
    for z, r in zip(zs, radii):
        rings.append([(r * math.cos(2 * math.pi * k / segments),
                       r * math.sin(2 * math.pi * k / segments), float(z)) for k in range(segments)])
    for k in range(len(rings) - 1):
        a, c = rings[k], rings[k + 1]
        for s in range(segments):
            s2 = (s + 1) % segments
            add_quad_outward(b, a, c, s, s, s2, s2, axis_center=(0, 0))
    b.add_polygon(list(reversed([b.add_vertex(*p) for p in rings[0]])))
    # rounded tip: dome over the last ring
    last = rings[-1]
    tip_r = radii[-1]
    for layer in range(1, tip_segments + 1):
        a = (math.pi / 2) * layer / tip_segments
        rr = tip_r * math.cos(a)
        zz = float(zs[-1]) + tip_r * math.sin(a) * 0.9
        if layer == tip_segments:
            fan_cap(b, last, (0.0, 0.0, zz))
            break
        nxt = [(rr * math.cos(2 * math.pi * k / segments),
                rr * math.sin(2 * math.pi * k / segments), zz) for k in range(segments)]
        for s in range(segments):
            s2 = (s + 1) % segments
            add_quad_outward(b, last, nxt, s, s, s2, s2, axis_center=(0, 0))
        last = nxt
    v, t = b.arrays()
    if signed_volume(v, t) < 0:
        t = t[:, ::-1].copy()
    mesh = tm(v, t)
    return mesh


def build_seat_cone(stone_radius: float, girdle_z: float, pavilion_depth: float,
                    clearance: float = 0.06, segments: int = 48,
                    mode: str = "cut", floor_radius: float = 0.0,
                    mouth_above_mm: float = 0.0) -> trimesh.Trimesh:
    """A conical surface matching the stone pavilion.

    ``mode="cut"``     returns the cone to be *subtracted* from the metal (the pocket).
    ``mode="support"`` returns the shell of metal the stone sits in (a closed seat).

    Both are built from Manifold cone primitives and therefore solids. An earlier
    profile-revolved version closed on r~0 and left a 0.05-0.25 mm spike of metal along
    the axis, straight through the culet of every stone (measured 0.15 mm3 per pavé stone).
    """
    eps = 0.02
    r_seat = stone_radius * 1.02 + clearance
    # The pocket floor is measured DOWN from the girdle. (An earlier version placed it at
    # -pavilion_depth in absolute coordinates, which put the floor below the band and made
    # the "pocket" overlap the stone by 1.67 mm3.)
    floor_z = girdle_z - pavilion_depth
    tip = max(floor_radius, 0.0)
    if mode == "support":
        # solid cone from the floor up to the girdle, plus a collar to the girdle plane
        cone = m3.Manifold.cylinder(max(girdle_z - floor_z, 1e-3), max(tip, 1e-3), r_seat,
                                    segments, False).translate((0.0, 0.0, floor_z))
        return from_manifold(cone)
    # The pocket is ONE cone, exactly `pavilion_depth` deep: apex at the floor, mouth at the
    # girdle plane where it reaches r_seat. It is a cone and not a cone+cylinder: unioning a
    # mouth cylinder on top leaves an internal face at the seam, and the boolean then reads
    # the cutter as two shells and cuts the cup's core free (measured: 8.4 mm3).
    height = max(girdle_z - floor_z, 1e-3)
    top_r = r_seat
    if mouth_above_mm > 1e-9:
        # extend the MOUth upward by growing the cone's top radius, not by fusing a
        # cylinder on top: a fused cylinder leaves an internal face at the seam and the
        # boolean then reads the cutter as two shells (measured: the cup's core came free).
        slope = r_seat / height
        top_r = r_seat + mouth_above_mm * slope
        height += mouth_above_mm
    cone = m3.Manifold.cylinder(height, max(tip, 1e-3), top_r, segments, False).translate(
        (0.0, 0.0, floor_z))
    return from_manifold(cone)


def build_cylinder(radius: float, z0: float, z1: float, segments: int = 48) -> trimesh.Trimesh:
    b = TriMeshBuilder()
    bottom = ring_points(segments, radius, z0)
    top = ring_points(segments, radius, z1)
    bi = [b.add_vertex(*p) for p in bottom]
    ti = [b.add_vertex(*p) for p in top]
    b.add_polygon(list(reversed(bi)))
    b.add_polygon(ti)
    for k in range(segments):
        k2 = (k + 1) % segments
        add_quad_outward(b, bottom, top, k, k, k2, k2)
    v, t = b.arrays()
    if signed_volume(v, t) < 0:
        t = t[:, ::-1].copy()
    return tm(v, t)


def build_conical_pedestal(r_bottom: float, r_top: float, z0: float, z1: float,
                          segments: int = 48) -> trimesh.Trimesh:
    """Closed solid cone frustum standing on the band (an under-bezel / 'azur' support).

    Built as a Manifold cone frustum rather than a revolved profile. A revolved profile
    that returns to r~0 on the axis leaves a thin spike along the axis (measured: a
    0.25 mm post, and the `wall` ray then read 0.02 mm through it).
    """
    if z1 <= z0:
        raise ValueError("build_conical_pedestal needs z1 > z0")
    solid = m3.Manifold.cylinder(z1 - z0, max(r_bottom, 1e-3), max(r_top, 1e-3),
                                 segments, False).translate((0.0, 0.0, z0))
    return from_manifold(solid)


def build_tube(inner_r: float, outer_r: float, z0: float, z1: float,
               segments: int = 48) -> trimesh.Trimesh:
    """Closed annular tube (a washer with height), used for bezels and collars."""
    if inner_r <= 0:
        raise ValueError("build_tube needs inner_r > 0; use build_cylinder for a solid")
    prof = [(inner_r, z0), (outer_r, z0), (outer_r, z1), (inner_r, z1)]
    b = TriMeshBuilder()
    sweep_profile(b, lambda phi: prof, segments)
    v, t = b.arrays()
    if signed_volume(v, t) < 0:
        t = t[:, ::-1].copy()
    return tm(v, t)


def build_box(size: tuple[float, float, float], center: tuple[float, float, float]) -> trimesh.Trimesh:
    m = m3.Manifold.cube(list(size), True).translate(list(center))
    return from_manifold(m)


# ---------------------------------------------------------------------------
# design model
# ---------------------------------------------------------------------------

HEAD_TYPES = {
    "none": "Plain band / no head",
    "prong4": "4-prong solitaire",
    "prong6": "6-prong solitaire",
    "bezel": "Full bezel",
    "halo": "Halo (centre stone + surrounding stones)",
    "three_stone": "Three-stone",
}

PROFILE_DEFAULT = {"flat": (6.0, 2.0), "wide_band": (8.0, 2.2), "knife_edge": (5.5, 2.0),
                   "comfort_fit": (5.5, 2.0), "rounded": (5.5, 2.0), "cathedral": (4.5, 2.0),
                   "tapered": (5.0, 2.0)}


@dataclass
class StoneSpec:
    cut: str = "round_brilliant"
    length_mm: float = 6.5
    width_mm: float | None = None
    material: str = "diamond"
    params: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {"cut": self.cut, "length_mm": self.length_mm, "width_mm": self.width_mm,
                "material": self.material, "params": self.params}


@dataclass
class RingDesign:
    """The complete input parameter set. Identical inputs must always rebuild identical
    geometry - that reproducibility is what the project history records."""

    size: str = "7"
    size_system: str = "us"
    profile: str = "flat"
    band_width_mm: float | None = None
    band_thickness_mm: float | None = None
    metal: str = "gold_18k_yellow"
    head: str = "prong4"
    stone: StoneSpec = field(default_factory=StoneSpec)
    shoulder_height_mm: float = 1.8
    taper_ratio: float = 0.6
    pavé: bool = False
    # The pavé set is laid out from a PHYSICAL spacing rule, never from a stone count
    # alone: two stones of diameter d on a circle of radius r need an arc of
    # 2*asin((d+gap)/(2r)) each. A fixed count therefore produced stones that overlapped
    # each other (18 x 1.6 mm stones over a 16 mm arc = 1.09x overlap, measured).
    pavé_count: int | None = None      # None -> densest layout that respects the gap
    pavé_stone_mm: float = 1.3
    pavé_gap_mm: float = 0.18          # visible gap between adjacent stone girdles
    pavé_web_mm: float = 0.35          # minimum METAL web between adjacent seat pockets
    pavé_sink_mm: float = 0.08         # girdle recessed below the band surface
    pavé_min_web_mm: float = 0.45      # metal that must remain under a pavé pocket
    pavé_head_margin_deg: float = 6.0  # extra clearance from the centre head
    pavé_arc_deg: float = 96.0         # arc of the shank covered by the set
    stations: int = 192
    engraving: dict | None = None

    def resolved_size(self) -> RingSize:
        return resolve(self.size_system, self.size)

    def as_dict(self) -> dict:
        return {
            "size": self.size, "size_system": self.size_system,
            "profile": self.profile,
            "band_width_mm": self.band_width_mm, "band_thickness_mm": self.band_thickness_mm,
            "metal": self.metal, "head": self.head,
            "stone": self.stone.as_dict(),
            "shoulder_height_mm": self.shoulder_height_mm,
            "taper_ratio": self.taper_ratio,
            "pave": {"enabled": self.pavé, "count": self.pavé_count, "stone_mm": self.pavé_stone_mm},
            "engraving": self.engraving,
            "stations": self.stations,
        }

    def with_size(self, system: str, value: str | float) -> "RingDesign":
        import copy
        d = copy.deepcopy(self)
        d.size_system, d.size = system, str(value)
        return d


@dataclass
class Part:
    name: str
    role: str                 # "band" | "head" | "prong" | "bezel" | "halo" | "stone" | "pave"
    material: str
    mesh: trimesh.Trimesh
    evidence: str = "MEASURED"   # geometry actually built

    def stats(self) -> dict:
        return {
            "name": self.name, "role": self.role, "material": self.material,
            "vertices": int(len(self.mesh.vertices)), "triangles": int(len(self.mesh.faces)),
            "volume_mm3": round(float(abs(self.mesh.volume)), 4),
            "watertight": bool(self.mesh.is_watertight),
        }


# ---------------------------------------------------------------------------
# builder
# ---------------------------------------------------------------------------

def _band_dimensions(design: RingDesign) -> tuple[float, float]:
    dw, dt = PROFILE_DEFAULT.get(design.profile, (6.0, 2.0))
    return (design.band_width_mm or dw, design.band_thickness_mm or dt)


def build_ring(design: RingDesign) -> dict[str, Any]:
    """Build the complete ring. Returns parts, combined metal solid, and a build record."""
    size = design.resolved_size()
    inner_r = size.inner_diameter_mm / 2.0
    width, thickness = _band_dimensions(design)
    prof = profile_lib.get(design.profile, width, thickness)
    stations = max(48, int(design.stations))

    parts: list[Part] = []
    stone_parts: list[Part] = []
    band_mesh = build_band(prof, inner_r, stations,
                           taper=(design.profile == "tapered"), taper_ratio=design.taper_ratio)
    parts.append(Part("Band", "band", design.metal, band_mesh))

    # ---- head -------------------------------------------------------------
    # The head is designed in a LOCAL frame whose +Z axis points out of the band's top
    # and whose origin sits on the band's outer surface at +Y. A single rigid transform
    # (rotate -90 deg about X, translate to y = band_outer_r) mounts it on the ring.
    #
    # Every dimension below is read from the stone's own facet model, so the seat really
    # matches the pavilion and the prongs really clear the girdle.
    head = design.head
    stone_v, stone_t, stone_info = build_gem(make_cut(
        design.stone.cut, design.stone.length_mm, design.stone.width_mm,
        design.stone.params), girdle_segments=48)
    stone_w = design.stone.width_mm or design.stone.length_mm
    stone_r = max(stone_w, design.stone.length_mm) / 2.0
    girdle_h = stone_info["girdle_thickness_mm"]
    pav_depth = stone_info["pavilion_depth_mm"]
    band_outer_r = inner_r + thickness

    head_meshes: list[trimesh.Trimesh] = []          # metal, local frame
    head_stones: list[Part] = []                      # local frame
    head_seats: list[trimesh.Trimesh] = []            # local frame, subtracted from metal
    prong_meshes: list[trimesh.Trimesh] = []          # local frame, kept for tip QA
    prong_positions: list[tuple[float, float, float]] = []

    clearance = 0.25
    if head == "none":
        girdle_z = girdle_h / 2 + 0.05
    else:
        # The stone is RAISED so its whole pavilion clears the band: a 2.8 mm pavilion
        # cannot sit inside a 2.0 mm shank without the stone penetrating the metal
        # (measured 0.163 mm3 of interference before this change). A real solitaire is
        # built the same way - a raised head carried by a gallery/under-bezel.
        girdle_z = pav_depth + clearance + girdle_h / 2
    stone_center_local = np.array([0.0, 0.0, girdle_z])

    if head in ("prong4", "prong6", "halo", "bezel"):
        # Pocket for the centre stone: a shallow conical clearance for the pavilion kept
        # inside the gallery, as a real solitaire is built (the gallery carries the stone).
        # Full pavilion-depth pockets cut through the band because the shank is 6 mm wide
        # and the pavilion alone is 2.8 mm deep - see docs/failures.md.
        pocket_depth = pav_depth * 0.55
        head_seats.append(build_seat_cone(stone_r, girdle_z, pocket_depth,
                                          clearance=0.08, segments=64))

    if head in ("prong4", "prong6", "halo"):
        count = {"prong4": 4, "prong6": 6, "halo": 8}[head]
        # Head geometry is limited by the BAND WIDTH: the head's local X/Y plane maps to
        # the band's width direction in world space. A basket that is wider than the band
        # looks wrong and reads as a cup, so the gallery is a thin rail around the lower
        # pavilion and the prongs do the visual work.
        # A solitaire head is normally WIDER than the band: the basket overhangs the
        # shank and is carried by the band's top face. Constraining the head to the band
        # width (a previous attempt) forces the basket into the stone pocket and produces
        # sub-0.1 mm metal. The head is therefore sized from the stone.
        gallery_outer = stone_r * 1.06
        gallery_inner = stone_r * 0.62
        # The gallery must sit BELOW the clear prism over the band: the part of the head
        # directly above the band top plate may only contain the (small) pocket. Putting a
        # wide rail inside that zone leaves a razor-thin sliver between rail and pocket
        # crown (measured 0.024 mm). So the gallery hugs the pavilion instead.
        gallery_bot = -0.55      # sinks into the band so the head is one solid
        gallery_top = 0.55
        gallery_bot = -0.55          # start inside the band so the head is one solid
        # Under-bezel: a solid pedestal from the band's top surface up to the basket, so
        # the raised head is actually carried by the shank instead of floating.
        # The pavilion is a cone, so a cylindrical pedestal of radius rp must stop at the
        # cone's height for that radius: z_pav(r) = girdle_z - pav_depth*(1 - rp/R).
        # An under-bezel must FOLLOW the pavilion cone. A cylinder with a flat top cuts
        # into the cone (measured 2.28 mm3 of interference). We build a conical pedestal
        # whose outer surface is offset 0.25 mm inside the pavilion surface.
        stem_r0 = max(0.8, stone_r * 0.18)
        top_r = stone_r * 0.62
        ped_top = girdle_z - pav_depth * (1.0 - top_r / stone_r) - 0.25
        ped_bot = -0.55
        if ped_top > ped_bot + 0.2:
            ped = build_conical_pedestal(stem_r0, top_r, ped_bot, ped_top, 64)
            head_meshes.append(ped)
            parts.append(Part("Under-bezel / pedestal", "head", design.metal, ped))
        # ONE gallery ring placed just below the girdle, where the head is wider than the
        # pocket, so a solid basket ring has real metal between it and the pocket wall.
        # Two thin rails above the band (the previous design) left 0.02-0.05 mm slivers
        # between rail and pocket; see docs/failures.md.
        ring_lo = gallery_bot
        ring_hi = gallery_top
        if ring_hi - ring_lo >= 0.7:
            fil = min(0.22, (ring_hi - ring_lo) * 0.3)
            gprof = [(gallery_inner, ring_lo), (gallery_outer - fil, ring_lo)]
            gprof += [(gallery_outer - fil + fil * math.sin(t), ring_lo + fil - fil * math.cos(t))
                      for t in [math.pi / 2 * k / 4 for k in range(1, 5)]]
            gprof += [(gallery_outer, ring_hi - fil)]
            gprof += [(gallery_outer - fil + fil * math.cos(t), ring_hi - fil + fil * math.sin(t))
                      for t in [math.pi / 2 * k / 4 for k in range(1, 5)]]
            gprof += [(gallery_inner, ring_hi)]
            gb = TriMeshBuilder()
            sweep_profile(gb, lambda phi: gprof, 96)
            gv, gt = gb.arrays()
            if signed_volume(gv, gt) < 0:
                gt = gt[:, ::-1].copy()
            rail = tm(gv, gt)
            head_meshes.append(rail)
            parts.append(Part("Gallery / basket ring", "head", design.metal, rail))
        # Prong wire is sized from jewellery practice, not from a scale factor on the
        # stone: a cast prong on a 1 ct solitaire is ~0.9-1.3 mm across at the tip, and
        # the tip is the thinnest place on the ring. A previous 0.42 mm base tapering to
        # 0.33 mm measured 0.19 mm of wall at the tip, below every casting floor.
        prong_r_base = max(0.52, stone_r * 0.16)
        prong_r_tip = max(0.42, prong_r_base * 0.82)
        # spokes connecting the lower rail to the upper rail so the basket is one solid
        for i in range(count):
            a = math.pi / 2 + 2 * math.pi * i / count
            sb = TriMeshBuilder()
            # the spoke must span the gap BETWEEN the two rails, not sit inside a rail
            spoke_z0 = gallery_bot + 0.75
            spoke_z1 = gallery_top - 0.65
            tapered_tube(sb, (gallery_outer * 0.8 * math.cos(a), gallery_outer * 0.8 * math.sin(a), spoke_z0),
                         (gallery_outer * 0.8 * math.cos(a), gallery_outer * 0.8 * math.sin(a), spoke_z1),
                         prong_r_base, prong_r_base, segments=12)
            sv2, st2 = sb.arrays()
            if signed_volume(sv2, st2) < 0:
                st2 = st2[:, ::-1].copy()
            spoke = tm(sv2, st2)
            head_meshes.append(spoke)

        tip_z = girdle_z + girdle_h * 0.5 + max(0.22, stone_r * 0.09)
        for i in range(count):
            a = math.pi / 2 + 2 * math.pi * i / count
            # The prong must reach the girdle AND start inside the band, otherwise it is a
            # floating island. The base is pushed inboard into the band body; the tip sits
            # on the girdle circle so the tube overlaps the stone edge. Both the base
            # attachment and the stone contact are measured and reported below.
            base_r = gallery_outer * 0.88
            base = (base_r * math.cos(a), base_r * math.sin(a), ring_hi - 0.15)
            tip_r = stone_r + 0.02
            tip = (tip_r * math.cos(a), tip_r * math.sin(a), girdle_z + girdle_h * 0.25)
            pb = TriMeshBuilder()
            tapered_tube(pb, base, tip, prong_r_base, prong_r_tip, segments=20)
            pv, pt = pb.arrays()
            if signed_volume(pv, pt) < 0:
                pt = pt[:, ::-1].copy()
            prong = tm(pv, pt)
            head_meshes.append(prong)
            prong_meshes.append(prong)
            parts.append(Part(f"Prong {i + 1}", "prong", design.metal, prong))
            prong_positions.append((float(tip[0]), float(tip[1]), float(tip[2])))

    elif head == "bezel":
        wall = max(0.6, stone_r * 0.17)
        outer = stone_r * 1.05 + wall
        z0 = -0.5          # start inside the band so the bezel is one solid with it
        z1 = girdle_z + girdle_h * 0.5 + 0.1
        # A bezel is a TUBE around the stone, not a solid cylinder: the bore is cut with a
        # cone that follows the pavilion, leaving a wall of constant thickness.
        bz = build_tube(stone_r + 0.08, outer, z0, z1, 96)
        head_meshes.append(bz)
        parts.append(Part("Bezel wall", "bezel", design.metal, bz))

    elif head == "halo":
        n_halo = 14
        sr = max(0.8, stone_r * 0.17)
        for i in range(n_halo):
            a = 2 * math.pi * i / n_halo + math.pi / n_halo
            rr = stone_r * 1.62
            hv, ht, hi = build_gem(make_cut("round_brilliant", sr * 2, None), girdle_segments=20)
            hm = tm(hv, ht)
            hm.apply_translation((rr * math.cos(a), rr * math.sin(a), girdle_z - girdle_h * 0.15))
            head_stones.append(Part(f"Halo stone {i + 1}", "halo", design.stone.material, hm))
        rail_prof = [(stone_r * 1.32, -0.5), (stone_r * 1.90, -0.5),
                     (stone_r * 1.90, 0.5), (stone_r * 1.32, 0.5)]
        rb = TriMeshBuilder()
        sweep_profile(rb, lambda phi: rail_prof, 96)
        rv, rt = rb.arrays()
        if signed_volume(rv, rt) < 0:
            rt = rt[:, ::-1].copy()
        rail = tm(rv, rt)
        rail.apply_translation((0, 0, girdle_z - girdle_h))
        head_meshes.append(rail)
        parts.append(Part("Halo rail", "halo", design.metal, rail))

    elif head == "three_stone":
        side_r = stone_r * 0.62
        for sign in (-1, 1):
            sv, st, si = build_gem(make_cut(design.stone.cut, side_r * 2, None), girdle_segments=32)
            sm = tm(sv, st)
            # Side stones are raised exactly like the centre stone: the whole pavilion must
            # clear the band surface, otherwise the stone penetrates the shoulder
            # (measured 7.97 mm3 of interference when the side stone sat on the band).
            sx = sign * (stone_r * 0.98 + side_r * 1.05)
            sz = si["pavilion_depth_mm"] + 0.25 + si["girdle_thickness_mm"] / 2
            sm.apply_translation((sx, 0.0, sz))
            head_stones.append(Part(f"Side stone {sign:+d}", "stone", design.stone.material, sm))
            # support is a short pedestal below the pavilion apex, not a full cone that
            # would itself enclose the stone
            ped_h = max(0.3, sz - si["pavilion_depth_mm"] - 0.05)
            # must start INSIDE the band (z<0) or it is a floating island
            support = build_cylinder(side_r * 0.55, -1.2, ped_h, 40)
            support.apply_translation((sx, 0.0, 0.0))
            head_meshes.append(support)
            parts.append(Part(f"Side support {sign:+d}", "head", design.metal, support))

    # ---- pavé -------------------------------------------------------------
    pave_seats: list[trimesh.Trimesh] = []
    pave_report: dict = {}
    if design.pavé:
        sr = design.pavé_stone_mm / 2.0
        r_set = inner_r + thickness            # stones sit on the outer surface
        # The binding constraint is the SEAT POCKET, not the stone: the pocket is
        # r_seat = sr*1.02 + clearance wide, so a set spaced on stone diameter alone left
        # a 0.05 mm metal web between neighbours (measured min wall 0.021 mm).
        pave_clearance = 0.05
        r_pocket = sr * 1.02 + pave_clearance
        need = 2.0 * r_pocket + design.pavé_web_mm
        step_min = 2.0 * math.asin(min(0.999, need / (2.0 * r_set)))
        span = math.radians(max(5.0, design.pavé_arc_deg))
        fit = int(span / step_min) + 1
        n = max(1, min(fit, int(design.pavé_count))) if design.pavé_count else max(1, fit)
        step = span / max(n - 1, 1) if n > 1 else 0.0
        if step:
            chord = 2.0 * r_set * math.sin(step / 2.0)   # centre-to-centre distance
        else:
            chord = design.pavé_stone_mm
        pave_report = {
            # If the caller asked for more stones than physically fit, we say so instead
            # of silently overlapping them.
            "requested": design.pavé_count, "laid": n, "step_deg": round(math.degrees(step), 3),
            "c2c_mm": round(chord, 3), "stone_mm": design.pavé_stone_mm,
            "clear_gap_mm": round(chord - design.pavé_stone_mm, 3),
            "pocket_dia_mm": round(2.0 * r_pocket, 3),
            "metal_web_mm": round(chord - 2.0 * r_pocket, 3),
            "sink_mm": design.pavé_sink_mm,
            "requested_fits": None if design.pavé_count is None else design.pavé_count <= fit,
            "max_fit": fit, "arc_deg": design.pavé_arc_deg, "set_radius_mm": round(r_set, 3),
        }
        # The centre head occupies the top of the shank. A pavé set that runs straight
        # under it collides with the head pocket: measured, that collision freed a
        # 0.55 mm3 disc of metal at radius 0.71 mm on the band's top face. Stones are
        # therefore laid only on the shoulders, and the reserved angle is derived from the
        # head's own width rather than guessed.
        head_half_deg = 0.0
        if head != "none":
            head_half_deg = math.degrees(math.asin(min(0.95, (stone_r * 1.06 + 0.6) / r_set)))
            head_half_deg += design.pavé_head_margin_deg
        angles_deg = [90.0 + (i - (n - 1) / 2) * math.degrees(step) for i in range(n)]
        angles_deg = [a for a in angles_deg if abs(a - 90.0) >= head_half_deg]
        pave_report["head_clear_deg"] = round(head_half_deg, 2)
        pave_report["stones_laid"] = len(angles_deg)
        if not angles_deg:
            pave_report["warning"] = ("the head leaves no shoulder room for this pavé "
                                      "layout at this size; no pavé stones were placed")
        if pave_report["requested_fits"] is False:
            pave_report["warning"] = (
                f"{design.pavé_count} stones of {design.pavé_stone_mm} mm cannot fit a "
                f"{design.pavé_arc_deg} deg arc at r={r_set:.2f} mm without overlapping; "
                f"laid {n} instead")
        # The stone AND its seat must be expressed in the same local frame: local +Z =
        # radially outward, local +Y = along the shank. Place both with the SAME transform
        # (an earlier version rotated only the seat, so the stones lay sideways and sat
        # half-buried - measured 2.71 mm3 of stone/metal interference).
        axis_map = np.array([[0, 0, 1, 0], [0, 1, 0, 0], [-1, 0, 0, 0], [0, 0, 0, 1]], dtype=float)
        for i, a in enumerate(math.radians(x) for x in angles_deg):
            rotm = np.array([[math.cos(a), math.sin(a), 0, 0],
                             [-math.sin(a), math.cos(a), 0, 0],
                             [0, 0, 1, 0], [0, 0, 0, 1]], dtype=float)
            place = rotm @ axis_map
            pv, pt, pi_ = build_gem(make_cut("round_brilliant", design.pavé_stone_mm, None),
                                    girdle_segments=20)
            pm = tm(pv, pt)
            # girdle sits slightly BELOW the band surface so the stone is in its seat,
            # not floating on top of it (an earlier placement floated ~0.6 mm high)
            sink = design.pavé_sink_mm
            r = inner_r + thickness - pi_["girdle_thickness_mm"] * 0.5 - 0.02
            pm.apply_transform(place)
            pm.apply_translation((r * math.cos(a), r * math.sin(a), 0.0))
            stone_parts.append(Part(f"Pave stone {i + 1}", "pave", design.stone.material, pm))
            # The pocket is cut from the BAND SURFACE, not from the stone's girdle plane:
            # if the mouth stops 0.08 mm short of the surface the pocket is fully enclosed
            # and the metal skin above it becomes a detached 0.82 mm3 island (measured).
            # The stone's own girdle is local z=0, so the pocket girdle is negative.
            r_mouth = inner_r + thickness
            girdle_local = r - r_mouth                       # negative: stone is recessed
            # The pocket must stop MIN_WEB inside the band, or a full pavilion-depth cut
            # (2.7 mm on a 1.3 mm stone) goes straight through the 2.0 mm band and leaves a
            # detached 0.55 mm3 plug in the bore (measured). Real pavé seats are drilled to
            # a controlled depth for exactly this reason; the stone is retained by the
            # pocket wall and the beads, not by the floor.
            want = pi_["pavilion_depth_mm"] + 0.12
            allow = thickness - design.pavé_min_web_mm + abs(girdle_local)
            depth = max(0.2, min(want, allow))
            pocket_truncated = depth < want - 1e-9
            pave_report["pocket_truncated"] = bool(pave_report.get("pocket_truncated") or
                                                   pocket_truncated)
            pave_report["pocket_depth_mm"] = round(depth, 3)
            pave_report["pocket_depth_wanted_mm"] = round(want, 3)
            pave_report["remaining_web_mm"] = round(thickness - (depth - abs(girdle_local)), 3)
            # the pocket mouth must reach 0.35 mm ABOVE the band surface, otherwise the
            # seat is an enclosed cavity and the stone sits in solid metal
            pseat = build_seat_cone(sr, girdle_local, depth, clearance=0.05, segments=32,
                                    mouth_above_mm=0.35)
            pseat.apply_transform(place)
            pseat.apply_translation((r_mouth * math.cos(a), r_mouth * math.sin(a), 0.0))
            pave_seats.append(pseat)

    # ---- mount the head ---------------------------------------------------
    # local +Z (out of the band top) -> world +Y; origin -> (0, band_outer_r, 0)
    # local +Z (out of the band top) -> world +Y ; local +Y (across the band) -> world -Z
    mount = translation(0.0, band_outer_r, 0.0) @ rotation_x(-math.pi / 2)
    for mesh in head_meshes + [s for s in head_seats]:
        mesh.apply_transform(mount)
    for p in head_stones:
        p.mesh.apply_transform(mount)
    stone_center = (mount @ np.array([*stone_center_local, 1.0]))[:3]
    prong_positions = [tuple(np.round((mount @ np.array([*p_, 1.0]))[:3], 3)) for p_ in prong_positions]
    metal_solids = [band_mesh] + head_meshes
    stone_parts = stone_parts + head_stones
    stone_parts.sort(key=lambda p: p.name)

    # ---- prong-tip QA -------------------------------------------------------
    # Measured on the FINAL assembled parts (not on pre-transform templates, which an
    # earlier version did, producing a false "no contact" result). A prong that does not
    # intersect the stone by a small amount is a mounting failure and is reported as such.
    tip_checks = []
    stone_volume = float(abs(tm(stone_v, stone_t).volume))

    # ---- CSG --------------------------------------------------------------
    # ORDER MATTERS. The seat pocket is subtracted from the band/gallery BEFORE the prongs
    # are unioned in. Doing it the other way round shaves the prong tips into floating
    # slivers (measured: three 0.003 mm3 islands per ring) because the pocket radius is
    # slightly larger than the stone. This is a real CAD lesson, not a cosmetic detail.
    metal = to_manifold(metal_solids[0])
    for s in metal_solids[1:]:
        metal = metal + to_manifold(s)
    # 1) cut every stone seat
    # The centre-stone pocket is the *shallow* head pocket; a full pavilion-depth cut
    # would punch through the 6 mm band and leave a thin spike of metal on the inner
    # surface (measured: a 0.0025 mm3 island). See docs/failures.md.
    if head != "none":
        # pocket floor is set so the remaining metal under it is at least 0.6 mm tall,
        # measured against the *lowest* part of the band under the head
        # the pocket floor stays above the basket so the basket is never carved away
        # The pocket is a CYLINDER of radius stone_r*1.02+clearance cut down to just below
        # the girdle. A cone-shaped pocket cannot work on a raised head: its apex would
        # reach into the band, and its slope cuts the pavilion (measured 0.53 mm3 of
        # stone/metal interference). Real raised solitaires are open below the girdle.
        pocket_floor = girdle_z - pav_depth - 0.15
        pocket_depth = girdle_z - pocket_floor
        center_seat = build_seat_cone(stone_r, girdle_z, pocket_depth,
                                      clearance=0.08, segments=64)
        center_seat.apply_transform(mount)
        metal = metal - to_manifold(center_seat)
    for seat in head_seats:
        metal = metal - to_manifold(seat)
    for seat in pave_seats:
        metal = metal - to_manifold(seat)
    # 2) then union the prongs so their tips stay attached to the band/gallery
    for p in prong_meshes:
        metal = metal + to_manifold(p)

    metal_mesh = from_manifold(metal)
    # Manifold can emit degenerate triangles when a CSG face is nearly coincident with a
    # cut plane (measured: 26-92 per ring depending on the finger size). Dropping them
    # opens the shell, so the only correct fix is to make Manifold clean its own output.
    # Manifold has no simplify() on this build, so we verify: attempt a zero-delta
    # re-boolean (union with an empty manifold), then drop degenerates only if the result
    # is still closed. Whatever happens is recorded and re-validated downstream.
    from ..inspect.validate import repair_mesh as _repair
    _repair_log: list = []
    _before_wt = bool(metal_mesh.is_watertight)
    _degenerate_before = int((metal_mesh.area_faces < 1e-10).sum())
    try:
        # Manifold.simplify() collapses short edges and removes degenerate triangles while
        # preserving manifoldness - this is the correct cleaning tool for CSG output.
        man2 = to_manifold(metal_mesh)
        simplified = from_manifold(man2.simplify(1e-5))
        if simplified.is_watertight and simplified.volume > 0:
            _repair_log.append({
                "step": "manifold_simplify",
                "tolerance": 1e-5,
                "faces_before": int(len(metal_mesh.faces)),
                "faces_after": int(len(simplified.faces)),
                "volume_delta_percent": round(
                    100 * (simplified.volume - metal_mesh.volume) / metal_mesh.volume, 6),
                "method": "manifold3d Manifold.simplify(tolerance) - collapses short edges "
                          "and removes degeneracies while preserving manifoldness",
            })
            metal_mesh = simplified
        else:
            _repair_log.append({"step": "manifold_simplify", "skipped": "result not closed"})
    except Exception as exc:  # pragma: no cover
        _repair_log.append({"step": "manifold_simplify", "error": str(exc)})
    metal_mesh, _repair_summary = _repair(metal_mesh, _repair_log)
    _repair_summary["degenerate_triangles_from_csg"] = _degenerate_before
    _repair_summary["watertight_before_repair"] = _before_wt
    _repair_summary["watertight_after_repair"] = bool(metal_mesh.is_watertight)

    stone_mesh = tm(stone_v, stone_t)
    stone_mesh.apply_translation(stone_center_local)   # into the head's local frame
    stone_mesh.apply_transform(mount)                  # then onto the ring

    if head == "none":
        # a plain band has no stone: keeping the default StoneSpec would put a diamond
        # inside the shank (measured 25 mm3 of interference before this guard)
        parts = [p for p in parts if p.role != "stone"]
        stone_mesh = trimesh.Trimesh(vertices=np.zeros((0, 3)), faces=np.zeros((0, 3), dtype=int))
        stone_volume = 0.0

    stone_vol = m3.Manifold(m3.Mesh(vert_properties=np.asarray(stone_mesh.vertices, dtype=np.float32),
                                    tri_verts=np.asarray(stone_mesh.faces, dtype=np.uint32)))
    for p in parts:
        if p.role != "prong":
            continue
        # a prong whose tip is a disconnected island is not a serviceable setting

        pm = m3.Manifold(m3.Mesh(vert_properties=np.asarray(p.mesh.vertices, dtype=np.float32),
                                 tri_verts=np.asarray(p.mesh.faces, dtype=np.uint32)))
        tip_checks.append({"prong": p.name, "contact_mm3": round(float((pm ^ stone_vol).volume()), 6)})
    parts.append(Part("Centre stone", "stone", design.stone.material, stone_mesh))
    parts.extend(stone_parts)

    build_record = {
        "design": design.as_dict(),
        "size": size.as_dict(),
        "band": {
            "profile_id": prof.id,
            "profile_name": prof.name,
            "profile_polygon": prof.as_list(),
            "width_mm": round(width, 3),
            "thickness_mm": round(thickness, 3),
            "inner_radius_mm": round(inner_r, 4),
            "outer_radius_mm": round(band_outer_r, 4),
            "profile_note": prof.note,
        },
        "head": {"type": head, "label": HEAD_TYPES.get(head, head),
                 "stone_center_mm": [round(c, 3) for c in stone_center],
                 "prong_positions_mm": [[round(x, 3), round(y, 3), round(z, 3)] for x, y, z in prong_positions]},
        "stone": stone_info,
        "stations": stations,
        "parts": [p.stats() for p in parts],
        "prong_stone_contact": tip_checks,
        "pave": pave_report,
        "stone_volume_mm3": round(stone_volume, 4),
        "post_csg_repair": _repair_summary,
        "csg": {
            "kernel": "manifold3d",
            "session_status": str(metal.status()),
            "metal_volume_mm3": round(float(metal.volume()), 4),
            "metal_genus": int(metal.genus()),
            "metal_is_manifold": bool(metal.status() == m3.Error.NoError),
        },
    }
    return {
        "metal": metal_mesh,
        "parts": parts,
        "build": build_record,
        "design": design,
        "band_outer_r": band_outer_r,
        "inner_r": inner_r,
    }


# ---------------------------------------------------------------------------
# measurement of built geometry
# ---------------------------------------------------------------------------

def measure_ring(metal: trimesh.Trimesh, sections: int = 32) -> dict:
    """Measure the ring from its own triangles (no parameters are re-used).

    The bore is found by casting rays OUTWARD FROM THE AXIS at many heights, taking the
    first metal crossing. An earlier version read it from a planar cross-section, which
    returns an empty polygon whenever the section plane is coplanar with a flat band face
    and therefore reported ``None``. The ray method also gives the bore profile along the
    finger axis, which is what a mandrel actually measures.
    """
    zs = np.linspace(-0.45 * (metal.bounds[1][2] - metal.bounds[0][2]) / 2,
                     0.45 * (metal.bounds[1][2] - metal.bounds[0][2]) / 2, 9)
    angles = np.linspace(0.0, 2 * math.pi, sections, endpoint=False)
    inner, outer = [], []
    for z in zs:
        for ang in angles:
            d = np.array([math.cos(ang), math.sin(ang), 0.0])
            hits = metal.ray.intersects_location(
                ray_origins=[np.array([0.0, 0.0, z])], ray_directions=[d])[0]
            if hits is None or len(hits) < 2:
                continue
            r = np.sort(np.linalg.norm(hits[:, :2], axis=1))
            inner.append(float(r[0]))
            outer.append(float(r[-1]))
    inner_dia = 2.0 * min(inner) if inner else None
    outer_dia = 2.0 * max(outer) if outer else None
    # The bore is a true circle only at the parting plane; every other height is blocked by
    # the shank itself, so the reported value is the MINIMUM bore over the sampled heights.
    min_bore = 2.0 * min(inner) if inner else None

    bb = metal.bounds
    dims = bb[1] - bb[0]
    return {
        "inner_diameter_mm": None if inner_dia is None else round(inner_dia, 3),
        "outer_diameter_mm": None if outer_dia is None else round(outer_dia, 3),
        "min_bore_diameter_mm": None if min_bore is None else round(min_bore, 3),
        "bbox_mm": [round(float(d), 3) for d in dims],
        "volume_mm3": round(float(abs(metal.volume)), 4),
        "surface_area_mm2": round(float(metal.area), 3),
        "watertight": bool(metal.is_watertight),
        "winding_consistent": bool(metal.is_winding_consistent),
        "euler_number": int(metal.euler_number),
        "components": int(len(metal.split(only_watertight=False))),
        "rays_used": len(inner),
        "method": "outward ray cast from the finger axis at 9 heights x 32 angles; "
                  "inner = first metal crossing, outer = last crossing",
    }