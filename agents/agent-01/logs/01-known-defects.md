# Known defects — open, with the evidence

This file exists because a system that only reports its passes is not a QC system.
Every entry was reproduced on the code in this repository; the reproduction is
given so the entry can be checked, closed, or attacked.

---

## DEF-001 — Prong-set solitaire fuses into many bodies (OPEN, HIGH)

**Reproduce**

```
cd implementations/agent-01/jewelforge
../../../.venv/bin/python - <<'PY'
from core.cad import ring as R
from core.manufacturing import prepare as prep
spec = R.RingSpec(profile="flat", width_mm=2.2, thickness_mm=1.7,
                  setting="four_prong", stone_diameter_mm=6.5, size_value=7)
asm = R.build_ring(spec, sections=16, tess_tol=0.12)
rep = prep.build_manufacturing_solid(asm, tess_tol=0.12)
print(rep.solid_count, rep.brep_valid, rep.notes)
PY
```

**Measured**

| section count | tess tol | bodies after fuse | B-rep valid |
|---|---|---|---|
| 16 | 0.12 | 18 | False |
| 32 | 0.05 | 10 | False |
| 48 | 0.02 | 12 | False |

The gate correctly **fails** this design (`manifold_solid`, `brep_valid`); it is
not reported as production-ready. What is wrong is that an ordinary, wearable
four-prong solitaire *cannot be built as one solid at all*.

**Root cause (isolated)**

The basket (`build_head_bearing`) and the prongs (`build_prongs`) are built in
two different frames, and their junction is a **near-tangency**:

* the prongs rise from `local z = -(head_height + 0.45)` while the stone's culet
  sits at `local z ≈ -2.90` for a 6.5 mm brilliant. For a 3.2 mm head the prong
  root is therefore ~0.75 mm **below the culet**, i.e. hanging in free space;
