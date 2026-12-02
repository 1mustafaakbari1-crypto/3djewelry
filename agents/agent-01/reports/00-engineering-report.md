# Jewelforge — how it works, what it measures, what it does not

**A parametric jewellery CAD + QC system built on a real B-rep kernel (OCCT 7.8),
with gates that refuse to pass what it cannot verify.**

This document is the map. Every number in it was produced by code in this
repository; the commands to reproduce each one are given. Where something is not
known, the text says so instead of guessing.

---

## 1. The pipeline, end to end

```
            photo ──► core/reconstruction ──► measured prior (MEASURED/INFERRED)
                                                   │
 RingSpec / FiligreeSpec ◄───────────────────────  │
        │
        ▼
 core/cad  ──► Assembly of B-rep solids + faceted gemstones
        │        (OCCT: lofts, booleans, real prisms for the apertures)
        ▼
 core/geometry/validate ──► manifold, volume, interference, wall thickness
        │                   (wall thickness = maximal inscribed spheres on the
        │                    medial axis - NOT ray casting, see ADR-002)
        ▼
 core/physics ──► mass, centre of mass, inertia tensor, bending, thermal sizing
        │
        ▼
 core/manufacturing ──► fuse to one solid, then gate against a PROCESS PROFILE
        │                (limits are data with citations, not code constants)
        ▼
 core/export ──► STL | STEP | 3MF | OBJ | GLB - each re-read and verified
        │
        ▼
 report (5 independent release levels) + traceability manifest (sha256)
```

Ten stages, each timed, each with its own status. A stage that fails does not stop
the pipeline; it makes the release level fail, and the reason is written into the
report. There is no single "PASS" badge anywhere in the product.

## 2. The five release levels

| level | question it answers | can it be bypassed? |
|---|---|---|
| L1 geometry | is there a closed, valid solid at all? | no |
| L2 topology | is it ONE body, with the apertures actually open? | no |
| L3 manufacturing | does it satisfy the chosen process profile? | no |
| L4 physical | does the mass/physics check out (density, inertia sanity)? | no |
| L5 approval | has a human signed off? | **can never pass automatically** |

L5 is always `requires_review`. A machine cannot approve a casting.

## 3. What is genuinely hard here, and how it is handled

### 3.1 Pierced shells cannot be made by revolving a plate
Revolving a 1.0 mm plate and trimming it with a silhouette prism leaves the wall
at **0.10 mm** at the silhouette's vertical extremes, because a straight prism
edge is tangent to a cylinder there. The accepted construction lofts closed arc
sections, so every section is perpendicular to the surface and the wall is
exactly `shell_wall_mm` by construction. ADR-001 records the rejection and the
measurement.

### 3.2 Wall thickness on a lattice defeats ray casting
On a 0.95 mm pierced shell, an inward-ray measurement returns **p01 = 0.024 mm** -
97 % wrong - because almost all surface of a lattice is the lip of an aperture,
where the normal runs *along* the wall. On a plain 1.3 mm band the same method is
**47 % too thick**, because "inward" on the bore points across the finger hole.
The metric now used is the standard maximal-inscribed-sphere medial-axis
definition, validated against known slabs in benchmark H. ADR-002 records three
failed intermediate attempts.

### 3.3 The castable web rule
Apertures are laid out on an arc, and the pitch must satisfy
`pitch >= opening_size + min_web`. Applying the web as a *size reduction* makes
every hole too small; the implemented rule **drops columns** until the pitch
fits, and records the reduction in `spec._applied` so the report shows that the
lattice was thinned rather than silently shrunk.

### 3.4 Exports are verified by reading them back
Every STL/STEP/3MF/OBJ/GLB is parsed again after writing. STEP is re-read through
the kernel and its volume compared with the source B-rep. A write that produces a
file the reader rejects is a **failure**, not a success with a warning.

### 3.5 Every gate says how it measured
`{"rule": "min_wall", "measured_mm": 0.84, "required_mm": 0.7,
 "method": "medial-axis inscribed spheres, pitch 0.09 mm", "status": "pass"}` -
the method travels with the number, so the number cannot be read out of context.

## 4. Measured capability

