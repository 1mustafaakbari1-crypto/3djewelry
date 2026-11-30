# Material dataset (agent-07)

File: `implementations/agent-07/jewelforge/materials/library.json`
17 metals/alloys · 13 gemstones · 5 surface finishes. Each record carries
`source`, `confidence`, and where relevant a value range instead of a single number.

Rules used when building it:
1. **No invented values.** Each density is a handbook/vendor figure; the source
   string is in the record. Where sources disagree (alloy densities vary by
   composition), a range is stored and the midpoint used with `confidence: medium`.
2. **Metal and alloy are separate.** A "18k yellow gold" is an alloy with its own
   density (15.5–15.6 g/cm³) and its own colour; the pure-metal entry (19.32 g/cm³)
   is not used for jewellery mass.
3. **Gemstone optics.** Refractive index, dispersion and density per stone, with
   diamond at n = 2.417, dispersion 0.044, density 3.52 g/cm³.
4. **Finishes** (polished, satin, hammered, sandblasted, rhodium-plated) are
   surface descriptors with roughness ranges and PBR factors — no invented
   "certified" reflectivity.
5. **Mass is geometry × density.** The engine never uses a carat table as the
   source of truth: 1 ct of round brilliant diamond is 57.1 mm³ at 3.52 g/cm³,
   and our generated 6.5 mm stone measures 56.2 mm³ → 0.987 ct. The 1.3 %
   difference from the "6.5 mm ≈ 1 ct" rule of thumb is reported.

PBR output covers albedo, metalness, roughness, IOR, transmission, dispersion and
an environment-driven clearcoat. Physical optics (total internal reflection,
caustics) are **NOT_IMPLEMENTED** and flagged in the material record.
