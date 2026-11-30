"""Independent Automated Geometry Quality Control (Section 14).

Evaluates generated 3D assemblies using Trimesh + SciPy spatial ray-casting:
- Watertightness & 2-manifoldness
- Open boundary edges & non-manifold edges
- Degenerate triangles, duplicate faces, duplicate vertices
- Normal orientation / signed volume
- Connected components & floating fragments
- Component interpenetration / stone-seat contact checks
- Model scale & bounding dimensions
- Ray-cast local wall thickness estimation (min, p5, median, max)
"""

from __future__ import annotations

from typing import Dict, List, Tuple

import numpy as np
import trimesh

from ..cad.generators import Assembly, ComponentGeometry
from ..schemas import GeometryValidationReport, ValidationIssue


def measure_wall_thickness_raycast(
    mesh: trimesh.Trimesh,
    sample_count: int = 350,
    seed: int = 42,
) -> Dict[str, float]:
    """Estimate local wall thickness by firing inward rays from sampled surface points.

    Uses trimesh ray-triangle intersection (pure-numpy triangle intersector when embree is absent).
    Returns min, p5, median, max thickness in mm.
    """
    if len(mesh.faces) == 0 or len(mesh.vertices) == 0:
        return {"min_mm": 0.0, "p5_mm": 0.0, "median_mm": 0.0, "max_mm": 0.0, "samples": 0}

    rng = np.random.default_rng(seed)
    n_s = min(sample_count, max(80, len(mesh.faces) // 2))
    # Weighted surface sampling by triangle area
    areas = mesh.area_faces
    total_a = float(np.sum(areas))
    if total_a <= 1e-12:
        return {"min_mm": 0.0, "p5_mm": 0.0, "median_mm": 0.0, "max_mm": 0.0, "samples": 0}
    probs = areas / total_a
    face_idx = rng.choice(len(mesh.faces), size=n_s, p=probs)
    u = rng.random(n_s)
    v = rng.random(n_s)
    flip = (u + v) > 1.0
    u[flip] = 1.0 - u[flip]
    v[flip] = 1.0 - v[flip]
    tris = mesh.triangles[face_idx]
    origins = tris[:, 0] + u[:, None] * (tris[:, 1] - tris[:, 0]) + v[:, None] * (tris[:, 2] - tris[:, 0])
    normals = mesh.face_normals[face_idx]
    # Offset slightly inward to avoid self-hit at origin
    eps = 1e-3
    ray_origins = origins - normals * eps
    ray_dirs = -normals

    locations, index_ray, _ = mesh.ray.intersects_location(
        ray_origins=ray_origins,
        ray_directions=ray_dirs,
        multiple_hits=False,
    )
    if len(locations) == 0:
        return {"min_mm": 0.0, "p5_mm": 0.0, "median_mm": 0.0, "max_mm": 0.0, "samples": 0}

    dists = np.linalg.norm(locations - origins[index_ray], axis=1)
    # Filter numerical noise (<0.05 mm grazing hits) and extreme chord hits
    valid = dists[(dists >= 0.05) & (dists < float(np.max(mesh.extents)) * 0.95)]
    if len(valid) == 0:
        valid = dists[dists >= 0.01]
    if len(valid) == 0:
        return {"min_mm": 0.0, "p5_mm": 0.0, "median_mm": 0.0, "max_mm": 0.0, "samples": 0}

    return {
        "min_mm": round(float(np.min(valid)), 3),
        "p5_mm": round(float(np.percentile(valid, 5)), 3),
        "median_mm": round(float(np.median(valid)), 3),
        "max_mm": round(float(np.max(valid)), 3),
        "samples": int(len(valid)),
    }


def inspect_component(comp: ComponentGeometry) -> Tuple[Dict, List[ValidationIssue]]:
    """Run independent geometry inspection on one component mesh."""
    m = comp.mesh
    issues: List[ValidationIssue] = []

    n_v = int(len(m.vertices))
    n_f = int(len(m.faces))
    if n_v == 0 or n_f == 0:
        issues.append(ValidationIssue(
            code="EMPTY_GEOMETRY", severity="CRITICAL", component_id=comp.component_id,
            message="Component has zero vertices or faces.",
        ))
        return {
            "component_id": comp.component_id, "name": comp.name, "is_gem": comp.is_gem,
            "vertices": 0, "triangles": 0, "is_watertight": False, "is_manifold": False,
            "open_boundary_edges": 0, "non_manifold_edges": 0, "degenerate_triangles": 0,
            "duplicate_faces": 0, "duplicate_vertices": 0, "inverted_normals": True,
            "connected_components": 0, "floating_fragments": 0, "volume_mm3": 0.0,
            "surface_area_mm2": 0.0, "wall_thickness_mm": {"min_mm": 0.0, "p5_mm": 0.0, "median_mm": 0.0, "max_mm": 0.0, "samples": 0},
        }, issues

    # Topology & edge valence check
    edges = m.edges_sorted
    _, counts = np.unique(edges, axis=0, return_counts=True)
    open_edges = int(np.sum(counts == 1))
    non_manifold_edges = int(np.sum(counts > 2))
    is_manifold = (open_edges == 0) and (non_manifold_edges == 0)
    is_watertight = bool(m.is_watertight)

    # Degenerate & duplicate checks
    areas = m.area_faces
    degen_tris = int(np.sum(areas < 1e-10))
    dup_faces = int(n_f - int(np.sum(m.unique_faces())))
    rounded_v = np.round(m.vertices, 6)
    _, unique_v_idx = np.unique(rounded_v, axis=0, return_index=True)
    dup_verts = int(n_v - len(unique_v_idx))

    # Signed volume & normal orientation
    vol = float(m.volume) if is_watertight else 0.0
    inverted = (not bool(m.is_winding_consistent)) or (is_watertight and vol < 0)

    # Connected components & tiny floating debris detection
    splits = m.split(only_watertight=False)
    n_cc = len(splits)
    floating = 0
    if n_cc > 1:
        vols = [abs(float(p.volume)) if p.is_watertight else float(p.area) * 0.01 for p in splits]
        max_v = max(vols) if vols else 0.0
        floating = sum(1 for v in vols if v < max_v * 0.002)

    # Wall thickness ray-cast (only meaningful for metal components)
    wt = (
        measure_wall_thickness_raycast(m, sample_count=260)
        if not comp.is_gem
        else {"min_mm": round(float(np.min(m.extents)), 3), "p5_mm": round(float(np.min(m.extents)), 3),
              "median_mm": round(float(np.median(m.extents)), 3), "max_mm": round(float(np.max(m.extents)), 3), "samples": 0}
    )

    if not is_watertight:
        issues.append(ValidationIssue(
            code="NOT_WATERTIGHT", severity="CRITICAL", component_id=comp.component_id,
            message=f"Mesh is not watertight (open_boundary_edges={open_edges}).",
            measured_value=float(open_edges), threshold_value=0.0, unit="edges",
        ))
    if non_manifold_edges > 0:
        issues.append(ValidationIssue(
            code="NON_MANIFOLD_EDGES", severity="CRITICAL", component_id=comp.component_id,
            message=f"Detected {non_manifold_edges} non-manifold edge(s).",
            measured_value=float(non_manifold_edges), threshold_value=0.0, unit="edges",
        ))
    if inverted:
        issues.append(ValidationIssue(
            code="INVERTED_NORMALS", severity="ERROR", component_id=comp.component_id,
            message="Surface normals are inverted or winding is inconsistent.",
        ))
    if degen_tris > 0:
        issues.append(ValidationIssue(
            code="DEGENERATE_TRIANGLES", severity="WARNING", component_id=comp.component_id,
            message=f"Detected {degen_tris} near-zero-area degenerate triangle(s).",
            measured_value=float(degen_tris), threshold_value=0.0, unit="faces",
        ))
    if floating > 0:
        issues.append(ValidationIssue(
            code="FLOATING_FRAGMENTS", severity="WARNING", component_id=comp.component_id,
            message=f"Detected {floating} tiny disconnected floating fragment(s).",
            measured_value=float(floating), threshold_value=0.0, unit="shells",
        ))

    # Scale sanity check (jewelry should be in mm, e.g. 0.5 mm to 250 mm)
    max_ext = float(np.max(m.extents))
    if max_ext < 0.3 or max_ext > 300.0:
        issues.append(ValidationIssue(
            code="ABNORMAL_SCALE", severity="ERROR", component_id=comp.component_id,
            message=f"Component max dimension {max_ext:.3f} mm outside expected jewelry scale [0.3, 300] mm.",
            measured_value=max_ext, unit="mm",
        ))

    if (not comp.is_gem) and wt["p5_mm"] > 0.0 and wt["p5_mm"] < 0.35:
        issues.append(ValidationIssue(
            code="THIN_WALL_WARNING", severity="WARNING", component_id=comp.component_id,
            message=f"5th-percentile ray-cast wall thickness is {wt['p5_mm']:.3f} mm (< 0.35 mm fine-wire threshold).",
            measured_value=wt["p5_mm"], threshold_value=0.35, unit="mm",
        ))

    summary = {
        "component_id": comp.component_id,
        "name": comp.name,
        "component_type": comp.component_type,
        "is_gem": comp.is_gem,
        "vertices": n_v,
        "triangles": n_f,
        "is_watertight": is_watertight,
        "is_manifold": is_manifold,
        "open_boundary_edges": open_edges,
        "non_manifold_edges": non_manifold_edges,
        "degenerate_triangles": degen_tris,
        "duplicate_faces": dup_faces,
        "duplicate_vertices": dup_verts,
        "inverted_normals": inverted,
        "connected_components": n_cc,
        "floating_fragments": floating,
        "volume_mm3": round(abs(vol), 4),
        "surface_area_mm2": round(float(m.area), 4),
        "extents_mm": [round(float(x), 3) for x in m.extents],
        "wall_thickness_mm": wt,
    }
    return summary, issues


def validate_assembly(assembly: Assembly) -> GeometryValidationReport:
    """Perform full independent geometry QC across all components in an Assembly."""
    comp_reports: List[Dict] = []
    all_issues: List[ValidationIssue] = []

    for c in assembly.components:
        rep, iss = inspect_component(c)
        comp_reports.append(rep)
        all_issues.extend(iss)

    # Check metal-vs-metal unexpected interpenetration & gem-vs-setting seat contact
    interpenetration_pairs: List[Dict] = []
    gems = assembly.gem_components()
    metals = assembly.metal_components()
    for g in gems:
        g_bounds = g.mesh.bounds
        touching_any = False
        for mt in metals:
            m_bounds = mt.mesh.bounds
            # AABB overlap check with small tolerance (0.3 mm)
            overlap = np.all(g_bounds[0] <= m_bounds[1] + 0.3) and np.all(m_bounds[0] <= g_bounds[1] + 0.3)
            if overlap:
                touching_any = True
        if not touching_any and len(metals) > 0:
            all_issues.append(ValidationIssue(
                code="UNSEATED_GEMSTONE", severity="ERROR", component_id=g.component_id,
                message=f"Gemstone '{g.name}' does not contact any metal setting component (floating stone).",
            ))

    # Check chain link clearance (if multiple links exist, verify adjacent links aren't fused by boolean)
    links = [c for c in metals if c.component_type == "link"]
    for i in range(len(links) - 1):
        a, b = links[i], links[i + 1]
        # Verify their bounding boxes interlock (positive overlap) while remaining distinct watertight shells
        ov = np.all(a.mesh.bounds[0] <= b.mesh.bounds[1]) and np.all(b.mesh.bounds[0] <= a.mesh.bounds[1])
        if ov and a.manifold is not None and b.manifold is not None:
            inter = a.manifold ^ b.manifold
            inter_vol = float(inter.volume()) if not inter.is_empty() else 0.0
            if inter_vol > 0.05:
                interpenetration_pairs.append({
                    "component_a": a.component_id,
                    "component_b": b.component_id,
                    "intersection_volume_mm3": round(inter_vol, 4),
                    "note": "Adjacent articulated links intersect; increase pitch clearance.",
                })

    combined = assembly.combined_trimesh(include_gems=True)
    ext = combined.extents if len(combined.vertices) > 0 else np.zeros(3)

    metal_wts = [r["wall_thickness_mm"] for r in comp_reports if not r["is_gem"] and r["wall_thickness_mm"]["samples"] > 0]
    if metal_wts:
        agg_wt = {
            "min_mm": round(min(w["min_mm"] for w in metal_wts), 3),
            "p5_mm": round(min(w["p5_mm"] for w in metal_wts), 3),
            "median_mm": round(float(np.median([w["median_mm"] for w in metal_wts])), 3),
            "max_mm": round(max(w["max_mm"] for w in metal_wts), 3),
            "samples": sum(w["samples"] for w in metal_wts),
        }
    else:
        agg_wt = {"min_mm": 0.0, "p5_mm": 0.0, "median_mm": 0.0, "max_mm": 0.0, "samples": 0}

    total_open = sum(r["open_boundary_edges"] for r in comp_reports)
    total_non_manifold = sum(r["non_manifold_edges"] for r in comp_reports)
    total_degen = sum(r["degenerate_triangles"] for r in comp_reports)
    total_dup_f = sum(r["duplicate_faces"] for r in comp_reports)
    total_dup_v = sum(r["duplicate_vertices"] for r in comp_reports)
    inv_cnt = sum(1 for r in comp_reports if r["inverted_normals"])
    all_wt = all(r["is_watertight"] for r in comp_reports) and len(comp_reports) > 0
    all_man = all(r["is_manifold"] for r in comp_reports) and len(comp_reports) > 0

    has_blocking = any(i.severity in ("CRITICAL", "ERROR") for i in all_issues)
    passed = all_wt and all_man and (not has_blocking)

    return GeometryValidationReport(
        passed=passed,
        is_watertight=all_wt,
        is_manifold=all_man,
        open_boundary_edges=total_open,
        non_manifold_edges=total_non_manifold,
        degenerate_triangles=total_degen,
        duplicate_faces=total_dup_f,
        duplicate_vertices=total_dup_v,
        inverted_normals_count=inv_cnt,
        connected_components=sum(r["connected_components"] for r in comp_reports),
        floating_fragments=sum(r["floating_fragments"] for r in comp_reports),
        interpenetration_pairs=interpenetration_pairs,
        bounding_box_mm={
            "x": round(float(ext[0]), 3),
            "y": round(float(ext[1]), 3),
            "z": round(float(ext[2]), 3),
        },
        total_vertices=sum(r["vertices"] for r in comp_reports),
        total_triangles=sum(r["triangles"] for r in comp_reports),
        total_volume_mm3=round(sum(r["volume_mm3"] for r in comp_reports), 4),
        total_surface_area_mm2=round(sum(r["surface_area_mm2"] for r in comp_reports), 4),
        wall_thickness_mm=agg_wt,
        component_reports=comp_reports,
        issues=all_issues,
    )
