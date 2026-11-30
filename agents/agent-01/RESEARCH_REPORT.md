# Competitive & Technical Research Report (`agent-01`)

**Date:** 2026-11-30  
**Scope:** Sections 03.A–03.F (Professional Jewelry CAD, 3D Sculpting, CAD/Mesh Kernels, Photographic Reconstruction, Real-Time & Optical Rendering, Manufacturing & Casting Preparation)

---

## 1. Professional Jewelry CAD (Lawful Documentation & Workflow Analysis)

### 1.1 Rhino 3D (McNeel) + Grasshopper
- **Sources:** [Gitnux 3D Jewelry CAD Review](https://gitnux.org/best/3d-jewelry-cad-software/), [WorldMetrics Ring Design Software](https://worldmetrics.org/best/ring-designing-software/), [Gitnux Jewelry Making Software](https://gitnux.org/best/jewelry-making-software/)
- **Observed Workflow:** NURBS surface & solid modeling combined with Subdivision (SubD) modeling and Grasshopper visual node-graph parametric automation. Stores native `.3dm` models and exports `.step`, `.stl`, `.3mf`, `.obj`.
- **Technical Methods:** Analytical NURBS curves/surfaces, lofting/sweeping along ring-rail curves, boolean unions/differences, Grasshopper graph-driven ring-size families.
- **Strengths:** Exact surface continuity (G1/G2), millimeter precision, unrestricted custom geometry, strong STEP/STL export.
- **Weaknesses / Limitations:** Lacks built-in jewelry-domain stone libraries, automatic stone-seat cutters, or casting/prong manufacturability rules without plugins or custom Grasshopper scripts.
- **Opportunity for JewelForge:** Adopt Rhino-style parametric rail/profile sweeping and component hierarchy while embedding native stone-seat cutters, prong builders, and automatic manufacturing checks out of the box.

### 1.2 MatrixGold (Gemvision)
- **Sources:** [Gitnux Jewelry CAD](https://gitnux.org/best/3d-jewelry-cad-software/), [WorldMetrics](https://worldmetrics.org/best/ring-designing-software/)
- **Observed Workflow:** Parametric jewelry plugin atop Rhino with dynamic history ("Dynamic Commands"). Stone-setting construction (prongs, bezels, pavé, halos, galleries) maintains parametric links to the gem dimensions and ring rail.
- **Strengths:** Ring sizing automatically regenerates shank and shoulder proportions while preserving stone size and setting clearances; integrated gemstone library and manufacturing-aware setting tools.
- **Weaknesses:** Windows-only commercial license, proprietary Rhino dependency, closed ecosystem.
- **Opportunity for JewelForge:** Implement an explicit parent-child parametric dependency graph where resizing the inner ring diameter regenerates only the shank and shoulder transitions while locking gemstone dimensions, prong diameters, and seat depths.

### 1.3 RhinoArtisan (formerly RhinoGold ecosystem)
- **Sources:** [Gitnux Top 10 Jewelry CAD 2026](https://gitnux.org/best/jewelry-cad-software/)
- **Observed Workflow:** Rhino-native jewelry plugin (120+ features) using scripted parametric builders for rings, settings, bands, pricing/weight estimation, and STL/STEP export.
- **Strengths:** Fast repeatable solid regeneration from controlled parameters; practical lost-wax and CNC outputs.

### 1.4 3Design (Vision Numeric / Gravotech)
- **Sources:** [Gitnux](https://gitnux.org/best/3d-jewelry-cad-software/), [WorldMetrics](https://worldmetrics.org/best/ring-designing-software/)
- **Observed Workflow:** Standalone jewelry CAD with a feature-history parametric tree, dedicated ring/shank wizards, stone placement, and STEP/STL export.
- **Strengths:** Full parametric history tree designed specifically for jewelry edit propagation and size families.

### 1.5 CounterSketch (Gemvision) & JewelCAD
- **Sources:** [Toolworthy JewelCraft/CounterSketch Review](https://www.toolworthy.ai/tool/jewelcraft)
- **Observed Workflow:** CounterSketch targets retail interactive customization from curated modular libraries; JewelCAD uses traditional surface/Boolean jewelry modeling popular in Asian manufacturing hubs.

---

## 2. 3D Modeling, Sculpting & Open-Source Jewelry Extensions

### 2.1 Blender + JewelCraft (v2.18.0-blender4.2.0)
- **Sources:** [Toolworthy JewelCraft Review](https://www.toolworthy.ai/tool/jewelcraft), [FluidDesigner Docs](https://fluiddesigner.co.uk/download/), [BlenderNation](https://www.blendernation.com/2023/11/16/jewel-creation-with-blender-full-course-and-asset-library/)
- **Observed Features (GPL-3.0):**
  - Parametric gemstone primitives & custom Boolean stone-seat cutters
  - Prong & bezel generators
  - Real-time alloy weight estimation from mesh volume × alloy density
  - 2D Gem Map overlays & JSON/HTML design reports
- **Weaknesses:** Mesh-based (lacks native B-Rep STEP export); standard Blender Booleans can produce non-manifold edges if not paired with an exact manifold solver or post-repair (which is why Blender jewelry courses historically pair it with Netfabb Basic for repair).

---

## 3. CAD & Engineering Geometry Kernels

### 3.1 OpenCascade / CadQuery / build123d
- **Sources:** [CADAGEN build123d vs CadQuery](https://cadagen.com/en/blog/build123d-vs-cadquery), [HysenLabs build123d](https://hysenlabs.com/projects/gumyr-build123d), [Anerco build123d-cpp](https://github.com/Anerco/build123d-cpp), [GrandpaCAD](https://grandpacad.com/en/blog/openscad-vs-cadquery-vs-build123d)
- **Technical Findings:**
  - Both CadQuery and build123d wrap OpenCASCADE (`cadquery-ocp-novtk`).
  - **Strengths:** Exact analytical B-Rep solids, native NURBS, edge filleting, native STEP AP214/AP203 import/export.
  - **Weaknesses:** Heavy binary dependency (`cadquery-ocp-novtk` wheel = 63.73 MB + `scipy` 33.74 MB; ~391 MB RAM on import, ~1.25 s cold start); OpenCASCADE fillet/Boolean kernel can fail on complex tangent jewelry overlaps.

### 3.2 Manifold3D + Trimesh
- **Sources:** [Hivebook Trimesh](https://hivebook.wiki/wiki/trimesh-python-library-for-triangular-mesh-processing), [DEV STL Pre-Flight Check](https://dev.to/zeal3d/stop-emailing-broken-stls-to-your-manufacturer-automate-the-pre-flight-check-4iel), [Mesh Topology Basics](https://3d-geospatial.com/3d-geospatial-fundamentals-for-digital-twins/mesh-topology-basics/)
- **Technical Findings:**
  - `manifold3d` (1.29 MB wheel) implements a guaranteed-manifold topological Boolean kernel—every valid Boolean output is watertight and 2-manifold by construction, rejecting non-manifold inputs explicitly.
  - `trimesh` (0.72 MB wheel) provides ray-mesh intersection (essential for ray-cast wall thickness inspection), Euler number, signed volume, hole filling, normal/winding repair, and GLB/GLTF/STL/OBJ/3MF I/O.
  - **Limitation:** Pure triangle mesh representation lacks analytical NURBS edge filleting and requires a dedicated STEP serializer (e.g., `FACETED_BREP` ISO 10303-21) for CAD exchange.

---

## 4. Reconstruction & Computer Vision for Jewelry

### 4.1 Photogrammetry (COLMAP / OpenMVG / OpenMVS / Meshroom) & Neural Methods (NeRF / 3DGS)
- **Sources:** [Tashvi.ai Jewelry Photogrammetry](https://tashvi.ai/blog/photogrammetry-creates-3d-models-existing-jewelry), [Cross-Polarized Light Photogrammetry (CJEES/ResearchGate)](https://www.researchgate.net/publication/349590295_Digital_3D_models_of_Minerals_and_Rocks_in_a_nutshell_Enhancing_scientific_learning_and_cultural_heritage_environments_in_Geosciences_by_using_cross-polarized_light_photogrammetry), [ISPRS 2026 Comparative Evaluation](https://isprs-archives.copernicus.org/articles/XLVIII-2-W12-2026/89/2026/isprs-archives-XLVIII-2-W12-2026-89-2026.pdf)
- **Critical Finding:** Traditional SfM-MVS fails severely on jewelry because:
  1. **Polished gold/platinum** exhibits view-dependent mirror reflections (keypoint detectors track reflected studio lights instead of metal surface).
  2. **Transparent gemstones (diamonds, sapphires)** exhibit internal refraction, total internal reflection, and dispersion, generating false internal features and collapsed geometry.
  3. **Scale < 5 cm** suffers shallow Depth of Field (DoF).
- **Industrial Mitigation:**
  - Cross-polarized diffuse lighting (polarizer on lights + 90° analyzer on lens) or removable matte spray for metal.
  - **Hybrid Parametric-Prior Reconstruction:** Reconstruct/measure the metal frame & gemstone dimensions separately, then instantiate mathematically exact faceted gemstone solids into parametric seats—never try to photogrammetrically triangulate diamond facets from raw photos!
  - **Single-Photo Limitation:** A 2D photo cannot uniquely resolve depth/backside surfaces; systems MUST separate `OBSERVED`/`MEASURED` dimensions from `INFERRED`/`UNKNOWN` back/inner dimensions and request user calibration (known ring size or stone mm).

---

## 5. Visualization & Gemstone Optical Rendering

### 5.1 Three.js / WebGL PBR vs Offline Path Tracing
- **Sources:** [DEV Diamond WebGL Three.js](https://dev.to/prodiamadmin/how-we-built-a-diamonds-3-billion-year-journey-in-webgl-threejs-gsap-2014), [Three.js Materials Guide](https://tessl.io/registry/skills/github/cloudai-x/threejs-skills/threejs-materials)
- **Technical Findings:**
  - Metals require `PMREMGenerator` HDR/studio environment maps (`RoomEnvironment` + softboxes), `metalness = 1.0`, calibrated roughness (`0.06–0.14` polished, `0.28–0.45` brushed), and ACES Filmic tone mapping—without an environment map, metallic PBR renders black or flat!
  - Gemstones use `MeshPhysicalMaterial` with `flatShading: true` on faceted cuts, real `ior` (e.g., 2.417 diamond), `transmission: 1.0`, `dispersion` (supported in modern Three.js), `thickness`, and `attenuationColor`.
  - **Honest Optical Distinction:** Real-time WebGL transmission approximates single/screen-space refraction and does NOT compute multi-bounce internal total internal reflection (TIR) or photon-mapped caustics like Cycles/LuxCore/KeyShot.

---

## 6. Manufacturing & Casting Guidelines (Sourced Limits)

### 6.1 Formlabs Castable Wax & Castable Wax 40 (SLA Lost-Wax Casting)
- **Sources:** [Formlabs Introduction to Casting](https://media.formlabs.com/m/5df7ee4477cb6ea8/original/-ENUS-Introduction-to-Casting-for-3D-Printed-Jewelry-Patterns.pdf), [Formlabs Basic Design Parameters](https://media.formlabs.com/m/3d8d183d3454c130/original/Jewelry-3D-Printing-Basic-Design-Parameters-Supports-and-Orientation-ENUS-P-.pdf)
- **Sourced Limits:**
  - Recommended layer height: **25 µm** for fine jewelry detail.
  - Minimum wall thickness: **0.5 mm** (distorts at 0.3 mm; **0.75 mm** recommended for clean printing & finishing allowance).
  - Minimum prong diameter: **0.5 mm** structural minimum (**0.7–1.0 mm** recommended for stones ≥ 4–8 mm).
  - Minimum filigree wire diameter: **0.3 mm** (fragile, needs dense spruing).
  - Thick cross-sections: > **3–4 mm** (Castable Wax) or > **10 mm** (Castable Wax 40) should be hollowed to **0.7 mm** shell walls with resin drain holes to avoid investment cracking during **732 °C** burnout.

### 6.2 Direct Precious Metal 3D Printing (SLM / DMLS — Cooksongold EOS M080/M100)
- **Sources:** [3DPrint.com Cooksongold / David Fletcher](https://3dprint.com/223015/3d-printing-gold-and-other-precious-metals-with-cookson-gold-we-interview-david-fletcher/), [GemsExplained DMLS](https://gemsexplained.com/direct-metal-3d-printing-jewelry/), [3ClickManufacture](https://www.3clickmanufacture.com/casting-precious-metals/)
- **Sourced Limits:**
  - Build volume (EOS M080): **75 mm Ø × 90 mm H**.
  - Minimum wall thickness: **0.3 mm** absolute minimum on M080 (**0.6–0.8 mm** recommended for gold/silver wearability).
  - Detail resolution: **200–250 µm** (0.20–0.25 mm); XY dimensional tolerance **±100 µm (±0.10 mm)**.
  - Minimum clearance between separate/moving parts: **0.30 mm** to prevent sintering/casting fusion.
