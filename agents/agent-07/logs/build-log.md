# Agent 07 activity log (auditable, chronological)

| time (UTC) | action | evidence |
|---|---|---|
| 08:15 | Cloned/initialised branch `arena/f9364522-3djewelry` from `31b9203`; inspected environment: Python 3.11.2, no numpy, 2 CPUs, 3.8 GB RAM, 20 GB disk, no browser automation | shell transcript |
| 08:17 | Installed stack from PyPI: numpy, scipy, trimesh, manifold3d, shapely, Pillow, fastapi, uvicorn, pydantic, scikit-image, `cadquery-ocp-novtk` (OCCT 8.0.1) | `pip` logs |
| 08:18 | CadQuery 2.5 failed to import against OCP 8.0.1 (ABI mismatch) → decision: raw OCP | `knowledge/failed-experiments/cadquery-abi.md` |
| 08:20 | OCCT import failed without libGL; generated an inert `libGL.so.1` stub from 119 undefined GL symbols → OCP loads; analytic volume check 785.398 mm³ exact | `bin/jewelforge`, config.py |
| 08:22 | Kernel self-test: revolve 452.3893421169 vs analytic 452.3893421169 (rel err 1.3e-16), torus, boolean cut, tessellation drift | `./bin/jewelforge selftest` |
| 08:24 | Found OCCT revolve returns zero volume for a profile revolved about a non-normal axis; fixed convention to (r,z) profile + Z axis | `knowledge/failed-experiments/occt-revolve-axis.md` |
| 08:26 | Gemstone generator: first version was open (crown/pavilion separate shells, euler 2, 2 components) → added girdle band and index-based stitching | commit + benchmark |
| 08:27 | Carat solver validated: 6.5 mm round brilliant = 0.987 ct, depth ratio 0.615 | results.json |
| 08:29 | Fixed domed and D-shape band profiles after the Pappus/OCCT/mesh three-way check disagreed (area 1.222 vs 3.268 mm²) | benchmark A |
| 08:31 | QC suite + ray-cast thickness; first solitaire: 30 checks, PASS, p05 wall 0.598 mm | `quality_control.json` |
| 08:33 | Manufacturing profiles with Formlabs/DMLS sources; all four verdicts computed | results.json |
| 08:35 | Exports STL/OBJ/GLB/3MF/STEP written and re-read by independent readers; STEP volume 205.52 mm³ valid | `benchmarks/exports` |
| 08:37 | Photograph reconstruction round-trip: inner Ø exact, outer Ø 1.8 % error on a known-truth render | benchmark R |
| 08:39 | Found the seat-cut bug: cuts applied then discarded by a later fuse (removed 0 mm³). Fixed order; pavé now removes 7.25 mm³ and exposes a real thin-wall failure | benchmark F |
| 08:41 | QC calibration bug: `model_scale` rejected 1 mm pavé stones (limit 1–300 mm) → 0.25–300 mm | benchmark F2 |
| 08:45 | Full benchmark suite run, results published | `artifacts/benchmarks/results.{json,md}` |
| 08:50 | Web application + API smoke-tested over HTTP (index, vendored modules, build, export, GLB) | `docs/API.md`, PR |
| 08:58 | Documentation audit found a stale claim: prongs were documented as 45/135/225/315 degrees. Measured azimuths are 0/90/180/270 (prong_0..3), so the claim was wrong and was corrected in docs/LIMITATIONS.md and locked by a test | `tests/test_ring_details.py` |
| 09:02 | 68 -> 72 tests after adding ring-detail and UI-contract checks | `logs/test-run.txt` |
| 09:12 | Photo→build chain verified over HTTP: upload render, analyse with US 7 reference (inner Ø 17.313 mm measured, scale 0.047272 mm/px), then build from the analysed spec | project history + `results.json` R |
| 09:14 | That test exposed defect #9: a wrongly-shaped build payload returned 200 with a default ring. Builder is now strict, accepts documented aliases and the `ring_spec` shape; two API tests added | `logs/failures-and-fixes.md` |
