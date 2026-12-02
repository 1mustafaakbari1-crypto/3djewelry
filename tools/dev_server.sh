#!/usr/bin/env bash
# Restore the viewer venv and start the service.
#
# .venv is deliberately NOT kept in snapshots or Git, so after a sandbox restart the
# service is gone even though the source is intact. This is the one command that brings
# it back. It installs only what the web service needs - cadquery, opencv and bpy are
# used by other parts of the project (the test suite needs opencv) and cadquery/bpy are
# not needed to run or verify the service. rtree, networkx and lxml are NOT optional:
# they are undeclared upstream and fail only at the point of use, which is why they are
# listed explicitly here and in pyproject.toml.
set -euo pipefail
cd "$(dirname "$0")/.."
if [ ! -x .venv/bin/python ]; then
  python3 -m venv .venv
  .venv/bin/python -m pip install -q --upgrade pip
  .venv/bin/python -m pip install -q "numpy<2" scipy trimesh manifold3d shapely rtree \
    networkx lxml mapbox-earcut pillow opencv-python-headless fastapi \
    "uvicorn[standard]" python-multipart pytest
fi
exec env PYTHONPATH=. .venv/bin/python -m uvicorn jf.web.app:app --host 0.0.0.0 --port "${PORT:-8000}"
