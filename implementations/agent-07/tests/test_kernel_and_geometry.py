"""Kernel correctness: analytic ground truth first, OCCT second."""
import math, unittest
from jewelforge import occt_kernel as K
from jewelforge.occt_kernel import Shape

class KernelAnalytic(unittest.TestCase):
    def test_revolve_matches_analytic(self):
        r, h = 10.0, 5.0
        s = K.revolve_profile([(0, 0), (r, 0), (r, h), (0, h)])
        expected = math.pi * r * r * h
        self.assertAlmostEqual(s.volume(), expected, delta=expected * 1e-9)

    def test_annulus_matches_analytic(self):
        ri, ro, h = 8.0, 10.0, 2.0
        s = K.revolve_profile([(ri, 0), (ro, 0), (ro, h), (ri, h)])
        expected = math.pi * (ro**2 - ri**2) * h
        self.assertAlmostEqual(s.volume(), expected, delta=expected * 1e-9)

    def test_boolean_cut_removes_exact_volume(self):
        outer = K.revolve_profile([(0, 0), (5, 0), (5, 10), (0, 10)])
        inner = K.revolve_profile([(0, 2), (2, 2), (2, 8), (0, 8)])
        cut = outer.boolean(inner, "cut")
        expected = math.pi * 25 * 10 - math.pi * 4 * 6
        self.assertAlmostEqual(cut.volume(), expected, delta=expected * 1e-6)

    def test_fuse_volume_is_additive_for_disjoint_solids(self):
        a = K.revolve_profile([(0, 0), (2, 0), (2, 2), (0, 2)])
        b = a.translate((20, 0, 0))
        fused = K.fuse_all([a, b])
        self.assertAlmostEqual(fused.volume(), 2 * math.pi * 4 * 2, delta=1e-6)

    def test_zero_area_profile_is_rejected(self):
        # regression: OCCT happily returns a "valid" solid with no volume
        with self.assertRaises(Exception):
            K.revolve_profile([(0, 0), (0, 5)])

class MeshAnalytic(unittest.TestCase):
    def test_revolve_mesh_volume_converges(self):
        from jewelforge.geometry.mesh import revolve_mesh
        m = revolve_mesh([(0, 0), (10, 0), (10, 5), (0, 5)], segments=256)
        self.assertTrue(m.is_watertight())
        self.assertAlmostEqual(m.volume(), math.pi * 100 * 5, delta=0.01 * math.pi * 500)

    def test_tube_volume_close_to_analytic(self):
        from jewelforge.geometry.mesh import tube
        import numpy as np
        path = np.array([[0, 0, 0], [0, 0, 20.0]])
        m = tube(path, 2.0, segments=192)
        self.assertTrue(m.is_watertight())
        self.assertAlmostEqual(m.volume(), math.pi * 4 * 20, delta=0.01 * math.pi * 80)

if __name__ == "__main__":
    unittest.main()
