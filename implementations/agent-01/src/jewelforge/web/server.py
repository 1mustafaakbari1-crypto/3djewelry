"""FastAPI Backend Server for JewelForge Industrial (`Sections 11, 17, 18, 26`).

Designed for Arena live-preview proxy compatibility:
  - Binds to `0.0.0.0`
  - Permits all preview hosts/origins (`*.e2b.app`, localhost, custom proxies) and iframe embedding
  - Serves Three.js v0.170 vendor bundle and application UI locally with relative `/api/...` routes
"""
from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path
from typing import Any

import build123d as bd
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
import trimesh

from jewelforge import __agent_id__, __version__
from jewelforge.cad.assemblies import build_jewelry_assembly
from jewelforge.materials.database import MATERIAL_DB_VERSION, export_catalog_dict
from jewelforge.models import (
    GemCut,
    JewelryCategory,
    JewelrySpec,
    ShankProfile,
)
from jewelforge.projects.manager import ProjectManager
from jewelforge.reconstruction.pipeline import reconstruct_spec_from_images
from jewelforge.renderer.inspection_renderer import render_synthetic_reference_photo
from jewelforge.sizing.ring_sizer import (
    convert_ring_size,
    create_resized_spec,
    measure_mesh_inner_bore_diameter_mm,
)
from jewelforge.manufacturing.profiles import MANUFACTURING_PROFILES

STATIC_DIR = Path(__file__).resolve().parent / "static"
RUNTIME_PROJECTS_DIR = Path(
    os.environ.get("JEWELFORGE_PROJECTS_DIR", "implementations/agent-01/runtime_data/projects")
)

