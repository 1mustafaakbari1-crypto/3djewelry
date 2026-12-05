"""Parametric Jewelry CAD Primitives & Manifold3D CSG Operations (Sections 7, 9).

Coordinate System (Millimeters, Right-Handed, Y-Up):
- X: left-right across ring hoop
- Y: vertical (bottom of ring at -Y, center setting/stone at +Y)
- Z: ring bore axis / band width axis (-width/2 to +width/2)

Every primitive returns a watertight, outward-oriented trimesh.Trimesh.
All booleans run through manifold3d.Manifold for guaranteed 2-manifold output.
"""

from __future__ import annotations

import math
from typing import List, Tuple, Optional, Callable
import numpy as np
import trimesh
import manifold3d as m3d

from jewelforge.sizing import RING_PROFILES

PI = math.pi
TWO_PI = 2.0 * math.pi


def trimesh_to_manifold(mesh: trimesh.Trimesh) -> m3d.Manifold:
    """Convert a watertight Trimesh into a Manifold3D solid."""
    m = mesh.copy()
    if m.volume < 0:
        m.invert()
    verts = np.ascontiguousarray(m.vertices, dtype=np.float32)
    faces = np.ascontiguousarray(m.faces, dtype=np.uint32)
    m_mesh = m3d.Mesh(vert_properties=verts, tri_verts=faces)
    m_mesh.merge()
    solid = m3d.Manifold(m_mesh)
    if solid.is_empty():
        raise ValueError("Manifold3D conversion produced an empty solid (non-manifold input).")
    return solid


def manifold_to_trimesh(solid: m3d.Manifold) -> trimesh.Trimesh:
    """Convert a Manifold3D solid back into a verified Trimesh.

    NOTE: Uses process=False because Manifold3D.to_mesh() already guarantees
    strictly welded 2-manifold topology and outward winding. Enabling trimesh's
    vertex-merge heuristic (process=True) can collapse short boolean seam edges
    and introduce non-manifold pinch vertices (discovered on cathedral shanks).
    """
    out = solid.to_mesh()
    verts = np.asarray(out.vert_properties[:, :3], dtype=np.float64)
    faces = np.asarray(out.tri_verts, dtype=np.int64)
    mesh = trimesh.Trimesh(vertices=verts, faces=faces, process=False)
    if mesh.volume < 0:
        mesh.invert()
    # Strip sub-micron (< 1e-4 mm3) internal void-bubble boolean artifacts without touching real geometry
    if len(faces) > 200:
        shells = mesh.split(only_watertight=False)
        if len(shells) > 1:
            kept = [s for s in shells if abs(float(s.volume)) >= 1e-4]
            if kept and len(kept) < len(shells):
                mesh = kept[0] if len(kept) == 1 else trimesh.util.concatenate(kept)
                if mesh.volume < 0:
                    mesh.invert()
    return mesh


def csg_union(meshes: List[trimesh.Trimesh]) -> trimesh.Trimesh:
    """Exact manifold boolean union of one or more solids."""
    if not meshes:
        raise ValueError("csg_union requires at least one mesh.")
    if len(meshes) == 1:
        return meshes[0].copy()
    solids = [trimesh_to_manifold(m) for m in meshes]
    combined = m3d.Manifold.batch_boolean(solids, m3d.OpType.Add)
    return manifold_to_trimesh(combined)


def csg_difference(base: trimesh.Trimesh, cutters: List[trimesh.Trimesh]) -> trimesh.Trimesh:
    """Exact manifold boolean subtraction: base - union(cutters)."""
    if not cutters:
        return base.copy()
    base_m = trimesh_to_manifold(base)
    cutter_solids = [trimesh_to_manifold(c) for c in cutters]
    cutter_u = (
        cutter_solids[0]
        if len(cutter_solids) == 1
        else m3d.Manifold.batch_boolean(cutter_solids, m3d.OpType.Add)
    )
    res = base_m - cutter_u
    return manifold_to_trimesh(res)


