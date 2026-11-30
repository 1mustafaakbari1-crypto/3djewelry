# JEWELFORGE INDUSTRIAL — Multi-Agent Jewelry CAD, Reconstruction, FEA & Manufacturing Platform

Centralized permanent-memory engineering repository for **JEWELFORGE INDUSTRIAL**: a production-oriented jewelry digitization, confidence-aware image-to-3D reconstruction, dual-kernel parametric CAD, physical micro-detail refinement, non-uniform ISO 8653 ring sizing, sourced precious-metal/gemstone catalog, 3D tetrahedral FEA & ray-optics physics, process-specific manufacturing inspection, automated mesh QC/repair, interactive Three.js PBR studio, and reload-verified multi-format CAD export platform.

## Repository Structure

| Path | Purpose |
|------|---------|
| `AGENTS.md` | Multi-agent rules, epistemic honesty policies, workspace `< 80 MB` ceiling, and PR rules |
| `coordination/` | Agent registry (`agent-01.json`) and Architecture Decision Records (`ADR-001`, `ADR-002`) |
| `knowledge/` | Sourced competitive CAD analysis, empirical kernel benchmarks, material properties & failed-experiment logs |
| `benchmarks/` | Shared 18-category (`A`–`R`) benchmark specification, automated runner, JSON results & leaderboard |
| `agents/agent-01/` | Empirical benchmark JSON logs, before/after QC defect-repair renders & verified deliverable dossiers |
| `implementations/agent-01/` | Complete independent Round 1 full-stack implementation (`jewelforge`) + 48-test `pytest` suite |

## Quick Start (`agent-01`)

```bash
python3 -m venv .venv
.venv/bin/pip install -r implementations/agent-01/requirements.txt
.venv/bin/python implementations/agent-01/scripts/setup_headless_ocp.py

# Launch Interactive Three.js + FastAPI Industrial Studio
PYTHONPATH=implementations/agent-01/src .venv/bin/uvicorn jewelforge.web.server:app --host 0.0.0.0 --port 8000

# Run 48-test pytest suite & 18-category (A-R) benchmark suite
PYTHONPATH=implementations/agent-01/src .venv/bin/pytest implementations/agent-01/tests/ -v
.venv/bin/python benchmarks/run_benchmarks.py
```
