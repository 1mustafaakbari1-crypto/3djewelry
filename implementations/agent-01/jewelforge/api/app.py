"""FastAPI Backend & Static Frontend Server for JewelForge Industrial (agent-01)."""

from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

import trimesh
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .. import __agent_id__, __version__
from ..cad import build_jewelry_assembly
from ..export import export_assembly_bundle
from ..manufacturing import list_manufacturing_profiles, assess_manufacturing
from ..materials import list_materials_summary
from ..models import (
    EngineeringReviewSignOff,
    GemstoneCut,
    JewelryCategory,
    JewelryDesignSpec,
    RingProfile,
)
from ..physics import analyze_mechanics, analyze_optics, analyze_thermal_and_casting
from ..sizing import generate_ring_size_family, get_conversion_table, resize_ring_design, resolve_ring_size
from ..storage import ProjectStore
from ..validation import inspect_mesh, repair_mesh_safely, run_independent_critic
from ..vision import analyze_jewelry_images


BASE_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.environ.get("JEWELFORGE_DATA_DIR", BASE_DIR / "data"))
FRONTEND_DIR = BASE_DIR / "frontend"
THREE_MODULES_DIR = FRONTEND_DIR / "node_modules" / "three"

store = ProjectStore(DATA_DIR)
_BUILD_LOCK = threading.Lock()

