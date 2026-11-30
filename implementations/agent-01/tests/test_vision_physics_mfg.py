"""Tests for photographic analysis, physics calculations, optics & manufacturing release gates."""

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from jewelforge.cad import build_jewelry_assembly
from jewelforge.manufacturing import assess_manufacturing
from jewelforge.models import EngineeringReviewSignOff, JewelryCategory, JewelryDesignSpec, ReleaseGateLevel
from jewelforge.physics import analyze_mechanics, analyze_optics, analyze_thermal_and_casting
from jewelforge.validation import inspect_mesh
from jewelforge.vision import analyze_jewelry_images


def _make_synthetic_ring_photo(path: Path, with_glare: bool = False) -> Path:
    # Neutral mid-grey studio sweep background so both gold and bright specular highlights segment cleanly
    img = Image.new("RGB", (320, 320), (165, 168, 174))
    draw = ImageDraw.Draw(img)
    # Yellow gold ring circle with central cutout
    draw.ellipse([70, 90, 250, 270], fill=(224, 180, 72))
    draw.ellipse([96, 116, 224, 244], fill=(165, 168, 174))
    # Top diamond sparkle polygon
    draw.polygon([(142, 62), (178, 62), (186, 86), (160, 102), (134, 86)], fill=(245, 250, 255))
    if with_glare:
        draw.ellipse([80, 130, 145, 195], fill=(255, 255, 255))
    img.save(path)
    return path


def test_photo_analysis_uncalibrated_vs_calibrated(tmp_path: Path):
    p1 = _make_synthetic_ring_photo(tmp_path / "ring_front.png", with_glare=True)
    # 1. Single uncalibrated photo: must report UNKNOWN dimensions and glare warning
    res_uncal = analyze_jewelry_images([p1])
    assert res_uncal.inner_bore_detected is True
    assert res_uncal.scale_calibrated is False
    assert "absolute_scale_mm" in res_uncal.unknown_dimensions
    assert res_uncal.dominant_metal_guess in ("gold_18k_yellow", "gold_18k_rose")
    assert res_uncal.glare_warning is not None

    # 2. Calibrated with known US size 7
    res_cal = analyze_jewelry_images([p1], known_ring_size_us=7.0, known_stone_diameter_mm=6.5)
    assert res_cal.scale_calibrated is True
    assert res_cal.mm_per_pixel is not None and res_cal.mm_per_pixel > 0


def test_physics_and_optics_calculations():
    spec = JewelryDesignSpec(category=JewelryCategory.RING_SOLITAIRE, metal_id="gold_18k_yellow", gemstone_id="diamond")
    asm = build_jewelry_assembly(spec)
    mech = analyze_mechanics(asm)
    assert mech.epistemic_mass == "EXACT"
    assert mech.epistemic_stress == "APPROXIMATE"
    assert mech.total_metal_mass_g > 1.5
    assert mech.total_gem_carats > 0.3
    assert mech.shank_pinch_analysis is not None
    assert mech.prong_snag_analysis is not None

    therm = analyze_thermal_and_casting(asm)
    assert therm.epistemic_status == "APPROXIMATE"
    assert therm.wax_compensation_scale_factor > 1.01
    assert therm.recommended_min_sprue_diameter_mm >= 2.0

    opt_dia = analyze_optics("gold_18k_yellow", "diamond")
    opt_ame = analyze_optics("silver_925", "amethyst")
    assert abs(opt_dia.critical_angle_tir_deg - 24.43) < 0.2
    assert opt_ame.critical_angle_tir_deg > 39.0


def test_manufacturing_profiles_and_5_release_gates():
    spec = JewelryDesignSpec(
        category=JewelryCategory.RING_SOLITAIRE,
        prong_diameter_mm=0.95,
        band_thickness_mm=1.8,
    )
    asm = build_jewelry_assembly(spec)
    val = inspect_mesh(asm.combined_metal_mesh)

    # Without human sign-off -> max Level 4
    mfg4 = assess_manufacturing(asm, val, profile_id="sla_castable_wax")
    assert mfg4.passed_automated_checks is True
    assert mfg4.requires_engineering_review is True
    assert mfg4.release_gate_level == ReleaseGateLevel.LEVEL_4_PROCESS_ASSESSED

    # Thin prong (0.40 mm < 0.80 mm traditional casting min) must FAIL traditional casting
    thin_spec = JewelryDesignSpec(category=JewelryCategory.RING_SOLITAIRE, prong_diameter_mm=0.40)
    thin_asm = build_jewelry_assembly(thin_spec)
    thin_val = inspect_mesh(thin_asm.combined_metal_mesh)
    mfg_fail = assess_manufacturing(thin_asm, thin_val, profile_id="traditional_casting")
    assert mfg_fail.passed_automated_checks is False
    assert mfg_fail.release_gate_level == ReleaseGateLevel.LEVEL_3_GEOMETRICALLY_VALID

    # With human sign-off -> Level 5
    signoff = EngineeringReviewSignOff(reviewer_name="A. Smith", reviewer_role="Master Goldsmith", approved=True, notes="OK")
    mfg5 = assess_manufacturing(asm, val, profile_id="sla_castable_wax", engineering_review=signoff)
    assert mfg5.release_gate_level == ReleaseGateLevel.LEVEL_5_ENGINEERING_REVIEWED
