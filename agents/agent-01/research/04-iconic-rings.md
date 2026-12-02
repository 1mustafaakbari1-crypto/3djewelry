# Research 04 — Three iconic pre-2020 rings, and what is actually being modelled

## Why these three

The brief was "best rings before 2020". "Best" is not measurable, so the selection
criterion is **designs whose identity is geometry** — a piece that is recognised
from its shape alone, with no stone and no ornament doing the work. That makes the
reconstruction testable: if the geometry is right, the ring is recognisable; if
it is wrong, nothing else can rescue it.

| ring | year | why it is here | could this system express it before? |
|---|---|---|---|
| Cartier Trinity | 1924 | three interlaced bands, three golds. The design *is* the topology | no — needs mutually orthogonal linked tori |
| Tiffany Forever band | 1990s | one section, executed perfectly. The hardest kind of simple | no — needs an exact-width superelliptical crown |
| Bvlgari B.zero1 | 1999 | two proud rims, recessed core, helical barrel; mixed materials | no — needs a genuine helix and two materials |

All three are pre-2020 by construction (1924, 1990s, 1999).

## What the reference photographs show, and what was taken from them

### Trinity (Cartier, 1924)
The photo shows three bands, three colours, interlaced at roughly 120°.
**Taken:** three bands of roughly equal major radius; wire diameter ≈ 2.9 mm;
overall diameter ≈ 20 mm across one band; the three-colour scheme
(yellow / rose / white).
**Not taken:** the engraved "Cartier" script inside one band. That is a trademark
and a hallmark, not form, so it is deliberately absent.

### Forever band (Tiffany & Co., 1990s)
The photo is a grey-background product shot of a 6 mm platinum band. Measured from
the image, the crown's height is roughly a third of the band's width.
**Taken:** 6.0 mm width; flat inner bore; wall ≈ 1.75 mm; unbroken crown with no
decorative line.
**Judgement call that mattered:** calling a 6 mm band "half-round" implies a
semicircular section, which would need a **3 mm** wall. The photo clearly does not
show that. The section is therefore modelled as a superellipse and the report says
"crown 2.80 mm on a 3.00 mm half-width — flatter than a semicircle" rather than
repeating the marketing description.

### B.zero1 (Bvlgari, 1999)
The photo shows rose-gold rims standing proud of a black core, with the wordmark
running around the rim edge, and a barrel with a spiral twist.
**Taken:** two rims proud of a recessed core; a helical tube across the gap;
rose gold + black ceramic.
**Not taken:** the BVLGARI lettering itself. The inscription is represented as
**raised blocks** — the correct *relief* with the wrong glyphs — and the report
prints the actual status ("built: 24 raised blocks") instead of claiming an
engraving. Reproducing a live trademark adds nothing to a form study.

## What the measurements are, and are not

Every number in `gallery/measurements.json` was computed from the solid:

```
volume      B-rep integral over the actual solid (OCCT GProp)
mass        volume x published alloy density from core/materials/library.py
solids      TopExp_Explorer count of TopoDS_SOLID
closed      BRep_Tool.IsClosed
exports     each file written, then RE-READ and compared
```

They are **not** manufacturer dimensions. A real Trinity is hand-finished and its
bands vary; a real B.zero1's rims are tighter than a reconstruction can know. The
gallery therefore states, on every card, that these are studies of form.

## A decision that the tests forced

The Trinity is three **separate** solids. Nothing touches: the bands interlace
through each other's holes. Two consequences:

1. `solid_count == 3` is *correct* for this design, and the assembly says so in
   its metadata so it is never mistaken for the DEF-001 failure mode (parts that
   should touch but do not).
2. The STEP exporter's acceptance rule was `solids == 1`. That rule rejected a
   valid three-band STEP as unverified. It now compares the solid count **written**
   with the solid count **read back**, plus validity and volume within 1e-3 — which
   is what "verified" should have meant all along. All 12 files (3 rings x 4
   formats) now verify.

## Known limitations of these reconstructions

* **No hallmark or inscription.** Deliberate (see above).
* **Surface finish is not modelled.** Polish, brushing, rhodium plating and the
  microscopic edge radius a real piece has are absent; the viewer's material is an
  appearance approximation.
* **Tolerances are nominal.** A real casting needs shrinkage compensation, which
  this system does not do (see `reports/03-honest-limits.md`).
* **The B.zero1 spiral is one turn of constant pitch.** The real barrel's spiral
  is a design detail that a single photo cannot pin down; one turn is the honest
  reading of what is visible.
* **Densities for ceramic are out of library.** The material library covers metals
  and gemstones; zirconia at 6.05 g/cm3 is quoted directly and flagged
  `material_in_library: false` in the output rather than silently added.
