"""Versioned Industrial Project & Traceability Store."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

from .. import __agent_id__, __version__
from ..materials import MATERIAL_DB_VERSION
from ..models import EngineeringReviewSignOff, JewelryDesignSpec


class ProjectStore:
    def __init__(self, root_dir: Path):
        self.root_dir = root_dir
        self.projects_dir = root_dir / "projects"
        self.projects_dir.mkdir(parents=True, exist_ok=True)

    def _project_dir(self, project_id: str) -> Path:
        safe = "".join(c for c in project_id if c.isalnum() or c in ("-", "_"))
        return self.projects_dir / safe

    def create_project(self, name: str, design: Optional[JewelryDesignSpec] = None) -> Dict:
        pid = f"jf-{uuid.uuid4().hex[:10]}"
        pdir = self._project_dir(pid)
        pdir.mkdir(parents=True, exist_ok=True)
        (pdir / "uploads").mkdir(exist_ok=True)
        (pdir / "versions").mkdir(exist_ok=True)
        (pdir / "exports").mkdir(exist_ok=True)

        now = datetime.now(timezone.utc).isoformat()
        spec = design or JewelryDesignSpec()
        meta = {
            "project_id": pid,
            "name": name,
            "created_at": now,
            "updated_at": now,
            "agent_id": __agent_id__,
            "engine_version": __version__,
            "material_db_version": MATERIAL_DB_VERSION,
            "current_version": 1,
            "uploaded_images": [],
            "photo_analysis": None,
            "engineering_review": None,
            "versions": [],
        }
        self._save_meta(pid, meta)
        self.save_version(pid, spec, note="Initial parametric project creation")
        return self.get_project(pid)

    def _save_meta(self, project_id: str, meta: Dict) -> None:
        meta["updated_at"] = datetime.now(timezone.utc).isoformat()
        (self._project_dir(project_id) / "project.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

    def get_project(self, project_id: str) -> Dict:
        p = self._project_dir(project_id) / "project.json"
        if not p.exists():
            raise FileNotFoundError(f"Project '{project_id}' not found")
        return json.loads(p.read_text(encoding="utf-8"))

    def list_projects(self) -> List[Dict]:
        out = []
        for d in sorted(self.projects_dir.iterdir()):
            pj = d / "project.json"
            if pj.exists():
                out.append(json.loads(pj.read_text(encoding="utf-8")))
        out.sort(key=lambda x: x.get("updated_at", ""), reverse=True)
        return out

    def save_version(
        self,
        project_id: str,
        design: JewelryDesignSpec,
        note: str = "",
        validation_summary: Optional[Dict] = None,
        manufacturing_summary: Optional[Dict] = None,
        physics_summary: Optional[Dict] = None,
        export_hashes: Optional[Dict] = None,
    ) -> Dict:
        meta = self.get_project(project_id)
        v_num = len(meta["versions"]) + 1
        v_dir = self._project_dir(project_id) / "versions" / f"v{v_num}"
        v_dir.mkdir(parents=True, exist_ok=True)

        record = {
            "version": v_num,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "note": note,
            "engine_version": __version__,
            "material_db_version": MATERIAL_DB_VERSION,
            "design_spec": design.model_dump(),
            "validation_summary": validation_summary,
            "manufacturing_summary": manufacturing_summary,
            "physics_summary": physics_summary,
            "export_hashes": export_hashes or {},
        }
        (v_dir / "version.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
        meta["current_version"] = v_num
        meta["versions"].append({
            "version": v_num,
            "created_at": record["created_at"],
            "note": note,
            "category": design.category.value,
            "metal_id": design.metal_id,
            "gemstone_id": design.gemstone_id,
            "ring_size": f"{design.ring_size_system} {design.ring_size_value}",
        })
        self._save_meta(project_id, meta)
        return record

    def get_version(self, project_id: str, version: int) -> Dict:
        v_path = self._project_dir(project_id) / "versions" / f"v{version}" / "version.json"
        if not v_path.exists():
            raise FileNotFoundError(f"Version v{version} not found for '{project_id}'")
        return json.loads(v_path.read_text(encoding="utf-8"))

    def record_upload(self, project_id: str, filename: str, analysis: Dict) -> Dict:
        meta = self.get_project(project_id)
        meta["uploaded_images"].append(filename)
        meta["photo_analysis"] = analysis
        self._save_meta(project_id, meta)
        return meta

    def record_engineering_review(self, project_id: str, review: EngineeringReviewSignOff) -> Dict:
        meta = self.get_project(project_id)
        meta["engineering_review"] = review.model_dump()
        self._save_meta(project_id, meta)
        return meta

    def get_export_dir(self, project_id: str, version: int) -> Path:
        return self._project_dir(project_id) / "exports" / f"v{version}"

    def get_upload_dir(self, project_id: str) -> Path:
        return self._project_dir(project_id) / "uploads"
