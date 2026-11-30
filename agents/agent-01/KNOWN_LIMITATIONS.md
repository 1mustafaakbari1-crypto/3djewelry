# Known Limitations & Incomplete Features (`agent-01`)

This report explicitly records every approximation, constraint, and incomplete capability.

1. **CAD Kernel & STEP Export (`FACETED_BREP` vs Analytical NURBS):**
   - Because `cadquery-ocp-novtk` + `scipy` exceeded our lean workspace/startup target (63.73 MB wheel + ~391 MB RAM), we built on `manifold3d` + `trimesh`.
   - Our ISO 10303-21 STEP AP214 exporter writes valid closed-shell `FACETED_BREP` solids in millimeters, **not** analytical NURBS surfaces. An optional OpenCascade (`build123d`) adapter is documented for larger deployments (`INCOMPLETE` for NURBS STEP in this round).
2. **Photographic Reconstruction (`INCOMPLETE` for arbitrary real-world uncalibrated multi-view SfM):**
   - `jewelforge.vision` implements deterministic foreground segmentation, specular glare risk detection, HSV metal/gem classification, and silhouette/bore parameter inference with strict `OBSERVED`/`INFERRED`/`UNKNOWN` tagging.
   - It does **not** run full dense SfM/MVS or neural radiance field reconstruction on arbitrary cluttered backgrounds or non-parametric sculptural reliefs. Single-photo depth & occluded surfaces remain `UNKNOWN`/`INFERRED`.
3. **Physics & Casting Simulation (`APPROXIMATE`):**
   - Structural mechanics (Castigliano curved-beam ring pinch & Euler-Bernoulli cantilever prong bending) and casting physics (Chvorinov solidification modulus $M = V/A$ & linear shrinkage) are **analytical closed-form approximations**.
   - Full 3D finite-element stress concentration (e.g., CalculiX `.inp` solver) and molten-metal Navier-Stokes CFD are **not** executed (`INCOMPLETE` external solver adapter).
4. **Optical Rendering vs Path Tracing:**
   - The Three.js WebGL studio uses `MeshPhysicalMaterial` (`ior`, `transmission`, `dispersion`, `RoomEnvironment` PMREM) for real-time preview. It does **not** compute multi-bounce internal Total Internal Reflection (TIR) fire or spectral caustics (which require offline path tracing like Blender Cycles / LuxCore).
   - Note: Three.js WebGL `MeshPhysicalMaterial` clamps `ior` at `2.333` in some shader uniforms, slightly understating diamond's true `2.417` IOR in real-time preview.
5. **CNC Undercut & Multi-Axis Toolpath Simulation (`INCOMPLETE`):**
   - The `cnc_milling` profile performs geometric/thickness checks and flags complex pierced/interlocking items as `REQUIRES ENGINEERING REVIEW`, rather than computing full 5-axis ball-endmill collision toolpaths.
6. **Live Browser Visual Screenshot Capture:**
   - Headless Chromium/Playwright was not pre-installed in the offline sandbox; WebGL rendering was verified via unit/API tests, GLB/GLTF round-trip reload, and live HTTP asset verification.
