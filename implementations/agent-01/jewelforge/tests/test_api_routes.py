"""API route-resolution tests.

These exist because of a real bug: the generic `/api/job/{id}/{filename}` route was
registered before `/api/job/{id}/report`, and Starlette does not fall through on a
404 raised in a handler, so `/report` answered `{"detail": "not found"}` for a job
whose report.json was sitting on disk. The test asserts RESOLUTION, not just
existence of a route.
"""
from __future__ import annotations

import json
import unittest
from pathlib import Path

try:
    from fastapi.testclient import TestClient
    HAVE_CLIENT = True
except Exception:  # pragma: no cover
    HAVE_CLIENT = False

from api import server as S


@unittest.skipUnless(HAVE_CLIENT, "fastapi TestClient not installed")
class TestJobRouteResolution(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(S.app)
        cls.job_id = "testroutejob"
        d = Path(S.JOBS) / cls.job_id
        d.mkdir(parents=True, exist_ok=True)
        (d / "report.json").write_text(json.dumps({"job_id": cls.job_id,
                                                   "release_status": "TEST"}))
        (d / "model.glb").write_bytes(b"glTF" + b"\x00" * 28)
        (d / "render_0.png").write_bytes(b"\x89PNG\r\n\x1a\n")

    @classmethod
    def tearDownClass(cls):
        import shutil
        shutil.rmtree(Path(S.JOBS) / cls.job_id, ignore_errors=True)

    def test_report_route_resolves(self):
        r = self.client.get(f"/api/job/{self.job_id}/report")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["release_status"], "TEST")

    def test_report_json_is_not_shadowed(self):
        # /report.json is a plain file served by the generic route, and must still
        # work now that the generic route is registered last.
        r = self.client.get(f"/api/job/{self.job_id}/report.json")
        self.assertEqual(r.status_code, 200)

    def test_model_glb_resolves(self):
        r = self.client.get(f"/api/job/{self.job_id}/model.glb")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers["content-type"], "model/gltf-binary")

    def test_render_png_resolves(self):
        self.assertEqual(self.client.get(
            f"/api/job/{self.job_id}/render_0.png").status_code, 200)

    def test_unknown_file_is_404(self):
        self.assertEqual(self.client.get(
            f"/api/job/{self.job_id}/nope.stl").status_code, 404)

    def test_route_order_is_correct(self):
        """The file route must sit after every specific /api/job route and BEFORE
        the static mount. Both orderings were measured bugs; this asserts the
        arrangement rather than trusting it."""
        paths = [getattr(r, "path", "") for r in S.app.routes]
        names = [type(r).__name__ for r in S.app.routes]
        i_file = paths.index("/api/job/{job_id}/{filename}")
        i_report = paths.index("/api/job/{job_id}/report")
        i_verify = paths.index("/api/job/{job_id}/verify")
        mounts = [i for i, n in enumerate(names) if n == "Mount"]
        self.assertLess(i_report, i_file, "report must be matched before the file route")
        self.assertLess(i_verify, i_file, "verify must be matched before the file route")
        for i_mount in mounts:
            self.assertLess(i_file, i_mount, "the static mount would swallow the file route")

    def test_unknown_job_report_is_404(self):
        self.assertEqual(self.client.get("/api/job/doesnotexist/report").status_code, 404)


class TestSpecRejectionIsUserError(unittest.TestCase):
    def test_spec_error_type_is_shared(self):
        from core.cad import filigree as F
        from core.cad import ring as R
        # the API maps both of these to "Design rejected: ..." instead of a crash
        self.assertTrue(issubclass(R.SpecError, ValueError))
        self.assertTrue(issubclass(F.SpecError, ValueError))


if __name__ == "__main__":
    unittest.main()
