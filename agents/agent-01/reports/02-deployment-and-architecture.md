# Deployment and architecture

## Running it

```
cd implementations/agent-01/jewelforge
bash deployment/shim/build_gl_shim.sh                 # GL shims for the headless box
../../../.venv/bin/python -m uvicorn api.server:app --host 0.0.0.0 --port 8000
```

Open the app, set the parameters, press **Analyse image** to load a photograph,
then **Build**. The viewer streams `/api/job/{id}/model.glb`; the report panel
reads `/api/job/{id}/report`.

The same thing without a browser:

```
curl -X POST localhost:8000/api/build -H 'content-type: application/json' \
     -d '{"design":"filigree","quality":"standard","profile":"formlabs_castable_wax_resin_v1"}'
# -> {"job_id": "..."}
curl localhost:8000/api/job/<id>            # progress, stage timings
curl localhost:8000/api/job/<id>/report     # gates, physics, openings, manifest
curl -o out.step localhost:8000/api/job/<id>/model.step
```

## The 25 routes

| group | routes |
|---|---|
| build | `POST /api/build`, `GET /api/job/{id}`, `DELETE /api/job/{id}` |
| report | `/api/job/{id}/report`, `/report.json`, `/verify` |
| models | `/model.glb` `/model.stl` `/model.step` `/model.3mf` `/model.obj` |
| reference data | `/api/profiles`, `/api/metals`, `/api/gems`, `/api/standards` |
| image | `POST /api/analyze`, `/api/analyze/{id}/overlay.png` |
| projects | `GET/POST /api/projects`, `GET /api/projects/{id}`, `/attach` |
| misc | `/api/health`, `/api/render`, `/` (static) |

## Why these choices

**OCCT 7.8 (via `cadquery-ocp`) rather than a mesh kernel.** The whole point is
real B-rep: STEP output, exact booleans, and a `BRepCheck` validity answer that
meshes cannot give. The cost is that OCCT will happily produce an *invalid* solid
from a tangential boolean, which is why every fusion is validity-checked and the
gates refuse invalid geometry.

**Three.js r169 vendored, no build step.** A jewellery viewer must work offline
and must not depend on an npm install at runtime. The vendor directory holds
three's core plus exactly the four addons used (OrbitControls, GLTFLoader,
RoomEnvironment, RGBELoader), all at the same revision.

**FastAPI + a file-backed job store.** A build takes 15-140 s, so it cannot be a
request/response call. Jobs are directories under `/tmp/jewelforge_jobs/<id>/`
with a JSON state file; the project store copies finished jobs to
`jewelforge/store/<project>/<job>/` with a sha256 manifest. No database, because a
single-user CAD tool does not need one and a directory is inspectable.

**Numpy z-buffer renderer for offline images.** A path tracer would be better and
was not built. The renderer states its optics as approximations (Lambert + one
Blinn-Phong lobe, no shadows, no GI) in its own output metadata.

## Performance envelope (measured, benchmark O)

| quality | sections | tess tol | build | prepare | total |
|---|---|---|---|---|---|
| draft | 16 | 0.12 | see `benchmarks/results/benchmarks.json` | | |
| standard | 32 | 0.05 | | | |
| fine | 48 | 0.03 | | | |

The pierced-shield build dominates: each aperture is a boolean against a lofted
BSpline surface (~3.6 s per cut, vs 0.6 s against a surface of revolution), and
the aperture count is capped at 40.

## Failure policy

| failure | behaviour |
|---|---|
| invalid spec | `400`/job error `Design rejected: <reason>` - user error, not a crash |
| boolean fails | the part is skipped, recorded in `steps`, the gate fails |
| invalid solid | the gate fails; **no** export is offered |
| export write/read mismatch | the export is reported `failed`, not `ok` |
| aperture blocked | LEVEL_2 is force-failed and the blocked count is shown |
| any gate | L5 `requires_review` - a human must approve |
