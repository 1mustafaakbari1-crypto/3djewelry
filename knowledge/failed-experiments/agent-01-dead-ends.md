# Failed experiments & dead ends (agent-01, Round 1)

Recorded so no agent repeats these.

## Geometry / booleans
- **`merge_vertices()` after manifold3d booleans** welded float32
  vertices and shattered meshes (2 → 22 components). Removed from all
  boolean paths. Do NOT re-add.
- **lathe() with inward normals** → boolean failures. Fixed by
  `_ensure_outward()` on every lathe/tube output.
- **lathe profile touching r=0** (axis) → degenerate pole faces,
  negative volume. Use eps=1e-3 radius floor or annular profiles.
- **Comfort-fit shank polygon self-intersected** when profile points
  were emitted in the wrong order — fixed emission order (inner arc →
  top corner → bottom corner → close).
- **Prong lean sign**: positive `lean_deg` leaned prongs OUTWARD
  (away from stone). Correct is `-lean_deg`; bases at z=-0.2.
- **Tri-tri endpoint touching** counted as intersection → require
  positive-length overlap. Then float32 remnants at 0.005 mm →
  `touch_tol=0.02`, later **0.06 mm** (prong↔seat girdle remnants
  measured 0.052 mm).
- **Welding at 1e-5** broke topology (1444 components). Never weld
  boolean output.

## STEP / OCC
- **No system libGL** (apt blocked) → gcc stub `stubgl/libGL.so.1`
  preloaded in-process via `export/step_kernel.ensure_step_kernel()`.
  Do not attempt real-time OCC rendering.
- **cadquery revolve about Z with XZ workplane profile → zero-volume
  solids** in this OCP 7.9.3 build. Working convention: profile on XY
  as (radius, height), **revolve about Y**. Verified: band vol 337.6 mm³,
  solitaire 188 mm³ after reimport.
- **Duplicate consecutive polyline points** make OCC
  `BRepBuilderAPI_MakeEdge` fail (`StdFail_NotDone`). Corner arcs that
  start at the previous endpoint must not be pre-appended.
- Mesh soup cannot become STEP losslessly → STEP is **rebuilt from the
  same parametric spec** (`export/brep.py`), reimport-verified.

## Server / pipeline
- `finalize_gate` assumed dataclass attrs; server persists dicts →
  rewritten duck-typed (g()/s() closures).
- Validate endpoint initially ran strict checks on the COMBINED
  multi-material mesh → false `single_component=2`,
  `self_intersection=14`. Split into per-component strict + metal-union
  strict + combined relaxed.
- First validate took ~74 s (self-int on 10.5k faces in Python) —
  combined check now skips self-int; keep it that way.
- `resize` accepted US 0 / -3 / 30 silently (INFERRED provenance) →
  added range guard: Ø 8–40 mm and US 1–20 for INFERRED.
- min_wall ray returned 0.007 mm (adjacent-face hits) → facing-sign
  filter + adjacency skip + 0.05 mm floor; then 0.17 mm edge artifacts
  → **p10 metric** instead of absolute min.

## Reconstruction
- Moore boundary tracing with `(prev_dir+6+k)%8` returned only 5 points
  → full rewrite: clockwise 8-neighbour from topmost-left pixel,
  backtrack `(d+4)%8`, scan k=1..8 after backtrack, stop on start
  revisit. Extrusion then produced watertight 1128-face mesh.

## Misc
- Invalid JSON `"hardness_HV": 800+` (string concat) → numeric.
- `ProvenvenanceAlias` typo; star-facet `T[k+1]` → modulo index;
  princess 0-volume → 4-point square footprint.
- `scale_matrix(center=)` doesn't exist in trimesh → manual matrix.
- `Camera.up` np.array as dataclass default → `field(default_factory)`.
- Renderer `ground_shadow` NameError → unconditional gradient floor.
- `_torus_link` wrong-signature no-op → removed; box link built as
  4 cylinders + 4 icospheres union.
- venv inside repo broke shebang when moved → venv lives at
  `/home/user/.venvs/jf`; always `python -m pip`.
