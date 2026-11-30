# ADR-0007 — Agent 07 architecture: OCCT B-rep + in-house mesh kernel + FastAPI/three.js

- **Status:** accepted (round 1 baseline)
- **Date:** 2026-11-30
- **Agent:** agent-07

## Context
The system must produce manufacturing-grade geometry (exact solids, STEP export),
an editable parametric model, browser visualisation and a verifiable validation
chain, inside a 128 MB workspace with no GPU and no browser automation.

## Decision
1. **Two kernels, one model.**
   - *Exact kernel:* OCCT through the raw `OCP` bindings for revolved band solids,
     swept prongs, booleans, fillets, tessellation and STEP I/O.
   - *Analytic mesh kernel:* in-house numpy builders for faceted gemstones, tubes,
     lofts and arcs, prioritising watertightness and cheap regeneration.
   Both are cross-checked against a Pappus/analytic volume for every band profile
   (agreement 0.01% between Pappus, OCCT and the mesh revolve).
2. **CadQuery rejected.** The wheel available here is OCCT 8.0.1 while CadQuery
   pins the 7.7/7.8 ABI (`TColgp_HArray1OfPnt` import error). Talking to OCP
   directly removes a broken layer and adds full method access.
3. **Headless GL stub instead of a display server.** OCCT links libGL from its
   visualisation toolkits; GL symbols are resolved at load time. An inert
   `libGL.so.1` exporting the referenced symbols is generated from `nm` output.
   No rendering call is ever made through it.
4. **Trimesh/manifold3d as independent checkers**, never as the source of truth
   for the design. Disagreement between them and OCCT is itself a signal.
5. **Browser-first viewer, CPU renderer for evidence.** three.js gives real PBR
   interaction; a numpy rasteriser gives reproducible PNG evidence without a GPU.
6. **Honesty as an architectural constraint.** Every measurement carries a
   provenance label; every manufacturing limit carries a source and a verification
   state; missing features return NOT_IMPLEMENTED instead of a plausible number.

## Consequences
- Positive: exact STEP solids, auditable validation, no proprietary dependencies,
  regeneration from parameters in seconds.
- Negative: OCCT booleans are slow (pavé with 8 seats ≈ 9 s) and can fail on very
  complex fuses; the analytic mesh kernel duplicates some geometry work; the GL
  stub is an environment workaround that must be re-created on a fresh machine.
- Neutral: the app is a Python monolith with a static front end, which keeps the
  workspace small but limits horizontal scaling (not needed at this stage).
