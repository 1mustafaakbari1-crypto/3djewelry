# Evidence index

Images in `docs/evidence/` are produced by this system's own CPU rasteriser from its
own exported geometry. They are **renders, not photographs**, and they are not
proof of validity — the numerical evidence is in
`implementations/agent-07/artifacts/benchmarks/results.json` and
`agents/agent-07/logs/test-run.txt`.

| File | What it is | How it was produced |
|---|---|---|
| `solitaire_hero.png` | 1.0 ct solitaire, US 7, 18k yellow, domed band | `jewelforge render` on the built assembly (z-buffer + GGX studio lighting) |
| `solitaire_front.png` | same ring, front elevation | render view preset; used as reconstruction input |
| `reconstruction_input_front.png` | the "photograph" fed to the reconstruction benchmark | rendered from the model, so the ground truth is genuinely known |

## What these images do and do not show
- They show real geometry from the parametric model, with real facet geometry and
  real material colours from the dataset.
- They do **not** show physically accurate refraction, dispersion or caustics:
  the rasteriser has no ray-traced interior paths, and the browser viewer uses
  `MeshPhysicalMaterial` transmission, which is an approximation.
- A beautiful render is not evidence of manufacturability. That argument is made
  only by the validation, thickness, interference and export round-trip results.

## Reproduce
```bash
cd implementations/agent-07
LD_LIBRARY_PATH=.runtime/glstub PYTHONPATH=. ./bin/jewelforge benchmarks
# renders land in artifacts/benchmarks/renders/ and artifacts/renders/
```

## Round 2 — photograph to pierced openwork, exercised over HTTP

Reproduce (server running, project id is any project you created):

```bash
cd implementations/agent-07
LD_LIBRARY_PATH=.runtime/glstub PYTHONPATH=. python3 -m uvicorn jewelforge.api.server:app --host 0.0.0.0 --port 8000
# 1. create a project, upload the reference photograph, then:
curl -X POST localhost:8000/api/projects/<pid>/openwork -H 'content-type: application/json' \
  -d '{"from_photo":true,"size_system":"us","size_value":7,
       "params":{"hole_columns":20,"hole_bands":7,"rib_width_mm":0.55,
                 "bell_wall_mm":0.55,"mesh_quality":"standard"}}'
# 2. export + inspect renders
curl -X POST localhost:8000/api/projects/<pid>/export -H 'content-type: application/json' \
  -d '{"version":<v>,"formats":["stl","obj","glb","3mf","step"],"render":true}'
```

Recorded from a real run of the above (project `p45ce1ec11f`, photo `image-1.png`,
208 518 B, sha256 `1862a986bed4…`):

| step | result |
|---|---|
| `POST /openwork` (from_photo, US 7, standard) | HTTP 200, version 3, **164.7 s**, bell 26.0 mm (aspect 1.311 → 29.32 mm, capped), **11.261 g**, 63 490 faces, fused into 1 solid |
| wall thickness (QC, fused body) | p05 **0.5494 mm**, min **0.5487 mm** on a declared 0.55 mm wall |
| QC | **PASS** — 13 pass / 0 fail / 1 warn / 1 n/a, 0 blocking |
| openings | 126 prisms cut through the wall, all verified open along their axis; genus 86, 1 component, watertight |
| `POST /export` (stl, obj, glb, 3mf, step, render) | HTTP 200 in 90 s: STL 3 174 584 B (63 490 triangles, byte count matches), OBJ 4 444 251 B (63 490 faces), GLB 1 514 484 B (magic + declared length ok), 3MF 808 030 B (package read back) — all verified by independent readers. **STEP refused with a stated reason**: a sewn B-rep of 63 490 faces would write ~161 MB |
| manufacturing | castable resin **PASS**; DMLS + traditional casting **REQUIRES_ENGINEERING_REVIEW**; CNC + wax milling **FAIL** |
| CLI parity | `tools/convert_photo.py` on the same photo: **11.261 g / 63 490 faces** — identical to the API run (the endpoint used to skip the height cap and build 12.234 g; fixed and pinned by a test) |
| `POST /resize` on the openwork version | **HTTP 422** — "not a parametric ring: resizing it would be a different design, not a resize" |
| test suite | **94 tests pass** in 138 s |

The renders in `implementations/agent-07/artifacts/converted/bell_ring/renders/`
are produced by the project's own CPU rasteriser from the exported geometry.
Where the near and far walls' openings line up, the far wall is visible through
the near ones; that see-through is a render effect, not thin metal — the same
body measures 0.5494 mm minimum wall thickness.
