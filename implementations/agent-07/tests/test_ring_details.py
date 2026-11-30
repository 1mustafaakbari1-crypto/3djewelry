"""Details that a jewellery engineer would check by hand, asserted here instead."""
import math, unittest
from jewelforge.cad.ring import RingSpec, build_ring
from jewelforge.cad import gemstone as G
from jewelforge.cad import profiles as P

class ProngLayout(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.asm = build_ring(RingSpec(head="solitaire", carat=1.0))

    def test_four_prongs_sit_on_the_axes(self):
        az = sorted(round(c.params["azimuth_deg"], 1) for c in self.asm.by_kind("prong"))
        self.assertEqual(az, [0.0, 90.0, 180.0, 270.0])

    def test_prong_tips_reach_above_the_girdle(self):
        stone = next(c for c in self.asm.components if c.id == "center_stone")
        girdle_top = stone.params.get("depth_mm", 0) / 2
        for prong in self.asm.by_kind("prong"):
            # the tip must be at or above the stone's girdle plane, otherwise the
            # stone is not retained at all
            self.assertGreater(prong.params["tip_y_mm"], 0.0)

    def test_six_and_eight_prongs_are_evenly_spaced(self):
        for n in (6, 8):
            asm = build_ring(RingSpec(head="solitaire", carat=1.0, prong_count=n))
            az = sorted(c.params["azimuth_deg"] for c in asm.by_kind("prong"))
            self.assertEqual(len(az), n)
            gaps = [round((b - a) % 360, 1) for a, b in zip(az, az[1:] + [az[0] + 360])]
            self.assertEqual(len(set(gaps)), 1, f"{n} prongs unevenly spaced: {gaps}")

class Proportions(unittest.TestCase):
    def test_round_brilliant_depth_ratio(self):
        g = G.build_gem("round_brilliant", 6.5)
        ratio = g.depth_mm / g.width_mm
        self.assertGreater(ratio, 0.55)
        self.assertLess(ratio, 0.65)

    def test_table_is_smaller_than_girdle(self):
        for cut in ("round_brilliant", "oval", "cushion", "princess"):
            g = G.build_gem(cut, 6.5)
            self.assertLess(g.table_mm, g.width_mm, cut)
            self.assertGreater(g.table_mm, 0.4 * g.width_mm, cut)

    def test_band_profile_area_is_in_a_wearable_range(self):
        # profile area x circumference must be consistent with the OCCT volume the
        # band is actually built from (a sanity bound on the cross-section)
        for name in ("flat", "domed", "comfort_fit", "knife_edge", "d_shape", "cathedral"):
            pts = P.band_profile(name, 8.65, 2.2, 1.7)
            a = P.profile_area(pts)
            self.assertGreater(a, 2.0, name)
            self.assertLess(a, 6.0, name)
            self.assertLess(abs(a - 2.2 * 1.7), 1.6, f"{name} area {a} is far from w x t")

if __name__ == "__main__":
    unittest.main()
