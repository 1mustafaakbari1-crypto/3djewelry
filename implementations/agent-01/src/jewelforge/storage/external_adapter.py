"""Replaceable External Object-Storage & Content-Addressed Manifest Adapter (`Sections 20 & 26`).

Keeps the GitHub repository lean (<80 MB workspace target) by separating permanent provenance
manifests, SHA-256 hashes, and metadata from large binary datasets/renders, while supporting
configurable S3-compatible remote endpoints via environment variables (`JEWELFORGE_S3_ENDPOINT`,
`JEWELFORGE_S3_BUCKET`) without ever exposing credentials in code or Git.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path
from typing import Any

from jewelforge.models import utc_now_iso


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


class ExternalStorageAdapter:
    """Pluggable storage backend: local content-addressed store (excluded from Git) or S3-compatible adapter."""

    def __init__(self, cas_root: str | Path | None = None) -> None:
        default_root = Path(os.environ.get("JEWELFORGE_CAS_ROOT", "implementations/agent-01/external_cas_blobs"))
        self.cas_root = Path(cas_root) if cas_root else default_root
        self.s3_endpoint = os.environ.get("JEWELFORGE_S3_ENDPOINT", "")
        self.s3_bucket = os.environ.get("JEWELFORGE_S3_BUCKET", "")

    def register_artifact(self, file_path: str | Path, artifact_role: str, copy_to_cas: bool = False) -> dict[str, Any]:
        p = Path(file_path)
        digest = sha256_file(p)
        size_bytes = p.stat().st_size
        ext = p.suffix.lower()
        cas_rel = f"sha256/{digest[:2]}/{digest}{ext}"

        if copy_to_cas:
            dest = self.cas_root / cas_rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            if not dest.exists():
                shutil.copy2(p, dest)

        storage_uri = (
            f"s3://{self.s3_bucket}/{cas_rel}"
            if (self.s3_endpoint and self.s3_bucket)
            else f"cas://{cas_rel}"
        )
        return {
            "filename": p.name,
            "role": artifact_role,
            "size_bytes": size_bytes,
            "sha256": digest,
            "storage_uri": storage_uri,
            "backend_mode": "s3_configured" if self.s3_bucket else "local_cas_manifest",
            "recorded_at_utc": utc_now_iso(),
        }

    @staticmethod
    def write_manifest(entries: list[dict[str, Any]], manifest_path: str | Path) -> Path:
        mp = Path(manifest_path)
        mp.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "schema": "jewelforge.storage.manifest.v1",
            "generated_at_utc": utc_now_iso(),
            "artifact_count": len(entries),
            "total_bytes": sum(int(e["size_bytes"]) for e in entries),
            "artifacts": entries,
        }
        mp.write_text(json.dumps(payload, indent=2))
        return mp
