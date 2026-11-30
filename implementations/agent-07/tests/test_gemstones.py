"""Gemstone facets: real geometry, closed solids, carat from volume."""
import unittest
from jewelforge.cad import gemstone as G

CUTS = ["round_brilliant", "oval", "cushion", "pear", "marquise", "heart",
        "princess", "radiant", "emerald_cut", "asscher", "baguette", "trillion"]

class Gemstones(unittest.TestCase):
    def test_all_cuts_are_closed_solids(self):
        for cut in CUTS:
            with self.subTest(cut=cut):
                g = G.build_gem(cut, 6.5)
                m = g.mesh
                self.assertTrue(m.is_watertight(), f"{cut} not watertight")
                self.assertEqual(len(m.components()), 1, f"{cut} has loose parts")
                self.assertEqual(m.euler_characteristic(), 2, f"{cut} euler!=2")
                self.assertGreater(m.volume(), 5.0, f"{cut} volume implausible")
                self.assertGreater(len(m.faces), 40, f"{cut} has too few facets")

    def test_facets_are_planar_polygons_not_a_smooth_dome(self):
        g = G.build_gem("round_brilliant", 6.5)
        # A smooth dome would have ~thousands of tiny faces; a cut stone has a
        # countable number of large planar facets.
        self.assertLess(len(g.mesh.faces), 400)
        self.assertGreaterEqual(g.facets, 50)
        # The girdle is a real band, not a zero-thickness seam.
        self.assertGreater(g.girdle_mm, 0.05)
        # Facet planes are flat: adjacent vertices on one facet share a normal.
        n = g.mesh.face_normals()
        same = 0
        for i in range(0, len(n) - 1, 2):
            if float(n[i] @ n[i + 1]) > 0.999:
                same += 1
        self.assertGreater(same, 10, "facets do not look planar-paired")

    def test_round_brilliant_carat_is_physically_sane(self):
        g = G.build_gem("round_brilliant", 6.5, "diamond")
        self.assertAlmostEqual(g.carat, 0.987, delta=0.02)
        depth = g.mesh.dimensions()[2] / 6.5
        self.assertGreater(depth, 0.55)
        self.assertLess(depth, 0.65)

    def test_carat_grows_monotonically_with_width(self):
        prev = 0.0
        for w in (3.0, 4.0, 5.0, 6.0, 7.0, 8.0):
            c = G.build_gem("round_brilliant", w).carat
            self.assertGreater(c, prev)
            prev = c

    def test_width_for_carat_inverts_the_solver(self):
        for target in (0.25, 0.5, 1.0, 2.0):
            w = G.estimate_width_for_carat(target)
            got = G.build_gem("round_brilliant", w).carat
            self.assertAlmostEqual(got, target, delta=0.02 * target)

    def test_densities_are_not_invented(self):
        from jewelforge.materials import gem
        # diamond 3.52, corundum 4.00 g/cm3 - handbook values, not guesses
        self.assertAlmostEqual(gem("diamond").density_g_cm3, 3.52, delta=0.01)
        self.assertAlmostEqual(gem("sapphire_blue").density_g_cm3, 4.00, delta=0.06)
        for gid in ("diamond", "sapphire_blue", "ruby", "emerald"):
            rec = gem(gid)
            self.assertTrue(rec.record.get("source"), f"{gid} has no source")
            self.assertGreater(rec.density_g_cm3, 2.0)
            self.assertGreater(rec.refractive_index, 1.4)

if __name__ == "__main__":
    unittest.main()
