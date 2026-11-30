"""Project store: traceability for designs, jobs and exports.

WHAT IS KEPT
------------
Every build writes an immutable job record:

    jobs/<job_id>/job.json      the full request + result (the report)
    jobs/<job_id>/<artifacts>   glTF, STL, STEP, 3MF, OBJ, renders
    jobs/<job_id>/manifest.json provenance: spec, material, profile, tool
                                versions, file hashes, timestamps

A PROJECT is a named head pointing at the latest job, plus its full job history.
Editing a design creates a NEW job: history is append-only, so any exported file
can be traced back to the exact inputs that produced it (sha256 of every
artifact, plus the spec JSON and the kernel version).

WHAT IS NOT KEPT
----------------
No customer names, no uploads other than the ones the user explicitly attaches to
a project, no API keys. Uploaded photos live in the job directory and can be
deleted with the job.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def tool_versions() -> dict:
    v = {"python": platform.python_version(), "platform": platform.platform()}
    try:
        import numpy
        v["numpy"] = numpy.__version__
    except Exception:
        pass
    try:
        import trimesh
        v["trimesh"] = trimesh.__version__
    except Exception:
        pass
    try:
        from OCP.Standard import Standard_Version
        v["occt"] = Standard_Version()
    except Exception:
        v["occt"] = "unknown"
    return v


@dataclass
class Manifest:
    job_id: str
    created_utc: str = field(default_factory=_now)
    kind: str = ""
    profile_id: str = ""
    spec: dict = field(default_factory=dict)
    artifacts: list[dict] = field(default_factory=list)
    inputs: list[dict] = field(default_factory=list)
    tools: dict = field(default_factory=tool_versions)
    git_commit: str | None = None
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "schema": "jewelforge.manifest/1",
            "job_id": self.job_id, "created_utc": self.created_utc,
            "kind": self.kind, "profile_id": self.profile_id, "spec": self.spec,
            "tools": self.tools, "git_commit": self.git_commit,
            "artifacts": self.artifacts, "inputs": self.inputs, "notes": self.notes,
        }


class ProjectStore:
    def __init__(self, root: str | Path):
        self.root = Path(root)
        (self.root / "jobs").mkdir(parents=True, exist_ok=True)
        (self.root / "projects").mkdir(parents=True, exist_ok=True)

    # -- jobs ------------------------------------------------------------
    def job_dir(self, job_id: str) -> Path:
        return self.root / "jobs" / job_id

    def write_manifest(self, job_id: str, *, kind: str, profile_id: str, spec: dict,
                       artifacts: list[str], inputs: list[str] | None = None,
                       notes: list[str] | None = None) -> dict:
        d = self.job_dir(job_id)
        d.mkdir(parents=True, exist_ok=True)
        m = Manifest(job_id=job_id, kind=kind, profile_id=profile_id, spec=spec,
                     notes=notes or [])
        for a in artifacts:
            p = d / a if not os.path.isabs(a) else Path(a)
            if p.exists():
                m.artifacts.append({"file": p.name, "bytes": p.stat().st_size,
                                    "sha256": sha256_file(p)})
        for i in inputs or []:
            p = d / i
            if p.exists():
                m.inputs.append({"file": p.name, "bytes": p.stat().st_size,
                                 "sha256": sha256_file(p)})
        m.git_commit = self._git_commit()
        out = m.to_dict()
        (d / "manifest.json").write_text(json.dumps(out, indent=1, default=str))
        return out

    def _git_commit(self) -> str | None:
        try:
            import subprocess
            here = Path(__file__).resolve()
            for parent in here.parents:
                if (parent / ".git").exists():
                    r = subprocess.run(["git", "-C", str(parent), "rev-parse", "HEAD"],
                                       capture_output=True, text=True, timeout=5)
                    return r.stdout.strip() or None
        except Exception:
            return None
        return None

    # -- projects --------------------------------------------------------
    def project_path(self, project_id: str) -> Path:
        return self.root / "projects" / f"{project_id}.json"

    def create_project(self, project_id: str, name: str, *, job_id: str | None = None,
                       description: str = "") -> dict:
        if not project_id.replace("-", "").replace("_", "").isalnum():
            raise ValueError("project id must be alphanumeric (dash/underscore allowed)")
        p = {"schema": "jewelforge.project/1", "id": project_id, "name": name,
             "description": description, "created_utc": _now(),
             "jobs": [job_id] if job_id else [], "head": job_id,
             "revisions": [], "status": "draft"}
        self.project_path(project_id).write_text(json.dumps(p, indent=1))
        return p

    def load_project(self, project_id: str) -> dict:
        p = self.project_path(project_id)
        if not p.exists():
            raise KeyError(f"unknown project {project_id!r}")
        return json.loads(p.read_text())

    def attach_job(self, project_id: str, job_id: str, note: str = "") -> dict:
        proj = self.load_project(project_id)
        if job_id not in proj["jobs"]:
            proj["jobs"].append(job_id)
        proj["head"] = job_id
        proj["revisions"].append({"job_id": job_id, "at": _now(), "note": note})
        proj["status"] = "in_review"
        self.project_path(project_id).write_text(json.dumps(proj, indent=1))
        return proj

    def list_projects(self) -> list[dict]:
        out = []
        for p in sorted((self.root / "projects").glob("*.json")):
            d = json.loads(p.read_text())
            out.append({"id": d["id"], "name": d["name"], "head": d.get("head"),
                        "jobs": len(d.get("jobs", [])), "status": d.get("status"),
                        "created_utc": d.get("created_utc")})
        return out

    def verify_artifacts(self, job_id: str) -> dict:
        """Re-hash every artifact and compare with the manifest."""
        d = self.job_dir(job_id)
        mpath = d / "manifest.json"
        if not mpath.exists():
            return {"ok": False, "reason": "no manifest"}
        m = json.loads(mpath.read_text())
        rows, ok = [], True
        for a in m["artifacts"]:
            p = d / a["file"]
            if not p.exists():
                rows.append({"file": a["file"], "status": "MISSING"}); ok = False; continue
            h = sha256_file(p)
            good = h == a["sha256"]
            rows.append({"file": a["file"], "status": "match" if good else "CHANGED",
                         "sha256": h})
            ok = ok and good
        return {"ok": ok, "job_id": job_id, "artifacts": rows}

    def delete_job(self, job_id: str) -> None:
        d = self.job_dir(job_id)
        if d.exists():
            shutil.rmtree(d)
