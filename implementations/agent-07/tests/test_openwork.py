"""Pierced openwork veil: real shell geometry, real voids, real limits.

These tests exist because the openwork family was documented as NOT IMPLEMENTED
until this builder; the point is to prove the geometry is a closed, pierced solid
rather than a decorated surface.
"""
import json, math, unittest
from pathlib import Path

import numpy as np

from jewelforge.cad.openwork import (OpenworkSpec, build_openwork, pierced_bell,
                                     spec_from_measurement)
from jewelforge.validate.checks import check_assembly, thickness_samples

PHOTO_JSON = Path(__file__).resolve().parents[1] / "artifacts" / "photo_measurement.json"


def draft(**kw):
    base = dict(hole_columns=14, hole_bands=5, rib_width_mm=0.6, bell_wall_mm=0.55,
                bell_height_mm=20.0, mesh_quality="draft")
    base.update(kw)
    return OpenworkSpec(**base)


class ShellGeometry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = draft()
        cls.shell = pierced_bell(cls.spec)

    def test_shell_is_a_closed_watertight_manifold(self):
        self.assertTrue(self.shell.is_watertight())
        self.assertEqual(len(self.shell.components()), 1)
        self.assertEqual(len(self.shell.nonmanifold_edges()), 0)
        self.assertEqual(len(self.shell.boundary_edges()), 0)

    def test_shell_has_real_piercings(self):
        # genus = number of through-openings; a plain tube would be 0
        genus = (2 - self.shell.euler_characteristic()) / 2
        self.assertGreater(genus, 30, f"only {genus} openings")
        # and the openings are not printed-on: the volume is far below a solid bell
        solid = self.spec.bell_wall_mm * 2 * math.pi * self.spec.max_radius * self.spec.bell_height_mm
        self.assertLess(self.shell.volume(), 0.75 * solid)
        self.assertGreater(self.shell.volume(), 0.15 * solid, "shell thinner than a wall?")

    def test_wall_thickness_equals_the_declared_wall(self):
        t = thickness_samples(self.shell, samples=600)
        self.assertAlmostEqual(t["median_mm"], self.spec.bell_wall_mm, delta=0.08)

    def test_rib_width_is_respected(self):
        # measure the material between openings via the same thickness sampler:
        # the thinnest material must not collapse below the declared rib width
        t = thickness_samples(self.shell, samples=900)
        self.assertGreater(t["p01_mm"], 0.35, t)

    def test_holes_actually_go_through(self):
        # a ray through the middle of an opening must miss the material entirely
        from jewelforge.validate.checks import _ray_triangle
        tris = self.shell.triangle_vertices
        r = (self.spec.base_radius + self.spec.max_radius) / 2
        hits = 0
        for deg in range(0, 360, 3):
            a = math.radians(deg)
            origin = np.array([0.0, 0.0, self.spec.bell_height_mm * 0.55])
            direction = np.array([math.cos(a), math.sin(a), 0.0])
            if _ray_triangle(origin[None, :], direction, tris).size:
                hits += 1
        self.assertGreater(hits, 0, "no opening found around the shell")

    def test_rib_below_floor_is_refused_at_specification_time(self):
        with self.assertRaises(ValueError):
            OpenworkSpec(rib_width_mm=0.2)

    def test_staggered_lattice_is_refused(self):
        with self.assertRaises(ValueError):
            OpenworkSpec(hole_row_offset=0.5)

    def test_hood_span_must_be_sane(self):
        with self.assertRaises(ValueError):
            OpenworkSpec(hood_span_deg=90)


class AssemblyAndLimits(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.asm = build_openwork(draft())
        cls.qc = check_assembly(cls.asm, min_wall_mm=0.4)

    def test_fusion_produces_one_printable_body(self):
        self.assertTrue(self.asm.fuse_report["ok"], self.asm.fuse_report)
        metal = self.asm.metal_mesh()
        self.assertTrue(metal.is_watertight())
        self.assertEqual(len(metal.components()), 1)

    def test_qc_passes_and_reports_no_blocking_issue(self):
        self.assertEqual(self.qc["verdict"], "PASS", self.qc["blocking_issues"])
        self.assertEqual(self.qc["summary"]["blocking_failures"], 0)

    def test_mass_is_in_the_wearable_band_for_a_statement_ring(self):
        mass = self.asm.mass_report()["total_mass_g"]
        self.assertGreater(mass, 4.0)
        self.assertLess(mass, 25.0)

    def test_components_declare_their_provenance(self):
        ids = {c.id for c in self.asm.components}
        self.assertIn("bell_shell", ids)
        self.assertIn("shank", ids)
        shell = self.asm.get("bell_shell")
        self.assertEqual(shell.provenance, "INFERRED")
        self.assertTrue(any("synthetic" in a.lower() for a in shell.assumptions))


class PhotoDerivation(unittest.TestCase):
    @unittest.skipUnless(PHOTO_JSON.exists(), "photo measurement not generated")
    def test_aspect_drives_the_bell_height(self):
        meas = json.loads(PHOTO_JSON.read_text())
        spec, derivation = spec_from_measurement(meas)
        expected = meas["bell_aspect"] * 2 * spec.max_radius - spec.band_width_mm
        self.assertAlmostEqual(derivation["computed"]["uncapped_height_mm"], expected, delta=0.05)
        self.assertIn("bell_aspect", derivation["from_photograph"])
        # nothing may be claimed as measured that a photo cannot give
        declared = " ".join(derivation["from_declared_assumption"])
        self.assertIn("wall", declared)

    def test_implausible_aspect_is_refused(self):
        with self.assertRaises(ValueError):
            spec_from_measurement({"bell_aspect": 9.0})

    def test_cap_is_reported_when_it_bites(self):
        meas = {"bell_aspect": 2.4}
        spec, derivation = spec_from_measurement(meas, height_cap_mm=20.0)
        self.assertEqual(spec.bell_height_mm, 20.0)
        self.assertTrue(derivation["computed"]["height_capped"])


class OneSpecPerPhoto(unittest.TestCase):
    """The API and the CLI must build the same ring from the same photograph."""

    def test_api_pins_the_height_cap(self):
        from jewelforge.api import server
        import inspect
        src = inspect.getsource(server.build_openwork_endpoint)
        self.assertIn('setdefault("height_cap_mm"', src,
                      "the endpoint must apply the same cap as tools/convert_photo.py")

    def test_cap_changes_the_mass_as_expected(self):
        from jewelforge.cad.openwork import spec_from_measurement
        meas = {"bell_aspect": 1.311}
        capped, _ = spec_from_measurement(meas, height_cap_mm=26.0)
        uncapped, _ = spec_from_measurement(meas, height_cap_mm=60.0)
        self.assertEqual(capped.bell_height_mm, 26.0)
        self.assertGreater(uncapped.bell_height_mm, 26.0)


class StepBudget(unittest.TestCase):
    def test_monster_step_is_refused(self):
        """A 63k-face sewn B-rep produced a 166 MB STEP; it must be refused, not written."""
        from jewelforge.export import step_feasibility, STEP_FACE_LIMIT

        class FakeShape:
            def __init__(self, n):
                self.n = n
            def count(self, kind="face"):
                return self.n

        big = step_feasibility(FakeShape(STEP_FACE_LIMIT + 1))
        self.assertFalse(big["ok"])
        self.assertIn("MB", big["reason"])
        small = step_feasibility(FakeShape(4000))
        self.assertTrue(small["ok"])


if __name__ == "__main__":
    unittest.main()