def csg_intersection(a: trimesh.Trimesh, b: trimesh.Trimesh) -> trimesh.Trimesh:
    """Exact manifold boolean intersection."""
    res = trimesh_to_manifold(a) ^ trimesh_to_manifold(b)
    return manifold_to_trimesh(res)


def _profile_section_2d(
    profile: str,
    width_mm: float,
    thickness_mm: float,
    n_pts: int = 32,
) -> np.ndarray:
    """Generate a closed CCW 2D cross-section in (radial_offset, z_offset).

    radial_offset = 0 corresponds to the exact inner ring radius (bore).
    radial_offset = thickness_mm corresponds to the outer crest.
    z_offset spans [-width_mm/2, +width_mm/2].
    """
    prof = RING_PROFILES.get(profile, RING_PROFILES["comfort_fit"])
    hw = width_mm / 2.0
    t = thickness_mm
    inner_crown = prof["inner_crown"]
    outer_crown = prof["outer_crown"]

    # Build normalized perimeter via smooth superellipse / profile parameterization
    # u in [0, 2*pi): z = hw * sin(u), radial parameterized cleanly by top/bottom halves
    ang = np.linspace(0.0, TWO_PI, n_pts, endpoint=False)
    pts = np.zeros((n_pts, 2), dtype=np.float64)

    if profile == "knife_edge":
        # Rounded comfort interior, crisp crested outer ridge
        for i, a in enumerate(ang):
            s = math.sin(a)  # z direction (-1..+1)
            c = math.cos(a)  # radial direction (+1 outer, -1 inner)
            z = hw * s
            frac = abs(s)
            if c >= 0:
                # Outer knife edge peaking sharply at z=0
                crest = t * (0.35 + 0.65 * (1.0 - frac ** 0.85))
                r = 0.5 * t + (crest - 0.5 * t) * (c ** 0.65)
            else:
                # Smooth comfort-fit inner surface touching r=0 at z=0
                inner_r = t * inner_crown * (frac ** 1.8)
                r = 0.5 * t - (0.5 * t - inner_r) * ((-c) ** 0.7)
            pts[i] = [r, z]
    elif profile == "flat":
        # Superellipse with high exponent for crisp flat sides & subtle edge bevel
        p = 0.28
        for i, a in enumerate(ang):
            c = math.cos(a)
            s = math.sin(a)
            r_norm = 0.5 + 0.5 * math.copysign(abs(c) ** p, c)
            z_norm = math.copysign(abs(s) ** p, s)
            pts[i] = [r_norm * t, z_norm * hw]
    else:
        # Parametric court / rounded / comfort_fit / tapered / cathedral / signet profile
        # Ensures exact bore touch at r = 0 (at z = 0) and outer crest at r = t
        for i, a in enumerate(ang):
            c = math.cos(a)
            s = math.sin(a)
            # Softened rectangular corners for side walls
            z = hw * math.copysign(abs(s) ** 0.72, s)
            z_frac = abs(z) / max(hw, 1e-6)
            if c >= 0:
                # Outer dome
                side_drop = outer_crown * t
                outer_r = t - side_drop * (z_frac ** 2.1)
                mid_r = 0.45 * t
                r = mid_r + (outer_r - mid_r) * (c ** 0.60)
            else:
                # Inner comfort dome touching exact r=0 at z=0
                inner_lift = inner_crown * t * (z_frac ** 2.0)
                mid_r = 0.45 * t
                r = mid_r - (mid_r - inner_lift) * ((-c) ** 0.60)
            pts[i] = [r, z]

    # Ensure strictly min(r) == 0.0 so inner bore matches ISO size to <0.001 mm
    pts[:, 0] -= np.min(pts[:, 0])
    # Re-scale radial span to match target thickness_mm exactly
    span = np.max(pts[:, 0])
    if span > 1e-6:
        pts[:, 0] *= (t / span)
    return pts


