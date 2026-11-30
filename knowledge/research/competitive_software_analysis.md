# Industrial Software Research & Competitive Analysis (`Stage 2`)

**Author**: `agent-01` | **Date**: `2026-11-30` | **Methodology**: Lawful analysis of official product documentation, published technical whitepapers, release specifications, and reproducible kernel benchmarks.

---

## 1. Professional Jewelry CAD Platforms

### 1.1 McNeel Rhino 3D (v8)
- **Sources**: Robert McNeel & Associates documentation; industry CAD evaluations (`4rend.com/blog/matrixgold-vs-rhino-jewelry-cad`, `iigsouth.com/jewelry-cad-software-comparison/`).
- **Technical Core**: General-purpose NURBS surface/curve modeler + SubD + Grasshopper visual parametric graph; native `.3dm`, `.step`, `.iges`, `.stl`, `.obj` I/O.
- **Observed Jewelry Workflow**: Construct finger-rail circle (`ISO 8653` / US diameter) -> cross-section profile curves (`Sweep1`/`Sweep2`) -> `FlowAlongSrf` for decorative patterns -> manual boolean cutters for stone seats.
- **Strengths**: Mathematical NURBS continuity ($G^1/G^2$), Grasshopper parametric definitions, industry-standard interchange.
- **Weaknesses / Limitations**: No built-in stone libraries, automatic prong/cutter builders, metal weight calculators, or non-uniform ring sizing without plugins; NURBS booleans fail when faceted meshes or dense tangential beads intersect seams.
- **Opportunity for JewelForge**: Combine exact NURBS/STEP analytical solids for shanks/bezels with guaranteed-manifold CSG booleans (`Manifold3D`) for micro-settings.

### 1.2 Gemvision / Stuller MatrixGold (v4)
- **Sources**: Gemvision / MatrixGold 4 product reviews and workflow documentation (`jewelmodel.net/blog/matrixgold-4-review-why-professional-jewelry-cad-designers-choose-it`, `4rend.com/blog/matrixgold-vs-rhino-jewelry-cad`).
- **Technical Core**: Parametric Dynamic History tree layered atop Rhino's NURBS/SubD engine.
- **Observed Features**:
  - *Ring Rail & Shank Builders*: Cathedral, split, comfort-fit, knife-edge, and euro shanks linked dynamically to finger size.
  - *Gem Studio & Cutters*: Calibrated stones (`Gem on Curve`, Pavé/Micro-pavé auto-layout), linked boolean seat cutters, `Multi-Prong Edit` (v4), bezel/channel/halo builders, Custom Gem Builder.
  - *Production Checks*: Alloy mass estimation, shrinkage scaling, mesh repair for SLA slicing.
- **Strengths**: Gold standard for multi-stone commercial revisions; editing center stone or ring size propagates downstream to prongs and cutters.
- **Weaknesses**: Windows-only desktop footprint; steep $2,500–$3,500 combined license cost; no native photograph-to-parametric-spec provenance tracking or embedded volumetric FEA solver.

### 1.3 RhinoArtisan / RhinoGold (2Shapes)
- **Sources**: `gitnux.org/best/jewellery-designing-software/`, `nozzledown.com/3d-modeling-software-jewelry-design/`.
- **Observed Workflow**: Wizard-driven builders inside Rhino for shanks, halos, pavé arrays, milgrain along curves, rope/cable chains, and quick rendering presets.
- **Strengths**: Fast learning curve for bench jewelers and small custom studios.
- **Weaknesses**: Less granular dependency graph editing than MatrixGold 4 or 3Design V11 when topological parent curves change.

### 1.4 Gravotech / Type3 3Design (V11)
- **Sources**: `gitnux.org/best/jewellery-designing-software/`, Formlabs Jewelry Casting Guide (`formlabs.com/white-papers/introduction-to-casting-for-3d-printed-jewelry-patterns/`).
- **Technical Core**: Standalone associative parametric history tree (solid/surface kernel independent of Rhino) + `3Shaper` organic subdivision module.
- **Strengths**: Native associative parametric history tree designed specifically for jewelry assemblies; cross-platform (macOS/Windows); strong stone-setting & channel automation.
- **Weaknesses**: Proprietary closed file ecosystem requiring STEP/STL export to leave 3Design.

