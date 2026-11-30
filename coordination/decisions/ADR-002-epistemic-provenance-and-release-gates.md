# ADR-002: Epistemic Provenance Tracking & Five-Level Industrial Release Gates

- **Status**: Accepted (`2026-11-30`, `agent-01`)

## Context
Single-view or uncalibrated jewelry photographs cannot uniquely determine occluded underside galleries, internal stone-seat depths, alloy chemical compositions, or exact millimeter scales. Similarly, a watertight mesh (`Level 3`) is not automatically printable or castable (`Level 4`), nor signed off for production (`Level 5`).

## Decision
1. **Mandatory Per-Parameter & Per-Component Provenance Enum**:
   - `OBSERVED`: Extracted directly from visible pixels/contours in uploaded image(s).
   - `MEASURED`: Derived from calibrated physical scale or exact solid CAD inspection.
   - `USER-SUPPLIED`: Explicitly provided/confirmed by the user.
   - `INFERRED`: Completed by symmetry or jewelry parametric priors (e.g., hidden back shank arc or under-gallery height in single-photo mode).
   - `UNKNOWN`: Cannot be determined from input (e.g., exact gold alloy palladium vs. nickel content from a photograph).
2. **Strict Five-Gate Release Model**:
   - `LEVEL 1 — VISUAL RECONSTRUCTION`: Valid 3D geometry exists and renders in viewer/inspection pipeline.
   - `LEVEL 2 — EDITABLE DIGITAL MODEL`: Hierarchical components and parametric controls regenerate cleanly.
   - `LEVEL 3 — GEOMETRICALLY VALID MODEL`: Passes all mandatory structural checks (watertight, 2-manifold, outward normals, zero self-intersection/unintended collision, valid reloaded exports).
   - `LEVEL 4 — PROCESS-ASSESSED MODEL`: Passes all mandatory checks of an explicit, machine/material-sourced manufacturing profile (e.g., Formlabs Castable Wax 40 SLA, EOS M100 DMLS, 5-axis Micro-CNC, Platinum/Gold Lost-Wax Foundry).
   - `LEVEL 5 — ENGINEERING-REVIEWED MODEL`: Requires explicit recorded sign-off (`reviewer_name`, `qualification`, `timestamp`, `notes`) after inspecting assumptions and tolerances; software alone never auto-grants Level 5 (`REQUIRES ENGINEERING REVIEW`).
