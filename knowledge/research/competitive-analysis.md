# Competitive Industrial Software Research & Functional Analysis

**Prepared by:** `agent-01`  
**Date:** 2026-11-30  
**Methodology:** Lawful functional reverse engineering via official technical documentation, published engineering whitepapers, public workflows, and independent empirical testing. No proprietary code accessed or reverse-engineered unlawfully.

---

## 1. Professional Jewelry CAD

| Product | Core Kernel & Modeling Paradigm | Observed Key Jewelry Workflows | Documented Exports | Strengths | Weaknesses / Limitations | Opportunities for JewelForge |
|---|---|---|---|---|---|---|
| **Rhino 3D (v7/v8)** | OpenNURBS B-Rep / NURBS surfaces + SubD + Grasshopper visual programming | Revolve, Sweep1/Sweep2 for tapered shanks, FlowAlongSrf for filigree/patterns, RhinoScript/C#/Python automation | 3DM, STEP, IGES, STL, OBJ, 3MF | Extreme geometric freedom; millimeter-accurate NURBS; vast plugin ecosystem; perpetual license | No built-in jewelry-specific stone/prong/ring-rail automation without plugins; manual resizing rebuilds | Provide native parametric jewelry builders (ring rails, prongs, cutters, galleries) without manual surface sweeps |
| **MatrixGold (v4 / Gemvision)** | Rhino NURBS kernel + parametric history & Smart Components | Ring Builder, Gem Studio, Gem on Curve, automated Prong/Bezel/Channel/Halo/Pavé builders, linked stone cutters, dynamic ring resizing that preserves gem proportions | 3DM, STL, OBJ, STEP | Gem-geometry-driven setting generation; parametric edit history propagates edits across dependent prongs & seats; production weight/thickness reports | Windows + Rhino heavy footprint; high commercial cost; steeper dependency-tree learning curve; less direct for organic sculpting | Open, cross-platform browser + Python parametric dependency model with explicit stone-driven setting regeneration and transparent epistemic metadata |
| **RhinoArtisan (v6.8)** | Rhino 7/8 plugin (120+ features) | Scripted band/shank builders, stone placement, pavé/prong tools, Stuller catalog integration, tolerance checks, STL repair, weight & pricing | 3DM, STL, STEP | Combines Rhino NURBS flexibility with jewelry automation and production prep checks | Host-dependent on Rhino; pavé/prong automation still needs manual tuning on irregular stones | Integrate automated tolerance & wall-thickness checks directly into CAD generation + independent QA |
| **3Design** | Dedicated parametric jewelry CAD kernel (history tree) | Jewelry Builder, structured ring/setting/stone workflows, reusable component libraries, built-in sizing variants & material previews | STL, OBJ, CAD interchange | Fast SKU/collection catalog iteration; consistent sizing variants | Closed ecosystem; less flexible than Rhino/Blender for arbitrary freeform/organic art | Expose clean open JSON parametric schemas so designs are version-controlled in Git and reusable across SKUs |
| **CounterSketch (Stuller)** | Guided retail customization on Rhino/Stuller component catalog | Customer-facing customization from sketches/scans or templates; constrained edits mapped to Stuller castable components | Stuller production pipeline / renders | Eliminates invalid custom edits via catalog constraints; live 3D retail preview | Narrow guided customization; not an unrestricted CAD engineering environment | Bridge photo-guided initialization with full open parametric engineering control |
| **JewelCAD** | Proprietary spline/surface jewelry CAD | Freeform spline-based organic jewelry, traditional Asian/international casting workshop adoption | JCD, STL, SLC | Fast for experienced bench/CAD operators on traditional organic motifs | Legacy UI/ecosystem; weak parametric history and non-standard native format | Modern web-native parametric UX with open standards (GLB, 3MF, STL, OBJ+MTL, STEP) |

