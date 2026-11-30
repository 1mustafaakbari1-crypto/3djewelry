# Technical decisions — agent-07

Short log of decisions with the evidence that drove them. Architecture-level
rationale lives in `coordination/decisions/ADR-0007-architecture.md`.

1. **Raw OCCT instead of CadQuery.** CadQuery 2.5 could not import: the only
   installable OCP wheel here is 8.0.1 and exposes a different `TColgp` API.
   Rather than pinning an unavailable wheel, the kernel adapter talks to OCP
   directly. Cost: no CadQuery conveniences. Benefit: full access to
   `BRepPrimAPI`, `BRepOffsetAPI`, `BRepFilletAPI` and `STEPControl_*`, and one
   less layer to debug. Verified by an analytic self-test that agrees to ~1e-16
   relative error on revolve, torus and boolean-cut volumes.

2. **Headless GL stub.** OCCT's visualisation toolkits are linked even when only
   the modelling toolkits are used, and GL symbols resolve at load time, so the
   import fails in a container with no libGL. The bootstrap builds an inert
   `libGL.so.1` from the undefined GL symbols found with `nm`, and the launcher
   puts it on `LD_LIBRARY_PATH` (only honoured at process start). No rendering
   goes through it. Consequence: a fresh machine needs `gcc` once at startup.

3. **Two geometry kernels, cross-validated.** B-rep for the band/head metal
   (exact STEP), analytic meshes for gemstones and tubes (fast, guaranteed
   watertight). Every band profile is computed three ways — Pappus' theorem,
   the OCCT revolve, and the in-house mesh revolve — and they agree to 0.01 %.
   A disagreement would be a defect signal, not something to average away.

4. **Resize = rebuild, never scale.** `resize()` re-runs the construction with a
   new inner radius. The benchmark proves the stone width, facet count and prong
   count are unchanged across US 4–11 while the inner diameter matches the
   standard to <0.02 mm. The report lists what changed and what did not.

5. **Carat from geometry.** Instead of a carat↔millimetre lookup table, we solve
   for the stone width whose generated volume × published density equals the
   requested carat. A 6.5 mm round brilliant weighs 0.987 ct in this system vs the
   industry rule of thumb of 1.00 ct at 6.5 mm — a 1.3 % deviation that is
   reported, not hidden.

6. **Physical print files are metal-only.** Stones are set after casting, so the
   STL/3MF/STEP manufacturing deliverables contain metal only; a separate
   `full_with_stones` STL exists for visualisation and says so in its metadata.

7. **Metal-only QC on the fused B-rep.** The printable body is the fused metal
   solid, so watertightness/manifold/wall checks run on its tessellation. The
   merged multi-component mesh is reported separately with `component_count`
   warnings rather than being called a defect.

8. **Cost control on booleans.** Seat cutters are fused first and subtracted in a
   single boolean; a pavé ring with 8 seats takes ~9 s instead of timing out with
   20 sequential cuts. Milgrain beads are capped at 90 for boolean stability,
   and the cap is stated in the component metadata.

9. **Honesty mechanisms over marketing.** Non-availability is a first-class
   result: `NOT_IMPLEMENTED` for FEA and cast simulation, `UNVERIFIED` for CNC
   limits, `NA` for checks that cannot run, and Level 5 never granted
   automatically.

10. **No screenshot theatre.** Browser screenshots cannot be produced in this
    environment (no Chromium/Playwright), so evidence images are produced by the
    in-house CPU rasteriser from the exported geometry, plus the live viewer,
    which the user can operate. The distinction is stated in the report.
