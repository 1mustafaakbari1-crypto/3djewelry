import math
import pytest
import trimesh
from jf.cad import gems
from jf.cad.gems import build_gem, make_cut, carat_weight, CUTS


@pytest.mark.parametrize("cut_id", sorted(CUTS))
def test_every_cut_is_watertight(cut_id):
    v, t, info = build_gem(make_cut(cut_id, 6.5), girdle_segments=32)
    m = trimesh.Trimesh(vertices=v, faces=t, process=False)
    assert m.is_watertight
    assert m.is_winding_consistent
    assert m.volume > 0
    assert m.euler_number == 2
    assert info["closed_and_oriented"]["closed_and_oriented"]


def test_round_brilliant_volume_matches_analytic_solid():
    """The faceted solid must land within ~2% of the ideal frustum+cone+prism volume."""
    v, t, info = build_gem(make_cut("round_brilliant", 6.5), girdle_segments=96)
    # exact analytic volume of the frustum + cone + prism solid, using the dimensions the
    # builder itself reports (so the test checks the geometry, not the constants)
    R = 3.25
    rt = info["table_width_mm"] / 2
    hg = info["girdle_thickness_mm"]
    hc = info["crown_height_mm"] - hg / 2
    hp = info["pavilion_depth_mm"] - hg / 2
    ideal = (math.pi / 3 * hc * (R * R + R * rt + rt * rt)
             + math.pi * R * R * hp / 3 + math.pi * R * R * hg)
    assert abs(info["volume_mm3"] - ideal) / ideal < 0.02


@pytest.mark.parametrize("diameter,carat", [(4.0, 0.25), (6.5, 1.00), (8.0, 2.00)])
def test_carat_agrees_with_published_curve(diameter, carat):
    """Published trade rule (diameter 6.5 mm ~ 1.00 ct diamond) must be reproduced."""
    v, t, info = build_gem(make_cut("round_brilliant", diameter), girdle_segments=96)
    ct = carat_weight(info["volume_mm3"], 3.515)["carat"]
    assert abs(ct - carat) / carat < 0.20


def test_crown_and_pavilion_angles_are_physical():
    v, t, info = build_gem(make_cut("round_brilliant", 6.5), girdle_segments=64)
    assert 30.0 < info["crown_angle_deg"] < 38.0     # ideal ~34.5
    assert 39.0 < info["pavilion_angle_deg"] < 42.5  # ideal ~40.75


def test_fancy_cuts_are_marked_approximate():
    assert make_cut("oval", 8, 6).approx is True
    assert make_cut("round_brilliant", 6.5).approx is False