def sweep_ring_shank(
    inner_radius_mm: float,
    band_width_mm: float = 2.4,
    band_thickness_mm: float = 1.8,
    profile: str = "comfort_fit",
    n_loop: int = 96,
    n_prof: int = 28,
    width_fn: Optional[Callable[[float], float]] = None,
    thickness_fn: Optional[Callable[[float], float]] = None,
    radial_offset_fn: Optional[Callable[[float], float]] = None,
    z_offset_fn: Optional[Callable[[float], float]] = None,
) -> trimesh.Trimesh:
    """Sweep a closed watertight ring shank around the XY plane (bore along Z).

    Angle theta = pi/2 is top (+Y), theta = -pi/2 is bottom (-Y).
    """
    base_sec = _profile_section_2d(profile, 1.0, 1.0, n_pts=n_prof)
    # Check 2D winding in (r, z)
    area2d = 0.5 * np.sum(
        base_sec[:, 0] * np.roll(base_sec[:, 1], -1)
        - np.roll(base_sec[:, 0], -1) * base_sec[:, 1]
    )
    if area2d < 0:
        base_sec = base_sec[::-1].copy()

    verts = np.zeros((n_loop * n_prof, 3), dtype=np.float64)
    thetas = np.linspace(0.0, TWO_PI, n_loop, endpoint=False)

    for i, th in enumerate(thetas):
        w = width_fn(th) if width_fn else band_width_mm
        t = thickness_fn(th) if thickness_fn else band_thickness_mm
        dr = radial_offset_fn(th) if radial_offset_fn else 0.0
        dz = z_offset_fn(th) if z_offset_fn else 0.0

        ct, st = math.cos(th), math.sin(th)
        r_vals = inner_radius_mm + dr + base_sec[:, 0] * t
        z_vals = dz + base_sec[:, 1] * w

        off = i * n_prof
        verts[off : off + n_prof, 0] = r_vals * ct
        verts[off : off + n_prof, 1] = r_vals * st
        verts[off : off + n_prof, 2] = z_vals

    faces: List[List[int]] = []
    for i in range(n_loop):
        i_next = (i + 1) % n_loop
        off0 = i * n_prof
        off1 = i_next * n_prof
        for j in range(n_prof):
            j_next = (j + 1) % n_prof
            v00 = off0 + j
            v01 = off0 + j_next
            v10 = off1 + j
            v11 = off1 + j_next
            faces.append([v00, v10, v11])
            faces.append([v00, v11, v01])

    mesh = trimesh.Trimesh(vertices=verts, faces=np.asarray(faces, dtype=np.int64), process=True)
    if mesh.volume < 0:
        mesh.invert()
    trimesh.repair.fix_normals(mesh)
    return mesh


