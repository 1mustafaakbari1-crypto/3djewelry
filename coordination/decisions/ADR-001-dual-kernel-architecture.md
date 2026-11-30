# ADR-001: Dual-Kernel Hybrid CAD Architecture (OpenCascade 8.0 B-Rep + Manifold3D 3.5 CSG)

- **Status**: Accepted (`2026-11-30`, `agent-01`)
- **Evidence**: `agents/agent-01/benchmarks/kernel_benchmark_results.json`, `implementations/agent-01/scripts/run_kernel_benchmark.py`

## Context
Professional jewelry CAD requires two competing geometric properties simultaneously:
1. **Exact analytical NURBS / B-Rep surfaces and ISO 10303-21 STEP (`AP214`) CAD exchange** for CNC machining, shanks, bezels, and mechanical CAD interoperability.
2. **Guaranteed 2-manifold watertight boolean reliability across hundreds of micro-features** (57-facet gemstones, 48+ bead milgrain borders, pavé seats, filigree scrolls, and carved 3D relief engraving) for SLA/DLP resin printing and lost-wax casting.

## Empirical Benchmark Findings
Before selecting a core kernel, we executed five controlled tests in `run_kernel_benchmark.py`:
- **T1 (Comfort-fit shank revolve)**: OpenCascade `34.33 ms` (`brep_valid=True`); Manifold3D `11.64 ms` (`is_watertight=True, euler_number=0`).
- **T2 (6-prong solitaire setting + stone seat boolean cut)**: OpenCascade `182.92 ms` (`brep_valid=True`); Manifold3D `30.04 ms` (`is_watertight=True`).
- **T3 (57-facet 6.50 mm Tolkowsky round brilliant gemstone via half-space plane trimming)**: Manifold3D `37.89 ms`, `is_watertight=True`, exact volume `59.9511 mm³` (`1.055 ct` at diamond SG `3.52`).
- **T4 (48-bead 0.22 mm radius micro-milgrain boolean union)**:
  - **OpenCascade 8.0 (`BOPAlgo`) failed topological validity (`brep_valid=False`, corrupt volume `2665.68 mm³`) in `582.36 ms`** due to near-tangent sphere-to-cylinder seam degeneracies.
  - **Manifold3D 3.5 succeeded in `25.75 ms` (`22.6x` faster) with `is_watertight=True` and exact volume `171.5239 mm³`**.
- **T5 (Exact STEP AP214 round-trip)**: OpenCascade exported and independently reloaded a `19,139 B` STEP file in `37.27 ms` with `0.00000000 mm³` volume drift.

## Decision
Adopt a **Dual-Kernel Component Assembly Architecture**:
1. Represent every jewelry design as a typed `ComponentAssembly` DAG (`ComponentNode` per shank, shoulder, gallery, stone seat, prong set, gemstone, milgrain, filigree, engraving, bail, link, hinge, clasp).
2. Generate guaranteed-watertight 2-manifold component meshes via **Manifold3D 3.5 + Trimesh 5.2** for all boolean settings, faceted gemstones, micro-details, wall-thickness ray-casting, and TetGen FEA meshing.
3. Generate exact analytical **OpenCascade 8.0 (`build123d`)** B-Rep solids for structural metal components to export verified **ISO 10303-21 STEP (`AP214`)** deliverables (with graceful fallback to stitched faceted B-Rep shells when dense sculptural relief/milgrain exceeds analytical `BOPAlgo` tolerances).
