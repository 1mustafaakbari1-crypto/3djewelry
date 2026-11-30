# Changelog — JEWELFORGE INDUSTRIAL

## [1.0.0-agent01] — 2026-11-30 (Round 1 Independent Baseline)
### Added
- Complete independent end-to-end implementation in `implementations/agent-01/`:
  - Verified material & gemstone engineering database (`jewelforge/materials.py`): 18 precious metal finishes/alloys + 12 gemstones + 12 faceted cuts with cited densities, mechanical constants, and optical Fresnel/TIR properties.
  - ISO 8653:2016 / US / UK (BS 6820) / mm parametric ring sizing engine (`jewelforge/sizing.py`) supporting non-uniform shank rebuilding and size-family generation with verified zero-drift gemstone invariance.
  - Manifold3D-backed parametric jewelry CAD kernel (`jewelforge/cad/`) covering 16 distinct jewelry types across Rings, Necklaces/Pendants, Chains, Bracelets, Earrings, and Complex Multi-Component Assemblies.
  - Automated geometry QC, inward-normal ray-cast wall thickness measurement, safe defect repair with Hausdorff preservation logging, and Level 1–5 Industrial Release Gates (`jewelforge/validation.py`).
  - Engineering & physics suite (`jewelforge/physics.py`): exact volume/mass/carats, analytical curved-beam ring & cantilever prong stress approximations, Chvorinov casting modulus & shrinkage compensation, Fresnel/TIR optics, and CalculiX `.inp` FEA deck adapter.
  - Five manufacturing process profiles (`jewelforge/manufacturing.py`): Formlabs Castable Wax 40 Resin, DMLS Precious Metals, 5-Axis CNC, Traditional Lost-Wax Casting, and 4-Axis Rotary Wax Milling.
  - Confidence-aware single-view & multi-view photographic reconstruction (`jewelforge/reconstruction.py`) with explicit `OBSERVED` / `MEASURED` / `USER_SUPPLIED` / `INFERRED` / `UNKNOWN` provenance.
  - Multi-format verified exporter (`jewelforge/exporters.py`): GLB, OBJ+MTL, binary STL, 3MF (mm), ISO-10303-21 STEP AP214 Faceted B-Rep, Parametric JSON, and Deliverable ZIP with independent reload verification & SHA-256 hashes.
  - Interactive Three.js r187 PBR web studio & full project-versioned FastAPI workstation (`jewelforge/api.py`, `jewelforge/projects.py`, `web/`).
  - Full 36-test pytest verification suite and 18-category (A–R) shared benchmark runner with measured evidence renders.

### Fixed (Real Geometry Defects Caught During Verification)
- Fixed `trimesh(..., process=True)` corrupting `manifold3d` boolean seam topology on cathedral shanks (`euler=78` → `euler=-2`, 100% watertight).
- Fixed fancy-cut (`oval`, `emerald_cut`) stone-seat boolean notching severing circularly placed prong tips into floating fragments; upgraded basket generator to conform radially to exact fancy-cut XZ contours and enforce single-body prong integrity.
- Fixed micro-pavé beads detaching above domed comfort-fit shanks by replacing surface spheres with shank-rooted micro-prong posts (`29 bodies` → `1 watertight body`).
- Fixed pear-cut gemstone pendant gallery alignment (`scale_f` + stone transform ordering) eliminating disconnected gallery ring.
