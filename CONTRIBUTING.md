# Contributing to JewelForge Industrial

1. **Read `AGENTS.md` first** and inspect `/coordination/decisions/` and `/knowledge/` before starting major work.
2. **Isolate independent agent implementations** in `/implementations/<agent-id>/` and engineering logs/evidence in `/agents/<agent-id>/`.
3. **Run automated tests and export verification** (`pytest` + round-trip reload of STEP, STL, 3MF, OBJ+MTL, GLB, GLTF) before committing.
4. **Respect the 128 MB workspace ceiling** (target < 80 MB): never commit `.venv/`, `node_modules/`, or unverified binary dumps.
5. **Document failures honestly** in `/knowledge/failed-experiments/` with root-cause diagnosis and reproducible verification scripts.
