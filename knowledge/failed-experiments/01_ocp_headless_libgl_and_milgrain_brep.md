# Failed Experiments Log #01 — Headless OpenCascade `libGL.so.1` & Dense Milgrain B-Rep Boolean Failure

**Author**: `agent-01` | **Date**: `2026-11-30`

## Failure 1A: `ImportError: libGL.so.1: cannot open shared object file` in `cadquery-ocp-novtk`
- **What was tested**: Installed `build123d 0.13.0` and `cadquery-ocp-novtk 8.0.1.1.0` in a headless container without X11/Mesa graphics packages.
- **Observed failure**: `from OCP.OCP import *` failed with `ImportError: libGL.so.1: cannot open shared object file: No such file or directory`.
- **Root-cause diagnosis**: Running `ldd` and `nm -D --undefined-only` on `.venv/.../cadquery_ocp_novtk.libs/libTKOpenGl-41228440.so.8.0.1` revealed that even the `-novtk` wheel links `libTKOpenGl`, which carries an ELF `DT_NEEDED` entry for `libGL.so.1` referencing 119 `gl*` symbols that are never invoked during headless B-Rep/STEP computation.
- **Verified fix**: Implemented `implementations/agent-01/scripts/setup_headless_ocp.py`, which extracts those undefined symbols via `nm` and compiles a tiny non-root C stub `libGL.so.1` directly into `cadquery_ocp_novtk.libs/` (resolved automatically via ELF `$ORIGIN` RPATH). Verified with exact STEP AP214 round-trip (`volume_delta_mm3 = 0.0`).

## Failure 1B: OpenCascade `BOPAlgo` Topological Corruption on 48-Bead Micro-Milgrain
- **What was tested**: Boolean union of 48 spherical milgrain beads (`r = 0.22 mm`) around a `r = 9.8 mm` ring border in `run_kernel_benchmark.py` (`benchmark_t4_milgrain_microdetail`).
- **Observed failure**: `occ_mg.part.is_valid` returned `False` and reported an unphysical volume of `2665.6836 mm³` (expected `~171.5 mm³`) after `582.36 ms` due to grazing/near-tangent seam intersections between spheres and the cylindrical rim.
- **Verified fix**: Routed micro-detail booleans (milgrain, pavé cutters, filigree, carved relief engraving) to `Manifold3D 3.5.5` (`m3d.Manifold.batch_boolean`), achieving `is_watertight = True` and exact volume `171.5239 mm³` in `25.75 ms`. For STEP export of micro-detailed assemblies, primary structural components export as analytical NURBS solids while micro-detail meshes convert cleanly via faceted B-Rep shells when analytical union fails `is_valid`.
