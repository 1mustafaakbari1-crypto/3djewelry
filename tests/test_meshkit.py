import math
import numpy as np
import trimesh
import pytest
from jf.cad.meshkit import (TriMeshBuilder, MeshError, ring_points, signed_volume,
                            sweep_profile, tapered_tube, zipper, extrude_polygon)


def test_torus_matches_analytic_volume():
    R, r = 9.0, 1.0
    b = TriMeshBuilder()
    sweep_profile(b, lambda p: [(R + r * math.cos(t), r * math.sin(t))
                                for t in [2 * math.pi * k / 48 for k in range(48)]], 192)
    v, t = b.arrays()
    exact = 2 * math.pi ** 2 * R * r * r
    assert abs(signed_volume(v, t) - exact) / exact < 0.01
    m = trimesh.Trimesh(vertices=v, faces=t, process=False)
    assert m.is_watertight and m.is_winding_consistent


def test_cylinder_prism_matches_analytic_volume():
    b = TriMeshBuilder()
    n = 256
    extrude_polygon(b, [(2 * math.cos(2 * math.pi * k / n), 2 * math.sin(2 * math.pi * k / n))
                        for k in range(n)], 0.0, 5.0)
    v, t = b.arrays()
    assert abs(signed_volume(v, t) - math.pi * 4 * 5) / (math.pi * 20) < 1e-3


def test_tapered_tube_any_orientation_is_closed():
    for p0, p1 in [((0, 0, 0), (0, 0, 10)), ((0, 0, 0), (0, 0, -10)),
                   ((1, 2, 3), (4, -2, 7))]:
        b = TriMeshBuilder()
        tapered_tube(b, p0, p1, 2.0, 1.0, 48)
        v, t = b.arrays()
        chk = b.oriented_closed_check()
        assert chk["closed_and_oriented"], (p0, p1, chk)
        assert signed_volume(v, t) > 0


def test_zipper_between_different_vertex_counts():
    b = TriMeshBuilder()
    outer = ring_points(24, 1.0, 0.0)
    inner = ring_points(12, 0.5, 1.0)
    zipper(b, outer, inner)
    b.add_polygon(list(reversed([b.add_vertex(*p) for p in outer])))
    b.add_polygon([b.add_vertex(*p) for p in inner])
    v, t = b.arrays()
    chk = b.oriented_closed_check()
    assert chk["closed_and_oriented"]
    exact = math.pi * 1.0 / 3 * (1 + 0.5 + 0.25)
    assert abs(abs(signed_volume(v, t)) - exact) / exact < 0.05


def test_degenerate_triangle_rejected():
    b = TriMeshBuilder()
    i = b.add_vertex(0, 0, 0)
    with pytest.raises(MeshError):
        b.add_triangle(i, i, i)
