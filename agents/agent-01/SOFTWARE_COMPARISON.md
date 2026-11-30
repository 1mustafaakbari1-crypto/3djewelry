# Competitive Software Feature Comparison (`agent-01`)

| Capability | Rhino 3D + Grasshopper | MatrixGold | 3Design | Blender + JewelCraft | CadQuery / build123d | **JewelForge Industrial (`agent-01`)** |
|---|---|---|---|---|---|---|
| **Geometry Representation** | NURBS + SubD + Mesh | NURBS (Rhino core) | Solid + Surface | Polygon Mesh | Exact B-Rep (OCCT) | Manifold3D CSG + Parametric Hierarchy + Faceted B-Rep STEP |
| **Parametric History** | Grasshopper graphs | Dynamic History | Feature Tree | Modifier Stack (partial) | Python script | Declarative Component Spec + Versioned Project Store |
| **Non-Uniform Ring Sizing** | Via Grasshopper script | Native automated | Native wizard | Manual / script | Scripted | Built-in ISO 8653:2016 engine preserving stone/head |
| **Jewelry Coverage** | General (manual) | Comprehensive | Comprehensive | Rings/Pendants/Gems | General CAD | Rings (7 types), Earrings (3), Necklaces/Chains, Bracelets, Cufflinks/Brooch |
| **Faceted Gemstone Cuts** | Plugin/Script | Built-in library | Built-in library | Built-in primitives | Scripted | True watertight 3D cuts (Round Brilliant, Princess, Emerald, Oval, Cushion, Pear, Baguette) |
| **Photo-to-3D Inference** | Manual background trace | Manual trace | Manual trace | Manual trace | None | Confidence-aware segmentation, glare detection, calibration & provenance labels |
| **Alloy Mass & Physics** | Volume only (no FEA) | Volume/weight | Volume/weight | Weight report | Volume/inertia | Mass + Analytical beam/prong stress, thermal expansion, Chvorinov casting risk, TIR/Fresnel optics |
| **Automated Mesh Repair** | Manual MeshRepair | Rhino tools | Limited | External (Netfabb) | N/A (B-Rep) | Built-in topology + ray-cast thickness + audit-logged safe repair & critic loop |
| **Manufacturing Profiles** | External | Partial checks | Partial checks | None | None | 5 sourced profiles (SLA Castable Wax, SLM Precious Metal, CNC, Investment Casting, Wax Mold) + 5 Release Gates |
| **Web PBR Viewer** | Desktop / Rhino3dm | Desktop | Desktop | Desktop | Desktop / VSCode | Built-in Three.js WebGL Studio (HDR Studio PMREM, IOR/Dispersion gems, cross-section, measurement) |
| **STEP Export** | Native NURBS STEP | Native NURBS STEP | Native STEP | No (Mesh only) | Native NURBS STEP | ISO 10303-21 AP214 `FACETED_BREP` STEP (verified closed shell; NURBS adapter optional) |
| **License / Footprint** | Commercial (~$995) | Commercial (~$7k+) | Commercial | GPL-3.0 (~1 GB) | Apache-2.0 (~250 MB) | MIT (< 35 MB active footprint) |
