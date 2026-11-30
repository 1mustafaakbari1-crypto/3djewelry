# Benchmarks: what is measured, and how to read the table

Full results: `artifacts/benchmarks/results.md` (human) and `results.json` (machine).
Protocol: `benchmarks/PROTOCOL.md` at the repository root.
Everything here is produced by one command:

```bash
./bin/jewelforge benchmarks      # ~120 s on 2 CPUs
```

## Ring benchmarks (A–P)

| ID | Design | What it exercises |
|---|---|---|
| A | plain flat band | minimal case; band profile maths |
| B | solitaire, 1.0 ct | prongs, seat cut, gallery, gem interference |
| C | multi-stone (three-stone) | several gems, several seats, more booleans |
| D | engraved (groove) | engraving cutter and its effect on wall thickness |
| F | pavé (8 seats) | seat distribution, **and a real wall-thickness failure** |
| G | eternity band | many small seats around the circumference |
| P | milgrain | small repetitive geometry, boolean-cost cap at 90 beads |
| H | signet | a non-ring-top construction; solid approximation, flagged |

Reported per row: build time, peak memory, component count, metal volume, mass,
watertightness, face count, QC verdict with blocking failures, wall-thickness
percentiles, per-process manufacturing verdicts, editability.

**D and F are FAILs and stay FAILs.** The engraved groove thins the band below
0.4 mm in the p05 region; the pavé seats cut almost through a 1.7 mm band
(min 0.02 mm). Both are engineering findings, not measurement noise — the pavé
case is corrected and revalidated in benchmark F2.

## Category benchmarks
hoop, bangle, cable chain (12 links), pendant with bail, signet — each built by a
real constructor, measured for mass/volume/watertightness. Known caveats are
recorded per row (pendant and signet are solid approximations, not shelled).

## Special benchmarks
| Benchmark | Pass criterion |
|---|---|
| ring size standard conformance | every reference row within tolerance of the published table |
| gemstone carat solver | solving for a carat returns a width whose stone weighs that carat |
| Q. size family | 8 sizes, inner Ø within 0.02 mm, stone width/prongs/facets invariant |
| R. reconstruction | known-truth renders: inner Ø exact, outer Ø within 5 % |
| F2. seat-interference repair | the bad design FAILs, the corrected design PASSes |
| export reliability | all five formats re-read and verified |

## Metrics that are deliberately not reported
- **FEA stress**: no solver; screening formulas are labelled APPROXIMATE.
- **Cast simulation**: not implemented; Chvorinov modulus only.
- **Visual fidelity score**: subjective, no ground truth, so not scored.
- **"Realism %" of a render**: meaningless without a physical reference.

## Reading the numbers honestly
1. Mass = generated volume × published density. A cast part differs by shrinkage
   and finishing (typically 2–5 %).
2. Wall thickness is a ray-cast distribution; p05 is the working statistic. A ray
   entering a thin face crosses the thin dimension, one entering a wide side face
   crosses the wide dimension, so the distribution is bimodal by construction.
3. Build times are single-run on 2 shared vCPUs; treat them as order-of-magnitude.
4. A PASS means "the implemented checks found no blocking problem", never
   "certified manufacturable".
