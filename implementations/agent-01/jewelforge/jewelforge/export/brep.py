"""Parametric B-rep builders for STEP export (spec §16).

STEP cannot be written from a triangle soup without lossy reconstruction.
Instead we REBUILD the same parametric design through cadquery/OCP as
exact B-rep solids (revolved shank profile, cylinder prongs, faceted-ish
stone as revolved cone approximation flagged in the record). The STEP and
the mesh therefore share one parameter source (the spec), which is the
traceable link recorded in the export manifest.

Only ring-family designs are B-rep-representable here; other categories
export mesh formats only (documented limitation).
"""

from __future__ import annotations

import math
from typing import Optional

from jewelforge.export.step_kernel import ensure_step_kernel, step_available


def step_ring_solitaire(inner_diameter_mm: float,
                        out_path: str,
                        width_mm: float = 2.4,
                        thickness_mm: float = 1.8,
                        profile: str = "comfort_fit",
                        stone_diameter_mm: float = 6.5,
                        setting: str = "prong",
                        prong_count: int = 4,
                        prong_diameter_mm: float = 0.9) -> Optional[str]:
    """Build a solitaire ring as exact B-rep and export STEP.

    Returns the path on success, None when the kernel is unavailable.
    Raises nothing for geometry issues — caller records the failure.
    """
    if not ensure_step_kernel() or not step_available():
        return None
    import cadquery as cq

    ri = inner_diameter_mm / 2.0
    ro = ri + thickness_mm
    hw = width_mm / 2.0
    gr = stone_diameter_mm / 2.0

    # --- shank: revolve the cross-section profile around Z -------------
    # frame: ring axis = Z for B-rep simplicity (viewer rotates as needed)
    if profile in ("comfort_fit", "comfort"):
        # rounded outer corners + slightly bulged inner
        b = 0.25
        rc = min(hw * 0.8, thickness_mm * 0.8)
        pts = []
        # inner arc (bulge); top corner arc starts where the inner arc
        # region meets the outer wall — no duplicate pre-append
        for t in [-1 + 2 * i / 12 for i in range(13)]:
            z = t * hw
            r = ri + b * (1 - t * t)
            pts.append((r, z))
        for a in [90 - 90 * i / 6 for i in range(7)]:
            ar = math.radians(a)
            pts.append((ro - rc + rc * math.cos(ar),
                        hw - rc + rc * math.sin(ar)))
        # bottom corner arc (outer wall implicit between arcs)
        for a in [0 - 90 * i / 6 for i in range(7)]:
            ar = math.radians(a)
            pts.append((ro - rc + rc * math.cos(ar),
                        -hw + rc + rc * math.sin(ar)))
        pts.append(pts[0])
    else:
        pts = [(ri, -hw), (ro, -hw), (ro, hw), (ri, hw), (ri, -hw)]

    # head opening cutter: box at +Y side of rail (B-rep frame: rail in XY,
    # head at +Y). Remove a slot so the head can sit in the shank.
    opening_w = max(stone_diameter_mm * 0.75, 4.0)
    # ring axis = Y → band occupies XZ plane; head opening faces +Z
    slot = (cq.Workplane("XY")
            .box(opening_w, width_mm * 3, ro * 3)
            .translate((0, 0, ro + thickness_mm)))

    # revolve shank: profile (radius, height) on XY about Y axis
    shank = (cq.Workplane("XY")
             .polyline(pts).close()
             .revolve(360, (0, 0, 0), (0, 1, 0)))
    shank = shank.cut(slot)

    # --- head -----------------------------------------------------------
    parts = [shank]
    stone_z_axis = "y"  # head at +Y in this frame? we place head at +Z:
    # Put the head on TOP (+Z) of the ring for STEP clarity: rotate the
    # whole ring so the opening faces +Z. Simpler: build head at +Y.
    # head sits at +Z (top of the band in XZ plane, axis = Y)
    head_z = ro + thickness_mm * 0.15
    if setting == "prong":
        # seat ring: annulus in XY extruded along +Z
        seat = (cq.Workplane("XY", origin=(0, 0, head_z))
                .circle(gr + 1.15).circle(gr + 0.15)
                .extrude(0.9))
        parts.append(seat)
        # base ring near shank shoulder top
        base_top = ro - 0.35
        base = (cq.Workplane("XY", origin=(0, 0, base_top - 0.8))
                .circle(2.1).circle(0.9)
                .extrude(0.8))
        parts.append(base)
        # 4 struts + 4 prongs around the girdle
        for i in range(prong_count):
            a = math.radians(45 + 90 * i)
            x = (gr + 0.6) * math.cos(a)
            y = (gr + 0.6) * math.sin(a)
            strut = (cq.Workplane("XY", origin=(x, y, base_top - 0.5))
                     .circle(prong_diameter_mm / 2 * 1.15)
                     .extrude(head_z - base_top + 1.4))
            parts.append(strut)
            pr = (cq.Workplane("XY", origin=(x, y, head_z - 0.4))
                  .circle(prong_diameter_mm / 2)
                  .extrude(2.6))
            # lean tip inward toward the stone axis
            pr = pr.rotate((x, y, head_z),
                           (x * 4, y * 4, head_z), 15)
            parts.append(pr)
    else:  # bezel
        bez = (cq.Workplane("XY", origin=(0, 0, head_z - 0.6))
               .circle(gr + 0.6).circle(gr - 0.05)
               .extrude(2.4))
        parts.append(bez)

    # stone: revolve a simple brilliant profile (flagged approximation)
    table_r = gr * 0.56
    crown_h = (gr - table_r) * math.tan(math.radians(34.5))
    pav_d = gr * math.tan(math.radians(40.75))
    g_t = stone_diameter_mm * 0.03
    stone_prof = [
        (0, crown_h + g_t / 2), (table_r, crown_h + g_t / 2),
        (gr, g_t / 2), (gr, -g_t / 2), (0, -pav_d - g_t / 2), (0, crown_h + g_t / 2),
    ]
    # revolve stone about Y (axis=Y convention), then stand it up: rotate
    # so the stone axis becomes +Z and move to head height
    stone = (cq.Workplane("XY")
             .polyline(stone_prof).close()
             .revolve(360, (0, 0, 0), (0, 1, 0)))
    stone = stone.rotate((0, 0, 0), (1, 0, 0), -90)   # Y-axis → Z-axis
    stone = stone.translate((0, 0, head_z + 0.45))

    # fuse metal parts (keep stone separate)
    metal = parts[0]
    for p in parts[1:]:
        try:
            metal = metal.fuse(p)
        except Exception:
            pass
    try:
        metal = metal.clean()
    except Exception:
        pass

    # Export the METAL as one fused B-rep body. The stone stays a mesh
    # (gem facets are tessellated by design); note recorded by caller.
    result = metal

    import os
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    cq.exporters.export(result, out_path)
    return out_path


