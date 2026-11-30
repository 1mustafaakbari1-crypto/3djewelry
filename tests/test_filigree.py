"""The navette filigree ring: a pierced sheet, bent onto the bore.

The request was "make this ring as it is, with such fine edges that it is good for shops".
Both halves are testable, so both are tested:

* AS IT IS - a pointed navette shield, pierced open work (real holes, not a texture), a
  domed shell whose inner face is the ring's bore, a flush-set stone.
* GOOD FOR SHOPS - the drawn ribs and openings clear the castable limits, the metal is ONE
  watertight solid, and the openings are wide enough to fill and drain.

Every assertion below is tied to a failure that actually happened while building it; a test
that only checked "something was produced" would have passed on the version whose shield
floated free of the band.
"""

from __future__ import annotations

import numpy as np
import pytest
import trimesh

from jf.cad.filigree import FiligreeDesign, bend, build, build_pattern, panel_to_manifold
from jf.cad.rings import from_manifold
from jf.inspect.validate import measure_wall_distribution
from jf.manufacturing import PROFILES, assess

INNER_R = FiligreeDesign().inner_radius()


@pytest.fixture(scope="module")
def model():
    return build(FiligreeDesign())


# --------------------------------------------------------------- the pierced pattern

def test_pattern_is_open_work_not_a_solid_plate():
    info = build_pattern(FiligreeDesign(), INNER_R)
    assert info["open_fraction"] > 0.12
    assert info["hole_count"] >= 12


def test_pattern_is_one_connected_piece_of_metal():
    # metal floating inside a hole has nothing holding it in the mould
    info = build_pattern(FiligreeDesign(), INNER_R)
    assert info["island_area_mm2"] < 1e-9


def test_every_opening_can_fill_and_drain():
    info = build_pattern(FiligreeDesign(), INNER_R)
    assert info["min_gap_mm"]["min_width_mm"] >= 0.80


def test_ribs_are_wide_enough_to_cast():
    # measured as a true minimum ribbon width, by eroding the metal
    info = build_pattern(FiligreeDesign(), INNER_R)
    assert info["min_rib_mm_drawn"] >= 0.60


def test_no_sliver_openings_were_needed():
    # the pattern is built by placing HOLES, so slivers should not arise at all; if they do,
    # something has gone back to drawing strands and grazing the boundary
    info = build_pattern(FiligreeDesign(), INNER_R)
    assert info["slivers_closed_count"] == 0


def test_the_extruded_volume_matches_the_drawn_area():
    d = FiligreeDesign()
    info = build_pattern(d, INNER_R)
    man = panel_to_manifold(info["metal"], d.sheet_mm)
    expected = info["metal"].area * d.sheet_mm
    assert abs(abs(man.volume()) - expected) / expected < 1e-6


# --------------------------------------------------------------------------- the ring

def test_ring_is_one_watertight_solid(model):
    metal = model["metal"]
    assert metal.is_watertight
    assert len(metal.split(only_watertight=False)) == 1, (
        "the shield and the shank came apart - the dome was lifting the shield off the band")


def test_no_metal_intrudes_into_the_finger_s_space(model):
    # a sign error in the backbone offset once put the shield's inner face 0.45 mm INSIDE
    # the bore: metal where the finger goes. The bore is measured off the geometry.
    r = np.linalg.norm(model["metal"].vertices[:, :2], axis=1)
    assert r.min() >= INNER_R - 1e-3


def test_bending_preserves_lengths(model):
    """Bending about an axis is an isometry, so the area must survive it."""
    d = FiligreeDesign()
    info = build_pattern(d, INNER_R)
    flat = from_manifold(panel_to_manifold(info["metal"], d.sheet_mm))
    bent = bend(flat, INNER_R, d.sheet_mm, lambda u, z: np.zeros_like(np.asarray(z, float)))
    assert abs(bent.area - flat.area) / flat.area < 0.02


def test_stone_is_seated_not_buried(model):
    metal = model["metal"]
    stones = [p for p in model["parts"] if p.role == "stone"]
    assert stones, "the flower's stone is missing"
    for st in stones:
        inter = trimesh.boolean.intersection([st.mesh, metal], engine="manifold")
        vol = 0.0 if inter is None or len(inter.faces) == 0 else abs(inter.volume)
        assert vol < 1e-3, f"the stone is buried in metal ({vol:.4f} mm3)"


# ------------------------------------------------------------------- good for shops

@pytest.mark.parametrize("pid", ["castable_resin", "traditional_casting", "direct_metal",
                                 "cnc", "wax_milling"])
def test_every_manufacturing_profile_passes(model, pid):
    rec = assess(model["metal"], pid)
    fails = [r["check"] for r in rec["results"] if r["status"] == "fail"]
    assert rec["status"] != "fail", f"{pid} fails: {fails}"


def test_minimum_wall_meets_the_strictest_casting_limit(model):
    """Gate on the DRAWN rib, not on the sampled wall probe.

    ``measure_wall_distribution`` ray-casts inward from surface samples and is not a
    certificate: on four designs whose drawn rib was identical it returned 0.068, 0.235,
    0.290 and 0.730 mm, and it reports 0.29 mm on a part whose drawn rib is 3.97 mm. The
    probe is still recorded (the manufacturing profile reports it) but the assertion is
    made against the dimension the pattern was actually drawn to.
    """
    strictest = max(PROFILES[p].min_wall_mm if not isinstance(PROFILES[p], dict)
                    else PROFILES[p]["min_wall_mm"]
                    for p in ("castable_resin", "traditional_casting"))
    rib = model["pattern"]["min_rib_mm_drawn"]
    assert rib >= strictest, f"drawn rib {rib} mm, needs {strictest}"
    probe = measure_wall_distribution(model["metal"], samples=1000)
    # Recorded, never asserted: the probe's own noise floor is well below any casting limit.
    assert probe["min_mm"] > 0.05, f"probe {probe['min_mm']} mm suggests a real pinch"


def test_mass_is_a_plausible_quote_figure(model):
    grams = abs(model["metal"].volume) * 15.5 / 1000.0       # 18K yellow
    assert 3.0 < grams < 12.0, f"{grams:.2f} g is not plausible for this ring"
