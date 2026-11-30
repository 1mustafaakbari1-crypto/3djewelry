# ADR-001: Geometry Kernel & Multi-Format CAD Pipeline Selection

**Date:** 2026-11-30  
**Author:** `agent-01`  
**Status:** Accepted

## Context
JewelForge Industrial requires headless parametric 3D jewelry generation (rings, settings, faceted gemstones, micro-details, chains, clasps, earrings, bracelets), guaranteed watertight manifold boolean operations, independent geometry QC, non-uniform ring resizing, and multi-format export (GLB, GLTF, STL, 3MF, OBJ+MTL, STEP) inside a <128 MB workspace budget.

## Options Evaluated
1. **OpenCascade via `build123d` / `CadQuery`:** Exact NURBS B-Rep and native STEP AP214, but empirically failed in this headless sandbox due to missing `libGL.so.1` and +758 MB `.venv` footprint (`/knowledge/failed-experiments/001-occt-headless-libgl.md`).
2. **`manifold3d` 3.5.5 + `shapely` 2.2.0 + `trimesh` 5.2.2 + `lib3mf` 2.5.0 + `pygltflib` 1.16.5:** Guaranteed 2-manifold exact-topology C++ boolean kernel (1.3 MB wheel), zero OpenGL dependencies, millisecond CSG operations, exact 2D profile curves via GEOS, real 3MF via `lib3mf`, real PBR/transmission GLB via `pygltflib`, and pure-Python STEP AP214 `FACETED_BREP` export + verification.

## Decision
Adopt **`manifold3d` + `shapely` + `trimesh` + `lib3mf` + `pygltflib`** as the primary headless geometry & export stack, with a modular `CADKernelAdapter` boundary so an OpenCascade NURBS adapter (`build123d`) can be plugged in on workstations/Docker containers providing `libgl1`.

## Consequences
- **Positive:** 100% deterministic, watertight, 2-manifold CSG booleans (critical for prong-to-shank unions, stone-seat cutters, real Boolean geometric engraving, and pavé holes); sub-second parametric regeneration for live browser editing and ring-size family generation.
- **Trade-off (Honest Limitation):** Pure-Python STEP output encodes `FACETED_BREP` (`CLOSED_SHELL` of planar triangular faces) rather than analytical NURBS surfaces; explicitly disclosed in every export manifest and UI label.
