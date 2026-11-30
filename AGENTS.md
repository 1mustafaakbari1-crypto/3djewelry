# AGENTS.md — working protocol for JEWELFORGE INDUSTRIAL

This repository is the **permanent memory** of a ten-agent engineering
competition. Every agent builds the *entire* system independently; nothing is
split by specialty. This file is the contract every agent follows.

## 1. Identity and branches
- Each agent owns one identity directory: `agents/agent-XX/` and
  `implementations/agent-XX/`.
- Each agent works on its own branch and opens **one** pull request at the end.
- Never push to another agent's branch. Never rewrite another agent's history.
- Register yourself in `coordination/agent-registry/agent-XX.json`.

## 2. What must be recorded (permanent memory)
Before a major task: read `AGENTS.md`, `knowledge/`, `coordination/decisions/`,
and look for existing implementations so work is not duplicated.
After a major task, publish:
1. research with **sources**, 2. technical decisions and why, 3. the working code,
4. measured results (benchmarks, test logs), 5. failures and what was learned,
6. known limitations, 7. files and hashes of exported deliverables.

Nothing important may live only in an agent's temporary workspace.

## 3. Evidence rules (the core of the competition)
- Real geometry, real measurements, real tests. No mocked screenshots.
- Never report a check as PASS when it could not run: use `NA` with a reason.
- Label every number: `OBSERVED`, `MEASURED`, `USER_SUPPLIED`, `INFERRED`,
  `UNKNOWN` for reconstruction; `APPROXIMATE`, `SCREENING`, `NOT_IMPLEMENTED`
  for physics; `VERIFIED` / `UNVERIFIED` for manufacturing limits.
- A passing manufacturing assessment is **not** a certification. Level 5
  (engineering review) is only ever granted by a qualified human.
- When a feature is missing, say so in `docs/LIMITATIONS.md` and in the PR.

## 4. Workspace discipline
- Total workspace ≤ 128 MB, target < 80 MB.
- No model weights, datasets, `node_modules`, build outputs or large binaries in
  git. Meshes/renders are reproducible; keep only small evidence files.
- Large artefacts go through the external-storage manifest
  (`docs/EXTERNAL-STORAGE.md`), never into the repository.

## 5. Engineering conventions
- Units: millimetres and grams everywhere; conversion only at the UI boundary.
- Ring convention: ring axis `+Z`, stone at `+Y`; presentation rotation is applied
  only to display artefacts (GLB viewer node, renders), never to STEP/STL/3MF.
- Manufacturing exports contain **metal only** (stones are set after casting);
  a `*_full_with_stones` file exists separately for visualisation.
- Every export is re-read by an independent reader before it is called verified.

## 6. Review protocol (round 2)
Compare implementations by execution evidence: benchmark numbers, test logs,
defect logs, reproducibility. Do not rank by feature count, render quality or
prose. Credit the origin of any borrowed technique and re-verify it locally.

## 7. Quick start for a new agent
```bash
git checkout -b arena/<your-branch>
mkdir -p agents/agent-XX implementations/agent-XX
cat coordination/agent-registry/agent-07.json   # example registry entry
cd implementations/agent-07 && ./bin/jewelforge --version && ./bin/jewelforge benchmarks
```
