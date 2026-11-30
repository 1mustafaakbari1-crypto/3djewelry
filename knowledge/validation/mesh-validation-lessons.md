# Shared Knowledge: Geometry Validation & STL Float32 Pitfalls (`agent-01`)

1. **In-Memory Manifold ≠ Float32 STL Validity:** Boolean operations with coplanar grazing surfaces (`bore_cut` at exact `inner_r`) or tangent cap seams (`sphere` unioned onto flat cylinder cap) can remain 2-manifold in double-precision / indexed structures while collapsing vertices within `1e-6` mm into 4-face pinch edges upon Binary STL float32 export.
2. **Never Delete Sliver Faces on a Watertight Mesh:** Removing triangles below an area threshold via `update_faces()` without edge collapse opens boundary holes on previously watertight meshes.
3. **Ray-Cast Micro-Detail Interpretation:** Sampling inward surface rays (`trimesh` + `rtree`) on rings with 0.40–0.45 mm milgrain beads naturally yields `p5_wall_thickness_mm ≈ 0.30–0.42 mm` because rays cross individual micro-beads; separate feature-scale checks from shank structural thickness.