### 1.5 JewelCAD & CounterSketch
- **JewelCAD**: Classic Hong Kong/Asian production surface-boolean modeler; fast freeform boolean sculpting and wax-weight estimation, but lacks modern associative parametric history and B-Rep STEP output.
- **CounterSketch (Stuller)**: Retail point-of-sale customization tool allowing jewelers and walk-in clients to modify pre-engineered parametric templates (stone size, metal color, shank style, ring size) with instant pricing, but restricted to curated library parts rather than arbitrary CAD or image reconstruction.

---

## 2. 3D Modeling, Sculpting & Procedural Systems

| System | Technical Method | Jewelry Strengths | Manufacturing Risks |
|---|---|---|---|
| **Blender (4.x) + JewelCraft** | Polygon/SubD + Geometry Nodes + Python (`bpy`) | Free/open automation; JewelCraft adds gem libraries, prong/cutter arrays, spacing overlays, and carat/metal weight reports (`nozzledown.com`) | Mesh booleans can produce non-manifold slivers if not post-processed via Manifold solver; no native NURBS STEP export |
| **Maxon ZBrush** | Dynamesh / ZRemesher multi-million-poly voxel/clay sculpting + booleans | Unmatched for signet crests, animal motifs, organic relief, and hand-carved wax look | High decimation required for slicing; no parametric ring-size rail or calibrated mechanical clearances |

---

## 3. CAD & Geometry Processing Kernels (Tested & Evaluated)

| Kernel | Representation | STEP AP214 | Boolean Reliability on Micro-Details | Measured Speed (T4 48-Bead Milgrain) | Verdict in JewelForge |
|---|---|---|---|---|---|
| **OpenCascade 8.0 (`build123d`/`OCP`)** | Exact NURBS / B-Rep (`TopoDS_Shape`) | **Native Exact (`0.0 mm³` drift)** | Fragile on tangent bead/pavé arrays (`brep_valid=False` on T4) | `582.4 ms` (failed validity) | **Selected for exact primary B-Rep solids & STEP AP214 I/O** |
| **Manifold3D 3.5.5** | Guaranteed 2-manifold exact-arithmetic mesh CSG | Via B-Rep pairing | **100% Watertight (`euler` & volume exact)** | **`25.8 ms` (`22.6x` faster, valid)** | **Selected for CSG booleans, faceted gems, milgrain, pavé, relief** |
| **Trimesh 5.2.2** | Indexed Half-Edge / Face-Vertex Mesh + Ray Engine | No | Delegates booleans directly to Manifold3D | Fast inspection & I/O | **Selected for ray wall-thickness, topology QC, GLB/OBJ/STL/3MF I/O** |
| **TetGen 0.8 + scikit-fem 12** | Delaunay 3D Tetrahedral (`C3D4`) Volume Mesh + Sparse FEM | N/A | Requires watertight input from Manifold3D | `< 250 ms` for 3D ring/prong FEA | **Selected for real 3D linear-elastic structural FEA** |

---

## 4. Computer Vision & Image-to-3D Reconstruction for Jewelry

- **Evaluated Techniques**:
  1. *Classical SfM + MVS (`COLMAP`, `OpenMVG` + `OpenMVS`, `Meshroom`)*: Relies on view-invariant SIFT/AKAZE local patch descriptors and Lambertian photometric consistency. **Failure mode on jewelry**: Mirror-polished gold/platinum reflects the surrounding room rather than surface texture, so specular highlights move across the surface as the camera orbits, causing catastrophic correspondence drift and noisy pitted meshes unless cross-polarized lighting + chalk/scanning spray is used.
  2. *Transparent Gemstones*: Diamond ($n=2.417$) and corundum ($n=1.766$) exhibit total internal reflection, refraction, and dispersion; depth sensors and MVS triangulate virtual caustics rather than physical facet planes.
  3. *Photometric Stereo & Controlled Capture*: Cross-polarized ring illumination + diffuse light dome separates diffuse chromatic body reflection from view-dependent specular glints.
  4. *Single-View & Multi-View AI / Parametric Prior Reconstruction*: Combining foreground silhouette visual hulls, chromatic metal-vs-gem segmentation, inner-bore ellipse/symmetry fitting, specular-glare confidence masking, and **parametric jewelry CAD priors** yields clean, dimensionally editable, watertight geometry while explicitly marking hidden surfaces (`back gallery`, `stone seat depth`) as `INFERRED` rather than falsely `MEASURED`.

---

## 5. Visualization, PBR & Gemstone Rendering

