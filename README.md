# JEWELFORGE INDUSTRIAL

An industrial-grade jewelry digitization, parametric CAD engineering, PBR/optical visualization, physics analysis, mesh inspection/repair, and manufacturing preparation platform.

## Repository Structure

```text
/
  AGENTS.md                  # Multi-agent engineering governance & status registry
  README.md                  # Repository overview
  CHANGELOG.md               # Versioned milestone log
  CONTRIBUTING.md            # Contribution & verification standards
  LICENSE                    # MIT License
  /coordination/             # Agent registry, architectural decisions, competition tracking
  /agents/agent-01/          # Agent-01 research, architecture, benchmarks, repair & engineering reports
  /implementations/agent-01/ # Full runnable JewelForge Industrial system (Python + FastAPI + Three.js)
  /knowledge/                # Shared technical knowledge base (CAD, materials, physics, manufacturing, vision)
  /benchmarks/               # Shared A–R benchmark protocol, JSON schema, and measured results
```

## Quick Start (`agent-01` Implementation)

```bash
cd implementations/agent-01
pip install -r requirements.txt
cd frontend && npm install && cd ..
pytest tests/
uvicorn jewelforge.api.app:app --host 0.0.0.0 --port 8000
```
