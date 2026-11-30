"""Independent Critic & Automatic Inspection-Repair Loop (Section 15).

Workflow executed genuinely on every run:
1. Validate actual generated geometry independently.
2. Render multi-view inspection views (Front, Side, Isometric, Close-Up).
3. Compare silhouettes & bounding dimensions against reference photo mask or ground-truth targets when provided.
4. Classify defects by severity.
5. Invoke safe automatic repair where defects are repairable.
6. Re-validate and re-render after repair.
7. Repeat until quality gates pass or unresolved defects are documented honestly.
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np

from ..cad.generators import Assembly
from ..cad.repair import repair_assembly
from ..rendering.software_renderer import render_assembly_view, render_inspection_sheet
from ..schemas import CriticIteration, GeometryValidationReport
from .inspector import validate_assembly


def compute_silhouette_iou(mask_a: np.ndarray, mask_b: np.ndarray) -> float:
    """Compute bounding-aligned Intersection-over-Union (IoU) between two binary silhouettes."""
    def crop_normalize(m: np.ndarray, out_sz: int = 128) -> np.ndarray:
        ys, xs = np.nonzero(m)
        if len(xs) == 0:
            return np.zeros((out_sz, out_sz), dtype=bool)
        sub = m[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1]
        # Nearest-neighbor resize into square preserving aspect
        h, w = sub.shape
        scale = (out_sz - 8) / max(h, w)
        nh, nw = max(1, int(round(h * scale))), max(1, int(round(w * scale)))
        yi = np.linspace(0, h - 1, nh).astype(np.int32)
        xi = np.linspace(0, w - 1, nw).astype(np.int32)
        resized = sub[np.ix_(yi, xi)]
        canvas = np.zeros((out_sz, out_sz), dtype=bool)
        oy = (out_sz - nh) // 2
        ox = (out_sz - nw) // 2
        canvas[oy : oy + nh, ox : ox + nw] = resized
        return canvas

    na = crop_normalize(mask_a)
    nb = crop_normalize(mask_b)
    inter = float(np.sum(na & nb))
    union = float(np.sum(na | nb))
    return round(inter / union, 4) if union > 0 else 0.0


def run_inspection_repair_loop(
    assembly: Assembly,
    output_dir: Optional[str | Path] = None,
    reference_masks: Optional[Dict[str, np.ndarray]] = None,
    ground_truth_bbox_mm: Optional[Dict[str, float]] = None,
    max_iterations: int = 3,
    render_sheets: bool = True,
) -> Tuple[Assembly, GeometryValidationReport, List[CriticIteration]]:
    """Run the independent Critic & safe repair loop on an Assembly."""
    current = assembly
    history: List[CriticIteration] = []
    out_p = Path(output_dir) if output_dir else None

    for it in range(1, max_iterations + 1):
        val = validate_assembly(current)
        render_paths: List[str] = []
        visual_metrics: Dict = {}

        if render_sheets and out_p is not None:
            sheet_file = out_p / f"{current.spec.spec_id}_iter{it}_inspection.png"
            ren = render_inspection_sheet(current, sheet_file, tile_size=280)
            render_paths.append(str(sheet_file))
            visual_metrics["silhouette_fill_ratios"] = ren["silhouette_fill_ratios"]
            if reference_masks:
                ious = {}
                for vkey, ref_m in reference_masks.items():
                    if vkey in ren["masks"]:
                        ious[vkey] = compute_silhouette_iou(ren["masks"][vkey], ref_m)
                visual_metrics["reference_silhouette_iou"] = ious
                visual_metrics["comparison_basis"] = "OBJECTIVE_SILHOUETTE_MASK_IOU"
            else:
                visual_metrics["comparison_basis"] = "NO_PHOTO_GROUND_TRUTH_QUALITATIVE_ONLY"
        elif reference_masks:
            ious = {}
            for vkey, ref_m in reference_masks.items():
                _, pred_m = render_assembly_view(current, view=vkey, size=224)
                ious[vkey] = compute_silhouette_iou(pred_m, ref_m)
            visual_metrics["reference_silhouette_iou"] = ious
            visual_metrics["comparison_basis"] = "OBJECTIVE_SILHOUETTE_MASK_IOU"

        if ground_truth_bbox_mm:
            errs = {}
            for axis in ("x", "y", "z"):
                if axis in ground_truth_bbox_mm:
                    errs[axis] = round(abs(val.bounding_box_mm[axis] - ground_truth_bbox_mm[axis]), 4)
            visual_metrics["dimensional_error_mm"] = errs
            visual_metrics["max_dimensional_error_mm"] = max(errs.values()) if errs else 0.0

        sev_counts = {"CRITICAL": 0, "ERROR": 0, "WARNING": 0, "INFO": 0}
        defects = []
        for iss in val.issues:
            sev_counts[iss.severity] = sev_counts.get(iss.severity, 0) + 1
            defects.append(f"[{iss.severity}] {iss.component_id}: {iss.code} — {iss.message}")

        repairs = []
        needs_repair = (not val.passed) or val.degenerate_triangles > 0 or val.floating_fragments > 0 or val.open_boundary_edges > 0 or val.non_manifold_edges > 0
        if needs_repair and it < max_iterations:
            current, repairs = repair_assembly(current)

        history.append(
            CriticIteration(
                iteration=it,
                geometry_passed=val.passed,
                visual_metrics=visual_metrics,
                defects_found=defects,
                severity_summary=sev_counts,
                repairs_applied=repairs,
                render_paths=render_paths,
            )
        )

        # Stop early if geometry passed cleanly with no repairs needed or no further repairs possible
        if val.passed and not repairs:
            break
        if needs_repair and not repairs:
            break

    final_val = validate_assembly(current)
    return current, final_val, history
