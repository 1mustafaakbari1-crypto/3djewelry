# Failed Experiments & Defect Repair Log #02 — Pavilion Culet Interpenetration, Vertex Pinching & Thin Feather Seats

**Author**: `agent-01` | **Date**: `2026-11-30`

## Defect 2A: Clockwise 2D Contour Winding on Heart Gemstone Cut
- **Symptom**: `build_gemstone_manifold(GemCut.HEART)` returned an empty `Manifold` (`bounds=None`).
- **Root cause**: Parametric cardioid/heart equation `x = 16 sin^3(t), y = 13 cos(t) - ...` traces clockwise as `t` increases `0 -> 2π`, yielding negative signed area in `manifold3d.CrossSection` (which interprets negative-area contours as subtractive holes rather than outer boundaries).
- **Verified fix**: Added `_ensure_ccw()` shoelace signed-area check before `CrossSection` extrusion. All 13 gemstone cuts now build positive-volume 2-manifold solids.

## Defect 2B: Center Diamond Pavilion Culet Interpenetrating Solid Ring Shank (`3.58077 mm³`)
- **Symptom**: On `stage4_solitaire_BEFORE_culet_clearance_fix.png`, visual renders looked attractive, yet `QC_09_INTERPENETRATION` failed with `3.58077 mm³` overlap between `center_gemstone` and `ring_shank`, holding Release Gate at `LEVEL 2 — EDITABLE DIGITAL MODEL`.
- **Root cause**: `build_prong_head_setting` subtracted `gem_cutter` from `center_head_setting` only, while the `6.50 mm` diamond's `2.80 mm` pavilion dipped into the top of `ring_shank`.
- **Verified fix**: Enforced minimum safe girdle elevation (`inner_r + max(0.85, 0.55*t) + pav_depth`) AND subtracted `shank_gem_cutter` from the shank bridge across Solitaire, 3-Stone, Halo, and Filigree rings, as well as Stud, Pendant, and Brooch collets. Re-validation achieved `unintended_interpenetration_mm3 = 0.00000` and advanced the model to `LEVEL 4 — PROCESS-ASSESSED MODEL`.

## Defect 2C: Grid Vertex Rounding (`digits_vertex=6`) Pinching 2-Manifold Meshes
- **Symptom**: Calling `trimesh.merge_vertices(digits_vertex=6)` after `manifold.to_mesh()` introduced `16–118` non-manifold edges on multi-bead/carved models (`signet_ring`, `halo_ring`).
- **Root cause**: `Manifold3D` already guarantees exact 2-manifold indexing; snapping distinct surface shells within `1 µm` welded separate topological sheets at grazing contacts.
- **Verified fix**: Preserved native `Manifold3D` vertex indexing directly (`wt=True, mf=True` across 20/20 categories).

## Defect 2D: Razor-Thin Feather Lips (`0.22–0.26 mm`) Around Halo & Eternity Stone Seats
- **Symptom**: Area-weighted Shape Diameter Function (`SDF`) ray wall-thickness inspection flagged `p10_wall = 0.23–0.26 mm` on initial `halo_ring`, `eternity_band`, and `drop_earring` seats.
- **Verified fix**: Positioned halo rim `0.65 mm` below center girdle outside `shank_gem_cutter` with 6 structural radial gallery struts (`0.48 mm` radius), widened eternity side rails, and deepened pear bezel collets, raising `p10_wall` above `0.43–0.88 mm` across all 20 categories.
