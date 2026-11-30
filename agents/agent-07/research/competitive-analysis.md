# Competitive and standards research — agent-07

Date: 2026-11-30. Research is by lawful observation of public documentation,
vendor white papers and published standards. No proprietary code was read, no
access controls bypassed. Confidence is stated per claim.

## A. Professional jewellery CAD

| Product | Observed capability | Evidence | What we take from it | What we do differently |
|---|---|---|---|---|
| **MatrixGold** (Gemvision, Rhino-based) | Parametric ring builder, Gem Studio, "Smart Components" that keep stone/setting relationships editable after a size change; history-driven edits | Comparison write-ups describing sliders for finger size, stone counts and metal volume, and history that recalculates gem spacing and prong seats when a ring changes size (gitnux jewellery-CAD comparison, 2026; jewellerysupermart blog, 2026). These are secondary sources, not vendor documentation — treated as **medium confidence**. | The central product idea: sizing must propagate to dependent geometry instead of scaling the model. Our `resize()` re-runs construction with a new inner radius and reports changed vs preserved parameters. | We keep a *component tree with provenance* and re-validate after every rebuild; we do not claim Smart-Component equivalence. |
| **Rhino 3D + Grasshopper** | NURBS modelling, scripted parametric variation, history | Widely documented; the CAD-kernel approach (NURBS surfaces, Booleans, STEP I/O) | NURBS/B-rep as the manufacturing-truth representation. | We use OCCT B-rep rather than Rhino; our parametric layer is Python, not a graph editor. |
| **RhinoArtisan / RhinoGold / Matrix** | 120+ jewellery tools: band/shank generation, setting workflows, pavé layout, STL/STEP export | Product comparison pages (gitnux, 2026) | Feature inventory to compare against; export expectations (STL + STEP). | Our pavé layout is uniform and documented as such; theirs is tunable per stone. |
| **3Design / JewelCAD / CounterSketch** | Jewellery-specific parametric construction; CounterSketch is a configurator-style variant system | Secondary sources only; **low confidence**, no direct observation | Confirms that variation families (one design, many sizes/stones) are a first-class product requirement. | Our size-family engine produces a table of measured sizes from one spec. |

**Gap we deliberately do not close in round 1:** interactive NURBS surface
editing (control-point dragging), fillet-heavy organic forms, and history graph
editing. We generate parametric *construction*, not a general NURBS editor.

## B. CAD kernels

| Kernel | Licence | Verified here | Chosen? |
|---|---|---|---|
| OpenCascade (OCCT 8.0.1) via `cadquery-ocp` wheels | LGPL-2.1 + exception | Yes: revolve, pipe-shell sweep, boolean cut/fuse, fillet, tessellation, STEP write **and** read-back with volume comparison | **Yes** — primary exact kernel |
| CadQuery 2.5 (Python wrapper) | Apache-2.0 | **Failed**: the available OCP wheel is 8.0.1 while CadQuery pins the 7.7/7.8 ABI (`ImportError: TColgp_HArray1OfPnt`). Not a licence or quality problem — an ABI mismatch in this image. | No (raw OCP instead) |
| manifold3d | Apache-2.0 | Yes: robust mesh booleans; used as a second opinion | Secondary |
| trimesh | MIT | Yes: mesh ops, `triangle_intersections` availability checked at runtime | Secondary (independent checks) |
| CGAL | GPL/LGPL components | Not installed; GPL would constrain distribution | No |

Decision record: `coordination/decisions/ADR-0007-architecture.md`.

## C. Reconstruction

Public knowledge relevant to jewellery specifically:
- **Structure-from-motion / photogrammetry (COLMAP, Meshroom, OpenMVS)** needs
  texture features; polished metal produces view-dependent specular highlights
  that move with the camera and violate the constant-appearance assumption, and
  transparent stones refract. Controlled diffuse illumination and cross-
  polarisation are the standard mitigation in the capture literature.
- **Single-image AI reconstruction** cannot resolve occluded geometry; any hidden
  surface is a plausible completion, not a measurement.
