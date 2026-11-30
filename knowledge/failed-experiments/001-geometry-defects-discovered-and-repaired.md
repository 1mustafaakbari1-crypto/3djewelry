# Failed Experiments & Real Geometry Defects Caught & Repaired (`agent-01`)

This permanent knowledge record logs actual geometric, topological, and software failures discovered during `agent-01` development and testing—never hidden—so all competing agents and Round 2 integrators benefit from hard-won lessons.

---

## Defect #1 — `trimesh(..., process=True)` Corrupted Guaranteed-Manifold Cathedral Shanks
- **Symptom**: On `solitaire_ring` and `complex_halo_ring` (both using the `cathedral` shank profile), `manifold3d` produced a strictly watertight 2-manifold solid (`is_watertight=True, euler=-2`), yet immediately after wrapping into `trimesh.Trimesh(..., process=True)`, `shank_main` reported `is_watertight=False, euler=78` (90 on initial test).
- **Root Cause**: `trimesh`'s default constructor (`process=True`) runs proximity vertex merging (`trimesh.tol.merge`) on float64-cast vertices after float32 boolean seam intersections, collapsing short valid boolean seam edges into non-manifold pinch vertices.
- **Repair Applied**: Changed `manifold_to_trimesh()` in `jewelforge/cad/primitives.py` to construct `trimesh.Trimesh(vertices=..., faces=..., process=False)` because `manifold3d.Manifold.to_mesh()` already guarantees welded 2-manifold topology and consistent winding.
- **Verification**: Re-tested all 16 builders; `cathedral` shanks immediately dropped from `euler=78 (non-watertight)` to `euler=-2 (100% watertight, is_volume=True)`.

## Defect #2 — Fancy-Cut Gemstone Seat Boolean Severed Prong Tips into Floating Islands
- **Symptom**: Automated floating-component QC failed `mixed_metal_ring` (emerald cut, `6.0 × 8.1 mm`) and `micro_detail_ring` (oval ruby, `5.8 × 7.8 mm`) with `connected_components=5` (`[208.12, 0.142, 0.142, 0.142, 0.142] mm³`).
- **Root Cause**: Prongs were initially placed on a circular ring of radius `stone_diameter_mm / 2.0`. For elongated fancy cuts whose Z-axis length exceeds `diameter_mm`, the stone-seat boolean cutter (`csg_difference`) sliced cleanly through the upper shank of the prong, detaching the 0.14–0.26 mm³ claw tips as unprintable floating bodies.
- **Repair Applied**:
  1. Upgraded `build_prong_setting_basket()` to inspect actual `stone_mesh_for_seat.extents` (`rx`, `rz`) and compute each prong's exact local radial distance along its angle `local_r = (rx * rz) / sqrt((rz*cos(a))^2 + (rx*sin(a))^2)` plus elliptical gallery rails.
  2. Added an explicit post-boolean connectivity guard (`len(p_notched.split()) == 1`) rejecting any seat notch that fragments a prong.
- **Verification**: Both `mixed_metal_ring` and `micro_detail_ring` passed full QC with `connected_components=1` on castable metal.

## Defect #3 — Pavé Micro-Beads Hovering Above Domed Comfort-Fit Shoulder
- **Symptom**: `pave_ring` passed individual mesh watertightness, yet castable metal QC flagged `connected_components=29` (1 shank + 28 detached 0.09 mm³ spheres).
- **Root Cause**: On a domed `comfort_fit` shank (`outer_crown=0.42`), surface height drops radially away from `z=0`. Placing spherical beads at `r_outer + 0.45*r_bead` at `z = ±0.42 * melee_d` left them hovering ~0.08 mm above the curved band edge.
- **Repair Applied**: Replaced floating surface spheres with rooted cylindrical micro-posts (`build_curved_tube` from `r_inner + 0.55*t` deeply inside the shank wall up to `r_outer + 0.45*r_bead` with rounded tips), matching real bench micro-pavé prong structure.
- **Verification**: `pave_ring` castable solid fused cleanly into `connected_components=1`, `watertight=True`.

## Defect #4 — Pear-Cut Pendant Gallery Ring Disconnected from Prong Roots
- **Symptom**: `gemstone_pendant` (pear cut) reported `connected_components=2` (`[8.53, 50.73] mm³`).
- **Root Cause**: Two compounding issues: (a) `gem_yup` was translated upward AFTER calling `build_prong_setting_basket`, causing seat notching at `y=0`; and (b) `upper_ring` at `scale_f=0.86` lay outside the Bezier prong curve (`~0.76 * R`) at mid-gallery height.
- **Repair Applied**: Translated `gem_yup` before basket construction and aligned `upper_ring` to `scale_f=0.76` (right through the Bezier prong midpoints).
- **Verification**: `gemstone_pendant` fused into `connected_components=1`, `watertight=True`, `p5 wall = 0.748 mm`.

## Manufacturing Findings (Intentionally Preserved Failures — NOT Hidden)
- **Benchmark F (`pave_ring`)** legitimately **FAILS** `castable_wax_40` (`p5 wall = 0.371 mm < 0.50 mm`) because 1.6 mm drilled pavé seats in a 2.4 mm band leave thin inter-seat metal webs. Requires increasing band width/thickness or switching to high-resolution DLP wax with bench inspection.
- **Benchmark H (`signet_ring`)** legitimately **FAILS** `castable_wax_40` thick-section burnout envelope (`p95 > 4–10 mm` solid region around signet crown shoulders despite underside scoop). Requires deeper hollowing shell (0.7 mm walls + drain hole) or direct wax milling (`wax_milling_4axis`).
