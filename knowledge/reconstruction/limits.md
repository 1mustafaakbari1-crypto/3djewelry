# Photograph reconstruction: what can and cannot be measured

## Measurable from a single frontal photograph (with a scale reference)
- outer silhouette width and height (2D, projected) — `OBSERVED`, ±1.8 % on a
  known-truth render, worse with perspective and lens distortion;
- band width, shank thickness in the image plane — `OBSERVED`;
- ring category (band / solitaire / halo / eternity / signet / chain / hoop) —
  `INFERRED`, with a confidence score;
- stone count and apparent size in the image plane — `INFERRED`.

## Not measurable
- anything behind the visible surface: inner diameter when the ring is not seen
  face-on, prong geometry, pavilion depth, gallery height, hidden stones;
- true 3D dimensions without a known scale (a supplied ring size, a coin, a
  caliper reading) — without one, the system reports `scale: UNKNOWN` and gives
  ratios only.

## Scale handling
`analyse()` accepts `ring_size_us`, `ring_size_iso`, `known_inner_mm` or
`known_outer_mm`. With a scale, inner/outer diameters become `OBSERVED` with the
stated error; without it, everything stays `UNKNOWN` and `to_ring_spec()` refuses
to invent millimetres.

## Why no neural depth or photogrammetry
- No pretrained weights are permitted in the repository, and no verified
  evaluation set exists for jewellery-specific depth estimation.
- Polished metal is a mirror: view-dependent highlights break photometric
  consistency; transparent stones refract. SfM fails or produces noise.
- Multi-view is supported only as repeated silhouette measurement, which can
  refine the outer profile but cannot recover hidden surfaces.

## Segmentation quality is reported, not assumed
`segmentation_quality` returns the fraction of the mask touching the border, the
number of components and a 0–1 score. Below 0.5 the pipeline recommends a new
photograph rather than returning a confident wrong measurement.
