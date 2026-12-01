# Research 02 — Manufacturing limits, and why they are per-profile

**Status: sourced from vendor documentation; encoded as data, never as code
constants.**

## The rule this project follows

There is **no universal minimum wall thickness**. A 0.6 mm wall is routine in
18K gold lost-wax casting, marginal in castable resin, and impossible in
1 mm-diameter CNC tooling. So every limit lives in
`implementations/agent-01/jewelforge/data/manufacturing_profiles.json`, tied to a
named process + material + machine class, with its source, and marked
`vendor_documented` or `unverified`.

The gate code (`core/manufacturing/profiles.py`) only *compares* measured
geometry against those numbers. It never invents one.

## Formlabs castable resins (the main profile)

Source: *Introduction to Casting for 3D Printed Jewelry Patterns* (Formlabs
white paper / media.formlabs.com PDF) and the supporting Formlabs material pages.

| material | documented limit | value | note in the source |
|---|---|---|---|
| Castable Wax Resin (v1, 20% wax-filled) | minimum wire/filigree | 0.3 mm | "filigree wire down to 0.3 mm" |
| | minimum shell wall | 0.7 mm | "shell walls 0.7 mm" |
| | max solid thickness before hollowing | 3.0 mm | shell parts thicker than 3 mm, add drain holes |
| | very thick parts | >10 mm | print hollow |
| Castable Wax 40 | typical cross-section | up to 4 mm | not recommended for wire filigree or large thin shells |
| | minimum shell wall | 0.8 mm | |
| True Cast Resin | up to | 5 mm | orient rings vertically to minimise support touches; supports added in PreForm are **not** sprues (sprue design belongs in CAD) |

Encoded as profile IDs `formlabs_castable_wax_resin_v1`, `formlabs_castable_wax_40`,
`formlabs_true_cast_resin`.

### Why the shell-wall figure is also used as a *web* rule

A pierced shield leaves metal webs between openings. A web is a shell wall with a
different outline, so the same 0.7 mm shell-wall figure is the honest floor;
the implementation uses 1.0 mm by default as a safety margin and exposes it as
`min_web_mm` so a user can change it. Measured consequence (benchmark M): with
1.0 mm webs the shield's medial-axis thickness is ≈1.1–1.4 mm, comfortably above
the 0.7 mm castable figure.

## Other profiles in the data file

| id | process | limit source | verification |
|---|---|---|---|
| `lpbf_direct_metal_generic` | laser powder-bed fusion | generic machine-class figures (0.4 mm wall, 0.5 mm feature, 45° overhang) | **unverified** — must be replaced with the actual machine's data |
| `cnc_milling_generic` | 3-axis milling | 0.6 mm wall, 0.25 mm internal radius, 5 mm depth | **unverified** |
| `traditional_lost_wax_casting` | hand/wax casting | 1.0 mm wall, 0.6 mm feature | **unverified** |
| `wax_milling` | subtractive wax | 0.8 mm wall | **unverified** |
| `injection_moulding_rubber` | rubber-mould production | 0.7 mm wall | **unverified** |

The `verification` field is displayed in the UI and carried into every report, so
a user can never mistake a generic figure for a validated one.

## Honest gaps in this area

* **No shrinkage compensation.** Casting shrinkage (typically ~0.3–1.5 % linear,
  alloy- and investment-specific) is not modelled. A cast ring will be smaller
  than the model. `INCOMPLETE`.
* **No sprue/gating design.** The report says so; sprue design is a CAD task the
  system does not do.
* **No support generation** for printing. Print orientation is assessed for
  overhang only (see `core/physics/build_orientation.py`), which is advisory.
* **No certification.** The system cannot certify a part; every profile ends with
  a `human_approval` rule in status `requires_review`.
