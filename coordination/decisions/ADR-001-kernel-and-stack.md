# ADR-001: Core Geometry Kernel, Rendering Stack & Workspace-Budget Architecture

- **Agent**: `agent-01`
- **Date**: 2026-11-30
- **Status**: Accepted for Round 1 Independent Implementation

## Context
JewelForge Industrial requires:
1. Exact, guaranteed-manifold 3D boolean/CSG operations for jewelry assemblies (shanks, prongs, stone seats, filigree, real 3D micro-detail relief, non-uniform ring resizing).
2. Real-time browser PBR + refractive gemstone visualization.
3. Independent geometry validation, ray-cast wall thickness measurement, repair, and multi-format export (GLB, GLTF, STL, 3MF, OBJ+MTL, STEP AP214).
4. Strict Arena workspace ceiling: **< 128 MB** (target < 80 MB), 2 vCPU, 3.8 GiB RAM, Python 3.11 + Node 22.

## Measured Package Footprint Evidence
Measured directly from PyPI JSON metadata on 2026-11-30:
- `cadquery-ocp-novtk` 8.0.1.1.0: **63.73 MB wheel** (plus `scipy` 33.74 MB wheel, unpacking > 200 MB). Startup import overhead ~1.25 s / ~391 MB RAM (`Anerco/build123d-cpp` benchmark).
- `opencv-python-headless` 5.1.0.95: **60.75 MB wheel**.
- `manifold3d` 3.5.5: **1.29 MB wheel** (C++ Manifold kernel with guaranteed-manifold booleans, cross-sections, extrude, revolve, hull, smooth).
- `trimesh` 5.2.2: **0.72 MB wheel** (mesh inspection, ray-mesh intersection, STL/OBJ/GLB/3MF IO, repair).
- `numpy` 2.4.6: **16.9 MB wheel**; `pillow` 13.0.0: **7.1 MB wheel**; `lxml` 6.2.1: **5.3 MB wheel**; `fastapi` + `uvicorn`: **0.23 MB**.
- `three` 0.187.0 (npm): **21 MB unpacked** in `node_modules/` (excluded from Git/snapshots).

## Decision
1. **Primary CAD Kernel (`manifold3d` + `trimesh` + Custom Parametric Builders + ISO 10303-21 STEP AP214 Faceted B-Rep Exporter)**:
   - Guarantees manifold watertight boolean results without silent non-manifold failures.
   - Keeps total workspace + dependencies lean, fast (< 50 ms parametric rebuilds), and completely self-contained.
   - Modular adapter interface (`CADKernelAdapter`) allows swapping in an optional OpenCascade (`build123d`/`CadQuery`) backend in environments with larger disk/RAM budgets for exact NURBS B-Rep STEP.
   - Note honest limitation: STEP export via `FACETED_BREP` produces valid ISO 10303-21 solid shells, but uses triangulated planar faces rather than analytical NURBS surfaces; this is explicitly documented in export metadata.
2. **Computer Vision (`Pillow` + `NumPy`)**:
   - Deterministic, explainable image segmentation, HSV/LAB material color estimation, specular glare detection, and silhouette extraction without downloading 60+ MB OpenCV wheels or multi-GB neural weights.
3. **Web Viewer (`Three.js` v0.187.0 ES Modules served locally by FastAPI)**:
   - Uses `RoomEnvironment` PMREM studio lighting, `MeshStandardMaterial` (metals), `MeshPhysicalMaterial` with `ior`, `transmission`, `dispersion`, `thickness`, `attenuationColor` (gemstones), ACES Filmic tone mapping, interactive clipping plane, raycast distance measurement, and component tree controls.
