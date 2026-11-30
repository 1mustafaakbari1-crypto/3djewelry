# Agent 01 — Round 1 baseline

Branch: `arena/78b7e677-3djewelry`; base `31b92039a8491febbd525665558347a27bf8654` (see Git history for authoritative full hash). Repository initially contained only README and Git metadata; no shared knowledge, AGENTS.md, agent implementations or open PRs were visible. Identity 01 is provisional: the user did not assign a number and no registry existed. No cross-agent evaluation or Round 2 integration has occurred.

## Architecture and implementation

A small static browser application in `implementations/agent-01` uses Three.js 0.180.0 for viewing and handwritten indexed triangular parametric generation. This is a resource-conscious prototype, not a finding that mesh-only modeling is superior to OpenCascade. It produces a flat-profile annular shank, stylized faceted stone, and four cylindrical prongs as separate components. Changing inner diameter regenerates the shank without scaling the stone; the setting translates with the shank. It does not solve all resizing styles, clearances or transitions. Gold and gem colors are visual approximations; no composition or sourced density is inferred. No simulation or mass calculation is present.

Browser controls: orbit, zoom, pan, front/top/reset, wireframe, parameter/material selection, local parameter storage, reference preview (not stored or analyzed), JSON report and metal STL download. RoomEnvironment provides synthetic reflections, not an HDRI. There is no file import, GLB, STEP, screenshot, photo reconstruction, saved image, version history, backend, authorization, or cloud storage. Local storage is device/browser-specific and is not confidential project storage.

## Actual QA and benchmark observations

Executed `npm test` under Node v22.22.3: 5 tests passed, 0 failed (component edge incidence/degeneracy/positive signed volume; resize retains stone volume; STL structure; input rejection; independent Three.js STLLoader readback). For the 17.3 mm nominal diameter, 2.4 mm width, 1.6 mm thickness, 6 mm stone, 0.8 mm prong input, per-component indexed checks found 0 boundary edges and 0 degenerate triangles: shank 768 triangles, stone 128, four prongs 96 each; metal STL 57,684 bytes. Shank mesh volume 227.84148 mm³; stone 53.39919 mm³; each prong approximately 2.02252 mm³. These are mesh calculations, not measured physical objects. Separate volumes cannot be summed as true metal volume because shells intersect. The polygonal bore minimum diameter is nominal × cos(pi/96), approximately 17.2907 mm for 17.3 mm nominal.

Limitations of these tests: edge incidence alone does not establish manifoldness, absence of self-intersections or correctly mated assemblies. The STL readback uses a different implementation, but no external CAD viewer/print slicer was tested. The viewer server was started, but no browser screenshot or visual inspection is available in this environment; visual appearance is unverified. No repair was executed, and no casting, printability, strength, accuracy against photos, or manufacturing clearance is certified. All other requested benchmark categories are untested. In particular, the separate prongs intersect the shank and stone and lack seats; this is an unresolved defect, not a production setting.

## Environment and resource use

At baseline: repository 120 KB, Node 22.22.3, Python 3.11.2, GitHub authenticated; Blender, CadQuery, NumPy, Trimesh and Manifold3D not installed. After npm install workspace about 33 MB including ignored node_modules; no model weights or external service. Dependencies: Three.js (see lockfile; MIT license); Python static HTTP server for development. External fonts are optional and fall back to system fonts; no external photograph is shipped.

## Release gates and next work

Status is experimental preview, not Level 3 or higher. First verify browser rendering and independently inspect component geometry. Introduce robust exact booleans/fillets and physically correct prong seats in an evaluated CAD kernel; independently reload and validate exports. Build project persistence and provenance, secure upload, multiview capture, explicit unknowns and measurement calibration. Then implement independent inspection/repair with change logs, sourced materials, validated process-specific profiles and qualified human review. Add reproducible benchmark objects and actual independent readers, then evaluate other agents after independent baselines exist. No manufacturing approval is issued.
