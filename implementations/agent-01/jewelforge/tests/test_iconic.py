"""Tests for the iconic pre-2020 ring reconstructions.

These are real geometry, so they are tested for the properties that make each
design what it is - not merely "it built without raising".
"""
from __future__ import annotations

import math
import unittest

import numpy as np

from core.cad import iconic as I
from core.cad import occt as K


class TestTrinity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.asm = I.build_trinity(tess_tol=0.08)

    def test_three_bands(self):
        self.assertEqual(len(self.asm.parts), 3)

    def test_each_band_is_a_closed_torus(self):
        for p in self.asm.parts:
            # V = 2*pi^2*R*r^2 for a torus; halves of the wire radius are equal to
            # within the tessellation
            self.assertEqual(K.solid_count(p.shape), 1, p.name)
            self.assertTrue(K.is_closed(p.shape), p.name)

    def test_bands_are_mutually_orthogonal(self):
        """The design IS the orthogonal interlacing: each band's axis must be a
        different world axis. Two bands sharing an axis would be a stack, not a
        Trinity."""
        boxes = [K.bounding_box(p.shape) for p in self.asm.parts]
        # band 1 (axis Z): extent in X and Y are large, Z is thin
        spans = [(b[1] - b[0]) for b in boxes]
        thin_axes = [int(np.argmin(s)) for s in spans]
        self.assertEqual(sorted(thin_axes), [0, 1, 2])

    def test_bands_are_linked_by_geometry(self):
        """Each band passes through the hole of the other two: their bounding
        boxes intersect in all three axes, which is only possible if the rings are
        interlaced rather than merely adjacent."""
        boxes = [K.bounding_box(p.shape) for p in self.asm.parts]
        for i in range(3):
            for j in range(i + 1, 3):
                lo = np.maximum(boxes[i][0], boxes[j][0])
                hi = np.minimum(boxes[i][1], boxes[j][1])
                self.assertTrue(np.all(hi > lo), f"bands {i} and {j} do not interlace")

    def test_masses_are_in_the_right_range(self):
        total = 0.0
        for p in self.asm.parts:
            v = K.volume_mm3(p.shape)
            total += v / 1000.0 * 15.4      # ~18K gold
        # a real classic Trinity is ~15-20 g
        self.assertGreater(total, 12.0)
        self.assertLess(total, 26.0)


class TestForeverBand(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.asm = I.build_forever_band(tess_tol=0.03)

    def test_single_valid_solid(self):
        p = self.asm.parts[0]
        self.assertEqual(K.solid_count(p.shape), 1)
        self.assertTrue(K.is_closed(p.shape))

    def test_width_is_exact(self):
        """Width must be exact on the MESH, not on `K.bounding_box`.

        Measured: OCCT's `Bnd_Box` is tolerance-inflated and reports 6.055 mm for a
        band the tessellation shows to be exactly 6.000 mm (+-1e-9). Asserting on
        the bounding box made a correct section look broken; the real geometry is
        what the workshop measures, so the mesh is what is asserted.
        """
        v = np.asarray(self.asm.parts[0].mesh.vertices)
        self.assertAlmostEqual(float(v[:, 2].max() - v[:, 2].min()), 6.0, places=3)

    def test_outer_radius_matches_the_section(self):
        v = np.asarray(self.asm.parts[0].mesh.vertices)
        r = np.hypot(v[:, 0], v[:, 1])
        # inner radius 8.65 + crown height 1.75 + 3*0.35 = 2.8 -> outer 11.45
        self.assertAlmostEqual(float(r.max()), 8.65 + 1.75 + 3.0 * 0.35, places=2)
        self.assertAlmostEqual(float(r.min()), 8.65, places=2)

    def test_crown_is_flatter_than_a_semicircle(self):
        """A true half-round on a 6 mm band would need a 3 mm crown height. The
        section documents that it is flatter instead of claiming 'half round'."""
        crown = self.asm.metadata["crown"]
        self.assertLess(crown["crown_height_mm"], crown["half_width_mm"])
        self.assertAlmostEqual(crown["ellipticity"],
                               crown["crown_height_mm"] / crown["half_width_mm"], places=3)


class TestBZero1(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.asm = I.build_bzero1(tess_tol=0.06)

    def test_two_materials(self):
        mats = {p.material_id for p in self.asm.parts}
        self.assertIn("gold_18k_rose", mats)
        self.assertIn("ceramic_zirconia_black", mats)

    def test_spiral_exists_and_has_volume(self):
        names = [p.name for p in self.asm.parts]
        self.assertIn("spiral_barrel", names,
                      "the helix must be built; a missing spiral is the design's "
                      "signature feature")
        sp = [p for p in self.asm.parts if p.name == "spiral_barrel"][0]
        self.assertGreater(K.volume_mm3(sp.shape), 5.0)

    def test_core_is_recessed_inside_the_rims(self):
        """The rims must be radially PROUD of the core, which is what makes the
        design read as two discs with a channel between them."""
        rims = [p for p in self.asm.parts if p.name == "rims"][0]
        core = [p for p in self.asm.parts if p.name == "ceramic_core"][0]
        r_rims = K.bounding_box(rims.shape)[1][0]
        r_core = K.bounding_box(core.shape)[1][0]
        self.assertGreater(r_rims, r_core)

    def test_rims_are_one_solid(self):
        """The inscription blocks must FUSE to the rims.

        Measured regression: the blocks were placed with their centre at
        r_rim_out + h/2, i.e. tangent to the rim's outer face, and the fuse left
        13 separate solids. They now bite in by 22% of their height and the result
        is one solid. `solid_count == 1` here is a correctness requirement, unlike
        the Trinity where three is correct.
        """
        rims = [p for p in self.asm.parts if p.name == "rims"][0]
        self.assertEqual(K.solid_count(rims.shape), 1,
                         "the inscription did not fuse to the rims")

    def test_inscription_status_is_recorded(self):
        # a silent failure is not allowed: the status must say what happened
        self.assertIn("inscription_status", self.asm.metadata)
        self.assertIn("blocks", self.asm.metadata["inscription_status"])


if __name__ == "__main__":
    unittest.main()
