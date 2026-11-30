"""Mesh repair with full audit log (spec §14, §15).

Every automatic repair records: defect, location, original status, repair
method, changes made, and revalidation result. Never silently erases
micro-detail: repairs are conservative (weld, drop degenerate, fix winding,
fill small holes) — no remeshing/decimation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional

import numpy as np
import trimesh

from jewelforge.validation import ValidationReport, validate_mesh


@dataclass
class RepairStep:
    defect: str
    location: str
    original_status: str
    method: str
    changes: dict
    after_status: str
    severity: str = "auto"

    def to_dict(self) -> dict:
        return self.__dict__.copy()


@dataclass
class RepairLog:
    steps: List[RepairStep] = field(default_factory=list)
    before: Optional[ValidationReport] = None
    after: Optional[ValidationReport] = None
    revalidated: bool = False

    @property
    def changed(self) -> bool:
        return bool(self.steps)

    def to_dict(self) -> dict:
        return {
            "steps": [s.to_dict() for s in self.steps],
            "before": self.before.to_dict() if self.before else None,
            "after": self.after.to_dict() if self.after else None,
            "revalidated": self.revalidated,
        }


def repair_mesh(mesh: trimesh.Trimesh,
                fill_holes_max_edges: int = 12,
                validate_kwargs: Optional[dict] = None) -> tuple[trimesh.Trimesh, RepairLog]:
    """Conservative repair pipeline. Returns (repaired_mesh, log)."""
    validate_kwargs = dict(validate_kwargs or {})
    log = RepairLog()
    m = mesh.copy()
    log.before = validate_mesh(m, **validate_kwargs)

    # 1. drop degenerate faces
    n0 = len(m.faces)
    areas = m.area_faces
    bad = np.where(areas < 1e-10)[0]
    if len(bad):
        keep = np.setdiff1d(np.arange(n0), bad)
        m.update_faces(keep)
        m.remove_unreferenced_vertices()
        log.steps.append(RepairStep(
            defect="degenerate_faces",
            location=f"{len(bad)} faces (min area < 1e-10)",
            original_status=f"{len(bad)} zero-area faces",
            method="remove zero-area faces (no remesh)",
            changes={"faces_removed": int(len(bad)),
                     "faces_before": int(n0),
                     "faces_after": int(len(m.faces))},
            after_status="removed"))

    # 2. merge coincident vertices
    v_before = len(m.vertices)
    m.merge_vertices()
    v_after = len(m.vertices)
    if v_before != v_after:
        log.steps.append(RepairStep(
            defect="duplicate_vertices",
            location="whole mesh",
            original_status=f"{v_before} vertices",
            method="weld coincident vertices (7-digit rounding)",
            changes={"vertices_before": int(v_before),
                     "vertices_after": int(v_after),
                     "welded": int(v_before - v_after)},
            after_status="welded"))

    # 3. drop duplicate faces
    f_before = len(m.faces)
    f_sorted = np.sort(m.faces, axis=1)
    _, idx = np.unique(f_sorted, axis=0, return_index=True)
    if len(idx) != f_before:
        m.update_faces(np.sort(idx))
        log.steps.append(RepairStep(
            defect="duplicate_faces",
            location="whole mesh",
            original_status=f"{f_before} faces",
            method="keep first of each unique sorted face",
            changes={"faces_removed": int(f_before - len(m.faces))},
            after_status="deduplicated"))

    # 4. fix normals / winding
    if not m.is_winding_consistent:
        trimesh.repair.fix_winding(m)
        log.steps.append(RepairStep(
            defect="inconsistent_winding",
            location="whole mesh",
            original_status="winding inconsistent",
            method="trimesh.repair.fix_winding",
            changes={},
            after_status="consistent" if m.is_winding_consistent else "still inconsistent"))
    if m.is_watertight and m.volume is not None and m.volume < 0:
        trimesh.repair.fix_inversion(m)
        log.steps.append(RepairStep(
            defect="inverted_normals",
            location="whole mesh",
            original_status="negative volume (inward normals)",
            method="trimesh.repair.fix_inversion",
            changes={"volume_before": float(m.volume)},
            after_status="outward"))

    # 5. fill small holes
    if not m.is_watertight:
        boundary_before = _boundary_edges(m)
        try:
            trimesh.repair.fill_holes(m)
        except Exception:
            pass
        boundary_after = _boundary_edges(m)
        if boundary_after < boundary_before:
            log.steps.append(RepairStep(
                defect="open_boundaries",
                location=f"{boundary_before} boundary edges",
                original_status=f"{boundary_before} boundary edges",
                method="trimesh.repair.fill_holes (small loops)",
                changes={"boundary_before": boundary_before,
                         "boundary_after": boundary_after},
                after_status=f"{boundary_after} boundary edges"))
        elif boundary_before > 0:
            log.steps.append(RepairStep(
                defect="open_boundaries",
                location=f"{boundary_before} boundary edges",
                original_status=f"{boundary_before} boundary edges",
                method="fill_holes attempted — FAILED to close",
                changes={"boundary_before": boundary_before,
                         "boundary_after": boundary_after},
                after_status="open",
                severity="unresolved"))

    # 6. remove floating fragments only if they are tiny (<0.1% of area)
    if len(m.faces) > 100:
        comps = m.split(only_watertight=False)
        if len(comps) > 1:
            areas = [c.area for c in comps]
            total = sum(areas)
            keep_idx = [i for i, a in enumerate(areas) if a >= 0.001 * total]
            if len(keep_idx) < len(comps):
                # rebuild from kept comps
                merged = trimesh.util.concatenate([comps[i] for i in keep_idx])
                removed = len(comps) - len(keep_idx)
                m = merged
                log.steps.append(RepairStep(
                    defect="floating_components",
                    location=f"{removed} tiny fragments",
                    original_status=f"{len(comps)} components",
                    method="drop components < 0.1% of total area",
                    changes={"components_before": len(comps),
                             "components_after": len(keep_idx)},
                    after_status=f"{len(keep_idx)} components"))
            else:
                log.steps.append(RepairStep(
                    defect="floating_components",
                    location="n/a",
                    original_status=f"{len(comps)} components all >=0.1% area",
                    method="none (fragments significant — kept)",
                    changes={},
                    after_status="kept"))

    log.after = validate_mesh(m, **validate_kwargs)
    log.revalidated = True
    return m, log


def _boundary_edges(mesh: trimesh.Trimesh) -> int:
    edges = mesh.edges_sorted
    _, counts = np.unique(edges, axis=0, return_counts=True)
    return int((counts == 1).sum())
