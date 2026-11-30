# Known limitations (read before believing anything)

This file is the honest counterweight to every claim in the report. If a feature
is missing, it is here, and the code returns `NOT_IMPLEMENTED` rather than a
plausible number.

## Not implemented at all
| Area | Status |
|---|---|
| Filigree / wire lace construction | NOT IMPLEMENTED |
| Stud earrings, drop earrings, brooches, lockets, cufflinks | NOT IMPLEMENTED |
| Link bracelets, box clasps, lobster clasps, hinges | NOT IMPLEMENTED (cable chain exists) |
| Engraving *patterns* (only a single circumferential groove exists) | NOT IMPLEMENTED |
| Multi-metal assemblies (two-tone bands) | NOT IMPLEMENTED (single metal per build) |
| FEA / stress simulation | NOT IMPLEMENTED — screening beam formulas only |
| Casting simulation (fill, solidification, porosity) | NOT IMPLEMENTED — Chvorinov modulus only |
| Neural/photogrammetric 3D reconstruction | NOT IMPLEMENTED — silhouette measurement only |
| Path-traced gem rendering | NOT IMPLEMENTED — raster + PBR viewer |
| Automatic stone-setting toolpath | NOT IMPLEMENTED |
| Cost estimation, hallmarking, compliance documentation | NOT IMPLEMENTED |

## Partial (works, with real caveats)
- **Resize** rebuilds the band and re-places head parts; the prong *tips* keep
  their design positions, so at extreme size changes the prong splay should be
  re-checked visually. Not every style behaves the same: eternity and pavé rings
  need seat re-distribution, which is only recomputed for the band circumference,
  not per-stone.
- **Signet top** is a solid approximation (12.5 g class), not a hollowed,
  wearable-proportioned shank.
- **Pendant** body is solid (31.6 g) — a real pendant must be shelled; the
  benchmark says so instead of pretending it is production-ready.
- **Milgrain** is capped at 90 beads for boolean stability; above that the cap is
  reported in the component metadata.
- **Prong azimuth** is 0/90/180/270° for a four-prong head (measured:
  `prong_0..3` = 0°, 90°, 180°, 270°), i.e. one prong on the 12 o'clock centre
  line and one on each shoulder, with no gap at the front. There is no user
  control for a rotated prong pattern (e.g. 10-2-4-8 o'clock); the phase is fixed
  in the builder. *This entry corrects an earlier draft of this document that
  wrongly stated 45/135/225/315°.*
- **Photograph reconstruction** measures only what the silhouette shows. Hidden
  geometry is `INFERRED`/`UNKNOWN`. Polished metal and transparent stones defeat
  photogrammetry; we do not use it.
- **Wall thickness** uses inward ray casting and under-reports at concave
  junctions, so percentiles (p05) are reported, not just the minimum.
- **Physics** labels every number `APPROXIMATE`/`SCREENING`. A 130 MPa band stress
  at 50 N gives a safety factor of 1.38 — that is a screening result for a
  cantilever beam, not a certification.
- **Materials** are a curated handbook subset. Alloy densities vary by
  composition; ranges are stored. Exotic alloys, plated coatings and treated
  stones are approximated or absent.

## Environment limits
- No GPU: renders are CPU z-buffer (no caustics, no true refraction).
- No browser automation: no automated screenshots; the viewer is verified by
  HTTP + GLB structural checks and must be operated by a human.
- 2 CPUs / 3.8 GB RAM: pavé rings take ~9 s; a full benchmark run is ~2 minutes.
- OCCT 8.0.1 via the `cadquery-ocp-novtk` wheel: CadQuery itself is unusable here
  (ABI), and OCCT needs the GL stub described in ARCHITECTURE.md.

## Validity boundaries
- A passing manufacturing verdict is **not** a certification; Level 5 always
  requires a qualified human.
- Benchmark masses are computed from geometry × published density; they will
  differ from a cast part by shrinkage, finishing loss and alloy variation
  (typically 2–5 %).
- No photograph of a real customer piece is published. All "photographs" in the
  evidence are renders of this system's own geometry.
