# AGENTS.md — how to work in this repository

Everything here was learned by breaking something in this repo. Read it before
editing `core/`.

## Ground rules

1. **Never report a pass you did not measure.** If a gate cannot run, its status is
   `not_applicable` or `failed`, never `pass`.
2. **Never relax a gate to make a build green.** The four-prong solitaire does not
   fuse into one solid (DEF-001). The gates say so and the exports are refused.
   Changing `manifold_solid` to a warning would be the single worst change anyone
   could make here.
3. **Numbers travel with their method.** Every measurement dict carries
   `method`, and every limit carries `source`/`verification`.
4. **A limit is data, not a constant.** Manufacturing limits live in
   `data/manufacturing_profiles.json` with a citation and a verification flag.

## Kernels and frames (the two things that cost the most time)

### OCCT
* `BRepOffsetAPI_ThruSections` needs closed wires with **identical point counts**.
* A boolean of two solids that touch only **tangentially** produces an invalid
  solid. Overlap by at least ~0.05 mm of material, or do not touch.
* `ShapeFix_Shape` can hang forever on the topology a bad fusion leaves. It is not
  in the default pipeline (DEF-002).
* `ShapeUpgrade_UnifySameDomain` raises `Standard_OutOfRange` on some complex
  fuses; `K.unify_same_domain` now returns the input unchanged instead of dying.

### The ring/head frame (see `head_frame` in `core/cad/ring.py`)
```
local (x, y, z)  ->  world (x, y_girdle + z, -y)
```
* Ring world: **Z** = axial (band width), **Y** = radial (the ring's top),
  **X** = tangential.
* Stone local: **z** = radial outward, **x** = tangential, **y** = the band's
  WIDTH axis (not "down").
* A radius about the stone axis lives in the local **x-z** plane. A circular part
  built in local x-y is an arc standing across the band.
* `K.revolve` revolves about local z, which is why it is correct for anything
  that wraps.

### Measurements
* **Wall thickness: medial-axis inscribed spheres only.** Ray casting is 47 % too
  thick on a plain band and 97 % too thin on a lattice. Do not reintroduce it;
  the old number is kept as `ray_p01_mm` purely for comparison.
* Voxel guard is 4 M voxels. A 0.07 mm pitch on a 30 mm part gets the process
  OOM-killed.
* Punches must be anchored to the real `r_in`/`r_out`; a tilted surface-normal
  punch leaves crescents. Always run `verify_openings`.

### Web rule
`pitch_arc >= opening_size + min_web`. When it does not fit, **drop columns**;
never shrink the opening to make it fit.

## Runtime

```
cd implementations/agent-01/jewelforge
bash deployment/shim/build_gl_shim.sh          # once per sandbox
../../../.venv/bin/python tests/run_tests.py fast
../../../.venv/bin/python benchmarks/run_benchmarks.py --only A,H
pkill -f "uvicorn api.server"; uvicorn api.server:app --host 0.0.0.0 --port 8000
```

* `pip3 install` fails (PEP 668) - always use `.venv/bin/python`.
* `apt-get install libgl1` fails - use the GL shims.
* Playwright's Chromium download fails in this sandbox. Validate the frontend with
  `node --check`, HTTP status codes and GLB JSON parsing.
* `tests/test_ring.py` takes 5-6 minutes; use the `fast` selection.
* The uvicorn server must be **restarted** after any backend edit.
* Never commit generated meshes; `.gitignore` excludes `*.stl/*.step/*.glb/*.3mf`.

## Where to look

| question | file |
|---|---|
| why is the shield lofted, not revolved? | `agents/agent-01/decisions/ADR-001` |
| why is wall thickness medial-axis? | `decisions/ADR-002` |
| how honest is the photo pipeline? | `decisions/ADR-003` |
| what is broken right now? | `logs/01-known-defects.md` |
| which capabilities are actually evidenced? | `reports/01-verification-matrix.md` |
