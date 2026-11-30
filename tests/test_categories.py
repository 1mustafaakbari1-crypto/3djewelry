"""Non-ring categories: earrings, chains, bracelets, brooches.

Each test asserts a property that was actually broken at some point during development, so
the suite records the lesson rather than just the happy path.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from jf.cad.other import (BraceletDesign, BroochDesign, ChainDesign, EarringDesign,
                          build_bracelet, build_brooch, build_chain, build_earring_pair)
from jf.cad.rings import from_manifold, to_manifold
from jf.inspect.validate import measure_wall_distribution, validate_mesh


def _one_component(obj) -> int:
    return len(obj["metal"].split(only_watertight=False))


# --------------------------------------------------------------------------- earrings

@pytest.mark.parametrize("style", ["hoop", "huggie", "stud", "drop"])
def test_every_earring_style_is_one_solid(style):
    obj = build_earring_pair(EarringDesign(style=style, stone_mm=4.0 if style == "stud" else None))
    m = obj["metal"]
    assert m.is_watertight
    # A hoop's friction back is a PURCHASED FINDING, modelled as its own part with role
    # "finding" and deliberately NOT welded into the cast body.
    assert _one_component(obj) == 1
    assert abs(m.volume) > 5.0
    assert validate_mesh(m)["status"] in ("pass", "info", "warn")


def test_hoop_post_really_touches_the_hoop():
    # Regression: the post was tangent to the tube (3 components), then floated in the bore
    # (2 components), then the slot was cut exactly where the post attaches.
    obj = build_earring_pair(EarringDesign(style="hoop"))
    hoop = [p for p in obj["parts"] if p.name == "Hoop"][0]
    post = [p for p in obj["parts"] if p.name == "Post"][0]
    inter = float((to_manifold(hoop.mesh) ^ to_manifold(post.mesh)).volume())
    assert inter > 0.05, f"post does not enter the hoop tube ({inter:.5f} mm3)"


def test_earring_pair_is_a_mirror_pair():
    obj = build_earring_pair(EarringDesign(style="hoop"))
    left, right = obj["metal_pair"]
    assert abs(abs(left.volume) - abs(right.volume)) < 1e-6
    assert obj["build"]["pair_count"] == 2


# --------------------------------------------------------------------------- chains

@pytest.mark.parametrize("style", ["cable", "curb", "figaro"])
def test_chain_links_actually_interlock(style):
    # Regression: at a fixed pitch the tori miss each other and the chain is a row of
    # loose rings (8 separate components for a curb chain). The pitch is now derived from
    # each link's own radius.
    obj = build_chain(ChainDesign(link_style=style, links=8, clasp=False))
    assert _one_component(obj) == 1, "chain links are not connected"
    assert obj["metal"].is_watertight
    assert obj["build"]["links"] == 8


def test_chain_length_is_derived_from_link_geometry():
    obj = build_chain(ChainDesign(links=12, link_length_mm=5.6, wire_mm=1.2, clasp=False))
    b = obj["build"]
    assert b["pitch_mm"] > 0
    assert b["length_mm"] > 12 * b["pitch_mm"] * 0.9


def test_chain_clasp_is_reported_as_a_separate_finding():
    with_clasp = build_chain(ChainDesign(links=8, clasp=True))
    without = build_chain(ChainDesign(links=8, clasp=False))
    roles = [p.role for p in with_clasp["parts"]]
    assert "finding" in roles
    assert abs(with_clasp["metal"].volume - without["metal"].volume) < 1e-6


# --------------------------------------------------------------------------- bracelets

@pytest.mark.parametrize("style", ["bangle", "cuff"])
def test_bracelet_bodies_are_solid_single_shells(style):
    obj = build_bracelet(BraceletDesign(style=style))
    m = obj["metal"]
    assert m.is_watertight
    assert _one_component(obj) == 1
    # the bore must match the requested inner diameter
    r = np.linalg.norm(m.vertices[:, :2], axis=1)
    assert abs(2 * r.min() - BraceletDesign().inner_diameter_mm) < 0.6


def test_cuff_is_open_and_bangle_is_closed():
    bangle = build_bracelet(BraceletDesign(style="bangle"))
    cuff = build_bracelet(BraceletDesign(style="cuff"))
    assert abs(bangle["metal"].volume) > abs(cuff["metal"].volume)
    assert cuff["build"]["not_modelled"]      # honest about the missing clasp


def test_link_bracelet_is_an_articulated_assembly():
    obj = build_bracelet(BraceletDesign(style="link", link_count=10))
    assert "links" in obj and "pins" in obj
    assert obj["build"]["assembly"] == "articulated"
    assert len(obj["links"].split(only_watertight=False)) == 10
    assert len(obj["pins"].split(only_watertight=False)) == 10
    assert "clasp" in " ".join(obj["build"]["not_modelled"]).lower()


# --------------------------------------------------------------------------- brooches

def test_brooch_is_solid_and_its_caps_face_outwards():
    # Regression: shapely returns the scalloped outline CLOCKWISE, and extruding a
    # clockwise polygon inverted every face (negative volume, open shell).
    obj = build_brooch(BroochDesign())
    m = obj["metal"]
    assert m.volume > 0
    assert m.is_watertight
    assert _one_component(obj) == 1


def test_brooch_stone_seats_are_open_to_the_face():
    # Regression: a pocket whose girdle is exactly on the face becomes an enclosed bubble
    # and leaves a detached cap of metal above every stone (7 caps measured).
    obj = build_brooch(BroochDesign())
    assert obj["build"]["stones"] == 7
    assert _one_component(obj) == 1
    stones = [p for p in obj["parts"] if p.role == "stone"]
    assert len(stones) == 7


def test_brooch_pin_lies_in_the_plaque_plane():
    # Regression: the pin was rotated about Y and stood 32 mm straight up off the brooch.
    obj = build_brooch(BroochDesign())
    pin = [p for p in obj["parts"] if p.name == "Pin stem"][0]
    ext = pin.mesh.bounds[1] - pin.mesh.bounds[0]
    assert ext[2] < 2.0, f"pin is standing up: z extent {ext[2]:.2f} mm"
    assert ext[0] > 10.0


# --------------------------------------------------------------------------- generic

def test_all_categories_report_what_is_not_modelled():
    for obj in (build_earring_pair(EarringDesign()),
                build_chain(ChainDesign(links=4)),
                build_bracelet(BraceletDesign()),
                build_brooch(BroochDesign())):
        assert obj["build"].get("not_modelled"), "every category must state its gaps"
        assert obj["build"].get("category")


def test_extrude_polygon_normalises_winding():
    # The same outline in either winding must give the same positive volume.
    from jf.cad.meshkit import TriMeshBuilder, extrude_polygon, signed_volume
    L = [(0, 0), (10, 0), (10, 4), (4, 4), (4, 10), (0, 10)]
    vols = []
    for pts in (L, list(reversed(L))):
        b = TriMeshBuilder()
        extrude_polygon(b, pts, 0.0, 2.0, convex=False)
        v, t = b.arrays()
        vols.append(signed_volume(v, t))
    assert vols[0] > 0 and abs(vols[0] - vols[1]) < 1e-9
    assert abs(vols[0] - 128.0) < 1e-6      # 10x4x2 + 4x6x2
