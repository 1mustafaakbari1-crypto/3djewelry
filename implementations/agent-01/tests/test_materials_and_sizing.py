"""Tests for sourced materials database & ISO 8653 non-uniform ring sizing."""

import pytest

from jewelforge.materials import GEMSTONES, METALS, get_gemstone, get_metal, list_materials_summary
from jewelforge.models import JewelryCategory, JewelryDesignSpec
from jewelforge.sizing import generate_ring_size_family, resize_ring_design, resolve_ring_size


def test_materials_database_complete_and_sourced():
    summary = list_materials_summary()
    assert len(summary["metals"]) >= 14
    assert len(summary["gemstones"]) >= 12
    for m in METALS.values():
        assert m.density_g_cm3 > 9.0
        assert m.youngs_modulus_gpa > 50.0
        assert sum(m.composition_mass_pct.values()) >= 99.0
        assert m.source
    for g in GEMSTONES.values():
        assert 1.4 <= g.refractive_index <= 2.7
        assert g.specific_gravity_g_cm3 > 2.0
        assert g.source
    assert get_metal("gold_18k_yellow").nickel_warning is False
    assert get_metal("gold_14k_white").nickel_warning is True
    assert abs(get_gemstone("diamond").refractive_index - 2.417) < 1e-4


def test_iso8653_ring_size_conversions():
    us6 = resolve_ring_size("US", "6")
    assert abs(us6.inner_diameter_mm - 16.51) < 0.02
    assert abs(us6.inner_circumference_mm - 51.87) < 0.05
    assert us6.uk_size == "L 1/2"

    us7 = resolve_ring_size("US", "7")
    assert abs(us7.inner_diameter_mm - 17.32) < 0.02
    assert us7.uk_size == "N 1/2"

    eu54 = resolve_ring_size("EU", "54")
    assert abs(eu54.inner_circumference_mm - 54.0) < 0.01
    assert abs(eu54.inner_diameter_mm - 17.189) < 0.02

    uk_n = resolve_ring_size("UK", "N 1/2")
    assert abs(uk_n.us_size - 7.0) < 0.01

    jp14 = resolve_ring_size("JP", "14")
    assert abs(jp14.inner_diameter_mm - 17.33) < 0.02


def test_non_uniform_ring_resizing_preserves_head_and_stone():
    base = JewelryDesignSpec(
        category=JewelryCategory.RING_SOLITAIRE,
        ring_size_system="US",
        ring_size_value="6",
        stone_diameter_mm=6.5,
        prong_count=6,
        prong_diameter_mm=0.95,
        gallery_height_mm=4.2,
    )
    resized, asm, comp = resize_ring_design(base, "US", "9")
    assert comp.non_uniform_mode is True
    assert comp.inner_diameter_delta_mm > 2.3  # US 6 (16.51) -> US 9 (18.95)
    assert resized.stone_diameter_mm == 6.5
    assert resized.prong_diameter_mm == 0.95
    assert resized.prong_count == 6
    assert resized.gallery_height_mm == 4.2
    assert comp.metal_volume_after_mm3 > comp.metal_volume_before_mm3
    assert all(p.mesh.is_watertight for p in asm.parts)

    # Check gem volume stayed identical across resize
    gem_parts = [p for p in asm.parts if p.spec.material_kind == "gemstone"]
    assert len(gem_parts) == 1
    assert abs(gem_parts[0].spec.dimensions_mm["width_mm"] - 6.5) < 1e-3

    family = generate_ring_size_family(base, "US", ["5", "6", "7", "8", "9"])
    assert len(family) == 5
    assert all(row["all_watertight"] for row in family)
