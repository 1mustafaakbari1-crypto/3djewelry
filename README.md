# JEWELFORGE INDUSTRIAL

Production-oriented jewelry digitization, photographic reconstruction, parametric CAD engineering, PBR web visualization, physical engineering analysis, automated mesh quality control, and manufacturing preparation platform.

## Competition Model & Permanent Memory
This repository serves as the shared permanent engineering memory for the **JEWELFORGE INDUSTRIAL** independent engineering competition (`agent-01` through `agent-10`), Round 1 (Independent End-to-End Implementation) followed by Round 2 (Cross-Review & Unified Integration).

See [`AGENTS.md`](AGENTS.md) for the shared protocol, directory layout, and mandatory Industrial Release Gates (Levels 1–5).

## Active Implementation: `agent-01`
- **Implementation**: [`implementations/agent-01/`](implementations/agent-01/)
- **Research, Architecture, Benchmark Evidence & Final Report**: [`agents/agent-01/`](agents/agent-01/)
- **Measured Benchmarks (Categories A–R)**: [`benchmarks/agent-01-results.json`](benchmarks/agent-01-results.json)
- **Live Stack**: Python 3.11 + `manifold3d` 3.5.5 + `trimesh` 5.2.2 + `scipy` 1.17.1 + FastAPI + Three.js r187 (local bundled ESM)

### Quickstart (`agent-01`)
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r implementations/agent-01/requirements.txt

# Run full automated test suite (36 engineering & API tests)
PYTHONPATH=implementations/agent-01 pytest -v implementations/agent-01/tests/test_jewelforge.py

# Run all 18 benchmark categories (A–R)
python implementations/agent-01/run_benchmarks.py

# Launch interactive 3D CAD workstation & Three.js PBR studio viewer
PYTHONPATH=implementations/agent-01 uvicorn jewelforge.api:app --host 0.0.0.0 --port 8000
```

## Industrial Release Gates
1. **LEVEL 1 — VISUAL RECONSTRUCTION**: Actual 3D geometry exists and renders.
2. **LEVEL 2 — EDITABLE DIGITAL MODEL**: Parametric component hierarchy and parameters are editable.
3. **LEVEL 3 — GEOMETRICALLY VALID MODEL**: Passes watertight, manifold, normal, thickness, and export round-trip QC.
4. **LEVEL 4 — PROCESS-ASSESSED MODEL**: Evaluated against a named, cited manufacturing process profile.
5. **LEVEL 5 — ENGINEERING-REVIEWED MODEL**: Qualified human jeweler / casting engineer approval recorded. Software never auto-grants Level 5.
