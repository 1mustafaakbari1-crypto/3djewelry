"""Band cross-section profiles.

Profiles are closed point loops in the (r, z) half plane: r is the radial
distance from the ring axis, z is the axial position along the ring axis. They
are consumed by both kernels: OCCT revolve (exact B-rep) and the analytic mesh
revolve (web / print preview).

Every profile is defined from the *inner* radius and the requested band width
(axial) and thickness (radial), so changing the ring size changes the inner
radius only - the band section itself is preserved. That is the whole point of
parametric resizing instead of uniform scaling.
"""
from __future__ import annotations

import math

import numpy as np

PROFILES = ["flat", "domed", "comfort_fit", "knife_edge", "d_shape", "wide_flat", "cathedral"]


def _arc_bulge(p0, p1, bulge: float, n: int) -> list[tuple[float, float]]:
    """Points on a circular arc from p0 to p1 with sagitta 'bulge' (signed)."""
    p0 = np.array(p0, dtype=float)
    p1 = np.array(p1, dtype=float)
    chord = p1 - p0
    length = np.linalg.norm(chord)
    if length < 1e-12 or abs(bulge) < 1e-12:
        return [tuple(p0), tuple(p1)]
    mid = (p0 + p1) / 2
    normal = np.array([-chord[1], chord[0]]) / length
    radius = (length ** 2 / 4 + bulge ** 2) / (2 * abs(bulge))
    centre = mid + normal * (radius - abs(bulge)) * np.sign(bulge) * -1.0
    # simpler stable formulation: circle through p0, p1 and the offset midpoint
    apex = mid + normal * bulge
    ax, ay = p0[0], p0[1]
    bx, by = p1[0], p1[1]
    cx, cy = apex[0], apex[1]
    d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) < 1e-12:
        return [tuple(p0), tuple(p1)]
    ux = ((ax ** 2 + ay ** 2) * (by - cy) + (bx ** 2 + by ** 2) * (cy - ay) + (cx ** 2 + cy ** 2) * (ay - by)) / d
    uy = ((ax ** 2 + ay ** 2) * (cx - bx) + (bx ** 2 + by ** 2) * (ax - cx) + (cx ** 2 + cy ** 2) * (bx - ax)) / d
    a0 = math.atan2(ay - uy, ax - ux)
    a1 = math.atan2(by - uy, bx - ux)
    am = math.atan2(cy - uy, cx - ux)

    def norm(a):
        return (a + 2 * math.pi) % (2 * math.pi)

    # choose the sweep that passes through the apex
    sweep_ccw = norm(a1 - a0)
    through = norm(am - a0)
    if through > sweep_ccw:
        a1 = a0 + sweep_ccw - 2 * math.pi
    rr = math.hypot(ax - ux, ay - uy)
    out = []
    for i in range(n + 1):
        t = i / n
        a = a0 + (a1 - a0) * t
        out.append((ux + rr * math.cos(a), uy + rr * math.sin(a)))
    return out


def band_profile(profile: str, inner_radius: float, width: float, thickness: float,
                 comfort_bulge: float | None = None, knife_angle_deg: float = 55.0,
                 segments: int = 12) -> list[tuple[float, float]]:
    """Closed (r, z) loop, counter-clockwise, starting at the inner-bottom corner."""
    ri = float(inner_radius)
    ro = ri + float(thickness)
    hw = float(width) / 2.0
    z0, z1 = -hw, hw
    p = profile.lower()
    if p in ("flat", "wide_flat"):
        return [(ri, z0), (ro, z0), (ro, z1), (ri, z1), (ri, z0)]
    if p == "domed":
        # outer wall replaced by a circular arc whose apex touches the full
        # thickness: bottom edge -> arc -> top edge -> inner wall -> close.
        dome = min(thickness * 0.55, width * 0.35)
        outer = _arc_bulge((ro - dome, z0), (ro - dome, z1), -dome, segments)
        pts = [(ri, z0), (ro - dome, z0)] + outer[1:] + [(ri, z1)]
        return pts + [(ri, z0)]
    if p == "comfort_fit":
        # inner surface is convex *towards the finger*: it bulges outward in the
        # middle so the ring contacts the finger with two rims, not an edge.
        bulge = comfort_bulge if comfort_bulge is not None else min(thickness * 0.35, width * 0.12)
        inner = _arc_bulge((ri, z1), (ri, z0), -(bulge), segments)
        # inner arc runs from top to bottom on the finger side (r decreasing in middle)
        inner = [(ri, z1)] + _arc_bulge((ri, z1), (ri, z0), bulge, segments)[1:]
        return inner + [(ro, z0), (ro, z1), (ri, z1)]
    if p == "knife_edge":
        ang = math.radians(knife_angle_deg)
        ridge_r = ro + thickness * 0.25
        t = hw * math.tan(ang / 2) if hw * math.tan(ang / 2) < thickness else thickness * 0.6
        return [(ri, z0), (ro, z0), (ridge_r, -t), (ridge_r, t), (ro, z1), (ri, z1), (ri, z0)]
    if p == "d_shape":
        # flat inner wall, semi-elliptical outer surface with apex at ri+thickness
        semi = [(ri + thickness * math.sin(math.pi * i / segments),
                 (width / 2) * math.cos(math.pi * i / segments)) for i in range(segments + 1)]
        return [(ri, -width / 2)] + semi + [(ri, -width / 2)]
    if p == "cathedral":
        # tapered side walls that flare toward the shoulders; the shoulder
        # transition itself is handled by the assembly (see ring.py).
        return [(ri, z0), (ro - thickness * 0.15, z0), (ro, z0 + width * 0.18),
                (ro, z1 - width * 0.18), (ro - thickness * 0.15, z1), (ri, z1), (ri, z0)]
    raise ValueError(f"unknown band profile '{profile}'. Known: {PROFILES}")


def profile_area(profile_pts) -> float:
    """Shoelace area of the closed (r, z) loop -> band cross-section area (mm^2)."""
    a = np.asarray(profile_pts, dtype=float)
    x, y = a[:, 0], a[:, 1]
    return float(abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))) / 2.0)


def analytic_band_volume(profile_pts, segments: int = 360) -> float:
    """Pappus: V = 2*pi*R_centroid*A, integrated numerically for accuracy."""
    a = np.asarray(profile_pts, dtype=float)
    area = profile_area(a)
    # polygon centroid (r, z)
    x, y = a[:, 0], a[:, 1]
    cross = x * np.roll(y, -1) - np.roll(x, -1) * y
    s = cross.sum()
    if abs(s) < 1e-12:
        return 0.0
    cx = ((x + np.roll(x, -1)) * cross).sum() / (3 * s)
    return 2 * math.pi * cx * area


def describe(profile: str) -> dict:
    notes = {
        "flat": "Simple rectangular section; the reference profile for thickness checks.",
        "domed": "Convex outer surface; contact with the finger is on the inner flat.",
        "comfort_fit": "Convex inner surface so the band does not cut into the finger.",
        "knife_edge": "Ridged outer edge; ridge radius increases the effective outer diameter.",
        "d_shape": "Flat inner, semicircular outer.",
        "wide_flat": "Wide flat band; flagged for CNC / casting wall-thickness review.",
        "cathedral": "Shoulder-flared profile; the flare is generated in the assembly.",
    }
    if profile not in PROFILES:
        raise ValueError(f"unknown profile '{profile}'")
    return {"id": profile, "note": notes[profile]}
