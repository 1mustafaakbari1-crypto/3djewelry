"""Stone settings: prongs, bezels, baskets, seats (spec §07).

All builders return watertight meshes (manifold-friendly) in local stone
coordinates: girdle plane at z=0, stone table up (+z), stone centered on Z.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import List, Optional

import numpy as np
import trimesh

from jewelforge.core.mesh import as_mesh, boolean_union, transform


@dataclass
class ProngSpec:
    count: int = 4
    diameter_mm: float = 0.9          # prong shaft diameter at base
    tip_diameter_mm: float = 0.75     # at the bend over the stone
    height_mm: float = 4.0            # from basket base to tip
    lean_deg: float = 18.0            # inward lean over girdle
    angular_offset_deg: float = 0.0   # rotation about Z (4-prong often +45)
    seat_bite_mm: float = 0.5         # how far tip overlaps girdle from outside


def _tapered_cylinder(r0: float, r1: float, h: float, segments: int = 24,
                      bend_deg: float = 0.0, bend_r: float = 3.0) -> trimesh.Trimesh:
    """Cylinder along +Z from z=0 (radius r0) to z=h (radius r1);
    optional simple lean (rotation about Y at base)."""
    zs = np.linspace(0, h, 8)
    prof = []
    for z in zs:
        t = z / h if h > 0 else 0
        r = r0 + (r1 - r0) * t
        prof.append((r, z))
    # closed profile: out bottom, up side, across top, down axis
    pts = []
    for r, z in prof:
        pts.append([r, z])
    pts.append([0.0, h])
    pts.append([0.0, 0.0])
    pts.append(pts[0].copy())
    m = lathe_local(np.array(pts), segments)
    if abs(bend_deg) > 1e-6:
        m = transform(m, rotate_deg=(0, bend_deg, 0))
    return m


def lathe_local(profile: np.ndarray, segments: int) -> trimesh.Trimesh:
    from jewelforge.core.mesh import lathe
    return lathe(profile, segments=segments, closed=True)


def build_prong_ring(girdle_radius: float, spec: ProngSpec) -> trimesh.Trimesh:
    """Four-or-N prongs arranged around the girdle, leaning INWARD over it.

    Frame: girdle plane z=0, stone axis +Z. Prong bases sit at z=-0.2 so
    they embed in the basket seat ring (z 0..0.9, radius gr+0.35 .. gr+1.15).
    Lean: rotation about the local tangent axis by -lean_deg tilts the
    shaft from +Z toward the stone axis (a +theta rotation tilts OUTWARD).
    """
    from jewelforge.core.mesh import _ensure_outward
    prongs = []
    r_base = girdle_radius + spec.diameter_mm * 0.4
    base_z = -0.2
    for i in range(spec.count):
        a = math.radians(spec.angular_offset_deg + 360.0 * i / spec.count)
        cx, cy = r_base * math.cos(a), r_base * math.sin(a)
        h = spec.height_mm
        p = _tapered_cylinder(spec.diameter_mm / 2, spec.tip_diameter_mm / 2,
                              h, bend_deg=0.0)
        p = transform(p, translate=(cx, cy, base_z))
        t = np.array([-math.sin(a), math.cos(a), 0.0])
        rot = trimesh.transformations.rotation_matrix(
            math.radians(-spec.lean_deg), t, point=(cx, cy, base_z))
        p.apply_transform(rot)
        _ensure_outward(p)
        prongs.append(p)
    return boolean_union(prongs)


def build_basket(girdle_radius, stone_depth: float,
                 base_radius: Optional[float] = None,
                 bottom_z: Optional[float] = None) -> trimesh.Trimesh:
    """Under-basket: gallery seat ring + struts down to a base ring.

    bottom_z: local z (girdle plane = 0) where the base ring sits.
    MUST be provided by assemblies so the base lands on the shank
    shoulders instead of protruding into the finger hole (bug found in
    E2E: default stone_depth-derived base sat ~3 mm inside the hole and
    left the metal union disconnected). Falls back to stone_depth only
    for standalone tests.
    """
    gr = float(girdle_radius)
    seat_r = gr + 0.35
    seat_t = 0.8
    # Seat ring: inner radius MUST clear the girdle (gr + clearance) or the
    # lip cuts into the stone crown (observed 0.4 mm3 interference).
    # The girdle rests on the prongs; this ring is the under-gallery.
    clear = gr + 0.15
    prof = np.array([
        [clear, 0.0], [seat_r + seat_t, 0.0],
        [seat_r + seat_t, 0.9], [clear, 0.9],
        [clear, 0.0],
    ])
    from jewelforge.core.mesh import lathe
    seat = lathe(prof, segments=64, closed=True)
    parts = [seat]
    n_strut = 4
    br = base_radius if base_radius is not None else gr * 0.45
    bz = bottom_z if bottom_z is not None else (-stone_depth - 1.6)
    for i in range(n_strut):
        a = math.radians(45 + 90 * i)
        x0, y0 = (seat_r) * math.cos(a), (seat_r) * math.sin(a)
        x1, y1 = br * math.cos(a), br * math.sin(a)
        ts = np.linspace(0, 1, 6)
        pts = np.array([(x0 + (x1 - x0) * t,
                         y0 + (y1 - y0) * t,
                         0.6 + (bz - 0.6) * t) for t in ts])
        strut = _tube(pts, 0.45, 10)
        parts.append(strut)
    # base ring at bottom_z .. bottom_z+0.8
    base_prof = np.array([
        [br - 0.6, bz - 0.4], [br + 0.6, bz - 0.4],
        [br + 0.6, bz + 0.4], [br - 0.6, bz + 0.4],
        [br - 0.6, bz - 0.4],
    ])
    parts.append(lathe(base_prof, segments=48, closed=True))
    return boolean_union(parts)


def _tube(points: np.ndarray, radius: float, segments: int = 12) -> trimesh.Trimesh:
    from jewelforge.core.mesh import tube_along_polyline
    return tube_along_polyline(points, radius, segments=segments)


def build_bezel(girdle_radius: float, wall_mm: float = 0.6,
                height_mm: float = 2.2, stone_depth: float = 3.0,
                inner_cut: bool = True,
                bottom_z: Optional[float] = None) -> trimesh.Trimesh:
    """Cylindrical bezel wall around a round stone, with seat recess.

    bottom_z: local z of the bezel skirt bottom (girdle=0). Keep it
    above the finger-hole intrusion zone (assemblies pass ~-2.9).
    """
    gr = girdle_radius
    ro = gr + wall_mm
    bz = bottom_z if bottom_z is not None else -stone_depth - 1.0
    prof = np.array([
        [ro, bz], [ro, height_mm],
        [gr + 0.1, height_mm], [gr + 0.1, 0.0],
        [gr - 0.4, -0.35], [gr - 0.4, bz],
        [ro, bz],
    ])
    from jewelforge.core.mesh import lathe
    return lathe(prof, segments=96, closed=True)


def build_stone_seat(girdle_radius: float, depth: float) -> trimesh.Trimesh:
    """Recess cutter: negative volume to cut a seat into metal."""
    gr = girdle_radius
    prof = np.array([
        [0.0, -depth], [gr + 0.15, -depth * 0.25],
        [gr + 0.15, 0.2], [0.0, 0.2], [0.0, -depth],
    ])
    from jewelforge.core.mesh import lathe
    return lathe(prof, segments=64, closed=True)
