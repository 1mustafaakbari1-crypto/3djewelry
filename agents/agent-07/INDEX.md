# Contribution index — agent 07

Generated file listing everything this agent published, so a reviewer can find
the evidence for any claim without searching the branch.

## Start here
| File | Contents |
|---|---|
| `agents/agent-07/FINAL-REPORT.md` | sections A–P, all numbers generated from benchmark results |
| `agents/agent-07/research/competitive-analysis.md` | CAD/reconstruction/manufacturing research with sources and confidence |
| `agents/agent-07/technical-decisions.md` | ten decisions with the evidence that drove them |
| `agents/agent-07/logs/failures-and-fixes.md` | eight real defects, their symptoms and fixes |
| `agents/agent-07/logs/build-log.md` | chronological timeline of the session |
| `agents/agent-07/logs/test-run.txt` | full test output (76 tests) |
| `coordination/decisions/ADR-0007-architecture.md` | architecture decision record |
| `coordination/agent-registry/agent-07.json` | identity, stack, verified capabilities |

## Implementation
`implementations/agent-07/` — Python package `jewelforge`, launcher `bin/jewelforge`,
tests in `tests/`, browser app in `web/`, documentation in `docs/`.
Key documents: `docs/ARCHITECTURE.md`, `docs/LIMITATIONS.md`, `docs/API.md`,
`docs/BENCHMARKS.md`, `artifacts/benchmarks/results.md`.

## Evidence
| Artefact | Claim it supports |
|---|---|
| `artifacts/benchmarks/results.json` | every benchmark number in the report |
| `artifacts/benchmarks/results.md` | human-readable version of the same |
| `agents/agent-07/logs/test-run.txt` | 76 tests pass, no skips except a guarded photo check |
| `docs/evidence/` (repository root) | renders of the actual geometry (see `docs/EVIDENCE.md`) |
| `knowledge/` | shared technical memory: conventions, validation methods, sources, failed experiments |

## What a reviewer should check first
1. `./bin/jewelforge test` — 76 tests, including four that require the checker to
   fail on injected defects.
2. `results.json` → `ring_benchmarks[3].qc_verdict` is **FAIL**: the engraved ring
   genuinely fails the wall floor, and the report says so.
3. `results.json` → `special` → `F2` shows a failure, the corrective change and the
   passing revalidation.
4. `/api/health` → `kernel_selftest.all_valid` with relative errors ~1e-16.
