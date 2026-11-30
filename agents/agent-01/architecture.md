# Agent 01 — JewelForge Industrial System Architecture

## 1. End-to-End Architecture Overview

```
┌────────────────────────┐      REST / JSON / Binary GLB      ┌──────────────────────────────────────────┐
│  React 18 + TypeScript │ ◄────────────────────────────────► │         FastAPI Backend (app.py)         │
│  + Three.js PBR Studio │   /api/projects, /generate,        │  Unified HTTP Server (:8000) + Storage   │
│  (HDR PMREM, Caliper,  │   /resize, /reconstruct, /critic,  └──────────────────┬───────────────────────┘
│   Clipping, Local Load)│   /export, /download/{fmt}                            │
└────────────────────────┘                                                       ▼
┌────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│                           JEWELFORGE INDUSTRIAL CORE ENGINE (Python 3.11)                              │
├──────────────────┬──────────────────┬───────────────────┬──────────────────┬───────────────────────────┤
│ 1. Photo CV &    │ 2. Parametric    │ 3. Independent QC │ 4. Physics &     │ 5. Multi-Format Verified  │
│ Reconstruction   │ CAD Kernel       │ & Critic Loop     │ Manufacturing    │ Exporters                 │
│                  │                  │                   │                  │                           │
│ • Otsu + Hole CV │ • Manifold3D     │ • Trimesh + rtree │ • Multi-material │ • GLB / GLTF (pygltflib)  │
│ • HSV Metal/Gem  │   guaranteed-    │   BVH wall-ray    │   mass / ct / CoM│ • 3MF (lib3mf)            │
│ • Scale Calib.   │   manifold CSG   │ • Winding/holes   │ • SciPy sparse   │ • STL (castable metal)    │
│ • Epistemic Tags │ • 22 Archetypes  │ • Gem seating     │   prong beam FEA │ • OBJ + MTL               │
│   OBSERVED /     │ • Real 3D Boolean│ • Link clearance  │ • Winkler-Bach   │ • ISO 10303-21 STEP AP214 │
│   MEASURED /     │   engraving &    │ • Safe repair w/  │   curved shank   │   FACETED_BREP            │
│   USER-SUPPLIED /│   milgrain       │   RepairRecord    │ • Optical Fresnel│ • SHA-256 Audited ZIP     │
│   INFERRED /     │ • ISO 8653 non-  │ • Headless PIL    │   & TIR optics   │ • Independent reload      │
│   UNKNOWN        │   uniform resize │   silhouette IoU  │ • 5 Mfg Profiles │   verification per file   │
│                  │                  │   independent     │ • Strict 5-level │                           │
│                  │                  │   Critic          │   Release Gates  │                           │
└──────────────────┴──────────────────┴───────────────────┴──────────────────┴───────────────────────────┘
```

## 2. Module Responsibilities (`implementations/agent-01/src/jewelforge/`)

| Module | Responsibility | Key Dependencies |
|---|---|---|
| `schemas.py` | Strictly typed Pydantic v2 specifications, epistemic tags, QC reports, FEA/optics outputs, manufacturing checks, and 5-level release gates. | `pydantic` |
| `materials.py` | Sourced library of 14 precious/jewelry metals, 12 gemstones, 6 surface finishes, and PBR parameter resolver. | pure Python |
| `sizing.py` | ISO 8653:2016 / US / UK / EU / mm converter, non-uniform parametric ring resizer, and size-family generator. | pure Python |
| `cad/primitives.py` | Manifold3D solid builders: 9 ring cross-section profiles, 12 gemstone facet cuts, sculpted prong baskets, bezels, 3D Boolean planar & circumferential engraving cutters, milgrain beads, filigree scroll cages, chain links, bails, clasps, ear posts. | `manifold3d`, `numpy` |
| `cad/generators.py` | Hierarchical `Assembly` / `ComponentGeometry` generators for all 5 jewelry categories and 22 archetypes. | `manifold3d`, `trimesh` |
| `cad/repair.py` | Non-destructive mesh & assembly repair pipeline logging every `RepairRecord` (fragment removal, duplicate removal, winding repair, hole filling, manifold rebuild). | `trimesh`, `manifold3d` |
| `validation/inspector.py` | Independent QC (never blindly trusting the CAD generator): watertightness, 2-manifold topology, open/non-manifold edges, degenerate faces, BVH ray-cast wall thickness percentiles, floating fragments, gemstone seating, and link interference. | `trimesh`, `rtree`, `scipy` |
| `validation/critic.py` | Automated multi-view rendering, objective silhouette IoU against reference masks, and iterative inspect-repair loop. | `numpy`, `Pillow` |
| `rendering/software_renderer.py` | Headless C-accelerated Painter's-algorithm multi-view renderer for real geometry inspection PNGs and silhouette masks. | `numpy`, `Pillow` |
| `physics/mass.py` | Component-level volume, mass (g, dwt, troy oz), gemstone carats, and assembly center of mass. | `numpy` |
| `physics/mechanics.py` | SciPy sparse Euler-Bernoulli 12-element tapered prong FEA (`spsolve`), Castigliano/Winkler-Bach ring shank ovalization, thermal/Chvorinov solidification estimates, Fresnel/TIR/Brewster optical physics, and clearance checks. | `scipy`, `numpy` |
| `manufacturing/profiles.py` | 5 sourced/configurable manufacturing profiles (Formlabs Castable Wax 40, EOS M080 DMLS, i.materialise Lost-Wax, 5-Axis CNC, Bench Hybrid) and strict 5-level release gate evaluator. | pure Python |
| `reconstruction/image_analyzer.py` | Real image segmentation (Otsu + ring-hole extraction), HSV alloy/gemstone hue classification, scale calibration, and single/multi-view parametric fusion with epistemic provenance tags. | `numpy`, `scipy`, `Pillow` |
| `export/exporters.py` | Canonical GLB/GLTF (`pygltflib`), binary STL, 3MF (`lib3mf`), OBJ+MTL, pure-Python ISO 10303-21 STEP AP214 (`FACETED_BREP`), and SHA-256 audited ZIP packages — every file reloaded and verified after writing. | `pygltflib`, `lib3mf`, `trimesh` |
| `storage/projects.py` | Non-destructive versioned project repository with reference image SHA-256 archiving, version diffing, and replaceable `ObjectStorageAdapter` abstraction. | `pathlib`, `hashlib` |
| `api/app.py` | FastAPI REST service serving all pipeline operations + static compiled React/Three.js studio UI. | `fastapi`, `uvicorn` |
| `web/` | React 18 + TypeScript + Vite + Three.js interactive PBR jewelry viewer & 6-tab engineering workbench. | `three`, `react`, `vite` |

## 3. Data Integrity & Non-Destructive Traceability
- Original uploaded reference images are stored immutably under `<project>/references/` with SHA-256 hashes.
- Every CAD generation, resize, reconstruction, or repair creates a new immutable version (`v001`, `v002`, ...) with `parent_version_id`, full `JewelrySpec` JSON, validation report, physics report, manufacturing report, repair log, inspection sheet PNG, and verified export artifacts.
- Large project data and local runtimes are excluded from Git via `.gitignore` and designed behind `ObjectStorageAdapter` for S3/R2/GCS drop-in replacement.
