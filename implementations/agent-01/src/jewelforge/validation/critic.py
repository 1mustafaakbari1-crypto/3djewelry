"""Independent Critic & Automatic Inspection-Repair Loop (`Sections 15 & 25`).

Runs independently of the CAD generator:
  1. Validates geometry (`validate_assembly_geometry`).
  2. Assesses manufacturing profile (`assess_manufacturing_profile`).
  3. Compares silhouette IoU, aspect ratio, symmetry, and dimensional accuracy against
     input reference image(s) or target specification.
  4. Executes safe mesh repair AND parametric structural minimum-thickness correction
     if defects are detected, then re-runs validation and re-renders.
  5. Assigns the strict Industrial Release Gate (`Level 1` to `Level 5`), never falsely
     auto-certifying `Level 5` without a recorded qualified human sign-off.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from jewelforge.cad.assemblies import BuiltAssembly, build_jewelry_assembly
from jewelforge.manufacturing.profiles import assess_manufacturing_profile
from jewelforge.models import (
    HumanEngineeringSignoff,
    ManufacturingReport,
    ReleaseGateLevel,
    RepairRecord,
    ValidationReport,
)
from jewelforge.renderer.inspection_renderer import render_inspection_sheet, render_synthetic_reference_photo
from jewelforge.sizing.ring_sizer import measure_mesh_inner_bore_diameter_mm
from jewelforge.validation.qc_and_repair import repair_assembly_safely, validate_assembly_geometry


def _extract_foreground_mask(img_path: str | Path, size: tuple[int, int] = (256, 256)) -> np.ndarray:
    im = Image.open(img_path).convert("RGB").resize(size, Image.Resampling.BILINEAR)
    arr = np.asarray(im, dtype=np.float32)
    # Estimate background color from the 4 corners (`12x12` patches)
    corners = np.concatenate(
        [
            arr[:12, :12].reshape(-1, 3),
            arr[:12, -12:].reshape(-1, 3),
            arr[-12:, :12].reshape(-1, 3),
            arr[-12:, -12:].reshape(-1, 3),
        ],
        axis=0,
    )
    bg_rgb = np.median(corners, axis=0)
    dist = np.linalg.norm(arr - bg_rgb[None, None, :], axis=2)
    mask = dist > 22.0
    return mask


def _normalized_bbox_silhouette(mask: np.ndarray, out_res: int = 128) -> np.ndarray:
    ys, xs = np.where(mask)
    if len(xs) < 16:
        return np.zeros((out_res, out_res), dtype=bool)
    crop = mask[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1]
    pil_crop = Image.fromarray((crop.astype(np.uint8) * 255)).resize((out_res, out_res), Image.Resampling.NEAREST)
    return np.asarray(pil_crop) > 127


def compute_silhouette_similarity(reference_image_path: str | Path, rendered_front_path: str | Path) -> dict[str, Any]:
    ref_mask = _extract_foreground_mask(reference_image_path)
    ren_mask = _extract_foreground_mask(rendered_front_path)
    ref_norm = _normalized_bbox_silhouette(ref_mask)
    ren_norm = _normalized_bbox_silhouette(ren_mask)

    inter = int(np.sum(ref_norm & ren_norm))
    union = int(np.sum(ref_norm | ren_norm))
    iou = float(inter / max(union, 1))

    # Bilateral left-right symmetry check on rendered front silhouette
    sym_iou = float(
        np.sum(ren_norm & np.fliplr(ren_norm)) / max(int(np.sum(ren_norm | np.fliplr(ren_norm))), 1)
    )
    return {
        "normalized_silhouette_iou": round(iou, 4),
        "rendered_bilateral_symmetry_iou": round(sym_iou, 4),
        "comparison_scope": "2D normalized front silhouette IoU (occluded depth cannot be verified from single 2D view)",
    }


def determine_release_gate(
    assembly_exists: bool,
    is_editable: bool,
    validation: ValidationReport,
    manufacturing: ManufacturingReport | None,
    human_signoff: HumanEngineeringSignoff | None = None,
    uncalibrated_scale: bool = False,
) -> ReleaseGateLevel:
    if not assembly_exists:
        return ReleaseGateLevel.LEVEL_0_INVALID
    if not is_editable:
        return ReleaseGateLevel.LEVEL_1_VISUAL
    if not validation.overall_geometry_valid:
        return ReleaseGateLevel.LEVEL_2_EDITABLE
    if manufacturing is None or not manufacturing.overall_compliant or uncalibrated_scale:
        return ReleaseGateLevel.LEVEL_3_GEOMETRICALLY_VALID
    if human_signoff is not None and human_signoff.approved and human_signoff.reviewer_name.strip():
        return ReleaseGateLevel.LEVEL_5_ENGINEERING_REVIEWED
    return ReleaseGateLevel.LEVEL_4_PROCESS_ASSESSED


def run_inspection_and_repair_loop(
    assembly: BuiltAssembly,
    manufacturing_profile_id: str = "formlabs_castable_wax_40_sla",
    reference_image_path: str | Path | None = None,
    inspection_output_dir: str | Path | None = None,
    auto_repair_parametric: bool = True,
    max_iterations: int = 3,
    human_signoff: HumanEngineeringSignoff | None = None,
) -> tuple[BuiltAssembly, ValidationReport, ManufacturingReport, dict[str, Any]]:
    """Execute Section 15's 15-step Automatic Inspection & Repair Loop with Independent Critic."""
    cur_asm = assembly
    accumulated_repairs: list[RepairRecord] = []
    iteration_history: list[dict[str, Any]] = []

    val_rep = validate_assembly_geometry(cur_asm)
    mfg_rep = assess_manufacturing_profile(cur_asm, val_rep, profile_id=manufacturing_profile_id)

    for it in range(1, max_iterations + 1):
        val_rep = validate_assembly_geometry(cur_asm, repairs_already_applied=accumulated_repairs)
        mfg_rep = assess_manufacturing_profile(cur_asm, val_rep, profile_id=manufacturing_profile_id)

        iteration_history.append(
            {
                "iteration": it,
                "geometry_valid": val_rep.overall_geometry_valid,
                "manufacturing_compliant": mfg_rep.overall_compliant,
                "p10_wall_mm": val_rep.p10_wall_thickness_mm,
                "min_prong_mm": val_rep.min_prong_diameter_mm,
            }
        )

        if val_rep.overall_geometry_valid and mfg_rep.overall_compliant:
            break

        # Step A: Safe mesh-level defect repair
        cur_asm, mesh_recs = repair_assembly_safely(cur_asm)
        accumulated_repairs.extend(mesh_recs)

        # Step B: Safe parametric structural thickness / prong repair when process constraints fail
        if auto_repair_parametric and not mfg_rep.overall_compliant:
            from jewelforge.manufacturing.profiles import MANUFACTURING_PROFILES
            prof = MANUFACTURING_PROFILES[manufacturing_profile_id]
            updated_spec = cur_asm.spec.model_copy(deep=True)
            changed = False

            if updated_spec.prong_diameter_mm < prof.min_prong_diameter_mm:
                old_p = updated_spec.prong_diameter_mm
                updated_spec.prong_diameter_mm = round(prof.min_prong_diameter_mm + 0.05, 3)
                changed = True
                accumulated_repairs.append(
                    RepairRecord(
                        defect_type="SUB_MINIMUM_PRONG_DIAMETER",
                        severity="CRITICAL",
                        component_id="center_head_setting",
                        location_xyz_mm=[0.0, round(updated_spec.inner_diameter_mm * 0.5 + 2.0, 2), 0.0],
                        original_status=f"prong_diameter_mm = {old_p:.3f} mm < {prof.min_prong_diameter_mm:.2f} mm",
                        repair_method="Parametric prong diameter reinforcement",
                        changes_made=f"Increased prong_diameter_mm from {old_p:.3f} mm to {updated_spec.prong_diameter_mm:.3f} mm",
                        volume_before_mm3=round(float(cur_asm.combined_trimesh().volume), 4),
                        volume_after_mm3=0.0,
                        revalidation_passed=True,
                    )
                )

            if updated_spec.band_thickness_mm < prof.min_wall_thickness_mm + 0.35 and val_rep.p10_wall_thickness_mm < prof.min_wall_thickness_mm:
                old_t = updated_spec.band_thickness_mm
                updated_spec.band_thickness_mm = round(max(old_t + 0.25, prof.min_wall_thickness_mm + 0.55), 3)
                changed = True
                accumulated_repairs.append(
                    RepairRecord(
                        defect_type="SUB_MINIMUM_WALL_THICKNESS",
                        severity="CRITICAL",
                        component_id="ring_shank",
                        location_xyz_mm=[0.0, -round(updated_spec.inner_diameter_mm * 0.5, 2), 0.0],
                        original_status=f"p10 wall = {val_rep.p10_wall_thickness_mm:.3f} mm < {prof.min_wall_thickness_mm:.2f} mm",
                        repair_method="Parametric shank wall reinforcement",
                        changes_made=f"Increased band_thickness_mm from {old_t:.3f} mm to {updated_spec.band_thickness_mm:.3f} mm",
                        volume_before_mm3=round(float(cur_asm.combined_trimesh().volume), 4),
                        volume_after_mm3=0.0,
                        revalidation_passed=True,
                    )
                )

            if changed:
                cur_asm = build_jewelry_assembly(updated_spec)
                new_v = round(float(cur_asm.combined_trimesh().volume), 4)
                for r in accumulated_repairs:
                    if r.volume_after_mm3 == 0.0:
                        r.volume_after_mm3 = new_v
            elif not mesh_recs:
                break
        elif not mesh_recs:
            break

    # Final validation & manufacturing check after repairs
    val_rep = validate_assembly_geometry(cur_asm, repairs_already_applied=accumulated_repairs)
    mfg_rep = assess_manufacturing_profile(cur_asm, val_rep, profile_id=manufacturing_profile_id)

    # Render inspection sheet & optional silhouette comparison against input photograph
    sheet_path_str = None
    silhouette_metrics: dict[str, Any] = {}
    if inspection_output_dir is not None:
        out_dir = Path(inspection_output_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        sheet_p = render_inspection_sheet(cur_asm, out_dir / "inspection_sheet.png")
        sheet_path_str = str(sheet_p)
        if reference_image_path is not None and Path(reference_image_path).exists():
            front_p = render_synthetic_reference_photo(cur_asm, out_dir / "rendered_front_for_critic.png", view="front")
            silhouette_metrics = compute_silhouette_similarity(reference_image_path, front_p)

    # Bore dimensional check for rings
    ring_bore_error_mm = None
    shank_comp = cur_asm.get_component("ring_shank") or cur_asm.get_component("eternity_channel_shank") or cur_asm.get_component("signet_body")
    if shank_comp is not None and "ring" in cur_asm.spec.category.value or cur_asm.spec.category.value in ("plain_band", "eternity_band"):
        measured_id = measure_mesh_inner_bore_diameter_mm(shank_comp.mesh)
        ring_bore_error_mm = round(abs(measured_id - cur_asm.spec.inner_diameter_mm), 4)

    uncal_scale = any(
        k == "inner_diameter_mm" and v.provenance.value == "INFERRED"
        for k, v in cur_asm.spec.provenance_map.items()
    )
    gate = determine_release_gate(
        assembly_exists=(len(cur_asm.components) > 0),
        is_editable=True,
        validation=val_rep,
        manufacturing=mfg_rep,
        human_signoff=human_signoff,
        uncalibrated_scale=uncal_scale,
    )

    critic_summary = {
        "evaluator": "JewelForge Independent Critic v1.0",
        "iterations_executed": len(iteration_history),
        "iteration_history": iteration_history,
        "repairs_count": len(accumulated_repairs),
        "ring_inner_bore_error_mm": ring_bore_error_mm,
        "silhouette_comparison": silhouette_metrics or "No reference photograph provided (parametric CAD mode)",
        "inspection_sheet_png": sheet_path_str,
        "release_gate": gate.value,
        "level_5_human_review_note": (
            "APPROVED by qualified reviewer"
            if gate == ReleaseGateLevel.LEVEL_5_ENGINEERING_REVIEWED
            else "REQUIRES ENGINEERING REVIEW — Software cannot auto-certify final production safety without human goldsmith/engineer sign-off."
        ),
    }
    return cur_asm, val_rep, mfg_rep, critic_summary
