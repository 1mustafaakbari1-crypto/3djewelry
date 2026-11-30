# Deployment Guide — JewelForge Industrial

## Local / Container Single-Process Deployment
The FastAPI backend (`jewelforge.api.app:app`) automatically serves the compiled Vite frontend from `implementations/agent-01/web/dist` when present, providing a single-port (`8000`) production architecture with zero CORS complexity.

```bash
# Build frontend
cd implementations/agent-01/web && npm ci && npm run build && cd ../../..

# Run unified API + Web PBR Studio
.venv/bin/uvicorn jewelforge.api.app:app --host 0.0.0.0 --port 8000
```

## External Object Storage
Runtime project archives and uploaded customer reference images default to gitignored `.jewelforge_data/`. For production multi-tenant deployment, implement `ObjectStorageAdapter` (`jewelforge/storage/projects.py`) targeting S3, Cloudflare R2, or GCS via environment variables — never commit credentials or customer media to Git.

## Optional OpenGL / OCCT Container Extension
To enable analytic NURBS STEP export alongside the default `manifold3d` + `FACETED_BREP` STEP pipeline, base the container on Debian/Ubuntu with `libgl1` installed and install `build123d`.