app = FastAPI(
    title="JewelForge Industrial API",
    version=__version__,
    description="Jewelry AI Reconstruction, Parametric CAD, Physics, Validation & Manufacturing Platform (agent-01)",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


class CreateProjectRequest(BaseModel):
    name: str = "Untitled Jewelry Project"
    design: Optional[JewelryDesignSpec] = None


class BuildRequest(BaseModel):
    design: JewelryDesignSpec
    manufacturing_profile_id: str = "sla_castable_wax"
    pinch_load_n: float = 25.0
    prong_snag_load_n: float = 10.0
    note: str = "Parametric build"


class ResizeRequest(BaseModel):
    design: JewelryDesignSpec
    target_system: str = "US"
    target_value: str = "8"
    family_values: List[str] = Field(default_factory=lambda: ["5", "6", "7", "8", "9"])
    manufacturing_profile_id: str = "sla_castable_wax"


@app.get("/api/health")
def health() -> Dict[str, Any]:
    return {
        "status": "ok",
        "agent_id": __agent_id__,
        "version": __version__,
        "data_dir": str(DATA_DIR),
        "three_local_available": THREE_MODULES_DIR.exists(),
    }


@app.get("/api/materials")
def api_materials() -> Dict[str, Any]:
    return list_materials_summary()


@app.get("/api/categories")
def api_categories() -> Dict[str, Any]:
    return {
        "categories": [c.value for c in JewelryCategory],
        "gemstone_cuts": [c.value for c in GemstoneCut],
        "ring_profiles": [p.value for p in RingProfile],
        "manufacturing_profiles": list_manufacturing_profiles(),
    }


@app.get("/api/sizing/table")
def api_sizing_table() -> Dict[str, Any]:
    return {"standard": "ISO 8653:2016", "rows": get_conversion_table()}


@app.get("/api/sizing/resolve")
def api_sizing_resolve(system: str = "US", value: str = "7") -> Dict[str, Any]:
    try:
        return resolve_ring_size(system, value).to_dict()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/projects")
def api_list_projects() -> Dict[str, Any]:
    return {"projects": store.list_projects()}


@app.post("/api/projects")
def api_create_project(req: CreateProjectRequest) -> Dict[str, Any]:
    return store.create_project(req.name, req.design)


@app.get("/api/projects/{project_id}")
def api_get_project(project_id: str) -> Dict[str, Any]:
    try:
        return store.get_project(project_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/projects/{project_id}/versions/{version}")
def api_get_version(project_id: str, version: int) -> Dict[str, Any]:
    try:
        return store.get_version(project_id, version)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/projects/{project_id}/upload-photo")
async def api_upload_photo(
    project_id: str,
    files: List[UploadFile] = File(...),
    known_ring_size_us: Optional[float] = Form(None),
    known_outer_width_mm: Optional[float] = Form(None),
    known_stone_diameter_mm: Optional[float] = Form(None),
    category_override: Optional[str] = Form(None),
) -> Dict[str, Any]:
    try:
        store.get_project(project_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    upload_dir = store.get_upload_dir(project_id)
    upload_dir.mkdir(parents=True, exist_ok=True)
    saved_paths: List[Path] = []
    allowed_ext = {".jpg", ".jpeg", ".png", ".webp"}

    for f in files:
        ext = Path(f.filename or "photo.png").suffix.lower()
        if ext not in allowed_ext:
            raise HTTPException(status_code=400, detail=f"Unsupported image extension '{ext}'. Allowed: {sorted(allowed_ext)}")
        safe_name = Path(f.filename or "photo.png").name
        dest = upload_dir / safe_name
        content = await f.read()
        if len(content) > 20 * 1024 * 1024:
            raise HTTPException(status_code=400, detail="Uploaded file exceeds 20 MB limit")
        dest.write_bytes(content)
        saved_paths.append(dest)

    analysis = analyze_jewelry_images(
        saved_paths,
        known_ring_size_us=known_ring_size_us,
        known_outer_width_mm=known_outer_width_mm,
        known_stone_diameter_mm=known_stone_diameter_mm,
        user_category_override=category_override or None,
    )
    analysis_dict = analysis.to_dict()
    store.record_upload(project_id, saved_paths[0].name, analysis_dict)
    return {"analysis": analysis_dict, "uploaded_files": [p.name for p in saved_paths]}


def _run_full_pipeline_for_design(
    project_id: str,
    design: JewelryDesignSpec,
    manufacturing_profile_id: str,
    pinch_load_n: float = 25.0,
    prong_snag_load_n: float = 10.0,
    note: str = "Build",
) -> Dict[str, Any]:
    with _BUILD_LOCK:
        return _run_full_pipeline_unlocked(
            project_id,
            design,
            manufacturing_profile_id,
            pinch_load_n=pinch_load_n,
            prong_snag_load_n=prong_snag_load_n,
            note=note,
        )


def _run_full_pipeline_unlocked(
    project_id: str,
    design: JewelryDesignSpec,
    manufacturing_profile_id: str,
    pinch_load_n: float = 25.0,
    prong_snag_load_n: float = 10.0,
    note: str = "Build",
) -> Dict[str, Any]:
    meta = store.get_project(project_id)
    next_ver = len(meta["versions"]) + 1
    export_dir = store.get_export_dir(project_id, next_ver)

    asm = build_jewelry_assembly(design)

    # Run independent geometry inspection on metal mesh (or combined mesh)
    inspect_target = asm.combined_metal_mesh or asm.combined_all_mesh
    validation = inspect_mesh(
        inspect_target,
        source_file=f"v{next_ver}_in_memory_metal",
        expected_body_count=inspect_target.body_count,
    )

    # Independent critic loop (disk STL round-trip + silhouette IoU if photo exists)
    ref_mask = None
    if meta.get("photo_analysis") and meta["photo_analysis"].get("silhouette_mask_128"):
        import numpy as np
        ref_mask = np.asarray(meta["photo_analysis"]["silhouette_mask_128"], dtype=bool)

    critic = run_independent_critic(asm, reference_photo_mask=ref_mask, work_dir=export_dir / "_critic")

    mechanics = analyze_mechanics(asm, pinch_load_n=pinch_load_n, prong_snag_load_n=prong_snag_load_n)
    thermal = analyze_thermal_and_casting(asm)
    optics = analyze_optics(design.metal_id, design.gemstone_id)

    review_obj = EngineeringReviewSignOff(**meta["engineering_review"]) if meta.get("engineering_review") else None
    mfg = assess_manufacturing(asm, validation, profile_id=manufacturing_profile_id, engineering_review=review_obj)

    bundle = export_assembly_bundle(
        asm,
        export_dir,
        base_name=f"{project_id}_v{next_ver}",
        metadata_extra={
            "validation": validation.model_dump(),
            "critic": critic.to_dict(),
            "mechanics": mechanics.to_dict(),
            "thermal_casting": thermal.to_dict(),
            "optics": optics.to_dict(),
            "manufacturing": mfg.model_dump(),
        },
    )

    ver_rec = store.save_version(
        project_id,
        design,
        note=note,
        validation_summary=validation.model_dump(),
        manufacturing_summary=mfg.model_dump(),
        physics_summary={"mechanics": mechanics.to_dict(), "thermal": thermal.to_dict(), "optics": optics.to_dict()},
        export_hashes=bundle["sha256"],
    )

    file_urls = {
        fmt: f"/api/projects/{project_id}/files/v{next_ver}/{Path(fpath).name}"
        for fmt, fpath in bundle["files"].items()
    }

    payload = {
        "project_id": project_id,
        "version": ver_rec["version"],
        "design": design.model_dump(),
        "ring_size": asm.ring_size.to_dict() if asm.ring_size else None,
        "components": [p.spec.model_dump() for p in asm.parts],
        "validation": validation.model_dump(),
        "critic": critic.to_dict(),
        "mechanics": mechanics.to_dict(),
        "thermal_casting": thermal.to_dict(),
        "optics": optics.to_dict(),
        "manufacturing": mfg.model_dump(),
        "exports": {
            "urls": file_urls,
            "sha256": bundle["sha256"],
            "verifications": bundle["verifications"],
            "all_verified": bundle["all_verified"],
        },
    }
    import json as _json
    ver_dir = store._project_dir(project_id) / "versions" / f"v{ver_rec['version']}"
    (ver_dir / "build_payload.json").write_text(_json.dumps(payload), encoding="utf-8")
    return payload


@app.post("/api/projects/{project_id}/build")
def api_build(project_id: str, req: BuildRequest) -> Dict[str, Any]:
    try:
        store.get_project(project_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return _run_full_pipeline_for_design(
        project_id,
        req.design,
        req.manufacturing_profile_id,
        pinch_load_n=req.pinch_load_n,
        prong_snag_load_n=req.prong_snag_load_n,
        note=req.note,
    )


@app.post("/api/projects/{project_id}/resize")
def api_resize(project_id: str, req: ResizeRequest) -> Dict[str, Any]:
    try:
        store.get_project(project_id)
        new_design, _, comp = resize_ring_design(req.design, req.target_system, req.target_value)
        family = generate_ring_size_family(req.design, req.target_system, req.family_values)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    built = _run_full_pipeline_for_design(
        project_id,
        new_design,
        req.manufacturing_profile_id,
        note=f"Non-uniform resize to {req.target_system} {req.target_value}",
    )
    built["resize_comparison"] = comp.to_dict()
    built["size_family"] = family
    return built


@app.post("/api/projects/{project_id}/repair")
def api_repair_latest(project_id: str) -> Dict[str, Any]:
    try:
        meta = store.get_project(project_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    ver = meta["current_version"]
    export_dir = store.get_export_dir(project_id, ver)
    stl_path = export_dir / f"{project_id}_v{ver}.stl"
    if not stl_path.exists():
        raise HTTPException(status_code=400, detail="Build the model before running mesh repair.")

    loaded = trimesh.load(str(stl_path), force="mesh")
    repaired, before, after, repairs = repair_mesh_safely(loaded, expected_body_count=loaded.body_count)
    repaired_path = export_dir / f"{project_id}_v{ver}_repaired.stl"
    repaired.export(str(repaired_path))
    return {
        "version": ver,
        "before": before.model_dump(),
        "after": after.model_dump(),
        "repairs": [r.model_dump() for r in repairs],
        "repaired_stl_url": f"/api/projects/{project_id}/files/v{ver}/{repaired_path.name}",
    }


@app.post("/api/projects/{project_id}/review")
def api_engineering_review(project_id: str, review: EngineeringReviewSignOff) -> Dict[str, Any]:
    try:
        meta = store.record_engineering_review(project_id, review)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"project_id": project_id, "engineering_review": meta["engineering_review"]}


@app.get("/api/projects/{project_id}/latest-build")
def api_get_latest_build(project_id: str) -> Dict[str, Any]:
    import json as _json
    try:
        meta = store.get_project(project_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    for v in range(meta["current_version"], 0, -1):
        bp = store._project_dir(project_id) / "versions" / f"v{v}" / "build_payload.json"
        if bp.exists():
            return _json.loads(bp.read_text(encoding="utf-8"))
    return {"has_build": False, "project_id": project_id}


@app.get("/api/projects/{project_id}/uploads/{filename}")
def api_get_upload_file(project_id: str, filename: str):
    safe_name = Path(filename).name
    fpath = store.get_upload_dir(project_id) / safe_name
    if not fpath.exists() or not fpath.is_file():
        raise HTTPException(status_code=404, detail=f"Upload '{safe_name}' not found")
    return FileResponse(path=fpath, filename=safe_name)


@app.get("/api/projects/{project_id}/files/v{version}/{filename}")
def api_download_file(project_id: str, version: int, filename: str):
    safe_name = Path(filename).name
    fpath = store.get_export_dir(project_id, version) / safe_name
    if not fpath.exists() or not fpath.is_file():
        raise HTTPException(status_code=404, detail=f"File '{safe_name}' not found")
    return FileResponse(path=fpath, filename=safe_name)


# Serve local Three.js modules & frontend assets
if THREE_MODULES_DIR.exists():
    app.mount("/vendor/three", StaticFiles(directory=str(THREE_MODULES_DIR)), name="three_vendor")

if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="frontend_static")


@app.get("/", response_class=HTMLResponse)
def index() -> HTMLResponse:
    idx = FRONTEND_DIR / "index.html"
    if not idx.exists():
        return HTMLResponse("<h1>JewelForge Industrial Frontend Missing</h1>", status_code=404)
    return HTMLResponse(idx.read_text(encoding="utf-8"))
