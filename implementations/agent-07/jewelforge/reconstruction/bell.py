#!/usr/bin/env python3
"""Silhouette measurement for bell (openwork) rings.

Deliberately narrow: it measures what a silhouette actually contains and refuses
to invent the rest. Output is JSON so the numbers can be quoted and re-checked.

Measured
  * the gold silhouette (largest connected gold component),
  * its principal axis (PCA) - the long axis of the piece in the image,
  * the extents along / across that axis,
  * the bell aspect ratio (bell_length / bell_across) - the one scale-free
    proportion this construction actually needs,
  * the shank thickness in pixels (from a distance transform of the mask).

NOT measured
  * millimetres (needs a scale reference), inner diameter, wall thickness,
    the 3D stand-off of the boss, or anything behind the visible surface.
"""
from __future__ import annotations
import json, sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage


def gold_mask(rgb: np.ndarray) -> np.ndarray:
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    mx = np.max(rgb, axis=-1)
    mn = np.min(rgb, axis=-1)
    sat = np.where(mx > 1e-6, (mx - mn) / np.maximum(mx, 1e-6), 0.0)
    # warm hue: red dominant, and either saturated or bright
    hue_ok = (r >= g) & (g >= b) & ((r - b) > 0.10)
    return hue_ok & (sat > 0.18) & (mx > 0.22)


def largest(mask: np.ndarray) -> np.ndarray:
    lbl, n = ndimage.label(ndimage.binary_closing(mask, np.ones((3, 3))))
    if n == 0:
        raise ValueError("no candidate region")
    sizes = ndimage.sum(mask, lbl, range(1, n + 1))
    keep = int(np.argmax(sizes)) + 1
    out = lbl == keep
    return ndimage.binary_fill_holes(ndimage.binary_closing(out, np.ones((5, 5))))


def measure(path: str) -> dict:
    rgb = np.asarray(Image.open(path).convert("RGB"), dtype=float) / 255.0
    h, w = rgb.shape[:2]
    raw_gold = gold_mask(rgb)   # no closing: closing would seal the piercings
    filled = largest(raw_gold)
    mask = filled
    ys, xs = np.nonzero(mask)
    pts = np.stack([xs, ys], axis=1).astype(float)
    centre = pts.mean(axis=0)
    cov = np.cov((pts - centre).T)
    evals, evecs = np.linalg.eigh(cov)
    axis = evecs[:, np.argmax(evals)]                 # long axis (image coords)
    across = np.array([-axis[1], axis[0]])
    a = (pts - centre) @ axis
    c = (pts - centre) @ across
    length_px = float(a.max() - a.min())
    across_px = float(c.max() - c.min())

    # thickness map: 2 x distance transform gives local width of the metal
    dist = ndimage.distance_transform_edt(mask)
    width_map = 2.0 * dist

    # the bell is the fat end, the shank the thin strip: split by local width
    widths = width_map[ys, xs]
    thin = widths <= np.percentile(widths, 35)
    # shank = thin pixels far along the long axis on the narrow side
    side = np.sign(a - np.median(a))
    shank_sel = thin & (np.abs(a) > 0.35 * np.abs(a).max())
    shank_px = float(np.median(widths[shank_sel])) if shank_sel.sum() > 50 else float("nan")

    # bell = the large connected mass excluding the shank strip
    bell_sel = ~shank_sel
    if bell_sel.sum() > 200:
        bell_a = a[bell_sel]
        bell_c = c[bell_sel]
        bell_len = float(bell_a.max() - bell_a.min())
        bell_across = float(bell_c.max() - bell_c.min())
    else:
        bell_len, bell_across = length_px, across_px

    return {
        "image": path,
        "image_px": [int(w), int(h)],
        "gold_fraction": round(float(mask.mean()), 4),
        "silhouette_bbox_px": [int(xs.max() - xs.min()), int(ys.max() - ys.min())],
        "principal_axis": [round(float(axis[0]), 4), round(float(axis[1]), 4)],
        "principal_angle_deg": round(float(np.degrees(np.arctan2(axis[1], axis[0]))), 2),
        "length_px": round(length_px, 1),
        "across_px": round(across_px, 1),
        "bell_length_px": round(bell_len, 1),
        "bell_across_px": round(bell_across, 1),
        "bell_aspect": round(bell_len / max(bell_across, 1e-6), 3),
        "shank_width_px": None if np.isnan(shank_px) else round(shank_px, 2),
        # openness: fraction of the projected silhouette that is NOT metal. This is
        # the one number that can be compared directly with a render of the model.
        "openness": round(float(1.0 - raw_gold.sum() / max(filled.sum(), 1)), 4),
        "provenance": {
            "measured": ["silhouette extents", "principal axis", "aspect ratio",
                         "shank width in pixels", "openness (metal-free fraction of "
                         "the projected silhouette)"],
            "unknown": ["millimetres (no scale reference in the image)",
                        "inner diameter", "wall thickness", "hole pattern geometry",
                        "anything behind the visible surface"],
            "note": ("The bell is seen at an oblique angle, so the projected extents "
                     "are lower bounds on the true 3D dimensions; the aspect ratio is "
                     "the only proportion used downstream."),
        },
    }


if __name__ == "__main__":
    src = sys.argv[1] if len(sys.argv) > 1 else "/tmp/arena-coding-uploads/image-1.png"
    print(json.dumps(measure(src), indent=2))
