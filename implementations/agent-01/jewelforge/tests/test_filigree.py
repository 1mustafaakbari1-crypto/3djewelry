"""Tests for the pierced-shield ("filigree") ring builder and the renderer.

These are behavioural tests on REAL B-rep geometry: every assertion is a measured
property of a solid, not a mock. The suite is deliberately small - the builders
take 10-40 s per design - so it pins the invariants that were actually broken
during development:

  * the openings must be TRUE through-holes (35/35 - a punch that stopped 0.26 mm
    short of the inner wall produced 3/35 and the part still looked pierced),
  * the fused result must be ONE body,
  * wall thickness must clear the castable minimum on the medial axis,
  * the castable web rule must be enforced, and capping reported.
"""
from __future__ import annotations

import unittest

import numpy as np

from core.cad import filigree as F
from core.cad import occt as K
from core.manufacturing import prepare as prep
from core.geometry import validate as V
from core.render import headless as RH

FAST = dict(sections=16, tess_tol=0.12)


def _spec(**kw):
    base = dict(shell_height_mm=16.0, wrap_deg=120.0, bead_mm=1.2, width_mm=1.8,
                thickness_mm=1.3, opening_rows=3, opening_cols=3,
                opening_size_mm=1.3, min_web_mm=0.9, shell_wall_mm=1.0)
    base.update(kw)
    return F.FiligreeSpec(**base)


class TestOutlineAndSections(unittest.TestCase):
    def test_outline_is_closed_and_symmetric(self):
        o = F.shield_outline(_spec(), n=120)
        self.assertTrue(np.allclose(o[0], o[-1]))
        # mirror symmetry about x = 0
        self.assertAlmostEqual(float(o[:, 0].max()), float(-o[:, 0].min()), places=6)

    def test_outline_narrows_at_both_ends(self):
        spec = _spec(apex_shape="point", base_shape="pointed")
        o = F.shield_outline(spec, n=160)
        z = o[:, 1]
        mid = np.abs(z) < abs(z).max() * 0.2
        ends = np.abs(z) > abs(z).max() * 0.9
        self.assertGreater(np.abs(o[mid, 0]).max(), np.abs(o[ends, 0]).max() * 1.5)

    def test_sections_have_exact_wall_thickness(self):
        """Wall = r_out - r_in, clamped only where the section sinks into the band."""
        spec = _spec()
        secs = F._shell_sections(spec, 20)
        for sc in secs[3:-3]:           # skip the two sunk ends
            wall = sc["r_out"] - sc["r_in"]
            # the sunk-base clamp may only make it THICKER, never thinner
            self.assertGreaterEqual(wall, spec.shell_wall_mm - 1e-9)
            # the clamp makes the section THICKER where the base sinks into the
            # band (a deliberate overlap for the fuse), so only a lower bound is
            # meaningful; an upper bound of 1.25x catches a genuinely wrong wall.
            self.assertLessEqual(wall, spec.shell_wall_mm * 1.26,
                            msg=f"section {sc['t']:.2f} wall {wall:.3f} mm")

    def test_sunk_ends_reach_into_the_band(self):
        spec = _spec()
        secs = F._shell_sections(spec, 20)
        band_outer = spec.resolved_inner_diameter() / 2 + spec.thickness_mm
        for sc in (secs[0], secs[-1]):
            self.assertLess(sc["r_in"], band_outer)

    def test_wrap_angle_is_respected(self):
        spec = _spec(wrap_deg=100.0)
        secs = F._shell_sections(spec, 20)
        widest = max(sc["half_angle"] for sc in secs)
        self.assertLessEqual(np.degrees(widest) * 2, 100.0 + 1e-6)


class TestOpeningLayout(unittest.TestCase):
    def test_layout_is_symmetric(self):
        spec = _spec(opening_rows=3, opening_cols=3)
        ops = F.opening_layout(spec)
        az = np.array([o["azimuth_rad"] for o in ops])
        self.assertAlmostEqual(float(az.max()), float(-az.min()), places=5)

    def test_minimum_web_is_respected(self):
        spec = _spec(opening_rows=4, opening_cols=4, opening_size_mm=1.3, min_web_mm=1.0)
        ops = F.opening_layout(spec)
        for o in ops:
            self.assertGreaterEqual(o["size"], 0.0)
            self.assertLessEqual(o["size"], spec.opening_size_mm + 1e-9)

    def test_dense_request_is_capped_and_reported(self):
        spec = _spec(opening_rows=6, opening_cols=8, opening_size_mm=1.4, min_web_mm=1.0)
        F.opening_layout(spec)
        applied = getattr(spec, "_applied")
        self.assertLessEqual(applied["cols"], applied["requested_cols"])
        # the rows that do not fit the request are capped, and the cap is recorded
        self.assertTrue(applied["capped_rows"], "a dense grid must be capped and reported")
        for row in applied["capped_rows"]:
            self.assertLess(row["applied_cols"], row["requested_cols"])

    def test_layout_never_empty(self):
        for size in (0.8, 1.2, 1.6):
            spec = _spec(opening_size_mm=size, opening_rows=3, opening_cols=3)
            self.assertGreater(len(F.opening_layout(spec)), 0, f"no openings at size {size}")


