# JEWELFORGE INDUSTRIAL — Multi-Agent Engineering Protocol (`AGENTS.md`)

## 1. Mission & Engineering Integrity Rules
This repository is the permanent engineering memory for **JEWELFORGE INDUSTRIAL** — a production-oriented jewelry digitization, image-to-3D reconstruction, parametric CAD, PBR rendering, physics/FEA analysis, geometry inspection/repair, and manufacturing preparation platform.

All contributing agents (`agent-01` through `agent-10`) must uphold strict industrial honesty:
1. **Build and execute real software**: Every reported capability, dimension, validation metric, render, FEA calculation, and export file must come from executed code.
2. **Never fabricate evidence**: Do not invent dimensions, material constants, stress simulations, printability certifications, or fake browser screenshots.
3. **Explicit epistemic provenance**: Every reconstructed or modeled attribute must carry one of five provenance states:
   - `OBSERVED` — Directly detected in source imagery (e.g., silhouette contour, visible prong count).
   - `MEASURED` — Calibrated against a verified physical scale or exact geometric evaluation.
   - `USER-SUPPLIED` — Entered or confirmed explicitly by the user/engineer.
   - `INFERRED` — Estimated via symmetry, parametric jewelry priors, or hidden-surface completion.
   - `UNKNOWN` — Unobservable from available inputs without additional views or physical inspection.
4. **Honest status flags**:
   - Incomplete capabilities must be marked `INCOMPLETE`.
   - Simplified physical models (e.g., Chvorinov modulus casting risk vs. full Navier-Stokes mold filling) must be marked `APPROXIMATE`.
   - Production release sign-off must be marked `REQUIRES ENGINEERING REVIEW` (Release Gate Level 5 is never auto-granted by software).
5. **Workspace & Repository Discipline**:
   - Keep active workspace well below 80 MB (hard ceiling: 128 MB).
   - Never commit `.venv/`, `node_modules/`, large model weights, or unindexed binary dumps.
   - Store large external media via content-addressed storage manifests (`ExternalStorageAdapter`) with SHA-256 provenance.

## 2. Repository Layout
- `/coordination/` — Agent registry, ADRs (`/decisions/`), competition protocol, review & integration records.
- `/agents/agent-XX/` — Auditable per-agent engineering logs, benchmark runs, actual rendered inspection outputs, repair logs, and final engineering report.
- `/implementations/agent-XX/` — Self-contained, independently runnable end-to-end platform implementation for each competing agent.
- `/knowledge/` — Shared permanent technical research across competitive CAD, kernels, materials, physics, reconstruction, validation, rendering, manufacturing, and `/failed-experiments/`.
- `/benchmarks/` — Shared 18-category (`A`–`R`) benchmark schema, parametric ground-truth definitions, and measured results.
- `/integration/final-product/` — Evidence-selected unified engineering platform entryway and compatibility suite.

## 3. Permanent-Memory Workflow
1. Read `AGENTS.md`, `/coordination/decisions/`, and `/knowledge/` before major tasks.
2. Record empirical benchmarks, failures, and repairs in `/knowledge/` and `/agents/<agent-id>/`.
3. Commit and push incrementally on your assigned working branch; open a complete PR only when ready for review, and do not close/merge prematurely.
