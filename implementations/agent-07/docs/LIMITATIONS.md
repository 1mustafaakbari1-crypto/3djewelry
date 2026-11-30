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

## Openwork veil family (photo → pierced bell)
- **Only the bell aspect ratio comes from the photograph.** The photo is an oblique
  view of a curved, partly self-occluded object: the measurement yields silhouette
  area, principal axis, gold fraction and the bell's aspect ratio (1.311). Wall
  thickness, rib width, hole count, hood span, accent size and the invisible back
  half are **declared choices**, listed as `from_declared_assumption` in the
  derivation record. The palm side of the bell is `INFERRED`.
- **Openness does not match the photo, and is not tuned to.** Measured openness of
  the photograph is 0.1157 (gold-mask fraction, shaded 2D projection); the same
  metric on a rendered front view of the model is 0.30–0.35. Openness from a single
  shaded image is view- and lighting-dependent, so forcing the numbers together
  would tune geometry to a projection artefact. The mismatch is recorded in
  `conversion_report.json.openness_comparison` as a declared limitation.
- **Openings are cut as prisms, not cast fillets.** The opening walls meet the
  shell at a sharp edge. A cast piece would want a 0.1–0.2 mm edge break; the
  builder does not add one (no chamfer/fillet on the boolean edges yet). This is
  called out in the manufacturing verdict as a review item, not hidden.
- **The paper-thin look in renders is partly see-through.** Where the near and far
  wall openings align, the far wall is visible through the near openings (CPU
  renderer, no ambient occlusion). Verified as a render effect: all 126 openings
  are open along their cutter axes, the body is one closed component.
- **STEP is refused for the veil body.** Its B-rep is sewn from the mesh (no
  analytic surface), so 63 502 faces would produce a ~166 MB STEP. The export
  manifest records the refusal and points at 3MF/STL. A true analytic STEP needs a
  NURBS surface model of the pierced shell, which this system does not build.
- **Pavé, engraving and stone setting are not available on the veil.** It is a
  pierced sheet family with an optional accent boss; it is not a setting.
