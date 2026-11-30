"""Ring engine tests: shank geometry, profile correctness, sizing, resizing.

The sizing tests are the core engineering claim of the project:
    - the inner surface really is the requested ring size (measured on the mesh)
    - resizing does NOT uniformly scale the piece (stone geometry unchanged)
    - metal volume changes by the expected amount (circumference x section)
"""
from __future__ import annotations

import math
import unittest

import numpy as np

from core.cad import occt as K
from core.cad.ring import (PROFILES, RingSpec, build_ring, build_shank, resize_ring,
                           size_family)
from core.standards import ring_sizes
from tests.test_utils import assert_close


def inner_diameter_from_mesh(mesh, z_band=0.15):
    """Measure the inner radius of a ring mesh from vertices near z=0."""
    v = mesh.vertices
    near = np.abs(v[:, 2]) < z_band
    # the inner surface vertices are those closest to the Z axis at each angle
    r = np.hypot(v[near, 0], v[near, 1])
    if not len(r):
        return None
    return 2.0 * float(np.min(r[np.argmin(np.abs(np.sort(r) - np.min(r.clip(0, None))))]) if False else np.percentile(r, 0))


class TestShankProfiles(unittest.TestCase):
    def test_every_profile_builds_a_valid_solid(self):
        for name in PROFILES:
            with self.subTest(profile=name):
                spec = RingSpec(profile=name, width_mm=2.4, thickness_mm=1.7,
                                setting="none", size_value=7.0)
                g = build_shank(spec, sections=48, section_pts=20)
                self.assertTrue(K.is_valid(g.shape))
                self.assertEqual(K.solid_count(g.shape), 1)
                self.assertTrue(K.is_closed(g.shape))
                self.assertGreater(g.volume_mm3, 20)

    def test_knife_edge_is_thinner_than_flat(self):
        flat = build_shank(RingSpec(profile="flat", setting="none"), sections=32)
        knife = build_shank(RingSpec(profile="knife_edge", setting="none"), sections=32)
        self.assertLess(knife.volume_mm3, flat.volume_mm3 * 0.6)

    def test_width_and_thickness_control_solid_extents(self):
        spec = RingSpec(profile="flat", width_mm=3.0, thickness_mm=2.0, setting="none")
        g = build_shank(spec, sections=48)
        lo, hi = K.bounding_box(g.shape)
        assert_close(hi[2] - lo[2], 3.0, rel=2e-3)          # axial width == Z extent
        d = 2 * (spec.resolved_inner_diameter() / 2 + 2.0)
        assert_close(hi[0] - lo[0], d, rel=5e-3)

    def test_inner_diameter_matches_requested_ring_size(self):
        for us in (4.0, 6.0, 7.0, 9.0, 11.0):
            with self.subTest(us=us):
                spec = RingSpec(size_system="us", size_value=us, profile="flat",
                                setting="none")
                g = build_shank(spec, sections=96, section_pts=24)
                m = K.tessellate(g.shape, 0.01, 0.2)
                want = spec.resolved_inner_diameter()
                # vertices on the inner cylinder -> radius = want/2 exactly
                v = m.vertices
                r = np.hypot(v[:, 0], v[:, 1])
                measured_inner_d = 2 * np.percentile(r, 0.5)
                assert_close(measured_inner_d, want, abs_=0.02,
                             msg=f"US {us} inner diameter")

    def test_taper_is_monotonic_around_the_band(self):
        """With taper, the section narrows continuously from top to bottom."""
        spec = RingSpec(profile="flat", width_mm=3.0, taper=0.4, setting="none")
        g = build_shank(spec, sections=96)
        widths = []
        for deg in (0, 45, 90, 135, 180):
            theta = math.radians(deg)
            widths.append(g.width_fn(theta))
        # theta = 0 is the top of the ring
        self.assertAlmostEqual(widths[0], 3.0, places=6)
        self.assertAlmostEqual(widths[-1], 3.0 * 0.6, places=6)
        for a, b in zip(widths, widths[1:]):
            self.assertGreaterEqual(a + 1e-9, b)

    def test_delta_radius_resize_keeps_section(self):
        spec = RingSpec(profile="flat", width_mm=2.4, thickness_mm=1.7, setting="none")
        a = build_shank(spec, sections=64)
        b = build_shank(spec, sections=64, delta_radius=0.4)
        assert_close(b.volume_mm3 - a.volume_mm3,
                     2 * math.pi * 0.4 * (2.4 * 1.7), rel=0.06,
                     msg="volume added by a radial resize")


