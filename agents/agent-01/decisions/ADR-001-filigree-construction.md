# ADR-001 — How to build a pierced shield as a real solid

**Status: decided and measured. Supersedes two rejected constructions.**

## Context

The reference piece for round 1 was a Mughal-style gold ring: a plain band plus a
large curved shield pierced with a lattice of openings. The existing builders
(solitaire, bezel, pavé) cannot express that shape.

## Options considered

### A. Revolve a plate, trim it with a silhouette prism, pierce it
*Built first.* Profile revolved 208° about Z, intersected with a prism extruded
from the shield's outline, then pierced.

**Rejected on measurement.**
1. Where the outline is vertical (the left/right extremes) a straight prism edge
   is *tangent* to the revolved cylinder. The resulting wall measured
   **0.10 mm** at the extremes of a 1.0 mm plate (`wall_thickness` gate failed).
2. The sunk ends that guarantee a single fused body left a **second body**
   (measured 2 solids after fusion).

### B. Loft closed arc sections
Each section is an arc at r_out and an arc at r_in, joined; sections are lofted.

**Accepted.** Every section is perpendicular to the surface, so the wall is
exactly `shell_wall_mm` by construction; there is no tangency anywhere. The sunk
ends intersect the band, so fusion yields **one** body (measured, repeatedly).
Cost: the lofted surface is a BSpline, which makes each piercing boolean ~4×
slower than against a surface of revolution (measured: 3.6 s vs 0.6 s per cut).
This was accepted because correctness beats speed here, and because the piercing
count is capped at 40 openings, keeping a full build at 15–120 s.

### C. Vampire/sweep along a rail with a variable profile
Not implemented. It would give better control of the outline than C but requires
a swept surface with a guide curve, and the extra kernel surface type would not
remove the tangency problem at the extremes. **Not attempted** — recorded so the
reader knows it was considered.

## Consequences

* The shield is a genuine solid: valid B-rep, one body after fusion, watertight
  mesh, verified STEP round-trip.
* Openings are analytic prisms (circle, petal, hexagon, quatrefoil, teardrop)
  extruded **radially**. A radial punch makes each hole slightly elongated rather
  than round — a stated approximation of the model, and the same thing a drill
  does.
* The castable web rule (pitch ≥ opening + `min_web_mm`) drops columns rather
  than producing knife-edge lattice. The reduction is recorded in the part's
  parameters and surfaced in the report.

## What this ADR does NOT claim

* The pattern is procedural, not reconstructed from the photograph. See
  `ADR-003`.
* The openings are simple analytic shapes; 19th-century hand-piercing is not
  reproduced.
