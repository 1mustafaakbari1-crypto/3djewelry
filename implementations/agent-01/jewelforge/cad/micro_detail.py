"""Micro-Detail Physical Geometry Generators (Real 3D Meshes, Never Normal Maps)."""

from __future__ import annotations

import math
from typing import List, Tuple

import manifold3d as m3d
import numpy as np

from .kernel import batch_union, sweep_closed_tube, sweep_open_tube


def build_milgrain_ring_beads(
    radius_mm: float,
    z_offset_mm: float,
    bead_diameter_mm: float = 0.45,
    angular_span_rad: Tuple[float, float] = (0.0, 2.0 * math.pi),
    skip_top_rad: float = 0.0,
) -> m3d.Manifold:
    """Create a physical chain of overlapping micro-spheres along a circular ring edge.

    Ring lies in XY plane; top (head) is at +Y (angle = pi/2).
    """
    r_bead = bead_diameter_mm / 2.0
    step_arc = bead_diameter_mm * 0.92  # slight overlap for watertight union
    a0, a1 = angular_span_rad
    arc_len = abs(a1 - a0) * radius_mm
    count = max(8, int(round(arc_len / step_arc)))
    sphere_proto = m3d.Manifold.sphere(r_bead, 12)

    beads: List[m3d.Manifold] = []
    for i in range(count):
        ang = a0 + (i / count) * (a1 - a0)
        # Skip head zone around +Y (pi/2) if requested
        d_top = abs((ang - math.pi / 2.0 + math.pi) % (2.0 * math.pi) - math.pi)
        if skip_top_rad > 0 and d_top < skip_top_rad:
            continue
        x = radius_mm * math.cos(ang)
        y = radius_mm * math.sin(ang)
        beads.append(sphere_proto.translate((x, y, z_offset_mm)))
    return batch_union(beads)


def build_engraving_cutters_ring(
    outer_radius_mm: float,
    band_width_mm: float,
    depth_mm: float = 0.35,
    motif: str = "greek_key",
    skip_top_rad: float = 0.35,
) -> m3d.Manifold:
    """Create true 3D Boolean-subtractive geometric groove cutters around a ring band."""
    cutters: List[m3d.Manifold] = []
    r_groove = max(0.14, depth_mm * 0.65)
    r_center = outer_radius_mm - depth_mm * 0.35

    if motif == "fluted":
        # Axial flutes around circumference
        n_flutes = max(16, int(round(2.0 * math.pi * outer_radius_mm / 1.4)))
        for i in range(n_flutes):
            ang = 2.0 * math.pi * i / n_flutes
            d_top = abs((ang - math.pi / 2.0 + math.pi) % (2.0 * math.pi) - math.pi)
            if skip_top_rad > 0 and d_top < skip_top_rad:
                continue
            cx = r_center * math.cos(ang)
            cy = r_center * math.sin(ang)
            bar = m3d.Manifold.cylinder(band_width_mm * 0.72, r_groove, r_groove, 10, center=True)
            cutters.append(bar.translate((cx, cy, 0.0)))

    elif motif == "botanical_wave":
        # Sinusoidal continuous wave groove around the outer circumference
        n_pts = 96
        amp_z = band_width_mm * 0.25
        waves = 12
        seg_pts = []
        for i in range(n_pts + 1):
            ang = 2.0 * math.pi * i / n_pts
            d_top = abs((ang - math.pi / 2.0 + math.pi) % (2.0 * math.pi) - math.pi)
            if skip_top_rad > 0 and d_top < skip_top_rad:
                if len(seg_pts) >= 2:
                    cutters.append(sweep_open_tube(np.asarray(seg_pts), [r_groove] * len(seg_pts), segments=8, cap_ends=True))
                seg_pts = []
                continue
            z = amp_z * math.sin(waves * ang)
            seg_pts.append([r_center * math.cos(ang), r_center * math.sin(ang), z])
        if len(seg_pts) >= 2:
            cutters.append(sweep_open_tube(np.asarray(seg_pts), [r_groove] * len(seg_pts), segments=8, cap_ends=True))

    else:
        # "greek_key" / geometric twin border grooves + repeating stepped meanders
        for z_rail in (-band_width_mm * 0.28, band_width_mm * 0.28):
            pts = []
            for i in range(73):
                ang = 2.0 * math.pi * i / 72
                d_top = abs((ang - math.pi / 2.0 + math.pi) % (2.0 * math.pi) - math.pi)
                if skip_top_rad > 0 and d_top < skip_top_rad:
                    if len(pts) >= 2:
                        cutters.append(sweep_open_tube(np.asarray(pts), [r_groove * 0.75] * len(pts), segments=8, cap_ends=True))
                    pts = []
                    continue
                pts.append([r_center * math.cos(ang), r_center * math.sin(ang), z_rail])
            if len(pts) >= 2:
                cutters.append(sweep_open_tube(np.asarray(pts), [r_groove * 0.75] * len(pts), segments=8, cap_ends=True))

        # Geometric diamond/step accents between the border rails
        n_steps = max(12, int(round(2.0 * math.pi * outer_radius_mm / 3.2)))
        for i in range(n_steps):
            ang = 2.0 * math.pi * i / n_steps
            d_top = abs((ang - math.pi / 2.0 + math.pi) % (2.0 * math.pi) - math.pi)
            if skip_top_rad > 0 and d_top < skip_top_rad:
                continue
            da = 0.07
            p_a = [r_center * math.cos(ang - da), r_center * math.sin(ang - da), -band_width_mm * 0.14]
            p_b = [r_center * math.cos(ang), r_center * math.sin(ang), band_width_mm * 0.14]
            p_c = [r_center * math.cos(ang + da), r_center * math.sin(ang + da), -band_width_mm * 0.14]
            cutters.append(sweep_open_tube(np.asarray([p_a, p_b, p_c]), [r_groove * 0.7] * 3, segments=8, cap_ends=True))

    return batch_union(cutters)


def build_filigree_scroll_wires(
    inner_radius_mm: float,
    band_thickness_mm: float,
    band_width_mm: float,
    wire_diameter_mm: float = 0.55,
    n_scrolls: int = 12,
) -> m3d.Manifold:
    """Generate pierced sinusoidal/figure-8 filigree wire struts between outer rail rims."""
    r_mid = inner_radius_mm + band_thickness_mm * 0.52
    r_wire = wire_diameter_mm / 2.0
    parts: List[m3d.Manifold] = []

    # Two intertwined counter-phase sinusoidal wires around the ring band
    n_pts = 144
    amp_z = max(0.3, band_width_mm * 0.32)
    for phase in (0.0, math.pi):
        pts = []
        for i in range(n_pts):
            ang = 2.0 * math.pi * i / n_pts
            z = amp_z * math.sin(n_scrolls * ang + phase)
            r = r_mid + 0.12 * band_thickness_mm * math.cos(n_scrolls * ang + phase)
            pts.append([r * math.cos(ang), r * math.sin(ang), z])
        parts.append(sweep_closed_tube(np.asarray(pts), r_wire, segments=10))

    return batch_union(parts)
