# Research 03 — Competitive feature comparison (honest version)

**Status: OBSERVED from published feature pages and pricing pages. No vendor
software was run.** Every row says what was actually read, and the last section
lists what this project does *not* do that the competitors do.

## The comparison

| capability | MatrixGold (Gemvision/Stuller) | Rhino + RhinoArtisan | ZBrush (jewellery workflow) | **Jewelforge (this repo)** |
|---|---|---|---|---|
| Kernel | Rhino NURBS | Rhino NURBS | polygon sculpting | **OCCT 7.8 B-rep** |
| Parametric ring builder | yes — Ring Builder, editable across sizes | yes — library + parametric tools | no (sculpt) | **yes, code-first: `RingSpec` / `FiligreeSpec`** |
| Stone/setting library | Gem Studio, large commercial library | yes, large library | no | **procedural cuts from proportions** (no commercial library) |
| Prong/pavé auto-generation | yes, with setting tolerances | yes | manual | **yes (4/6-prong, bezel, pavé)** |
| Size changes preserve stones | yes (dependency graph) | yes | n/a | **yes — resize rebuilds geometry, stone dims unchanged (tested)** |
| Pierced/filigree shell | via manual modelling | via manual modelling | manual sculpt | **parametric pierced shield with castable web rule** |
| Image → 3D reconstruction | no | no | no (sculpt reference only) | **partial: silhouette-based prior + measured fields; NOT a full reconstruction** |
| Shrinkage compensation | yes | add-on/script | no | **NO — listed as a gap** |
| Renderer | V-Ray/Flamingo | Rhino render/Cycles | own | **three.js PBR viewer + numpy rasteriser (no path tracing)** |
| Physics (mass/inertia) | basic mass | basic | no | **mass, inertia tensor, COM, band bending, thermal sizing** |
| Automated QC + gates | no (manual) | no | no | **yes: 5 independent release levels, no single badge** |
| Manufacturing profiles | material lists | material lists | no | **8 process profiles with cited limits + honest `unverified` flags** |
| Multi-format verified export | STL/OBJ/STEP | STL/OBJ/STEP | OBJ/STL | **STL, STEP, 3MF, GLB, OBJ — each re-read and verified** |
| Traceability | file-based | file-based | file-based | **append-only job store with sha256 manifest** |
| Cost | commercial, per-seat | Rhino + plugin | subscription | **open source in this repo** |

## Sources read

* 4rend.com — MatrixGold vs Rhino comparison (NURBS vs polygon workflows)
* gitnux.org — jewellery CAD statistics and tool comparisons
* jewellerysupermart.com — MatrixGold features (Ring Builder, Gem Studio, Smart Components)
* nozzledown.com — Rhino/RhinoArtisan for jewellery
* wifitalents.com — CAD tool comparison table

These are secondary, marketing-adjacent sources. They are good enough to
establish *that* a feature exists, not to establish how well it works. The table
above is therefore a feature-presence comparison, not a quality comparison.

## Where this project is genuinely behind

1. **No interactive direct modelling.** You edit parameters, not control points.
   A user who wants a one-off free-form shape cannot make it here.
2. **No commercial stone library** (thousands of calibrated stones with supplier
   SKUs). Cuts are generated from proportions.
3. **No path-traced renderer.** The viewer shows PBR materials in three.js with an
   environment map; it cannot produce a jewellery catalogue photograph.
4. **No shrinkage compensation, no sprue design, no support generation.**
5. **Single-image reconstruction is a prior, not a reconstruction.** It measures a
   silhouette and proposes parameters; it does not recover the object's surface.

## Where this project is genuinely ahead

1. **Every exported file is re-read by the same kernel that wrote it** and the
   round-trip volume/validity is recorded; a failed export cannot be reported as
   success.
2. **The QC is a set of independent release levels**, not one badge, and every
   non-pass is explained with its method.
3. **The manufacturing limits are data with citations and verification flags**,
   not hard-coded magic numbers.
4. **The whole pipeline is scriptable** — reproducible benchmarks, byte-identical
   re-runs, and a hash manifest per job.