def build_curved_tube(
    points: np.ndarray,
    radii: np.ndarray | float,
    n_radial: int = 16,
    closed_loop: bool = False,
    cap_ends: bool = True,
    round_caps: bool = False,
) -> trimesh.Trimesh:
    """Sweep a circular cross-section along a 3D polyline using parallel-transport frames.

    Guaranteed watertight with outward normals.
    """
    pts = np.asarray(points, dtype=np.float64)
    n_pts = len(pts)
    if n_pts < 2:
        raise ValueError("build_curved_tube requires at least 2 points.")

    if np.isscalar(radii):
        r_arr = np.full(n_pts, float(radii), dtype=np.float64)
    else:
        r_arr = np.asarray(radii, dtype=np.float64)
        assert len(r_arr) == n_pts

    # Compute tangents
    tangents = np.zeros_like(pts)
    if closed_loop:
        for i in range(n_pts):
            t = pts[(i + 1) % n_pts] - pts[(i - 1) % n_pts]
            norm = np.linalg.norm(t)
            tangents[i] = t / max(norm, 1e-12)
    else:
        tangents[0] = pts[1] - pts[0]
        tangents[-1] = pts[-1] - pts[-2]
        for i in range(1, n_pts - 1):
            tangents[i] = pts[i + 1] - pts[i - 1]
        for i in range(n_pts):
            norm = np.linalg.norm(tangents[i])
            tangents[i] /= max(norm, 1e-12)

    # Initial normal orthogonal to tangents[0]
    ref = np.array([0.0, 0.0, 1.0]) if abs(tangents[0, 2]) < 0.9 else np.array([1.0, 0.0, 0.0])
    n0 = np.cross(tangents[0], ref)
    n0 /= np.linalg.norm(n0)

    normals = np.zeros_like(pts)
    binormals = np.zeros_like(pts)
    normals[0] = n0
    binormals[0] = np.cross(tangents[0], n0)

    # Parallel transport frame along curve (twist-free)
    for i in range(1, n_pts):
        t_prev = tangents[i - 1]
        t_curr = tangents[i]
        axis = np.cross(t_prev, t_curr)
        sin_a = np.linalg.norm(axis)
        cos_a = float(np.clip(np.dot(t_prev, t_curr), -1.0, 1.0))
        if sin_a < 1e-8:
            n_curr = normals[i - 1].copy()
        else:
            axis /= sin_a
            ang = math.atan2(sin_a, cos_a)
            # Rodrigues rotation
            v = normals[i - 1]
            n_curr = (
                v * math.cos(ang)
                + np.cross(axis, v) * math.sin(ang)
                + axis * np.dot(axis, v) * (1.0 - math.cos(ang))
            )
        # Re-orthogonalize
        n_curr -= np.dot(n_curr, t_curr) * t_curr
        n_curr /= max(np.linalg.norm(n_curr), 1e-12)
        normals[i] = n_curr
        binormals[i] = np.cross(t_curr, n_curr)

    # Twist closure correction for closed loops
    if closed_loop:
        # Compare transported normal back to normals[0] around tangents[0]
        t_prev = tangents[-1]
        t_curr = tangents[0]
        axis = np.cross(t_prev, t_curr)
        sin_a = np.linalg.norm(axis)
        cos_a = float(np.clip(np.dot(t_prev, t_curr), -1.0, 1.0))
        if sin_a < 1e-8:
            n_end = normals[-1].copy()
        else:
            axis /= sin_a
            ang = math.atan2(sin_a, cos_a)
            v = normals[-1]
            n_end = (
                v * math.cos(ang)
                + np.cross(axis, v) * math.sin(ang)
                + axis * np.dot(axis, v) * (1.0 - math.cos(ang))
            )
        n_end -= np.dot(n_end, t_curr) * t_curr
        n_end /= max(np.linalg.norm(n_end), 1e-12)
        twist_angle = math.atan2(np.dot(np.cross(n_end, normals[0]), t_curr), np.dot(n_end, normals[0]))
        for i in range(n_pts):
            phi = twist_angle * (i / n_pts)
            n_rot = normals[i] * math.cos(phi) + binormals[i] * math.sin(phi)
            normals[i] = n_rot
            binormals[i] = np.cross(tangents[i], n_rot)

    ang_rad = np.linspace(0.0, TWO_PI, n_radial, endpoint=False)
    ca = np.cos(ang_rad)
    sa = np.sin(ang_rad)

    verts: List[np.ndarray] = []
    for i in range(n_pts):
        ring = (
            pts[i][None, :]
            + (r_arr[i] * ca)[:, None] * normals[i][None, :]
            + (r_arr[i] * sa)[:, None] * binormals[i][None, :]
        )
        verts.append(ring)

    verts_arr = np.vstack(verts)
    faces: List[List[int]] = []

    seg_count = n_pts if closed_loop else n_pts - 1
    for i in range(seg_count):
        i_next = (i + 1) % n_pts
        o0 = i * n_radial
        o1 = i_next * n_radial
        for j in range(n_radial):
            jn = (j + 1) % n_radial
            faces.append([o0 + j, o1 + j, o1 + jn])
            faces.append([o0 + j, o1 + jn, o0 + jn])

    if not closed_loop and cap_ends:
        # Start cap
        c0_idx = len(verts_arr)
        c0_pt = pts[0] - (tangents[0] * r_arr[0] * 0.55 if round_caps else 0.0)
        c1_idx = c0_idx + 1
        c1_pt = pts[-1] + (tangents[-1] * r_arr[-1] * 0.55 if round_caps else 0.0)
        verts_arr = np.vstack([verts_arr, c0_pt[None, :], c1_pt[None, :]])
        for j in range(n_radial):
            jn = (j + 1) % n_radial
            faces.append([c0_idx, jn, j])
            o_end = (n_pts - 1) * n_radial
            faces.append([c1_idx, o_end + j, o_end + jn])

    mesh = trimesh.Trimesh(vertices=verts_arr, faces=np.asarray(faces, dtype=np.int64), process=True)
    if mesh.volume < 0:
        mesh.invert()
    trimesh.repair.fix_normals(mesh)
    return mesh