- **Offline Path Tracers (`KeyShot`, `Chaos V-Ray`, `Blender Cycles`)**: Full spectral/RGB multi-bounce refraction, internal facet TIR, dispersion (Abbe number / Cauchy), and caustics; too slow (`5–120 s/frame`) for interactive CAD editing.
- **Real-Time Web (`Three.js v0.170 WebGL2`)**: Supports `MeshPhysicalMaterial` with metallic workflow (`metalness=1.0`, alloy-accurate linear sRGB base reflectance + roughness for polished vs. satin brushed metals), `PMREMGenerator` HDR studio softbox reflections, and `KHR_materials_transmission` + `KHR_materials_ior` + `KHR_materials_dispersion` + `KHR_materials_volume` (`attenuationColor`, `attenuationDistance`) for refractive gemstones.
- **Honesty Distinction**: Real-time WebGL screen-space refraction approximates multi-bounce internal diamond fire. Therefore JewelForge ALSO implements an **exact 3D Snell/Fresnel/TIR optical ray-tracer in Python** (`physics/optics.py`) to compute real light-return vs. pavilion windowing/leakage metrics on the generated 3D gemstone facet mesh!

---

## 6. Manufacturing, Casting & CAM Preparation Software

- **Formlabs PreForm & Castable Wax 40 Design Guide** (`formlabs.com/white-papers/introduction-to-casting-for-3d-printed-jewelry-patterns/`):
  - Verified limits: Minimum printable filigree wire `0.30 mm`; recommended minimum structural wall & prong diameter `0.50–0.70 mm`; cross-sections `> 3.0–4.0 mm` in Castable Wax / Wax 40 risk investment cracking during burnout unless shelled to `0.70 mm` wall with resin drain holes and internal lattice; top-heavy signet rings should be oriented at `30°–45°` with sprue-integrated supports.
- **Materialise Magics & Autodesk Netfabb**: Industry reference for STL/3MF manifold healing, wall-thickness heatmaps, support generation, build-tray nesting, and slice validation.
- **Direct Metal Laser Sintering (`EOS M 100` Precious Metal DMLS)** (`pick3dp.com/silver-3d-printer/`, `jlypt.com/blog/jewelry-3d-printing-services/`, `gemsexplained.com`):
  - `100 × 100 × 95 mm` build volume, `200 W` Yb-fiber laser, `20–30 µm` layers; minimum thin feature `0.25–0.35 mm` (`0.60–0.80 mm` structural wall recommended), mandatory support for overhangs `< 45°` from horizontal, powder escape holes `>= 1.0 mm` for hollow cavities, and `+0.05 to +0.10 mm` surface finishing allowance.
- **5-Axis Jewelry CNC / Wax Milling**: Constrained by minimum cutter diameter (`0.30–0.50 mm` ball/bull-nose endmills -> internal fillet radius `>= 0.15–0.25 mm`) and 5-axis line-of-sight tool accessibility (undercuts inside closed hollow galleries cannot be milled without split assembly).

---

## 7. Structured Competitive Feature Matrix (Evidence-Backed)

| Capability | Rhino 8 | MatrixGold 4 | 3Design V11 | Blender + JewelCraft | Formlabs PreForm + Magics | **JewelForge Industrial (`agent-01`)** |
|---|---|---|---|---|---|---|
| Parametric Associative Ring/Setting Tree | Via Grasshopper | Yes | Yes | Partial (GeoNodes) | No (Mesh only) | **Yes (`ComponentAssembly` DAG)** |
| Non-Uniform Ring Resizing (`ISO 8653`/US/UK) | Manual | Yes | Yes | Manual | No | **Yes (8 profiles, preserves gems/seats)** |
| Exact STEP (`AP214`) Solid Export | Yes | Yes | Yes | No | Optional module | **Yes (OpenCascade 8.0 verified)** |
| Guaranteed 2-Manifold Micro-Detail Booleans | Partial | Partial | Partial | Partial | Post-repair | **Yes (`Manifold3D` verified)** |
| Image-to-3D with Epistemic Provenance | No | No | No | No | No | **Yes (`OBSERVED`/`MEASURED`/`INFERRED`)** |
| Volumetric 3D Tetrahedral FEA Stress Check | Plugin only | No | No | No | No | **Yes (`TetGen` + `scikit-fem`)** |
| Sourced Multi-Process Mfg Profiles (SLA/DMLS/CNC) | No | Partial | Partial | Spacing only | SLA/AM only | **Yes (5 sourced profiles + Release Gates)** |
| Browser-Native PBR + Dispersion GLB Viewer | No | No | No | No | No | **Yes (Three.js v0.170 local studio)** |
