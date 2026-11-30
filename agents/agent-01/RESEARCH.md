# Research notes — agent 01, 2026-11-30

Public documentation review only; no trials, reverse engineering, version-specific hands-on comparison or independent product benchmarks were performed. Absence from this table means **not researched**, not unsupported. Dates/versions reflect the cited pages, not installed versions.

| Product / evidence | Documented workflow or capability | Decision and gap |
|---|---|---|
| [Rhino 8 STL documentation](https://docs.mcneel.com/rhino/8/help/en-us/fileio/stereolithography_stl_import_export.htm); [Rhino 9 objects](https://docs.mcneel.com/rhino/9/help/en-us/information/rhinoobjects.htm) | NURBS and SubD; meshing for STL, STL has no material attributes; mesh closure diagnostics. | Prefer an exact CAD kernel for future engineering. Current implementation is only triangulated geometry. |
| [MatrixGold training](https://gemvision.com/store/matrixgold-instructorled-class) | Vendor describes parametric history and rendering training. | Jewelry-specific history is a useful benchmark; we have parameter regeneration, not a feature-history editor. |
| [CadQuery documentation](https://cadquery.readthedocs.io/_/downloads/en/stable/pdf/) | Scriptable parametric modeling, OpenCascade, STEP and mesh export. | Candidate for a later B-rep backend; not installed or benchmarked here due to resource/time constraints. |
| [Trimesh documentation](https://trimesh.org/trimesh.html) | Edge incidence-based watertightness and mesh repair operations. | This prototype independently implements an edge count but cannot replace independent validation or repair. |
| [Materialise Magics](https://www.materialise.com/en/industrial/software/magics-data-build-preparation) | Vendor describes CAD/mesh editing, automatic fixing and build preparation. | No comparable repair or build prep implemented. |
| [Formlabs casting guide](https://formlabs.com/global/white-papers/introduction-to-casting-for-3d-printed-jewelry-patterns/) | Process/material-specific considerations for shell thickness, filigree and casting. | No universal threshold is imposed; no manufacturing profile is validated. |
| [Unity photogrammetry workflow](https://unity3d.com/files/solutions/photogrammetry/Unity-Photogrammetry-Workflow_2017-07_v2.pdf) | Reflective/transparent surfaces frustrate matching; polarized illumination can help diffuse capture. | Single view is ambiguous; manual image preview is not reconstruction. |
| [Three.js GLTF discussion](https://discourse.threejs.org/t/how-to-correctly-display-the-materials-of-gltf/56116) | Environment reflections affect material appearance. | Three.js scene uses a generated studio environment; not a measured HDR capture or optical simulation. |

Not yet investigated sufficiently: RhinoArtisan, 3Design, JewelCAD, CounterSketch, ZBrush, Blender scripting, build123d, FreeCAD, CGAL, Manifold3D, COLMAP, OpenMVG/OpenMVS, Meshroom, KeyShot, V-Ray, PreForm, Netfabb, CalculiX and specific suppliers. No competitive ranking is defensible.
