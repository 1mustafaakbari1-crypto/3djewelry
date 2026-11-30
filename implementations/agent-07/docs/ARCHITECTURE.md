# Architecture — JEWELFORGE INDUSTRIAL (agent 07)

## Layers

```
photograph ──► reconstruction ──┐
                                ├──► cad (RingSpec → Assembly) ──► validate ──► repair
material/gem tables ────────────┘                                   │            │
                                                     manufacturing ◄┘            │
                                                          │                      │
                                                     export ◄────────────────────┘
                                                          │
                                       api (FastAPI) ◄────┴──► web (three.js)
```

| Module | Responsibility | Depends on |
|---|---|---|
| `config` | paths, version, capability report | — |
| `occt_kernel` | OCCT adapter: revolve, sweep, boolean, fillet, tessellate, STEP I/O, analytic self-test | OCP (optional at runtime) |
| `geometry/mesh` | `Mesh` toolkit + analytic builders (loft, tube, revolve, prism, merge) | numpy |
| `materials` | metal/gem/finish dataset (sourced), PBR derivation, mass from volume×density | data JSON |
| `cad/gemstone` | 12 facet cuts, carat from volume, width-for-carat solver | mesh, materials |
| `cad/sizing` | ISO 8653 / US / UK / EU / mm conversions + published-table check | — |
| `cad/profiles` | 7 band cross-sections as (r,z) polygons with analytic area/Pappus volume | — |
| `cad/assembly` | `Component` / `Assembly`: meshes, B-rep fusion, mass report, digests | mesh, occt |
| `cad/ring` | `RingSpec` → band, head, prongs, gallery, seats; `resize`, `size_family` | the three above |
| `cad/categories` | hoop, bangle, cable chain, pendant, signet builders | mesh, occt |
| `validate/checks` | 20 QC checks incl. ray-cast thickness, interference, fusion | mesh, trimesh |
| `validate/repair` | audited, contour-preserving repair + revalidation | mesh |
| `manufacturing` | 5 process profiles with sourced limits, per-rule verdicts, release cap | data JSON |
| `physics` | mass properties, screening stress/retention/thermal, casting modulus, FEA adapter (NOT_IMPLEMENTED) | materials |
| `export` | STL/OBJ+MTL/GLB/3MF/STEP writers **with independent readers** | mesh, occt |
| `render` | CPU z-buffer rasteriser + PNG writer for inspection evidence | numpy |
| `reconstruction` | segmentation, silhouette metrics, classification, spec + provenance; `bell.measure()` + `spec_from_measurement()` turn a photograph into an openwork spec | numpy, skimage |
| `cad/openwork` | pierced-bell family: profile of revolution, superellipse openings cut as prisms through the wall (`Mesh.difference`), palm-side hood, accent boss, shank; `OpenworkSpec` is strict and self-validating | mesh, sizing, materials |
| `project/store` | projects, versions, files, hashes, history, package, compare | — |
| `api/server` | 30 routes, GLB endpoint for the viewer, static app mount | all of the above |
| `benchmarks` | category A–R protocol, JSON + Markdown results | all of the above |
| `web/` | single-page three.js viewer (vendored r169) | api |

## Two kernels, deliberately

*Exact* (OCCT): band solids, prong sweeps, booleans, STEP. Every primitive is
checked against an analytic volume; the kernel self-test is exposed at
`/api/health` and `jewelforge selftest`.

*Analytic* (numpy): gemstones, tubes, lofts, arcs. Guarantees watertight output
and regenerates in milliseconds. The two kernels are cross-checked by comparing
Pappus volumes, B-rep volumes and mesh volumes for all seven band profiles.

`manifold3d` and `trimesh` are independent checkers, never the source of truth.

## Headless OCCT

OCCT links GL from its visualisation toolkits; the import fails without
`libGL.so.1`. The launcher builds an inert stub library from the undefined GL
symbols (`nm`-derived, 119 symbols) into `.runtime/glstub` and prepends it to
`LD_LIBRARY_PATH` (which is only read at process start, so it must happen before
Python starts — hence the launcher script, not `os.environ`).

## Data flow of a build

`RingSpec` → validate ranges → band (profilerevolve + B-rep) → head components →
prong sweeps (pipe shell along an arc) → seat cutters → `fuse_metal()` (OCCT
boolean) → seat/engraving cuts (**fuse first, then cut**) → `Assembly` with
meshes, B-rep, parameters, digests → QC → manufacturing → export.

## Web application

A single HTML page plus `app.js`, served from the same origin as the API
(`API = ''`), so no CORS and no absolute URLs. It loads `model.glb` from
`/api/projects/{pid}/glb/{version}` through the vendored GLTFLoader, applies
`MeshPhysicalMaterial` (transmission/ior/volume for stones), and drives the API
for build/validate/repair/manufacture/physics/export/resize/family/compare. All
assets are vendored: the page makes no external request.
