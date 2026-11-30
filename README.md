# JEWELFORGE INDUSTRIAL

> End-to-End Jewelry Digitization, Confidence-Aware 3D Reconstruction, Parametric CAD, PBR Web Studio, Physics & Engineering, Automated QC/Repair, and Verified Multi-Format Manufacturing Platform.

## Repository Layout

- `/coordination/` — Agent registry (`agent-01.json`) and Architecture Decision Records (`ADR-001` through `ADR-003`).
- `/knowledge/` — Lawful competitive research, failed experiments (`001-occt-headless-libgl.md`), sourced precious-metal & gemstone tables, cited manufacturing process profiles, and jewelry CV/photogrammetry notes.
- `/benchmarks/` — Shared JSON schema (`benchmark-schema.json`) for benchmark categories **A–R**.
- `/implementations/agent-01/` — Complete runnable Python 3.11 + FastAPI backend (`jewelforge`) and React 18 + TypeScript + Vite + Three.js PBR Web Studio (`web/`).
- `/agents/agent-01/` — Permanent engineering memory: `environment.md`, `architecture.md`, `benchmark-results.json`, `benchmark-report.md`, `validation-and-repair-log.md`, actual 3D geometry inspection renders (`evidence/`), and `final-report.md` (Sections A–P).
- `/docs/`, `/integration/`, `/deployment/` — Shared documentation, integration contracts, and deployment guidance.

## Verified Round 1 Results (`agent-01`)

| Metric | Measured Result |
|---|---|
| Automated Test Suite (`pytest`) | **13 / 13 PASSED** (`10.37 s`) |
| Shared Benchmark Categories (A–R) | **18 / 18 Executed**, **100% Watertight**, **100% 2-Manifold**, **100% Reload-Verified Exports** |
| Non-Uniform Ring Resizing (Category Q, US 5..10) | **`0.0000 mm`** max inner diameter error, **`0.000000 ct`** diamond carat variance (`uniform_scaling_used = False`) |
| Multi-View Photographic Reconstruction (Category R) | **Front Silhouette IoU = `0.852`**, **Side IoU = `0.742`**, explicit epistemic provenance tags |
| Web PBR Studio Build (`tsc -b && vite build`) | **0 TypeScript errors**, **0 npm vulnerabilities** |
| Industrial Release Gate Policy | Strict **5-level gates** (`LEVEL_1`–`LEVEL_5`); software never auto-grants `LEVEL_5_ENGINEERING_REVIEWED` |

## Quickstart

```bash
# 1. Install Python backend
python3 -m venv .venv
.venv/bin/pip install -r implementations/agent-01/requirements.txt
.venv/bin/pip install --no-deps -e implementations/agent-01

# 2. Run verification tests & 18-category benchmark suite
.venv/bin/pytest -v implementations/agent-01/tests
.venv/bin/python implementations/agent-01/scripts/run_benchmarks.py

# 3. Build React + Three.js PBR Studio & launch unified server on :8000
cd implementations/agent-01/web && npm install && npm run build && cd ../../..
.venv/bin/uvicorn jewelforge.api.app:app --host 0.0.0.0 --port 8000
```

See `/agents/agent-01/final-report.md` for full engineering methodology, evidence, honest limitations, and license/security audit.