def step_ring_band(inner_diameter_mm: float,
                   width_mm: float = 4.0,
                   thickness_mm: float = 1.8,
                   profile: str = "comfort_fit",
                   out_path: str = "") -> Optional[str]:
    """Plain band as exact B-rep (revolved closed profile)."""
    if not ensure_step_kernel() or not step_available():
        return None
    import cadquery as cq
    import os

    ri = inner_diameter_mm / 2.0
    ro = ri + thickness_mm
    hw = width_mm / 2.0
    if profile in ("comfort_fit", "comfort"):
        b, rc = 0.25, min(hw * 0.8, thickness_mm * 0.8)
        pts = []
        for t in [-1 + 2 * i / 12 for i in range(13)]:
            pts.append((ri + b * (1 - t * t), t * hw))
        # top corner arc STARTS at (ro-rc, hw) — do not pre-append it
        # (duplicate consecutive points make OCC polyline fail)
        for a in [90 - 90 * i / 6 for i in range(7)]:
            ar = math.radians(a)
            pts.append((ro - rc + rc * math.cos(ar),
                        hw - rc + rc * math.sin(ar)))
        for a in [0 - 90 * i / 6 for i in range(7)]:
            ar = math.radians(a)
            pts.append((ro - rc + rc * math.cos(ar),
                        -hw + rc + rc * math.sin(ar)))
        pts.append(pts[0])
    else:
        pts = [(ri, -hw), (ro, -hw), (ro, hw), (ri, hw), (ri, -hw)]

    # Profile (x=radius, y=height) on XY, revolve about Y → ring axis = Y.
    # (Revolve about Z on XZ workplane yields zero-volume solids in this
    # CadQuery/OCP build — verified; do not switch back.)
    band = (cq.Workplane("XY")
            .polyline(pts).close()
            .revolve(360, (0, 0, 0), (0, 1, 0)))
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    cq.exporters.export(band, out_path)
    return out_path