**Sources:**
- Gitnux (2026), *Top 8 Best Jewellery Designing Software* — https://gitnux.org/best/jewellery-designing-software/
- JewelModel (2026), *MatrixGold 4 Review* — https://jewelmodel.net/blog/matrixgold-4-review-why-professional-jewelry-cad-designers-choose-it
- All3DP (2026), *From Digital Model to Casting: The Best Jewelry CAD Software* — https://all3dp.com/2/jewelry-cad-software-3d-design-jewelry/
- WorldMetrics (2026), *Best CAD Jewellery Software* — https://worldmetrics.org/best/cad-jewellery-software/
- Vogue Fashion Institute (2026), *Rhino vs MatrixGold* — https://www.voguefashioninstitute.com/rhino-vs-matrix-gold-software-which-jewelry-cad-is-right-for-you-in-2026/

---

## 2. 3D Modeling & Sculpting

| Product | Paradigm | Strengths for Jewelry | Limitations |
|---|---|---|---|
| **Blender + JewelCraft** | Polygon/SubD + Sculpting + Geometry Nodes + Cycles/Eevee | Free/open-source; JewelCraft adds gemstones, prongs, cutters, curves, weight estimates; outstanding organic sculpting & ray-traced Cycles rendering | Mesh-based workflow lacks exact B-Rep parametric constraints; boolean cleanup, ring sizing, and casting tolerances require manual checking |
| **ZBrush** | High-density digital clay / voxel & subdivision sculpting | Unmatched micro-relief, heraldic signets, figurative sculpture | No parametric CAD precision, no ring sizing rules, requires decimation & CAD re-integration for stone seats |

---

## 3. Open-Source CAD & Geometry Kernels Evaluated

| Kernel / Library | Geometry Type | STEP Export | Booleans | Headless Linux Suitability (Tested) | Verdict for `agent-01` |
|---|---|---|---|---|---|
| **OpenCascade via `build123d` 0.13.0 / `CadQuery`** | Exact NURBS B-Rep solids | Yes (AP214/AP203 NURBS) | Good, though fillet/boolean fragility on complex jewelry intersections is documented | **FAILED in sandbox**: `cadquery-ocp-novtk` requires `libGL.so.1` (missing in minimal container) & adds ~730 MB to `.venv` (see `/knowledge/failed-experiments/001-occt-headless-libgl.md`) | Adapter interface preserved for desktop/Docker environments with `libGL1`; NOT usable as primary sandbox kernel |
| **Manifold3D 3.5.5** | Exact-topology guaranteed 2-manifold triangle solids | Via custom STEP AP214 `FACETED_BREP` exporter | **Guaranteed watertight 2-manifold CSG** in milliseconds; zero boolean crashes | **PASSED** (1.3 MB wheel, zero system OpenGL dependency, instant execution) | **SELECTED as Primary Parametric Solid Kernel** |
| **Trimesh 5.2.2 + `lib3mf` 2.5.0** | Mesh processing, ray-casting, validation, I/O | No (STL, 3MF, OBJ, GLB) | Delegates to Manifold3D | **PASSED** (755 KB + 1.6 MB wheels) | **SELECTED as Independent QA Validator, Wall-Thickness Raycaster & Export Verifier** |
| **Shapely 2.2.0** | Exact 2D computational geometry (GEOS) | N/A (2D profiles) | Exact 2D offsetting, fillets, profile validation | **PASSED** (2.3 MB wheel) | **SELECTED for 2D Shank/Signet/Filigree Profile Generation** |

**Sources:**
- Druckworks (2026), *OpenSCAD, CadQuery or build123d for AI CAD* — https://druckworks.eu/guides/openscad-or-build123d-with-ai
- Forgent3D (2026), *Which CAD code should AI write?* — https://www.forgent3d.com/en/blog/ai-cad-languages
- CADAGEN (2026), *build123d vs CadQuery* — https://cadagen.com/en/blog/build123d-vs-cadquery

---

## 4. Reconstruction & Computer Vision

