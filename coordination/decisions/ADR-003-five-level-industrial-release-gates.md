# ADR-003: Strict 5-Level Industrial Release Gates (No Single "Print-Ready" Badge)

- **Status:** Accepted & Implemented
- **Date:** 2026-11-30
- **Author:** `agent-01`

## Context
Consumer 3D tools frequently show a misleading single green "Print Ready" badge after running a trivial bounding-box check. In industrial jewelry manufacturing, geometric validity does NOT guarantee castability, and passing software resin limits does NOT replace bench jeweler or casting-house sign-off (sprue placement, burnout scheduling, investment alloy shrinkage, stone setting tolerances).

## Decision
`jewelforge.manufacturing.assess_manufacturing()` enforces five strictly separated release gate levels:
1. `LEVEL_1_VISUAL_CONCEPT` — Visual/preview mesh only (geometry errors present).
2. `LEVEL_2_RECONSTRUCTED_DRAFT` — Photo-reconstructed or uncalibrated draft containing `INFERRED` / `UNKNOWN` hidden surfaces.
3. `LEVEL_3_GEOMETRICALLY_VALID` — Independent Trimesh QC confirms watertight, 2-manifold, zero open boundaries, positive volume, valid normals, but fails one or more process-specific rules (e.g., `complex_assembly` at `P5 wall = 0.48 mm` against Formlabs `0.50 mm` rule).
4. `LEVEL_4_PROCESS_ASSESSED` — Passes all software-verifiable geometry & process rules for a **named manufacturing profile** (e.g. Formlabs Castable Wax 40, EOS Precious M080 DMLS, i.materialise Lost-Wax, 5-Axis CNC, Bench Hybrid), with `overall_status = "REQUIRES_ENGINEERING_REVIEW"`.
5. `LEVEL_5_ENGINEERING_REVIEWED` — **NEVER granted automatically by software.** Reserved exclusively for explicit human engineering / bench jeweler sign-off.

## Verification
Verified in `tests/test_physics_and_manufacturing.py::test_manufacturing_profiles_never_auto_grant_level_5` across all 5 process profiles and in live API & UI release-gate telemetry panels.
