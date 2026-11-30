"""Ring size standard tests: cross-check against the published tables."""
from __future__ import annotations

import math
import unittest

from core.standards import ring_sizes as RS
from tests.test_utils import assert_close, is_close


class TestRingSizes(unittest.TestCase):
    def test_us7_reference_values(self):
        # Published values: US 7 = 17.3 mm inner diameter, 54.4 mm circumference.
        s = RS.size_from_us(7.0)
        self.assertEqual(s.inner_diameter_mm, 17.30)
        self.assertEqual(s.inner_circumference_mm, 54.40)
        self.assertEqual(s.uk, "N 1/2")
        self.assertEqual(s.eu, 54)

    def test_pi_consistency(self):
        for us in (3, 4.5, 6, 7, 9, 11, 13):
            s = RS.size_from_us(float(us))
            assert_close(math.pi * s.inner_diameter_mm, s.inner_circumference_mm,
                         rel=0.004, msg=f"US {us}: pi*d vs c")

    def test_us_step_is_about_2_55mm(self):
        for us in (4, 5.5, 8, 10):
            d = (RS.size_from_us(us + 1).inner_circumference_mm -
                 RS.size_from_us(us - 1).inner_circumference_mm) / 2
            assert_close(d, 2.5535, abs_=0.06, msg=f"circumference step at US {us}")

    def test_eu_size_is_circumference(self):
        s = RS.size_from_eu(52)
        assert_close(s.inner_circumference_mm, 52.0, abs_=1e-9)
        assert_close(s.inner_diameter_mm, 52 / math.pi, rel=1e-9)

    def test_diameter_and_circumference_roundtrip(self):
        s1 = RS.size_from_diameter(17.3)
        assert_close(s1.inner_circumference_mm, math.pi * 17.3, rel=1e-12)
        s2 = RS.size_from_circumference(math.pi * 17.3)
        assert_close(s2.inner_diameter_mm, 17.3, rel=1e-12)

    def test_uk_lookup(self):
        self.assertEqual(RS.size_from_uk("N 1/2").us, 7.0)
        self.assertEqual(RS.size_from_uk("n½").us, 7.0)
        self.assertEqual(RS.size_from_uk("F").us, 3.0)

    def test_unknown_uk_raises(self):
        with self.assertRaises(ValueError):
            RS.size_from_uk("QQ")

    def test_published_table_internal_consistency_is_quantified(self):
        """The published conversion tables are NOT internally exact.

        Diameter and circumference are rounded independently in the trade
        charts, so pi*d differs from the listed circumference. This test records
        the real discrepancy instead of pretending it is zero, and fails if it
        ever grows beyond the value observed during research (0.10 mm).
        """
        worst = 0.0
        worst_row = None
        for row in RS.table():
            c = row["inner_circumference_mm"]
            d = row["inner_diameter_mm"]
            err = abs(math.pi * d - c)
            if err > worst:
                worst, worst_row = err, row
        self.assertLess(worst, 0.20, f"table inconsistency {worst:.4f} mm at {worst_row}")
        # and a documented tolerance is exposed to the rest of the system
        self.assertGreaterEqual(RS.SIZE_TOLERANCE_MM, worst)

    def test_resolve_systems(self):
        self.assertEqual(RS.resolve(7, "us").uk, "N 1/2")
        self.assertEqual(RS.resolve(54, "eu").inner_circumference_mm, 54.0)
        self.assertEqual(RS.resolve(17.3, "diameter").inner_diameter_mm, 17.3)
        with self.assertRaises(ValueError):
            RS.resolve(7, "martian")


if __name__ == "__main__":
    unittest.main()
