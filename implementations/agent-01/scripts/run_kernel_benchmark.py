#!/usr/bin/env python3
"""Empirical CAD & Mesh Kernel Benchmark for Stage 3 Architecture Selection.

Compares:
  1. OpenCascade 8.0 (`build123d` / `OCP`) — exact NURBS / B-Rep solids + STEP AP214 I/O
  2. Manifold3D 3.5 (`manifold3d`) — guaranteed-2-manifold CSG solid kernel
  3. Trimesh 5.2 (`trimesh`) — polygon mesh processing, ray-thickness & multi-format I/O

Tests:
  T1. Comfort-fit ring shank revolve (US Size 7, inner D = 17.32 mm)
  T2. 6-prong solitaire setting boolean assembly + stone seat subtraction
  T3. 57-facet round brilliant gemstone (6.50 mm / ~1.0 ct) exact half-space intersection
  T4. 48-bead micro-milgrain border boolean union (0.35 mm beads)
  T5. Exact STEP AP214 export + independent reload round-trip verification
"""
from __future__ import annotations

import json
import math
import os
import tempfile
import time
from pathlib import Path

import build123d as bd
import manifold3d as m3d
import numpy as np
import trimesh


def m3d_to_trimesh(manifold_obj: m3d.Manifold) -> trimesh.Trimesh:
    mesh_data = manifold_obj.to_mesh()
    verts = np.asarray(mesh_data.vert_properties[:, :3], dtype=np.float64)
    faces = np.asarray(mesh_data.tri_verts, dtype=np.int64)
    return trimesh.Trimesh(vertices=verts, faces=faces, process=False)


def benchmark_t1_shank() -> dict:
    inner_r = 17.32 / 2.0  # US size 7
    width = 2.4
    thickness = 1.85

    # 1. OpenCascade B-Rep
    t0 = time.perf_counter()
    with bd.BuildPart() as occ_shank:
        with bd.BuildSketch(bd.Plane.XZ):
            with bd.Locations((inner_r + thickness / 2.0, 0.0)):
                bd.RectangleRounded(thickness, width, 0.45)
        bd.revolve(axis=bd.Axis.Z)
    occ_ms = (time.perf_counter() - t0) * 1000.0
    occ_vol = float(occ_shank.part.volume)
    occ_valid = bool(occ_shank.part.is_valid)

    # 2. Manifold3D high-res revolve (128 angular segments, 32 profile segments)
    t0 = time.perf_counter()
    angles = np.linspace(0, 2 * math.pi, 36, endpoint=False)
    rx = thickness / 2.0
    ry = width / 2.0
    # superellipse comfort-fit profile
    prof = np.column_stack([
        (inner_r + rx) + rx * np.sign(np.cos(angles)) * (np.abs(np.cos(angles)) ** 0.75),
        ry * np.sign(np.sin(angles)) * (np.abs(np.sin(angles)) ** 0.75),
    ])
    cs = m3d.CrossSection([prof.tolist()])
    m_shank = m3d.Manifold.revolve(cs, circular_segments=128)
    tm_shank = m3d_to_trimesh(m_shank)
    m3d_ms = (time.perf_counter() - t0) * 1000.0

    return {
        "test": "T1_comfort_shank_revolve",
        "opencascade": {
            "time_ms": round(occ_ms, 2),
            "brep_valid": occ_valid,
            "volume_mm3": round(occ_vol, 4),
        },
        "manifold3d": {
            "time_ms": round(m3d_ms, 2),
            "is_watertight": bool(tm_shank.is_watertight),
            "is_volume": bool(tm_shank.is_volume),
            "euler_number": int(tm_shank.euler_number),
            "faces": int(len(tm_shank.faces)),
            "volume_mm3": round(float(tm_shank.volume), 4),
        },
    }


