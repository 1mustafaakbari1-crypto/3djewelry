# CadQuery against OCCT 8.0.1 — ABI mismatch (abandoned)

Date: 2026-11-30. Outcome: **abandoned, not retried.**

## Symptom
```
$ python3 -c "import cadquery"
ImportError: cannot import name 'TColgp_HArray1OfPnt' from 'OCP.TColgp'
```

## Cause
`cadquery==2.5.x` is built against OCP 7.7/7.8. The only wheels that install in
this image are `cadquery-ocp-novtk` 8.0.1, whose `TColgp` module has a different
set of classes (the `*_HArray1*` handles were reorganised). This is an ABI/API
incompatibility, not a missing dependency.

## Alternatives considered
- Pin OCP 7.8: no wheel available for this Python/glibc combination.
- Build CadQuery/OCP from source: no compiler toolchain budget for a 40-minute
  OCCT build inside the session.
- Use `cadquery-ocp` (with VTK): pulls libGL/VTK, which is unavailable here.

## Resolution
Removed CadQuery entirely and used `OCP` directly, behind a thin adapter
(`jewelforge/occt_kernel.py`) that exposes exactly the operations needed:
revolve, sweep, boolean fuse/cut, fillet, tessellate, STEP read/write, volume,
validity. This removed a broken layer and gave access to the full OCCT API.

Lesson for round 2: pin the kernel wheel version explicitly in a lockfile and
verify with an analytic self-test before writing application code.
