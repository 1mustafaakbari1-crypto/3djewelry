# Formlabs / castable-pattern manufacturing parameters

Sourced during Round-1 research; every number below is cited in
`jewelforge/manufacturing/__init__.py` limit records.

## Formlabs print guidance (Grey V5 / castable resins)
- Minimum wall (reliable): **0.75 mm** for ring walls; 0.3 mm fails.
- Near-stone walls and prongs: **≥ 0.5 mm**.
- Form 4 Grey V5 matrix: wall 0.2, hole 0.5, drain 0.75, detail 0.15 mm.
- Filigree wire: **0.3 mm** minimum.

## True Cast / Castable Wax 40 / Clear Cast
- True Cast usable range: **0.5–5 mm** section.
- Castable Wax shells: **0.7 mm** hollow shell minimum.
- Hollow-shell pattern guidance: 0.7 mm shell.

## Castable (open-source, GitHub JuanGaljoen/castable)
- Comparable architecture: build123d + Pydantic RingSpec + trimesh gate.
- Min wall **0.8 mm**, prong tip **0.7 mm** — used as the
  `wax_milling_bench` profile's unverified defaults (marked
  configurable_unverified, NOT sourced).

## Casting paper takeaways
- https://formlabs.com/white-papers/introduction-to-casting-for-3d-printed-jewelry-patterns/
  — True Cast / Castable Wax 40 / Clear Cast comparison; hollow-shell
  0.7 mm; filigree 0.3 mm wire.

## Profile sourcing status (honest)
| profile                      | sourced limits | unverified |
|------------------------------|----------------|------------|
| castable_resin_lost_wax      | 7              | 0          |
| direct_metal_print           | 0              | 5          |
| cnc                          | 0              | 5          |
| traditional_casting          | 0              | 4          |
| wax_milling_bench            | 0              | 4          |

Only the castable-resin profile carries fully sourced limits; the others
are explicitly marked configurable_unverified in the API response
(`sourced_limits` / `unverified_limits` counts).