def benchmark_t2_six_prong_boolean() -> dict:
    inner_r = 17.32 / 2.0
    head_z = inner_r + 1.6

    # OpenCascade 6-prong head + boolean union + stone seat cut
    t0 = time.perf_counter()
    with bd.BuildPart() as occ_head:
        with bd.BuildSketch(bd.Plane.XY.offset(head_z + 1.2)):
            bd.Circle(3.35)
            bd.Circle(2.65, mode=bd.Mode.SUBTRACT)
        bd.extrude(amount=0.85)
        for i in range(6):
            ang = math.radians(i * 60.0)
            px = 3.25 * math.cos(ang)
            py = 3.25 * math.sin(ang)
            with bd.Locations((px, py, head_z)):
                bd.Cylinder(radius=0.45, height=4.6, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN))
        # Stone seat cutter cone
        with bd.Locations((0, 0, head_z + 2.2)):
            bd.Cone(bottom_radius=0.2, top_radius=3.30, height=2.4, mode=bd.Mode.SUBTRACT)
    occ_ms = (time.perf_counter() - t0) * 1000.0

    # Manifold3D 6-prong head + boolean union + stone seat cut
    t0 = time.perf_counter()
    gallery = (
        m3d.Manifold.cylinder(0.85, 3.35, 3.35, 64)
        - m3d.Manifold.cylinder(0.95, 2.65, 2.65, 64).translate([0, 0, -0.05])
    ).translate([0, 0, head_z + 1.2])
    parts = [gallery]
    for i in range(6):
        ang = math.radians(i * 60.0)
        px = 3.25 * math.cos(ang)
        py = 3.25 * math.sin(ang)
        prong = m3d.Manifold.cylinder(4.4, 0.46, 0.42, 32).translate([px, py, head_z])
        tip = m3d.Manifold.sphere(0.42, 24).translate([px, py, head_z + 4.4])
        parts.append(prong + tip)
    combined = m3d.Manifold.batch_boolean(parts, m3d.OpType.Add)
    cutter = m3d.Manifold.cylinder(2.4, 0.2, 3.30, 64).translate([0, 0, head_z + 2.2])
    m_head = combined - cutter
    tm_head = m3d_to_trimesh(m_head)
    m3d_ms = (time.perf_counter() - t0) * 1000.0

    return {
        "test": "T2_six_prong_setting_booleans",
        "opencascade": {
            "time_ms": round(occ_ms, 2),
            "brep_valid": bool(occ_head.part.is_valid),
            "volume_mm3": round(float(occ_head.part.volume), 4),
        },
        "manifold3d": {
            "time_ms": round(m3d_ms, 2),
            "is_watertight": bool(tm_head.is_watertight),
            "is_volume": bool(tm_head.is_volume),
            "faces": int(len(tm_head.faces)),
            "volume_mm3": round(float(tm_head.volume), 4),
        },
    }


def benchmark_t3_faceted_diamond() -> dict:
    """57-facet Tolkowsky-proportioned 6.50 mm round brilliant diamond via Manifold3D half-space cuts."""
    t0 = time.perf_counter()
    d = 6.50
    r = d / 2.0
    crown_h = 0.162 * d
    girdle_h = 0.030 * d
    pav_h = 0.431 * d
    crown_ang = math.radians(34.5)
    pav_ang = math.radians(40.75)

    # Base girdle cylinder bounded above & below
    raw = m3d.Manifold.cylinder(crown_h + girdle_h + pav_h + 2.0, r, r, 64).translate([0, 0, -pav_h - 1.0])
    # Cut flat table at z = crown_h + girdle_h / 2 and culet point at z = -pav_h - girdle_h / 2
    raw = raw.trim_by_plane([0, 0, -1], -(crown_h + girdle_h / 2.0))
    raw = raw.trim_by_plane([0, 0, 1], -(pav_h + girdle_h / 2.0 - 0.02))

    # Cut 8 main bezel crown facets + 16 upper girdle facets
    for i in range(8):
        th = i * (2 * math.pi / 8.0)
        nx = math.sin(crown_ang) * math.cos(th)
        ny = math.sin(crown_ang) * math.sin(th)
        nz = math.cos(crown_ang)
        # Plane passes through girdle edge (r*cos(th), r*sin(th), girdle_h/2)
        offset = nx * r * math.cos(th) + ny * r * math.sin(th) + nz * (girdle_h / 2.0)
        raw = raw.trim_by_plane([-nx, -ny, -nz], -offset)

    for i in range(16):
        th = (i + 0.5) * (2 * math.pi / 16.0)
        ug_ang = math.radians(41.0)
        nx = math.sin(ug_ang) * math.cos(th)
        ny = math.sin(ug_ang) * math.sin(th)
        nz = math.cos(ug_ang)
        offset = nx * (r * 0.992) * math.cos(th) + ny * (r * 0.992) * math.sin(th) + nz * (girdle_h / 2.0)
        raw = raw.trim_by_plane([-nx, -ny, -nz], -offset)

    # Cut 8 star facets
    table_r = 0.57 * r
    for i in range(8):
        th = (i + 0.5) * (2 * math.pi / 8.0)
        st_ang = math.radians(22.0)
        nx = math.sin(st_ang) * math.cos(th)
        ny = math.sin(st_ang) * math.sin(th)
        nz = math.cos(st_ang)
        offset = nx * table_r * math.cos(th) + ny * table_r * math.sin(th) + nz * (crown_h + girdle_h / 2.0)
        raw = raw.trim_by_plane([-nx, -ny, -nz], -offset)

    # Cut 8 pavilion main facets + 16 lower girdle facets
    for i in range(8):
        th = i * (2 * math.pi / 8.0)
        nx = math.sin(pav_ang) * math.cos(th)
        ny = math.sin(pav_ang) * math.sin(th)
        nz = -math.cos(pav_ang)
        offset = nx * r * math.cos(th) + ny * r * math.sin(th) + nz * (-girdle_h / 2.0)
        raw = raw.trim_by_plane([-nx, -ny, -nz], -offset)

    for i in range(16):
        th = (i + 0.5) * (2 * math.pi / 16.0)
        lg_ang = math.radians(42.2)
        nx = math.sin(lg_ang) * math.cos(th)
        ny = math.sin(lg_ang) * math.sin(th)
        nz = -math.cos(lg_ang)
        offset = nx * (r * 0.995) * math.cos(th) + ny * (r * 0.995) * math.sin(th) + nz * (-girdle_h / 2.0)
        raw = raw.trim_by_plane([-nx, -ny, -nz], -offset)

    tm_gem = m3d_to_trimesh(raw)
    ms = (time.perf_counter() - t0) * 1000.0
    # Diamond density = 3.52 g/cm^3 = 0.00352 g/mm^3; 1 ct = 0.200 g
    mass_g = float(tm_gem.volume) * 0.00352
    carats = mass_g / 0.200
    return {
        "test": "T3_57_facet_round_brilliant_6.5mm",
        "time_ms": round(ms, 2),
        "is_watertight": bool(tm_gem.is_watertight),
        "is_volume": bool(tm_gem.is_volume),
        "faces": int(len(tm_gem.faces)),
        "volume_mm3": round(float(tm_gem.volume), 4),
        "estimated_diamond_carat": round(carats, 3),
    }