def build_torus_ring(
    major_radius_mm: float,
    minor_radius_mm: float,
    center: Tuple[float, float, float] = (0.0, 0.0, 0.0),
    axis: str = "y",
    n_major: int = 48,
    n_minor: int = 16,
) -> trimesh.Trimesh:
    """Build a closed torus oriented around X, Y, or Z axis."""
    th = np.linspace(0.0, TWO_PI, n_major, endpoint=False)
    cx, cy, cz = center
    if axis == "y":
        pts = np.column_stack([
            cx + major_radius_mm * np.cos(th),
            np.full(n_major, cy),
            cz + major_radius_mm * np.sin(th),
        ])
    elif axis == "z":
        pts = np.column_stack([
            cx + major_radius_mm * np.cos(th),
            cy + major_radius_mm * np.sin(th),
            np.full(n_major, cz),
        ])
    else:
        pts = np.column_stack([
            np.full(n_major, cx),
            cy + major_radius_mm * np.cos(th),
            cz + major_radius_mm * np.sin(th),
        ])
    return build_curved_tube(pts, minor_radius_mm, n_radial=n_minor, closed_loop=True)


def build_sculpted_prong(
    angle_rad: float,
    stone_radius_mm: float,
    stone_girdle_y: float,
    gallery_base_y: float,
    prong_diameter_mm: float = 0.95,
    center_xz: Tuple[float, float] = (0.0, 0.0),
    claw_tip: bool = True,
) -> trimesh.Trimesh:
    """Build a single realistic sculpted tapered jewelry prong curving around a gemstone.

    Starts integrated into the gallery base, flares smoothly outward to embrace the
    girdle at radius = stone_radius + 0.25 * prong_diameter, and folds over the crown
    with a refined claw/rounded tip.
    """
    r_base = max(stone_radius_mm * 0.52, 0.7)
    r_girdle = stone_radius_mm + 0.16 * prong_diameter_mm
    r_tip = max(stone_radius_mm * 0.76, stone_radius_mm - 0.65)
    crown_h = 0.162 * (2.0 * stone_radius_mm)

    y0 = gallery_base_y - 0.35  # Embed cleanly into shank/gallery for solid boolean union
    y1 = gallery_base_y + 0.45 * (stone_girdle_y - gallery_base_y)
    y2 = stone_girdle_y
    y3 = stone_girdle_y + 0.75 * crown_h
    y4 = stone_girdle_y + 0.92 * crown_h

    # Smooth cubic spline-like control points sampled along curve
    ctrl_r = np.array([r_base, 0.55 * r_base + 0.45 * r_girdle, r_girdle, r_girdle * 0.95, r_tip])
    ctrl_y = np.array([y0, y1, y2, y3, y4])

    t_param = np.linspace(0.0, 1.0, 14)
    # Bezier-like smooth interpolation via polyfit / Bernstein basis (degree 4)
    n_deg = 4
    r_curve = np.zeros_like(t_param)
    y_curve = np.zeros_like(t_param)
    for k in range(n_deg + 1):
        bern = math.comb(n_deg, k) * ((1 - t_param) ** (n_deg - k)) * (t_param ** k)
        r_curve += bern * ctrl_r[k]
        y_curve += bern * ctrl_y[k]

    ca, sa = math.cos(angle_rad), math.sin(angle_rad)
    cx, cz = center_xz
    pts = np.column_stack([cx + r_curve * ca, y_curve, cz + r_curve * sa])

    r_prong = prong_diameter_mm / 2.0
    if claw_tip:
        radii = r_prong * (1.12 - 0.38 * (t_param ** 1.6))
    else:
        radii = r_prong * (1.08 - 0.15 * (t_param ** 1.5))

    return build_curved_tube(pts, radii, n_radial=14, closed_loop=False, cap_ends=True, round_caps=True)


