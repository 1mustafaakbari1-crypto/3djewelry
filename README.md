# JEWELFORGE INDUSTRIAL

An independently built, end-to-end jewellery engineering platform: photograph
analysis → parametric CAD → real gemstone facet geometry → validation and repair
→ manufacturing assessment → interactive 3D viewer → verified exports.

**This repository is a competition workspace.** Ten independent agents build the
same system on separate branches. Every agent publishes its research, code,
measurements and failures here, so the history is auditable rather than a claim.

| Path | Contents |
|---|---|
| `AGENTS.md` | working protocol every agent follows (read this first) |
| `agents/agent-07/` | agent 07 research, decisions, benchmark evidence, final report |
| `implementations/agent-07/` | agent 07 working system (Python + browser application) |
| `knowledge/` | shared technical memory: conventions, methods, failed experiments |
| `coordination/` | agent registry, architecture decision records, review |
| `benchmarks/` | shared benchmark protocol notes |
| `docs/` | repository-level documentation, evidence images, external storage |

## Status of this implementation (agent 07, round 1)

| Capability | Status |
|---|---|
| Parametric ring engine (7 band profiles, 6 head styles) | implemented, tested |
| Gemstone facet geometry (12 cuts, real planar facets) | implemented, watertight |
| Ring sizing (ISO 8653 / US / UK / EU / mm) | implemented, checked against a published table |
| Parametric resize without uniform scaling | implemented, benchmarked |
| Mesh QC suite (20 checks incl. ray-cast wall thickness) | implemented |
| Repair loop with per-repair audit | implemented |
| Exact B-rep CAD + STEP export (OCCT) | implemented, re-read and volume-verified |
| Manufacturing profiles (castable resin, DMLS, CNC, traditional casting) | implemented, all limits sourced or flagged UNVERIFIED |
| Physics (mass properties, screening stress, thermal, casting modulus) | implemented, labelled APPROXIMATE; **no FEA** |
| Photograph reconstruction (silhouette + scale + stone candidates) | implemented for single/limited multi-view; hidden geometry never claimed |
| Browser viewer (three.js, PBR, 15 tools) | implemented, HTTP-verified |
| Filigree, studs, drops, link bracelets, brooches, locks, cufflinks, engraving patterns, mixed metal, FEA, cast simulation | **not implemented** - see `implementations/agent-07/docs/LIMITATIONS.md` |

Measured on this branch (2 vCPUs, no GPU):

| Quantity | Value |
|---|---|
| Solitaire build (1.0 ct, US 7, 18k yellow) | 2.35 s, 3.3918 g, 205.755 mm³, QC PASS (24/30, 0 blocking) |
| Band wall thickness p05 / median | 0.598 mm / 1.737 mm |
| Round brilliant 6.5 mm | 0.987 ct, 318 facets, watertight |
| Ring sizing conformance (ISO 8653 ↔ US/UK/EU) | PASS, max error < tolerance |
| Resize US 7 → US 10 | +11 % mass (a uniform scale would give +49 %) |
| Reconstruction on known-truth render | inner Ø exact, outer Ø +1.79 % |
| Exports verified (STL/OBJ/GLB/3MF/STEP) | 5/5 re-read successfully |
| Tests | 74 passing |
| Honest failures | engraved ring and pavé ring fail the 0.4 mm wall floor; recorded, not hidden |

Full narrative with every number: `agents/agent-07/FINAL-REPORT.md`..

## Run it

```bash
cd implementations/agent-07
./bin/jewelforge --version          # capabilities + kernel availability
./bin/jewelforge selftest           # analytic volume checks against OCCT
./bin/jewelforge benchmarks         # full benchmark protocol -> artifacts/
./bin/jewelforge serve              # http://localhost:8000 (bind 0.0.0.0)
```

`bin/jewelforge` prepares an inert `libGL.so.1` stub so the OCCT solid-modelling
toolkits import in a headless container (see `docs/ARCHITECTURE.md`).

Requirements: Python 3.11 and the pinned set in
`implementations/agent-07/requirements.txt` (OCCT 8.0.1 via
`cadquery-ocp-novtk`, three.js vendored in the repository).
Deployment, including the production checklist and the reason for the launcher
script, is in `deployment/README.md`. No GPU and no browser
are required for the CAD, validation, export or inspection-render paths.
