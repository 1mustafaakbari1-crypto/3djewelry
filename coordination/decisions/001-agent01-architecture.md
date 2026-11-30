# Decision 001 — agent-01 technology stack

**Date:** 2026-11-30
**Status:** ACCEPTED (Round 1, independent)

## Context

JEWELFORGE INDUSTRIAL requires parametric jewelry CAD, mesh validation, resizing,
physics, manufacturing assessment, export (incl. STEP), and a browser 3D viewer,
inside a ≤128 MB workspace with no GPU and no Debian network access.

## Decision

| Layer | Choice | Justification |
|---|---|---|
| Language | Python 3.11 | Available; rich geometry ecosystem; scripting for CAD automation. |
| Mesh kernel | `trimesh` 5.x + `manifold3d` 3.x | Manifold booleans guarantee manifold output; trimesh gives validation primitives (watertight, winding, components). Verified installed and importable. |
| B-rep / STEP | `cadquery` 2.8 (OpenCASCADE 7.9 via OCP) | Only practical open B-rep kernel with STEP round-trip. **Environment note:** Debian mirrors unreachable; `libGL.so.1` missing → a stub `libGL.so.1` (124 no-op symbols) was compiled with gcc and installed at `/home/user/.venvs/jf/lib/stubgl`, exported via `LD_LIBRARY_PATH`. STEP export→reimport round-trip verified (1 solid, volume preserved). Rendering through OCC's OpenGL is NOT available (stub); mesh rendering is done by our own software rasterizer + Three.js. |
| Numerics | numpy, scipy | Ubiquitous; KD-trees for thickness/neighborhood queries. |
| Web viewer | Three.js (r170-class, vendored ES modules) | Spec requirement; GLB/glTF native; PBR + PMREM env lighting. |
| Backend | FastAPI + uvicorn | Small, typed API for project management and pipeline orchestration. |
| Reconstruction | Classical CV (PIL/numpy): silhouette, calibration, heuristics | No GPU, no model-weight downloads allowed by budget. Honest confidence labels; deep methods documented as future work. |
| Headless renders | Own z-buffer software rasterizer (numpy) | No OpenGL/EGL on host; produces real inspection PNGs from real meshes. |
| FEA | Not implemented — documented gap | CalculiX not installable (no apt); analytic beam/prong estimates shipped as APPROXIMATE engineering estimates only. |

## Consequences

- All mesh booleans route through manifold3d → structural validity by construction for fused parts.
- STEP is limited to B-rep-representable components (shank, basket, prongs, bezels, links);
  faceted micro-detail (milgrain, engraving) exports as mesh formats and is flagged in reports.
- The stub libGL must be present in `LD_LIBRARY_PATH` for cadquery imports; the export module
  re-creates it automatically if missing (see `jewelforge/export/step_kernel.py`).
