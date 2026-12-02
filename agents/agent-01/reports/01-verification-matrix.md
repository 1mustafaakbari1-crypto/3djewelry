# Verification matrix — every claimed capability and its actual evidence

Rule: a capability with no reproduce line is not claimed.

| # | Capability | Evidence | Reproduce | Status |
|---|---|---|---|---|
| 1 | Real B-rep solids, not meshes | STEP round-trip re-read, volume compared | `benchmarks --only F` | MEASURED |
| 2 | Valid watertight band geometry | `check_mesh`, `BRepCheck_Analyzer` | `tests.test_ring` | MEASURED |
| 3 | Pierced shield, one B-rep body | `solid_count == 1`, `brep_valid true`, 496 mm3 | API job `2dcf11892e2f` | MEASURED |
| 4 | Apertures really open (not skin) | **28/28 open, 0 blocked** (35/35 in the reference job) | `verify_openings` in every report | MEASURED |
| 4b | Tessellated mesh is watertight | **FAILS** - 10281 edges, non-manifold present | `validation.mesh` in the report | **NOT MET** (DEF-009) |
| 5 | Castable web rule | pitch >= opening + web, columns dropped and logged | `tests.test_filigree` | MEASURED |
| 6 | Wall thickness definition | medial-axis spheres vs known slabs; **20 % high at 0.6 mm, 1.5 % at 2.4 mm** | `--only H` | MEASURED, limited (DEF-006) |
| 7 | Ring-size accuracy | max error 0.0453 mm, mean 0.0228 mm over US 3-13 | `--only A` | MEASURED |
| 8 | Gemstone mass model | 6.5 mm brilliant -> 0.2052 ct vs 0.2577 trade | `--only C` | MEASURED, 20 % low |
| 9 | Mass / COM / inertia | cube + sphere vs analytic | `--only G` | MEASURED |
| 10 | Metal mass 22K for the reference | 9.3 g computed from B-rep volume x density (reference job) | API report | MEASURED |
| 11 | Interference detection (metal vs stone) | boolean intersection volumes per stone | `tests.test_ring` | MEASURED |
| 12 | Manufacturing gating | 8 profiles, cited limits, unverified flagged | `--only I`, `--only M` | MEASURED |
| 13 | Invalid designs rejected | 5/5 raise `SpecError` with a message | `--only N`, `tests.test_spec_validation` | MEASURED |
| 14 | Five release levels | level + failed rules in every report | API `/report` | MEASURED |
| 15 | Human approval always required | L5 status `requires_review`, cannot be set by code | API report | MEASURED |
| 16 | Export verification | STL/STEP/3MF/OBJ/GLB re-read, volume compared | `--only F` | MEASURED |
| 17 | PBR materials in GLB | `metallicFactor 1.0`, `roughness 0.35`, gold base | GLB JSON parse | MEASURED |
| 18 | Live 3D viewer | three.js r169, orbit, section, wireframe | browser preview | OBSERVED |
| 19 | Live report UI | 25 ids wired, `node --check` clean, all assets 200 | browser preview | OBSERVED |
| 19b | API routes resolve in the right order | report/verify/file/mount order asserted | `tests/test_api_routes.py` | MEASURED |
| 20 | Image -> model | measured prior + parametric model | `/api/analyze`, ADR-003 | PARTIAL |
| 21 | Traceability | sha256 manifest per job, tool versions | `core/project/store.py` | MEASURED |
| 22 | Reproducibility | two runs -> **byte-identical STL** (same sha256) | `--only Q` | MEASURED |
| 22b | Invalid spec is a user error, not a crash | both `SpecError` types map to a rejected job | `test_api_routes` | MEASURED |
| 23 | Prong solitaire as one solid | — | DEF-001 | **NOT MET** |
| 24 | Shrinkage compensation | — | not implemented | **NOT MET** |
| 25 | Full photo reconstruction | — | not implemented | **NOT MET** |
| 26 | Wall p01 monotone in wall thickness | 0.845 / 0.778 / 0.580 mm for 0.9/1.0/1.2 mm | `--only M` | **NOT MET** (DEF-006) |
| 27 | Volume monotone in quality | fine quality reports 5.88 mm3 | `--only O` | **NOT MET** (DEF-007) |
| 28 | Trinity: 3 linked bands, mutually orthogonal | axes on all 3 world axes, boxes interlace | `tests.test_iconic` | MEASURED |
| 29 | Forever band width is exact | 6.000 mm on the mesh (1e-3) | `tests.test_iconic` | MEASURED |
| 30 | B.zero1 rims are ONE solid after the inscription | `solid_count == 1` | `tests.test_iconic` | MEASURED |
| 31 | Gallery exports verified | **12/12** files (3 rings x 4 formats) re-read | `benchmarks/build_gallery.py` | MEASURED |
| 32 | Helix swept by pipe shell | **NO** — truncates to 1/100 length | DEF-012 | **NOT MET** (worked around) |

## What "OBSERVED" means here

Rows 18-19 were verified by HTTP: every asset returns 200, the GLB parses, every
DOM id referenced by `app.js` exists in `index.html`, and `node --check` passes.
A browser screenshot could not be produced because the headless-Chromium download
fails in this sandbox - that limitation is stated rather than worked around with
a fabricated screenshot.

## The three rows that are honestly not met

23, 24 and 25 are listed in the same table as the passes because a matrix that
only lists wins is marketing. See `logs/01-known-defects.md` and
`decisions/ADR-003-image-to-model.md`.
