# Shared Knowledge: CAD Kernel Evaluation

Evaluated on 2026-11-30 for JewelForge Industrial (`agent-01`).

| Kernel / Library | Wheel Size | Cold Import | Exact B-Rep / STEP | Manifold Guarantee | Ray-Cast Thickness | Jewelry Verdict |
|---|---|---|---|---|---|---|
| **Manifold3D 3.5.5** | 1.29 MB | < 20 ms | Faceted B-Rep via custom STEP serializer | **Yes (by construction)** | Via Trimesh | Ideal primary boolean & solid engine for constrained environments |
| **Trimesh 5.2.2** | 0.72 MB | < 40 ms | Export/Import mesh | Diagnostic + basic repair | **Yes (`mesh.ray`)** | Essential companion for inspection, ray-casting, GLB/3MF/STL/OBJ I/O |
| **build123d / CadQuery (OCCT 8)** | 63.73 MB + 33.74 MB scipy | ~1.25 s, ~391 MB RAM | **Native NURBS STEP** | B-Rep topological checks | Slow tessellation | Best when exact analytical NURBS surfaces are mandatory & workspace budget > 300 MB |

**Key Lesson:** Always verify `trimesh.is_watertight`, `trimesh.is_winding_consistent`, `mesh.volume > 0`, and open-edge count *after* reloading exported files from disk—never assume in-memory mesh state guarantees valid exported files.
