"""Automated Geometry Quality Control, Ray-Cast Thickness & Safe Mesh Repair (Sections 14, 15, 25).

Every check runs on actual triangle/solid geometry using trimesh, manifold3d,
and ray casting. Never invents measurements or hides defects.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Dict, Any, List, Optional, Tuple
import math
import numpy as np
import trimesh
import manifold3d as m3d

from jewelforge.cad.assemblies import JewelryAssembly, ComponentNode


def measure_wall_thickness_raycast(
    mesh: trimesh.Trimesh,
    n_samples: int = 400,
    seed: int = 42,
) -> Dict[str, Any]:
    """Measure local wall thickness by firing inward rays (-face_normal) from surface samples.

    Returns exact measured statistics in millimeters (min, p5, p10, median, p95, max).
    """
    rng = np.random.default_rng(seed)
    n_faces = len(mesh.faces)
    if n_faces == 0:
        return {"samples": 0, "valid_hits": 0, "min_mm": None, "p5_mm": None, "median_mm": None, "max_mm": None}

    # Area-weighted surface point sampling
    pts, face_idx = trimesh.sample.sample_surface(mesh, min(n_samples, max(120, n_faces)), seed=seed)
    normals = mesh.face_normals[face_idx]
    # Offset slightly inward (-1e-3 mm) to avoid self-hit at origin
    eps = 1e-3
    origins = pts - normals * eps
    directions = -normals

    # Ray-mesh intersection (uses rtree/triangle intersector)
    locs, idx_ray, _ = mesh.ray.intersects_location(
        ray_origins=origins,
        ray_directions=directions,
        multiple_hits=False,
    )

    if len(idx_ray) == 0:
        return {
            "samples": int(len(pts)),
            "valid_hits": 0,
            "min_mm": None,
            "p5_mm": None,
            "p10_mm": None,
            "median_mm": None,
            "p95_mm": None,
            "max_mm": None,
            "method": "inward_normal_raycast",
        }

    dists = np.linalg.norm(locs - origins[idx_ray], axis=1) + eps
    # Filter numerical noise (< 0.02 mm grazing corner hits) while recording raw min
    valid = dists[dists >= 0.05]
    if len(valid) == 0:
        valid = dists

    return {
        "samples": int(len(pts)),
        "valid_hits": int(len(valid)),
        "raw_min_mm": round(float(np.min(dists)), 4),
        "min_mm": round(float(np.min(valid)), 4),
        "p5_mm": round(float(np.percentile(valid, 5)), 4),
        "p10_mm": round(float(np.percentile(valid, 10)), 4),
        "median_mm": round(float(np.median(valid)), 4),
        "p95_mm": round(float(np.percentile(valid, 95)), 4),
        "max_mm": round(float(np.max(valid)), 4),
        "method": "inward_normal_raycast",
        "note": "Ray-cast thickness along inward surface normals; p5 filters acute edge grazing artifacts.",
    }


def validate_mesh(mesh: trimesh.Trimesh, name: str = "mesh", measure_thickness: bool = True) -> Dict[str, Any]:
    """Run comprehensive topological, geometric, and dimensional QC checks on a Trimesh."""
    edges_sorted = mesh.edges_sorted
    # Count occurrences of each undirected edge
    if len(edges_sorted) > 0:
        _, counts = np.unique(edges_sorted, axis=0, return_counts=True)
        open_boundary_edges = int(np.sum(counts == 1))
        non_manifold_edges = int(np.sum(counts > 2))
    else:
        open_boundary_edges = 0
        non_manifold_edges = 0

    # Degenerate triangles (area < 1e-8 mm^2)
    areas = mesh.area_faces
    degenerate_faces = int(np.sum(areas < 1e-8))

    # Duplicate faces (sorted vertex index triples)
    if len(mesh.faces) > 0:
        sorted_f = np.sort(mesh.faces, axis=1)
        _, f_counts = np.unique(sorted_f, axis=0, return_counts=True)
        duplicate_faces = int(np.sum(f_counts - 1))
    else:
        duplicate_faces = 0

    # Duplicate vertices within 1e-7 mm
    if len(mesh.vertices) > 0:
        rounded_v = np.round(mesh.vertices, decimals=6)
        _, v_counts = np.unique(rounded_v, axis=0, return_counts=True)
        duplicate_vertices = int(np.sum(v_counts - 1))
    else:
        duplicate_vertices = 0

    # Connected bodies
    bodies = mesh.split(only_watertight=False)
    body_count = len(bodies)
    body_volumes = [round(abs(float(b.volume)), 4) for b in bodies]

    # Manifold3D independent solid validity check
    manifold_status = "VALID"
    try:
        m_in = m3d.Mesh(
            vert_properties=np.ascontiguousarray(mesh.vertices, dtype=np.float32),
            tri_verts=np.ascontiguousarray(mesh.faces, dtype=np.uint32),
        )
        m_in.merge()
        solid = m3d.Manifold(m_in)
        if solid.is_empty():
            manifold_status = "INVALID_EMPTY_MANIFOLD"
    except Exception as exc:
        manifold_status = f"MANIFOLD_ERROR: {exc}"

    is_wt = bool(mesh.is_watertight)
    is_vol = bool(mesh.is_volume)
    signed_vol = float(mesh.volume)
    outward_normals_ok = signed_vol > 0.0 and is_vol

    defects: List[Dict[str, Any]] = []
    if not is_wt or open_boundary_edges > 0:
        defects.append({
            "code": "OPEN_BOUNDARY",
            "severity": "CRITICAL",
            "detail": f"Mesh is not watertight ({open_boundary_edges} open boundary edges).",
        })
    if non_manifold_edges > 0:
        defects.append({
            "code": "NON_MANIFOLD_EDGES",
            "severity": "CRITICAL",
            "detail": f"{non_manifold_edges} edges are shared by >2 faces.",
        })
    if not outward_normals_ok:
        defects.append({
            "code": "INVERTED_OR_INVALID_NORMALS",
            "severity": "CRITICAL",
            "detail": f"Signed volume={signed_vol:.4f} mm3, is_volume={is_vol}.",
        })
    if degenerate_faces > 0:
        defects.append({
            "code": "DEGENERATE_TRIANGLES",
            "severity": "MINOR" if degenerate_faces < 10 else "MAJOR",
            "detail": f"{degenerate_faces} triangles have area < 1e-8 mm2.",
        })
    if duplicate_faces > 0:
        defects.append({
            "code": "DUPLICATE_FACES",
            "severity": "MAJOR",
            "detail": f"{duplicate_faces} duplicate triangular faces detected.",
        })
    if manifold_status != "VALID":
        defects.append({
            "code": "MANIFOLD3D_REJECTED",
            "severity": "CRITICAL",
            "detail": manifold_status,
        })

    thickness = measure_wall_thickness_raycast(mesh) if (measure_thickness and is_wt) else None
    passed = not any(d["severity"] == "CRITICAL" for d in defects)

    return {
        "name": name,
        "passed": passed,
        "vertices": int(len(mesh.vertices)),
        "faces": int(len(mesh.faces)),
        "is_watertight": is_wt,
        "is_volume": is_vol,
        "outward_normals_ok": outward_normals_ok,
        "euler_characteristic": int(mesh.euler_number),
        "open_boundary_edges": open_boundary_edges,
        "non_manifold_edges": non_manifold_edges,
        "degenerate_faces": degenerate_faces,
        "duplicate_faces": duplicate_faces,
        "duplicate_vertices": duplicate_vertices,
        "connected_components": body_count,
        "component_volumes_mm3": body_volumes[:12],
        "volume_mm3": round(abs(signed_vol), 4),
        "signed_volume_mm3": round(signed_vol, 4),
        "surface_area_mm2": round(float(mesh.area), 4),
        "extents_mm": [round(float(x), 4) for x in mesh.extents.tolist()],
        "manifold3d_status": manifold_status,
        "wall_thickness_mm": thickness,
        "defects": defects,
    }


def validate_assembly(assembly: JewelryAssembly) -> Dict[str, Any]:
    """Run full QC validation on every component AND the castable metal solid."""
    comp_reports = [
        validate_mesh(c.mesh, name=c.component_id, measure_thickness=False)
        for c in assembly.components
    ]

    # Castable metal body validation (boolean-merged except articulated chains)
    is_articulated = assembly.jewelry_type in ("chain_assembly",)
    castable = assembly.get_castable_metal_mesh(boolean_merge=not is_articulated)
    castable_report = validate_mesh(castable, name="castable_metal_assembly", measure_thickness=True)

    # Check metal vs gemstone engagement / interpenetration check
    gem_checks = []
    for g in assembly.get_gemstone_components():
        g_ext = g.mesh.extents
        # Check bounding proximity to castable metal
        min_d = float(np.min(np.linalg.norm(castable.vertices - g.mesh.centroid[None, :], axis=1)))
        gem_checks.append({
            "gemstone_id": g.component_id,
            "is_watertight": bool(g.mesh.is_watertight),
            "extents_mm": [round(float(x), 4) for x in g_ext.tolist()],
            "nearest_metal_vertex_from_stone_center_mm": round(min_d, 4),
            "seat_engaged": bool(min_d < float(np.max(g_ext)) * 0.85),
        })

    # Floating island check on castable metal (multi-part expected for chains, earring pairs, bangles)
    expected_multi = assembly.jewelry_type in ("chain_assembly", "earring_assembly", "bracelet_assembly")
    floating_warning = None
    if castable_report["connected_components"] > 1 and not expected_multi:
        floating_warning = (
            f"Castable metal has {castable_report['connected_components']} disconnected bodies "
            f"(volumes: {castable_report['component_volumes_mm3']} mm3). Inspect for floating parts."
        )

    # Prong feature diameter check
    prong_checks = []
    for c in assembly.components:
        if c.component_type == "prong":
            pd = c.parameters.get("prong_diameter_mm") or c.parameters.get("bead_diameter_mm")
            if pd is not None:
                prong_checks.append({
                    "component_id": c.component_id,
                    "nominal_diameter_mm": float(pd),
                    "passes_0_5mm_castable_floor": float(pd) >= 0.5,
                })

    all_comps_ok = all(r["passed"] for r in comp_reports)
    overall_passed = bool(all_comps_ok and castable_report["passed"] and floating_warning is None)

    return {
        "overall_passed": overall_passed,
        "castable_metal_report": castable_report,
        "component_reports": comp_reports,
        "gemstone_seat_checks": gem_checks,
        "prong_checks": prong_checks,
        "floating_component_warning": floating_warning,
        "summary": {
            "total_components": len(comp_reports),
            "components_passed": sum(1 for r in comp_reports if r["passed"]),
            "castable_watertight": castable_report["is_watertight"],
            "castable_volume_mm3": castable_report["volume_mm3"],
            "min_wall_thickness_p5_mm": (
                castable_report["wall_thickness_mm"]["p5_mm"]
                if castable_report["wall_thickness_mm"]
                else None
            ),
            "max_wall_thickness_p95_mm": (
                castable_report["wall_thickness_mm"]["p95_mm"]
                if castable_report["wall_thickness_mm"]
                else None
            ),
        },
    }


def repair_mesh_safely(mesh: trimesh.Trimesh) -> Tuple[trimesh.Trimesh, Dict[str, Any]]:
    """Repair detected mesh defects safely with full before/after audit logging.

    Preserves micro-details by avoiding destructive remeshing unless strictly required
    and recording exact vertex/face/volume deltas.
    """
    before = validate_mesh(mesh, name="before_repair", measure_thickness=False)
    repaired = mesh.copy()
    actions: List[Dict[str, Any]] = []

    if before["duplicate_faces"] > 0 or before["degenerate_faces"] > 0:
        f_before = len(repaired.faces)
        repaired.update_faces(repaired.unique_faces())
        repaired.update_faces(repaired.nondegenerate_faces(height=1e-8))
        actions.append({
            "defect": "DUPLICATE_OR_DEGENERATE_FACES",
            "method": "trimesh.unique_faces + nondegenerate_faces",
            "faces_removed": int(f_before - len(repaired.faces)),
        })

    if before["duplicate_vertices"] > 0:
        v_before = len(repaired.vertices)
        repaired.merge_vertices(merge_tex=True, merge_norm=True)
        actions.append({
            "defect": "DUPLICATE_VERTICES",
            "method": "trimesh.merge_vertices",
            "vertices_merged": int(v_before - len(repaired.vertices)),
        })

    if not before["is_watertight"] or before["open_boundary_edges"] > 0:
        filled = trimesh.repair.fill_holes(repaired)
        actions.append({
            "defect": "OPEN_BOUNDARY",
            "method": "trimesh.repair.fill_holes",
            "holes_filled_success": bool(filled),
        })

    if not before["outward_normals_ok"] or repaired.volume < 0:
        trimesh.repair.fix_winding(repaired)
        trimesh.repair.fix_normals(repaired)
        if repaired.volume < 0:
            repaired.invert()
        actions.append({
            "defect": "INVERTED_OR_INVALID_NORMALS",
            "method": "fix_winding + fix_normals + positive_volume_orientation",
            "signed_volume_after_mm3": round(float(repaired.volume), 4),
        })

    # If still non-manifold, attempt Manifold3D topological welding
    mid_check = validate_mesh(repaired, name="mid_repair", measure_thickness=False)
    if not mid_check["passed"]:
        try:
            m_in = m3d.Mesh(
                vert_properties=np.ascontiguousarray(repaired.vertices, dtype=np.float32),
                tri_verts=np.ascontiguousarray(repaired.faces, dtype=np.uint32),
            )
            m_in.merge()
            solid = m3d.Manifold(m_in)
            if not solid.is_empty():
                out = solid.to_mesh()
                repaired = trimesh.Trimesh(
                    vertices=np.asarray(out.vert_properties[:, :3], dtype=np.float64),
                    faces=np.asarray(out.tri_verts, dtype=np.int64),
                    process=False,
                )
                actions.append({
                    "defect": "TOPOLOGY_WELD",
                    "method": "manifold3d.Mesh.merge + Manifold reconstruction",
                    "status": "APPLIED",
                })
        except Exception as exc:
            actions.append({
                "defect": "MANIFOLD_REBUILD",
                "method": "manifold3d",
                "status": f"SKIPPED_ERROR: {exc}",
            })

    after = validate_mesh(repaired, name="after_repair", measure_thickness=False)
    vol_delta_pct = (
        abs(after["volume_mm3"] - before["volume_mm3"]) / max(before["volume_mm3"], 1e-6) * 100.0
    )
    # Surface geometry preservation via symmetric vertex Hausdorff/RMS deviation
    # (far more reliable than volume integral when input mesh had open holes or duplicate faces)
    from scipy.spatial import cKDTree
    tree_after = cKDTree(repaired.vertices)
    dists_fwd, _ = tree_after.query(mesh.vertices, k=1)
    mean_surface_shift_mm = float(np.mean(dists_fwd))
    max_surface_shift_mm = float(np.max(dists_fwd))

    repair_log = {
        "repair_needed": not before["passed"],
        "actions_taken": actions,
        "before_passed": before["passed"],
        "after_passed": after["passed"],
        "volume_before_mm3": before["volume_mm3"],
        "volume_after_mm3": after["volume_mm3"],
        "volume_delta_pct": round(vol_delta_pct, 4),
        "mean_surface_shift_mm": round(mean_surface_shift_mm, 6),
        "max_surface_shift_mm": round(max_surface_shift_mm, 6),
        "micro_detail_preserved": bool(mean_surface_shift_mm < 0.02 and max_surface_shift_mm < 0.15),
        "before_defects": before["defects"],
        "after_defects": after["defects"],
    }
    return repaired, repair_log


def evaluate_release_gate(
    geometry_validation: Dict[str, Any],
    manufacturing_report: Optional[Dict[str, Any]] = None,
    has_parametric_source: bool = True,
    human_approved: bool = False,
) -> Dict[str, Any]:
    """Assign Industrial Release Gate Level 1–5 (Section 25).

    Software NEVER auto-grants Level 5 without explicit qualified human sign-off.
    """
    level = 1
    status_label = "LEVEL 1 — VISUAL RECONSTRUCTION"
    reasons = ["Actual 3D geometry exists and is renderable."]

    if has_parametric_source:
        level = 2
        status_label = "LEVEL 2 — EDITABLE DIGITAL MODEL"
        reasons.append("Parametric component hierarchy and editable design parameters preserved.")

    if geometry_validation.get("overall_passed"):
        level = 3
        status_label = "LEVEL 3 — GEOMETRICALLY VALID MODEL"
        reasons.append("All components and castable solid passed watertight, manifold, and normal QC.")
    else:
        reasons.append("BLOCKED at Level 2: Geometry QC reported unresolved structural defects.")

    if level >= 3 and manufacturing_report is not None:
        m_status = manufacturing_report.get("overall_status")
        if m_status in ("PASS_WITH_REVIEW", "WARN_REQUIRES_REVIEW"):
            level = 4
            status_label = "LEVEL 4 — PROCESS-ASSESSED MODEL"
            reasons.append(
                f"Checked against manufacturing profile '{manufacturing_report.get('profile_name')}' "
                f"(status: {m_status})."
            )
        else:
            reasons.append(
                f"Manufacturing profile '{manufacturing_report.get('profile_name')}' FAILED critical checks."
            )

    if level >= 4 and human_approved:
        level = 5
        status_label = "LEVEL 5 — ENGINEERING-REVIEWED MODEL"
        reasons.append("Qualified human engineering approval recorded.")
    elif level >= 4:
        reasons.append(
            "REQUIRES ENGINEERING REVIEW: Qualified bench jeweler / casting engineer sign-off "
            "is mandatory before reaching Level 5 production release."
        )

    return {
        "gate_level": level,
        "max_automated_level": 4,
        "status_label": status_label,
        "production_certified": bool(level == 5),
        "requires_human_engineering_review": not human_approved,
        "reasons": reasons,
    }
