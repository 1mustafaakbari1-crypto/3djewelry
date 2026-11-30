"""Sizing standards and the parametric (non-scaling) resize."""
import unittest
from jewelforge.cad import sizing as S
from jewelforge.cad.ring import RingSpec, build_ring, resize, resize_report, size_family

class Sizing(unittest.TestCase):
    def test_reference_table_conformance(self):
        r = S.reference_check()
        self.assertTrue(r["pass"], r)
        self.assertLess(r["max_abs_error_mm"], r["tolerance_mm"])

    def test_us7_values(self):
        s = S.from_us(7)
        self.assertAlmostEqual(s.inner_circumference_mm, 54.4, delta=0.3)
        self.assertAlmostEqual(s.inner_diameter_mm, 17.32, delta=0.2)

    def test_round_trip_all_systems(self):
        for us in range(3, 14):
            s = S.from_us(us)
            self.assertAlmostEqual(S.from_circumference(s.inner_circumference_mm).us, us, delta=0.26)
            self.assertAlmostEqual(S.from_diameter(s.inner_diameter_mm).us, us, delta=0.26)

    def test_monotonic(self):
        circs = [S.from_us(u).inner_circumference_mm for u in range(3, 14)]
        self.assertEqual(circs, sorted(circs))

class Resize(unittest.TestCase):
    def test_resize_is_not_uniform_scaling(self):
        spec = RingSpec(head="solitaire", carat=1.0)
        a = build_ring(spec)
        b = resize(spec, "us", 10)
        rep = resize_report(a, b)
        self.assertTrue(any("inner_diameter" in c for c in rep["changed"]), rep)
        # band thickness must not scale with the ring size
        self.assertIn("shank.band_thickness_mm", rep["unchanged"])
        self.assertIn("stone.width_mm", rep["unchanged"])
        self.assertIn("prong_count", rep["unchanged"])
        shank_b = b.by_kind("shank")[0].params
        self.assertGreater(shank_b["inner_diameter_mm"],
                           a.by_kind("shank")[0].params["inner_diameter_mm"])

    def test_resize_does_not_inflate_mass_like_a_scale_would(self):
        spec = RingSpec(head="solitaire", carat=1.0)
        a = build_ring(spec)
        b = resize(spec, "us", 11)
        # a uniform scale from US7 to US11 (diameter 17.32 -> 20.68 mm, 1.194x)
        # would multiply mass by 1.194^3 = 1.70; a parametric rebuild must not.
        ratio = b.mass_report()["total_mass_g"] / a.mass_report()["total_mass_g"]
        self.assertLess(ratio, 1.30)
        self.assertGreater(ratio, 1.02)

    def test_size_family_preserves_design(self):
        spec = RingSpec(head="solitaire", carat=0.8)
        widths, prongs, errors = set(), set(), []
        for us in range(4, 12):
            a = build_ring(RingSpec(**{**spec.to_dict(), "size_system": "us", "size_value": us}))
            shank = a.by_kind("shank")[0].params
            widths.add(round(next(c for c in a.components if c.id == "center_stone").params["width_mm"], 3))
            prongs.add(len(a.by_kind("prong")))
            expected = S.from_us(us).inner_diameter_mm
            errors.append(abs(shank["inner_diameter_mm"] - expected))
        self.assertEqual(len(widths), 1, "stone width changed across sizes")
        self.assertEqual(len(prongs), 1, "prong count changed across sizes")
        self.assertLess(max(errors), 0.02, f"inner diameter off by {max(errors):.3f} mm")

if __name__ == "__main__":
    unittest.main()
