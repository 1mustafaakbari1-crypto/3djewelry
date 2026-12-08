# Rust / Browser CAD Research and Migration Decision

**Reviewed:** 2026-11-30  
**Scope:** Public GitHub projects relevant to the current jewelry CAD pipeline; repository-level reading only. This is a targeted review of relevant repositories, not a claim to have exhaustively inspected all of GitHub.

## Decision

**Do not rewrite the whole application in Rust now.** Keep the existing working Python CAD/API and browser Three.js viewer as the baseline. Continue using no Blender dependency. Rust is worth a measured, staged experiment for a future geometry-kernel adapter or browser-side CAD core, but the reviewed Rust options are not drop-in replacements for this app and no Rust toolchain is installed in this workspace (`rustc` and `cargo` were not found). Consequently, no Rust code has been compiled or performance-tested here, and no speedup is claimed.

A whole-app rewrite would also be the wrong scope: the interactive browser UI must still use browser-facing JavaScript/TypeScript (or Rust-generated WebAssembly plus JS bindings), and the present heavyweight mesh Boolean engine is already native code behind the Python `manifold3d` binding. Replacing Python wrappers with Rust does not automatically make that C++ geometry faster. NumPy and OpenCV work is also already performed by native libraries. The likely opportunity is a benchmarked change of kernel/algorithm, not a language rewrite by itself.

## Current implementation facts

- `implementations/agent-01/jewelforge/` contains the Python CAD, validation, export and FastAPI code.
- `implementations/agent-01/web/` and root `index.html` use a browser-based Three.js renderer. The models are loaded as real GLB geometry.
- Source inspection found no `bpy`, Blender runtime, or Blender package dependency in the active modeling code. The generators use Python geometry code, Trimesh and Manifold3D.
- The workspace is currently about 81 MB; the original project limit was under 100 MB. A compiler/toolchain install or large kernel build must not be attempted without checking this budget first.
- The repository's current requirements include Manifold3D, Trimesh, NumPy, SciPy, Shapely, OpenCV, Pillow, FastAPI and related tools. These are the tested baseline, not a proposal to delete them.

## Public GitHub projects reviewed

