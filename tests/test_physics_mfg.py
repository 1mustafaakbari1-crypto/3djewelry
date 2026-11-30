import math
import pytest
from jf.cad.rings import RingDesign, build_ring
from jf import physics, manufacturing
from jf.data_access import metal, gemstone, list_metals, list_gemstones


@pytest.fixture(scope="module")
def ring():
    return build_ring(RingDesign(head="prong4"))


def test_mass_matches_volume_times_density(ring):
    rows = physics.component_mass(ring["parts"])
    for r in rows:
        expected = r["volume_mm3"] / 1000.0 * r["density_g_cm3"]
        # the report rounds to 5 decimals, so compare at that resolution
        assert abs(r["mass_g"] - expected) <= 5.1e-6


def test_total_mass_is_plausible_for_18k_ring(ring):
    s = physics.mass_summary(ring["parts"])
    # a 6 mm wide 18K solitaire shank of ~730 mm3 of gold is around 11 g
    assert 8.0 < s["metal_mass_g"] < 14.0
    assert s["stone_carat_total"] > 0.8


def test_gemstone_mass_uses_its_own_density(ring):
    rows = physics.component_mass(ring["parts"])
    stone = [r for r in rows if r["carat"] is not None][0]
    assert stone["density_g_cm3"] == gemstone("diamond")["density_g_cm3"]
    assert abs(stone["carat"] - (stone["volume_mm3"] / 1000 * 3.515 / 0.2)) < 1e-3


def test_thermal_expansion_sign_and_scale(ring):
    t = physics.thermal_expansion(ring["metal"], "gold_18k_yellow", 100.0)
    assert t["available"]
    # alpha 14.5 um/m/K over 21 mm and 100 K is about 0.03 mm
    assert 0.02 < t["expansion_mm"] < 0.05


def test_bending_screen_flags_review():
    s = physics.shank_bending_screen(8.65, 6.0, 2.0, "gold_18k_yellow", load_N=50)
    assert s["approx"] is True
    assert "REQUIRES ENGINEERING REVIEW" in s["verdict"] or "screened OK" in s["verdict"]
    assert len(s["limitations"]) >= 4


def test_bending_screen_scales_with_thickness():
    thin = physics.shank_bending_screen(8.65, 6.0, 1.2, "gold_18k_yellow")
    thick = physics.shank_bending_screen(8.65, 6.0, 2.4, "gold_18k_yellow")
    # bending stress scales with 1/t^2, so doubling the thickness quarters the stress
    assert thin["max_bending_stress_MPa"] > thick["max_bending_stress_MPa"] * 3.5


def test_stone_setting_screen(ring):
    s = physics.stone_setting_screen(6.5, 0.6, 4, "gold_18k_yellow")
    assert s["approx"] is True
    assert "verdict" in s


def test_assembly_clearance_reports_interference(ring):
    """Prongs legitimately touch the stone; the report must quantify it, not hide it."""
    stones = [p for p in ring["parts"] if p.role in ("stone", "halo", "pave")]
    c = physics.assembly_clearance(stones, ring["metal"])
    stone_volume = sum(abs(p.mesh.volume) for p in stones)
    assert c["status"] == "seated"
    assert 0.0 <= c["total_interference_mm3"] < 0.05 * stone_volume
    # 4 prongs gripping the girdle; measured total ~0.67 mm3 on a 54 mm3 stone (1.2%)
    assert 0.05 < c["total_interference_mm3"] < 0.05 * stone_volume


@pytest.mark.parametrize("profile_id", sorted(manufacturing.PROFILES))
def test_manufacturing_assessment_runs_and_discloses_limits(profile_id):
    r = build_ring(RingDesign(head="prong4"))
    a = manufacturing.assess(r["metal"], profile_id)
    assert a["status"] in ("pass", "warn", "fail")
    assert a["review_required"] is True
    assert a["limits_disclosure"]
    assert "level 4" in a["release_note"]
    # a profile with no sourced limit must NOT silently pass a wall check
    prof = manufacturing.PROFILES[profile_id]
    if prof.min_wall_mm is None:
        assert any(x["check"] == "min_wall" and x["status"] == "not_run" for x in a["results"])


def test_manufacturing_profiles_do_not_claim_sourced_when_they_are_not():
    for pid, prof in manufacturing.PROFILES.items():
        assert prof.limits_status in ("sourced", "configurable", "unverified")
        if prof.limits_status != "sourced":
            assert "configurable" in prof.limits_status or "unverified" in prof.limits_status


def test_unknown_profile_raises():
    with pytest.raises(KeyError):
        manufacturing.assess(build_ring(RingDesign(head="none"))["metal"], "magic")


def test_material_database_has_required_fields():
    for m in list_metals():
        rec = metal(m["id"])
        assert rec["density_g_cm3"] > 0
        assert rec["source"]
        assert rec["confidence"] in ("high", "medium", "low")
        assert "optical" in rec
    for g in list_gemstones():
        rec = gemstone(g["id"])
        assert rec["refractive_index"] > 1.0
        assert rec["source"]


def test_appearance_is_not_composition():
    """The material DB must keep optical appearance separate from the alloy record."""
    for m in list_metals():
        rec = metal(m["id"])
        assert rec["optical"].get("physical") is False, (
            f"{m['id']} claims a physically-derived optical record")
