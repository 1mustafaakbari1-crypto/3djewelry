# Log 02 — Six measured attempts to fix the prong/basket junction

Recorded so the next person does not repeat them. Every row is a real run.

| # | change | result | verdict |
|---|---|---|---|
| 1 | Move the claw ball so it overlaps the column instead of sitting tangent on its top rim | prong still 2 bodies in the mesh, 1 in B-rep | the mesh split was a tessellation seam; **not** the defect |
| 2 | End the prong root *inside* the collar (`z_bottom + 0.08`) instead of 0.12 mm below it | prong prong-∩-basket went from 0.08 mm³ to 0; the prong still floated | root height is not the issue |
| 3 | Move the legs off the prong azimuths (between prongs) | head stopped being invalid *by itself*, but the head+prongs fuse was still invalid | correct in principle, insufficient |
| 4 | Sweep the prong seat radius (0.30, 0.55, 0.80 × prong radius) | all four remained separate bodies at every radius | the prong never enters the collar's material |
| 5 | `K.fuse_all` (one boolean over the head + all prongs) instead of N sequential fuses | 5 bodies, valid; sequential gave 4 bodies, valid | fewer bodies but **not one** |
| 6 | `K.heal` (ShapeFix) on the fused result | no return within 10 min, uninterruptible | rejected, see DEF-002 |

## The one fact that explains all of them

```
head_frame(spec) maps local (x, y, z) -> world (x, y_girdle + z, -y)
```

so **local y is the band's width axis**, not "down towards the band". The legs
were built in the local x-y plane, which is a vertical plane *across* the band,
with a radial in-plane extent of ±5.6 mm on a 17 mm ring. They were never going
to reach the shank.

The correct statement of the geometry is:

* anything that wraps around the stone axis must be built in local x-z, or with
  `K.revolve` (whose axis is local z);
* the shank's outer surface is at local `z = -(head_height + thickness)`;
* a prong root must terminate inside the collar's z-range and inside its radial
  wall, never below it and never tangent to its face.

## Why the attempt was stopped rather than continued

The round's deliverable is a pierced Mughal-style ring, and that design is one
valid body with 35/35 open apertures. Continuing to rebuild the solitaire head
would have consumed the remaining budget on a design that is not the target. The
defect is therefore reported in `logs/01-known-defects.md` as DEF-001 with a
reproduction and a concrete next step. Reverting the half-finished rewrite kept
the repository at the last green state, which was verified afterwards.
