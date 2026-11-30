"""Specification validation tests (benchmark category N, made permanent).

The point of these tests: an impossible design must be REJECTED with an
actionable message, not silently built into nonsense geometry. Before this
existed, a 40 mm stone on a 17 mm ring produced a "valid" solid.
"""
from __future__ import annotations

import unittest

from core.cad import filigree as F
from core.cad import ring as R


class TestRingSpecValidation(unittest.TestCase):
    def _reject(self, **kw):
        spec = R.RingSpec(**kw)
        with self.assertRaises(R.SpecError) as ctx:
            R.build_ring(spec, sections=8, tess_tol=0.3)
        return str(ctx.exception)

    def test_negative_width_is_rejected(self):
        msg = self._reject(width_mm=-2)
        self.assertIn("band width", msg)
        self.assertIn("-2", msg)

    def test_zero_thickness_is_rejected(self):
        self.assertIn("band thickness", self._reject(thickness_mm=0))

    def test_absurd_ring_size_is_rejected(self):
        self.assertIn("inner diameter", self._reject(size_value=140))

    def test_unknown_profile_is_rejected(self):
        self.assertIn("profile", self._reject(profile="not_a_profile"))

    def test_stone_larger_than_band_is_rejected(self):
        msg = self._reject(stone_diameter_mm=40, setting="four_prong")
        self.assertIn("exceeds the band", msg)

    def test_unknown_setting_is_rejected(self):
        self.assertIn("setting", self._reject(setting="magic_hold"))

    def test_negative_taper_is_rejected(self):
        self.assertIn("taper", self._reject(taper=-0.2))

    def test_a_sane_spec_is_accepted(self):
        spec = R.RingSpec(profile="flat", width_mm=2.2, thickness_mm=1.7,
                          setting="four_prong", stone_diameter_mm=6.5)
        R.validate_spec(spec)   # must not raise


class TestFiligreeSpecValidation(unittest.TestCase):
    def test_bad_wrap_is_rejected(self):
        with self.assertRaises(F.SpecError):
            F.build_filigree_shield(F.FiligreeSpec(wrap_deg=400), sections=8,
                                    tess_tol=0.3)

    def test_bad_wall_is_rejected(self):
        with self.assertRaises(F.SpecError):
            F.build_filigree_shield(F.FiligreeSpec(shell_wall_mm=0.05), sections=8,
                                    tess_tol=0.3)

    def test_bad_opening_shape_is_rejected(self):
        with self.assertRaises(F.SpecError):
            F.build_filigree_shield(F.FiligreeSpec(opening_shape="star"), sections=8,
                                    tess_tol=0.3)

    def test_default_spec_is_valid(self):
        F.validate_spec(F.FiligreeSpec())    # must not raise


if __name__ == "__main__":
    unittest.main()
