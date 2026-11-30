"""Independent Geometry Inspector — Topology, Ray-Cast Wall Thickness & Clearance."""

from __future__ import annotations

from typing import List, Optional, Tuple

import numpy as np
import trimesh
from trimesh import grouping

from ..models import DefectSeverity, GeometryDefect, ValidationReport


def measure_wall_thickness_raycast(
    mesh: trimesh.Trimesh,
    sample_count: int = 800,
    seed: int = 42,
) -> Tuple[Optional[float], Optional[float], Optional[float], Optional[float]]:
    """Estimate local wall thickness (mm) by casting inward rays from sampled surface points.

    Returns (min_mm, p5_mm, median_mm, max_mm). Returns Nones if mesh is empty or non-watertight.
    """
    if mesh.is_empty or not mesh.is_watertight or len(mesh.faces) == 0:
        return None, None, None, None

    rng = np.random.default_rng(seed)
    n = min(sample_count, max(120, len(mesh.faces) // 2))
    points, face_idx = trimesh.sample.sample_surface(mesh, n, seed=seed)
    normals = mesh.face_normals[face_idx]

    # Offset slightly inward along -normal to avoid self-hit at origin triangle
    eps = 1e-3
    origins = points - normals * eps
    directions = -normals

    locations, index_ray, _ = mesh.ray.intersects_location(
        ray_origins=origins,
        ray_directions=directions,
        multiple_hits=False,
    )
    if len(locations) == 0:
        return None, None, None, None

    dists = np.linalg.norm(locations - origins[index_ray], axis=1) + eps
    # Filter tiny numerical grazing hits (< 0.02 mm)
    dists = dists[dists > 0.02]
    if len(dists) == 0:
        return None, None, None, None

    return (
        round(float(np.min(dists)), 4),
        round(float(np.percentile(dists, 5)), 4),
        round(float(np.median(dists)), 4),
        round(float(np.max(dists)), 4),
    )


def inspect_mesh(
    mesh: trimesh.Trimesh,
    source_file: Optional[str] = None,
    expected_body_count: int = 1,
    min_wall_threshold_mm: float = 0.50,
    check_thickness: bool = True,
) -> ValidationReport:
    """Perform full independent structural & topological geometry inspection."""
    defects: List[GeometryDefect] = []

    if mesh.is_empty or len(mesh.faces) == 0:
        defects.append(GeometryDefect(
            defect_id="EMPTY_MESH",
            severity=DefectSeverity.CRITICAL,
            category="topology",
            location="global",
            description="Mesh contains zero faces",
        ))
        return ValidationReport(
            source_file=source_file,
            is_watertight=False,
            is_manifold=False,
            is_winding_consistent=False,
            open_boundary_edges=0,
            non_manifold_edges=0,
            degenerate_faces=0,
            duplicate_faces=0,
            euler_number=0,
            body_count=0,
            expected_body_count=expected_body_count,
            signed_volume_mm3=0.0,
            surface_area_mm2=0.0,
            extents_mm=[0.0, 0.0, 0.0],
            defects=defects,
            passed_geometry_gate=False,
        )

    # Edge multiplicity check: in a closed 2-manifold, every sorted undirected edge appears exactly 2 times
    edges_sorted = mesh.edges_sorted
    unique_edges, counts = np.unique(edges_sorted, axis=0, return_counts=True)
    open_edges = int(np.sum(counts == 1))
    non_manifold_edges = int(np.sum(counts > 2))

    tri_areas = trimesh.triangles.area(mesh.triangles)
    degenerate_faces = int(np.sum(tri_areas < 1e-10))

    sorted_faces = np.sort(mesh.faces, axis=1)
    _, face_counts = np.unique(sorted_faces, axis=0, return_counts=True)
    duplicate_faces = int(np.sum(face_counts > 1))

    watertight = bool(mesh.is_watertight)
    winding_ok = bool(mesh.is_winding_consistent)
    is_manifold = bool(watertight and open_edges == 0 and non_manifold_edges == 0)
    signed_vol = float(mesh.volume) if watertight else 0.0
    area = float(mesh.area)
    euler = int(mesh.euler_number)
    bodies = int(mesh.body_count)

    if not watertight or open_edges > 0:
        defects.append(GeometryDefect(
            defect_id="OPEN_BOUNDARIES",
            severity=DefectSeverity.CRITICAL,
            category="topology",
            location="boundary_edges",
            description=f"Mesh is not watertight ({open_edges} open boundary edges)",
            measured_value=float(open_edges),
            threshold_value=0.0,
        ))

    if non_manifold_edges > 0:
        defects.append(GeometryDefect(
            defect_id="NON_MANIFOLD_EDGES",
            severity=DefectSeverity.CRITICAL,
            category="topology",
            location="edges",
            description=f"{non_manifold_edges} non-manifold edges (shared by >2 faces)",
            measured_value=float(non_manifold_edges),
            threshold_value=0.0,
        ))

    if not winding_ok:
        defects.append(GeometryDefect(
            defect_id="INCONSISTENT_WINDING",
            severity=DefectSeverity.MAJOR,
            category="normals",
            location="faces",
            description="Inconsistent triangle winding order between adjacent faces",
        ))

    if watertight and signed_vol <= 0.0:
        defects.append(GeometryDefect(
            defect_id="INVERTED_NORMALS",
            severity=DefectSeverity.CRITICAL,
            category="normals",
            location="global",
            description=f"Signed volume is non-positive ({signed_vol:.4f} mm3); normals point inward",
            measured_value=signed_vol,
            threshold_value=0.0,
        ))

    if degenerate_faces > 0:
        defects.append(GeometryDefect(
            defect_id="DEGENERATE_FACES",
            severity=DefectSeverity.MINOR,
            category="mesh_quality",
            location="triangles",
            description=f"{degenerate_faces} zero/near-zero area triangles detected",
            measured_value=float(degenerate_faces),
            threshold_value=0.0,
        ))

    if duplicate_faces > 0:
        defects.append(GeometryDefect(
            defect_id="DUPLICATE_FACES",
            severity=DefectSeverity.MINOR,
            category="mesh_quality",
            location="triangles",
            description=f"{duplicate_faces} duplicate faces detected",
            measured_value=float(duplicate_faces),
            threshold_value=0.0,
        ))

    if bodies > expected_body_count:
        defects.append(GeometryDefect(
            defect_id="FLOATING_BODIES",
            severity=DefectSeverity.MAJOR,
            category="connectivity",
            location="components",
            description=f"Detected {bodies} disconnected shells vs expected {expected_body_count}",
            measured_value=float(bodies),
            threshold_value=float(expected_body_count),
        ))

    min_t = p5_t = med_t = max_t = None
    if check_thickness and watertight:
        min_t, p5_t, med_t, max_t = measure_wall_thickness_raycast(mesh)
        if p5_t is not None and p5_t < min_wall_threshold_mm:
            defects.append(GeometryDefect(
                defect_id="THIN_WALL_P5",
                severity=DefectSeverity.MAJOR,
                category="thickness",
                location="local_thin_region",
                description=f"5th-percentile local wall thickness {p5_t:.3f} mm < {min_wall_threshold_mm:.2f} mm",
                measured_value=p5_t,
                threshold_value=min_wall_threshold_mm,
            ))

    has_critical = any(d.severity == DefectSeverity.CRITICAL for d in defects)
    passed = watertight and is_manifold and winding_ok and signed_vol > 0 and not has_critical

    return ValidationReport(
        source_file=source_file,
        is_watertight=watertight,
        is_manifold=is_manifold,
        is_winding_consistent=winding_ok,
        open_boundary_edges=open_edges,
        non_manifold_edges=non_manifold_edges,
        degenerate_faces=degenerate_faces,
        duplicate_faces=duplicate_faces,
        euler_number=euler,
        body_count=bodies,
        expected_body_count=expected_body_count,
        signed_volume_mm3=round(signed_vol, 4),
        surface_area_mm2=round(area, 4),
        extents_mm=[round(float(x), 4) for x in mesh.extents],
        min_wall_thickness_mm=min_t,
        p5_wall_thickness_mm=p5_t,
        median_wall_thickness_mm=med_t,
        max_wall_thickness_mm=max_t,
        defects=defects,
        passed_geometry_gate=passed,
    )