| measurement | result | reproduce |
|---|---|---|
| Ring-size law vs trade tables (US 3-13) | max error **0.0453 mm**, mean 0.0228 mm | `--only A` |
| Round brilliant mass model | 6.5 mm → **0.2052 ct** modelled vs 0.2577 ct trade rule | `--only C` |
| Inertia tensor vs analytic cube/sphere | rel. error **0.0 / 0.0004** | `--only G` |
| Invalid specifications rejected | **5/5** with actionable messages | `--only N` |
| Pierced shield | **35/35 apertures open, 1 body**, mass 9.3 g (22K) | full API job |
| Wall-thickness metric on known slabs | max relative error **20 %** (0.6 mm slab), 1.5 % at 2.4 mm | `--only H` |
| Export round-trip | 5/5 formats re-read and volume-verified | `--only F` |

The full generated table is at
`implementations/agent-01/jewelforge/benchmarks/BENCHMARKS.md` (regenerate with
`benchmarks/make_table.py` - it is never hand-written).

## 5. What this system does **not** do

Read this before trusting anything above.

1. **No image → surface reconstruction.** The photo pipeline measures a silhouette
   and proposes parameters. On the reference photograph it mis-classifies the
   object as a necklace. ADR-003.
2. **Prong-set solitaires do not fuse into one valid solid.** DEF-001, with a
   reproduction and measurements. The gates catch it and refuse to export it.
3. **No shrinkage compensation, no sprue design, no support generation.**
4. **No certification and no automatic approval.** L5 always requires a human.
5. **No path-traced rendering.** The viewer is three.js PBR; the offline renderer
   is a numpy z-buffer rasteriser with honest, approximate optics.
6. **Generic process profiles are flagged `unverified`** in the UI and in every
   report. Only the Formlabs figures are vendor-documented.
7. **The wall-thickness p01 is not monotone in wall thickness** (DEF-006: 0.845 /
   0.778 / 0.580 mm measured for 0.9 / 1.0 / 1.2 mm shells). It is accurate to
   +20 % at 0.6 mm and ±1.5 % at 2.4 mm; inside that band it cannot be trusted to
   better than the discretisation.
8. **Timing benchmarks are trustworthy, the volume column of benchmark O is not**
   (DEF-007: fine quality reports 5.88 mm3 for a 200+ mm3 band, because the fused
   solid is multi-body - DEF-001).

## 5b. Iconic pre-2020 reconstructions (gallery)

Three designs rebuilt as real solids, browsable at `/gallery.html`:

| ring | year | parts | solids | mass | exports verified |
|---|---|---|---|---|---|
| Cartier Trinity | 1924 | 3 bands, 3 golds | 3 (correctly: linked, not fused) | 19.36 g | 4/4 |
| Tiffany Forever band | 1993 | 1 | 1 | 20.43 g | 4/4 |
| Bvlgari B.zero1 | 1999 | rims + ceramic core + helix | 3 | 14.92 g | 4/4 |

Every number is computed from the solid by `benchmarks/build_gallery.py`, which
also writes `gallery/measurements.json`; the web page reads only that file, so it
cannot drift from the geometry. The reconstructions are **studies of form**, not
replicas: dimensions are taken from the photographs and published sizes, not from
manufacturer CAD, and no logo or hallmark is reproduced.

Four defects were found and fixed by building these (DEF-010 … DEF-013):
a STEP export that crashed on an `Assembly`, a "verified" rule that demanded
exactly one solid, inscription blocks that were tangent instead of biting, and a
helical pipe shell that silently truncated to 1/100 of its length.

## 6. Repository map

```
core/cad/          OCCT wrapper, ring builder, filigree shield builder,
                   iconic pre-2020 reconstructions (iconic.py)
core/geometry/     manifold, interference, medial-axis wall thickness
core/physics/      mass, inertia, bending, thermal, build orientation
core/manufacturing/ fusing, healing policy, 8 process profiles
core/export/       STL, STEP, 3MF, OBJ, GLB writers + read-back verification
core/reconstruction/ single-image analysis with provenance tags
core/project/      job pipeline + traceability store
api/server.py      FastAPI job server (25 routes)
web/               three.js r169 viewer, no build step
tests/             7 suites, 113 assertions
benchmarks/        categories A-R, writes benchmarks/results/benchmarks.json
```