class TestRingAssembly(unittest.TestCase):
    def test_solitaire_has_all_expected_parts(self):
        asm = build_ring(RingSpec(setting="four_prong"), sections=48)
        names = {p.name for p in asm.parts}
        self.assertIn("shank", names)
        self.assertIn("center_stone", names)
        self.assertEqual(len([n for n in names if n.startswith("prong_")]), 4)

    def test_six_prong_variant(self):
        asm = build_ring(RingSpec(setting="six_prong"), sections=48)
        self.assertEqual(len([p for p in asm.parts if p.kind == "prong"]), 6)

    def test_stone_sits_above_the_shank_and_is_centred(self):
        asm = build_ring(RingSpec(setting="four_prong", size_value=7.0), sections=48)
        shank = asm.get("shank").mesh
        stone = asm.get("center_stone").mesh
        s_lo, s_hi = shank.bounds()
        t_lo, t_hi = stone.bounds()
        self.assertGreater(t_lo[1], s_hi[1] - 0.1)      # stone is above the band
        # laterally centred, sitting on the band's top
        assert_close((t_lo[0] + t_hi[0]) / 2, 0.0, abs_=0.02)
        assert_close((t_lo[2] + t_hi[2]) / 2, 0.0, abs_=0.02)

    def test_no_metal_stone_interference(self):
        """The centre stone must not intersect the metal."""
        from core.geometry import validate as V
        asm = build_ring(RingSpec(setting="four_prong"), sections=48)
        stone = asm.get("center_stone").mesh
        prong = asm.get("prong_1").mesh
        out = V.interference_volume(stone, prong)
        self.assertTrue(out["ok"])
        self.assertLess(out["interference_volume_mm3"], 0.05,
                        f"stone/prong interference: {out}")

    def test_bezel_variant_builds(self):
        asm = build_ring(RingSpec(setting="bezel"), sections=48)
        self.assertIsNotNone(asm.get("bezel"))

    def test_unsupported_setting_none_builds_plain_band(self):
        asm = build_ring(RingSpec(setting="none"), sections=48)
        self.assertEqual(len(asm.parts), 1)

    def test_milgrain_adds_real_geometry(self):
        plain = build_ring(RingSpec(setting="none", milgrain=False), sections=48)
        mil = build_ring(RingSpec(setting="none", milgrain=True), sections=48)
        self.assertIsNotNone(mil.get("milgrain"))
        self.assertGreater(mil.get("milgrain").mesh.tri_count, 1000)

    def test_invalid_profile_raises(self):
        with self.assertRaises(ValueError):
            build_shank(RingSpec(profile="hexagonal_dream"), sections=16)


class TestResize(unittest.TestCase):
    def test_resize_does_not_scale_the_stone(self):
        spec = RingSpec(setting="four_prong", size_value=6.0,
                        stone_diameter_mm=6.5)
        asm6, report = resize_ring(spec, 9.0, sections=48)
        self.assertTrue(report["stone_geometry_unchanged"], report)
        self.assertAlmostEqual(report["stone_signature_before"][1],
                               report["stone_signature_after"][1], places=5)
        # the stone must not grow: same diameter before and after
        stone = asm6.get("center_stone").mesh
        dims = stone.dimensions()
        assert_close(dims[0], 6.5, abs_=0.01)

    def test_resize_changes_the_inner_diameter(self):
        spec = RingSpec(setting="none", size_value=5.0)
        asm, report = resize_ring(spec, 10.0, sections=64)
        want = ring_sizes.size_from_us(10.0).inner_diameter_mm
        v = asm.get("shank").mesh.vertices
        r = np.hypot(v[:, 0], v[:, 1])
        assert_close(2 * np.percentile(r, 0.5), want, abs_=0.03)

    def test_resize_reports_size_delta(self):
        spec = RingSpec(setting="none", size_value=7.0)
        _, rep = resize_ring(spec, 8.0, sections=32)
        d = rep["target_size"]["inner_diameter_mm"] - rep["source_size"]["inner_diameter_mm"]
        assert_close(rep["radius_delta_mm"], d / 2, rel=1e-6)
        self.assertEqual(rep["warnings"], [])

    def test_resize_warns_for_large_jumps(self):
        _, rep = resize_ring(RingSpec(setting="none", size_value=4.0), 13.0, sections=32)
        self.assertTrue(rep["warnings"], "a 9-size jump must be flagged for review")

    def test_size_family_is_monotonic(self):
        fam = size_family(RingSpec(setting="none"), [5, 6, 7, 8, 9], sections=32)
        vols = [f["volume_mm3"] for f in fam]
        self.assertEqual(vols, sorted(vols))
        self.assertEqual(len(fam), 5)


if __name__ == "__main__":
    unittest.main()
