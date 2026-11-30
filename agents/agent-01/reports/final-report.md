# JEWELFORGE INDUSTRIAL — Final Report (Agent 01)

**Agent:** agent-01 · **Round:** 1 (independent) · **Branch:** `arena/20d84028-3djewelry`
**Repository:** https://github.com/1mustafaakbari1-crypto/3djewelry
**Implementation:** `/implementations/agent-01/jewelforge/`
**Date:** 2026-11-30 (UTC)

---

## A. Executive summary

JEWELFORGE INDUSTRIAL is a complete, working jewelry CAD + reconstruction +
validation + export system built from scratch in Python (geometry kernel,
parametric builders, sizing, materials DB, physics estimates, manufacturing
profiles, software renderer, FastAPI server) with a vendored Three.js web
viewer. Every acceptance path was exercised end-to-end against a live server:

- **38/38 pytest tests pass** (1 honest skip: `trillion` cut not implemented).
- **29/29 benchmarks pass** (`benchmarks/results.json`, categories A–R).
- **Live E2E:** create → generate solitaire (7 components, watertight, gate 2)
  → validate PASSED (per-component + metal-union strict) → physics (4.123 g,
  collisions passed) → manufacturing 5/5 profiles → resize US6.5→US9 with
  `scale_factor=1.0` and stone preserved → export **STL/OBJ+MTL/GLB/GLTF/3MF/
  STEP all verified** → 4-view render → download 200.

No fake renders, no invented measurements, no placeholder buttons. Features
that are approximate or incomplete are labeled as such throughout.

## B. Research & sources

Key research recorded in `/knowledge/research/`:

- **Ring size tables** (US/UK/EU/Ø/circ) from four published charts —
  `knowledge/research/ring-size-tables.md`. Library provenance flags
  MEASURED vs INFERRED per row.
- **Formlabs / castable manufacturing parameters** (0.75 mm reliable ring
  wall, 0.5 mm near-stone, Grey V5 matrix, True Cast 0.5–5 mm, Castable Wax
  shells 0.7 mm, filigree 0.3 mm) — `knowledge/research/formlabs-casting-params.md`.
- **Round brilliant** 57-facet inventory; Tolkowsky 53%/34.5°/40.75°/61.6%;
  GIA Excellent table 54–58%, depth 59–62.5% —
  `knowledge/research/brilliant-proportions.md`.
- **Validation physics** (watertight = every edge in exactly 2 faces; ray-cast
  min wall) — `knowledge/validation/validation-recipe.md`.
- Comparable open-source architecture (`JuanGaljoen/castable`: build123d +
  Pydantic + trimesh gate + Three.js + STEP/STL) informed our gate design.
- MatrixGold/Rhino research: parametric history re-generates gem spacing on
  resize — we implement the same principle (rebuild, never scale).

## C. Architecture

Decision 001 (`coordination/decisions/001-agent01-architecture.md`):

| Layer | Choice |
|---|---|
| Mesh kernel | trimesh 5.2.2 + manifold3d 3.5.5 (exact booleans) |
| B-rep / STEP | cadquery 2.8.0 / OCP 7.9.3 + in-process libGL stub |
| Server | FastAPI + uvicorn, 25 routes, port 8400 |
| Viewer | Three.js 0.170.0 vendored (1.5 MB, no CDN) |
| Reconstruction | classical CV (Otsu, silhouette, visual hull) — no DL weights |
| Physics | closed-form estimates (no FEA — documented gap) |

Package layout: `jewelforge/{core,cad,sizing,materials,validation,physics,
manufacturing,reconstruction,export,render,pipeline.py,server/}` +
`web/` + `tests/` + `benchmarks/`.

## D. Geometry kernel

- `core/mesh.py`: lathe, tube_along_polyline, manifold3d
  union/difference/intersection, transform, stats, ray-cast min wall.
- Invariants (learned the hard way, recorded in
  `knowledge/failed-experiments/agent-01-dead-ends.md`):
  outward normals required; never `merge_vertices()` on boolean output;
  no r=0 lathe poles; touch_tol 0.06 mm for tri-tri boolean remnants.
- Verified: comfort-fit band Ø17.35 → watertight, volume≈ analytic 2π·R·A
  within 5%; boolean union of overlapping annuli watertight single body.

## E. Parametric CAD

- **Rings:** plain band (comfort/flat/D-shank), solitaire (prong/bezel,
  cathedral option, accent pave), basket/bezel settings, stone seats,
  shoulder bridges (structural — E2E found the metal union disconnected
  without them; fixed by landing the basket on the shoulders + 4 bridge
  tubes).
- **Gemstones:** 12+ cuts (round_brilliant, princess, emerald, oval, pear,
  marquise, cushion, radiant, heart, asscher, baguette…); brilliant built
  from Tolkowsky proportions, watertight, depth/diameter verified ±0.08 of
  0.616.