* the basket's "legs" are built in the local x-y plane, but the frame maps local
  y onto world -Z (the band's width axis), so the legs stand up *across* the band
  instead of wrapping around it; all four legs miss the shank (measured: every
  `common(shank, leg)` is empty);
* the gallery rail is a torus about local z, which is a ring standing on edge
  across the band rather than one wrapping the basket.

Several repairs were attempted and each was measured; the results are in
`logs/02-head-assembly-attempts.md`. Nothing was committed from those attempts
because none of them produced a valid single solid.

**What is NOT broken**

* the band alone is a valid, watertight, single solid;
* prong solids on their own are valid single solids;
* the basket on its own is a valid single solid;
* the gates correctly report the failure, the exports are refused, and the report
  says `manifold_solid` failed.

**Impact**

The reference *filigree* design (the round's actual target) is unaffected: it is
one body with 35/35 open apertures. Any prong-set solitaire built through this
pipeline will be reported as failing the manifold gate.

**Next step (unstarted)**

Rebuild the head in ONE frame: build prongs, basket and gallery as a single
local-frame body whose prong roots terminate *inside* the collar's height, then
transform once. The two hard constraints, both measured, are (a) no part may end
tangent to another part's face, and (b) a prong root must not extend below the
culet unless it is carried by a gallery strut that reaches the band.

---

## DEF-002 — `K.heal()` can hang indefinitely (OPEN, MEDIUM)

`ShapeFix_Shape` did not return within 10 minutes on the topology left by the
prong/basket fusion. Because it is a C++ call it cannot be interrupted by a
Python alarm. It is therefore **not** in the default pipeline; `prepare.py` keeps
an invalid solid invalid and fails the gate. Documented in the code at the point
where healing would have gone.

---

## DEF-003 — Reconstruction is a prior, not a reconstruction (BY DESIGN)

See `decisions/ADR-003-image-to-model.md`. On the reference photograph the
classifier answers `necklace_or_chain` at 35 % confidence, which is wrong. The
wrong answer is kept in `evidence/` rather than hidden.

---

## DEF-004 — No shrinkage compensation (OPEN, HIGH for production)

Casting shrinkage is not modelled. A cast ring will be smaller than the model.
Every profile still ends in `human_approval = requires_review`.

---

## DEF-005 — Benchmark category I (manufacturing profiles) is dominated by DEF-001

For a prong solitaire every profile returns `FAILS_PROCESS_CONSTRAINTS` with the
single failed rule `manifold_solid`, which measures DEF-001, not the profiles.
Category M (pierced shells, one body) is the profile comparison that is
meaningful, and it is reported separately.

---

## DEF-006 — Wall-thickness p01 is not monotone in shell wall (OPEN, HIGH)

**Measured (benchmark M, pierced shield, 16 apertures, pitch 0.12 mm)**

| `shell_wall_mm` | measured p01 | measured median |
|---|---|---|
| 0.9 | **0.845** | 1.396 |
| 1.0 | **0.778** | 1.396 |
| 1.2 | **0.580** | 1.466 |

A thicker shell must not measure thinner. The median behaves correctly (+0.07 mm
for +0.3 mm of wall); the **p01 does not**. That is the number the manufacturing
gate uses, so the gate is only safe in the conservative direction when the error
happens to be positive.

**Hypothesis (not yet confirmed)**

The p01 is the 1st percentile of the local-thickness field over *medial voxels*.
As the wall grows, the apertures' side walls get deeper, and the medial axis of
the web moves; at a 0.12 mm voxel pitch the thinnest structure is comparable to
the pitch, so the discretisation dominates. Benchmark H shows the same bias at
the thin end: a 0.6 mm slab measures 0.72 mm (**+20 %**) at the same pitch.

**Why it is not yet fixed**

The honest fix is to (a) refine the pitch adaptively near thin features and
(b) report the p01 with a discretisation error bar, then (c) cross-check each gate
result against a second, independent method (e.g. a ray cast restricted to
medial voxels) and fail the gate when the two disagree by more than the error bar.
Until (c) exists, the reported p01 must be read as **±20 % at 0.6 mm, falling to
±1.5 % at 2.4 mm**.

---

## DEF-007 — A fine-quality solitaire reports a 5.88 mm³ volume (OPEN, HIGH)

**Measured (benchmark O)**

| quality | sections | tess tol | total | reported volume |
|---|---|---|---|---|
| draft | 16 | 0.12 | 81.4 s | 105.11 mm³ |
| standard | 32 | 0.05 | 83.9 s | 222.71 mm³ |
| fine | 48 | 0.03 | 83.3 s | **5.88 mm³** |

The volume is not monotone in quality, and 5.88 mm³ is obviously wrong for a
20.7 mm × 2.2 mm band (the band alone is >200 mm³). It is the same
multi-body/invalid-solid defect as DEF-001 (the fused result at fine tessellation
contains 12 bodies and is invalid), so the volume is the sum over a broken solid.

**Consequence**: `benchmarks/results/benchmarks.json` category O must be read as a
**timing** benchmark only; its volume column is invalid until DEF-001 is fixed.

---

## DEF-008 — Benchmark I is uninformative until DEF-001 is fixed

Every profile fails with the single rule `manifold_solid`, which is DEF-001, not a
profile limit. The meaningful profile comparison is benchmark M (one-body pierced
shells), reported separately.

---

## DEF-009 — B-rep says valid, mesh says not watertight (OPEN, MEDIUM)

**Measured** on a finished job (`2dcf11892e2f`, filigree shield, draft quality):

```
preparation:  solid_count = 1, brep_valid = true, volume 496.14 mm3
validation.mesh: watertight = FAIL ("10281 unique edges; boundary/ non-manifold
                 edges present"), 1 critical failure, verdict INVALID
```

The two checks disagree. The B-rep is a single valid closed solid; the
tessellation of it has non-manifold edges. That means the *tessellator* is
producing a mesh with a seam, most likely at the loft's closing section where the
first and last arcs meet.

**Why this matters**: the STL is what most workshops print or cast from. A
non-watertight STL is rejected by many slicers, and the system correctly refuses
to release the part - so the *gate is right* even though the B-rep is fine.

**Why it is not yet fixed**: the fix is in the tessellation of the loft's closing
section (weld the closing section's vertices, or use a single `BRepMesh` pass over
the fused solid rather than per-part meshes). This was not attempted because it
requires a change in the loft builder that needs its own validation round.

**Interim position**: the pipeline reports `INVALID` at level 2 and does not offer
the part as production-ready. That is the correct behaviour given the evidence.

---

## DEF-010 — STEP export crashed on an Assembly (FIXED)

`export_step(shape, path)` handed its argument straight to
`STEPControl_Writer.Transfer`. Callers naturally pass an `Assembly`, and pybind11
raised a bare `TypeError` listing OCCT overloads — on all three gallery rings at
once. `_as_compound()` now coerces an Assembly / list / bare shape, compounding
several solids rather than fusing them (a STEP file may legally hold an assembly,
and fusing the three linked Trinity bands would destroy the design).

## DEF-011 — STEP "verified" required exactly one solid (FIXED)

`verified = ... and solids == 1` marked a perfectly good three-band STEP as
unverified. The acceptance rule is now: validity after read-back, **solid count
read back == solid count written**, and relative volume change ≤ 1e-3. That is
what "verified" should have meant; the old rule was checking the wrong thing.

## DEF-012 — pipe shell silently truncates a helix (OPEN, MEDIUM)

`BRepOffsetAPI_MakePipeShell` with a **helical spine** returns a valid solid of the
correct cross-section but only ~1/100 of the correct length:

| sweep | measured volume | analytic | ratio |
|---|---|---|---|
| helix, r=0.36 mm, 1 turn, R=8.35 | 0.073 mm³ | 21.4 mm³ | 0.003 |
| same, r=0.72 | 0.290 mm³ | 85.4 mm³ | 0.003 |
| same, r=3.0 | 5.04 mm³ | 1483 mm³ | 0.003 |
| straight spine control, r=0.36 | 1.190 mm³ | 1.221 mm³ | 0.97 |

The error scales exactly with r², i.e. a correct section swept along a short
length. Fitting the spine to a B-spline and setting an explicit `gp_Ax2`
transport frame changed nothing.

**Workaround in use:** `_helix_tubes` builds the barrel as a fused chain of
tapered tubes (measured 20.24 mm³ vs 21.36 mm³ analytic — 5 % low because the
polyline chords sit inside the true helix). Correct for this part, and cheap.

**Not diagnosed further.** The next step would be to test the same pipe shell
with a manually parameterised helix edge rather than a polyline-derived spine,
to separate "helical spine" from "long spine" as the cause.

## DEF-013 — inscribed blocks were tangent, not biting (FIXED)

The B.zero1 inscription blocks were placed with their centre at
`r_rim_out + h/2`, i.e. touching the rim's outer face at a line. A 0.025 mm
overlap still returned an EMPTY intersection and the fuse left **13 separate
solids**; the ring looked right and was wrong. The blocks now bite in by 22 % of
their height, and `tests/test_iconic.py::test_rims_are_one_solid` asserts the
result is one solid.

**Generalisation worth keeping:** in OCCT a tangential or near-tangential contact
is not a fusion. Overlap by ~10 % of the smaller feature's thickness.

## DEF-014 — `K.box` builds from the origin, not centred (documented)

`K.box(dx, dy, dz)` spans `(0,0,0)` to `(dx,dy,dz)`. Translating by what looks like
a centre puts a part half a box off. This cost a debugging cycle on the
inscription; `core/cad/occt.py` now says so in the docstring.

---

## DEF-015 — The gallery GLBs shipped without their materials (FIXED)

`export_glb(assembly, path, materials=None)` takes the PBR factors as an argument.
`benchmarks/build_gallery.py` called it without them, so all three rings exported
with:

```
metallicFactor 0.0
baseColorFactor [0.8, 0.8, 0.8]
```

i.e. a *correct* model that renders as grey plastic. The bug was invisible in the
Python output (the exporter reported `verified: true` — it was verified as
geometry) and only appeared when the glTF JSON was parsed. Fixed by building the
material dict from `MaterialLibrary` and passing it; the GLBs now carry
`metallicFactor 1.0`, `roughnessFactor 0.07` and the alloy's own base colour.

**Lesson that generalises:** an export can be geometrically verified and still be
wrong for its purpose. Verification must include the properties the consumer
actually needs.

## DEF-016 — `/api/gallery` overwrote the export verification with URLs (FIXED)

The endpoint wrote `item["exports"] = {fmt: url}`, replacing the per-format
verification records written by the build script. The page would therefore have
shown **0 verified** for five verified files. URLs now live in `export_urls` and
`exports` keeps the measurements.

## DEF-017 — STL was listed but never produced (FIXED)

`export_urls` advertised an STL for each ring that the build script never wrote,
so the link would 404. The STL is now generated from the merged metal mesh and
verified by its triangle count. Gallery totals: **5/5 formats verified per ring,
15/15 overall.**
