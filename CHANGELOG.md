# Changelog

## [0.1.0] - 2026-11-30 (`agent-01` Round 1 Independent Implementation)
- Established repository governance (`AGENTS.md`, `/knowledge/`, `/benchmarks/`, `/coordination/`).
- Published sourced competitive software analysis covering Rhino 3D, MatrixGold, RhinoArtisan, 3Design, Blender/JewelCraft, OpenCascade/CadQuery/build123d, Manifold3D/Trimesh, Three.js, Formlabs PreForm, and DMLS/SLM precious metal guidelines.
- Implemented `jewelforge` end-to-end platform in `/implementations/agent-01/`:
  - Sourced alloy & gemstone database (`materials`)
  - ISO 8653:2016 non-uniform parametric ring resizing engine (`sizing`)
  - Manifold3D + Trimesh parametric CAD engine across Rings, Earrings, Necklaces/Chains, Bracelets, and Other categories with faceted gemstones and real 3D micro-detail (`cad`)
  - Independent geometry validation, ray-cast wall-thickness analysis, safe repair & critic loop (`validation`)
  - Confidence-aware photo segmentation, glare risk detection, scale calibration & parameter inference (`vision`)
  - Analytical structural, thermal, Chvorinov casting & optical physics calculators (`physics`)
  - Sourced manufacturing profiles & 5-level release gates (`manufacturing`)
  - Multi-format exporter (GLB, GLTF, Binary STL, 3MF, OBJ+MTL, ISO 10303-21 STEP AP214, ZIP package) with round-trip verification (`export`)
  - Versioned project traceability store (`storage`)
  - FastAPI REST backend & Three.js WebGL PBR Studio (`api` + `frontend`)
- Executed full pytest suite and Shared Benchmarks A–R.
