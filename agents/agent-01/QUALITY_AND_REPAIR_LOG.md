# Quality Inspection & Defect Repair Log (`agent-01`)

Every defect documented below was caught by executing our real geometry validation, STL/3MF/OBJ round-trip loaders, and unit tests.

## Defect 1 — Open Manifold Loops in `sweep_open_tube(..., cap_ends=False)`
- **Where:** `rail` (solitaire head), `scrolls` (filigree ring), `bail` (pendants), `make_oval_link` (cable chain), `frame` (brooch).
- **Symptom:** `trimesh_to_manifold` returned empty `Manifold` (`vol = 0.00 mm³`) because an open tube with duplicate endpoint was not topologically stitched.
- **Repair:** Implemented `sweep_closed_tube` with periodic tangents, parallel-transport frames, and holonomy twist closure so closed loops stitch `N-1 -> 0` seamlessly.
- **Revalidation:** All 19 categories produced watertight, positive-volume manifolds.

## Defect 2 — Prong Cap Sphere Tangent Seam Causing Float32 STL Non-Manifold Edges
- **Where:** `sweep_open_tube(..., cap_ends=True)` in `jewelforge/cad/kernel.py`.
- **Symptom:** In-memory Manifold was watertight (`5245` verts), but after exporting to Binary STL / 3MF / OBJ and reloading, float32 vertex deduplication merged 4 tangent-seam vertices (`dist = 0.0`), leaving 8 non-manifold 4-face edges.
- **Repair:** Replaced the boolean sphere caps (`mf + s0 + s1`) with native hemispherical cosine-ring dome caps directly inside the single tube mesh.
- **Revalidation:** Reloaded STL, 3MF, OBJ, GLB, GLTF, and STEP AP214 all returned `valid=True`, `all_watertight=True`.

## Defect 3 — Unsafe Face Deletion on Already-Watertight Meshes in `repair_mesh_safely`
- **Where:** `jewelforge/validation/repair.py`.
- **Symptom:** Removing `121` tiny sliver triangles (`area < 1e-10`) on an already-watertight milgrain/engraved ring via `update_faces(valid_mask)` punched `146` open boundary holes into the mesh.
- **Repair:** Restricted zero-area face deletion strictly to non-watertight meshes (`not before.is_watertight`); watertight manifold meshes preserve their exact topology without destructive triangle removal.
- **Revalidation:** `test_independent_critic_ring_bore_accuracy` passed (`verdict=PASS`, `inner_diameter_error=0.0004 mm`).

## Defect 4 — Coplanar Inner Bore Subtraction Grazing `d_shape`, `filigree`, and `signet` Shanks
- **Where:** `jewelforge/cad/builders.py` (`_build_ring_shank`, `ring_filigree`, `ring_eternity`, `ring_signet`).
- **Symptom:** Subtracting a 72-segment cylinder of exact `inner_r` from an 80-segment ring shank whose inner wall already lay at `r = inner_r` created 88–128 4-face pinch edges upon float32 STL serialization.
- **Repair:** Removed redundant `bore_cut` from `_build_ring_shank` (since every 2D profile already enforces `x >= 0 => r >= inner_r`) and offset head/signet safety bore cutters to `inner_r - 0.01` mm.
- **Revalidation:** STL edge-count histograms for Filigree (`{2: 29784}`), Eternity (`{2: 14604}`), and Signet (`{2: 6414}`) verified 100% pure 2-manifold edges on reload.
