# Agent 01 — JewelForge Industrial Implementation

- **Agent ID:** `agent-01`
- **Branch:** `arena/f1572362-3djewelry`
- **Codebase Root:** `/implementations/agent-01/`

## Quickstart (Reproducible Verification)

```bash
# 1. Create virtual environment & install editable package
python3 -m venv .venv
.venv/bin/pip install -r implementations/agent-01/requirements.txt
.venv/bin/pip install --no-deps -e implementations/agent-01

# 2. Run automated pytest verification suite (13 tests)
.venv/bin/pytest -v implementations/agent-01/tests

# 3. Run all 18 shared benchmark categories (A–R) + render inspection evidence
.venv/bin/python implementations/agent-01/scripts/run_benchmarks.py

# 4. Build React + Three.js Studio frontend
cd implementations/agent-01/web && npm install && npm run build && cd ../../..

# 5. Launch unified FastAPI + Web PBR Studio on http://0.0.0.0:8000
.venv/bin/uvicorn jewelforge.api.app:app --host 0.0.0.0 --port 8000
```

## Key Artifacts
- `environment.md` — Recorded hardware, Python/Node toolchains, and `.venv` inventory.
- `architecture.md` — Full system design, module boundaries, data flow, and API contracts.
- `benchmark-results.json` & `benchmark-report.md` — Measured results across all 18 categories A–R.
- `validation-and-repair-log.md` — Real geometric catches and controlled mesh corruption/repair audit.
- `evidence/` — Actual multi-view inspection renders of generated 3D triangle geometry.
- `final-report.md` — Complete engineering report (Sections A–P).
