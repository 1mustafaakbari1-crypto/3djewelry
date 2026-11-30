# JEWELFORGE benchmark results

agent `agent-07` · app 1.0.0-round1 · 2026-11-30T08:37:24Z · python 3.11.2

## Ring benchmarks (categories A-H, P)

| benchmark | build s | components | metal mm³ | mass g | watertight | QC | wall p05 mm | casting | DMLS |
|---|---|---|---|---|---|---|---|---|---|
| A. plain flat band | 0.01 | 1 | 215.925 | 3.3505 | True | PASS (14/16) | 1.7924 | PASS | REQUIRES_ENGINEERING_REVIEW |
| B. solitaire diamond ring | 2.35 | 7 | 205.755 | 3.3918 | True | PASS (24/30) | 0.5978 | PASS | REQUIRES_ENGINEERING_REVIEW |
| C. multi-stone engagement ring | 4.53 | 17 | 214.819 | 3.7323 | True | PASS (48/56) | 0.5971 | PASS | REQUIRES_ENGINEERING_REVIEW |
| D. engraved ring | 0.02 | 2 | 233.599 | 3.6246 | True | FAIL (11/16) | 0.35 | PASS | REQUIRES_ENGINEERING_REVIEW |
| F. pave ring | 8.87 | 39 | 212.332 | 3.4728 | True | FAIL (119/134) | 0.3065 | PASS | FAIL |
| G. eternity band | 0.01 | 1 | 252.811 | 3.9206 | True | PASS (14/16) | 1.616 | PASS | REQUIRES_ENGINEERING_REVIEW |
| P. small decorative geometry (milgrain) | 1.19 | 2 | 193.646 | 3.0037 | True | PASS (12/16) | 1.6336 | PASS | REQUIRES_ENGINEERING_REVIEW |
| H. signet ring (approximation) | 0.0 | 1 | 808.307 | 12.5423 | True | PASS (14/16) | 2.1906 | REQUIRES_ENGINEERING_REVIEW | REQUIRES_ENGINEERING_REVIEW |

## Category benchmarks

| benchmark | status | components | mass g | watertight | QC | note |
|---|---|---|---|---|---|---|
| H. signet ring (real builder) | MEASURED | 2 | 9.7285 | True | PASS | round plaque face approximation |
| I/J. pendant with bail | MEASURED | 3 | 31.5955 | True | PASS | solid body (not shelled) |
| K. cable chain | MEASURED | 12 | 0.9239 | True | FAIL | cable links only |
| L. bangle | MEASURED | 1 | 19.3993 | True | PASS | open arc, clasp not modelled |
| M. hoop earrings | MEASURED | 3 | 2.3621 | True | PASS | closed torus + post |

## Special benchmarks

### ring size standard conformance — pass: **True**

- max ring-size error vs published table: 0.085 mm (tolerance 0.15 mm)

### gemstone carat solver — pass: **True**

| target ct | width mm | achieved ct | depth ratio | facets |
|---|---|---|---|---|
| 0.25 | 4.042 | 0.25 | 0.629 | 318 |
| 0.5 | 5.142 | 0.5 | 0.622 | 318 |
| 1.0 | 6.529 | 1.0 | 0.615 | 318 |
| 2.0 | 8.258 | 2.0 | 0.612 | 318 |

### Q. size family from one design — pass: **True**

- max inner-diameter error: 5e-05 mm
- stone size preserved in every size: True
| US | target Ø | built Ø | error mm | stone mm | prongs | mass g |
|---|---|---|---|---|---|---|
| 4 | 14.8778 | 14.8778 | -0.0 | 6.5294 | 4 | 3.0065 |
| 5 | 15.6895 | 15.6895 | 1e-05 | 6.5294 | 4 | 3.1348 |
| 6 | 16.5012 | 16.5012 | 2e-05 | 6.5294 | 4 | 3.2633 |
| 7 | 17.3129 | 17.3129 | 3e-05 | 6.5294 | 4 | 3.3918 |
| 8 | 18.1246 | 18.1246 | 4e-05 | 6.5294 | 4 | 3.5204 |
| 9 | 18.9363 | 18.9363 | 4e-05 | 6.5294 | 4 | 3.649 |
| 10 | 19.7479 | 19.7479 | -5e-05 | 6.5294 | 4 | 3.7777 |
| 11 | 20.5596 | 20.5596 | -4e-05 | 6.5294 | 4 | 3.9064 |

### R. reconstruction from photographs — pass: **True**

- ground truth: {'inner_diameter_mm': 17.313, 'outer_diameter_mm': 20.713, 'silhouette_height_mm': 7.5427}
- measured: {'outer_width_mm': 21.083, 'outer_height_mm': 24.818, 'inner_diameter_mm': 17.313, 'category': 'ring', 'category_confidence': 0.6, 'hole_roundness': np.float64(1.008)}
- outer diameter error: 1.79 % · inner: 0.0 %

### F2. seat-interference repair loop — pass: **True**

- change: band thickness 1.7 -> 2.4 mm, paving 1.3 -> 1.0 mm
- before: {'spec': {'band_thickness_mm': 1.7, 'pave_stone_mm': 1.3}, 'verdict': 'FAIL', 'wall_p05_mm': 0.3081, 'wall_min_mm': 0.0212, 'blocking': ['wall_thickness: metal: 5th percentile inward ray thickness (min 0.0212 mm, median 1.7003 mm)']}
- after: {'spec': {'band_thickness_mm': 2.4, 'pave_stone_mm': 1.0}, 'verdict': 'PASS', 'wall_p05_mm': 0.5823, 'wall_min_mm': 0.0296, 'blocking': []}

### export reliability — pass: **True**

| format | bytes | verified | details |
|---|---|---|---|
| STL | 301884 | True | `{'triangles': 6036, 'materials': False}` |
| OBJ+MTL | 386817 | True | `{'vertices': 3026, 'faces': 6036, 'mtl_present': True}` |
| GLB | 159944 | True | `{'nodes': 8, 'materials': 2, 'extensions': ['KHR_materials_transmission', 'KHR_materials_ior', 'KHR_materials_volume']}` |
| 3MF | 54453 | True | `{'objects': 6, 'triangles': 6036, 'unit': 'millimeter'}` |
| STEP | 1099827 | True | `{'volume_mm3': 205.517, 'brep_volume_mm3': 205.517, 'valid_after_read': True}` |

## Not implemented (reported, not hidden)

- **E. filigree ring**: filigree wire lattice is not implemented
- **I. gold pendant**: see category benchmark 'I/J. pendant' (implemented separately)
- **O. mixed-metal jewellery**: single metal per assembly; multi-metal assignment not implemented

Total benchmark runtime: 116.3 s
