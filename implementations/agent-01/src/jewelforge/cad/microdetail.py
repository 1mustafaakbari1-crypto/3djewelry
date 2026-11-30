"""Micro-Detail Reconstruction & Physical Relief Geometry Engine (`Section 09`).

All micro-details (3D recessed/raised engraving, milgrain beading, filigree wire scrolls,
pavé stone seats & shared micro-beads) are synthesized as physical 2-manifold solids,
never faked with normal maps or bump textures.
"""
from __future__ import annotations

import math

import manifold3d as m3d
import numpy as np
from PIL import Image, ImageDraw, ImageFont


def _render_text_bitmap(text: str, height_px: int = 28) -> np.ndarray:
    """Render crisp binary mask for engraving text using Pillow built-in bitmap/default font."""
    clean = "".join(ch for ch in text.strip()[:24] if 32 <= ord(ch) <= 126)
    if not clean:
        return np.zeros((0, 0), dtype=bool)
    font = ImageFont.load_default()
    dummy = Image.new("L", (400, height_px), 0)
    draw = ImageDraw.Draw(dummy)
    bbox = draw.textbbox((0, 0), clean, font=font)
    tw = max(1, bbox[2] - bbox[0] + 4)
    th = max(1, bbox[3] - bbox[1] + 4)
    img = Image.new("L", (tw, th), 0)
    draw = ImageDraw.Draw(img)
    draw.text((2 - bbox[0], 2 - bbox[1]), clean, fill=255, font=font)
    arr = np.asarray(img) > 96
    return arr


def build_cylindrical_engraving_cutter(
    text: str,
    target_radius_mm: float,
    band_width_mm: float,
    depth_mm: float = 0.28,
    on_outer_surface: bool = True,
    base_angle_rad: float = -math.pi / 2.0,
) -> m3d.Manifold | None:
    """Create a physical 3D boolean engraving cutter wrapped around a ring shank cylinder (Z = axial width, XY = ring plane)."""
    mask = _render_text_bitmap(text)
    if mask.size == 0 or not np.any(mask):
        return None

    rows, cols = mask.shape
    char_h_mm = min(max(1.0, band_width_mm * 0.58), 3.4)
    pixel_size_mm = max(0.16, char_h_mm / rows)
    actual_h_mm = rows * pixel_size_mm
    arc_len_mm = cols * pixel_size_mm

    prisms: list[m3d.Manifold] = []
    # Merge contiguous horizontal runs per row to keep CSG ultra-fast and crisp
    for r_idx in range(rows):
        row = mask[r_idx]
        if not np.any(row):
            continue
        z_center = (0.5 - (r_idx + 0.5) / rows) * actual_h_mm
        c_idx = 0
        while c_idx < cols:
            if not row[c_idx]:
                c_idx += 1
                continue
            start_c = c_idx
            while c_idx < cols and row[c_idx]:
                c_idx += 1
            run_len = c_idx - start_c
            s_mid = ((start_c + c_idx) * 0.5 / cols - 0.5) * arc_len_mm
            ang = base_angle_rad + s_mid / max(target_radius_mm, 3.0)
            seg_w = run_len * pixel_size_mm + 0.04
            seg_h = pixel_size_mm + 0.04
            radial_len = depth_mm + 0.30
            box = m3d.Manifold.cube([radial_len, seg_w, seg_h], center=True)
            if on_outer_surface:
                r_pos = target_radius_mm - depth_mm + radial_len / 2.0
            else:
                r_pos = target_radius_mm + depth_mm - radial_len / 2.0
            box = box.translate([r_pos, 0.0, z_center]).rotate([0.0, 0.0, math.degrees(ang)])
            prisms.append(box)

    if not prisms:
        return None
    return m3d.Manifold.batch_boolean(prisms, m3d.OpType.Add)


