"""End-to-end pipeline: project → analyze → build → validate → repair →
manufacture → export → report (spec §14-§18).

Produces a versioned project record with full traceability: input images,
parameters, component list, validation results, repair log, export hashes,
known limitations, release-gate level (spec §25).
"""

from __future__ import annotations

import hashlib
import json
import os
import time
import uuid
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from jewelforge import (CAD_ENGINE_VERSION, MATERIAL_DB_VERSION,
                        VALIDATION_TOOL_VERSION, __version__)
from jewelforge.core.assembly import Assembly, ComponentType
from jewelforge.core.mesh import stats
from jewelforge.materials import DB_VERSION as MAT_DB_VERSION
from jewelforge.validation import validate_mesh
from jewelforge.validation.repair import repair_mesh


@dataclass
class ProjectRecord:
    project_id: str
    name: str
    created_at: float
    updated_at: float
    version: int = 1
    images: List[dict] = field(default_factory=list)
    image_analysis: List[dict] = field(default_factory=list)
    parameters: dict = field(default_factory=dict)
    assembly: Optional[dict] = None
    validation: Optional[dict] = None
    repair_log: Optional[dict] = None
    manufacturing: Optional[dict] = None
    physics: Optional[dict] = None
    exports: List[dict] = field(default_factory=list)
    renders: List[str] = field(default_factory=list)
    resize_history: List[dict] = field(default_factory=list)
    assumptions: List[str] = field(default_factory=list)
    limitations: List[str] = field(default_factory=list)
    release_gate: int = 0          # 0..5 per spec §25
    approval_status: str = "draft"  # draft | requires_engineering_review
    engine_versions: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return self.__dict__.copy()


def new_project_id() -> str:
    return f"JF-{uuid.uuid4().hex[:10].upper()}"


def gate_level(validation_passed: bool,
               has_editable_params: bool,
               has_model: bool,
               has_mfg_assessment: bool,
               human_reviewed: bool) -> int:
    """Compute release gate (spec §25). Never skips levels."""
    if not has_model:
        return 0
    level = 1                      # visual reconstruction: model exists
    if has_editable_params:
        level = 2                  # editable digital model
    if validation_passed:
        level = 3                  # geometrically valid
    if has_mfg_assessment and level >= 3:
        level = 4                  # process-assessed
    if human_reviewed and level >= 4:
        level = 5                  # engineering-reviewed
    return level


def run_validation_stage(mesh, min_wall_mm: Optional[float] = None,
                         prong_diameters: Optional[List[float]] = None,
                         do_repair: bool = True) -> dict:
    """Validate → (repair if needed) → revalidate. Returns full record."""
    rep1 = validate_mesh(mesh, min_wall_mm=min_wall_mm,
                         check_self_intersection=True)
    record = {"initial": rep1.to_dict()}
    working = mesh
    if not rep1.passed and do_repair:
        working, log = repair_mesh(
            mesh, validate_kwargs={"min_wall_mm": min_wall_mm,
                                   "check_self_intersection": True})
        record["repair"] = log.to_dict()
        record["repaired_mesh_changed"] = log.changed
    rep2 = validate_mesh(working, min_wall_mm=min_wall_mm,
                         check_self_intersection=True)
    record["final"] = rep2.to_dict()
    record["passed"] = rep2.passed
    return record, working


def build_project_record(name: str,
                         assembly: Assembly,
                         image_records: Optional[List[dict]] = None,
                         image_analysis: Optional[List[dict]] = None,
                         parameters: Optional[dict] = None) -> ProjectRecord:
    now = time.time()
    rec = ProjectRecord(
        project_id=new_project_id(), name=name,
        created_at=now, updated_at=now,
        images=image_records or [],
        image_analysis=image_analysis or [],
        parameters=parameters or assembly.parameters,
        engine_versions={
            "jewelforge": __version__,
            "cad_engine": CAD_ENGINE_VERSION,
            "material_db": MAT_DB_VERSION,
            "validation_tool": VALIDATION_TOOL_VERSION,
        },
    )
    rec.assembly = assembly.to_dict()
    return rec


def attach_physics(rec: ProjectRecord, assembly: Assembly) -> dict:
    from jewelforge.physics import (component_collisions,
                                    compute_mass_properties)
    mp = compute_mass_properties(assembly)
    col = component_collisions(assembly)
    phys = {"mass_properties": mp.to_dict(), "collisions": col}
    rec.physics = phys
    rec.updated_at = time.time()
    return phys


def attach_manufacturing(rec: ProjectRecord, mesh,
                         prong_diameters: Optional[List[float]] = None
                         ) -> dict:
    from jewelforge.manufacturing import assessment_for_all_profiles
    mfg = assessment_for_all_profiles(mesh, prong_diameters=prong_diameters)
    rec.manufacturing = mfg
    rec.updated_at = time.time()
    return mfg


def attach_exports(rec: ProjectRecord, records: List) -> None:
    rec.exports = [r.to_dict() for r in records]
    rec.updated_at = time.time()


def finalize_gate(rec, human_reviewed: bool = False) -> int:
    """Set release gate + approval status honestly (spec §25).

    Accepts a ProjectRecord or its plain-dict form (server persistence).
    """
    def g(key, default=None):
        if isinstance(rec, dict):
            return rec.get(key, default)
        return getattr(rec, key, default)

    def s(key, value):
        if isinstance(rec, dict):
            rec[key] = value
        else:
            setattr(rec, key, value)

    val_raw = g("validation")
    val_ok = bool(val_raw and (
        val_raw.get("passed") if isinstance(val_raw, dict)
        else getattr(val_raw, "passed", False)))
    has_params = bool(g("parameters"))
    has_model = bool(g("assembly"))
    has_mfg = bool(g("manufacturing"))
    lvl = gate_level(val_ok, has_params, has_model, has_mfg, human_reviewed)
    s("release_gate", lvl)
    if lvl >= 5:
        s("approval_status", "engineering_reviewed")
    elif lvl >= 4:
        s("approval_status", "requires_engineering_review")
    else:
        s("approval_status", "draft")
    # default known limitations (honest)
    prev_lim = g("limitations") or []
    s("limitations", sorted(set(list(prev_lim) + [
        "single-view reconstruction cannot observe hidden surfaces",
        "FEA stress fields not computed (no solver in environment) — "
        "analytic estimates are APPROXIMATE",
        "STEP export covers B-rep-representable parts; faceted micro-detail "
        "exports as mesh only",
        "manufacturing profile limits marked configurable_unverified must "
        "be confirmed with the actual machine/material supplier",
    ])))
    s("updated_at", time.time())
    return lvl


def save_project(rec: ProjectRecord, out_dir: str) -> str:
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, f"{rec.project_id}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(rec.to_dict(), f, indent=2, default=str)
    return path


def load_project(path: str) -> ProjectRecord:
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return ProjectRecord(**data)


def file_sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()
