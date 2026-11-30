"""Reconstruction: measured against known ground truth, explicit about the unknown.

The "photographs" used here are renders produced by this system from a known
ring, so the true dimensions are known. They are not claims about an unknown
customer photograph.
"""
import unittest
from pathlib import Path
from jewelforge.cad import sizing
from jewelforge.reconstruction.spec import analyze, to_ring_spec

ART = Path(__file__).resolve().parents[1] / "artifacts" / "benchmarks" / "photos"
PHOTO = ART / "truth_front.png"
TRUE_OUTER_MM = 20.70      # solitaire, US 7, 1.0 ct: measured at build time


def measure(**kw):
    return analyze([str(PHOTO)], **kw).as_dict()


@unittest.skipUnless(PHOTO.exists(), "benchmark photographs not generated")
class Reconstruction(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.with_scale = measure(ring_size=sizing.from_us(7))

    def test_scale_reference_gives_measured_millimetres(self):
        ms = {m["name"]: m for m in self.with_scale["measurements"]}
        self.assertEqual(ms["outer_width"]["provenance"], "MEASURED")
        err = abs(ms["outer_width"]["value"] - TRUE_OUTER_MM) / TRUE_OUTER_MM
        self.assertLess(err, 0.05, f"outer width error {err:.1%}")
        self.assertAlmostEqual(ms["inner_diameter"]["value"], 17.31, delta=0.15)

    def test_every_measurement_declares_provenance_and_confidence(self):
        for m in self.with_scale["measurements"]:
            self.assertIn(m["provenance"],
                          ("MEASURED", "OBSERVED", "INFERRED", "USER_SUPPLIED", "UNKNOWN"))
            self.assertTrue(0.0 < m["confidence"] <= 1.0, m["name"])
            self.assertTrue(m["basis"], m["name"])

    def test_category_is_inferred_with_confidence(self):
        self.assertEqual(self.with_scale["category"], "ring")
        self.assertLess(self.with_scale["category_confidence"], 1.0)

    def test_no_scale_means_no_millimetres(self):
        blind = measure()
        names = [m["name"] for m in blind["measurements"]]
        self.assertNotIn("outer_width", names)
        self.assertNotIn("inner_diameter", names)
        self.assertEqual(blind["scale"]["provenance"], "UNKNOWN")
        self.assertIsNone(blind["scale"]["mm_per_px"])

    def test_spec_never_invents_a_size(self):
        blind = measure()
        spec = to_ring_spec(analyze([str(PHOTO)]))
        joined = " ".join(spec["assumptions"]).lower()
        self.assertIn("defaulted", joined)
        self.assertIn("size_value", spec["ring_spec"])

    def test_unknowns_are_listed(self):
        self.assertTrue(self.with_scale["unknowns"], "hidden geometry must be listed as unknown")
        self.assertTrue(any("hidden" in u.lower() or "behind" in u.lower()
                            or "inferred" in u.lower() for u in self.with_scale["unknowns"]))


if __name__ == "__main__":
    unittest.main()
