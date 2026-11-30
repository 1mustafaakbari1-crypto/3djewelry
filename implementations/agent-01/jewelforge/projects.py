"""Versioned Industrial Project Management & Traceability Store (Sections 18, 26).

Preserves immutable version history (`v001`, `v002`, ...) and original uploaded
reference images so repairs or edits never overwrite prior engineering records.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import uuid
from pathlib import Path
from typing import Dict, Any, List, Optional

from jewelforge import __version__ as APP_VERSION, ENGINE_NAME
from jewelforge.materials import MATERIAL_DB_VERSION

ALLOWED_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB per image


def _utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def _safe_id(raw: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]", "", raw)
    if not cleaned:
        raise ValueError("Invalid identifier.")
    return cleaned


class ProjectStore:
    def __init__(self, root_dir: Path):
        self.root_dir = Path(root_dir)
        self.root_dir.mkdir(parents=True, exist_ok=True)

    def _project_dir(self, project_id: str) -> Path:
        pid = _safe_id(project_id)
        pdir = (self.root_dir / pid).resolve()
        if not str(pdir).startswith(str(self.root_dir.resolve())):
            raise ValueError("Path traversal rejected.")
        return pdir

    def create_project(self, name: str, description: str = "", private: bool = True) -> Dict[str, Any]:
        pid = f"jf_{uuid.uuid4().hex[:10]}"
        pdir = self._project_dir(pid)
        pdir.mkdir(parents=True, exist_ok=True)
        (pdir / "references").mkdir(exist_ok=True)
        (pdir / "versions").mkdir(exist_ok=True)

        meta = {
            "project_id": pid,
            "name": name.strip() or f"Jewelry Project {pid}",
            "description": description.strip(),
            "private": bool(private),
            "created_at": _utc_now(),
            "updated_at": _utc_now(),
            "latest_version": 0,
            "references": [],
            "versions": [],
        }
        self._save_meta(pid, meta)
        return meta

    def _save_meta(self, project_id: str, meta: Dict[str, Any]) -> None:
        meta["updated_at"] = _utc_now()
        (self._project_dir(project_id) / "project.json").write_text(
            json.dumps(meta, indent=2), encoding="utf-8"
        )

    def get_project(self, project_id: str) -> Dict[str, Any]:
        pfile = self._project_dir(project_id) / "project.json"
        if not pfile.exists():
            raise FileNotFoundError(f"Project '{project_id}' not found.")
        return json.loads(pfile.read_text(encoding="utf-8"))

    def list_projects(self) -> List[Dict[str, Any]]:
        items = []
        for child in sorted(self.root_dir.iterdir()):
            pfile = child / "project.json"
            if pfile.is_file():
                items.append(json.loads(pfile.read_text(encoding="utf-8")))
        items.sort(key=lambda x: x.get("updated_at", ""), reverse=True)
        return items

    def save_reference_image(
        self,
        project_id: str,
        filename: str,
        content: bytes,
        view_label: str = "front",
    ) -> Dict[str, Any]:
        if len(content) > MAX_UPLOAD_BYTES:
            raise ValueError(f"Upload exceeds {MAX_UPLOAD_BYTES // (1024*1024)} MB safety limit.")
        ext = Path(filename).suffix.lower()
        if ext not in ALLOWED_IMAGE_EXTS:
            raise ValueError(f"Unsupported image extension '{ext}'. Allowed: {sorted(ALLOWED_IMAGE_EXTS)}")

        meta = self.get_project(project_id)
        sha = hashlib.sha256(content).hexdigest()
        ref_id = f"ref_{len(meta['references']) + 1:03d}"
        safe_name = f"{ref_id}_{_safe_id(view_label)}{ext}"
        ref_path = self._project_dir(project_id) / "references" / safe_name
        ref_path.write_bytes(content)

        rec = {
            "ref_id": ref_id,
            "view_label": view_label,
            "original_filename": Path(filename).name,
            "stored_filename": safe_name,
            "bytes": len(content),
            "sha256": sha,
            "uploaded_at": _utc_now(),
        }
        meta["references"].append(rec)
        self._save_meta(project_id, meta)
        return rec

    def allocate_version_dir(self, project_id: str) -> tuple[int, Path]:
        meta = self.get_project(project_id)
        next_v = int(meta["latest_version"]) + 1
        vdir = self._project_dir(project_id) / "versions" / f"v{next_v:03d}"
        vdir.mkdir(parents=True, exist_ok=True)
        return next_v, vdir

    def record_version(
        self,
        project_id: str,
        version: int,
        action: str,
        jewelry_type: str,
        parameters: Dict[str, Any],
        manufacturing_profile: str,
        assembly_meta: Dict[str, Any],
        validation: Dict[str, Any],
        physics: Dict[str, Any],
        manufacturing: Dict[str, Any],
        release_gate: Dict[str, Any],
        exports: Dict[str, Any],
        inspection_render: Optional[Dict[str, Any]] = None,
        repair_log: Optional[Dict[str, Any]] = None,
        reconstruction: Optional[Dict[str, Any]] = None,
        resize_report: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        meta = self.get_project(project_id)
        vdir = self._project_dir(project_id) / "versions" / f"v{version:03d}"

        record = {
            "project_id": project_id,
            "version": version,
            "created_at": _utc_now(),
            "action": action,
            "engine": ENGINE_NAME,
            "app_version": APP_VERSION,
            "material_db_version": MATERIAL_DB_VERSION,
            "jewelry_type": jewelry_type,
            "parameters": parameters,
            "manufacturing_profile": manufacturing_profile,
            "assembly": assembly_meta,
            "validation": validation,
            "physics": physics,
            "manufacturing": manufacturing,
            "release_gate": release_gate,
            "exports": exports,
            "inspection_render": inspection_render,
            "repair_log": repair_log,
            "reconstruction": reconstruction,
            "resize_report": resize_report,
            "human_approval": None,
        }
        (vdir / "version_record.json").write_text(json.dumps(record, indent=2), encoding="utf-8")

        summary = {
            "version": version,
            "created_at": record["created_at"],
            "action": action,
            "jewelry_type": jewelry_type,
            "gate_level": release_gate["gate_level"],
            "gate_label": release_gate["status_label"],
            "metal_mass_g": physics["mass_and_inertia"]["metal_mass_g"],
            "geometry_passed": validation["overall_passed"],
            "manufacturing_status": manufacturing["overall_status"],
            "glb_filename": exports["exports"]["GLB"]["filename"],
        }
        meta["latest_version"] = max(int(meta["latest_version"]), version)
        meta["versions"].append(summary)
        self._save_meta(project_id, meta)
        return record

    def get_version(self, project_id: str, version: int) -> Dict[str, Any]:
        vfile = self._project_dir(project_id) / "versions" / f"v{int(version):03d}" / "version_record.json"
        if not vfile.exists():
            raise FileNotFoundError(f"Version v{version:03d} not found for project '{project_id}'.")
        return json.loads(vfile.read_text(encoding="utf-8"))

    def record_human_approval(
        self,
        project_id: str,
        version: int,
        reviewer_name: str,
        reviewer_role: str,
        notes: str,
    ) -> Dict[str, Any]:
        from jewelforge.validation import evaluate_release_gate

        rec = self.get_version(project_id, version)
        rec["human_approval"] = {
            "approved": True,
            "reviewer_name": reviewer_name.strip(),
            "reviewer_role": reviewer_role.strip(),
            "notes": notes.strip(),
            "approved_at": _utc_now(),
        }
        rec["release_gate"] = evaluate_release_gate(
            geometry_validation=rec["validation"],
            manufacturing_report=rec["manufacturing"],
            has_parametric_source=True,
            human_approved=True,
        )
        vfile = self._project_dir(project_id) / "versions" / f"v{int(version):03d}" / "version_record.json"
        vfile.write_text(json.dumps(rec, indent=2), encoding="utf-8")

        meta = self.get_project(project_id)
        for vsum in meta["versions"]:
            if vsum["version"] == int(version):
                vsum["gate_level"] = rec["release_gate"]["gate_level"]
                vsum["gate_label"] = rec["release_gate"]["status_label"]
        self._save_meta(project_id, meta)
        return rec

    def resolve_version_file(self, project_id: str, version: int, filename: str) -> Path:
        vdir = (self._project_dir(project_id) / "versions" / f"v{int(version):03d}").resolve()
        fpath = (vdir / Path(filename).name).resolve()
        if not str(fpath).startswith(str(vdir)) or not fpath.is_file():
            raise FileNotFoundError(f"File '{filename}' not found in version v{version:03d}.")
        return fpath

    def compare_versions(self, project_id: str, v1: int, v2: int) -> Dict[str, Any]:
        r1 = self.get_version(project_id, v1)
        r2 = self.get_version(project_id, v2)

        p1, p2 = r1["parameters"], r2["parameters"]
        all_keys = sorted(set(p1.keys()) | set(p2.keys()))
        param_diffs = {
            k: {"v1": p1.get(k), "v2": p2.get(k)}
            for k in all_keys
            if p1.get(k) != p2.get(k)
        }

        m1 = r1["physics"]["mass_and_inertia"]
        m2 = r2["physics"]["mass_and_inertia"]
        return {
            "project_id": project_id,
            "v1": v1,
            "v2": v2,
            "parameter_diffs": param_diffs,
            "metal_mass_delta_g": round(m2["metal_mass_g"] - m1["metal_mass_g"], 4),
            "metal_volume_delta_mm3": round(
                m2["metal_volume_deduplicated_mm3"] - m1["metal_volume_deduplicated_mm3"], 4
            ),
            "gate_transition": {
                "v1": r1["release_gate"]["status_label"],
                "v2": r2["release_gate"]["status_label"],
            },
        }