| Project | What its public repository describes | Relevance | Main reason not to replace the current stack immediately |
|---|---|---|---|
| [Manifold](https://github.com/elalish/manifold) | Native geometry library centered on robust manifold triangle-mesh booleans; language bindings include Python and Rust options. | Strong baseline for CSG/manifold outputs. Already used in this project through the Python binding. | A Rust wrapper over a native kernel changes the calling boundary, not necessarily the expensive kernel. Need same-input parity and performance measurements before switching. |
| [manifold-rust](https://github.com/larsbrubaker/manifold-rust) | Pure Rust port of Manifold; documents Boolean operations, mesh construction, repair-related tools and native/WASM directions. | Most direct Rust candidate for an apples-to-apples mesh CSG benchmark. | Port behavior, feature coverage, memory use, build size and output quality must be tested against our precise ring fixtures; repository claims are not independent project validation. |
| [truck](https://github.com/ricosjp/truck) | Modular Rust B-rep/NURBS geometry, topology, modeling, meshing and STEP-related crates, plus browser/JS-related work. | Candidate if the goal changes from triangle mesh production to analytic, editable B-rep/NURBS jewelry geometry. | A different modeling representation and API, not a drop-in `trimesh` replacement. Existing ring builders, recipes, exports and QC would require adapters and differential tests. |
| [manifold-csg](https://github.com/zmerlynn/manifold-csg) | Safe Rust API around the Manifold C interface, with 2D cross-sections, 3D booleans and build notes for WebAssembly. | Potential low-risk Rust interop experiment if the underlying Manifold engine is retained. | It still wraps C++; it can add native build/FFI and cross-compilation complexity without improving the core algorithm. |
| [brepkit](https://github.com/andymai/brepkit) | Rust B-rep kernel with operations, I/O and a wasm-bindgen layer, according to its repository description. | Interesting browser-native CAD candidate to test against Three.js and our editing goals. | Must independently establish maturity, licensing, feature completeness, and quality on jewelry-like curved and pierced geometry before use. |
| [OpenGeometry](https://github.com/OpenGeometry-io/OpenGeometry) | Rust/WASM CAD core paired with a Three.js-friendly TypeScript layer; repository advertises sweeps, solids, Booleans and STEP export. | Directly relevant to browser modeling without replacing the existing viewer. | A promising candidate, but claims in the repository are not evidence of exact replication, casting suitability, or a performance win on our models. Requires version/license review and fixture tests. |
| [OpenCascade Rust bindings](https://github.com/bschwind/opencascade-rs) | Rust-facing bindings to the OpenCascade C++ CAD kernel, including examples and import/export goals. | Mature-kernel capabilities could bring exact B-rep operations and STEP workflows. | This is Rust calling C++, not a pure-Rust kernel; build/runtime footprint and licensing/distribution need careful review, and large dependencies conflict with the tight workspace constraint. |
| [cadrum](https://github.com/lzpel/cadrum) | Headless OpenCascade wrapper described for native and WebAssembly, with STEP, glTF and STL paths. | Possible pathway for server or browser STEP/B-rep operations. | OCCT is still underneath and the integration/build footprint needs measurement; not an immediate replacement for existing mesh assembly. |
| [Gensolid](https://github.com/LAU-MARS/Gensolid) | Rust B-rep project emphasizing validation and differential tests; its own repository describes it as pre-alpha. | Useful project to watch for checked geometry APIs and testing methodology. | Explicitly early-stage; inappropriate as a production replacement until stable capability and real-world validation are demonstrated. |
| [opencascade-rs fork](https://github.com/scratchcad/scratchcad-occt-rs) | Rust bindings and scripting API over OpenCascade, with build instructions and a C++/CMake toolchain. | Shows possible Rust ergonomics around OCCT. | Adds OCCT/C++ build complexity and is not a pure Rust acceleration path. |

The comparison is based on the linked public repository descriptions and selected README content. No project was cloned, built, licensed for this product, or independently certified by this review.

## Blender and modeling-library direction

The current active pipeline does **not** use Blender to generate the rings. There is no `bpy` import or Blender dependency in the active project. The generator makes procedural geometry using Python and mesh/CAD libraries; Manifold3D handles solid Boolean operations; Three.js displays the actual generated GLB in the browser.

For speed, the next responsible step is to profile existing stages separately:

1. CAD primitive and sweep construction.
2. Boolean input conversion and batch Boolean operations.
3. Tessellation and normal generation.
4. Validation and wall-thickness sampling.
5. Export serialization and browser transfer.

Then optimize measured hot paths (for example, batch CSG where equivalence is verified, avoid duplicate conversions, cache immutable base geometry, and avoid unnecessary full-resolution rebuilds). A language change should be evaluated only after that baseline exists.

## Proposed adoption gates

A Rust candidate must pass all of these before replacing any working implementation:

1. Build in a clean supported environment with documented reproducible toolchain and dependency versions.
2. Run identical parametric test cases for a plain band, pronged stone setting, pierced filigree crown, and a full representative ring.
3. Compare extents, volume/mass, component identities, opening topology, watertightness, connected bodies, wall thickness, and output reloads against the existing system.
4. Inspect multi-angle and macro renders; engineering-valid geometry is not proof of visual fidelity.
5. Benchmark warm and cold runs, p50/p95 wall time, peak RSS, binary/WASM size, and build time. Report actual measurements, never theoretical claims.
6. Require at least a meaningful measured improvement (suggested gate: ≥25% end-to-end on a representative ring build) with no geometry/QC regressions. If speed is not improved, Rust must provide another demonstrated benefit that justifies maintenance cost.
7. Keep the Python implementation as a selectable fallback until cross-platform tests and production export parity pass.
8. Verify all dependency licenses and redistribution terms before adoption.

## Recommended staged path

- **Stage 0 — Current:** preserve Python/Manifold3D/Three.js as the working reference. Do not rewrite all modules.
- **Stage 1 — Profile:** add repeatable timing and memory measurements to the existing benchmark runner; retain model hashes and validation reports.
- **Stage 2 — Isolated spike:** once Rust is installed in a compliant build environment, compare `manifold-rust` with existing Manifold3D on the same closed mesh/Boolean fixtures. Separately test `truck` or OpenGeometry only for features that actually require B-rep/NURBS or in-browser parametric editing.
- **Stage 3 — Boundary:** if a candidate passes gates, introduce one adapter behind the existing Python API or a dedicated WebAssembly worker. Do not migrate the web UI, photo processing, and every service at once.
- **Stage 4 — Expansion:** migrate further only when measured evidence demonstrates correctness, speed or a concrete capability benefit.

## Limits of this investigation

“Search all of GitHub” is not a finite or verifiable task; this report samples repositories directly relevant to Rust CAD kernels, mesh Booleans, OpenCascade bindings and browser CAD. Repository READMEs are project-maintainer descriptions, not independent benchmarks. This environment has no Rust compiler and is near the repository's storage ceiling, so the next engineering action is an environment with an available Rust toolchain and controlled benchmark space—not an untested mass rewrite.
