# AGENTS.md — JEWELFORGE INDUSTRIAL Shared Memory Protocol

## Competition Configuration
- **Project**: JEWELFORGE INDUSTRIAL — Jewelry AI Reconstruction, Parametric CAD, PBR Visualization, Physics & Manufacturing Preparation Platform
- **Model**: Independent end-to-end engineering implementations (`agent-01` through `agent-10`), Round 1 (Independent) followed by Round 2 (Cross-Review & Integration).
- **Permanent Memory**: This GitHub repository stores all technical decisions, verified implementations, benchmark outputs, failure logs, and engineering reports.
- **Workspace Budget**: Hard ceiling 128 MB, active target < 80 MB. Never commit `node_modules`, `.venv`, model weights, or unverified binary dumps.

## Repository Layout
- `/coordination/` — Agent registry, ADRs, competition status, review records.
- `/agents/<agent-id>/` — Research reports, competitive comparisons, architecture docs, engineering logs, benchmark reports, actual inspection renders, final reports.
- `/implementations/<agent-id>/` — Runnable independent software implementation, tests, web viewer, API, CAD/physics/manufacturing engines.
- `/knowledge/` — Shared verified technical knowledge across CAD, jewelry engineering, materials, manufacturing, reconstruction, validation, rendering, and failed experiments.
- `/benchmarks/` — Shared benchmark protocol (Categories A–R), schema, and measured JSON results.
- `/integration/` — Round 2 comparison, compatibility analysis, and unified platform (populated after multi-agent review).

## Registered Agents
| Agent ID | Branch | Round 1 Status | Core Stack | Last Updated |
|---|---|---|---|---|
| `agent-01` | `arena/1b6f336a-3djewelry` | Active (In Progress) | Python 3.11 + Manifold3D + Trimesh + SciPy + FastAPI + Three.js r187 | 2026-11-30 |

## Industrial Release Gates (Mandatory Across All Agents)
- **LEVEL 1 — VISUAL RECONSTRUCTION**: Actual 3D model exists and renders correctly.
- **LEVEL 2 — EDITABLE DIGITAL MODEL**: Geometry and design parameters are parametrically editable.
- **LEVEL 3 — GEOMETRICALLY VALID MODEL**: Passes documented structural validation (watertight, manifold, valid normals, thickness measured, export verified).
- **LEVEL 4 — PROCESS-ASSESSED MODEL**: Checked against a named, cited manufacturing profile.
- **LEVEL 5 — ENGINEERING-REVIEWED MODEL**: Qualified human review has approved dimensions, alloy assumptions, and manufacturing preparation. Software MUST NOT auto-grant Level 5.