def build_prong_setting_basket(
    stone_diameter_mm: float,
    stone_girdle_y: float,
    gallery_base_y: float,
    prong_count: int = 4,
    prong_diameter_mm: float = 0.95,
    center_xz: Tuple[float, float] = (0.0, 0.0),
    stone_mesh_for_seat: Optional[trimesh.Trimesh] = None,
    phase_offset_rad: float = math.pi / 4.0,
) -> Tuple[trimesh.Trimesh, List[trimesh.Trimesh]]:
    """Build a multi-prong setting basket (under-gallery rails + sculpted prongs).

    Adapts radial prong placement to the true XZ contour of fancy-cut gemstones
    (oval, emerald, pear, cushion, marquise) so prongs hug the exact girdle without
    being severed during stone-seat notching.
    """
    cx, cz = center_xz
    # Measure exact X and Z half-extents from actual stone geometry when provided
    if stone_mesh_for_seat is not None:
        rx = float(stone_mesh_for_seat.extents[0]) / 2.0
        rz = float(stone_mesh_for_seat.extents[2]) / 2.0
    else:
        rx = rz = stone_diameter_mm / 2.0
    R_min = min(rx, rz)

    # Lower base bezel seat ring + upper gallery stabilizer rail (elliptical for fancy cuts)
    rail_r = max(0.34, min(0.55, prong_diameter_mm * 0.45))

    def build_elliptical_rail(scale_f: float, y_pos: float, r_tube: float) -> trimesh.Trimesh:
        th = np.linspace(0.0, TWO_PI, 44, endpoint=False)
        pts = np.column_stack([
            cx + max(rx * scale_f, 0.85) * np.cos(th),
            np.full(44, y_pos),
            cz + max(rz * scale_f, 0.85) * np.sin(th),
        ])
        return build_curved_tube(pts, r_tube, n_radial=14, closed_loop=True)

    base_ring = build_elliptical_rail(0.54, gallery_base_y + rail_r * 0.45, rail_r * 1.1)
    mid_y = gallery_base_y + 0.55 * (stone_girdle_y - gallery_base_y)
    upper_ring = build_elliptical_rail(0.76, mid_y, rail_r * 0.95)
    gallery_mesh = csg_union([base_ring, upper_ring])

    prongs: List[trimesh.Trimesh] = []
    for k in range(prong_count):
        ang = phase_offset_rad + k * (TWO_PI / prong_count)
        ca, sa = math.cos(ang), math.sin(ang)
        # Local stone contour radius along prong angle (exact ellipse radius in XZ)
        local_r = (rx * rz) / math.sqrt(max((rz * ca) ** 2 + (rx * sa) ** 2, 1e-9))

        p = build_sculpted_prong(
            angle_rad=ang,
            stone_radius_mm=local_r,
            stone_girdle_y=stone_girdle_y,
            gallery_base_y=gallery_base_y,
            prong_diameter_mm=prong_diameter_mm,
            center_xz=center_xz,
            claw_tip=True,
        )
        # Cut real stone seat notch into inner face of prong while ensuring ZERO floating fragments
        if stone_mesh_for_seat is not None:
            seat_cutter = stone_mesh_for_seat.copy()
            c_center = seat_cutter.centroid
            seat_cutter.vertices = (seat_cutter.vertices - c_center) * 0.94 + c_center
            try:
                p_notched = csg_difference(p, [seat_cutter])
                if p_notched.volume > 0.55 * p.volume and len(p_notched.split(only_watertight=False)) == 1:
                    p = p_notched
            except Exception:
                pass
        prongs.append(p)

    return gallery_mesh, prongs


