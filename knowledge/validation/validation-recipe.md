# Geometry validation recipe (what actually works)

## Watertightness gate (from trimesh/ray-cast research)
A mesh passes when ALL hold:
1. `is_watertight` — every edge shared by exactly 2 faces
2. `winding_consistent` — face orientations agree across edges
3. Euler characteristic == 2 for genus-0 solids (rings are genus-1 →
   Euler 0; we check `broken_faces == 0` instead of strict Euler==2
   for ring topology)
4. `volume > 0` (outward normals)
5. `broken_faces == 0`

## Wall thickness (ray-cast)
- Cast inward from face centroids (`min_wall_thickness_ray`).
- **Metric = p10 of ray lengths, not absolute min.** Absolute min picks
  up edge-normal artifacts: a 1.8 mm radial shank wall yields 0.17 mm
  rays near comfort-fit side curvature (verified in-session).
- Filters applied:
  - hit face must FACE the ray: `dot(n_hit, dir) > 0.2` (exit side).
    `dot < 0` hits are the far side THROUGH the finger hole — wrong wall.
  - hit face must not share a vertex with origin face (adjacency).
  - distance floor 0.05 mm.
- rtree required for trimesh ray queries (installed in venv).

## Self-intersection
- Spatial-hash broad phase + Möller tri-tri narrow phase.
- Skip pairs sharing a vertex (adjacent).
- **touch_tol = 0.06 mm**: pairs whose closest vertices are within
  0.06 mm are boolean T-junctions, not structural penetrations. The
  prong↔seat girdle-plane remnants measure 0.052 mm after manifold
  union (found in E2E); real jewelry-scale defects are ≥0.15 mm.
- Do NOT enable self-intersection checks on multi-material combined
  assemblies — stone↔metal setting contacts are intentional.

## Multi-material assembly validation (server endpoint)
- **Per-component**: strict (single solid, watertight, no self-int).
- **Metal union** (cast/printed pattern): strict — must be 1 body.
- **Combined assembly**: relaxed (`expect_single_component=False`,
  `check_self_intersection=False`) — stones are separate by design.
- Assembly `passed = all_ok ∧ metal_union.passed`.

## Repair loop
`repair_mesh` → fill holes (max 12 edges) → re-validate. The pipeline
`run_validation_stage(validate → repair → revalidate)` returns the final
report + whether the mesh changed.