def build_planar_engraving_cutter(
    text: str,
    plate_width_mm: float,
    z_surface_mm: float,
    depth_mm: float = 0.28,
) -> m3d.Manifold | None:
    """Create a physical 3D recessed engraving cutter on a flat signet plateau or pendant face (normal +Z)."""
    mask = _render_text_bitmap(text)
    if mask.size == 0 or not np.any(mask):
        return None
    rows, cols = mask.shape
    max_w = max(2.5, plate_width_mm * 0.72)
    pixel_mm = min(0.24, max_w / max(cols, 1))
    pixel_mm = max(0.14, pixel_mm)

    prisms: list[m3d.Manifold] = []
    cut_h = depth_mm + 0.25
    for r_idx in range(rows):
        row = mask[r_idx]
        if not np.any(row):
            continue
        y_pos = (0.5 - (r_idx + 0.5) / rows) * (rows * pixel_mm)
        c_idx = 0
        while c_idx < cols:
            if not row[c_idx]:
                c_idx += 1
                continue
            start_c = c_idx
            while c_idx < cols and row[c_idx]:
                c_idx += 1
            x_pos = ((start_c + c_idx) * 0.5 - cols * 0.5) * pixel_mm
            w_run = (c_idx - start_c) * pixel_mm + 0.03
            box = m3d.Manifold.cube([w_run, pixel_mm + 0.03, cut_h], center=True).translate(
                [x_pos, y_pos, z_surface_mm - depth_mm + cut_h / 2.0]
            )
            prisms.append(box)
    if not prisms:
        return None
    return m3d.Manifold.batch_boolean(prisms, m3d.OpType.Add)


def build_milgrain_ring_border(
    radius_mm: float,
    z_offset_mm: float,
    bead_radius_mm: float = 0.20,
    spacing_factor: float = 1.75,
) -> m3d.Manifold:
    """Generate a continuous circular rail of spherical milgrain beads."""
    br = max(0.15, float(bead_radius_mm))
    circumference = 2.0 * math.pi * radius_mm
    count = max(16, int(round(circumference / (br * spacing_factor))))
    beads = []
    for i in range(count):
        ang = i * (2.0 * math.pi / count)
        beads.append(
            m3d.Manifold.sphere(br, 14).translate(
                [radius_mm * math.cos(ang), radius_mm * math.sin(ang), z_offset_mm]
            )
        )
    return m3d.Manifold.batch_boolean(beads, m3d.OpType.Add)


def build_filigree_scroll_ring_band(
    inner_radius_mm: float,
    thickness_mm: float,
    width_mm: float,
    wire_diameter_mm: float = 0.48,
    arch_Repeats: int = 12,
) -> m3d.Manifold:
    """Construct open-work filigree scrollwork arches bounded between two structural edge rails."""
    wr = max(0.18, wire_diameter_mm / 2.0)
    mid_r = inner_radius_mm + thickness_mm * 0.5
    half_w = width_mm * 0.5 - wr * 1.1

    parts: list[m3d.Manifold] = []
    # Two continuous outer structural rim rails
    rail_profile = m3d.CrossSection.circle(max(wr * 1.25, thickness_mm * 0.35), 20)
    for sign in (-1.0, 1.0):
        rim = m3d.Manifold.revolve(
            rail_profile.translate([inner_radius_mm + thickness_mm * 0.45, sign * half_w]),
            circular_segments=96,
        )
        parts.append(rim)

    # Sinusoidal / S-scroll interwoven filigree wire waves around the band
    n_samples = arch_Repeats * 12
    for wave_sign in (-1.0, 1.0):
        pts = []
        for k in range(n_samples):
            th = k * (2.0 * math.pi / n_samples)
            z = wave_sign * (half_w * 0.85) * math.sin(arch_Repeats * th)
            pts.append((mid_r * math.cos(th), mid_r * math.sin(th), z))
        for k in range(n_samples):
            p0 = pts[k]
            p1 = pts[(k + 1) % n_samples]
            dx, dy, dz = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
            seg_len = math.sqrt(dx * dx + dy * dy + dz * dz)
            if seg_len < 1e-5:
                continue
            # Capsule segment = cylinder + end spheres for watertight smooth joints
            cyl = m3d.Manifold.cylinder(seg_len, wr, wr, 12)
            # Align +Z to (dx, dy, dz)
            ux, uy, uz = dx / seg_len, dy / seg_len, dz / seg_len
            pitch = math.degrees(math.acos(max(-1.0, min(1.0, uz))))
            yaw = math.degrees(math.atan2(uy, ux))
            cyl = cyl.rotate([0.0, pitch, 0.0]).rotate([0.0, 0.0, yaw]).translate(list(p0))
            sp = m3d.Manifold.sphere(wr, 12).translate(list(p0))
            parts.append(cyl)
            parts.append(sp)

    return m3d.Manifold.batch_boolean(parts, m3d.OpType.Add)
