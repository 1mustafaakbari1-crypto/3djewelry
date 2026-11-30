# Shared Jewelry Engineering Benchmark Leaderboard (`A`–`R`)

- **Suite**: `jewelforge-shared-benchmark-v1` (18 required categories `A`–`R`)
- **Agent-01 Score**: **18 / 18 Passed (100.0%)** in `69.27 s`

| Code | Benchmark Category | Status | Time (ms) | Key Verified Engineering Metric |
|------|--------------------|--------|-----------|---------------------------------|
| `A` | Simple plain band ring (Comfort Fit 18K Gold) | **PASS** | `995.68` | wt=True, p10_wall=1.79mm, mass=3.27g, FEA SF=3.19 |
| `B` | Solitaire engagement ring (6-Prong Cathedral, 6.5 mm Diamond) | **PASS** | `1884.21` | wt=True, p10_wall=0.75mm, mass=4.12g, FEA SF=3.19 |
| `C` | Three-stone past-present-future ring (Emerald + Round Diamonds) | **PASS** | `2532.62` | wt=True, p10_wall=0.67mm, mass=4.45g, FEA SF=3.19 |
| `D` | Pt950 Cushion Halo ring with Ruby & melee Diamonds | **PASS** | `2313.2` | wt=True, p10_wall=1.06mm, mass=9.62g, FEA SF=2.90 |
| `E` | Engraved band with carved 3D relief glyphs & milgrain | **PASS** | `2978.04` | wt=True, p10_wall=0.69mm, mass=3.63g, FEA SF=3.19 |
| `F` | Filigree & micropavé detailed rings (F1 Filigree + F2 Micropavé) | **PASS** | `6229.45` | 2/2 sub-assemblies watertight & compliant |
| `G` | Earring family (Stud, Hinged Hoop, Articulated Drop) | **PASS** | `2983.68` | 3/3 sub-assemblies watertight & compliant |
| `H` | Pendant family (Gold Medallion + Gemstone Collet) | **PASS** | `3873.86` | 2/2 sub-assemblies watertight & compliant |
| `I` | Articulated non-fused Chain / Link structures (Cable + Figaro) | **PASS** | `22524.52` | 2/2 sub-assemblies watertight & compliant |
| `J` | Bracelet Box Clasp & Hinged Oval Bangle | **PASS** | `6284.83` | 2/2 sub-assemblies watertight & compliant |
| `K` | Brooch & Cufflink mechanical jewelry | **PASS** | `2423.91` | 2/2 sub-assemblies watertight & compliant |
| `L` | Mixed-Metal Two-Tone Ring (18K Yellow Gold Shank + Pt950 Head) | **PASS** | `1672.91` | wt=True, p10_wall=0.75mm, mass=3.99g, FEA SF=3.19 |
| `M` | Single-photo uncalibrated reconstruction (honest provenance) | **PASS** | `1256.15` | mode=SINGLE_PHOTO_CONFIDENCE_AWARE, gate=LEVEL 3 |
| `N` | Multi-view calibrated reconstruction (front + side + US 7 scale) | **PASS** | `1228.41` | mode=MULTI_VIEW_PARAMETRIC_FUSION, gate=LEVEL 4 |
| `O` | Non-uniform ring resizing across US 4.5–11.5 (3-stone ring) | **PASS** | `2140.23` | max_bore_err=0.0000mm, gem_drift=0.0000mm³ |
| `P` | Multi-material gemstone Snell/Fresnel/TIR optics (Diamond vs Moissanite vs Ruby vs Emerald) | **PASS** | `1563.32` | Diamond return=97.5% vs Emerald=73.1% |
| `Q` | Manufacturing profile matrix (6 processes + negative defect-detection proof) | **PASS** | `1005.91` | 6/6 processes verified; 0.42mm defective prong rejected=True |
| `R` | STEP AP214 / STL / Metal-STL / 3MF / OBJ+MTL / GLB / GLTF independent reload verification | **PASS** | `4975.2` | all_verified=True, formats=6 |