- **Jewelry families:** chain (cable/figaro/box/disc), earrings (PAIRS),
  pendant (bail), bracelet (bangle/cuff/link) — all watertight in E2E.
- Builder facts: chain step = link_length·0.62 alternating 90°; figaro
  3 round + 1 elongated ×1.9; box link = 4 cyl + 4 spheres; earrings
  ±14 mm X; pendant bail major = size·0.14.

## F. Reconstruction (image → 3D)

- `analyze_image`: Otsu background/foreground, silhouette bbox, aspect,
  dominant colors, `suggested_category` + confidence. Verified on synthetic
  ring photo (fg 8.9%, category=ring, conf 1.0).
- `extract_silhouette`, `silhouette_to_mesh` (boundary trace → extrude):
  full Moore-contour rewrite fixed the 5-point failure; output watertight
  (1128 f in verification, H2 benchmark passes).
- `visual_hull`: classical Laurentini voxel intersection from N silhouettes
  (documented: cannot recover concavities; mesh extraction is a separate
  step). H3 benchmark: voxels filled + sane bbox.
- **Limitation:** single-view extrusion is a coarse relief stand-in, not a
  metric reconstruction; multi-view hull needs calibrated relative poses.

## G. Sizing & resize (no uniform scaling)

- Full US/UK/EU table with provenance; conversions (circ↔Ø, EU, UK).
- `resize_solitaire` / `resize_plain_band`: **rebuild shank parametrically**
  at the new inner diameter; head/stone/prongs/accent dimensions preserved.
  `ResizeResult.scale_factor_applied` MUST be 1.0 (guard verified in tests
  and benchmark B1). Stone volume delta < 1%.
- Range guard: target Ø 8–40 mm; INFERRED sizes must fall in US 1–20 —
  otherwise ValueError (found: US 0/-3/30 were silently accepted before).
- Family generation (B2): sizes 5–9 all scale 1.0, diameters monotonic.

## H. Materials database

- 13 metals (density, hardness, f0 RGB, roughness, provenance) + 12
  gemstones (RI, hardness, dispersion; F0 from `((n-1)/(n+1))²`) + cut
  catalog. Served at `GET /api/materials`.
- Material optics are approximations (Schlick F0, per-metal roughness) —
  flagged APPROXIMATE in code comments.

## I. Validation & repair

- Checks: watertight, winding, volume, broken faces, extents, components,
  self-intersection (Möller tri-tri), wall thickness (ray-cast **p10**).
- **p10 not absolute min** — absolute min was polluted by comfort-fit edge
  normals (1.8 mm wall → 0.17 mm rays) and adjacent-face hits (0.007 mm);
  filters: facing sign `dot(n_hit,dir)>0.2`, adjacency skip, 0.05 mm floor.
- Self-intersection touch_tol **0.06 mm** (prong↔seat girdle remnants
  measured 0.052 mm after manifold union; real defects ≥0.15 mm).
- Repair loop: hole-fill ≤12 edges → revalidate (`run_validation_stage`).
- **Server validate endpoint:** per-component strict + metal-union strict
  (castable pattern must be 1 body) + combined relaxed (multi-material by
  design). E2E: `passed=True`, metal_union `passed=True`.

## J. Physics / engineering estimates

- `compute_mass_properties`: geometric integration × DB density. E2E
  solitaire: **4.123 g** (18k gold), COM recorded; benchmark 1.5–12 g band.
- `component_collisions`: stone↔metal <2 mm³ → `setting_contact`, else
  `collision`. E2E: passed, 5 setting contacts.
- Closed-form `prong_deflection_estimate` (cantilever) and
  `band_hoop_stress_estimate` — **APPROXIMATE, no FEA; requires
  engineering review** (documented gap in Decision 001).

## K. Manufacturing profiles

- 5 profiles: castable_resin_lost_wax, direct_metal_print, cnc,
  traditional_casting, wax_milling_bench.
- Every limit carries `{value, unit, source, source_version, confidence}`.
- Honest sourcing: castable profile has **7 sourced / 0 unverified**
  (Formlabs + castable repo); others are 0 sourced / 4–5
  `configurable_unverified` — counts exposed in `GET /api/profiles`.
- E2E: all 5 profiles assessed `passed=True` on the solitaire pattern.

## L. Export system

| Format | Method | Verification |
|---|---|---|
| STL | trimesh binary | reload, face count |
| OBJ+MTL | trimesh + color MTL | reload |
| GLB | glTF 2.0 + PBR material | reload + material present |
| GLTF | glTF 2.0 JSON | schema checks |
| 3MF | OPC zip (python stdlib + lxml reload) | reload via trimesh |
| **STEP** | **B-rep rebuilt from same parametric spec** (`export/brep.py`) | OCC reimport, solid volume 188 mm³ (solitaire) / 337 mm³ (band) |

