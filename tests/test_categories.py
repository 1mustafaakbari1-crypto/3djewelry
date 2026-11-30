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
    # metal = links + pins, so the assembly is 20 bodies; "links" stays links-only
    assert len(obj["metal"].split(only_watertight=False)) == 20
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


# ---------------------------------------------------------------------------
# articulated link bracelet
#
# The first version welded solid plates end to end: 12 "links" fused into ONE 144-face
# solid and the pins floated in the gaps touching nothing. A description that says
# "12 discrete links joined by pins" has to be checkable, so these tests check the actual
# assembly: separate watertight bodies, and every pin on an eye axis shared by two links.
# ---------------------------------------------------------------------------
def test_link_bracelet_links_are_separate_watertight_bodies():
    from jf.cad.other import BraceletDesign, build_bracelet
    out = build_bracelet(BraceletDesign(style="link"))
    links = [p for p in out["parts"] if p.name.startswith("Link ") and p.name != "Link pins"]
    assert len(links) == 12
    for p in links:
        assert p.mesh.is_watertight, f"{p.name} is not watertight"
    # the collection really is 12 separate bodies, not one welded ring
    assert len(out["links"].split(only_watertight=False)) == 12
    # ... and the reported metal is the WHOLE assembly: 12 links + 12 pins. Dropping the
    # pins understated the volume (and therefore the mass and the quote) by 43 mm3.
    assert len(out["metal"].split(only_watertight=False)) == 24
    part_volume = sum(abs(p.mesh.volume) for p in out["parts"])
    assert abs(abs(out["metal"].volume) - part_volume) < 1e-6


def test_every_link_pin_joins_two_links():
    import math
    from jf.cad.other import BraceletDesign, build_bracelet
    out = build_bracelet(BraceletDesign(style="link"))
    d, n = out["design"], 12
    inner_r = d.inner_diameter_mm / 2.0
    step = math.pi / n
    pins = [p for p in out["parts"] if p.name == "Link pins"][0].mesh
    bodies = pins.split(only_watertight=False)
    assert len(bodies) == 12
    for pin in bodies:
        cx, cy = pin.centroid[:2]
        r = math.hypot(cx, cy)
        ang = math.atan2(cy, cx) % (2 * math.pi)
        assert abs(r - inner_r) < 0.05, "pin is not on the pin circle"
        # an eye axis is theta_i +- step; each axis is shared by exactly two links
        shared = sum(1 for i in range(n) for s in (-1, 1)
                     if abs((ang - (2 * math.pi * i / n + s * step) + math.pi)
                            % (2 * math.pi) - math.pi) < 1e-6)
        assert shared == 2, "pin does not sit on an axis shared by two links"


def test_adjacent_links_do_not_collide():
    import trimesh
    from jf.cad.other import BraceletDesign, build_bracelet
    out = build_bracelet(BraceletDesign(style="link"))
    links = [p.mesh for p in out["parts"]
             if p.name.startswith("Link ") and p.name != "Link pins"]
    for i in range(len(links)):
        inter = trimesh.boolean.intersection([links[i], links[(i + 1) % len(links)]],
                                             engine="manifold")
        vol = 0.0 if inter is None or len(inter.faces) == 0 else abs(inter.volume)
        assert vol < 1e-6, f"links {i} and {i + 1} collide ({vol:.4f} mm3)"


@pytest.mark.parametrize("style", ["stud", "hoop", "huggie", "drop"])
def test_every_earring_style_builds_without_a_named_stone(style):
    # a stud with no stone_mm used to raise TypeError: 'NoneType' / 'int'
    from jf.cad.other import EarringDesign, build_earring_pair
    out = build_earring_pair(EarringDesign(style=style))
    assert out["metal"].is_watertight
    assert len(out["metal"].split(only_watertight=False)) == 1
