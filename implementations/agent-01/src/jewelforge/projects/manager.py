"""Industrial Project Management & Versioned Traceability Store (`Section 18`).

Maintains immutable version snapshots (`v1`, `v2`, ...) linking original reference
photographs, user parameters, CAD kernel versions, material DB versions, validation/repair
logs, SHA-256 export hashes, human engineering review status, and cross-version diffs.
"""
from __future__ import annotations

import json
import shutil
import uuid
from pathlib import Path
from typing import Any

from jewelforge.cad.assemblies import BuiltAssembly, build_jewelry_assembly
from jewelforge.export.exporter import export_complete_deliverable_package, export_rich_pbr_glb_and_gltf
from jewelforge.models import (
    HumanEngineeringSignoff,
    JewelrySpec,
    ProjectRecord,
    VersionSnapshot,
    utc_now_iso,
)
from jewelforge.physics.engine import run_complete_physics_suite
from jewelforge.validation.critic import determine_release_gate, run_inspection_and_repair_loop


class ProjectManager:
    def __init__(self, root_dir: str | Path = "implementations/agent-01/runtime_data/projects") -> None:
        self.root_dir = Path(root_dir)
        self.root_dir.mkdir(parents=True, exist_ok=True)

    def _proj_dir(self, project_id: str) -> Path:
        safe_id = "".join(ch for ch in project_id if ch.isalnum() or ch in ("-", "_"))
        return self.root_dir / safe_id

    def _record_path(self, project_id: str) -> Path:
        return self._proj_dir(project_id) / "project.json"

    def list_projects(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for p in sorted(self.root_dir.glob("*/project.json")):
            try:
                rec = ProjectRecord.model_validate_json(p.read_text())
                latest = rec.versions[-1] if rec.versions else None
                out.append(
                    {
                        "project_id": rec.project_id,
                        "name": rec.name,
                        "updated_at_utc": rec.updated_at_utc,
                        "current_version": rec.current_version,
                        "category": latest.spec.category.value if latest else None,
                        "release_gate": latest.release_gate.value if latest else None,
                        "reference_image_count": len(rec.reference_images),
                    }
                )
            except Exception:
                continue
        return out

    def load_project(self, project_id: str) -> ProjectRecord:
        rp = self._record_path(project_id)
        if not rp.exists():
            raise FileNotFoundError(f"Project '{project_id}' not found.")
        return ProjectRecord.model_validate_json(rp.read_text())

    def save_project(self, record: ProjectRecord) -> None:
        record.updated_at_utc = utc_now_iso()
        rp = self._record_path(record.project_id)
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(record.model_dump_json(indent=2))

    def create_project(
        self,
        name: str,
        initial_spec: JewelrySpec,
        manufacturing_profile_id: str = "formlabs_castable_wax_40_sla",
        project_id: str | None = None,
        reference_images: list[dict[str, Any]] | None = None,
    ) -> ProjectRecord:
        pid = project_id or f"proj-{uuid.uuid4().hex[:8]}"
        pdir = self._proj_dir(pid)
        pdir.mkdir(parents=True, exist_ok=True)

        rec = ProjectRecord(
            project_id=pid,
            name=name,
            reference_images=reference_images or [],
            current_version=0,
            versions=[],
        )
        self.save_project(rec)
        return self.build_new_version(
            project_id=pid,
            spec=initial_spec,
            change_summary="Initial project creation & baseline build",
            manufacturing_profile_id=manufacturing_profile_id,
        )

    def attach_reference_image(self, project_id: str, src_path: str | Path, view_role: str = "front") -> dict[str, Any]:
        rec = self.load_project(project_id)
        refs_dir = self._proj_dir(project_id) / "references"
        refs_dir.mkdir(parents=True, exist_ok=True)
        src = Path(src_path)
        dest = refs_dir / f"ref_{len(rec.reference_images) + 1:02d}_{view_role}{src.suffix.lower()}"
        shutil.copy2(src, dest)

        from jewelforge.reconstruction.pipeline import validate_and_load_image
        _, meta = validate_and_load_image(dest)
        meta["view_role"] = view_role
        meta["stored_path"] = str(dest)
        rec.reference_images.append(meta)
        self.save_project(rec)
        return meta

    def build_new_version(
        self,
        project_id: str,
        spec: JewelrySpec,
        change_summary: str,
        manufacturing_profile_id: str = "formlabs_castable_wax_40_sla",
        auto_repair: bool = True,
    ) -> ProjectRecord:
        rec = self.load_project(project_id)
        ver_num = rec.current_version + 1
        vdir = self._proj_dir(project_id) / f"v{ver_num:03d}"
        vdir.mkdir(parents=True, exist_ok=True)

        spec_copy = spec.model_copy(deep=True)
        spec_copy.spec_id = f"{project_id}_v{ver_num:03d}"

        raw_asm = build_jewelry_assembly(spec_copy)
        ref_img = rec.reference_images[0]["stored_path"] if rec.reference_images else None
        final_asm, val_rep, mfg_rep, critic_sum = run_inspection_and_repair_loop(
            raw_asm,
            manufacturing_profile_id=manufacturing_profile_id,
            reference_image_path=ref_img,
            inspection_output_dir=vdir,
            auto_repair_parametric=auto_repair,
        )
        # Update spec components from built assembly so traceability reflects exact built hierarchy
        final_asm.spec.components = [c.spec for c in final_asm.components]

        # Export canonical web preview GLB immediately for fast viewer loading
        glb_res = export_rich_pbr_glb_and_gltf(final_asm, vdir / "preview.glb")
        phys_sum = run_complete_physics_suite(final_asm)

        from jewelforge.storage.external_adapter import sha256_file
        hashes = {"preview.glb": sha256_file(glb_res["glb"]["path"])}
        if (vdir / "inspection_sheet.png").exists():
            hashes["inspection_sheet.png"] = sha256_file(vdir / "inspection_sheet.png")

        gate = determine_release_gate(
            assembly_exists=True,
            is_editable=True,
            validation=val_rep,
            manufacturing=mfg_rep,
            human_signoff=None,
        )

        snap = VersionSnapshot(
            version=ver_num,
            change_summary=change_summary,
            spec=final_asm.spec,
            release_gate=gate,
            validation_report=val_rep,
            manufacturing_report=mfg_rep,
            physics_summary=phys_sum,
            critic_summary=critic_sum,
            export_hashes_sha256=hashes,
        )
        rec.current_version = ver_num
        rec.versions.append(snap)
        self.save_project(rec)
        return rec

    def record_human_signoff(
        self,
        project_id: str,
        version: int,
        reviewer_name: str,
        reviewer_qualification: str,
        approved: bool,
        review_notes: str,
    ) -> ProjectRecord:
        rec = self.load_project(project_id)
        snap = next((v for v in rec.versions if v.version == version), None)
        if snap is None:
            raise KeyError(f"Version {version} not found in project {project_id}.")
        snap.human_signoff = HumanEngineeringSignoff(
            approved=approved,
            reviewer_name=reviewer_name,
            reviewer_qualification=reviewer_qualification,
            reviewed_at_utc=utc_now_iso(),
            review_notes=review_notes,
        )
        if snap.validation_report is not None:
            snap.release_gate = determine_release_gate(
                assembly_exists=True,
                is_editable=True,
                validation=snap.validation_report,
                manufacturing=snap.manufacturing_report,
                human_signoff=snap.human_signoff,
            )
        self.save_project(rec)
        return rec

    def export_version_deliverables(self, project_id: str, version: int | None = None) -> dict[str, Any]:
        rec = self.load_project(project_id)
        ver = version or rec.current_version
        snap = next((v for v in rec.versions if v.version == ver), None)
        if snap is None or snap.validation_report is None or snap.manufacturing_report is None:
            raise ValueError(f"Version {ver} incomplete.")
        vdir = self._proj_dir(project_id) / f"v{ver:03d}" / "deliverables"
        asm = build_jewelry_assembly(snap.spec)
        res = export_complete_deliverable_package(
            assembly=asm,
            validation=snap.validation_report,
            manufacturing=snap.manufacturing_report,
            critic_summary=snap.critic_summary,
            output_dir=vdir,
            physics_report=snap.physics_summary,
        )
        snap.export_hashes_sha256.update(res["sha256_hashes"])
        self.save_project(rec)
        return res

    def compare_versions(self, project_id: str, v_a: int, v_b: int) -> dict[str, Any]:
        rec = self.load_project(project_id)
        sa = next((v for v in rec.versions if v.version == v_a), None)
        sb = next((v for v in rec.versions if v.version == v_b), None)
        if sa is None or sb is None:
            raise KeyError("Requested version not found.")

        da = sa.spec.model_dump(exclude={"components", "provenance_map", "spec_id"})
        db = sb.spec.model_dump(exclude={"components", "provenance_map", "spec_id"})
        param_diffs = {
            k: {"v_a": da[k], "v_b": db[k]}
            for k in da
            if da[k] != db.get(k)
        }
        ma = sa.physics_summary.get("mass_and_inertia", {}).get("metal_mass_g", 0.0)
        mb = sb.physics_summary.get("mass_and_inertia", {}).get("metal_mass_g", 0.0)
        return {
            "project_id": project_id,
            "version_a": v_a,
            "version_b": v_b,
            "release_gate_a": sa.release_gate.value,
            "release_gate_b": sb.release_gate.value,
            "metal_mass_delta_g": round(mb - ma, 4),
            "parameter_changes": param_diffs,
        }
