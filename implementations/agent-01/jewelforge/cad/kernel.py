"""Manifold3D + Trimesh CAD Kernel Adapter & Parametric Sweep Primitives."""

from __future__ import annotations

import math
from typing import List, Optional, Sequence, Tuple

import manifold3d as m3d
import numpy as np
import trimesh


def manifold_to_trimesh(mf: m3d.Manifold) -> trimesh.Trimesh:
    mesh = mf.to_mesh()
    verts = np.asarray(mesh.vert_properties[:, :3], dtype=np.float64)
    faces = np.asarray(mesh.tri_verts, dtype=np.int64)
    tm = trimesh.Trimesh(vertices=verts, faces=faces, process=False)
    tm.fix_normals()
    return tm


def trimesh_to_manifold(tm: trimesh.Trimesh) -> m3d.Manifold:
    verts = np.asarray(tm.vertices, dtype=np.float32)
    faces = np.asarray(tm.faces, dtype=np.uint32)
    m = m3d.Mesh(verts, faces)
    m.merge()
    return m3d.Manifold(m)


def make_profile_2d(
    profile: str,
    thickness_mm: float,
    width_mm: float,
    n_pts: int = 28,
) -> np.ndarray:
    """Return 2D cross-section polygon (N, 2) in (radial_offset, axial_z) centered near radial_offset = thickness/2.

    Inner face (toward finger) lies at x = 0; outer face lies at x = thickness_mm.
    Axial width lies in [-width_mm/2, +width_mm/2].
    """
    t = float(thickness_mm)
    w = float(width_mm)
    hw = w / 2.0
    pts: List[Tuple[float, float]] = []

    if profile == "flat":
        c = min(0.12 * min(t, w), 0.18)
        pts = [
            (0.0, -hw + c),
            (c, -hw),
            (t - c, -hw),
            (t, -hw + c),
            (t, hw - c),
            (t - c, hw),
            (c, hw),
            (0.0, hw - c),
        ]
    elif profile == "knife_edge":
        dome_in = min(0.22 * t, 0.35)
        # Inner comfort curve, outer pointed ridge at (t, 0)
        n_in = max(8, n_pts // 2)
        for i in range(n_in):
            ang = math.pi / 2 - i * math.pi / (n_in - 1)
            z = math.sin(ang) * hw
            x = dome_in * (1.0 - math.cos(ang))
            pts.append((x, -z))
        # Outer bevels to ridge
        pts.append((t * 0.58, hw * 0.72))
        pts.append((t, 0.0))
        pts.append((t * 0.58, -hw * 0.72))
        # Reorder counter-clockwise cleanly
        # Actually build CCW: inner from +hw to -hw at x~0, then outer from -hw -> ridge -> +hw
        pts = []
        for i in range(n_in):
            frac = i / (n_in - 1)  # 0 -> 1
            z = hw * (1.0 - 2.0 * frac)  # +hw -> -hw
            x = dome_in * (1.0 - math.cos((frac - 0.5) * math.pi))
            pts.append((x, z))
        pts.append((t * 0.55, -hw * 0.78))
        pts.append((t, 0.0))
        pts.append((t * 0.55, hw * 0.78))
    elif profile == "d_shape":
        # Flat inner face, rounded outer D-arch
        pts.append((0.0, hw))
        pts.append((0.0, -hw))
        n_out = max(12, n_pts)
        for i in range(n_out):
            ang = -math.pi / 2 + (i / (n_out - 1)) * math.pi
            x = t * math.cos(ang)
            z = hw * math.sin(ang)
            pts.append((max(0.08, x), z))
    elif profile == "rounded":
        # Full ellipse shifted so min x = 0
        for i in range(n_pts):
            ang = 2.0 * math.pi * i / n_pts
            x = 0.5 * t * (1.0 - math.cos(ang))
            z = hw * math.sin(ang)
            pts.append((x, z))
    else:
        # "comfort_fit" / "cathedral" / "tapered" / default: gentle inner dome + smooth outer arch
        for i in range(n_pts):
            ang = 2.0 * math.pi * i / n_pts
            # Superellipse / asymmetric comfort fit
            ca = math.cos(ang)
            sa = math.sin(ang)
            # Inner side (ca < 0) flatter dome (0.28t), outer side (ca >= 0) fuller arch (0.72t)
            if ca < 0:
                x = 0.28 * t * (1.0 + ca)
            else:
                x = 0.28 * t + 0.72 * t * ca
            z = hw * (abs(sa) ** 0.85) * (1.0 if sa >= 0 else -1.0)
            pts.append((x, z))

    arr = np.asarray(pts, dtype=np.float64)
    # Ensure CCW orientation via shoelace area
    area = 0.5 * np.sum(arr[:, 0] * np.roll(arr[:, 1], -1) - np.roll(arr[:, 0], -1) * arr[:, 1])
    if area < 0:
        arr = arr[::-1].copy()
    return arr


def sweep_closed_loop(
    centers: np.ndarray,
    normals: np.ndarray,
    binormals: np.ndarray,
    profiles_2d: Sequence[np.ndarray],
) -> m3d.Manifold:
    """Sweep a sequence of 2D closed cross-sections along a closed 3D loop -> guaranteed watertight Manifold.

    Each profiles_2d[i] has identical vertex count M and shape (M, 2): (along normal, along binormal).
    """
    N = len(centers)
    M = len(profiles_2d[0])
    verts = np.zeros((N * M, 3), dtype=np.float64)
    for i in range(N):
        c = centers[i]
        n = normals[i]
        b = binormals[i]
        p = profiles_2d[i]
        verts[i * M : (i + 1) * M] = c[None, :] + p[:, 0:1] * n[None, :] + p[:, 1:2] * b[None, :]

    faces = []
    for i in range(N):
        i_next = (i + 1) % N
        base_a = i * M
        base_b = i_next * M
        for j in range(M):
            j_next = (j + 1) % M
            v00 = base_a + j
            v01 = base_a + j_next
            v10 = base_b + j
            v11 = base_b + j_next
            faces.append([v00, v10, v11])
            faces.append([v00, v11, v01])

    tm = trimesh.Trimesh(vertices=verts, faces=np.asarray(faces, dtype=np.int64), process=False)
    tm.fix_normals()
    if tm.volume < 0:
        tm.invert()
    return trimesh_to_manifold(tm)


def sweep_open_tube(
    points: np.ndarray,
    radii: Sequence[float],
    segments: int = 16,
    cap_ends: bool = True,
) -> m3d.Manifold:
    """Sweep a variable-radius circular tube along an open 3D polyline with parallel-transport frames."""
    P = np.asarray(points, dtype=np.float64)
    N = len(P)
    assert N >= 2, "Need at least 2 points for open tube sweep"

    # Tangents
    tangents = np.zeros_like(P)
    tangents[0] = P[1] - P[0]
    tangents[-1] = P[-1] - P[-2]
    if N > 2:
        tangents[1:-1] = P[2:] - P[:-2]
    norms = np.linalg.norm(tangents, axis=1, keepdims=True)
    tangents = tangents / np.maximum(norms, 1e-9)

    # Initial frame
    t0 = tangents[0]
    ref = np.array([1.0, 0.0, 0.0]) if abs(t0[0]) < 0.8 else np.array([0.0, 1.0, 0.0])
    n0 = np.cross(t0, ref)
    n0 /= np.linalg.norm(n0)
    b0 = np.cross(t0, n0)

    normals = np.zeros_like(P)
    binormals = np.zeros_like(P)
    normals[0] = n0
    binormals[0] = b0

    for i in range(1, N):
        # Parallel transport
        v = np.cross(tangents[i - 1], tangents[i])
        s = np.linalg.norm(v)
        c = float(np.dot(tangents[i - 1], tangents[i]))
        if s < 1e-8:
            normals[i] = normals[i - 1]
        else:
            axis = v / s
            ang = math.atan2(s, c)
            # Rodrigues rotation of normals[i-1]
            n_prev = normals[i - 1]
            normals[i] = (
                n_prev * math.cos(ang)
                + np.cross(axis, n_prev) * math.sin(ang)
                + axis * np.dot(axis, n_prev) * (1.0 - math.cos(ang))
            )
            normals[i] /= np.linalg.norm(normals[i])
        binormals[i] = np.cross(tangents[i], normals[i])

    angles = np.linspace(0.0, 2.0 * math.pi, segments, endpoint=False)
    ca = np.cos(angles)[:, None]
    sa = np.sin(angles)[:, None]

    verts_list = []
    for i in range(N):
        r = float(radii[i])
        ring = P[i][None, :] + r * (ca * normals[i][None, :] + sa * binormals[i][None, :])
        verts_list.append(ring)

    verts = np.vstack(verts_list)
    faces = []
    for i in range(N - 1):
        b0_idx = i * segments
        b1_idx = (i + 1) * segments
        for j in range(segments):
            jn = (j + 1) % segments
            faces.append([b0_idx + j, b1_idx + j, b1_idx + jn])
            faces.append([b0_idx + j, b1_idx + jn, b0_idx + jn])

    if cap_ends:
        # Build smooth hemispherical dome caps directly inside the single mesh (no tangent boolean seam!)
        dome_steps = 4
        # Start dome extending along -tangents[0]
        start_rings = []
        for s_idx in range(dome_steps - 1, 0, -1):
            phi = (s_idx / dome_steps) * (math.pi / 2.0)
            r_dome = float(radii[0]) * math.cos(phi)
            offset = -tangents[0] * (float(radii[0]) * math.sin(phi))
            ring = (P[0] + offset)[None, :] + r_dome * (ca * normals[0][None, :] + sa * binormals[0][None, :])
            start_rings.append(ring)

        # End dome extending along +tangents[-1]
        end_rings = []
        for s_idx in range(1, dome_steps):
            phi = (s_idx / dome_steps) * (math.pi / 2.0)
            r_dome = float(radii[-1]) * math.cos(phi)
            offset = tangents[-1] * (float(radii[-1]) * math.sin(phi))
            ring = (P[-1] + offset)[None, :] + r_dome * (ca * normals[-1][None, :] + sa * binormals[-1][None, :])
            end_rings.append(ring)

        all_rings = start_rings + verts_list + end_rings
        total_rings = len(all_rings)
        verts = np.vstack(all_rings)
        faces = []
        for i in range(total_rings - 1):
            b0_idx = i * segments
            b1_idx = (i + 1) * segments
            for j in range(segments):
                jn = (j + 1) % segments
                faces.append([b0_idx + j, b1_idx + j, b1_idx + jn])
                faces.append([b0_idx + j, b1_idx + jn, b0_idx + jn])

        idx_start_pole = len(verts)
        idx_end_pole = len(verts) + 1
        p_start_pole = (P[0] - tangents[0] * float(radii[0])).reshape(1, 3)
        p_end_pole = (P[-1] + tangents[-1] * float(radii[-1])).reshape(1, 3)
        verts = np.vstack([verts, p_start_pole, p_end_pole])
        b_last = (total_rings - 1) * segments
        for j in range(segments):
            jn = (j + 1) % segments
            faces.append([idx_start_pole, jn, j])
            faces.append([idx_end_pole, b_last + j, b_last + jn])

    tm = trimesh.Trimesh(vertices=verts, faces=np.asarray(faces, dtype=np.int64), process=False)
    tm.fix_normals()
    if tm.volume < 0:
        tm.invert()
    return trimesh_to_manifold(tm)


def sweep_closed_tube(
    points: np.ndarray,
    radius: float,
    segments: int = 14,
) -> m3d.Manifold:
    """Sweep a circular cross-section along a closed 3D loop (no duplicate endpoint).

    Uses smooth closed-loop tangents & sweep_closed_loop for guaranteed-watertight Manifold.
    """
    P = np.asarray(points, dtype=np.float64)
    # Strip duplicate closing point if passed
    if len(P) > 2 and np.linalg.norm(P[-1] - P[0]) < 1e-6:
        P = P[:-1]
    N = len(P)
    assert N >= 3, "Need at least 3 distinct points for closed tube sweep"

    # Symmetric periodic tangents
    tangents = np.roll(P, -1, axis=0) - np.roll(P, 1, axis=0)
    tangents /= np.maximum(np.linalg.norm(tangents, axis=1, keepdims=True), 1e-9)

    t0 = tangents[0]
    ref = np.array([0.0, 0.0, 1.0]) if abs(t0[2]) < 0.8 else np.array([1.0, 0.0, 0.0])
    n0 = np.cross(t0, ref)
    n0 /= np.linalg.norm(n0)

    normals = np.zeros_like(P)
    binormals = np.zeros_like(P)
    normals[0] = n0
    binormals[0] = np.cross(t0, n0)

    for i in range(1, N):
        v = np.cross(tangents[i - 1], tangents[i])
        s = np.linalg.norm(v)
        c = float(np.dot(tangents[i - 1], tangents[i]))
        if s < 1e-8:
            normals[i] = normals[i - 1]
        else:
            axis = v / s
            ang = math.atan2(s, c)
            n_prev = normals[i - 1]
            normals[i] = (
                n_prev * math.cos(ang)
                + np.cross(axis, n_prev) * math.sin(ang)
                + axis * np.dot(axis, n_prev) * (1.0 - math.cos(ang))
            )
            normals[i] /= np.linalg.norm(normals[i])
        binormals[i] = np.cross(tangents[i], normals[i])

    # Close twist mismatch smoothly around the loop!
    # Transport from N-1 back to 0 to measure holonomy angle
    v_last = np.cross(tangents[-1], tangents[0])
    s_last = np.linalg.norm(v_last)
    c_last = float(np.dot(tangents[-1], tangents[0]))
    if s_last < 1e-8:
        n_back = normals[-1]
    else:
        axis = v_last / s_last
        ang = math.atan2(s_last, c_last)
        n_prev = normals[-1]
        n_back = (
            n_prev * math.cos(ang)
            + np.cross(axis, n_prev) * math.sin(ang)
            + axis * np.dot(axis, n_prev) * (1.0 - math.cos(ang))
        )
        n_back /= np.linalg.norm(n_back)

    twist = math.atan2(float(np.dot(n_back, binormals[0])), float(np.dot(n_back, normals[0])))
    if abs(twist) > 1e-6:
        for i in range(N):
            phi = -twist * (i / N)
            n_i, b_i = normals[i].copy(), binormals[i].copy()
            normals[i] = math.cos(phi) * n_i + math.sin(phi) * b_i
            binormals[i] = -math.sin(phi) * n_i + math.cos(phi) * b_i

    angles = np.linspace(0.0, 2.0 * math.pi, segments, endpoint=False)
    circle_2d = np.column_stack([radius * np.cos(angles), radius * np.sin(angles)])
    return sweep_closed_loop(P, normals, binormals, [circle_2d] * N)


def make_cylinder_between(p0: Sequence[float], p1: Sequence[float], r0: float, r1: Optional[float] = None, segments: int = 20) -> m3d.Manifold:
    """Create a watertight tapered cylinder between 3D points p0 and p1."""
    a = np.asarray(p0, dtype=np.float64)
    b = np.asarray(p1, dtype=np.float64)
    vec = b - a
    length = float(np.linalg.norm(vec))
    if length < 1e-6:
        return m3d.Manifold.sphere(r0, segments).translate(tuple(a))
    r_top = r0 if r1 is None else r1
    cyl = m3d.Manifold.cylinder(length, r0, r_top, segments, center=False)
    # Orient +Z to vec
    z_axis = np.array([0.0, 0.0, 1.0])
    d = vec / length
    dot = float(np.clip(np.dot(z_axis, d), -1.0, 1.0))
    if dot < -0.999999:
        mat = np.eye(4)
        mat[1, 1] = -1.0
        mat[2, 2] = -1.0
    elif dot > 0.999999:
        mat = np.eye(4)
    else:
        axis = np.cross(z_axis, d)
        axis /= np.linalg.norm(axis)
        ang = math.acos(dot)
        K = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
        R = np.eye(3) + math.sin(ang) * K + (1.0 - math.cos(ang)) * (K @ K)
        mat = np.eye(4)
        mat[:3, :3] = R
    mat[:3, 3] = a
    return cyl.transform(mat[:3, :])


def batch_union(manifolds: List[m3d.Manifold]) -> m3d.Manifold:
    if not manifolds:
        return m3d.Manifold()
    if len(manifolds) == 1:
        return manifolds[0]
    return m3d.Manifold.batch_boolean(manifolds, m3d.OpType.Add)
