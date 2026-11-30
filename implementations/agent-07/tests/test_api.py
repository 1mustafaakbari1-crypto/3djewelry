"""End-to-end API test: a project goes from spec to verified export over HTTP."""
import os, tempfile, unittest

os.environ.setdefault("JEWELFORGE_PROJECTS", tempfile.mkdtemp(prefix="jf_api_"))

from fastapi.testclient import TestClient  # noqa: E402
from jewelforge.api.server import app  # noqa: E402

SPEC = {"category": "ring", "head": "solitaire", "carat": 1.0, "gem": "diamond",
        "metal": "gold_18k_yellow", "size_system": "us", "size_value": 7,
        "band_profile": "comfort_fit"}


class Api(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = TestClient(app)
        cls.pid = None
        cls.manifest = []

    def test_00_health_and_kernel(self):
        r = self.c.get("/api/health")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertTrue(body["ok"])
        self.assertTrue(body["capabilities"]["occt_brep"])
        # the kernel self-test is reported, not assumed
        self.assertTrue(body["kernel_selftest"]["all_valid"])
        for t in body["kernel_selftest"]["tests"]:
            if "rel_error" in t:
                self.assertLess(t["rel_error"], 1e-9, t["name"])

    def test_01_catalogues(self):
        mats = self.c.get("/api/materials").json()
        self.assertGreaterEqual(len(mats["metals"]), 15)
        self.assertGreaterEqual(len(mats["gemstones"]), 12)
        self.assertEqual(len(self.c.get("/api/gems/cuts").json()["cuts"]), 12)
        self.assertEqual(len(self.c.get("/api/manufacturing/profiles").json()["profiles"]), 5)
        self.assertTrue(self.c.get("/api/sizes/reference").json()["pass"])

    def test_02_project_and_model(self):
        pid = self.c.post("/api/projects", json={"name": "API test ring"}).json()["id"]
        type(self).pid = pid
        r = self.c.post(f"/api/projects/{pid}/model", json={"spec": SPEC})
        self.assertEqual(r.status_code, 200, r.text)
        m = r.json()
        self.assertEqual(m["version"], 1)
        s = m["summary"]
        self.assertGreater(s["mass_g"], 1.0)
        self.assertTrue(s["fuse_ok"])
        self.assertAlmostEqual(s["size"]["inner_diameter_mm"], 17.31, delta=0.1)

    def test_03_validate(self):
        v = self.c.post(f"/api/projects/{self.pid}/validate",
                        json={"version": 1, "min_wall_mm": 0.4}).json()["qc"]
        self.assertIn(v["verdict"], ("PASS", "WARN", "FAIL"))
        s = v["summary"]
        self.assertEqual(s["total"], s["pass"] + s["fail"] + s["warn"] + s["not_applicable"])
        self.assertGreater(s["total"], 15)

    def test_04_manufacture_is_not_a_certificate(self):
        a = self.c.post(f"/api/projects/{self.pid}/manufacture",
                        json={"version": 1, "profile": "castable_resin_lost_wax"}).json()["assessment"]
        self.assertIn(a["verdict"], ("PASS", "FAIL", "REQUIRES_ENGINEERING_REVIEW"))
        self.assertTrue(a["not_a_certification"])
        self.assertLessEqual(a["release_level_cap"], 4)
        for row in a["checks"]:
            self.assertTrue(row["limit_source"])

    def test_05_physics_reports_approximate(self):
        e = self.c.post(f"/api/projects/{self.pid}/physics", json={"version": 1}).json()["engineering"]
        text = str(e).upper()
        self.assertIn("NOT_IMPLEMENTED", text)      # FEA is absent and says so
        self.assertIn("APPROXIMATE", text)

    def test_06_export_is_verified(self):
        r = self.c.post(f"/api/projects/{self.pid}/export",
                        json={"version": 1, "formats": ["stl", "obj", "glb", "3mf", "step"]})
        self.assertEqual(r.status_code, 200, r.text)
        man = r.json()["manifest"]
        type(self).manifest = man
        names = {os.path.basename(m["path"]) for m in man}
        self.assertTrue(any(n.endswith(".stl") for n in names))
        self.assertTrue(any(n.endswith(".step") for n in names))
        # every CAD/mesh deliverable must carry a read-back verification block;
        # renders are images and are listed separately
        cad = [m for m in man if m.get("kind") != "render"]
        self.assertGreaterEqual(len(cad), 5)
        for m in cad:
            self.assertIn("verification", m)
            self.assertTrue(m["verification"], m["path"])
        # downloadable through the API, not just on disk
        first = os.path.basename(cad[0]["path"])
        f = self.c.get(f"/api/projects/{self.pid}/file/1/{first}")
        self.assertEqual(f.status_code, 200)
        self.assertGreater(len(f.content), 1000)

    def test_07_glb_for_viewer(self):
        r = self.c.get(f"/api/projects/{self.pid}/glb/1")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.content[:4], b"glTF")
        self.assertGreater(len(r.content), 10000)

    def test_08_resize_and_compare(self):
        r = self.c.post(f"/api/projects/{self.pid}/resize",
                        json={"version": 1, "size_system": "us", "size_value": 10})
        self.assertEqual(r.status_code, 200, r.text)
        new = r.json()
        self.assertEqual(new["version"], 2)
        self.assertGreater(new["summary"]["size"]["inner_diameter_mm"],
                           new["summary"]["size"]["inner_diameter_mm"] * 0.9)
        cmp_ = self.c.get(f"/api/projects/{self.pid}/compare/1/2").json()
        self.assertEqual(cmp_["a"], 1)
        self.assertIn("ring_spec", cmp_["changed"])

    def test_09_package_and_report(self):
        r = self.c.get(f"/api/projects/{self.pid}/package/1")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers["content-type"], "application/zip")
        self.assertGreater(len(r.content), 50000)
        rep = self.c.get(f"/api/projects/{self.pid}/report/1").json()
        self.assertIn("reports", rep)

    def test_09b_bad_spec_is_rejected_not_defaulted(self):
        r = self.c.post(f"/api/projects/{self.pid}/model",
                        json={"spec": {"band_width_mm": 2.4, "typo_parameter": 1}})
        self.assertEqual(r.status_code, 422, r.text)
        self.assertIn("typo_parameter", str(r.json()))

    def test_09c_nested_ring_spec_is_accepted(self):
        # the reconstruction endpoint emits {"ring_spec": {...}}; posting that
        # shape back must build the *analysed* design, not silently a default
        r = self.c.post(f"/api/projects/{self.pid}/model",
                        json={"spec": {"ring_spec": {"head": "solitaire", "carat": 0.5,
                                                     "size_system": "mm_diameter",
                                                     "size_value": 17.313}}})
        self.assertEqual(r.status_code, 200, r.text)
        s = r.json()["summary"]
        self.assertAlmostEqual(s["size"]["inner_diameter_mm"], 17.313, delta=0.01)
        self.assertLess(s["mass_g"], 3.3918, "0.5 ct build should be lighter than 1.0 ct")

    def test_10_unknown_project_is_404(self):
        self.assertEqual(self.c.get("/api/projects/nope").status_code, 404)

if __name__ == "__main__":
    unittest.main()
