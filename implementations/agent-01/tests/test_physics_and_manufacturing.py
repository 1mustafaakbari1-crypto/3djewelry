"""Tests for physics/FEA accuracy, optical physics, and sourced manufacturing release gates."""

from __future__ import annotations

import math

from jewelforge.cad import create_default_spec, generate_jewelry_assembly
from jewelforge.manufacturing import MANUFACTURING_PROFILES, assess_manufacturing
from jewelforge.physics import (
    compute_mass_properties,
    run_full_physics_analysis,
    solve_tapered_prong_fea,
)
from jewelforge.schemas import JewelryArchetype, ReleaseGateLevel
from jewelforge.validation import validate_assembly


def test_scipy_sparse_fea_matches_analytical_euler_bernoulli_cantilever():
    """Verify our SciPy sparse matrix FEM solver reproduces exact analytical F*L^3/(3*E*I) for uniform beam."""
    L = 5.0
    d = 1.0
    E_gpa = 100.0
    F = 10.0
    res = solve_tapered_prong_fea(
        prong_length_mm=L,
        root_diameter_mm=d,
        tip_diameter_mm=d,  # uniform diameter -> exact closed-form reference!
        youngs_modulus_gpa=E_gpa,
        yield_strength_mpa=200.0,
        tip_load_n=F,
        n_elements=12,
    )
    I = (math.pi / 4.0) * ((d / 2.0) ** 4)
    expected_deflection = F * (L ** 3) / (3.0 * (E_gpa * 1000.0) * I)
    measured = res["results"]["tip_deflection_mm"]
    assert abs(measured - expected_deflection) / expected_deflection < 0.005


def test_solitaire_mass_carats_and_diamond_optics():
    spec = create_default_spec(JewelryArchetype.SOLITAIRE_RING)
    asm = generate_jewelry_assembly(spec)
    phys = run_full_physics_analysis(asm)

    # 6.5 mm round brilliant diamond should weigh ~0.95 - 1.15 ct (real-world ~1.0 ct!)
    ct = phys.mass_analysis["gemstone_total_carats"]
    assert 0.90 <= ct <= 1.15
    # 18K yellow gold US 7 solitaire metal mass should be ~3.5 - 6.0 g
    assert 3.0 <= phys.mass_analysis["metal_mass_g"] <= 7.0

    # Diamond critical angle = arcsin(1 / 2.418) ≈ 24.43 deg, R0 ≈ 17.2%
    d_opt = phys.optical_physics["gemstones"][0]
    assert abs(d_opt["tir_critical_angle_deg"] - 24.43) < 0.15
    assert abs(d_opt["fresnel_normal_reflectance_r0_pct"] - 17.2) < 0.3


def test_manufacturing_profiles_never_auto_grant_level_5():
    spec = create_default_spec(JewelryArchetype.SOLITAIRE_RING)
    asm = generate_jewelry_assembly(spec)
    val = validate_assembly(asm)
    for pid in MANUFACTURING_PROFILES:
        mfg = assess_manufacturing(asm, val, profile_id=pid)
        assert mfg.release_gate != ReleaseGateLevel.LEVEL_5_ENGINEERING_REVIEWED
        assert mfg.human_review_required is True
        assert len(mfg.checks) >= 4
