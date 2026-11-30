"""The data files are part of the product: they must be sourced and complete."""
import json, math, unittest
from pathlib import Path
from jewelforge.materials import metals, gems, finishes, catalogue
from jewelforge import config

class Materials(unittest.TestCase):
    def test_counts(self):
        self.assertGreaterEqual(len(metals()), 15)
        self.assertGreaterEqual(len(gems()), 12)
        self.assertGreaterEqual(len(finishes()), 5)

    def test_every_record_is_sourced(self):
        for rec in metals() + gems():
            self.assertTrue(rec.record.get("source"), f"{rec.id} has no source")
            self.assertIn(rec.record.get("confidence"),
                          ("high", "medium", "low", None))
            d = rec.density_g_cm3
            if d is None:
                # a material with no verified density is allowed, but it must say
                # so: the mass then comes back as None instead of a guess
                self.assertIn("UNKNOWN", str(rec.record.get("verification", "")).upper(),
                              f"{rec.id} has no density and does not declare it")
                continue
            # real jewellery materials sit in this band; anything outside is a typo
            self.assertGreater(d, 1.0, rec.id)
            self.assertLess(d, 25.0, rec.id)

    def test_alloy_is_not_confused_with_pure_metal(self):
        alloys = [m for m in metals() if "18k" in m.id]
        self.assertTrue(alloys)
        pure = [m for m in metals() if m.id == "gold_24k"]
        self.assertTrue(pure)
        self.assertGreater(pure[0].density_g_cm3, 19.0)
        for m in alloys:
            self.assertLess(m.density_g_cm3, 19.3)   # below pure gold
            self.assertGreater(m.density_g_cm3, 10.0)
            comp = m.record.get("composition_pct")
            self.assertTrue(comp, f"{m.id} has no alloy composition")
            self.assertAlmostEqual(sum(comp.values()), 100.0, delta=0.5)

    def test_pbr_output_is_complete(self):
        import math
        from jewelforge.materials import pbr_metal, pbr_gem
        for m in metals():
            pbr = pbr_metal(m.id)
            for key in ("base_color", "metallic", "roughness"):
                self.assertIn(key, pbr, f"{m.id}.pbr.{key}")
            self.assertEqual(pbr["metallic"], 1.0)
            self.assertTrue(0.0 <= pbr["roughness"] <= 1.0)
        for g in gems():
            pbr = pbr_gem(g.id)
            for key in ("base_color", "ior", "transmission", "roughness"):
                self.assertIn(key, pbr, f"{g.id}.pbr.{key}")
            self.assertGreater(g.refractive_index, 1.4, g.id)
            # the critical angle must follow from the refractive index
            self.assertAlmostEqual(g.critical_angle_deg,
                                   math.degrees(math.asin(1 / g.refractive_index)), delta=0.6)

    def test_dataset_version_is_recorded(self):
        v = catalogue()
        self.assertIn("dataset_version", v)
        self.assertEqual(len(v["metals"]), len(metals()))
        self.assertEqual(len(v["gemstones"]), len(gems()))
        self.assertIn("source", json.dumps(v).lower())

class Profiles(unittest.TestCase):
    def test_profiles_json_is_complete(self):
        p = json.loads((config.IMPL_ROOT / "jewelforge/manufacturing/profiles.json").read_text())
        self.assertEqual(len(p["profiles"]), 5)
        for prof in p["profiles"]:
            for key in ("id", "name", "process", "limits", "verification", "source"):
                self.assertIn(key, prof, prof.get("id"))

class GemCutTable(unittest.TestCase):
    def test_cut_specs_are_physically_possible(self):
        from jewelforge.cad.gemstone import CUTS
        for cid, c in CUTS.items():
            self.assertGreater(c.crown_angle_deg, 20.0, cid)
            self.assertLess(c.crown_angle_deg, 45.0, cid)
            self.assertGreater(c.pavilion_angle_deg, 38.0, cid)
            self.assertLess(c.pavilion_angle_deg, 44.0, cid)
            self.assertGreater(c.table_pct, 0.45, cid)
            self.assertLess(c.table_pct, 0.72, cid)

if __name__ == "__main__":
    unittest.main()