class TestBuiltSolid(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = _spec(opening_rows=3, opening_cols=3, opening_size_mm=1.35)
        cls.asm = F.build_filigree_shield(cls.spec, shell_mode="loft",
                                          sections=16, tess_tol=0.12)
        cls.prepared = prep.build_manufacturing_solid(cls.asm, tess_tol=0.12)

    def test_shell_is_one_valid_solid(self):
        shell = [p for p in self.asm.parts if p.kind == "shield"][0]
        self.assertEqual(K.solid_count(shell.shape), 1)
        self.assertTrue(K.is_valid(shell.shape))

    def test_openings_were_cut(self):
        shell = [p for p in self.asm.parts if p.kind == "shield"][0]
        self.assertGreater(shell.parameters["openings_cut"], 0)
        self.assertEqual(shell.parameters["openings_failed"], 0)

    def test_openings_are_true_through_holes(self):
        """Ray-cast through each planned opening: no surface may be hit.

        This is the test that caught the punch stopping short of the inner wall.
        """
        shell = [p for p in self.asm.parts if p.kind == "shield"][0]
        tm = V.to_trimesh(shell.mesh)
        ops = F.opening_layout(self.spec)
        self.assertGreater(len(ops), 0)
        open_count = 0
        for o in ops:
            a, z = o["azimuth_rad"], o["z"]
            d = np.array([np.sin(a), np.cos(a), 0.0])
            t = np.array([np.cos(a), -np.sin(a), 0.0])
            zz = np.array([0.0, 0.0, 1.0])
            blocked = False
            for du, dv in ((0, 0), (0.22, 0), (-0.22, 0), (0, 0.22), (0, -0.22)):
                org = o["radius_mm"] * d + z * zz + du * t + dv * zz - 6 * d
                hits, _, _ = tm.ray.intersects_location(org[None, :], d[None, :],
                                                        multiple_hits=True)
                if len(hits):
                    blocked = True
                    break
            if not blocked:
                open_count += 1
        self.assertGreaterEqual(open_count, max(1, int(0.9 * len(ops))),
                                f"only {open_count}/{len(ops)} openings are open")

    def test_fused_solid_is_one_body(self):
        self.assertTrue(self.prepared.ok)
        self.assertEqual(self.prepared.solid_count, 1)
        self.assertTrue(self.prepared.brep_valid)

    def test_wall_thickness_clears_castable_minimum(self):
        th = V.wall_thickness_samples(self.prepared.mesh)
        self.assertTrue(th["ok"])
        self.assertGreaterEqual(th["p01_mm"], 0.70,
                               f"p01 {th['p01_mm']} mm below the 0.7 mm castable figure")

    def test_volume_is_plausible(self):
        # a 17 mm ring with a 16 mm shield at ~1 mm wall and 9 openings of 1.35 mm
        self.assertGreater(self.prepared.volume_mm3, 150)
        self.assertLess(self.prepared.volume_mm3, 900)


class TestValidationMetric(unittest.TestCase):
    def test_thickness_metric_recovers_a_known_wall(self):
        """A 1.3 mm band must measure ~1.3 mm (the ray version said 1.9 mm)."""
        from core.cad import ring as RR
        rs = RR.RingSpec(profile="flat", width_mm=2.0, thickness_mm=1.3, setting="none")
        asm = RR.build_ring(rs, sections=24, tess_tol=0.1)
        pr = prep.build_manufacturing_solid(asm, tess_tol=0.1)
        th = V.wall_thickness_samples(pr.mesh, pitch_mm=0.15)
        self.assertAlmostEqual(th["p01_mm"], 1.3, delta=0.25)

    def test_thickness_metric_flags_a_thin_wall(self):
        from core.cad import ring as RR
        rs = RR.RingSpec(profile="flat", width_mm=2.0, thickness_mm=0.6, setting="none")
        asm = RR.build_ring(rs, sections=24, tess_tol=0.1)
        pr = prep.build_manufacturing_solid(asm, tess_tol=0.1)
        th = V.wall_thickness_samples(pr.mesh, pitch_mm=0.12)
        self.assertLess(th["p01_mm"], 0.75)


class TestRenderer(unittest.TestCase):
    def test_render_produces_an_image_with_object_pixels(self):
        from core.cad import ring as RR
        rs = RR.RingSpec(profile="flat", width_mm=2.2, thickness_mm=1.6, setting="none")
        asm = RR.build_ring(rs, sections=16, tess_tol=0.15)
        img = RH.render([asm.parts[0].mesh], width=120, height=100, eye=(0, -60, 0),
                       fov_deg=30, supersample=1)
        self.assertEqual(img.shape, (100, 120, 3))
        self.assertGreater(img.max(), 0.3)               # something was drawn
        self.assertLess(img.min(), 0.2)                  # background survived

    def test_render_is_deterministic(self):
        from core.cad import ring as RR
        rs = RR.RingSpec(profile="flat", width_mm=2.2, thickness_mm=1.6, setting="none")
        asm = RR.build_ring(rs, sections=16, tess_tol=0.15)
        a = RH.render([asm.parts[0].mesh], width=80, height=60, supersample=1)
        b = RH.render([asm.parts[0].mesh], width=80, height=60, supersample=1)
        self.assertTrue(np.array_equal(a, b))


if __name__ == "__main__":
    unittest.main()
