# Jewelforge — research, decisions and evidence

This directory holds the honest record: what was researched, what was decided and
why, what was measured, and what is still missing. Nothing here is a claim that
was not produced by running the code in `../../jewelforge`.

## Structure

| Path | Contents |
|---|---|
| `research/` | sourced research (ring sizes, castable limits, competitor features) |
| `decisions/` | architecture decision records with the alternative that was rejected |
| `logs/` | development logs, including failures |
| `reports/` | the final report (sections A–P) and the gate status |
| `evidence/` | measured outputs: JSON reports, rendered images, test logs |
| `benchmarks/` | the benchmark harness output (categories A–R) |

## The one rule

Every numeric claim in `reports/` must be reproducible by running something in
`../../jewelforge`, and every gap must be visible. Where a number comes from a
published source it is cited; where it is measured it points at the artifact that
contains the measurement; where it is an estimate it says `INFERRED`; where it is
unknown it says `UNKNOWN`.

## Status legend used throughout

* `MEASURED` — produced by code in this repository, reproducible
* `OBSERVED` — read off an image/screen, not a calibrated measurement
* `INFERRED` — reasoned from evidence but not measured
* `UNKNOWN` — not known, and not pretended to be known
* `APPROXIMATE` — a model simplification, named explicitly
* `INCOMPLETE` — started and not finished, with the remaining work stated
* `REQUIRES ENGINEERING REVIEW` — needs a qualified human before production
