"""OCCT kernel tests: primitives, booleans, mass properties, tessellation,
STEP round-trip. Every expected value is analytic or independently verifiable.
"""
from __future__ import annotations

import math
import os
import tempfile
import unittest

import numpy as np

from core.cad import occt as K
from core.geometry import validate as V
from tests.test_utils import assert_close


class TestPrimitives(unittest.TestCase):
    def test_box_volume_area(self):
        b = K.box(10, 20, 30)
        assert_close(K.volume_mm3(b), 6000.0, rel=1e-9)
        assert_close(K.surface_area_mm2(b), 2 * (10 * 20 + 10 * 30 + 20 * 30), rel=1e-9)
        self.assertTrue(K.is_valid(b))
        self.assertTrue(K.is_closed(b))

    def test_cylinder_volume(self):
        c = K.cylinder(3.0, 12.0)
        assert_close(K.volume_mm3(c), math.pi * 9 * 12, rel=1e-6)

    def test_sphere_volume(self):
        s = K.sphere(4.0)
        assert_close(K.volume_mm3(s), 4 / 3 * math.pi * 64, rel=1e-6)

    def test_torus_volume(self):
        # exact torus volume = 2 pi^2 R r^2
        t = K.torus(8.0, 1.5)
        assert_close(K.volume_mm3(t), 2 * math.pi ** 2 * 8.0 * 1.5 ** 2, rel=1e-6)

    def test_cone_volume(self):
        c = K.cone(3.0, 1.0, 10.0)
        assert_close(K.volume_mm3(c), math.pi * 10 / 3 * (9 + 3 + 1), rel=1e-6)

    def test_tube_between_endpoints(self):
        t = K.tube_between((0, 0, 0), (10, 0, 0), 1.0, 1.0, n=64)
        assert_close(K.volume_mm3(t), math.pi * 10, rel=0.01)
        lo, hi = K.bounding_box(t)
        # the tube's own length is along X, so the bbox must be ~[-1, 11] in X
        assert_close(lo[0], 0.0, abs_=0.02)  # axis starts at x=0
        assert_close(hi[0], 10.0, abs_=0.02)
        assert_close(lo[1], -1.0, abs_=0.02)
        assert_close(hi[2], 1.0, abs_=0.02)

    def test_revolve_closed_profile(self):
        # revolving a rectangle of (2 wide x 1.1 high) at r=10 gives a tube
        prof = [(9.0, -1.1), (11.0, -1.1), (11.0, 1.1), (9.0, 1.1)]
        shape = K.revolve(prof)
        # Pappus: V = 2 pi R_c A with R_c = 10, A = 2*2.2
        assert_close(K.volume_mm3(shape), 2 * math.pi * 10 * (2 * 2.2), rel=1e-6)

    def test_invalid_revolve_raises(self):
        with self.assertRaises(K.SolidError):
            K.revolve([(1, 0), (2, 0)])   # degenerate (no area)


class TestBooleans(unittest.TestCase):
    def test_fuse_overlapping_boxes(self):
        a = K.box(10, 10, 10)
        b = K.translate(K.box(10, 10, 10), (5, 0, 0))
        u = K.fuse(a, b)
        self.assertAlmostEqual(K.volume_mm3(u), 1500.0, places=6)
        self.assertTrue(K.is_valid(u))
        self.assertEqual(K.solid_count(u), 1)

    def test_cut_cylinder_from_box(self):
        a = K.box(10, 10, 10)
        hole = K.cylinder(2.0, 20.0, origin=(5, 5, -5))
        c = K.cut(a, hole)
        expected = 1000 - math.pi * 4 * 10
        assert_close(K.volume_mm3(c), expected, rel=1e-6)

    def test_common_volume(self):
        a = K.box(10, 10, 10)
        b = K.translate(K.box(10, 10, 10), (5, 0, 0))
        inter = K.common(a, b)
        self.assertAlmostEqual(K.volume_mm3(inter), 500.0, places=6)

    def test_cut_that_removes_everything_raises(self):
        with self.assertRaises(K.SolidError):
            K.cut(K.box(2, 2, 2), K.box(10, 10, 10))

    def test_fuse_all_many(self):
        boxes = [K.translate(K.box(2, 2, 2), (0, 0, i * 1.5)) for i in range(6)]
        u = K.fuse_all(boxes)
        # each overlap: 2*2*0.5 = 2 mm^3 shared per joint -> 6*8 - 5*2 = 38
        self.assertAlmostEqual(K.volume_mm3(u), 38.0, places=5)
        self.assertTrue(K.is_valid(u))


class TestTessellation(unittest.TestCase):
    def test_cylinder_mesh_converges_to_exact_volume(self):
        c = K.cylinder(5.0, 10.0)
        exact = math.pi * 25 * 10
        vols = []
        for d in (0.2, 0.05, 0.01):
            m = K.tessellate(c, d, 0.2)
            vols.append(m.volume_mm3())
            rep = V.check_mesh(m)
            self.assertEqual(rep.summary["counts"].get("fail", 0), 0,
                             f"deflection {d}: {[c.to_dict() for c in rep.failed()]}")
        self.assertLess(abs(vols[0] - exact) / exact, 0.05)
        self.assertLess(abs(vols[-1] - exact) / exact, 0.01)

    def test_tessellation_volume_below_exact_for_convex_solid(self):
        s = K.sphere(6.0)
        m = K.tessellate(s, 0.02, 0.2)
        exact = 4 / 3 * math.pi * 216
        # inscribed polygonisation can only underestimate a convex solid
        self.assertLessEqual(m.volume_mm3(), exact * 1.0001)

    def test_tessellated_mesh_is_watertight_after_welding(self):
        m = K.tessellate(K.torus(8, 2), 0.05, 0.3)
        rep = V.check_mesh(m)
        ids = {c.id: c.status for c in rep.checks}
        self.assertEqual(ids["watertight"], "pass")


class TestMassProperties(unittest.TestCase):
    def test_centre_of_mass_of_box(self):
        c = K.center_of_mass(K.box(10, 20, 30))
        assert_close(c[0], 5.0, rel=1e-9)
        assert_close(c[1], 10.0, rel=1e-9)
        assert_close(c[2], 15.0, rel=1e-9)

    def test_inertia_of_box(self):
        # OCCT returns moments of VOLUME; for a box V=abc:
        # Izz_volume = V (a^2+b^2)/12
        b = K.box(10, 20, 30)
        I = K.inertia_mm5(b)
        V_ = 10 * 20 * 30
        assert_close(I["Izz"], V_ * (10 ** 2 + 20 ** 2) / 12, rel=1e-6)

    def test_bounding_box(self):
        lo, hi = K.bounding_box(K.translate(K.box(2, 3, 4), (10, 20, 30)))
        assert_close(lo[0], 10.0, rel=1e-6)
        assert_close(hi[2], 34.0, rel=1e-6)


class TestStepRoundTrip(unittest.TestCase):
    def test_step_write_and_reread(self):
        from core.export.pipeline import export_step
        shape = K.cut(K.box(20, 20, 10), K.cylinder(4, 30, origin=(10, 10, -10)))
        src_vol = K.volume_mm3(shape)
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "part.step")
            r = export_step(shape, path)
            self.assertTrue(r.verified, r.verification)
            self.assertEqual(r.verification["solids_in_file"], 1)
            self.assertLess(r.verification["relative_volume_error"], 1e-6)
            self.assertGreater(r.bytes, 1000)


if __name__ == "__main__":
    unittest.main()
