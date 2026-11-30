"""Tests for photographic CV reconstruction, epistemic tagging, and independent Critic loop."""

from __future__ import annotations

import io
from pathlib import Path

from jewelforge.cad import create_default_spec, generate_jewelry_assembly
from jewelforge.reconstruction import reconstruct_spec_from_images
from jewelforge.rendering import render_assembly_view
from jewelforge.schemas import EpistemicTag, JewelryArchetype
from jewelforge.validation import run_inspection_repair_loop


def _img_to_png_bytes(img) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_multiview_photographic_reconstruction_and_critic_loop(tmp_path: Path):
    # Generate ground-truth solitaire ring and capture real Front, Side, Top studio views
    gt_spec = create_default_spec(JewelryArchetype.SOLITAIRE_RING)
    gt_asm = generate_jewelry_assembly(gt_spec)

    front_img, front_mask = render_assembly_view(gt_asm, view="front", size=320)
    side_img, side_mask = render_assembly_view(gt_asm, view="side", size=320)
    top_img, top_mask = render_assembly_view(gt_asm, view="top", size=320)

    recon_spec, report = reconstruct_spec_from_images(
        images=[
            (_img_to_png_bytes(front_img), "front"),
            (_img_to_png_bytes(side_img), "side"),
            (_img_to_png_bytes(top_img), "top"),
        ],
        known_ring_size_standard="US",
        known_ring_size_value="7",
    )

    assert report["mode"] == "MULTI_VIEW_PARAMETRIC_FUSION"
    assert report["views_analyzed"] == 3
    assert report["scale_calibrated"] is True
    assert recon_spec.archetype == JewelryArchetype.SOLITAIRE_RING
    assert recon_spec.primary_metal_id == "au_18k_yellow"
    # Verify honest epistemic provenance tags exist
    assert recon_spec.epistemic_summary["inner_diameter_mm"] == EpistemicTag.USER_SUPPLIED
    assert recon_spec.epistemic_summary["primary_metal_id"] == EpistemicTag.INFERRED
    assert recon_spec.epistemic_summary["inner_hallmark_or_hidden_gallery"] == EpistemicTag.UNKNOWN

    # Rebuild 3D geometry from reconstructed spec & run independent Critic against reference masks
    recon_asm = generate_jewelry_assembly(recon_spec)
    final_asm, final_val, history = run_inspection_repair_loop(
        recon_asm,
        output_dir=tmp_path,
        reference_masks={"front": front_mask, "side": side_mask},
        max_iterations=2,
        render_sheets=True,
    )
    assert final_val.passed is True
    assert len(history) >= 1
    assert history[0].visual_metrics["comparison_basis"] == "OBJECTIVE_SILHOUETTE_MASK_IOU"
    assert history[0].visual_metrics["reference_silhouette_iou"]["front"] > 0.60
