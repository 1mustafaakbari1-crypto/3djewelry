# System Architecture (`agent-01`)

## 1. End-to-End Engineering Pipeline

```text
[Photo(s) / User Spec]
        │
        ▼
[1. Vision & Intake (`jewelforge.vision`)]
   ├─ Background segmentation, contour/aspect extraction, HSV metal/gem classification
   ├─ Specular glare & transparency risk flagging
   └─ Structured Intermediate Spec (OBSERVED | MEASURED | USER-SUPPLIED | INFERRED | UNKNOWN)
        │
        ▼
[2. Parametric CAD & Sizing (`jewelforge.cad` + `jewelforge.sizing`)]
   ├─ ISO 8653:2016 Ring Sizing Engine (US / UK / EU / JP / Custom mm)
   ├─ Non-uniform resizer (locks gem & head, adapts shank & shoulders)
   ├─ Assembly Hierarchy: Shank, Gallery, Head/Bezel, Prongs, Gems, Links, Clasps
   └─ Micro-Detail Engine: real 3D milgrain spheres, geometric relief grooves, pavé seats
        │
        ▼
[3. Materials & Physics (`jewelforge.materials` + `jewelforge.physics`)]
   ├─ Sourced alloys (24K/22K/18K/14K/10K Au, Pt950, Pd950, Ag925) & 12 gemstones
   ├─ Mass, volume, CoM, inertia tensor per component
   ├─ Structural (curved-beam shank + cantilever prong stress, marked APPROXIMATE)
   ├─ Thermal expansion & Chvorinov modulus casting risk (marked APPROXIMATE)
   └─ Optical Fresnel / TIR critical angle / Cauchy dispersion metrics
        │
        ▼
[4. Independent Validation, Repair & Critic Loop (`jewelforge.validation`)]
   ├─ Watertightness, open/non-manifold edges, winding, Euler χ, degenerate faces
   ├─ Ray-cast local wall-thickness profiling (min / p5 / median / max mm)
   ├─ Interpenetration & clearance checks (stone seats, chain links)
   ├─ Audit-logged safe repair & revalidation
   └─ Independent orthographic silhouette & bounding-box critic
        │
        ▼
[5. Manufacturing Profiles & 5-Level Release Gates (`jewelforge.manufacturing`)]
   ├─ Castable Resin (Formlabs), Direct Metal SLM (EOS M080), CNC, Foundry Casting, Wax Mold
   └─ Level 1..5 gating (Level 5 strictly requires human engineer sign-off)
        │
        ▼
[6. Export & Traceability (`jewelforge.export` + `jewelforge.storage`)]
   ├─ GLB, GLTF, Binary STL, 3MF, OBJ+MTL, ISO 10303-21 STEP AP214, Project ZIP
   ├─ Independent round-trip file reload verification + SHA-256 manifest
   └─ Versioned project store (`v1`, `v2`, ...) + FastAPI + Three.js Web Studio
```

## 2. Module Layout (`implementations/agent-01/`)
- `jewelforge/models.py` — Typed Pydantic schemas for assemblies, specs, provenance, reports, release gates
- `jewelforge/materials/` — Sourced metal & gemstone database
- `jewelforge/sizing/` — ISO 8653 sizing conversions & non-uniform resizer
- `jewelforge/cad/` — `manifold3d` kernel wrapper, faceted gemstones, jewelry builders across all 5 categories, micro-detail geometry
- `jewelforge/vision/` — Photo analysis, glare detector, scale calibrator, structured spec inference
- `jewelforge/validation/` — Mesh auditor, ray-cast thickness analyzer, safe repairer, independent critic
- `jewelforge/physics/` — Mass, mechanics, thermal/casting, optics, assembly clearance
- `jewelforge/manufacturing/` — 5 sourced process profiles & 5-level release gates
- `jewelforge/export/` — GLB/GLTF/STL/3MF/OBJ+MTL/STEP AP214/ZIP + round-trip verifier
- `jewelforge/storage/` — Versioned project history & SHA-256 provenance
- `jewelforge/api/` — FastAPI server
- `frontend/` — Three.js v0.187.0 WebGL PBR Studio + Industrial Workflow UI
- `tests/` — Unit, geometry, round-trip, API, and A–R benchmark suite