- **Photogrammetry (COLMAP, OpenMVG/OpenMVS, Meshroom):** Excels on textured, matte objects, but **severely degrades on polished precious metals and transparent gemstones** due to view-dependent mirror speculars and internal refraction/dispersion creating inconsistent feature correspondences.
- **Mitigation documented in industrial jewelry capture:** Cross-polarized lighting (linear polarizer on lights + orthogonal analyzer on lens) suppresses mirror speculars; matte removable scanning spray enables shape capture; **gemstones must be measured and modeled parametrically separately** rather than trusting raw photogrammetry meshes.
- **Neural reconstruction (NeRF / 3D Gaussian Splatting):** 3DGS captures perceptual appearance of reflective/transparent jewelry better than classic MVS (ISPRS 2026 comparative study), but does **not** directly output editable parametric CAD assemblies or guaranteed watertight tolerances.
- **JewelForge Strategy:** Combine confidence-aware multi-view/single-view CV analysis (silhouette extraction, inner-ring ellipse fitting, specular/HSV alloy & gemstone segmentation, reference scale calibration) with **parametric CAD priors** and explicit epistemic tagging (`OBSERVED` / `MEASURED` / `USER-SUPPLIED` / `INFERRED` / `UNKNOWN`).

**Sources:**
- Tashvi AI (2026), *How Photogrammetry Creates 3D Models of Existing Jewelry* — https://tashvi.ai/blog/photogrammetry-creates-3d-models-existing-jewelry
- ISPRS Archives (2026), *Comparative evaluation of 3D reconstruction with Photogrammetry, NeRF, and 3DGS* — https://isprs-archives.copernicus.org/articles/XLVIII-2-W12-2026/89/2026/isprs-archives-XLVIII-2-W12-2026-89-2026.pdf
- Enoni Macro Photogrammetry Guide — https://www.enoni.de/wp/macro-photogrammetry/

---

## 5. Visualization, Rendering & Manufacturing Software

- **Real-time Web Rendering:** **Three.js** with `PMREMGenerator` + studio softbox environment lighting, `ACESFilmicToneMapping`, `MeshPhysicalMaterial` (`metalness`, `roughness`, `transmission`, `ior`, `dispersion`, `thickness`, `attenuationColor`) and **glTF 2.0 / GLB** (`KHR_materials_transmission`, `KHR_materials_ior`, `KHR_materials_dispersion`) provides physically motivated browser inspection while clearly distinguishing real-time PBR rasterization from full spectral path-traced caustics (Blender Cycles / KeyShot / V-Ray).
- **Manufacturing Preparation:**
  - **Formlabs PreForm / Castable Wax & Wax 40 Resin:** Print supports are NOT casting sprues; filigree down to 0.3 mm wire; structural walls 0.5–0.75 mm+; solid sections > 4 mm should be shelled (0.7 mm wall) with drain holes to prevent ash defects and burnout investment cracking.
  - **EOS Precious M080 / CooksonGold DMLS:** 75 mm dia × 90 mm max build envelope; minimum wall 0.3 mm (geometry dependent); feature detail 0.20–0.25 mm; XY accuracy ±0.10 mm; requires powder removal holes and support removal allowance.
  - **Materialise Magics / Autodesk Netfabb / i.materialise:** Mesh repair, wall-thickness analysis, hollowing/latticing, minimum cast walls 0.6–0.8 mm (1.0 mm recommended for durability), small embossed/engraved details ≥ 0.35 mm width × 0.4 mm height, minimum 3 drain holes ≥ 1.5 mm for hollow casts.

**Sources:**
- Formlabs (2021), *Introduction to Casting for 3D Printed Jewelry Patterns* — https://formlabs-media.formlabs.com/filer_public/cb/16/cb16362f-506a-4b40-bee3-d67b33aefdf7/castable_wax_casting_guide.pdf
- Formlabs (2017), *Jewelry 3D Printing: Basic Design Parameters, Supports, and Orientation* — https://media.formlabs.com/m/3d8d183d3454c130/original/Jewelry-3D-Printing-Basic-Design-Parameters-Supports-and-Orientation-ENUS-P-.pdf
- 3DPrint.com (2024), *CooksonGold EOS Precious M080 Interview* — https://3dprint.com/223015/3d-printing-gold-and-other-precious-metals-with-cookson-gold-we-interview-david-fletcher/
- i.materialise, *5 Essential 3D Modeling Tips for 3D Printed Jewelry* — https://i.materialise.com/blog/en/3d-modeling-tips-for-3d-printed-jewelry/
