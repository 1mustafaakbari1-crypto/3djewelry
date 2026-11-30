# System Architecture — JEWELFORGE INDUSTRIAL (`agent-01`)

## 1. End-to-End Engineering Pipeline

```
  [1+ Jewelry Photographs]       [Parametric CAD Parameters]
             │                                │
             ▼                                │
  ┌─────────────────────────┐                 │
  │ reconstruction.py       │                 │
  │ - Border-dist segment   │                 │
  │ - Specular glare check  │                 │
  │ - HSV metal/gem cues    │                 │
  │ - Hole/crown geometry   │                 │
  │ - Multi-view fusion     │                 │
  │ - Provenance tagging    │                 │
  └────────────┬────────────┘                 │
               ▼                              ▼
  ┌────────────────────────────────────────────────────────┐
  │ cad/ (Parametric Jewelry CAD Kernel)                   │
  │ - sizing.py (ISO 8653 / US / UK / mm, Non-Uniform)     │
  │ - gemstones.py (12 watertight faceted cuts)            │
  │ - primitives.py (Manifold3D CSG + parallel transport)  │
  │ - assemblies.py (16 jewelry categories, ComponentNode) │
  └──────────────────────────┬─────────────────────────────┘
                             ▼
  ┌──────────────────────────┴─────────────────────────────┐
  │           Parallel Engineering Verification            │
  ├────────────────────┬───────────────────┬───────────────┤
  │ validation.py      │ physics.py        │ manufacturing │
  │ - Watertight/Manif │ - Exact Vol/Mass  │ - 5 Sourced   │
  │ - Ray-cast wall mm │ - Beam/Prong SF   │   Profiles    │
  │ - Safe repair loop │ - Chvorinov Cast  │ - PASS/WARN/  │
  │ - Release Gate L1-5│ - Fresnel/TIR     │   FAIL/REVIEW │
  │                    │ - CalculiX .inp   │               │
  └──────────┬─────────┴─────────┬─────────┴───────┬───────┘
             └───────────────────┼─────────────────┘
                                 ▼
  ┌────────────────────────────────────────────────────────┐
  │ critic.py + exporters.py + projects.py                 │
  │ - 4-view shaded inspection PNG + silhouette IoU        │
  │ - Verified GLB, STL, OBJ+MTL, 3MF, STEP, ZIP + SHA-256 │
  │ - Immutable version store (v001, v002, ...) + diffing  │
  └──────────────────────────┬─────────────────────────────┘
                             ▼
  ┌────────────────────────────────────────────────────────┐
  │ api.py (FastAPI) + web/ (Three.js r187 PBR Studio)     │
  │ - PMREM Studio Softbox HDR reflections                 │
  │ - Physical gemstone shader (IOR/transmission/facets)   │
  │ - Component tree, Section cut, 3D Measure, Import/Exp  │
  └────────────────────────────────────────────────────────┘
```

## 2. Canonical Coordinate System (Millimeters, Right-Handed, Y-Up)
Shared identically across CAD generation, physics calculations, inspection renders, exported files, and Three.js viewer:
- **X**: Left–Right across ring hoop / chain span.
- **Y**: Vertical Up (`-Y` = bottom of shank, `+Y` = center gemstone crown & gallery).
- **Z**: Finger bore axis / band width direction (`-width/2` to `+width/2`).

## 3. Replaceable Adapter Boundaries
- **CAD Kernel Adapter (`jewelforge/cad/primitives.py`)**: Wraps `manifold3d.Manifold` behind `csg_union`, `csg_difference`, `csg_intersection`. Can be swapped for an OpenCascade/build123d NURBS kernel when deployed in a container without a 128 MB workspace cap.
- **FEA Solver Adapter (`jewelforge/physics.py`)**: Generates structurally valid CalculiX `.inp` decks and checks `shutil.which("ccx")` transparently.
- **Storage Adapter (`jewelforge/projects.py`)**: Local immutable versioned filesystem store (`data/projects/<project_id>/versions/vNNN/`) with strict path-traversal rejection, extension allowlist, 10 MB upload cap, and SHA-256 content hashes. Easily swappable to S3/GCS object storage for large production render archives.

## 4. Security, Privacy & IP Controls (Section 26)
- Uploaded customer jewelry photos are stored in private, `.gitignore`-excluded `data/projects/` directories and validated for extension (`.jpg`, `.jpeg`, `.png`, `.webp`) and size (`<= 10 MB`).
- Path sanitization prevents directory traversal in project IDs and file download endpoints.
- Zero API keys or secrets are embedded in browser code or Git history.
- Every dependency and material/manufacturing reference carries explicit provenance and license attribution.
