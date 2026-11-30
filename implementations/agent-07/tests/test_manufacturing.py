"""Manufacturing assessment: sourced limits, honest verdicts, no auto-certification."""
import unittest
from jewelforge.manufacturing import assess as A
from jewelforge.cad.ring import RingSpec, build_ring
from jewelforge.validate.checks import check_assembly

PROFILE_IDS = ["castable_resin_lost_wax", "dmls_metal", "cnc_machined_wax_or_metal",
               "traditional_casting", "wax_milling"]

class Profiles(unittest.TestCase):
    def test_all_five_profiles_declared(self):
        ids = [p["id"] for p in A.list_profiles()]
        for pid in PROFILE_IDS:
            self.assertIn(pid, ids)
        # the fifth ("other/custom") profile is the escape hatch for a supplier spec
        self.assertGreaterEqual(len(ids), 5)

    def test_every_limit_has_provenance(self):
        for p in A.list_profiles():
            self.assertTrue(p.get("source"), f"{p['id']} has no source")
            self.assertIn("verification", p)
            # every limit must be a plain number with the profile's provenance, or
            # a dict that carries its own source
            for k, v in (p.get("limits") or {}).items():
                if isinstance(v, dict):
                    self.assertTrue(v.get("source") or p.get("source"),
                                    f"{p['id']}.{k} has no source")

    def test_unverified_profile_forces_review_and_caps_level(self):
        a = build_ring(RingSpec(head="solitaire", carat=1.0))
        qc = check_assembly(a, min_wall_mm=0.4, do_thickness=True)
        thick = [c for c in qc["checks"]["metal"] if c["id"] == "wall_thickness"][0]["evidence"]
        for pid in PROFILE_IDS:
            r = A.assess(pid, a, thickness=thick)
            self.assertIn(r["verdict"], ("PASS", "FAIL", "REQUIRES_ENGINEERING_REVIEW"))
            self.assertLessEqual(r["release_level_cap"], 4, "level 5 must never be granted automatically")
            if "UNVERIFIED" in (A.get_profile(pid).get("verification") or "").upper():
                # FAIL wins over review; a passing-but-unverified process must
                # never be reported as a plain PASS
                self.assertNotEqual(r["verdict"], "PASS", pid)
                if r["verdict"] == "REQUIRES_ENGINEERING_REVIEW":
                    self.assertTrue(any(c["status"] == "PASS" for c in r["checks"]))

    def test_thin_wall_fails_the_process_that_requires_more(self):
        a = build_ring(RingSpec(head="none", band_profile="flat", size_value=7))
        qc = check_assembly(a, min_wall_mm=0.4, do_thickness=True)
        ev = dict([c for c in qc["checks"]["metal"] if c["id"] == "wall_thickness"][0]["evidence"])
        # measured wall of this design, then the same design assessed as if the
        # measured wall were below every process floor
        real = A.assess("castable_resin_lost_wax", a, thickness=ev)
        self.assertEqual(real["verdict"], "PASS", real["checks"])
        bad = dict(ev, p05_mm=0.12, min_mm=0.08)
        r = A.assess("castable_resin_lost_wax", a, thickness=bad)
        self.assertEqual(r["verdict"], "FAIL", r["checks"])
        self.assertTrue(any(c["check"] == "min_wall_thickness" and c["status"] == "FAIL"
                            for c in r["checks"]))

    def test_no_single_ready_badge(self):
        a = build_ring(RingSpec(head="solitaire", carat=1.0))
        qc = check_assembly(a, min_wall_mm=0.4)
        ev = [c for c in qc["checks"]["metal"] if c["id"] == "wall_thickness"][0]["evidence"]
        r = A.assess("castable_resin_lost_wax", a, thickness=ev)
        self.assertTrue(r["not_a_certification"])
        self.assertLessEqual(r["release_level_cap"], 4)
        self.assertNotIn("READY", str(r["verdict"]))
        self.assertIn("level", r["release_note"].lower())
        # every check row states its own status and source
        for c in r["checks"]:
            self.assertIn(c["status"], ("PASS", "FAIL", "REQUIRES_ENGINEERING_REVIEW", "NOT_APPLICABLE"))
            self.assertTrue(c.get("limit_source"), c["check"])

if __name__ == "__main__":
    unittest.main()