def build_bezel_setting(
    stone_diameter_mm: float,
    stone_girdle_y: float,
    gallery_base_y: float,
    wall_thickness_mm: float = 0.85,
    center_xz: Tuple[float, float] = (0.0, 0.0),
) -> trimesh.Trimesh:
    """Build a solid tapered bezel cup with an open bottom light port and stone seat."""
    R = stone_diameter_mm / 2.0
    cx, cz = center_xz
    crown_lip = stone_girdle_y + 0.08 * stone_diameter_mm
    h = crown_lip - gallery_base_y

    # Outer tapered frustum minus inner bore + pavilion seat
    outer = trimesh.creation.cylinder(
        radius=R + wall_thickness_mm,
        height=h,
        sections=48,
    )
    # Orient cylinder along Y (trimesh creates along Z)
    rot = trimesh.transformations.rotation_matrix(-math.pi / 2.0, [1, 0, 0])
    outer.apply_transform(rot)
    outer.apply_translation([cx, gallery_base_y + h / 2.0, cz])

    # Inner stone seat cylinder
    inner_top = trimesh.creation.cylinder(
        radius=R * 0.96,
        height=h * 0.65,
        sections=48,
    )
    inner_top.apply_transform(rot)
    inner_top.apply_translation([cx, crown_lip - h * 0.30, cz])

    # Open pavilion port through base
    inner_port = trimesh.creation.cylinder(
        radius=max(R * 0.68, 0.6),
        height=h + 2.0,
        sections=48,
    )
    inner_port.apply_transform(rot)
    inner_port.apply_translation([cx, gallery_base_y + h / 2.0, cz])

    return csg_difference(outer, [inner_top, inner_port])


def build_milgrain_beads(
    ring_radius_mm: float,
    z_offset_mm: float,
    bead_radius_mm: float = 0.28,
    theta_range: Tuple[float, float] = (0.0, TWO_PI),
) -> List[trimesh.Trimesh]:
    """Generate real physical milgrain spheres along a ring edge rail."""
    arc_len = ring_radius_mm * abs(theta_range[1] - theta_range[0])
    spacing = bead_radius_mm * 1.85
    count = max(8, int(round(arc_len / spacing)))
    full_circle = abs((theta_range[1] - theta_range[0]) - TWO_PI) < 1e-4
    thetas = np.linspace(theta_range[0], theta_range[1], count, endpoint=not full_circle)

    base_sphere = trimesh.creation.icosphere(subdivisions=1, radius=bead_radius_mm)
    beads = []
    for th in thetas:
        s = base_sphere.copy()
        s.apply_translation([ring_radius_mm * math.cos(th), ring_radius_mm * math.sin(th), z_offset_mm])
        beads.append(s)
    return beads


def build_engraving_grooves(
    outer_radius_mm: float,
    band_width_mm: float,
    groove_depth_mm: float = 0.32,
    groove_width_mm: float = 0.38,
    pattern: str = "double_channel_wave",
) -> List[trimesh.Trimesh]:
    """Build real 3D engraving cutter solids (subtracted from outer shank surface)."""
    cutters: List[trimesh.Trimesh] = []

    if pattern in ("double_channel_wave", "channels"):
        # Two crisp recessed border channels near +/- 0.34 * width
        for sign in (-1.0, 1.0):
            z_pos = sign * band_width_mm * 0.33
            # Torus ring intersecting the outer surface by groove_depth_mm
            r_minor = groove_width_mm * 0.6
            r_major = outer_radius_mm + r_minor - groove_depth_mm
            cutters.append(
                build_torus_ring(
                    major_radius_mm=r_major,
                    minor_radius_mm=r_minor,
                    center=(0.0, 0.0, z_pos),
                    axis="z",
                    n_major=72,
                    n_minor=10,
                )
            )

    if pattern in ("double_channel_wave", "wave", "scroll"):
        # Sinusoidal recessed wave engraving around the band center
        n_pts = 120
        th = np.linspace(0.0, TWO_PI, n_pts, endpoint=False)
        r_minor = groove_width_mm * 0.55
        r_surf = outer_radius_mm + r_minor - groove_depth_mm
        amp = band_width_mm * 0.19
        pts = np.column_stack([
            r_surf * np.cos(th),
            r_surf * np.sin(th),
            amp * np.sin(14.0 * th),
        ])
        cutters.append(build_curved_tube(pts, r_minor, n_radial=10, closed_loop=True))

    if pattern == "fluted":
        # 24 diagonal sculpted flutes across outer band
        n_flutes = 24
        r_minor = groove_width_mm * 0.65
        r_surf = outer_radius_mm + r_minor - groove_depth_mm
        for k in range(n_flutes):
            th0 = k * TWO_PI / n_flutes
            th1 = th0 + 0.10
            zs = np.linspace(-band_width_mm * 0.48, band_width_mm * 0.48, 8)
            ths = np.linspace(th0, th1, 8)
            pts = np.column_stack([r_surf * np.cos(ths), r_surf * np.sin(ths), zs])
            cutters.append(build_curved_tube(pts, r_minor, n_radial=8, closed_loop=False, cap_ends=True))

    return cutters


