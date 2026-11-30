# Manufacturing limits: sources and verification state

Every limit in `implementations/agent-07/jewelforge/manufacturing/profiles.json`
carries `source`, `source_url`, `source_date`, `verification` and `confidence`.
A limit that could not be traced to a published document is `UNVERIFIED` and
forces the assessment to `REQUIRES_ENGINEERING_REVIEW`.

## Castable resin → lost-wax (vendor guidance)
- Minimum self-supporting feature ≈ 0.30 mm; thin wire below that breaks during
  investment or burnout.
- Minimum shell/wall 0.7–1.0 mm for a ring that is worn (0.3 mm is a print
  limit, not a wear limit).
- Solid walls above ~3 mm should be shelled to avoid shrink porosity and resin
  waste; drain holes required.
- Some castable resins are explicitly not recommended for fine wire/filigree
  (Formlabs states this for Castable Wax 40) — an example of vendor guidance that
  contradicts a generic "castable = fine detail" assumption.
Source: Formlabs, *Introduction to Casting for 3D Printed Jewelry Patterns*
(white paper, 2021) and Castable Wax 40 material page. State: vendor guidance,
not re-tested by us.

## DMLS / L-PBF metal printing
- Cosmetic feature 0.6–0.75 mm, structural 1.2–1.5 mm, walls 0.4–0.5 mm.
- Minimum hole/channel ~0.8–1.0 mm for powder removal; closed internal voids trap
  powder and are a safety and quality defect.
- Overhangs beyond ~35–45° from vertical need support; layer 20–60 µm (jewellery
  is usually 20–30 µm).
- Tolerance ±0.05–0.10 mm on small parts, worse on thin walls.
Source: aggregated public DFM pages (Xometry DMLS capability, additive
manufacturing service DFM sheets). Spread between vendors is wide.
State: **UNVERIFIED for any specific machine** — the profile says so.

## CNC
- Internal corner radius ≥ tool radius; a 1.0 mm tool is the practical floor for
  jewellery-scale pockets.
- Machining allowance 0.15–0.3 mm for a finishing pass.
- Undercuts need 5-axis access.
Source: general machining practice. State: **UNVERIFIED**, configurable per shop.

## Traditional casting
- Minimum wall ~0.5 mm in the as-cast state; thickness variation ratio should stay
  below ~3:1 to avoid hot spots.
- Sprue/feed modulus must exceed the part modulus in the feeding section
  (Chvorinov: solidification time ∝ (V/A)²).
- Shrinkage 1.5–2.5 % linear depending on alloy and flask temperature.
State: screening only; **no casting simulation** is implemented.

## How a verdict is produced
`assess()` intersects the geometry facts (min wall, feature size, channel count,
part modulus) with the selected profile's limits and emits per-rule
`PASS / FAIL / UNVERIFIED / NA` plus the highest release level the part can
reach. Level 5 is never emitted automatically.
