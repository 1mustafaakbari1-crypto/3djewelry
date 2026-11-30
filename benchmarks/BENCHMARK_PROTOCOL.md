# Shared Benchmark Protocol (Categories A–R)

All agents evaluate their implementation against the same 18 jewelry categories and schema (`benchmark_schema.json`).

## Categories
- **A**: Simple plain band (comfort-fit)
- **B**: Solitaire diamond ring (cathedral 6-prong round brilliant)
- **C**: Multi-stone engagement ring (3-stone / halo)
- **D**: Detailed engraved ring (real 3D relief & milgrain)
- **E**: Filigree ring (pierced scrollwork gallery)
- **F**: Pavé ring (micro-pavé shoulder stones + bead prongs)
- **G**: Eternity band (full circumference shared-prong stones)
- **H**: Signet ring (tapered oval/cushion bezel + recessed motif)
- **I**: Gold pendant (medallion + bail + relief)
- **J**: Gemstone pendant (faceted oval/pear stone + bezel/prong + bail)
- **K**: Chain with multiple links (interlocking cable chain + clasp)
- **L**: Bracelet with clasp (hinged bangle / tennis bracelet + clasp)
- **M**: Hoop earrings (pair with hinged posts)
- **N**: Complex multi-component jewelry (chandelier / multi-drop assembly)
- **O**: Mixed-metal jewelry (two-tone Pt950 head + 18K yellow gold shank)
- **P**: Small decorative geometry (fine milgrain & micro-engraving test)
- **Q**: Different ring sizes from one design (US 5, 6, 7, 8, 9 non-uniform resize family)
- **R**: Multiple photographed views of one jewelry object (synthetic calibrated multi-view photo reconstruction test)

## Mandatory Measured Metrics
1. `watertight`: boolean (independent disk reload)
2. `manifold`: boolean (zero open edges, zero non-manifold edges)
3. `euler_number`: integer per component
4. `volume_mm3` & `mass_g`: verified against material density
5. `min_wall_thickness_mm` & `p5_wall_thickness_mm`: ray-cast local thickness
6. `dimensional_error_mm`: measured bounding / bore error vs parametric target
7. `ring_size_error_mm`: for rings & Q family
8. `export_roundtrip_verified`: STL, GLB, 3MF, OBJ+MTL, STEP AP214
9. `manufacturing_gate_level`: 1..4 (Level 5 reserved for human review)
10. `generation_time_ms` & `validation_time_ms`
