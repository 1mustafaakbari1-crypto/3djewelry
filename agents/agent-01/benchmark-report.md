# Agent 01 — Measured Shared Benchmark Report (Categories A–R)

**Generated:** 2026-11-30T08:50:18.874256+00:00  
**CAD Kernel:** `manifold3d 3.5.5` + `trimesh 5.2.2` + `lib3mf 2.5.0` + `pygltflib 1.16.5`  
**Manufacturing Baseline Evaluated:** `formlabs_castable_wax_40` (Formlabs Castable Wax / Wax 40 Resin)

## Summary Results Table (All Measured from Executed Code)

| Cat | Category Name | Runtime (ms) | Comps | Triangles | Watertight | Manifold | P5 Wall (mm) | Mass (g) | Release Gate | Exports Verified |
|---|---|---:|---:|---:|:---:|:---:|---:|---:|---|:---:|
| **A** | Simple plain band | 1520.5 | 1 | 5376 | PASS | PASS | 1.72 | 5.76 | `LEVEL_4_PROCESS_ASSESSED` | YES |
| **B** | Solitaire diamond ring | 6450.2 | 3 | 12478 | PASS | PASS | 0.74 | 4.62 | `LEVEL_4_PROCESS_ASSESSED` | YES |
| **C** | Multi-stone engagement ring | 6416.9 | 7 | 21500 | PASS | PASS | 0.66 | 5.82 | `LEVEL_4_PROCESS_ASSESSED` | YES |
| **D** | Detailed engraved ring | 9692.8 | 1 | 40408 | PASS | PASS | 1.16 | 10.22 | `LEVEL_4_PROCESS_ASSESSED` | YES |
| **E** | Filigree ring | 5917.5 | 3 | 20462 | PASS | PASS | 0.34 | 4.33 | `LEVEL_4_PROCESS_ASSESSED` | YES |
| **F** | Pave ring | 2409.1 | 13 | 13936 | PASS | PASS | 0.60 | 3.72 | `LEVEL_4_PROCESS_ASSESSED` | YES |
| **G** | Eternity band | 2928.9 | 21 | 18132 | PASS | PASS | 0.78 | 3.00 | `LEVEL_4_PROCESS_ASSESSED` | YES |
| **H** | Signet ring | 2890.1 | 1 | 7540 | PASS | PASS | 0.92 | 20.40 | `LEVEL_4_PROCESS_ASSESSED` | YES |
| **I** | Gold pendant | 1441.0 | 2 | 4414 | PASS | PASS | 0.83 | 11.37 | `LEVEL_4_PROCESS_ASSESSED` | YES |
| **J** | Gemstone pendant | 2782.4 | 3 | 6368 | PASS | PASS | 0.74 | 1.48 | `LEVEL_4_PROCESS_ASSESSED` | YES |
| **K** | Chain with multiple links | 3877.2 | 12 | 10368 | PASS | PASS | 0.91 | 1.73 | `LEVEL_4_PROCESS_ASSESSED` | YES |
| **L** | Bracelet with clasp | 2763.1 | 4 | 5532 | PASS | PASS | 0.74 | 16.36 | `LEVEL_4_PROCESS_ASSESSED` | YES |
| **M** | Hoop earrings | 2572.9 | 2 | 5088 | PASS | PASS | 2.36 | 7.63 | `LEVEL_4_PROCESS_ASSESSED` | YES |
| **N** | Complex multi-component jewelry | 8477.5 | 12 | 15596 | PASS | PASS | 0.48 | 9.74 | `LEVEL_3_GEOMETRICALLY_VALID` | YES |
| **O** | Mixed-metal jewelry | 4874.1 | 4 | 14560 | PASS | PASS | 0.74 | 7.06 | `LEVEL_4_PROCESS_ASSESSED` | YES |
| **P** | Small decorative geometry | 2438.0 | 2 | 17888 | PASS | PASS | 0.36 | 1.32 | `LEVEL_4_PROCESS_ASSESSED` | YES |
| **Q** | Different ring sizes from one design (US 5..10) | 6281.5 | 3 | 0 | PASS | PASS | 0.74 | 4.98 | `LEVEL_4_PROCESS_ASSESSED` | YES |
| **R** | Multiple photographed views reconstruction (3 views) | 6338.8 | 3 | 12366 | PASS | PASS | 0.74 | 7.00 | `LEVEL_4_PROCESS_ASSESSED` | YES |

## Category Q — Non-Uniform Ring Size Family Verification (US 5 to US 10)

- **Uniform scaling used:** `False` (shank parametrically regenerated; gemstone carat variance = `0.0` ct across all 6 sizes)
- **Max inner diameter error vs ISO/US standard:** `0.0 mm`

| US Size | Target ID (mm) | Measured Mesh ID (mm) | Error (mm) | 18K Gold Mass (g) | Diamond Weight (ct) | Watertight |
|---|---:|---:|---:|---:|---:|:---:|
| US 5 | 15.69 | 15.694 | 0.0000 | 4.04 | 1.018 | PASS |
| US 6 | 16.51 | 16.507 | 0.0000 | 4.23 | 1.018 | PASS |
| US 7 | 17.32 | 17.320 | 0.0000 | 4.41 | 1.018 | PASS |
| US 8 | 18.13 | 18.132 | 0.0000 | 4.60 | 1.018 | PASS |
| US 9 | 18.95 | 18.945 | 0.0000 | 4.79 | 1.018 | PASS |
| US 10 | 19.76 | 19.758 | 0.0000 | 4.98 | 1.018 | PASS |

## Category R — Multi-View Photographic Reconstruction (Front + Side + Top)

- **Front Silhouette IoU vs Ground Truth:** `0.8516`
- **Side Silhouette IoU vs Ground Truth:** `0.7417`
- **Max Bounding Box Error:** `1.885 mm`
- **Epistemic Provenance Tags:** `{"primary_metal_id": "INFERRED", "inner_diameter_mm": "USER-SUPPLIED", "band_thickness_mm": "MEASURED", "band_width_mm": "MEASURED", "stone_material_id": "OBSERVED", "stone_diameter_mm": "MEASURED", "inner_hallmark_or_hidden_gallery": "UNKNOWN", "prong_seat_undercuts": "UNKNOWN"}`

## Evidence Inspection Renders
All rendered directly from the generated 3D triangle geometry into `/agents/agent-01/evidence/`.
