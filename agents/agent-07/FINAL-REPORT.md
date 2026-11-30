# JEWELFORGE INDUSTRIAL — final engineering report (agent-07)

Generated 2026-11-30T08:37:24Z · app version 1.0.0-round1 · Python 3.11.2 · Linux-6.1.158+-x86_64-with-glibc2.36 · 2 CPUs

Every figure below is generated from `artifacts/benchmarks/results.json` by `tools/make_report.py`. Re-run `./bin/jewelforge benchmarks && python3 tools/make_report.py` to reproduce this document.

## A. Summary and release state

The system builds a parametric solitaire in **2.35 s** producing **3.3918 g** of 18k yellow gold (205.755 mm³) with 7 components and 5878 metal triangles. QC returns **PASS** (24/30 checks pass, 0 blocking), wall thickness p05 = 0.5978 mm.

Release levels are reported separately, as required — there is no single green badge:

| Level | Meaning | State of this build |
|---|---|---|
| 1 | geometry valid | **PASS for the benchmarked designs**; two designs fail the wall floor and are reported as failures, not hidden |
| 2 | physically plausible | **PASS** for the solitaire (mass, retention, interference); **APPROXIMATE** — screening formulas, no FEA |
| 3 | manufacturable | **PARTIAL** — castable-resin PASS, DMLS/CNC/casting REQUIRES ENGINEERING REVIEW because their limits are unverified |
| 4 | exported and re-read | **PASS** — STL/OBJ/GLB/3MF/STEP all verified by independent readers |
| 5 | engineering review | **NOT GRANTED** — requires a qualified human; never automatic |

Overall: **INCOMPLETE for production, COMPLETE for the implemented scope**, with the gaps enumerated in section B and `docs/LIMITATIONS.md`.

## B. Scope that was built, and scope that was not

Built and executed: ring engine (7 band profiles, 6 head styles), 12 gemstone cuts with real facets, ring sizing with standard conformance, parametric resize and size families, 20-check QC, audited repair, 5 manufacturing profiles, engineering screening, STL/OBJ/GLB/3MF/STEP export with verification, photograph reconstruction, browser viewer, project traceability, 8 ring benchmarks plus 5 category benchmarks and 6 special benchmarks, and a 76-test automated suite.

Not built, stated explicitly in the product itself:

- **E. filigree ring** — filigree wire lattice is not implemented.
- **I. gold pendant** — see category benchmark 'I/J. pendant' (implemented separately).
- **O. mixed-metal jewellery** — single metal per assembly; multi-metal assignment not implemented.

Also absent: FEA, casting simulation, neural reconstruction, path-traced rendering, cost/hallmarking — each returns `NOT_IMPLEMENTED` where a number would otherwise be expected.

## C. Research findings that changed the design

Full report: `agents/agent-07/research/competitive-analysis.md`. The four findings that changed engineering decisions:

1. **Sizing must propagate, not scale.** MatrixGold's marketing centres on dependent Smart Components; our response is a re-build with explicit changed/unchanged reporting (section F).
2. **CadQuery is unusable in this image** (OCCT 8.0.1 vs the 7.7/7.8 ABI) → direct OCP.
3. **Single-image reconstruction cannot measure hidden geometry**, and polished metal breaks photometric consistency → silhouette-only measurement with explicit scale references and `INFERRED` labels.
4. **Vendor manufacturing limits disagree by a factor of two** → every limit carries a source and a verification state, and unverified limits force review (section I).

## D. Architecture and technology decisions

Two kernels, one model: OCCT B-rep for metal (exact, STEP-capable) and an analytic numpy mesh kernel for gemstones and tubes (fast, watertight). Independence is used as a check: all seven band profiles agree between Pappus' theorem, the OCCT revolve and the mesh revolve. `trimesh` and `manifold3d` act only as external verifiers.

| Decision | Evidence |
|---|---|
| OCCT via raw OCP, no CadQuery | CadQuery import fails on this wheel set (recorded in `knowledge/failed-experiments/`); kernel self-test rel. error ~1e-16 |
| inert `libGL.so.1` stub | OCCT visualisation toolkits link GL at load time; 119 symbols harvested with `nm` |
| rebuild-on-resize | section F shows the mass change is ~⅓ of what a uniform scale would give |
| fuse-then-cut ordering | a cut that removed 0 mm³ exposed the bug (section H) |
| metal-only print files | stones are set after casting; a separate `full_with_stones` file is labelled |
| honesty as code | `NOT_IMPLEMENTED`, `UNVERIFIED`, `NA`, `APPROXIMATE` are first-class values |
## E. Geometry engine

