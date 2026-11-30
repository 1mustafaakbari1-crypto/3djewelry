# Changelog

## [Round 1 - independent baseline] 2026-11-30 - agent-07

### Added
- Exact B-rep ring kernel on OCCT 8.0.1 (revolve, pipe-shell sweep, boolean, fillet,
  STEP read/write) with a verified analytic self-test (relative volume error ~1e-16).
- Headless OCCT bootstrap: inert `libGL.so.1` stub generated from the symbol table
  of the OCCT toolkits, so solid modelling works without X11/Mesa.
- Parametric ring engine: 7 band profiles (flat, domed, comfort fit, knife edge,
  D-shape, wide flat, cathedral), 6 head styles (prong solitaire, bezel, halo,
  pavé, eternity, three-stone), milgrain beads, groove engraving.
- Gemstone facet generator for 12 cuts with real planar facets; carat is computed
  from the generated volume and published density (6.5 mm round brilliant = 0.987 ct).
- Ring sizing engine (ISO 8653, US, UK, EU, mm diameter, mm circumference) checked
  against a published conversion table (max error 0.05 mm).
- QC suite: watertightness, manifoldness, degenerate/duplicate faces, normals,
  component count, self-intersection, model scale, ray-cast wall thickness,
  gem-metal interference, single-solid fusion, B-rep validity.
- Repair session with per-repair audit records and post-repair revalidation.
- Manufacturing assessment for four profiles with sourced limits and an explicit
  REQUIRES_ENGINEERING_REVIEW outcome for unverified limits.
- Engineering module: mass properties, thin-ring and cantilever screening, stone
  retention coverage, thermal expansion, casting modulus (Chvorinov), FEA adapter
  reporting NOT_IMPLEMENTED.
- Export system with independent readers: binary STL, OBJ+MTL, GLB (PBR +
  transmission), 3MF, STEP - every export is re-read and compared.
- Software rasteriser producing inspection renders from the exported geometry.
- Photograph reconstruction: gradient-aware segmentation, silhouette metrics,
  hole/stone detection, scale calibration from a supplied ring size.
- FastAPI service + single-page three.js application (viewer, components, QC,
  manufacturing, engineering, exports, history).
- Benchmark protocol covering categories A-R with measured results.

### Fixed (found by running the checks, recorded in knowledge/failed-experiments)
- OCCT revolve about an axis not normal to the profile plane produced a
  zero-volume but "valid" solid.
- Gemstone mesh was open (crown and pavilion were separate shells).
- Azimuth-ordered ring stitching broke on pear/marquise/heart outlines.
- Seat cuts were computed and then discarded by a second fuse.
- `model_scale` QC limit rejected legitimate 1 mm pavé stones.

### Verified in this session
- 76 automated tests pass (`./bin/jewelforge test`), including six that inject
  defects and require the validators to fail.
- Live server exercised over HTTP: project creation, model build (3.3918 g),
  export manifest with per-file verification, GLB served to the viewer
  (8 nodes, gold + diamond materials, transmission extension).
- Benchmark suite: 8 ring designs, 5 categories, 6 special checks, 120 s total.
- Corrected a stale documentation claim during the audit: prong azimuth is
  0/90/180/270 (measured), not the 45/135/225/315 an earlier draft stated; the
  property is now pinned by `tests/test_ring_details.py`.

### Not done
Filigree, studs, drop earrings, link bracelets, brooches, lockets, cufflinks,
engraving patterns, multi-metal assemblies, FEA, casting simulation, neural
reconstruction, photogrammetry, browser screenshots in CI.
