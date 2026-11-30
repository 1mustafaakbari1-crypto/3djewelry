# Empirical CAD & Geometry Kernel Benchmarks (`knowledge/cad/kernel_benchmarks.md`)

**Executed Script**: `implementations/agent-01/scripts/run_kernel_benchmark.py`  
**Raw Measured Artifact**: `agents/agent-01/benchmarks/kernel_benchmark_results.json`  
**Runtime Environment**: Python `3.11.2`, `build123d 0.13.0` (`cadquery-ocp-novtk 8.0.1`), `manifold3d 3.5.5`, `trimesh 5.2.2`, Debian 12 (`glibc 2.36`, `x86_64`).

## Measured Results Summary

| Benchmark Case | OpenCascade 8.0 Time | OpenCascade Valid? | Manifold3D 3.5 Time | Manifold3D Watertight? | Engineering Takeaway |
|---|---:|---|---:|---|---|
| **T1**: Comfort-Fit Ring Shank Revolve (US 7, ID `17.32 mm`) | `34.33 ms` | `True` (`256.93 mm³`) | `11.64 ms` | `True` (`euler=0`, `9,216` tris) | Both fast and exact; OpenCascade provides analytical NURBS surfaces for STEP. |
| **T2**: 6-Prong Solitaire Head + Stone Seat Cut | `182.92 ms` | `True` (`26.39 mm³`) | `30.04 ms` | `True` (`3,488` tris, `25.83 mm³`) | Both valid; Manifold3D is `6.1x` faster on multi-prong boolean subtraction. |
| **T3**: 57-Facet `6.50 mm` Tolkowsky Diamond | N/A (plane-cut solid) | N/A | `37.89 ms` | `True` (`412` tris, `59.95 mm³`, `1.055 ct`) | Exact half-space plane trimming produces crisp planar facets and accurate carat weight (`1.055 ct` vs GIA `1.00–1.06 ct` standard). |
| **T4**: 48-Bead `0.22 mm` Micro-Milgrain Border | `582.36 ms` | **`False` (corrupt `2665.68 mm³`)** | `25.75 ms` | **`True` (`7,616` tris, `171.52 mm³`)** | Critical discovery: OpenCascade `BOPAlgo` fails on dense near-tangent micro-bead unions, whereas Manifold3D is `22.6x` faster and 100% 2-manifold watertight. |
| **T5**: ISO 10303-21 STEP (`AP214`) Export + Reload | `37.27 ms` | **`True` (`0.00000000 mm³` delta)** | N/A | N/A | OpenCascade `libTKDESTEP` preserves exact solid volume across STEP export/reload. |
