"""Versioned Industrial Project Store & Replaceable Object-Storage Adapter (Sections 18 & 20).

Guarantees:
- Original uploaded reference images are stored immutably with SHA-256 hashes.
- Original generated model versions are NEVER overwritten during repairs or edits.
- Complete version history with diff comparison across versions.
- Replaceable ObjectStorageAdapter interface (local workspace storage default; external S3/R2 ready).
"""

from __future__ import annotations

import hashlib
import json
import uuid
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional


class ObjectStorageAdapter(ABC):
    """Replaceable external object-storage interface for keeping Git repositories lean."""

    @abstractmethod
    def put_bytes(self, key: str, data: bytes) -> Dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    def get_bytes(self, key: str) -> bytes:
        raise NotImplementedError

    @abstractmethod
    def resolve_local_path(self, key: str) -> Path:
        raise NotImplementedError


class LocalObjectStorageAdapter(ObjectStorageAdapter):
    def __init__(self, root_dir: Path):
        self.root = root_dir
        self.root.mkdir(parents=True, exist_ok=True)

    def put_bytes(self, key: str, data: bytes) -> Dict[str, Any]:
        target = self.root / key
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return {
            "storage_backend": "local_filesystem",
            "key": key,
            "size_bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
        }

    def get_bytes(self, key: str) -> bytes:
        return (self.root / key).read_bytes()

    def resolve_local_path(self, key: str) -> Path:
        return self.root / key


class ProjectStore:
    """Versioned project repository preserving full industrial traceability."""

    def __init__(self, base_dir: Path):
        self.base_dir = base_dir
        self.storage = LocalObjectStorageAdapter(base_dir)

    def _meta_path(self, project_id: str) -> Path:
        return self.base_dir / project_id / "project.json"

    def list_projects(self) -> List[Dict]:
        out: List[Dict] = []
        if not self.base_dir.exists():
            return out
        for p in sorted(self.base_dir.iterdir()):
            mp = p / "project.json"
            if mp.exists():
                data = json.loads(mp.read_text(encoding="utf-8"))
                out.append({
                    "project_id": data["project_id"],
                    "name": data["name"],
                    "created_at": data["created_at"],
                    "updated_at": data["updated_at"],
                    "version_count": len(data.get("versions", [])),
                    "reference_image_count": len(data.get("reference_images", [])),
                    "latest_release_gate": data["versions"][-1].get("release_gate") if data.get("versions") else "LEVEL_0_UNVALIDATED",
                    "approval_status": data.get("approval_status", "PENDING_ENGINEERING_REVIEW"),
                })
        out.sort(key=lambda x: x["updated_at"], reverse=True)
        return out

    def create_project(self, name: str, notes: str = "") -> Dict:
        pid = f"proj_{uuid.uuid4().hex[:10]}"
        now = datetime.now(timezone.utc).isoformat()
        data = {
            "project_id": pid,
            "name": name,
            "notes": notes,
            "created_at": now,
            "updated_at": now,
            "approval_status": "PENDING_ENGINEERING_REVIEW",
            "reference_images": [],
            "versions": [],
        }
        pdir = self.base_dir / pid
        pdir.mkdir(parents=True, exist_ok=True)
        self._meta_path(pid).write_text(json.dumps(data, indent=2), encoding="utf-8")
        return data

    def get_project(self, project_id: str) -> Dict:
        mp = self._meta_path(project_id)
        if not mp.exists():
            raise KeyError(f"Project not found: {project_id}")
        return json.loads(mp.read_text(encoding="utf-8"))

    def _save_project(self, data: Dict) -> None:
        data["updated_at"] = datetime.now(timezone.utc).isoformat()
        self._meta_path(data["project_id"]).write_text(json.dumps(data, indent=2), encoding="utf-8")

    def add_reference_image(self, project_id: str, filename: str, view_hint: str, raw_bytes: bytes) -> Dict:
        data = self.get_project(project_id)
        img_id = f"img_{uuid.uuid4().hex[:8]}"
        ext = Path(filename).suffix.lower() or ".png"
        key = f"{project_id}/references/{img_id}_{view_hint}{ext}"
        stored = self.storage.put_bytes(key, raw_bytes)
        record = {
            "image_id": img_id,
            "original_filename": filename,
            "view_hint": view_hint,
            "uploaded_at": datetime.now(timezone.utc).isoformat(),
            **stored,
        }
        data["reference_images"].append(record)
        self._save_project(data)
        return record

    def add_version(
        self,
        project_id: str,
        label: str,
        spec_dict: Dict,
        validation_dict: Dict,
        physics_dict: Dict,
        manufacturing_dict: Dict,
        repairs_list: List[Dict],
        artifacts: Dict[str, str],
        reconstruction_report: Optional[Dict] = None,
    ) -> Dict:
        data = self.get_project(project_id)
        ver_num = len(data["versions"]) + 1
        vid = f"v{ver_num:03d}"
        entry = {
            "version_id": vid,
            "version_number": ver_num,
            "label": label,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "release_gate": manufacturing_dict.get("release_gate", "LEVEL_1_VISUAL_RECONSTRUCTION"),
            "spec": spec_dict,
            "validation": validation_dict,
            "physics": physics_dict,
            "manufacturing": manufacturing_dict,
            "repairs": repairs_list,
            "artifacts": artifacts,
            "reconstruction_report": reconstruction_report,
        }
        data["versions"].append(entry)
        self._save_project(data)
        return entry

    def get_version(self, project_id: str, version_id: Optional[str] = None) -> Dict:
        data = self.get_project(project_id)
        versions = data.get("versions", [])
        if not versions:
            raise KeyError(f"Project {project_id} has no model versions yet.")
        if version_id is None or version_id == "latest":
            return versions[-1]
        for v in versions:
            if v["version_id"] == version_id:
                return v
        raise KeyError(f"Version {version_id} not found in project {project_id}")

    def compare_versions(self, project_id: str, v_a: str, v_b: str) -> Dict:
        a = self.get_version(project_id, v_a)
        b = self.get_version(project_id, v_b)
        return {
            "project_id": project_id,
            "version_a": a["version_id"],
            "version_b": b["version_id"],
            "mass_g_delta": round(
                b["physics"]["mass_analysis"]["total_mass_g"] - a["physics"]["mass_analysis"]["total_mass_g"], 4
            ),
            "volume_mm3_delta": round(
                b["validation"]["total_volume_mm3"] - a["validation"]["total_volume_mm3"], 4
            ),
            "bbox_a_mm": a["validation"]["bounding_box_mm"],
            "bbox_b_mm": b["validation"]["bounding_box_mm"],
            "gate_a": a["release_gate"],
            "gate_b": b["release_gate"],
            "watertight_a": a["validation"]["is_watertight"],
            "watertight_b": b["validation"]["is_watertight"],
        }

    def version_dir(self, project_id: str, version_id: str) -> Path:
        p = self.base_dir / project_id / "versions" / version_id
        p.mkdir(parents=True, exist_ok=True)
        return p
