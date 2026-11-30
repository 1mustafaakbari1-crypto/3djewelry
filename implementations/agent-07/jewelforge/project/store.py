"""Versioned project store with traceability.

Layout (under .runtime/projects/<id>/):
    project.json          metadata, history, version index
    images/               original uploads (never modified, hashed on entry)
    versions/vNNN/        per-version artefacts + report.json

Nothing is overwritten: a new build creates a new version directory, and a repair
or resize writes a new version that records the version it came from.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import time
import uuid
from pathlib import Path

from ..config import AGENT_ID, PROJECTS_ROOT, VERSION as APP_VERSION


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class ProjectStore:
    def __init__(self, root: Path | None = None):
        self.root = Path(root or PROJECTS_ROOT)
        self.root.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------ paths
    def project_dir(self, pid: str) -> Path:
        return self.root / pid

    def _meta_path(self, pid: str) -> Path:
        return self.project_dir(pid) / "project.json"

    def exists(self, pid: str) -> bool:
        return self._meta_path(pid).exists()

    # ------------------------------------------------------------------ CRUD
    def create(self, name: str, description: str = "") -> dict:
        pid = f"p{uuid.uuid4().hex[:10]}"
        d = self.project_dir(pid)
        (d / "images").mkdir(parents=True, exist_ok=True)
        (d / "versions").mkdir(parents=True, exist_ok=True)
        meta = {
            "id": pid, "name": name or "Untitled project", "description": description,
            "created_at": _now(), "updated_at": _now(),
            "agent_id": AGENT_ID, "app_version": APP_VERSION,
            "images": [], "versions": [], "current_version": None,
            "history": [{"at": _now(), "action": "project.created", "detail": name}],
            "approvals": [], "settings": {"units": "mm"},
        }
        self._write(pid, meta)
        return meta

    def load(self, pid: str) -> dict:
        p = self._meta_path(pid)
        if not p.exists():
            raise KeyError(f"project {pid} not found")
        return json.loads(p.read_text())

    def list(self) -> list[dict]:
        out = []
        for d in sorted(self.root.iterdir()):
            if (d / "project.json").exists():
                try:
                    m = json.loads((d / "project.json").read_text())
                    out.append({"id": m["id"], "name": m["name"], "created_at": m["created_at"],
                                "updated_at": m["updated_at"],
                                "versions": len(m.get("versions", [])),
                                "images": len(m.get("images", []))})
                except Exception:
                    continue
        return sorted(out, key=lambda x: x["updated_at"], reverse=True)

    def _write(self, pid: str, meta: dict) -> None:
        meta["updated_at"] = _now()
        tmp = self._meta_path(pid).with_suffix(".tmp")
        tmp.write_text(json.dumps(meta, indent=2, default=str))
        tmp.replace(self._meta_path(pid))

    def log(self, pid: str, action: str, detail: str = "", **extra) -> None:
        meta = self.load(pid)
        meta["history"].append({"at": _now(), "action": action, "detail": detail, **extra})
        self._write(pid, meta)

    # ------------------------------------------------------------------ images
    def add_image(self, pid: str, filename: str, data: bytes) -> dict:
        meta = self.load(pid)
        digest = hashlib.sha256(data).hexdigest()
        safe = Path(filename).name.replace(" ", "_")
        target = self.project_dir(pid) / "images" / f"{digest[:12]}_{safe}"
        if not target.exists():
            target.write_bytes(data)
        rec = {"filename": safe, "stored_as": target.name, "sha256": digest,
               "bytes": len(data), "uploaded_at": _now(),
               "path": str(target.relative_to(self.root))}
        meta["images"] = [i for i in meta["images"] if i["sha256"] != digest] + [rec]
        meta["history"].append({"at": _now(), "action": "image.uploaded", "detail": safe})
        self._write(pid, meta)
        return rec

    def image_path(self, pid: str, name: str) -> Path:
        p = self.project_dir(pid) / "images" / name
        if not p.exists():
            raise KeyError(name)
        return p

    # ------------------------------------------------------------------ versions
    def new_version(self, pid: str, spec: dict, parent: int | None = None) -> tuple[int, Path]:
        meta = self.load(pid)
        n = len(meta["versions"]) + 1
        vdir = self.project_dir(pid) / "versions" / f"v{n:03d}"
        vdir.mkdir(parents=True, exist_ok=True)
        (vdir / "spec.json").write_text(json.dumps(spec, indent=2, default=str))
        entry = {"version": n, "created_at": _now(), "parent": parent,
                 "spec": spec, "files": [], "summary": {},
                 "engine": {"occt": True, "app_version": APP_VERSION}}
        meta["versions"].append(entry)
        meta["current_version"] = n
        meta["history"].append({"at": _now(), "action": "version.created",
                                "detail": f"v{n}", "parent": parent})
        self._write(pid, meta)
        return n, vdir

    def finish_version(self, pid: str, n: int, files: list, summary: dict) -> dict:
        meta = self.load(pid)
        for v in meta["versions"]:
            if v["version"] == n:
                v["files"] = files
                v["summary"] = summary
                v["completed_at"] = _now()
        meta["history"].append({"at": _now(), "action": "version.completed", "detail": f"v{n}"})
        self._write(pid, meta)
        return meta

    def version_dir(self, pid: str, n: int) -> Path:
        d = self.project_dir(pid) / "versions" / f"v{n:03d}"
        if not d.exists():
            raise KeyError(f"version {n} not found in {pid}")
        return d

    def register_files(self, pid: str, n: int, vdir: Path) -> list:
        files = []
        for f in sorted(vdir.iterdir()):
            if f.is_file():
                files.append({"name": f.name, "bytes": f.stat().st_size,
                              "sha256": sha256_file(f),
                              "kind": f.suffix.lstrip(".").lower() or "txt"})
        return files

    # ------------------------------------------------------------------ reports
    def save_report(self, pid: str, n: int, name: str, payload: dict) -> Path:
        vdir = self.version_dir(pid, n)
        p = vdir / name
        p.write_text(json.dumps(payload, indent=2, default=str))
        return p

    def package(self, pid: str, n: int) -> Path:
        """Zip a version directory into a delivery package."""
        vdir = self.version_dir(pid, n)
        out = vdir.parent / f"{pid}_v{n:03d}_package.zip"
        if out.exists():
            out.unlink()
        shutil.make_archive(str(out.with_suffix("")), "zip", root_dir=vdir.parent,
                            base_dir=vdir.name)
        return out

    def compare(self, pid: str, a: int, b: int) -> dict:
        meta = self.load(pid)
        va = next((v for v in meta["versions"] if v["version"] == a), None)
        vb = next((v for v in meta["versions"] if v["version"] == b), None)
        if not va or not vb:
            raise KeyError("version not found")
        sa, sb = va.get("spec", {}), vb.get("spec", {})
        keys = sorted(set(sa) | set(sb))
        diff = {k: {"a": sa.get(k), "b": sb.get(k)} for k in keys if sa.get(k) != sb.get(k)}
        return {"a": a, "b": b, "changed": diff,
                "summary_a": va.get("summary"), "summary_b": vb.get("summary"),
                "mass_delta_g": _delta(va, vb),
                "created": {"a": va["created_at"], "b": vb["created_at"]}}


def _delta(va, vb):
    ma = (va.get("summary") or {}).get("mass_g")
    mb = (vb.get("summary") or {}).get("mass_g")
    if ma is None or mb is None:
        return None
    return round(mb - ma, 4)
