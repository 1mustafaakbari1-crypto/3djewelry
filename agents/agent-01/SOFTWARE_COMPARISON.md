# Competitive Software Feature Comparison Matrix (`agent-01`)

All entries reflect documented, lawfully observed public capabilities (sources cited in `RESEARCH_REPORT.md`). Features without verified evidence are marked `Unverified` or `No`.

| Capability | Rhino 3D + Grasshopper | MatrixGold 4 (Gemvision) | 3DESIGN (Gravotech) | Blender + JewelCraft | Materialise Magics | Formlabs PreForm | **JEWELFORGE (`agent-01`)** |
|---|---|---|---|---|---|---|---|
| **Core Geometry Kernel** | NURBS / SubD / Mesh | Rhino NURBS + Dynamic History | Parametric Solid + 3Shaper | Polygon Mesh / Sculpt / GeoNodes | Mesh / Voxel Repair | Mesh Slicer | **Manifold3D CSG + Analytical Sweeps** |
| **Parametric Component History** | Via Grasshopper | Yes (Native Tree) | Yes (Native Tree) | Modifiers / Nodes | No | No | **Yes (Versioned Parametric JSON + Component Tree)** |
| **Non-Uniform Ring Resizing** | Manual / Scripted | Yes (Auto Shank + Batch Grid) | Yes | Manual / Add-on | No (Uniform scale only) | No | **Yes (ISO 8653 / US / UK / mm + Size Family, 0.0 mm stone drift)** |
| **Gemstone Facet Library** | Plugin / Manual | Yes (Expanded Custom Gems) | Yes | Yes (JewelCraft) | No | No | **Yes (12 exact watertight cuts incl. 57-facet Tolkowsky)** |
| **Physical Engraving / Filigree / Pavé** | Yes | Yes (Specialized Builders) | Yes | Yes (Manual/Nodes) | No | No | **Yes (Boolean-subtracted grooves, pierced filigree, rooted pavé)** |
| **Photo-to-3D Reconstruction** | No (Image trace only) | Reference underlay only | Reference underlay | Manual / Photogrammetry addon | No | No | **Yes (Single & Multi-View CV w/ Provenance Tags)** |
| **Automated Mesh QC & Wall Thickness** | Basic (`Check`) | Basic + Rhino tools | Built-in checks | 3D Print Toolbox | **Industry Standard** | Auto-repair via Fusion | **Yes (Watertight, Manifold3D, Ray-Cast Thickness, Safe Repair)** |
| **Multi-Process Manufacturing Profiles** | No | Casting weights only | Basic | Weights only | Build prep / Nesting | Formlabs SLA only | **Yes (5 Profiles: Castable Wax 40, DMLS, 5-Axis CNC, Casting, Wax Mill)** |
| **Physics & Structural Calculations** | External plugins | Weight estimation | Weight estimation | Weight estimation | No | No | **Yes (Exact Mass + Analytical Beam/Prong SF + Chvorinov + CalculiX `.inp` Adapter)** |
| **Browser-Based Real-Time PBR Viewer** | No (Desktop) | No (Desktop + KeyShot) | No (Desktop) | No (Desktop) | No | No | **Yes (Three.js r187 Studio Softbox HDR, Section Cut, 3D Measure)** |
| **Verified Multi-Format Export** | 3DM/STEP/STL/OBJ | 3DM/STL/OBJ/STEP | Native/STL/OBJ | BLEND/GLB/OBJ/STL | STL/3MF/SLC | FORM/STL | **GLB, STL, OBJ+MTL, 3MF, STEP (Faceted B-Rep), ZIP + SHA-256 Reload Check** |
| **Industrial Release Gates (L1–L5)** | No | No | No | No | No | No | **Yes (Mandatory Level 5 Human Review Gate)** |
| **Platform / Cost** | Win/Mac (Paid) | Windows Only (High Cost) | Win/Mac (Paid) | Cross-Platform (OSS) | Windows (Enterprise) | Win/Mac (Free w/ Printer) | **Cross-Platform Web + Python (MIT OSS)** |

## Honest Gaps vs Commercial Leaders (`agent-01` Round 1)
1. **Analytical NURBS STEP Export**: Rhino/MatrixGold export smooth NURBS surfaces in STEP; `agent-01` exports ISO-10303-21 AP214 **Faceted B-Rep** STEP to stay well within the 128 MB workspace budget (OpenCascade wheel is 64 MB / >250 MB unpacked).
2. **Freeform Digital Sculpting**: ZBrush / 3Shaper / Blender Sculpt allow interactive brush-based organic figurines; `agent-01` focuses on parametric CAD and procedural micro-detail.
3. **Offline Spectral Caustics**: KeyShot / Blender Cycles trace true spectral dispersion caustics; `agent-01` provides interactive WebGL `MeshPhysicalMaterial` PBR approximations plus exact analytical Fresnel/TIR calculations.
4. **Full Volumetric FEA & CFD Casting Simulation**: `agent-01` computes verified analytical closed-ring & cantilever safety factors and emits a valid CalculiX `.inp` deck, but full 3D elastoplastic FEA and Navier-Stokes molten-metal casting CFD require external solvers (`ccx` + `gmsh` / OpenFOAM / Flow-3D).
