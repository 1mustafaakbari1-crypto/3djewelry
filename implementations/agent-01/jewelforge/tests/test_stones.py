"""Gemstone geometry tests: manifoldness, volume, facet counts, mass."""
from __future__ import annotations

import math
import unittest

from core.cad import stones as S


class TestStones(unittest.TestCase):
    def test_round_brilliant_is_closed_manifold(self):
        m = S.round_brilliant(6.5)
        rep = S.edge_manifold_report(m)
        self.assertEqual(rep["boundary_edges"], 0, rep)
        self.assertEqual(rep["nonmanifold_edges"], 0, rep)
        self.assertGreater(m.volume_signed_mm3(), 0)

    def test_all_cuts_are_closed_manifolds(self):
        for cut in S.CUT_BUILDERS:
            m = S.make_stone(cut, 6.5)
            rep = S.edge_manifold_report(m)
            self.assertEqual(rep["boundary_edges"], 0, f"{cut}: {rep}")
            self.assertEqual(rep["nonmanifold_edges"], 0, f"{cut}: {rep}")
            self.assertGreater(m.volume_mm3(), 0, cut)

    def test_diameter_and_depth(self):
        m = S.round_brilliant(6.5)
        lo, hi = m.bounds()
        self.assertAlmostEqual(hi[0] - lo[0], 6.5, places=3)
        self.assertAlmostEqual(hi[1] - lo[1], 6.5, places=3)
        depth = hi[2] - lo[2]
        total_depth_pct = depth / 6.5 * 100
        self.assertTrue(55 < total_depth_pct < 68, f"depth {total_depth_pct:.1f}%")

    def test_carat_matches_trade_formula(self):
        m = S.round_brilliant(6.5)
        geom_ct = S.mass_ct_from_geometry(m, 3.52)["mass_ct"]
        formula_ct = S.ideal_round_brilliant_mass_ct(6.5)
        # the trade formula d^2 * depth * 0.0061 must agree within 10%
        self.assertLess(abs(geom_ct - formula_ct) / formula_ct, 0.10,
                        f"geometry {geom_ct} vs formula {formula_ct}")

    def test_scaling_volume_cubically(self):
        v1 = S.round_brilliant(5.0).volume_mm3()
        v2 = S.round_brilliant(10.0).volume_mm3()
        self.assertAlmostEqual(v2 / v1, 8.0, places=2)

    def test_crown_angle_changes_proportions(self):
        shallow = S.round_brilliant(6.5, crown_angle_deg=25.0)
        steep = S.round_brilliant(6.5, crown_angle_deg=40.0)
        self.assertGreater(steep.dimensions()[2], shallow.dimensions()[2])

    def test_unsupported_cut_raises(self):
        with self.assertRaises(ValueError):
            S.make_stone("dodecahedron", 5.0)

    def test_step_cuts_have_more_facets_than_round(self):
        self.assertGreater(S.make_stone("emerald", 6.5).tri_count,
                           S.round_brilliant(6.5).tri_count)


if __name__ == "__main__":
    unittest.main()
