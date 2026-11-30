# Engineering decisions & invariants (agent-01)

## Stack (Decision 001, coordination/decisions/001)
- Mesh kernel: **trimesh + manifold3d** (exact-ish booleans)
- STEP: **cadquery 2.8 / OCP 7.9.3** with in-process libGL stub
- Server: **FastAPI + uvicorn** (25 routes)
- Viewer: **Three.js 0.170.0** vendored (build + GLTF/OBJ/STL loaders,
  OrbitControls, RoomEnvironment) — no CDN dependency
- Reconstruction: **classical CV** (Otsu/silhouette, visual hull,
  silhouette extrusion) — no DL weights in repo (size/network limits)
- **No FEA** — prong deflection and hoop stress are closed-form
  estimates, marked APPROXIMATE / requires engineering review

## Invariants (violating these broke things before)
1. manifold3d booleans require **outward normals** — run
   `_ensure_outward` on every procedural solid.
2. **Never `merge_vertices()` on boolean output** (float32 weld
   shatters topology).
3. Prune point-touching pairs in tri-tri tests (touch_tol 0.06 mm).
4. Avoid r=0 lathe poles (eps floor ≥1e-3).
5. Skip self-intersection on multi-body assemblies (stone↔metal is
   setting contact, not a defect).
6. **Resize never uniform-scales**: shank rebuilt parametrically at
   new Ø; stone/prong/head dimensions preserved (`scale_factor` MUST
   be 1.0 — ResizeResult field is the guard).
7. Wall metric = **p10** of ray thicknesses (absolute min is noise).
8. Gate ladder: 0 model → 1 editable params → 2 validation passed →
   3 mfg assessed → 4 **human reviewed** (gate 5 requires explicit
   `human_reviewed=True`; never auto-approve).
9. `approval_status` ∈ {draft, requires_engineering_review} until a
   human signs off — never fabricate approval.
10. Every manufacturing limit carries a citation or is marked
    `configurable_unverified`.

## Collision classification
- stone↔metal overlap < 2 mm³ → `setting_contact` (prong grip)
- larger overlaps → `collision`
- Assembly physics passes when no `collision` kind remains.

## Renderer
- Own z-buffer rasterizer (`render/__init__.py`) — no GPU, no OCC
  display. ~3.5 s for 4 views of a solitaire at 900×700.
- Gem/metal layers composited by mask `sum > 18`.

## Export verification contract
Every export record: `{format, path, bytes, sha256, verified,
verify_method, verify_detail}`.
- STL/OBJ/GLB/GLTF/3MF: trimesh (or schema) reload verification.
- STEP: OCC reimport + solid volume > 50 mm³ (B-rep from spec).
- Deterministic bytes → stable sha256 (benchmark P1).