app = FastAPI(
    title="JewelForge Industrial API",
    version=__version__,
    description="Jewelry Reconstruction, Parametric CAD, PBR Rendering, 3D FEA Physics & Manufacturing Platform",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

pm = ProjectManager(root_dir=RUNTIME_PROJECTS_DIR)


def _seed_starter_projects_if_empty() -> None:
    if pm.list_projects():
        return

    # 1. Flagship 18K Yellow Gold Cathedral Solitaire Diamond Ring (with paired synthetic reference photo)
    sol_spec = JewelrySpec(
        spec_id="seed_solitaire",
        title="18K Yellow Gold 6-Prong Cathedral Solitaire (1.05 ct Diamond)",
        category=JewelryCategory.SOLITAIRE_RING,
        shank_profile=ShankProfile.CATHEDRAL,
        primary_metal_id="gold_18k_yellow",
        finish_id="mirror_polished",
        primary_gem_id="diamond",
        gem_cut=GemCut.ROUND_BRILLIANT,
        ring_size_us=7.0,
        inner_diameter_mm=17.32,
        center_stone_diameter_mm=6.50,
        prong_count=6,
        prong_diameter_mm=0.85,
    )
    pm.create_project(
        name="Cathedral Solitaire Engagement Ring (18K / 1.05 ct)",
        initial_spec=sol_spec,
        manufacturing_profile_id="formlabs_castable_wax_40_sla",
        project_id="proj-solitaire-18k",
    )
    # Generate sample reference photo in `sample_inputs` for immediate photo-reconstruction testing
    sample_dir = Path("implementations/agent-01/sample_inputs")
    sample_dir.mkdir(parents=True, exist_ok=True)
    if not (sample_dir / "sample_solitaire_front.png").exists():
        asm_s = build_jewelry_assembly(sol_spec)
        render_synthetic_reference_photo(asm_s, sample_dir / "sample_solitaire_front.png", view="front")
        render_synthetic_reference_photo(asm_s, sample_dir / "sample_solitaire_side.png", view="side")

    # 2. Pt950 Burmese Ruby Halo Ring
    halo_spec = JewelrySpec(
        spec_id="seed_halo_ruby",
        title="Pt950 Ruthenium Cushion Halo Ring with Burmese Ruby",
        category=JewelryCategory.HALO_RING,
        shank_profile=ShankProfile.COMFORT_FIT,
        primary_metal_id="platinum_950_ru",
        finish_id="mirror_polished",
        primary_gem_id="ruby",
        accent_gem_id="diamond",
        gem_cut=GemCut.OVAL,
        ring_size_us=6.5,
        inner_diameter_mm=16.92,
        center_stone_diameter_mm=6.20,
        prong_count=4,
        prong_diameter_mm=0.85,
    )
    pm.create_project(
        name="Pt950 Ruby & Diamond Halo Ring",
        initial_spec=halo_spec,
        manufacturing_profile_id="platinum_high_temp_investment_casting",
        project_id="proj-ruby-halo-pt950",
    )

    # 3. 18K Rose Gold Articulated Figaro Chain + Clasp
    chain_spec = JewelrySpec(
        spec_id="seed_figaro_chain",
        title="18K Rose Gold Articulated Figaro Chain Bracelet/Necklace Segment",
        category=JewelryCategory.CHAIN_NECKLACE,
        primary_metal_id="gold_18k_rose",
        finish_id="mirror_polished",
        chain_style="figaro",
        chain_link_count=12,
        chain_wire_diameter_mm=1.25,
        chain_link_length_mm=6.60,
    )
    pm.create_project(
        name="18K Rose Gold Articulated Figaro Chain",
        initial_spec=chain_spec,
        manufacturing_profile_id="traditional_lost_wax_gold_silver",
        project_id="proj-figaro-chain-18k",
    )


@app.on_event("startup")
def on_startup() -> None:
    _seed_starter_projects_if_empty()


@app.get("/", response_class=HTMLResponse)
def serve_index() -> HTMLResponse:
    html_path = STATIC_DIR / "index.html"
    return HTMLResponse(html_path.read_text(encoding="utf-8"))


@app.get("/api/health")
def health_check() -> dict[str, Any]:
    return {
        "status": "ok",
        "agent_id": __agent_id__,
        "version": __version__,
        "cad_kernels": "OpenCascade 8.0.1 (build123d) + Manifold3D 3.5.5",
        "fea_solver": "TetGen 0.8.4 + scikit-fem 12.0.2",
        "material_db_version": MATERIAL_DB_VERSION,
        "project_count": len(pm.list_projects()),
    }


@app.get("/api/catalog")
def get_catalog() -> dict[str, Any]:
    cat = export_catalog_dict()
    cat["categories"] = [c.value for c in JewelryCategory]
    cat["shank_profiles"] = [p.value for p in ShankProfile]
    cat["gem_cuts"] = [g.value for g in GemCut]
    cat["manufacturing_profiles"] = {
        k: {
            "profile_id": v.profile_id,
            "name": v.name,
            "process_type": v.process_type,
            "machine_and_material": v.machine_and_material,
            "min_wall_thickness_mm": v.min_wall_thickness_mm,
            "min_prong_diameter_mm": v.min_prong_diameter_mm,
            "min_filigree_wire_mm": v.min_filigree_wire_mm,
            "profile_verified": v.profile_verified,
            "source_citation": v.source_citation,
        }
        for k, v in MANUFACTURING_PROFILES.items()
    }
    return cat


@app.get("/api/projects")
def list_all_projects() -> dict[str, Any]:
    _seed_starter_projects_if_empty()
    projs = pm.list_projects()
    projs.sort(key=lambda p: (0 if p["project_id"] == "proj-solitaire-18k" else 1, p["project_id"]))
    return {"projects": projs}


class CreateProjectRequest(BaseModel):
    name: str
    spec: JewelrySpec | None = None
    manufacturing_profile_id: str = "formlabs_castable_wax_40_sla"


@app.post("/api/projects")
def create_new_project(req: CreateProjectRequest) -> dict[str, Any]:
    spec = req.spec or JewelrySpec(spec_id="new_spec", title=req.name)
    rec = pm.create_project(
        name=req.name,
        initial_spec=spec,
        manufacturing_profile_id=req.manufacturing_profile_id,
    )
    return rec.model_dump(mode="json")


@app.get("/api/projects/{project_id}")
def get_project_detail(project_id: str) -> dict[str, Any]:
    try:
        rec = pm.load_project(project_id)
        return rec.model_dump(mode="json")
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


class BuildVersionRequest(BaseModel):
    spec: JewelrySpec
    change_summary: str = "Updated parametric CAD design"
    manufacturing_profile_id: str = "formlabs_castable_wax_40_sla"
    auto_repair: bool = True


@app.post("/api/projects/{project_id}/build")
def build_project_version(project_id: str, req: BuildVersionRequest) -> dict[str, Any]:
    try:
        rec = pm.build_new_version(
            project_id=project_id,
            spec=req.spec,
            change_summary=req.change_summary,
            manufacturing_profile_id=req.manufacturing_profile_id,
            auto_repair=req.auto_repair,
        )
        return rec.model_dump(mode="json")
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/projects/{project_id}/upload-photos")
async def upload_and_reconstruct_photos(
    project_id: str,
    files: list[UploadFile] = File(...),
    view_roles: str = Form(default="front,side,top"),
    known_ring_size_us: float | None = Form(default=None),
    known_inner_diameter_mm: float | None = Form(default=None),
    known_center_stone_mm: float | None = Form(default=None),
    category_override: str | None = Form(default=None),
    manufacturing_profile_id: str = Form(default="formlabs_castable_wax_40_sla"),
) -> dict[str, Any]:
    try:
        roles = [r.strip() for r in view_roles.split(",") if r.strip()]
        saved_paths: list[Path] = []
        with tempfile.TemporaryDirectory() as tmpd:
            for idx, uf in enumerate(files):
                role = roles[idx] if idx < len(roles) else f"view_{idx + 1}"
                suffix = Path(uf.filename or "photo.png").suffix.lower() or ".png"
                tmp_p = Path(tmpd) / f"upload_{idx}{suffix}"
                content = await uf.read()
                tmp_p.write_bytes(content)
                meta = pm.attach_reference_image(project_id, tmp_p, view_role=role)
                saved_paths.append(Path(meta["stored_path"]))

        cat_enum = JewelryCategory(category_override) if category_override else None
        spec, recon_summary = reconstruct_spec_from_images(
            image_paths=saved_paths,
            view_roles=roles[: len(saved_paths)],
            known_ring_size_us=known_ring_size_us,
            known_inner_diameter_mm=known_inner_diameter_mm,
            known_center_stone_mm=known_center_stone_mm,
            category_override=cat_enum,
            spec_id=f"{project_id}_recon",
        )
        rec = pm.build_new_version(
            project_id=project_id,
            spec=spec,
            change_summary=f"Image-to-3D reconstruction ({recon_summary['mode']}, {len(saved_paths)} view(s))",
            manufacturing_profile_id=manufacturing_profile_id,
        )
        return {"project": rec.model_dump(mode="json"), "reconstruction_analysis": recon_summary}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/projects/{project_id}/reconstruct-sample")
def reconstruct_from_builtin_sample(
    project_id: str,
    multiview: bool = True,
    calibrated: bool = True,
) -> dict[str, Any]:
    sample_dir = Path("implementations/agent-01/sample_inputs")
    front_p = sample_dir / "sample_solitaire_front.png"
    side_p = sample_dir / "sample_solitaire_side.png"
    if not front_p.exists():
        _seed_starter_projects_if_empty()
    imgs = [front_p, side_p] if (multiview and side_p.exists()) else [front_p]
    roles = ["front", "side"][: len(imgs)]
    for p, r in zip(imgs, roles):
        pm.attach_reference_image(project_id, p, view_role=r)
    spec, recon_summary = reconstruct_spec_from_images(
        image_paths=imgs,
        view_roles=roles,
        known_ring_size_us=7.0 if calibrated else None,
        spec_id=f"{project_id}_sample_recon",
    )
    rec = pm.build_new_version(
        project_id=project_id,
        spec=spec,
        change_summary=f"Calibrated={calibrated} {recon_summary['mode']} from reference photo(s)",
    )
    return {"project": rec.model_dump(mode="json"), "reconstruction_analysis": recon_summary}


@app.get("/api/ring-size/convert")
def api_convert_ring_size(value: str = "7", system: str = "US") -> dict[str, Any]:
    try:
        val_parsed: float | str = value if system.upper() == "UK" else float(value)
        return convert_ring_size(val_parsed, system)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


class ResizeRingRequest(BaseModel):
    target_value: float | str
    target_system: str = "US"
    manufacturing_profile_id: str = "formlabs_castable_wax_40_sla"


@app.post("/api/projects/{project_id}/resize")
def api_resize_ring(project_id: str, req: ResizeRingRequest) -> dict[str, Any]:
    try:
        rec = pm.load_project(project_id)
        cur_spec = rec.versions[-1].spec
        resized_spec, resize_report = create_resized_spec(
            cur_spec, req.target_value, req.target_system
        )
        updated_rec = pm.build_new_version(
            project_id=project_id,
            spec=resized_spec,
            change_summary=f"Non-uniform parametric ring resize -> {req.target_system} {req.target_value} ({resize_report['target']['inner_diameter_mm']} mm)",
            manufacturing_profile_id=req.manufacturing_profile_id,
        )
        return {"project": updated_rec.model_dump(mode="json"), "resize_report": resize_report}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


class SizeFamilyRequest(BaseModel):
    us_sizes: list[float] = [5.0, 6.0, 7.0, 8.0, 9.0, 10.0]


@app.post("/api/projects/{project_id}/size-family")
def api_generate_size_family(project_id: str, req: SizeFamilyRequest) -> dict[str, Any]:
    """Generate and dimensionally verify a complete family of ring sizes from one design without uniform scaling."""
    rec = pm.load_project(project_id)
    base_spec = rec.versions[-1].spec
    family_rows: list[dict[str, Any]] = []
    for sz in req.us_sizes[:10]:
        rspec, rep = create_resized_spec(base_spec, sz, "US")
        asm = build_jewelry_assembly(rspec)
        shank = asm.get_component("ring_shank") or asm.components[0]
        measured_bore = measure_mesh_inner_bore_diameter_mm(shank.mesh)
        gem_comps = asm.gem_components()
        gem_vol = round(sum(float(g.mesh.volume) for g in gem_comps), 4)
        metal_vol = round(sum(float(m.mesh.volume) for m in asm.metal_components()), 3)
        family_rows.append(
            {
                "us_size": sz,
                "uk_size": rep["target"]["uk_size"],
                "eu_iso": rep["target"]["eu_iso_8653"],
                "target_bore_mm": rep["target"]["inner_diameter_mm"],
                "measured_bore_mm": measured_bore,
                "bore_error_mm": round(abs(measured_bore - rep["target"]["inner_diameter_mm"]), 4),
                "metal_volume_mm3": metal_vol,
                "gemstone_volume_mm3_invariant": gem_vol,
                "watertight": all(c.mesh.is_watertight for c in asm.components),
            }
        )
    return {"project_id": project_id, "size_family": family_rows}


class HumanSignoffRequest(BaseModel):
    version: int
    reviewer_name: str
    reviewer_qualification: str
    approved: bool = True
    review_notes: str = ""


@app.post("/api/projects/{project_id}/signoff")
def api_human_signoff(project_id: str, req: HumanSignoffRequest) -> dict[str, Any]:
    try:
        rec = pm.record_human_signoff(
            project_id=project_id,
            version=req.version,
            reviewer_name=req.reviewer_name,
            reviewer_qualification=req.reviewer_qualification,
            approved=req.approved,
            review_notes=req.review_notes,
        )
        return rec.model_dump(mode="json")
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/projects/{project_id}/compare")
def api_compare_versions(project_id: str, v_a: int = 1, v_b: int = 2) -> dict[str, Any]:
    try:
        return pm.compare_versions(project_id, v_a, v_b)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/projects/{project_id}/export")
def api_export_deliverables(project_id: str, version: int | None = None) -> dict[str, Any]:
    try:
        res = pm.export_version_deliverables(project_id, version=version)
        rec = pm.load_project(project_id)
        ver = version or rec.current_version
        files_available = sorted(
            p.name
            for p in (RUNTIME_PROJECTS_DIR / project_id / f"v{ver:03d}" / "deliverables").glob("*")
            if p.is_file()
        )
        return {
            "export_result": res,
            "version": ver,
            "download_files": [
                {
                    "filename": fn,
                    "url": f"/api/projects/{project_id}/versions/{ver}/deliverables/{fn}",
                }
                for fn in files_available
            ],
        }
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/projects/{project_id}/versions/{version}/preview.glb")
def serve_version_glb(project_id: str, version: int) -> FileResponse:
    p = RUNTIME_PROJECTS_DIR / project_id / f"v{version:03d}" / "preview.glb"
    if not p.exists():
        raise HTTPException(status_code=404, detail="preview.glb not found")
    return FileResponse(p, media_type="model/gltf-binary", filename=f"{project_id}_v{version}.glb")


@app.get("/api/projects/{project_id}/versions/{version}/inspection_sheet.png")
def serve_version_inspection_png(project_id: str, version: int) -> FileResponse:
    p = RUNTIME_PROJECTS_DIR / project_id / f"v{version:03d}" / "inspection_sheet.png"
    if not p.exists():
        raise HTTPException(status_code=404, detail="inspection_sheet.png not found")
    return FileResponse(p, media_type="image/png")


@app.get("/api/projects/{project_id}/versions/{version}/deliverables/{filename}")
def serve_deliverable_file(project_id: str, version: int, filename: str) -> FileResponse:
    safe_name = Path(filename).name
    p = RUNTIME_PROJECTS_DIR / project_id / f"v{version:03d}" / "deliverables" / safe_name
    if not p.exists():
        raise HTTPException(status_code=404, detail=f"Deliverable '{safe_name}' not found")
    return FileResponse(p, filename=safe_name)


@app.post("/api/import-convert")
async def convert_uploaded_cad_to_glb(file: UploadFile = File(...)) -> FileResponse:
    """Convert uploaded STEP (.step/.stp) or 3MF/STL/OBJ to GLB via OpenCascade/Trimesh for WebGL inspection."""
    ext = Path(file.filename or "model.step").suffix.lower()
    tmp_dir = Path(tempfile.mkdtemp(prefix="jf_conv_"))
    in_path = tmp_dir / f"input{ext}"
    out_glb = tmp_dir / "converted.glb"
    in_path.write_bytes(await file.read())

    if ext in (".step", ".stp"):
        shape = bd.import_step(str(in_path))
        stl_tmp = tmp_dir / "tess.stl"
        bd.export_stl(shape, str(stl_tmp), tolerance=0.01, angular_tolerance=0.1)
        tm = trimesh.load(str(stl_tmp), file_type="stl")
        tm.export(str(out_glb), file_type="glb")
    else:
        tm = trimesh.load(str(in_path))
        tm.export(str(out_glb), file_type="glb")

    return FileResponse(out_glb, media_type="model/gltf-binary", filename="converted_preview.glb")
