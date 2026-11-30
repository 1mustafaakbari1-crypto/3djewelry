# JEWELFORGE INDUSTRIAL — AGENTS & REPOSITORY PROTOCOL

## Competition Structure
- **Project**: JEWELFORGE INDUSTRIAL — Jewelry AI Reconstruction, CAD, Rendering, Physics & Manufacturing Platform.
- **Mode**: Round 1 Independent End-to-End Implementation, followed by Round 2 Cross-Review and Unified Integration.
- **Permanent Memory**: This GitHub repository stores all research, architecture decisions, benchmarks, test logs, failure reports, repair logs, and complete source code.

## Active Agent Registry
| AGENT_ID | Branch | Status | Implementation Path | Evidence Path |
|---|---|---|---|---|
| `agent-01` | `arena/1132c6e5-3djewelry` | Active (Round 1) | `/implementations/agent-01/` | `/agents/agent-01/` |

## Mandatory Engineering Standards
1. **No Fake Results**: Never report simulated outputs, placeholder UI buttons, invented measurements, or unverified printability claims as real functionality.
2. **Explicit Status Labels**:
   - Incomplete features → `INCOMPLETE`
   - Analytical/simplified physical models → `APPROXIMATE`
   - Manufacturing release checks → `REQUIRES ENGINEERING REVIEW`
3. **5-Level Release Gates**:
   - `LEVEL 1` — Visual Reconstruction
   - `LEVEL 2` — Editable Digital Model
   - `LEVEL 3` — Geometrically Valid Model
   - `LEVEL 4` — Process-Assessed Model
   - `LEVEL 5` — Engineering-Reviewed Model (explicit human sign-off required)
4. **Workspace Budget**: Keep active workspace strictly below 128 MB (target < 80 MB). Do not commit `node_modules`, `.venv`, or oversized binary caches.
5. **Before Major Work**: Read `AGENTS.md`, `/coordination/decisions/`, `/knowledge/`, and existing agent reports to avoid duplicating solved work.
6. **After Major Work**: Update `/agents/<id>/ACTIVITY_LOG.md`, `/knowledge/`, benchmark results, commit, and push to your branch.