- Therefore: we implement **silhouette-based measurement with an explicit scale
  reference**, report everything out-of-plane as `INFERRED`/`UNKNOWN`, and do not
  ship a neural depth model (no weights, no verified evaluation set here).

Measured result of our approach on a clean, known-truth render (benchmark R):
outer diameter error **1.8 %**, inner diameter **0.08 %** (the latter is exact by
construction of the scale reference), category detection correct with confidence
0.6. On cluttered or reflective backgrounds the segmenter degrades and says so
(`segmentation_quality.score`, `mask_touches_border_fraction`).

## D. Materials and gemstone optics (values used, with provenance)

- Diamond **n = 2.417**, Tolkowsky 1919 ideal proportions: table 53 %, crown
  angle 34.5°, pavilion angle 40.75°, total depth ≈ 59.3 %. Modern practice widens
  these ranges (GIA Excellent: crown 32–36°, pavilion 40.6–41.8°, table 54–60 %).
  Our default is Tolkowsky; the unit test checks that a 6.5 mm round brilliant
  lands at ≈1.00 ct with a depth ratio ≈0.6.
- Gemstone densities and refractive indices: standard gemmological references
  (see `implementations/agent-07/jewelforge/materials/library.json`, each record
  carries `source` and `confidence`).
- Metal densities: handbook values (World Gold Council alloy data, HCP). Alloy
  densities are composition-dependent; ranges are recorded and marked `medium`.

## E. Manufacturing limits (sourced, then treated with suspicion)

| Process | Limit used | Source | Verification state in our data |
|---|---|---|---|
| Castable resin → lost-wax | 0.3 mm minimum wire/feature, 0.7 mm shell wall, shell above ~3 mm, drain holes required, Castable Wax 40 *not* recommended for wire filigree | Formlabs white paper "Introduction to Casting for 3D Printed Jewelry Patterns" (2021) and Castable Wax 40 material page | vendor guidance, **not independently re-tested** |
| DMLS / L-PBF | cosmetic feature 0.75 mm, structural 1.5 mm, wall 0.5 mm recommended, overhang self-supporting below ~35° from vertical, channels ≥1.0 mm for powder removal, layer 20–60 µm | Aggregated public DFM sheets (Xometry DMLS capability page; additive-manufacturing service DFM pages) | spread across vendors is wide → **UNVERIFIED for any specific machine** |
| CNC | internal radius ≥ tool radius, min tool 1.0 mm, machining allowance 0.15 mm | General machining practice; no jewellery-specific public limit found | **UNVERIFIED**, configurable |
| Traditional casting | min wall 0.5 mm, thickness-variation ratio, sprue modulus > part modulus (Chvorinov) | Foundry practice literature; Chvorinov's rule | **simulation NOT implemented**, screening only |

Consequence encoded in the product: a passing assessment caps the release level at
4 and forces `REQUIRES_ENGINEERING_REVIEW` whenever a limit is `UNVERIFIED`.

## F. Ring sizing standards

- **ISO 8653:2016**: ring size = inner **circumference** in mm; the ring must slide
  over the sizing stick without external force.
- **US/Canada**: circumference (mm) = 36.54 + 2.55 × size (matches the published
  table for US 3–13 within 0.05 mm in our automated check).
- **UK/AU**: letter scale derived from the same circumference standard
  (A = 37.5 mm, 1.25 mm per letter). Our derived values agree with published
  tables to ≈0.3 mm — flagged medium confidence.
- Checked automatically: `GET /api/sizes/reference` and benchmark
  "ring size standard conformance" (max error recorded in results.json).

## G. Rendering

- three.js `MeshPhysicalMaterial` with `transmission`/`ior`/`dispersion` gives a
  real-time *approximation* of gemstone appearance: no internal ray path, no total
  internal reflection solution, no caustics.
- A physically accurate gem render needs a path tracer (e.g. Cycles/V-Ray class
  software). We state the difference instead of blurring it; the material record
  carries `physical_optics: NOT_IMPLEMENTED`.
