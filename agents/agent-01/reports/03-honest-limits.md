# Honest limits — the part most CAD marketing omits

Written as a list of things a customer would assume the system does, and what is
actually true. If a claim is not in `reports/01-verification-matrix.md`, assume it
is not made.

## Geometry

| Assumption | Reality |
|---|---|
| "It makes any ring you describe" | It makes what the parametric builders express: bands, solitaires, bezels, pavé, pierced shields. A one-off free-form shape is out of reach - there is no direct modelling. |
| "The pattern comes from the photo" | No. The pattern is procedural; the photo supplies a measured silhouette and scale only (ADR-003). |
| "Solitaire heads are one solid" | **No.** DEF-001: the prong/basket junction is a near-tangency that fuses into 10-18 bodies, and the gates refuse it. |
| "Apertures are round" | Apertures are prisms extruded **radially**, so each hole is slightly elongated by the section thickness. That is the same thing a drill does, and it is stated in the part's notes. |
| "Holes are guaranteed open" | They are *verified* open, not assumed: 5 radial rays per aperture, and LEVEL_2 fails if any is blocked. |

## Physics

| Assumption | Reality |
|---|---|
| "The carat weight is right" | The brilliant model gives 0.2052 ct for a 6.5 mm stone against a 0.2577 ct trade rule - **~20 % low**, because the modelled crown/pavilion proportions are inside the published ranges rather than a specific trade cut (benchmark C). |
| "Gold density is exact" | Alloy densities are nominal handbook values. Real 22K cast metal varies with the alloy batch. |
| "It accounts for casting" | **No shrinkage compensation.** A cast piece will be smaller than the model. |
| "It does structural analysis" | It computes section properties and a simple bending estimate for the band, plus a thermal sizing delta. That is not FEA and is not claimed to be. |

## Manufacturing

| Assumption | Reality |
|---|---|
| "The limits are right for my process" | Only the Formlabs castable-resin figures are vendor-documented. The LPBF, CNC, hand-casting, wax-milling and rubber-mould profiles are generic and are flagged `configurable_unverified` in every report and in the UI. |
| "It designs the sprue" | No. Sprue/gating is not modelled, and no supports are generated. |
| "It certifies the part" | No. L5 `human_approval` is permanently `requires_review`. The system can refuse a design; it cannot approve one. |

## Export

| Assumption | Reality |
|---|---|
| "The STEP is production data" | It is a verified round-trip of a valid B-rep. If the solid is invalid, no STEP is offered at all. |
| "The GLB is a render" | It is the actual tessellated geometry with PBR material factors - correct shape, approximate appearance. |
| "Byte-identical re-runs" | Verified for STL (benchmark Q). STEP contains timestamps in its header, so STEP files are *geometrically* identical, not byte-identical. |

## Reconstruction

| Assumption | Reality |
|---|---|
| "Upload a photo, get the ring" | On the reference photo the category classifier answers `necklace_or_chain` at 35 % confidence - wrong. The pipeline is a measurement front-end, and the wrong answer is preserved in `evidence/` rather than tuned away and hidden. |

## Verification

| Assumption | Reality |
|---|---|
| "You looked at it in a browser" | The browser assets were checked over HTTP and the JS with `node --check`; a real screenshot could not be taken because the headless browser download fails in this environment. |
| "The benchmarks prove accuracy" | They prove internal consistency and agreement with published laws (ring sizes, inertia, known slabs). They do not prove that the design matches a hand-made Mughal ring in the photograph, because that would require a 3D scan of the original as ground truth, which does not exist here. |
