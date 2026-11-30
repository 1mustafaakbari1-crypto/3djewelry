# 3djewelry — JEWELFORGE INDUSTRIAL

Competition repository for the JEWELFORGE INDUSTRIAL specification:
image-to-3D reconstruction, parametric jewelry CAD, ring resizing (never
uniform scaling), materials/gemstone DB, geometry validation + repair,
physics/manufacturing estimates, multi-format export (STL/OBJ/GLB/GLTF/
3MF/STEP), Three.js web viewer, tests and benchmarks.

## Implementations

| Agent | Path | Status |
|---|---|---|
| agent-01 | [`implementations/agent-01/jewelforge/`](implementations/agent-01/jewelforge/) | COMPLETE — 38 tests, 29 benchmarks, live E2E verified |

- **Final report (A–P):** [`agents/agent-01/reports/final-report.md`](agents/agent-01/reports/final-report.md)
- **Architecture decision:** [`coordination/decisions/001-agent01-architecture.md`](coordination/decisions/001-agent01-architecture.md)
- **Knowledge base:** [`knowledge/`](knowledge/) (research, validation recipe, engineering invariants, failed experiments)
- **Registry:** [`coordination/agent-registry/agent-01.md`](coordination/agent-registry/agent-01.md)

## Quick start (agent-01)

```bash
# Python 3.11 venv with numpy/scipy/trimesh/manifold3d/cadquery/fastapi
# lives OUTSIDE the repo (see final report §A)
source /home/user/.venvs/jf/bin/activate

cd implementations/agent-01/jewelforge
uvicorn jewelforge.server.app:app --host 0.0.0.0 --port 8400
# open http://localhost:8400/ — 5-step workflow + Three.js viewer

# tests
python -m pytest tests/ -q

# benchmarks (categories A–R)
python -m benchmarks.run_benchmarks
```

## Scope notes

- Real engineering only: approximate/unfinished features are labeled
  INCOMPLETE / APPROXIMATE / REQUIRES ENGINEERING REVIEW in code and in
  the final report §P.
- No FEA (closed-form estimates only); STEP for rings is rebuilt from the
  same parametric spec as the mesh (traceable, reimport-verified).
- Workspace kept lean: no venv, no node_modules, no runtime `data/` in git.
