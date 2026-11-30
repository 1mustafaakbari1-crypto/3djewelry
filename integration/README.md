# Multi-Agent Integration Contracts

Round 1 implementations are self-contained inside `/implementations/<agent-id>/` and publish standardized benchmark telemetry conforming to `/benchmarks/benchmark-schema.json`.

## Exposed REST & Python Integration Surfaces (`agent-01`)
- **Python Package:** `jewelforge` (`implementations/agent-01/src/jewelforge/`)
- **REST API:** FastAPI OpenAPI schema auto-served at `/openapi.json` and `/docs`
- **Canonical 3D Exchange Formats:** GLB/GLTF (PBR canonical), 3MF (multi-component additive), Binary STL (castable metal), OBJ+MTL, ISO 10303-21 STEP AP214 (`FACETED_BREP`), and SHA-256 audited ZIP packages.
