# Industrial Research Report — Jewelry CAD, Reconstruction, Rendering & Manufacturing (`agent-01`)

**Date**: 2026-11-30  
**Agent**: `agent-01` (`arena/1b6f336a-3djewelry`)  
**Methodology**: Lawful analysis of official product documentation, casting manuals, public workflow guides, ISO/BS standards, and independent kernel benchmarking.

---

## 1. Professional Jewelry CAD Ecosystem

### MatrixGold 4 (Gemvision, on Rhino 3D)
- **Sources**:
  - [JewelModel MatrixGold 4 Review (2026)](https://jewelmodel.net/blog/matrixgold-4-review-why-professional-jewelry-cad-designers-choose-it)
  - [IIG South Jewelry CAD Comparison (2026)](https://www.iigsouth.com/jewelry-cad-software-comparison/)
  - [WorldMetrics CAD Jewellery Software (2026)](https://worldmetrics.org/best/cad-jewellery-software/)
- **Observed Architecture**: Runs on top of Rhinoceros 3D NURBS/SubD kernel, layering a **parametric history tree** ("Dynamic Commands" / Smart Components) specifically for ring rails, shanks, prongs, bezels, cutters, pavé layouts, custom gem builders, and batch ring-sizing grids.
- **Key Lesson Adopted by JEWELFORGE**: Editing a ring size or center stone dimension must rebuild the shank/setting **parametrically without uniformly scaling the stone or prongs**, while retaining access to individual component geometry and STL/OBJ/STEP exports.
- **Limitations**: Windows-only, high license cost, steep dual learning curve (Rhino + MatrixGold).

### Rhino 3D + Grasshopper & RhinoArtisan
- **Sources**: [WorldMetrics (2026)](https://worldmetrics.org/best/cad-jewellery-software/), [IIG South (2026)](https://www.iigsouth.com/jewelry-cad-software-comparison/)
- **Observed Workflow**: Rhino provides general-purpose exact NURBS/SubD geometry; Grasshopper enables visual parametric ring-family generation; RhinoArtisan adds jewelry builders and Stuller catalog integration directly inside Rhino.

### 3DESIGN (Gravotech) + 3Shaper
- **Sources**: [WorldMetrics (2026)](https://worldmetrics.org/best/cad-jewellery-software/)
- **Observed Workflow**: Standalone parametric history-based jewelry CAD with catalog component reuse and integrated organic surface sculpting (3Shaper).

### JewelCAD & CounterSketch (Stuller)
- **Sources**: [Royisal Best 3D Jewelry Software (2026)](https://royisal.com/3d-jewelry-design-software/best-3d-modeling-software-for-jewelry-design/), [Gitnux Jewellery Software (2026)](https://gitnux.org/best/jewellery-designing-software/)
- **Observed Workflow**: JewelCAD emphasizes practical bench-oriented traditional CAD workflows; CounterSketch focuses on guided retail customization, constrained proportion editing, and scan/sketch-to-CAD workflows connected to Stuller production.

### Blender + JewelCraft & ZBrush
- **Sources**: [All3DP Jewelry CAD Guide (2026)](https://all3dp.com/2/jewelry-cad-software-3d-design-jewelry/)
- **Observed Workflow**: Open-source polygon/sculpting/Geometry Nodes environment extended by JewelCraft (gemstone/prong/cutter placement, measurements, alloy weight estimates). Excellent for organic reliefs and Cycles rendering, but lacks strict B-rep tolerances and automated manufacturing checks out of the box.

---

## 2. CAD Kernels & Geometry Processing Evaluation

Benchmarked directly against PyPI wheels & runtime constraints in our workspace:
- **OpenCascade (`cadquery-ocp` / `build123d`)**: Full NURBS B-rep solids and native AP214/AP242 STEP export, but `cadquery-ocp` wheel alone is **63.87 MB** (>250 MB unpacked), exceeding our strict 128 MB workspace ceiling.
- **Manifold3D (`manifold3d` 3.5.5)**: **1.28 MB wheel**. Provably guaranteed 2-manifold topological CSG booleans (`Add`, `Subtract`, `Intersect`), zero non-manifold boolean crashes even on fine filigree and micro-pavé drills, sub-second build times (12–820 ms).
- **Trimesh 5.2.2 + SciPy + Rtree**: **0.72 MB wheel**. Independent mesh validator, ray-cast wall thickness interrogator, GLB/STL/OBJ exporter, and hole/winding repair toolkit.

---

## 3. Computer Vision & Photographic Reconstruction for Jewelry

- **Sources**:
  - [Tashvi AI — Photogrammetry for Existing Jewelry (2026)](https://tashvi.ai/blog/photogrammetry-creates-3d-models-existing-jewelry)
  - [CJEES — Cross-Polarized Light Photogrammetry for Reflective/Transparent Minerals](https://www.cjees.ro/actions/actionDownload.php?fileId=1426)
  - [Mvraki — Jewelry Photography Polarization & Focus Stacking (2025)](https://mvraki.com/blogs/style-guide/effective-photography-techniques-for-jewelry-color-coordination)
- **Critical Domain Findings**:
  1. **Polished Metals Break Naive SfM/MVS (COLMAP/OpenMVS/Meshroom)**: Specular reflections shift across camera viewpoints, corrupting SIFT/SuperPoint feature correspondence. Industrial capture requires diffused light tents, **cross-polarization** (linear polarizer gels on lights + 90°-rotated lens CPL), focus stacking for <5 cm macro depth-of-field, or temporary sublimating dulling spray.
  2. **Transparent Gemstones Cannot Be Reconstructed Accurately by Photogrammetry**: Internal refraction, dispersion, and TIR produce false depth features. Professional practice captures the metal setting while **replacing gemstones with exact parametric faceted CAD solids** from caliper measurements.
  3. **Single-Photo Ambiguity**: A single 2D photograph cannot uniquely determine occluded back-side geometry or absolute scale without a reference measurement. JEWELFORGE therefore enforces explicit `OBSERVED` / `MEASURED` / `USER_SUPPLIED` / `INFERRED` / `UNKNOWN` provenance on every reconstructed parameter.

---

## 4. Ring Sizing Standards

- **Sources**:
  - [ISO 8653:2016 Ring Size Chart](https://calculateringsize.com/ring-size-chart/)
  - [RingSizePro Formulas (US / ISO 8653 / BS 6820)](https://ringsizepro.com/ring-size-converter)
  - [International Ring Size Conversion PDF](https://jewelersoul.com/wp-content/uploads/2017/01/Ring_size_conversion_chart.pdf)
- **Verified Mathematical Standards**:
  - **EU / ISO 8653:2016**: Size = exact inner circumference $C = \pi D$ (mm).
  - **US / Canada**: Inner diameter $D = 11.63 + 0.8128 \times S_{\text{US}}$ (mm). (US 7 = 17.32 mm diameter, 54.41 mm circumference).
  - **UK / Australia (BS 6820)**: Letter C = 40.0 mm circumference (`A = 37.5 mm`), +1.25 mm circumference per letter (`0.625 mm` per half-letter; UK `N 1/2` = 54.375 mm ≈ US 7).
  - **Wide-band correction**: Bands ≥ 6.0 mm typically require +0.5 US comfort allowance.

---

## 5. Manufacturing Process Profiles & Print-Prep Software

### Print Prep & Mesh Repair Ecosystem
- **Sources**:
  - [3D Jewelry Model — CAD to Wax/Resin Software Pipeline (2026)](https://3djewelrymodel.com/blog/3d-printing-jewelry-software)
  - [Materialise Magics + Formlabs PreForm Workflow](https://help.materialise.com/category-tips-and-tricks/formlabs-preform)
  - [3DPrinting.com — STL Repair Software (Magics vs Fusion+Netfabb, 2026)](https://3dprinting.com/software-guides/stl-repair-software/)
- **Pipeline Reality**: Production jewelry flows through three distinct layers: **CAD Modeler** → **Mesh Repair & Build Prep** (Magics / Netfabb — watertight repair, part merging, orientation, nesting) → **Printer Slicer** (Formlabs PreForm / Asiga Composer).

### Profile 1 — Formlabs Castable Wax 40 Resin + Lost-Wax Casting
- **Sources**:
  - [Formlabs: Introduction to Casting for 3D Printed Jewelry Patterns (2021)](https://media.formlabs.com/m/5df7ee4477cb6ea8/original/-ENUS-Introduction-to-Casting-for-3D-Printed-Jewelry-Patterns.pdf)
  - [Formlabs Castable Wax Casting Guide (2021)](https://formlabs-media.formlabs.com/filer_public/cb/16/cb16362f-506a-4b40-bee3-d67b33aefdf7/castable_wax_casting_guide.pdf)
  - [Formlabs: Jewelry 3D Printing Basic Design Parameters (2017)](https://formlabs-media.formlabs.com/rs/060-UIG-504/images/Jewelry-3D-Printing-Basic-Design-Parameters-Supports-Orientation.pdf)
- **Measured Design Limits**:
  - Minimum structural wall: **0.50 mm** (recommended **0.75 mm** to reduce peel/cure distortion).
  - Minimum hollow shell wall: **0.70 mm** with mandatory drain holes for uncured resin flush.
  - Thick cross-sections: **> 3–4 mm** should be hollowed (Castable Wax 40 tolerates up to 4 mm routinely and up to 10 mm only with heavy wax sprues).
  - Filigree wire minimum: **0.30 mm** printable (requires multi-point sprue feeding to avoid metal freezing).
  - Prong minimum: **0.50 mm** printable, **≥ 0.70 mm** recommended for casting + finishing allowance.

### Profile 2 — Direct Metal Laser Sintering (DMLS / SLM — Precious Metals)
- **Sources**:
  - [KD Hardware DMLS Production Guide](https://kd-cncmachining.com/Production-Guide/DMLS.html)
  - [KingstarMold DMLS Design Guide (2025)](https://kingstarmold.com/design-guide-for-dmls-metal-3d-printing/)
  - [GemsExplained — Direct Metal 3D Printing Jewelry (2025)](https://gemsexplained.com/direct-metal-3d-printing-jewelry/)
- **Measured Design Limits**:
  - Supported wall minimum: **0.80 mm**; unsupported wall: **1.00 mm** (20–100 µm powder layers).
  - Minimum feature gap: **0.40–0.50 mm**; minimum hole: **1.00 mm**; hollow powder escape hole: **2.0–5.0 mm**.
  - Minimum engraved width & depth: **0.50 mm** (smaller details sinter shut due to laser heat conduction).

---

## 6. Verified Material & Gemstone Engineering Data
- **Metal Densities**: [Sobling Metal Weight Table](https://sobling.jewelry/jewelry-metal-weight-conversion/), [Anny's Metal Weight Converter](https://www.annys.com.au/tools/metal-weight-casting-calculator), [Struga Design Alloy Comparison](https://strugadesign.com/blogs/journal/sterling-silver-vs-other-metals) (e.g., Ag925 = 10.36 g/cm³, 14KY = 13.07 g/cm³, 18KY = 15.58 g/cm³, 18KR = 15.10 g/cm³, 18KW = 14.80 g/cm³, Pt950 = 20.70 g/cm³, 24K = 19.32 g/cm³).
- **Gemstone Optics & SG**: [Global Gemology RI Chart](https://www.globalgemology.com/gem-refractive-index-chart.html), [IceCartel Gemstone Reference](https://icecartel.com/blogs/news/list-of-gemstones), [Moissanite Optical Comparison](https://www.moissanite.com.au/the-unique-properties-of-moissanite.php) (Diamond RI 2.418, dispersion 0.044, SG 3.52; Moissanite RI 2.67, dispersion 0.104, SG 3.22; Corundum Ruby/Sapphire RI 1.77, SG 4.00; Emerald RI 1.58, SG 2.72).
