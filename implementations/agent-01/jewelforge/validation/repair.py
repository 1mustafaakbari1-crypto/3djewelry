"""Safe, Audit-Logged Mesh Defect Repair Engine.

Never silently erases intentional micro-details (prongs, milgrain, filigree).
Every repair records defect, original status, method, changes made, and
post-repair independent validation status.
"""

from __future__ import annotations

from typing import List, Tuple

import numpy as np
import trimesh

from ..models import RepairRecord, ValidationReport
from .inspector import inspect_mesh


def repair_mesh_safely(
    mesh: trimesh.Trimesh,
    expected_body_count: int = 1,
    min_wall_threshold_mm: float = 0.50,
    max_volume_loss_pct: float = 1.5,
) -> Tuple[trimesh.Trimesh, ValidationReport, ValidationReport, List[RepairRecord]]:
    """Inspect -> apply safe non-destructive repairs -> revalidate -> return audit log."""
    before = inspect_mesh(
        mesh,
        expected_body_count=expected_body_count,
        min_wall_threshold_mm=min_wall_threshold_mm,
        check_thickness=False,
    )
    repaired = mesh.copy()
    repairs: List[RepairRecord] = []

    if repaired.is_empty:
        after = inspect_mesh(repaired, expected_body_count=expected_body_count)
        return repaired, before, after, repairs

    orig_vol = float(repaired.volume) if repaired.is_watertight else None
    orig_faces = len(repaired.faces)

    # 1. Only prune degenerate/duplicate faces when mesh is NOT already a valid watertight manifold
    # (Deleting sliver triangles directly on a watertight mesh opens boundary holes!)
    if (not before.is_watertight or before.duplicate_faces > 0) and (before.degenerate_faces > 0 or before.duplicate_faces > 0):
        repaired.merge_vertices(merge_tex=False, merge_norm=False)
        if not before.is_watertight:
            areas = trimesh.triangles.area(repaired.triangles)
            valid_mask = areas >= 1e-10
            if not np.all(valid_mask):
                repaired.update_faces(valid_mask)
        repaired.update_faces(repaired.unique_faces())
        if len(repaired.faces) != orig_faces or before.duplicate_faces > 0:
            repairs.append(RepairRecord(
                defect_id="DEGENERATE_OR_DUPLICATE_FACES",
                location="mesh_faces",
                original_status=f"degen={before.degenerate_faces}, dup={before.duplicate_faces}",
                repair_method="merge_vertices + unique_faces",
                changes_made=f"faces {orig_faces} -> {len(repaired.faces)}",
                validation_after="pending_post_check",
                preserved_micro_details=True,
            ))

    # 2. Fix winding & inverted normals
    if not repaired.is_winding_consistent or (repaired.is_watertight and repaired.volume < 0):
        trimesh.repair.fix_winding(repaired)
        trimesh.repair.fix_normals(repaired)
        if repaired.is_watertight and repaired.volume < 0:
            repaired.invert()
        repairs.append(RepairRecord(
            defect_id="WINDING_OR_NORMALS",
            location="global_faces",
            original_status=f"winding={before.is_winding_consistent}, vol={before.signed_volume_mm3}",
            repair_method="fix_winding + fix_normals + orient_outward",
            changes_made="aligned triangle winding outward",
            validation_after=f"winding={repaired.is_winding_consistent}",
            preserved_micro_details=True,
        ))

    # 3. Fill minor open holes
    if not repaired.is_watertight:
        trimesh.repair.fill_holes(repaired)
        trimesh.repair.fix_normals(repaired)
        repairs.append(RepairRecord(
            defect_id="OPEN_BOUNDARIES",
            location="boundary_loops",
            original_status=f"open_edges={before.open_boundary_edges}",
            repair_method="trimesh.repair.fill_holes + fix_normals",
            changes_made=f"post_fill_watertight={repaired.is_watertight}",
            validation_after="watertight" if repaired.is_watertight else "still_open",
            preserved_micro_details=True,
        ))

    # 4. Remove only tiny stray dust fragments (< 0.05% of total volume) if unexpected floating bodies exist
    if repaired.body_count > expected_body_count and repaired.is_watertight:
        comps = repaired.split(only_watertight=False)
        vols = [abs(c.volume) if c.is_watertight else 0.0 for c in comps]
        total_v = sum(vols)
        kept = [c for c, v in zip(comps, vols) if total_v <= 0 or (v / total_v) >= 0.0005]
        if 0 < len(kept) < len(comps):
            removed = len(comps) - len(kept)
            candidate = trimesh.util.concatenate(kept)
            cand_vol = abs(candidate.volume) if candidate.is_watertight else 0.0
            vol_loss_pct = abs(total_v - cand_vol) / max(total_v, 1e-9) * 100.0
            if vol_loss_pct <= max_volume_loss_pct:
                repaired = candidate
                repairs.append(RepairRecord(
                    defect_id="FLOATING_STRAY_FRAGMENTS",
                    location="disconnected_shells",
                    original_status=f"bodies={len(comps)}",
                    repair_method="prune_micro_fragments(<0.05%_volume)",
                    changes_made=f"removed {removed} stray fragments (volume loss {vol_loss_pct:.4f}%)",
                    validation_after=f"bodies={repaired.body_count}",
                    preserved_micro_details=True,
                ))

    # Verify micro-detail preservation (volume change check)
    if orig_vol is not None and repaired.is_watertight and orig_vol > 0:
        delta_pct = abs(repaired.volume - orig_vol) / orig_vol * 100.0
        for r in repairs:
            r.preserved_micro_details = delta_pct <= max_volume_loss_pct

    after = inspect_mesh(
        repaired,
        expected_body_count=expected_body_count,
        min_wall_threshold_mm=min_wall_threshold_mm,
        check_thickness=True,
    )
    for r in repairs:
        r.validation_after = "PASS" if after.passed_geometry_gate else "FAIL"
    after.repairs = repairs
    return repaired, before, after, repairs
