"""Unit & integration tests for ISO 8653/US/UK/EU ring sizing and non-uniform parametric resizing."""

from __future__ import annotations

import math

import numpy as np
import pytest

from jewelforge.cad import create_default_spec, generate_jewelry_assembly
from jewelforge.physics import compute_mass_properties
from jewelforge.schemas import JewelryArchetype
from jewelforge.sizing import generate_size_family, resize_ring_spec, resolve_ring_dimensions
from jewelforge.validation import validate_assembly


def test_ring_size_conversions_iso8653():
    us7 = resolve_ring_dimensions("US", "7")
    assert abs(us7["inner_diameter_mm"] - 17.32) < 0.03
    assert abs(us7["inner_circumference_mm"] - math.pi * us7["inner_diameter_mm"]) < 0.02

    eu54 = resolve_ring_dimensions("EU", "54")
    assert abs(eu54["inner_circumference_mm"] - 54.0) < 0.01
    assert abs(eu54["inner_diameter_mm"] - 54.0 / math.pi) < 0.01

    uk_n_half = resolve_ring_dimensions("UK", "N 1/2")
    assert abs(uk_n_half["inner_diameter_mm"] - 17.32) < 0.05

    custom = resolve_ring_dimensions("DIAMETER_MM", 18.5)
    assert abs(custom["inner_diameter_mm"] - 18.5) < 0.001


def test_non_uniform_parametric_resize_preserves_gemstone_and_prongs():
    base = create_default_spec(JewelryArchetype.SOLITAIRE_RING)
    asm_base = generate_jewelry_assembly(base)
    mass_base = compute_mass_properties(asm_base)

    resized_spec, report = resize_ring_spec(base, "US", "10")
    assert report["uniform_scaling_used"] is False
    assert abs(resized_spec.ring.inner_diameter_mm - 19.76) < 0.03
    assert resized_spec.ring.stone_diameter_mm == base.ring.stone_diameter_mm
    assert resized_spec.ring.prong_diameter_mm == base.ring.prong_diameter_mm
    assert resized_spec.ring.prong_count == base.ring.prong_count

    asm_new = generate_jewelry_assembly(resized_spec)
    val_new = validate_assembly(asm_new)
    mass_new = compute_mass_properties(asm_new)

    assert val_new.is_watertight and val_new.is_manifold
    # Gemstone carat weight MUST be identical (not scaled up with ring size!)
    assert abs(mass_new["gemstone_total_carats"] - mass_base["gemstone_total_carats"]) < 0.001
    # Larger US 10 shank MUST have strictly greater metal mass than US 7
    assert mass_new["metal_mass_g"] > mass_base["metal_mass_g"]

    # Verify actual geometric inner bore diameter of shank matches target 19.76 mm within 0.08 mm
    shank = asm_new.components[0].mesh
    verts = shank.vertices
    # Filter vertices near bottom half (-Y) and near Z=0 symmetry plane to measure true inner radius
    near_mid = verts[(np.abs(verts[:, 2]) < 0.4) & (verts[:, 1] < 0)]
    radii = np.hypot(near_mid[:, 0], near_mid[:, 1])
    measured_inner_dia = float(np.min(radii)) * 2.0
    assert abs(measured_inner_dia - 19.76) < 0.08


def test_eternity_band_recomputes_discrete_stone_count_on_resize():
    base = create_default_spec(JewelryArchetype.ETERNITY_BAND)
    r_small, rep_small = resize_ring_spec(base, "US", "5")
    r_large, rep_large = resize_ring_spec(base, "US", "10")
    assert r_large.ring.side_stone_count > r_small.ring.side_stone_count
    assert any("discrete stone count" in w for w in rep_large["engineering_warnings"])


def test_generate_size_family():
    base = create_default_spec(JewelryArchetype.SOLITAIRE_RING)
    fam = generate_size_family(base, ["5", "6", "7", "8", "9"], standard="US")
    assert len(fam) == 5
    dias = [sp.ring.inner_diameter_mm for sp, _ in fam]
    assert dias == sorted(dias)