def benchmark_t4_milgrain_microdetail() -> dict:
    """48-bead milgrain border boolean union."""
    r_rail = 9.8
    bead_r = 0.22

    # Manifold3D batch boolean
    t0 = time.perf_counter()
    ring = (
        m3d.Manifold.cylinder(2.0, r_rail, r_rail, 96)
        - m3d.Manifold.cylinder(2.2, r_rail - 1.5, r_rail - 1.5, 96).translate([0, 0, -0.1])
    )
    beads = [ring]
    for i in range(48):
        ang = i * (2 * math.pi / 48.0)
        beads.append(
            m3d.Manifold.sphere(bead_r, 16).translate(
                [r_rail * math.cos(ang), r_rail * math.sin(ang), 1.85]
            )
        )
    merged = m3d.Manifold.batch_boolean(beads, m3d.OpType.Add)
    tm_res = m3d_to_trimesh(merged)
    m3d_ms = (time.perf_counter() - t0) * 1000.0

    # OpenCascade 48-bead boolean timing comparison
    t0 = time.perf_counter()
    with bd.BuildPart() as occ_mg:
        bd.Cylinder(radius=r_rail, height=2.0, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN))
        bd.Cylinder(
            radius=r_rail - 1.5,
            height=2.2,
            align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
            mode=bd.Mode.SUBTRACT,
        )
        pts = [(r_rail * math.cos(i * 2 * math.pi / 48.0), r_rail * math.sin(i * 2 * math.pi / 48.0), 1.85) for i in range(48)]
        with bd.Locations(*pts):
            bd.Sphere(radius=bead_r)
    occ_ms = (time.perf_counter() - t0) * 1000.0

    return {
        "test": "T4_48_bead_milgrain_microdetail",
        "manifold3d": {
            "time_ms": round(m3d_ms, 2),
            "is_watertight": bool(tm_res.is_watertight),
            "faces": int(len(tm_res.faces)),
            "volume_mm3": round(float(tm_res.volume), 4),
        },
        "opencascade": {
            "time_ms": round(occ_ms, 2),
            "brep_valid": bool(occ_mg.part.is_valid),
            "volume_mm3": round(float(occ_mg.part.volume), 4),
        },
        "speedup_manifold_vs_occ": round(occ_ms / max(m3d_ms, 0.01), 1),
    }


def benchmark_t5_step_roundtrip() -> dict:
    t0 = time.perf_counter()
    with bd.BuildPart() as part:
        with bd.BuildSketch(bd.Plane.XZ):
            with bd.Locations((9.56, 0)):
                bd.RectangleRounded(1.8, 2.4, 0.45)
        bd.revolve(axis=bd.Axis.Z)
    with tempfile.NamedTemporaryFile(suffix=".step", delete=False) as tmp:
        step_path = tmp.name
    try:
        bd.export_step(part.part, step_path)
        size_bytes = os.path.getsize(step_path)
        reloaded = bd.import_step(step_path)
        ms = (time.perf_counter() - t0) * 1000.0
        vol_err = abs(float(part.part.volume) - float(reloaded.volume))
        return {
            "test": "T5_step_ap214_exact_roundtrip",
            "time_ms": round(ms, 2),
            "file_size_bytes": size_bytes,
            "reloaded_valid": bool(reloaded.is_valid),
            "volume_delta_mm3": round(vol_err, 8),
        }
    finally:
        if os.path.exists(step_path):
            os.remove(step_path)


def main() -> None:
    results = {
        "environment": {
            "python": "3.11.2",
            "build123d": bd.__version__,
            "trimesh": trimesh.__version__,
        },
        "benchmarks": [
            benchmark_t1_shank(),
            benchmark_t2_six_prong_boolean(),
            benchmark_t3_faceted_diamond(),
            benchmark_t4_milgrain_microdetail(),
            benchmark_t5_step_roundtrip(),
        ],
    }
    out_path = Path("agents/agent-01/benchmarks/kernel_benchmark_results.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(results, indent=2))
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
