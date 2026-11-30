# ADR-002: Non-Uniform Parametric Ring Resizing & Sourced Material Library

- **Status:** Accepted & Implemented
- **Date:** 2026-11-30
- **Author:** `agent-01`

## Context
Uniformly scaling a ring mesh to change ring size violates fundamental jewelry engineering: scaling a US 7 solitaire (17.32 mm ID, 6.5 mm diamond) up to US 10 (19.76 mm ID) via uniform `1.14×` scaling inflates the diamond to `7.42 mm` (`~1.51 ct` instead of `1.0 ct`!), thickens prongs artificially, distorts pavé stone spacing, and ruins casting weight/costing.

## Decision
1. **Strict Non-Uniform Parametric Regeneration (`jewelforge.sizing`)**:
   - All ring size conversions follow **ISO 8653:2016** (`EU = circumference_mm = π × inner_diameter_mm`), with explicit US, UK, EU/ISO, custom diameter, and custom circumference mappings.
   - Resizing updates ONLY `inner_diameter_mm`, `size_standard`, and `size_value`, then **regenerates the ring assembly parametrically from scratch**.
   - Center & side gemstone dimensions, facet geometry, prong diameters/counts, bezel wall thicknesses, gallery height, and engraving depth are held invariant.
   - For eternity and pavé bands, discrete side-stone counts are recalculated along the new circumference to maintain stone-to-stone metal clearance, emitting an explicit engineering warning.
   - Extreme jumps (`|ΔID| > 3.5 mm`) trigger automatic structural shank thickness warnings.
2. **Sourced Material Library (`jewelforge.materials`)**:
   - Every metal alloy (14 entries) and gemstone (12 entries) stores density (`g/cm³`), melting/liquidus temperature (`°C`), elastic modulus (`GPa`), yield strength (`MPa`), refractive index (`IOR`), dispersion, Mohs hardness, PBR reflectance/roughness, **source citation**, and an explicit **verification status** (`SOURCED_LITERATURE_VALUE` or `APPROXIMATE_TYPICAL_VALUE`).

## Verification
Measured in Category Q benchmark (`agents/agent-01/benchmark-results.json`): across US sizes 5, 6, 7, 8, 9, and 10, max inner diameter mesh error = **`0.0000 mm`**, diamond carat variance = **`0.000000 ct`**, and `uniform_scaling_used = False`.
