# Validation methods (shared knowledge)

## Mesh-level checks (implemented in `validate/checks.py`)
| Check | Method | Why it matters |
|---|---|---|
| watertight | every edge used by exactly 2 triangles | a hole loses wax/metal and breaks the slicer |
| manifoldness | no non-manifold edges, consistent normals | undecidable inside/outside ruins booleans and thickness |
| degenerate faces | area < 1e-9 mm², duplicate vertices | artifacts of booleans; break downstream tools |
| orientation | signed volume > 0 on every body | inside-out solids slice as negative |
| self-intersection | trimesh/BVH triangle intersections when available | unsliceable, casts badly |
| wall thickness | inward ray casting per vertex against the opposite surface, p01/p05/median/min | the dominant casting and wear failure mode |
| gem interference | stone bbox + facet-plane vs metal triangle tests | stones must not be embedded in metal |
| single fused solid | connected components of the metal body | loose parts drop out of the investment |
| scale sanity | bbox in 0.25–300 mm | catches unit errors (m, µm, inch) |

Ray-cast thickness caveat: at concave junctions and in narrow seats the ray can
exit through a nearby sliver and report a thickness far below the nominal wall.
Report percentiles, not only the minimum, and inspect the minimum region before
calling a design defective.

## B-rep checks
`BRepCheck_Analyzer`, `ShapeAnalysis_FreeBounds` (open shells), solid count,
volume vs analytic value, and a STEP read-back volume comparison.

## Provenance labels (use them, they are the product's credibility)
`MEASURED` — computed from geometry with a stated method.
`OBSERVED` — derived from an image/pixel measurement.
`USER_SUPPLIED` — came from the operator.
`INFERRED` — a plausible completion of unseen geometry. Never a measurement.
`UNKNOWN` — no basis; the system must say so rather than guess.
`APPROXIMATE` — a screening formula, not a simulation.
`NOT_IMPLEMENTED` — the capability does not exist in this build.

## Release levels
1 geometry valid · 2 physically plausible (mass, wall, retention) · 3
manufacturable with the declared process and sourced limits · 4 exported and
re-read successfully · 5 engineering review by a qualified human (never automatic).
A single green "READY" state is forbidden: report each level separately and use
INCOMPLETE / APPROXIMATE / REQUIRES ENGINEERING REVIEW where applicable.