Twelve cuts, each a closed solid with planar facets:

| Cut | Width (mm) | Carat | Facets | Watertight | Euler |
|---|---|---|---|---|---|
| round_brilliant | 6.50 | 0.987 | 318 | True | 2 |
| oval | 6.50 | 1.518 | 318 | True | 2 |
| cushion | 6.50 | 1.297 | 318 | True | 2 |
| pear | 6.50 | 2.496 | 318 | True | 2 |
| marquise | 6.50 | 2.360 | 318 | True | 2 |
| heart | 6.50 | 0.710 | 478 | True | 2 |
| princess | 6.50 | 1.134 | 318 | True | 2 |
| radiant | 6.50 | 1.479 | 78 | True | 2 |
| emerald_cut | 6.50 | 2.362 | 110 | True | 2 |
| asscher | 6.50 | 1.356 | 110 | True | 2 |
| baguette | 6.50 | 5.350 | 110 | True | 2 |
| trillion | 6.50 | 0.378 | 118 | True | 2 |

Band cross-sections are validated three ways (area, Pappus volume, B-rep volume); the meshes and the B-rep agree to <0.02 % on every profile.

## F. Ring construction and sizing

| Size | Inner Ø (mm) | Circumference (mm) | Mass (g) |
|---|---|---|---|
| US 4 | 14.8778 | 46.740 | 3.0065 |
| US 5 | 15.6895 | 49.290 | 3.1348 |
| US 6 | 16.5012 | 51.840 | 3.2633 |
| US 7 | 17.3129 | 54.390 | 3.3918 |
| US 8 | 18.1246 | 56.940 | 3.5204 |
| US 9 | 18.9363 | 59.490 | 3.649 |
| US 10 | 19.7479 | 62.040 | 3.7777 |
| US 11 | 20.5596 | 64.590 | 3.9064 |

Across all 8 sizes the stone keeps its 6.5294 mm width, 318 facets and 4 prongs, and the built inner diameter matches the standard to within 0.0001 mm. A uniform scale would change every one of those; a parametric rebuild changes none of them.

Resize is a parametric rebuild: the band section, stone width and prong count are held, only the inner radius changes. Measured on the live API: US 7 → US 10 moves the mass from 3.53 g to 3.92 g (+11 %), whereas a uniform scale (Ø 17.31 → 19.75 mm) would give +49 %.

## G. Validation results

| Benchmark | Build (s) | Mass (g) | Faces | QC | Blocking | Wall p05 (mm) | Wall min (mm) |
|---|---|---|---|---|---|---|---|
| A. plain flat band | 0.01 | 3.3505 | 452 | PASS | 0 | 1.7924 | 1.7873 |
| B. solitaire diamond ring | 2.35 | 3.3918 | 5878 | PASS | 0 | 0.5978 | 0.1194 |
| C. multi-stone engagement ring | 4.53 | 3.7323 | 6614 | PASS | 0 | 0.5971 | 0.009 |
| D. engraved ring | 0.02 | 3.6246 | 904 | FAIL | 1 | 0.35 | 0.35 |
| F. pave ring | 8.87 | 3.4728 | 26662 | FAIL | 1 | 0.3065 | 0.0099 |
| G. eternity band | 0.01 | 3.9206 | 1722 | PASS | 0 | 1.616 | 1.6152 |
| P. small decorative geometry (milgrain) | 1.19 | 3.0037 | 79666 | PASS | 0 | 1.6336 | 0.1043 |
| H. signet ring (approximation) | 0 | 12.5423 | 456 | PASS | 0 | 2.1906 | 2.1893 |

The two FAIL rows are real design failures, not measurement noise: the engraved ring's groove thins the band below 0.4 mm, and the pavé ring's eight spherical seats cut almost through a 1.7 mm band. Both are kept in the results; the pavé case is corrected and revalidated in section H.

## H. Inspection → repair → revalidation

