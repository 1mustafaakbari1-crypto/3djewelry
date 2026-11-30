"""Parametric ring shanks (spec §07, §08).

A shank is a closed profile revolved around the ring axis (Z = finger axis
convention: ring lies in XY plane, finger through Z... here we use the
jewelry convention: ring axis = Z, rail circle in XY plane, so the ring's
inner hole is coaxial with Z).

Profiles (cross-section in the (r,z) half-plane, r = distance from axis):
  * flat         — rectangular band
  * rounded      — D-shaped / comfort outer, flat inner
  * comfort_fit  — rounded outer + slightly convex inner (typical comfort)
  * knife_edge  — triangular outer peak
  * tapered      — width tapers with angle (half-way shoulders)
  * wide_band    — flat with large width
  * cathedral    — shoulders rise toward the head (built in assembly; this
                   profile handles the base annulus)

The shank module only produces the annular body; shoulders/head are added
by the assembly builder so resizing can rebuild the shank while keeping
the head fixed (spec §08: DO NOT uniformly scale).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable, List, Tuple

import numpy as np
import trimesh

from jewelforge.core.mesh import lathe


@dataclass
class ShankSpec:
    inner_diameter_mm: float = 16.5      # US 6 default
    width_mm: float = 2.5               # axial width (z)
    thickness_mm: float = 1.8            # radial wall (outer - inner)
    profile: str = "comfort_fit"        # flat|rounded|comfort_fit|knife_edge|wide_band
    segments: int = 128
    taper_half_angle_deg: float = 0.0   # for tapered: width at shoulders
    comfort_inner_bulge_mm: float = 0.25

    @property
    def inner_radius(self) -> float:
        return self.inner_diameter_mm / 2.0

    @property
    def outer_radius(self) -> float:
        return self.inner_radius + self.thickness_mm


def _profile_flat(s: ShankSpec) -> np.ndarray:
    ri, ro = s.inner_radius, s.outer_radius
    hw = s.width_mm / 2.0
    return np.array([
        [ri, -hw], [ro, -hw], [ro, hw], [ri, hw], [ri, -hw],
    ])


def _profile_rounded(s: ShankSpec) -> np.ndarray:
    """Inner flat, outer semicircular-ish (rounded corners)."""
    ri, ro = s.inner_radius, s.outer_radius
    hw = s.width_mm / 2.0
    r_corner = min(hw, (ro - ri) * 0.9)
    pts: List[List[float]] = []
    pts.append([ri, -hw])
    # bottom outer corner
    for a in np.linspace(-90, 0, 8):
        ar = math.radians(a)
        pts.append([ro - r_corner + r_corner * math.cos(ar),
                    -hw + r_corner + r_corner * math.sin(ar)])
    # top outer corner
    for a in np.linspace(0, 90, 8):
        ar = math.radians(a)
        pts.append([ro - r_corner + r_corner * math.cos(ar),
                    hw - r_corner + r_corner * math.sin(ar)])
    pts.append([ri, hw])
    pts.append([ri, -hw])
    return np.array(pts)


def _profile_comfort(s: ShankSpec) -> np.ndarray:
    """Rounded outer + slightly convex (bulged) inner surface — comfort fit."""
    ri, ro = s.inner_radius, s.outer_radius
    hw = s.width_mm / 2.0
    b = s.comfort_inner_bulge_mm
    pts: List[List[float]] = []
    # inner surface: convex arc bulging toward outer by b at center
    for t in np.linspace(-1, 1, 14):
        z = t * hw
        r = ri + b * (1 - t * t)
        pts.append([r, z])
    # Outer boundary from +hw back down to -hw. Order matters: the profile
    # must stay a SIMPLE polygon (no crossing edges) or the revolve
    # self-intersects. Correct order:
    #   inner surface ends at (ri, +hw)
    #   -> top flat (implicit) to (ro-r_corner, +hw)
    #   -> top corner arc to (ro, hw-r_corner)
    #   -> outer wall (implicit vertical) to (ro, -hw+r_corner)
    #   -> bottom corner arc to (ro-r_corner, -hw)
    #   -> bottom flat (implicit) back to (ri, -hw) = start
    r_corner = min(hw * 0.8, (ro - ri) * 0.8)
    for a in np.linspace(90, 0, 7):        # top corner: (ro-rc,hw)->(ro,hw-rc)
        ar = math.radians(a)
        pts.append([ro - r_corner + r_corner * math.cos(ar),
                    hw - r_corner + r_corner * math.sin(ar)])
    for a in np.linspace(0, -90, 7):       # bottom corner: (ro,-hw+rc)->(ro-rc,-hw)
        ar = math.radians(a)
        pts.append([ro - r_corner + r_corner * math.cos(ar),
                    -hw + r_corner + r_corner * math.sin(ar)])
    pts.append(pts[0].copy())
    return np.array(pts)


def _profile_knife(s: ShankSpec) -> np.ndarray:
    ri, ro = s.inner_radius, s.outer_radius
    hw = s.width_mm / 2.0
    peak_r = ro
    return np.array([
        [ri, -hw], [peak_r, 0.0], [ri, hw], [ri, -hw],
    ])


def _profile_wide(s: ShankSpec) -> np.ndarray:
    return _profile_flat(s)


_PROFILES: dict = {
    "flat": _profile_flat,
    "rounded": _profile_rounded,
    "comfort_fit": _profile_comfort,
    "comfort": _profile_comfort,
    "knife_edge": _profile_knife,
    "knife": _profile_knife,
    "wide_band": _profile_wide,
    "D_shape": _profile_rounded,
}


def build_shank(spec: ShankSpec) -> trimesh.Trimesh:
    fn = _PROFILES.get(spec.profile)
    if fn is None:
        raise KeyError(f"unknown shank profile '{spec.profile}'. "
                       f"Known: {sorted(set(_PROFILES))}")
    prof = fn(spec)
    return lathe(prof, segments=spec.segments, closed=True)


def shank_inner_diameter(mesh: trimesh.Trimesh) -> float:
    """Measure actual inner diameter from generated mesh (for validation)."""
    v = mesh.vertices
    r = np.linalg.norm(v[:, :2], axis=1)
    return float(2.0 * r.min())


def shank_outer_diameter(mesh: trimesh.Trimesh) -> float:
    v = mesh.vertices
    r = np.linalg.norm(v[:, :2], axis=1)
    return float(2.0 * r.max())
