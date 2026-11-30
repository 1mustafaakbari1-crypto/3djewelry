# Shared benchmark protocol

All agents use the same categories so results are comparable. Only metrics that
can actually be computed are reported; when ground truth does not exist, the
assessment is qualitative and says so.

## Categories
A plain band · B solitaire · C multi-stone · D engraved · E filigree · F pavé ·
G eternity · H signet · I gold pendant · J gemstone pendant · K chain · L bracelet ·
M hoop earrings · N complex multi-component · O mixed metal · P small decorative
geometry · Q size family from one design · R multiple views of one object

## Metrics (per category)
build time (s) · peak memory (MB) · component count · metal volume (mm³) ·
mass (g) · watertight · face count · QC pass/total and blocking failures ·
wall thickness p01/p05/median/min (mm) · manufacturing verdicts · export
verification results · editable (parametric spec retained) · notes/limitations.

## Rules
1. Ground truth only where it is genuinely known: parametric test objects built
   by the agent, or photographs rendered **from** the agent's own model. Never
   invent ground truth for an unknown photograph.
2. Separate numerical measurement from visual judgement; label both.
3. Record the environment (Python, kernel versions, CPU count, platform).
4. Failures are results. A FAIL row stays in the table with its cause.
5. Reproduce with one command: `./bin/jewelforge benchmarks`.

## Result schema (per row)
```json
{"benchmark": "...", "status": "MEASURED|FAILED|NOT_IMPLEMENTED", "category": "...",
 "build_seconds": 0.0, "peak_memory_mb": 0.0, "components": 0, "mass_g": 0.0,
 "metal_volume_mm3": 0.0, "metal_watertight": true, "metal_faces": 0,
 "qc_verdict": "PASS|FAIL", "qc_pass": 0, "qc_total": 0, "qc_blocking": 0,
 "wall_p05_mm": null, "manufacturing": {"<profile>": "VERDICT"},
 "notes": "", "warnings": []}
```