- STEP lesson: mesh soup → B-rep is lossy; we rebuild from the spec and
  record the traceable link. CadQuery revolve must use XY profile (radius,
  height) about the **Y axis** — XZ-about-Z yields zero-volume solids in
  this OCP build. Duplicate polyline points break OCC edge building.
- All exports carry sha256; deterministic bytes (benchmark P1).
- E2E: `stl=Y, obj=Y, glb=Y, gltf=Y, 3mf=Y, STEP=Y`.

## M. Web application (Three.js viewer)

- `web/index.html` + `style.css` + `app.js`: 5-step workflow panel
  (upload → analyze → generate → validate/physics/mfg → export/render),
  toolbar (views, wireframe, bbox, section clip, screenshot).
- Viewer: PMREM RoomEnvironment IBL, key/fill/rim + softbox planes, PBR
  metal/gem material table (F0 from DB), GLB/OBJ/STL loaders, drag-drop.
- All buttons wired to `/api/*`; static assets verified 200 (index 7.7 KB,
  app.js 23 KB, three.module.js 1.31 MB vendored).
- Screenshot verification of the software renderer (4 views, PNG >1 KB)
  and server render endpoint (4 views written under `data/renders/`).

## N. Tests

`tests/test_pipeline.py` — **38 passed, 1 skipped** (trillion cut not in
catalog — honest skip, not a failure):

- units/sizing roundtrips + documented table values + monotonicity
- lathe/boolean/tube watertight & volume assertions
- all catalog cuts build; princess square footprint; brilliant proportions
- solitaire 7 components watertight + **metal union connected** (regression)
- resize no-scale + stone preserved + range guard raises
- jewelry families watertight (chain×4, earrings pair, pendant, bracelet)
- validation catches degenerate / accepts good; repair runs
- mass band 1.5–12 g; setting_contact classification; prong/hoop estimates
- manufacturing citations; export roundtrips; STEP volume reimport
- render PNG; image analyze; silhouette extrusion; visual hull
- gate ladder 0–5 honesty; finalize_gate never fakes approval;
  ProjectRecord save/load

## O. Benchmarks (categories A–R)

`benchmarks/run_benchmarks.py` → `benchmarks/results.json`:
**29/29 passed.** Coverage: A geometry integrity · B resize fidelity ·
C validation/repair · D export+STEP · E materials/cuts · F physics ·
G manufacturing · H reconstruction · I render · J API/E2E · K gate honesty ·
L performance · N web assets · O size standards · P hash traceability ·
Q no-placeholder scan · R all-categories smoke.

Selected measured numbers: band build ≈0.09 s mean; validation ≈0.2 s
(no self-int); STEP B-rep ≈2 s; render 4 views ≈3.1 s; E2E HTTP workflow
≈44 s (dominated by per-component self-intersection on ~11k faces).

## P. Limitations, gaps & honest status

**INCOMPLETE / APPROXIMATE / REQUIRES ENGINEERING REVIEW:**

1. **No FEA** — prong deflection & hoop stress are closed-form only.
   REQUIRES ENGINEERING REVIEW before any load-bearing claim.
2. **STEP is spec-rebuilt, not mesh-converted** — non-ring categories have
   no B-rep builder yet (documented gap in export response).
3. **Accent stone seats** are surface-mounted (no milling seats) — noted
   INCOMPLETE in component assumptions.
4. **Reconstruction** is classical CV: single-view extrusion is a coarse
   relief; visual hull needs calibrated views; no metric scale from a
   single unknown-length photo (known_length/reference_box supported).
5. **Material optics** are Schlick approximations, not measured BRDFs.
6. **Manufacturing profiles** other than castable-resin carry
   `configurable_unverified` limits (0 sourced) — visible in API.
7. **Software renderer** is a z-buffer rasterizer (no GI/SSR) — preview
   quality, not marketing render.
8. **`trillion` cut** not implemented (test skips honestly).
9. **Gate 5** requires explicit human review — the system never
   auto-approves; `approval_status` stays `draft` /
   `requires_engineering_review` without a reviewer.
10. **Resize family at scale** is sequential rebuild (no cached family
    tree); acceptable at current sizes.

**Workspace:** 16 MB total (target <80 MB ✓). Venv lives outside the repo
(`/home/user/.venvs/jf`). Three.js vendored (1.5 MB) — no node_modules in
git. No large models committed.

---

### Acceptance checklist (live E2E, 2026-11-30)

| Step | Result |
|---|---|
| create project | JF-5C6B4DE79B |
| generate ring | gate 2, 7 comps, watertight |
| validate | **passed** (per-component + metal union) |
| physics | 4.123 g, collisions passed |
| manufacturing | 5/5 profiles passed |
| resize US6.5→US9 | Ø16.92→18.89, scale 1.0, stone 7.0→7.0 |
| export 6 formats | **ALL verified** (incl. STEP reimport 188 mm³) |
| render | 4 views |
| download | GLB 208 KB, HTTP 200 |
| pytest | 38 passed / 1 skipped |
| benchmarks | 29/29 passed |
