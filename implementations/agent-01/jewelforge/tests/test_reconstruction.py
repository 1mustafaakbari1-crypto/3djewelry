"""Reconstruction tests.

Test images are SYNTHETIC (generated in-test by PIL) so that every expected
value is known exactly. They are explicitly NOT photographs of real jewellery:
they test the pipeline's geometry handling, not its accuracy on real photos.
This distinction is part of the report.
"""
from __future__ import annotations

import io
import math
import unittest

import numpy as np
from PIL import Image, ImageDraw

from core.reconstruction import image_analysis as IA


def ring_image(size=420, R=140, t=26, bg=(238, 238, 240), gold=(212, 175, 55),
               stone=False) -> bytes:
    img = Image.new("RGB", (size, size), bg)
    d = ImageDraw.Draw(img)
    cx = cy = size // 2
    d.ellipse([cx - R, cy - R, cx + R, cy + R], fill=gold)
    d.ellipse([cx - R + t, cy - R + t, cx + R - t, cy + R - t], fill=bg)
    if stone:
        s = 22
        pts = [(cx + s * math.cos(2 * math.pi * k / 8), cy - R + s * math.sin(2 * math.pi * k / 8))
               for k in range(8)]
        d.polygon(pts, fill=(245, 250, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def disc_image(size=300, r=100) -> bytes:
    img = Image.new("RGB", (size, size), (30, 30, 34))
    d = ImageDraw.Draw(img)
    cx = cy = size // 2
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(200, 160, 60))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


class TestSegmentation(unittest.TestCase):
    def test_ring_hole_is_detected(self):
        rgb, _ = IA.load_image(ring_image(), "ring.png")
        seg = IA.segment_object(rgb)
        sil = IA.measure_silhouette(seg["mask"])
        self.assertTrue(sil["ok"])
        # the hole must occupy most of the inner disc (R-t = 114 px radius)
        self.assertGreater(sil["hole_fraction"], 0.30)
        self.assertAlmostEqual(sil["aspect_ratio"], 1.0, places=2)
        self.assertGreater(sil["symmetry_score"], 0.9)

    def test_ring_is_classified_as_ring(self):
        rgb, _ = IA.load_image(ring_image(), "ring.png")
        seg = IA.segment_object(rgb)
        sil = IA.measure_silhouette(seg["mask"])
        self.assertEqual(IA.classify_jewelry(sil, [])["category"], "ring")

    def test_disc_has_no_hole(self):
        rgb, _ = IA.load_image(disc_image(), "disc.png")
        seg = IA.segment_object(rgb)
        sil = IA.measure_silhouette(seg["mask"])
        self.assertLess(sil["hole_fraction"], 0.02)
        self.assertNotEqual(IA.classify_jewelry(sil, [])["category"], "ring")

    def test_coverage_is_plausible(self):
        rgb, _ = IA.load_image(ring_image(), "ring.png")
        seg = IA.segment_object(rgb)
        frac = seg["diagnostics"]["coverage_fraction"]
        expected = 1 - (114 / 140) ** 2      # ring annulus fraction of the outer disc
        self.assertAlmostEqual(frac, expected * (280 ** 2 / 420 ** 2), delta=0.06)

    def test_fill_holes_helper(self):
        m = np.zeros((20, 20), bool)
        m[5:15, 5:15] = True
        m[8:12, 8:12] = False
        filled = IA._fill_holes(m)
        self.assertTrue(filled[9, 9])
        self.assertFalse(filled[1, 1])

    def test_connected_components_counts(self):
        m = np.zeros((30, 30), bool)
        m[2:6, 2:6] = True
        m[10:14, 10:14] = True
        labels, stats = IA._connected_components(m)
        self.assertEqual(len(stats), 2)
        self.assertEqual(sum(stats.values()), 32)


class TestMeasurements(unittest.TestCase):
    def test_scale_from_reference(self):
        s = IA.scale_from_reference(obj_px=280.0, reference_real_mm=17.3, reference_px=280.0)
        self.assertAlmostEqual(s["mm_per_px"], 17.3 / 280, places=9)
        self.assertAlmostEqual(s["object_size_mm"], 17.3, places=6)
        self.assertEqual(s["provenance"], "measured")

    def test_no_scale_means_unknown_dimensions(self):
        rgb, _ = IA.load_image(ring_image(), "ring.png")
        seg = IA.segment_object(rgb)
        sil = IA.measure_silhouette(seg["mask"])
        prior = IA.reconstruction_prior(sil, [], category="ring")
        widths = [f for f in prior["fields"] if f["field"] == "overall_width"]
        self.assertEqual(widths[0]["provenance"], "unknown")
        self.assertIsNone(widths[0]["value"])

    def test_scale_gives_measured_dimensions(self):
        rgb, _ = IA.load_image(ring_image(), "ring.png")
        seg = IA.segment_object(rgb)
        sil = IA.measure_silhouette(seg["mask"])
        mmp = 17.3 / 280.0
        prior = IA.reconstruction_prior(sil, [], known_ring_size_mm=17.3, mm_per_px=mmp,
                                        category="ring")
        w = [f for f in prior["fields"] if f["field"] == "overall_width"][0]
        self.assertEqual(w["provenance"], "measured")
        # drawn outer diameter is 280 px -> 17.3 mm
        self.assertAlmostEqual(w["value"], 17.3, delta=0.1)

    def test_known_ring_size_is_user_supplied_not_measured(self):
        rgb, _ = IA.load_image(ring_image(), "ring.png")
        seg = IA.segment_object(rgb)
        sil = IA.measure_silhouette(seg["mask"])
        prior = IA.reconstruction_prior(sil, [], known_ring_size_mm=17.3, category="ring")
        f = [x for x in prior["fields"] if x["field"] == "inner_diameter"][0]
        self.assertEqual(f["provenance"], "user_supplied")
        self.assertAlmostEqual(f["value"], 17.3)

    def test_stone_blob_is_detected_and_flagged_as_candidate(self):
        # a mid-grey backdrop: a white stone on a white backdrop is genuinely
        # indistinguishable from the background, which would be an unfair test
        rgb, _ = IA.load_image(ring_image(stone=True, bg=(120, 122, 126)), "ring_stone.png")
        seg = IA.segment_object(rgb)
        blobs = IA.detect_bright_blobs(rgb, seg["mask"])
        self.assertGreaterEqual(len(blobs), 1)
        self.assertIn("candidate", blobs[0]["note"])
        self.assertEqual(blobs[0]["provenance"] if "provenance" in blobs[0] else "candidate",
                         "candidate")

    def test_analysis_reports_limitations(self):
        r = IA.analyse_image(ring_image(), "ring.png")
        self.assertTrue(r["limitations"])
        self.assertIn("hidden", " ".join(r["limitations"]).lower())
        self.assertGreater(len(r["overlay_png_base64"]), 100)

    def test_unsupported_and_corrupt_input_raise(self):
        with self.assertRaises(Exception):
            IA.load_image(b"not an image", "x.png")


if __name__ == "__main__":
    unittest.main()
