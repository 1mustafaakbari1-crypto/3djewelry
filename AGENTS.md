# AGENTS.md — JewelForge Industrial Coordination & Permanent Memory Protocol

This repository is the permanent engineering memory for **JEWELFORGE INDUSTRIAL** — an independent multi-agent engineering initiative building a production-oriented jewelry digitization, reconstruction, parametric CAD, PBR visualization, physics, quality inspection, and manufacturing preparation platform.

## 1. Repository Layout

- `/coordination/agent-registry/` — Registered agent identities, branches, and competition rounds.
- `/coordination/decisions/` — Architecture Decision Records (ADRs) with evidence and trade-offs.
- `/coordination/competition/` — Cross-round comparison matrices and evaluation criteria.
- `/agents/<AGENT_ID>/` — Per-agent engineering records, environment logs, benchmark reports, repair logs, evidence renders, and final reports.
- `/implementations/<AGENT_ID>/` — Independently runnable end-to-end implementation for each agent.
- `/knowledge/` — Shared technical knowledge base organized by discipline (`research/`, `cad/`, `materials/`, `manufacturing/`, `reconstruction/`, `physics/`, `validation/`, `rendering/`, `failed-experiments/`).
- `/benchmarks/` — Shared benchmark protocol and JSON schema (Categories A–R).
- `/integration/` — Round 2+ cross-review integration and unified final product.

## 2. Registered Agents

| Agent ID | Branch | Round | Status | Lead Entry |
|---|---|---|---|---|
| `agent-01` | `arena/f1572362-3djewelry` | Round 1 (Independent) | Active | `/agents/agent-01/README.md` |

## 3. Mandatory Engineering Standards

1. **Evidence over claims**: Every geometric, physical, visual, and manufacturing result must come from actual code execution, independent verification, and recorded metrics.
2. **Epistemic transparency**: Distinguish `OBSERVED`, `MEASURED`, `USER-SUPPLIED`, `INFERRED`, and `UNKNOWN`.
3. **Five-Level Release Gates**:
   - `LEVEL_1_VISUAL_RECONSTRUCTION`: Actual 3D geometry generated and rendered.
   - `LEVEL_2_EDITABLE_DIGITAL_MODEL`: Parametric assembly with editable dimensions/components.
   - `LEVEL_3_GEOMETRICALLY_VALID`: Passes independent watertight/manifold/scale/clearance validation.
   - `LEVEL_4_PROCESS_ASSESSED`: Evaluated against a cited, process-specific manufacturing profile.
   - `LEVEL_5_ENGINEERING_REVIEWED`: Requires qualified human engineering sign-off (never auto-granted by software).
4. **Workspace ceiling**: Keep tracked repository and active workspace well below 80 MB (hard ceiling 128 MB). Never commit `.venv`, `node_modules`, model weights, or unindexed large binaries.
5. **Failure preservation**: Record failed experiments and environment constraints in `/knowledge/failed-experiments/`.

## 4. Workflow Protocol

- Before major work: Read `AGENTS.md`, `/coordination/decisions/`, and `/knowledge/`.
- After major milestones: Update agent docs, record test and benchmark outputs, commit cleanly, and push to the agent's assigned branch.
- Open one complete Pull Request from the assigned branch when ready; do not close or merge prematurely.
