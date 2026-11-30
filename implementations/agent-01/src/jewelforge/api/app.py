"""FastAPI industrial backend for JewelForge Industrial (agent-01)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .. import __agent_id__, __version__
from ..cad.generators import Assembly, create_default_spec, generate_jewelry_assembly
from ..export.exporters import (
    export_3mf,
    export_complete_package,
    export_glb,
    export_gltf,
    export_obj_mtl,
    export_step_ap214,
    export_stl,
)
from ..manufacturing.profiles import assess_manufacturing, list_manufacturing_profiles
from ..materials import MATERIAL_DB_VERSION, list_all_materials
from ..physics.mechanics import run_full_physics_analysis
from ..reconstruction.image_analyzer import analyze_single_image, reconstruct_spec_from_images
from ..rendering.software_renderer import render_inspection_sheet
from ..schemas import (
    GemstoneCut,
    JewelryArchetype,
    JewelrySpec,
    RingProfile,
    SurfaceFinish,
)
from ..sizing import RING_SIZE_TABLE, generate_size_family, resize_ring_spec, resolve_ring_dimensions
from ..storage.projects import ProjectStore
from ..validation.critic import run_inspection_repair_loop
from ..validation.inspector import validate_assembly


DATA_ROOT = Path(os.environ.get("JEWELFORGE_DATA_DIR", Path(__file__).resolve().parents[3] / "data" / "projects"))
store = ProjectStore(DATA_ROOT)

app = FastAPI(
    title="JewelForge Industrial API (agent-01)",
    version=__version__,
    description="Production-oriented Jewelry AI Reconstruction, Parametric CAD, PBR Rendering, Physics & Manufacturing Platform.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Request DTOs
# ---------------------------------------------------------------------------

class CreateProjectRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    notes: str = ""
    initial_archetype: Optional[JewelryArchetype] = None


class GenerateModelRequest(BaseModel):
    archetype: Optional[JewelryArchetype] = None
    spec: Optional[JewelrySpec] = None
    label: str = "Parametric CAD Build"
    manufacturing_profile_id: str = "formlabs_castable_wax_40"
    render_inspection: bool = True


class ResizeRequest(BaseModel):
    version_id: str = "latest"
    target_standard: str = "US"  # US, UK, EU, DIAMETER_MM, CIRCUMFERENCE_MM
    target_value: str = "8"
    manufacturing_profile_id: str = "formlabs_castable_wax_40"


class SizeFamilyRequest(BaseModel):
    version_id: str = "latest"
    standard: str = "US"
    sizes: List[str] = Field(default_factory=lambda: ["5", "6", "7", "8", "9"])
    manufacturing_profile_id: str = "formlabs_castable_wax_40"


class ReconstructRequest(BaseModel):
    archetype_override: Optional[str] = None
    known_ring_size_standard: Optional[str] = None
    known_ring_size_value: Optional[str] = None
    known_outer_width_mm: Optional[float] = None
    known_stone_diameter_mm: Optional[float] = None
    metal_override: Optional[str] = None
    gem_override: Optional[str] = None
    manufacturing_profile_id: str = "formlabs_castable_wax_40"


class RepairRequest(BaseModel):
    version_id: str = "latest"
    manufacturing_profile_id: str = "formlabs_castable_wax_40"


class ExportRequest(BaseModel):
    include_step: bool = True
    manufacturing_profile_id: str = "formlabs_castable_wax_40"


# ---------------------------------------------------------------------------
# Internal Pipeline Runner
# ---------------------------------------------------------------------------

def _execute_and_store_version(
    project_id: str,
    spec: JewelrySpec,
    label: str,
    manufacturing_profile_id: str = "formlabs_castable_wax_40",
    render_inspection: bool = True,
    reconstruction_report: Optional[Dict[str, Any]] = None,
    run_repair: bool = False,
) -> Dict[str, Any]:
    proj = store.get_project(project_id)
    next_vid = f"v{len(proj['versions']) + 1:03d}"
    vdir = store.version_dir(project_id, next_vid)

    asm: Assembly = generate_jewelry_assembly(spec)
    repairs_dicts: List[Dict] = []

    if run_repair:
        asm, val, critic_hist = run_inspection_repair_loop(
            asm, output_dir=vdir, max_iterations=2, render_sheets=render_inspection
        )
        for ch in critic_hist:
            for r in ch.repairs_applied:
                repairs_dicts.append(r.model_dump())
    else:
        val = validate_assembly(asm)

    phys = run_full_physics_analysis(asm)
    mfg = assess_manufacturing(asm, val, profile_id=manufacturing_profile_id)

    # Always export canonical GLB for live Three.js web viewer
    glb_path = vdir / "model.glb"
    glb_ver = export_glb(asm, glb_path)
    artifacts: Dict[str, str] = {"glb": str(glb_path)}

    if render_inspection:
        sheet_path = vdir / "inspection.png"
        render_inspection_sheet(asm, sheet_path, tile_size=260)
        artifacts["inspection_png"] = str(sheet_path)

    version_entry = store.add_version(
        project_id=project_id,
        label=label,
        spec_dict=asm.spec.model_dump(),
        validation_dict=val.model_dump(),
        physics_dict=phys.model_dump(),
        manufacturing_dict=mfg.model_dump(),
        repairs_list=repairs_dicts,
        artifacts=artifacts,
        reconstruction_report=reconstruction_report,
    )
    version_entry["glb_verification"] = glb_ver.model_dump()
    return version_entry


def _rebuild_assembly_from_version(project_id: str, version_id: str) -> tuple[Dict, Assembly]:
    ver = store.get_version(project_id, version_id)
    spec = JewelrySpec.model_validate(ver["spec"])
    asm = generate_jewelry_assembly(spec)
    return ver, asm


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.get("/api/health")
def health() -> Dict[str, Any]:
    return {
        "status": "ok",
        "platform": "JewelForge Industrial",
        "agent_id": __agent_id__,
        "version": __version__,
        "cad_kernel": "manifold3d 3.5.5 + trimesh 5.2.2 + lib3mf 2.5.0 + pygltflib 1.16.5",
        "material_db_version": MATERIAL_DB_VERSION,
        "step_export_mode": "ISO-10303-21 FACETED_BREP (pure-Python; OCCT NURBS requires libGL1)",
    }


@app.get("/api/catalog")
def catalog() -> Dict[str, Any]:
    archetypes = []
    for a in JewelryArchetype:
        dspec = create_default_spec(a)
        archetypes.append({
            "id": a.value,
            "name": dspec.name,
            "category": dspec.category.value,
            "default_spec": dspec.model_dump(),
        })
    return {
        "archetypes": archetypes,
        "ring_profiles": [p.value for p in RingProfile],
        "gemstone_cuts": [c.value for c in GemstoneCut],
        "surface_finishes": [f.value for f in SurfaceFinish],
        "materials": list_all_materials(),
        "ring_size_table": [e.to_dict() for e in RING_SIZE_TABLE],
        "manufacturing_profiles": list_manufacturing_profiles(),
    }


@app.get("/api/sizing/convert")
def convert_ring_size(standard: str = "US", value: str = "7") -> Dict[str, Any]:
    try:
        return resolve_ring_dimensions(standard, value)  # type: ignore[arg-type]
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/projects")
def list_projects() -> Dict[str, Any]:
    projects = store.list_projects()
    # Seed one clean starter solitaire project if store is completely empty so live viewer loads immediately!
    if not projects:
        proj = store.create_project(
            name="Solitaire 18K Diamond Engagement Ring (Demo)",
            notes="Starter parametric assembly seeded automatically for immediate 3D inspection.",
        )
        _execute_and_store_version(
            proj["project_id"],
            create_default_spec(JewelryArchetype.SOLITAIRE_RING),
            label="Initial Parametric 6-Prong Solitaire",
            manufacturing_profile_id="formlabs_castable_wax_40",
            render_inspection=True,
        )
        projects = store.list_projects()
    return {"projects": projects}


@app.post("/api/projects")
def create_project(req: CreateProjectRequest) -> Dict[str, Any]:
    proj = store.create_project(name=req.name, notes=req.notes)
    initial_version = None
    if req.initial_archetype is not None:
        spec = create_default_spec(req.initial_archetype)
        initial_version = _execute_and_store_version(
            proj["project_id"],
            spec,
            label=f"Initial {req.initial_archetype.value}",
            render_inspection=True,
        )
    return {"project": store.get_project(proj["project_id"]), "initial_version": initial_version}


@app.get("/api/projects/{project_id}")
def get_project(project_id: str) -> Dict[str, Any]:
    try:
        return store.get_project(project_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.post("/api/projects/{project_id}/images")
async def upload_project_image(
    project_id: str,
    file: UploadFile = File(...),
    view_hint: str = Form("front"),
) -> Dict[str, Any]:
    try:
        store.get_project(project_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    allowed_ext = {".jpg", ".jpeg", ".png", ".webp"}
    fname = file.filename or "upload.png"
    if Path(fname).suffix.lower() not in allowed_ext:
        raise HTTPException(status_code=400, detail=f"Unsupported image format. Allowed: {sorted(allowed_ext)}")

    raw = await file.read()
    if len(raw) > 15 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Image exceeds 15 MB upload safety limit.")

    record = store.add_reference_image(project_id, fname, view_hint, raw)
    analysis = analyze_single_image(raw, view_hint=view_hint)
    analysis.pop("_mask", None)
    return {"image": record, "analysis": analysis}


@app.post("/api/projects/{project_id}/reconstruct")
def reconstruct_from_project_images(project_id: str, req: ReconstructRequest) -> Dict[str, Any]:
    try:
        proj = store.get_project(project_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    refs = proj.get("reference_images", [])
    if not refs:
        raise HTTPException(status_code=400, detail="Upload at least one reference photograph before reconstructing.")

    images_payload = []
    for r in refs:
        raw = store.storage.get_bytes(r["key"])
        images_payload.append((raw, r.get("view_hint", "front")))

    try:
        spec, recon_report = reconstruct_spec_from_images(
            images_payload,
            archetype_override=req.archetype_override,
            known_ring_size_standard=req.known_ring_size_standard,
            known_ring_size_value=req.known_ring_size_value,
            known_outer_width_mm=req.known_outer_width_mm,
            known_stone_diameter_mm=req.known_stone_diameter_mm,
            metal_override=req.metal_override,
            gem_override=req.gem_override,
        )
        recon_report.pop("_masks", None)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    ver = _execute_and_store_version(
        project_id,
        spec,
        label=f"Photo Reconstruction ({recon_report['views_analyzed']} view(s))",
        manufacturing_profile_id=req.manufacturing_profile_id,
        render_inspection=True,
        reconstruction_report=recon_report,
    )
    return {"version": ver, "reconstruction_report": recon_report}


@app.post("/api/projects/{project_id}/generate")
def generate_model(project_id: str, req: GenerateModelRequest) -> Dict[str, Any]:
    try:
        store.get_project(project_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    if req.spec is not None:
        spec = req.spec
    elif req.archetype is not None:
        spec = create_default_spec(req.archetype)
    else:
        raise HTTPException(status_code=400, detail="Provide either 'spec' or 'archetype'.")

    # Ensure ring inner_diameter_mm stays synchronized if size_standard/value changed
    if spec.ring is not None:
        try:
            dim = resolve_ring_dimensions(spec.ring.size_standard, spec.ring.size_value)  # type: ignore[arg-type]
            spec.ring.inner_diameter_mm = dim["inner_diameter_mm"]
        except Exception:
            pass

    ver = _execute_and_store_version(
        project_id,
        spec,
        label=req.label,
        manufacturing_profile_id=req.manufacturing_profile_id,
        render_inspection=req.render_inspection,
    )
    return {"version": ver}


@app.post("/api/projects/{project_id}/resize")
def resize_project_ring(project_id: str, req: ResizeRequest) -> Dict[str, Any]:
    try:
        ver_cur = store.get_version(project_id, req.version_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    spec = JewelrySpec.model_validate(ver_cur["spec"])
    try:
        resized_spec, resize_report = resize_ring_spec(spec, req.target_standard, req.target_value)  # type: ignore[arg-type]
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    new_ver = _execute_and_store_version(
        project_id,
        resized_spec,
        label=f"Resized {req.target_standard} {req.target_value} (Non-Uniform Parametric)",
        manufacturing_profile_id=req.manufacturing_profile_id,
        render_inspection=True,
    )
    return {"version": new_ver, "resize_report": resize_report}


@app.post("/api/projects/{project_id}/size-family")
def create_ring_size_family(project_id: str, req: SizeFamilyRequest) -> Dict[str, Any]:
    try:
        ver_cur = store.get_version(project_id, req.version_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    spec = JewelrySpec.model_validate(ver_cur["spec"])
    try:
        fam = generate_size_family(spec, req.sizes, standard=req.standard)  # type: ignore[arg-type]
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    results = []
    for fspec, freport in fam:
        asm = generate_jewelry_assembly(fspec)
        val = validate_assembly(asm)
        phys = run_full_physics_analysis(asm)
        results.append({
            "size": fspec.ring.size_value if fspec.ring else None,
            "standard": req.standard,
            "inner_diameter_mm": fspec.ring.inner_diameter_mm if fspec.ring else None,
            "bounding_box_mm": val.bounding_box_mm,
            "metal_mass_g": phys.mass_analysis["metal_mass_g"],
            "gem_carats": phys.mass_analysis["gemstone_total_carats"],
            "is_watertight": val.is_watertight,
            "is_manifold": val.is_manifold,
            "resize_report": freport,
        })
    return {"family_count": len(results), "uniform_scaling_used": False, "variants": results}


@app.post("/api/projects/{project_id}/repair")
def run_project_repair(project_id: str, req: RepairRequest) -> Dict[str, Any]:
    try:
        ver_cur = store.get_version(project_id, req.version_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    spec = JewelrySpec.model_validate(ver_cur["spec"])
    new_ver = _execute_and_store_version(
        project_id,
        spec,
        label=f"Critic QA & Safe Repair (from {ver_cur['version_id']})",
        manufacturing_profile_id=req.manufacturing_profile_id,
        render_inspection=True,
        run_repair=True,
    )
    return {"version": new_ver}


@app.get("/api/projects/{project_id}/versions/{vid_a}/compare/{vid_b}")
def compare_project_versions(project_id: str, vid_a: str, vid_b: str) -> Dict[str, Any]:
    try:
        return store.compare_versions(project_id, vid_a, vid_b)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get("/api/projects/{project_id}/versions/{version_id}/model.glb")
def get_version_glb(project_id: str, version_id: str):
    try:
        ver = store.get_version(project_id, version_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    glb_path = Path(ver["artifacts"]["glb"])
    if not glb_path.exists():
        raise HTTPException(status_code=404, detail="GLB file missing on disk.")
    return FileResponse(str(glb_path), media_type="model/gltf-binary", filename=f"{project_id}_{ver['version_id']}.glb")


@app.get("/api/projects/{project_id}/versions/{version_id}/inspection.png")
def get_version_inspection(project_id: str, version_id: str):
    try:
        ver = store.get_version(project_id, version_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    png_path = Path(ver["artifacts"].get("inspection_png", ""))
    if not png_path.exists():
        raise HTTPException(status_code=404, detail="Inspection sheet not rendered for this version.")
    return FileResponse(str(png_path), media_type="image/png", filename=f"{project_id}_{ver['version_id']}_inspection.png")


@app.post("/api/projects/{project_id}/versions/{version_id}/export")
def export_version_package(project_id: str, version_id: str, req: ExportRequest) -> Dict[str, Any]:
    try:
        ver, asm = _rebuild_assembly_from_version(project_id, version_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    val = validate_assembly(asm)
    phys = run_full_physics_analysis(asm)
    mfg = assess_manufacturing(asm, val, profile_id=req.manufacturing_profile_id)
    exp_dir = store.version_dir(project_id, ver["version_id"]) / "exports"
    render_paths = [ver["artifacts"]["inspection_png"]] if "inspection_png" in ver["artifacts"] else []
    pkg = export_complete_package(
        asm, exp_dir, val, phys, mfg, repairs=[], render_paths=render_paths, include_step=req.include_step
    )
    return pkg


@app.get("/api/projects/{project_id}/versions/{version_id}/download/{fmt}")
def download_format(project_id: str, version_id: str, fmt: str):
    try:
        ver, asm = _rebuild_assembly_from_version(project_id, version_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    exp_dir = store.version_dir(project_id, ver["version_id"]) / "exports"
    exp_dir.mkdir(parents=True, exist_ok=True)
    stem = asm.spec.spec_id
    fmt_l = fmt.lower()

    if fmt_l == "glb":
        p = exp_dir / f"{stem}.glb"
        export_glb(asm, p)
        return FileResponse(str(p), media_type="model/gltf-binary", filename=p.name)
    if fmt_l == "gltf":
        p = exp_dir / f"{stem}.gltf"
        export_gltf(asm, p)
        return FileResponse(str(p), media_type="model/gltf+json", filename=p.name)
    if fmt_l == "stl":
        p = exp_dir / f"{stem}_castable_metal.stl"
        export_stl(asm, p, metal_only=True)
        return FileResponse(str(p), media_type="application/octet-stream", filename=p.name)
    if fmt_l == "3mf":
        p = exp_dir / f"{stem}.3mf"
        export_3mf(asm, p)
        return FileResponse(str(p), media_type="application/vnd.ms-package.3dmanufacturing-3dmodel+xml", filename=p.name)
    if fmt_l == "obj":
        p = exp_dir / f"{stem}.obj"
        export_obj_mtl(asm, p)
        return FileResponse(str(p), media_type="text/plain", filename=p.name)
    if fmt_l == "step":
        p = exp_dir / f"{stem}.step"
        export_step_ap214(asm, p)
        return FileResponse(str(p), media_type="application/step", filename=p.name)
    if fmt_l == "zip":
        val = validate_assembly(asm)
        phys = run_full_physics_analysis(asm)
        mfg = assess_manufacturing(asm, val)
        render_paths = [ver["artifacts"]["inspection_png"]] if "inspection_png" in ver["artifacts"] else []
        pkg = export_complete_package(asm, exp_dir, val, phys, mfg, repairs=[], render_paths=render_paths, include_step=True)
        p = Path(pkg["package_zip_path"])
        return FileResponse(str(p), media_type="application/zip", filename=p.name)

    raise HTTPException(status_code=400, detail=f"Unsupported format '{fmt}'. Use glb, gltf, stl, 3mf, obj, step, or zip.")


# Serve built frontend bundle if present (production single-server mode)
WEB_DIST = Path(__file__).resolve().parents[3] / "web" / "dist"
if WEB_DIST.exists():
    app.mount("/", StaticFiles(directory=str(WEB_DIST), html=True), name="web")
