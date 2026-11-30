# JEWELFORGE INDUSTRIAL — Agent-01 Implementation

**Agent ID**: `agent-01`  
**Branch**: `arena/eca5ada3-3djewelry`  
**Architecture**: Dual-Kernel Hybrid CAD (`OpenCascade 8.0.1` via `build123d` + `Manifold3D 3.5.5`) + Real 3D Tetrahedral FEA (`TetGen 0.8.4` + `scikit-fem 12.0.2`) + FastAPI + Local `Three.js v0.170` WebGL2 Studio.

---

## 1. Exact Setup & Run Commands

```bash
# 1. Create virtualenv & install dependencies
python3 -m venv .venv
.venv/bin/pip install -r implementations/agent-01/requirements.txt

# 2. Apply headless Linux OpenCascade libGL shim (if running without X11/Mesa libGL)
.venv/bin/python implementations/agent-01/scripts/setup_headless_ocp.py

# 3. Launch the Full Industrial Web Studio (binds to 0.0.0.0:8000)
PYTHONPATH=implementations/agent-01/src .venv/bin/uvicorn jewelforge.web.server:app --host 0.0.0.0 --port 8000

# 4. Run the 48-test automated pytest suite
PYTHONPATH=implementations/agent-01/src .venv/bin/pytest implementations/agent-01/tests/ -v

# 5. Run the 18-category shared benchmark suite (A through R)
.venv/bin/python benchmarks/run_benchmarks.py
```

---

## 2. Subsystems Implemented End-to-End

1. **Dual-Kernel Parametric CAD (`src/jewelforge/cad/`)**:
   - **20 Dedicated Jewelry Categories**: `plain_band`, `solitaire_ring`, `three_stone_ring`, `halo_ring`, `engraved_ring`, `filigree_ring`, `pave_ring`, `eternity_band`, `signet_ring`, `mixed_metal_ring`, `stud_earring`, `hoop_earring`, `drop_earring`, `gold_pendant`, `gemstone_pendant`, `chain_necklace`, `bracelet_clasp`, `bangle_bracelet`, `brooch`, `cufflink`.
   - **13 Faceted & Cabochon Gemstone Cuts** (`gemstones.py`) & **8 Ring Shank Profiles** (`comfort_fit`, `rounded`, `flat`, `knife_edge`, `cathedral`, `split_shank`, `tapered`, `wide_band`).
   - **Physical 3D Micro-Detail (`microdetail.py`)**: Real carved vector relief engraving, beaded milgrain rails, openwork filigree lattices, and stone-seat boolean cutters (never normal-map fakery).
   - **Exact B-Rep STEP AP214 (`brep_step.py`)**: Analytical OpenCascade B-Rep generation + independent STEP reload verification.
2. **Non-Uniform Parametric Ring Sizing Engine (`src/jewelforge/sizing/ring_sizer.py`)**:
   - Bidirectional `ISO 8653:2016` / `US` / `UK BS 6820` / `EU` / `JP` / `mm` conversion and non-uniform parametric rebuilding (`0.0000 mm` bore error, `0.0000 mm³` stone distortion across US `4.5–11.5`).
3. **Confidence-Aware Image-to-3D Reconstruction (`src/jewelforge/reconstruction/pipeline.py`)**:
   - Single-view and multi-view photograph analyzer separating `OBSERVED`, `MEASURED`, `USER-SUPPLIED`, `INFERRED`, and `UNKNOWN` attributes.
4. **Sourced Materials & Gemstone Library (`src/jewelforge/materials/database.py`)**:
   - **16 Precious & Jewelry Alloys** (chemical composition separated from **5 Surface Finishes**) + **12 Gemstones** with published density, elastic modulus, yield strength, thermal expansion, refractive index, dispersion, and Mohs hardness.
5. **Scientific Physics & 3D FEA (`src/jewelforge/physics/engine.py`)**:
   - Exact mass (`g`, `dwt`, `ozt`, `ct`) & CoM, **3D Tetrahedral Linear-Elastic FEA (`TetGen` + `scikit-fem`)** + Castigliano analytical verification, Chvorinov solidification modulus (`APPROXIMATE`), 3D Snell/Fresnel/TIR gemstone ray tracing, and pairwise clearance/interpenetration checks.
6. **Manufacturing Profiles, 14-Check QC, Safe Repair & 5-Level Release Gates (`manufacturing/`, `validation/`)**:
   - **6 Process Profiles**: Formlabs Castable Wax 40 SLA, EOS M 100 Precious Metal DMLS, 5-Axis Micro-CNC, Gold/Silver Investment Casting, Pt950 High-Temp Investment Casting, and Wax Jetting + Bench Setting.
   - **5 Distinct Release Gates**: `LEVEL 1` through `LEVEL 5` (never one generic green `READY` badge; `LEVEL 5` requires explicit qualified human sign-off).
7. **Interactive Three.js WebGL2 Studio (`src/jewelforge/web/`)**:
   - HDR `RoomEnvironment` + jewelers' softbox panels, `ACESFilmicToneMapping`, `MeshPhysicalMaterial` with metallic Fresnel & gemstone `transmission` + `ior` + `dispersion`, 6 orthographic presets, `PBR`/`Clay`/`Wireframe`/`Normals` modes, 3D point-to-point caliper measurement, live X/Y/Z cross-section slicing, component raycast inspection, local file import (`GLB`, `GLTF`, `OBJ+MTL`, `STL`, `3MF`, `STEP`), and verified deliverable package export.