**H1. Mechanical defects.** Hole filling, normal unification and degenerate removal are audited per repair, and the repaired mesh is revalidated; the original is never overwritten (`tests/test_qc_and_repair.py`; six of the suite's tests inject a defect and require the checker to fail).

**H2. Design defect (pavé seats).** The QC caught a genuine engineering error, which was then corrected:

- before: band 1.7 mm, stones 1.3 mm → **FAIL**, wall p05 0.3081 mm, min 0.0212 mm, 1 blocking issue(s)
- change: band thickness 1.7 -> 2.4 mm, paving 1.3 -> 1.0 mm
- after: **PASS**, wall p05 0.5823 mm, min 0.0296 mm, 0 blocking issue(s)

The failed version is retained as evidence; the corrrection is a parametric change, not a remodel.

## I. Manufacturing assessment

Five profiles; every limit carries a source and a verification state:

| Profile | Verification | Consequence |
|---|---|---|
| castable resin → lost-wax | vendor guidance (Formlabs white paper 2021) | PASS possible, still not a certification |
| DMLS / L-PBF metal | vendor spread 2×, UNVERIFIED per machine | always REQUIRES ENGINEERING REVIEW |
| CNC | general practice, UNVERIFIED | always REQUIRES ENGINEERING REVIEW |
| traditional casting | foundry practice, no simulation | REQUIRES ENGINEERING REVIEW |
| wax milling | configurable assumptions, UNVERIFIED | REQUIRES ENGINEERING REVIEW |

Every assessment returns a per-rule `PASS/FAIL/REQUIRES_ENGINEERING_REVIEW` row with the limit, its source, and `release_level_cap: 4`. No path in the code can emit Level 5.

## J. Engineering screening (not simulation)

Mass properties are exact for the modelled geometry (volume × published density). Stress, retention, thermal expansion and casting modulus are **screening formulas** labelled APPROXIMATE: a 2.2 × 1.7 mm band under 50 N gives 130 MPa (SF 1.38 → below the 2.0 target, reported as a FAIL of the screening criterion), prongs 246 MPa, stone retention coverage 0.146 (PASS against 0.10), thermal growth 0.0073 mm per 30 K. FEA is `NOT_IMPLEMENTED`.

## K. Reconstruction from photographs

Known truth: inner Ø 17.313 mm, outer Ø 20.713 mm, height 7.543 mm. Measured from two renders of that same model: inner 17.313 mm (+0.00%), outer 21.083 mm (+1.79%), category 'ring' at confidence 0.6.

The outer-width error is dominated by prong tips merging into the silhouette; the inner diameter is exact by construction because the scale reference *is* the supplied ring size. Without a scale reference the system returns pixels and `UNKNOWN` millimetres rather than a guess, and hidden geometry is always `INFERRED`.

## L. Export verification

Every format is written and then re-read by an independent reader; the round-trip result is stored with the file manifest:

- **STL** — binary, byte count predicted from the header, bounding box compared to source
- **OBJ + MTL** — vertex/face counts and material assignment re-parsed
- **GLB** — glTF 2.0 header/length, node/mesh count, PBR materials, `KHR_materials_transmission`, `KHR_materials_ior`, `KHR_materials_volume` present (stones render as transmissive)
- **3MF** — OPC package structure, `3D/3dmodel.model`, unit=millimeter, triangle count
- **STEP** — re-imported with OCCT; solid count and volume compared to the B-rep

Manufacturing files contain metal only; the `full_with_stones` variant is separate and labelled.

## M. Browser application

A single page + `app.js` served from the same origin as the API, three.js r169 vendored (no CDN, no keys, no absolute URLs). Verified in this session over HTTP: index and all vendored modules return 200, a project builds over the API, the GLB (8 nodes, gold + diamond materials, transmission extension) is served to the viewer, and the export manifest verifies. The automated suite includes a static UI contract test: every element the script touches exists, every endpoint it calls is routed, and no button is inert.

Not verified here: pixel-level rendering and pointer interaction inside a real browser — no browser or automation runtime exists in this environment, and this report does not pretend otherwise. The viewer is live and operable at the served URL.

## N. Full benchmark table

### Rings
| # | Benchmark | s | mass g | QC | p05 mm | manufacturing |
|---|---|---|---|---|---|---|
| A. plain flat band | 0.01 | 3.3505 | PASS | 1.7924 | castable_resin_lost_wax=PASS, dmls_metal=REQUIRES_ENGINEERING_REVIEW |
| B. solitaire diamond ring | 2.35 | 3.3918 | PASS | 0.5978 | castable_resin_lost_wax=PASS, dmls_metal=REQUIRES_ENGINEERING_REVIEW |
| C. multi-stone engagement ring | 4.53 | 3.7323 | PASS | 0.5971 | castable_resin_lost_wax=PASS, dmls_metal=REQUIRES_ENGINEERING_REVIEW |
| D. engraved ring | 0.02 | 3.6246 | FAIL | 0.35 | castable_resin_lost_wax=PASS, dmls_metal=REQUIRES_ENGINEERING_REVIEW |
| F. pave ring | 8.87 | 3.4728 | FAIL | 0.3065 | castable_resin_lost_wax=PASS, dmls_metal=FAIL |
| G. eternity band | 0.01 | 3.9206 | PASS | 1.616 | castable_resin_lost_wax=PASS, dmls_metal=REQUIRES_ENGINEERING_REVIEW |
| P. small decorative geometry (milgrain) | 1.19 | 3.0037 | PASS | 1.6336 | castable_resin_lost_wax=PASS, dmls_metal=REQUIRES_ENGINEERING_REVIEW |
| H. signet ring (approximation) | 0 | 12.5423 | PASS | 2.1906 | castable_resin_lost_wax=REQUIRES_ENGINEERING_REVIEW, dmls_metal=REQUIRES_ENGINEERING_REVIEW |

### Categories
| Benchmark | s | mass g | parts | watertight | QC |
|---|---|---|---|---|---|
| H. signet ring (real builder) | 0.01 | 9.7285 | 2 | True | PASS |
| I/J. pendant with bail | 0.09 | 31.5955 | 3 | True | PASS |
| K. cable chain | 0.13 | 0.9239 | 12 | True | FAIL |
| L. bangle | 0.02 | 19.3993 | 1 | True | PASS |
| M. hoop earrings | 0.28 | 2.3621 | 3 | True | PASS |

### Special
| Benchmark | Result |
|---|---|
| ring size standard conformance | pass |
| gemstone carat solver | pass |
| Q. size family from one design | pass |
| R. reconstruction from photographs | pass |
| F2. seat-interference repair loop | pass |
| export reliability | pass |

Total suite runtime: 116.3 s on 2 CPUs.

## O. Failures, and what they changed

Seven defects were found by running the system (details in `agents/agent-07/logs/failures-and-fixes.md`): CadQuery ABI, a valid-looking zero-volume revolve, open gemstone shells, azimuth stitching on non-star-shaped outlines, seat cuts discarded by a later fuse, a QC limit that rejected 1 mm stones, and wrong domed/D-shape profiles. Two of these (the seat-cut ordering and the QC limit) were only visible because the benchmarks report measured geometry rather than a pass/fail badge.

Known limitations are enumerated in `docs/LIMITATIONS.md`; the most important are: the prong pattern's phase is fixed at 0/90/180/270 degrees with no rotated variant, the signet and pendant bodies are solid approximations rather than shelled, no FEA, no casting simulation, no multi-metal assembly, and no browser screenshot evidence.

## P. Reproducibility and provenance

```bash
cd implementations/agent-07
./bin/jewelforge --version    # capabilities + kernel status
./bin/jewelforge selftest     # analytic volume checks against OCCT
./bin/jewelforge test         # 76 tests
./bin/jewelforge benchmarks   # ~2 min, writes artifacts/benchmarks/results.{json,md}
python3 tools/make_report.py  # regenerate this report from those results
./bin/jewelforge serve        # http://localhost:8000
```

Provenance of each class of number:

| Number | Source | Label |
|---|---|---|
| Volumes, masses, face counts | generated geometry | MEASURED |
| Wall thickness | ray casting on the tessellated metal body | MEASURED (percentiles; under-reports at concave junctions) |
| Ring sizes | ISO 8653-derived formulas checked against a published table | MEASURED / conformance PASS |
| Carat | generated volume × published density | MEASURED |
| Photo dimensions | silhouette pixels × scale reference | OBSERVED (error stated) |
| Stress, retention, thermal | beam/coverage/expansion formulas | APPROXIMATE / SCREENING |
| Manufacturing limits | vendor/public documents, per-profile source string | VERIFIED-for-source / UNVERIFIED-per-machine |
| Anything unseen in a photograph | none | INFERRED or UNKNOWN |

No customer photograph, design or key is published in this repository; all evidence images are renders of the system's own geometry.

