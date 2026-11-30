import re
import pytest
from jf.cad.rings import RingDesign, build_ring
from jf.cad.resize import resize_ring, size_family, measure_wall_thickness


@pytest.mark.parametrize("system,value", [("us", 5), ("us", 9), ("iso", 54),
                                          ("diameter", 20.0), ("circumference", 58.0)])
def test_resize_hits_target_inner_diameter(system, value):
    d = RingDesign(head="prong4")
    before = build_ring(d)
    res = resize_ring(d, system, value, build_before=before)
    c = res["report"]["checks"]
    assert abs(c["inner_diameter_error_mm"]) < 0.05, c
    assert res["report"]["uniform_scale_used"] is False


def test_stone_is_not_scaled():
    d = RingDesign(head="prong4")
    before = build_ring(d)
    res = resize_ring(d, "us", 10, build_before=before)
    rp = res["report"]
    assert rp["stone_diameter_before_mm"] == rp["stone_diameter_after_mm"]


def test_wall_thickness_preserved_for_flat_profile():
    d = RingDesign(profile="flat", head="prong4")
    before = build_ring(d)
    res = resize_ring(d, "us", 12, build_before=before)
    rp = res["report"]
    assert abs(rp["wall_thickness_after_mm"] - rp["wall_thickness_before_mm"]) < 0.05


def test_prongs_still_contact_after_aggressive_resize():
    d = RingDesign(head="prong6")
    before = build_ring(d)
    res = resize_ring(d, "us", 12, build_before=before)
    assert res["report"]["checks"]["stone_seat_clear"] is True
    assert res["report"]["checks"]["geometry_watertight_after"] is True


def test_resize_is_not_a_uniform_scale():
    """A uniform scale would change the stone; the resize must not."""
    d = RingDesign(head="prong4")
    before = build_ring(d)
    after = resize_ring(d, "us", 11, build_before=before)["build"]
    assert abs(after["build"]["stone"]["volume_mm3"]
               - before["build"]["stone"]["volume_mm3"]) < 1e-6
    # but the inner radius must actually have changed
    assert abs(after["inner_r"] - before["inner_r"]) > 0.5


def test_family_of_sizes():
    fam = size_family(RingDesign(head="prong4"),
                      [("us", 5), ("us", 6), ("us", 7), ("us", 8)])
    assert fam["count"] == 4
    diameters = [f["inner_diameter_measured_mm"] for f in fam["family"]]
    assert diameters == sorted(diameters)
    for f in fam["family"]:
        assert f["watertight"]


def test_wall_measurement_is_sane_on_flat_band():
    r = build_ring(RingDesign(head="none"))
    assert abs(measure_wall_thickness(r["metal"], r["inner_r"]) - 2.0) < 0.05


def test_resize_reports_bench_caveat_for_large_change():
    d = RingDesign(head="prong4")
    res = resize_ring(d, "us", 13)
    assert any("ENGINEERING REVIEW" in n for n in res["report"]["notes"])