def build_filigree_scrolls(
    inner_radius_mm: float,
    band_thickness_mm: float,
    band_width_mm: float,
    wire_diameter_mm: float = 0.55,
    n_arches: int = 12,
) -> List[trimesh.Trimesh]:
    """Generate actual 3D openwork filigree scroll arches seated between twin border rails."""
    mid_r = inner_radius_mm + band_thickness_mm * 0.52
    r_wire = wire_diameter_mm / 2.0
    max_z = band_width_mm * 0.36
    scrolls: List[trimesh.Trimesh] = []

    for k in range(n_arches):
        th_start = k * (TWO_PI / n_arches)
        th_end = (k + 1) * (TWO_PI / n_arches)
        # Alternating S-scroll & gothic arch across width
        s_t = np.linspace(0.0, 1.0, 16)
        ths = th_start + (th_end - th_start) * s_t
        z_arch = max_z * np.sin(math.pi * s_t) * (1.0 if k % 2 == 0 else -1.0)
        pts = np.column_stack([mid_r * np.cos(ths), mid_r * np.sin(ths), z_arch])
        scrolls.append(build_curved_tube(pts, r_wire, n_radial=10, closed_loop=False, cap_ends=True, round_caps=True))

        # Complementary opposing loop to create pierced filigree lattice
        z_opp = -max_z * np.sin(math.pi * s_t) * (1.0 if k % 2 == 0 else -1.0)
        pts2 = np.column_stack([mid_r * np.cos(ths), mid_r * np.sin(ths), z_opp])
        scrolls.append(build_curved_tube(pts2, r_wire * 0.92, n_radial=10, closed_loop=False, cap_ends=True, round_caps=True))

    return scrolls


def build_stadium_link(
    length_mm: float = 7.5,
    width_mm: float = 4.6,
    wire_diameter_mm: float = 1.15,
    n_seg: int = 44,
) -> trimesh.Trimesh:
    """Build a closed oval/stadium jewelry chain link in the XY plane."""
    r_wire = wire_diameter_mm / 2.0
    r_end = max(width_mm / 2.0 - r_wire, r_wire * 1.2)
    straight = max(length_mm - 2.0 * (r_end + r_wire), 0.2)
    hx = straight / 2.0

    # Sample smooth stadium perimeter
    n_arc = n_seg // 2
    pts = []
    # Right semicircle (-pi/2 -> +pi/2)
    for a in np.linspace(-math.pi / 2, math.pi / 2, n_arc, endpoint=False):
        pts.append([hx + r_end * math.cos(a), r_end * math.sin(a), 0.0])
    # Left semicircle (+pi/2 -> 3*pi/2)
    for a in np.linspace(math.pi / 2, 1.5 * math.pi, n_arc, endpoint=False):
        pts.append([-hx + r_end * math.cos(a), r_end * math.sin(a), 0.0])

    return build_curved_tube(np.asarray(pts), r_wire, n_radial=14, closed_loop=True)


def orient_gemstone_y_up(gem_mesh: trimesh.Trimesh) -> trimesh.Trimesh:
    """Rotate gemstone from Z-up (crown=+Z) into canonical Y-up (crown=+Y)."""
    m = gem_mesh.copy()
    rot = trimesh.transformations.rotation_matrix(-math.pi / 2.0, [1, 0, 0])
    m.apply_transform(rot)
    return m
