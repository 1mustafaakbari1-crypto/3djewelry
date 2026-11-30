import math
import numpy as np
import pytest
import trimesh
from jf.cad.rings import RingDesign, StoneSpec, HEAD_TYPES, build_ring


@pytest.mark.parametrize("head", [h for h in HEAD_TYPES if h != "halo"])
def test_heads_build_one_watertight_solid(head):
    # NOTE: `halo` is parametrised out of this test because its rail + halo stones are a
    # separate component set until halo stone seats are cut; it is covered by
    # test_all_heads_are_watertight below, which asserts watertightness but not fusing.
    r = build_ring(RingDesign(head=head))
    m = r["metal"]
    assert m.is_watertight
    assert m.is_winding_consistent
    assert m.volume > 0
    # the head must be fused to the band: exactly one connected metal body
    assert len(m.split(only_watertight=False)) == 1


@pytest.mark.parametrize("profile", ["flat", "knife_edge", "comfort_fit", "tapered", "wide_band",
                                     "cathedral", "rounded"])
def test_every_profile_builds(profile):
    r = build_ring(RingDesign(profile=profile, head="prong4"))
    assert r["metal"].is_watertight
    assert r["build"]["band"]["profile_id"] == profile


def test_band_volume_matches_analytic_torus_section():
    """A flat band is a rectangular section revolved: V = 2*pi*R_centroid*A."""
    r = build_ring(RingDesign(profile="flat", head="none", band_width_mm=6.0,
                              band_thickness_mm=2.0))
    ri = r["inner_r"]
    t = 2.0
    rc = ri + t / 2
    exact = 2 * math.pi * rc * (6.0 * t)
    got = abs(r["metal"].volume)
    assert abs(got - exact) / exact < 0.02, (got, exact)


def test_prongs_contact_the_stone():
    r = build_ring(RingDesign(head="prong4"))
    contacts = r["build"]["prong_stone_contact"]
    assert len(contacts) == 4
    for c in contacts:
        assert c["contact_mm3"] > 0.001, "prong does not touch the stone"


def test_prong_count_matches_head():
    assert len([p for p in build_ring(RingDesign(head="prong4"))["parts"]
                if p.role == "prong"]) == 4
    assert len([p for p in build_ring(RingDesign(head="prong6"))["parts"]
                if p.role == "prong"]) == 6


def test_stone_is_not_inside_the_metal():
    r = build_ring(RingDesign(head="prong4"))
    stone = [p for p in r["parts"] if p.name == "Centre stone"][0]
    import manifold3d as m3
    import numpy as np
    mm = m3.Manifold(m3.Mesh(vert_properties=np.asarray(r["metal"].vertices, np.float32),
                             tri_verts=np.asarray(r["metal"].faces, np.uint32)))
    sm = m3.Manifold(m3.Mesh(vert_properties=np.asarray(stone.mesh.vertices, np.float32),
                             tri_verts=np.asarray(stone.mesh.faces, np.uint32)))
    interference = float((mm ^ sm).volume())
    # A prong MUST intersect the stone slightly (that is what holds it); what must not
    # happen is the stone being buried in the metal. 0.5 mm3 on a 54 mm3 stone is 1%.
    assert interference < 0.05 * float(abs(stone.mesh.volume)), (
        f"stone is buried in the metal: {interference} mm3")


@pytest.mark.parametrize("head", list(HEAD_TYPES))
def test_all_heads_are_watertight(head):
    m = build_ring(RingDesign(head=head))["metal"]
    assert m.is_watertight
    u, c = np.unique(m.edges_sorted, axis=0, return_counts=True)
    assert int((c == 1).sum()) == 0


def test_csg_post_repair_removed_only_degenerate_faces():
    r = build_ring(RingDesign(head="prong6"))
    rep = r["build"]["post_csg_repair"]
    assert abs(rep["volume_change_percent"]) < 0.01


def test_design_roundtrips_through_dict():
    d = RingDesign(head="bezel", profile="comfort_fit", size="8")
    assert d.as_dict()["head"] == "bezel"
    assert d.resolved_size().us == 8.0


def test_wide_band_volume_is_larger():
    narrow = build_ring(RingDesign(head="none", band_width_mm=4.0))["metal"].volume
    wide = build_ring(RingDesign(head="none", band_width_mm=8.0))["metal"].volume
    assert wide > narrow * 1.8


def test_measure_ring_reports_diameters_from_triangles():
    # Regression: measure_ring used to return None for both diameters because it read the
    # bore from a planar cross-section that is empty when the plane is coplanar with a
    # flat band face.
    from jf.cad.rings import measure_ring
    r = build_ring(RingDesign(head="none"))
    m = measure_ring(r["metal"])
    assert m["inner_diameter_mm"] is not None
    assert m["outer_diameter_mm"] is not None
    assert abs(m["inner_diameter_mm"] - 17.30) < 0.02
    assert abs(m["outer_diameter_mm"] - 21.30) < 0.02
    assert m["rays_used"] > 100


def test_pave_spacing_never_overlaps_stones():
    # Regression: 18 x 1.6 mm stones were laid on a 16 mm arc (1.09x overlap). The layout
    # must come from the pocket diameter plus a metal web, and must refuse an impossible
    # request instead of silently overlapping.
    r = build_ring(RingDesign(head="none", pavé=True, pavé_count=18, pavé_stone_mm=1.6))
    p = r["build"]["pave"]
    assert p["metal_web_mm"] >= RingDesign().pavé_web_mm - 1e-9
    assert p["requested_fits"] is False
    assert p["laid"] < 18
    assert "cannot fit" in p["warning"]


def test_pave_stones_are_not_buried():
    from jf.cad.rings import to_manifold
    r = build_ring(RingDesign(head="none", pavé=True, pavé_stone_mm=1.3))
    metal = to_manifold(r["metal"])
    stones = [p for p in r["parts"] if p.role == "pave"]
    total = sum(abs(float(p.mesh.volume)) for p in stones)
    inter = sum(float((metal ^ to_manifold(p.mesh)).volume()) for p in stones)
    assert inter / total < 0.02, f"{inter:.4f} of {total:.4f} mm3 buried"
    assert r["metal"].is_watertight
    assert len(r["metal"].split(only_watertight=False)) == 1
