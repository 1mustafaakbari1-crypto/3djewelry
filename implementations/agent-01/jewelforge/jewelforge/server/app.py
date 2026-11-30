"""JEWELFORGE FastAPI application.

Serves the web UI (static) + JSON API for the full workflow:
project creation → image upload → analysis → model generation →
validation/repair → manufacturing assessment → resize → export.

All geometry work runs in-process (trimesh/manifold3d/cadquery).
Projects persist as versioned JSON + files under ./data/.
"""

from __future__ import annotations

import json
import os
import shutil
import threading
import time
import uuid
from typing import List, Optional

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from jewelforge import __version__, AGENT_ID, PROJECT_NAME

DATA_DIR = os.environ.get("JF_DATA_DIR",
                          os.path.join(os.getcwd(), "data"))
WEB_DIR = os.environ.get("JF_WEB_DIR",
                         os.path.join(os.path.dirname(__file__), "..", "..", "web"))
UPLOAD_DIR = os.path.join(DATA_DIR, "uploads")
PROJECT_DIR = os.path.join(DATA_DIR, "projects")
EXPORT_DIR = os.path.join(DATA_DIR, "exports")
RENDER_DIR = os.path.join(DATA_DIR, "renders")
for d in (UPLOAD_DIR, PROJECT_DIR, EXPORT_DIR, RENDER_DIR):
    os.makedirs(d, exist_ok=True)

app = FastAPI(title=f"{PROJECT_NAME} — {AGENT_ID}",
              version=__version__)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# in-memory assembly cache (meshes are not JSON-serializable)
_ASM_CACHE: dict = {}
_CACHE_LOCK = threading.Lock()


# ---------------------------------------------------------------------------
# models
# ---------------------------------------------------------------------------

class NewProject(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class GenerateBody(BaseModel):
    category: str = "ring"          # ring | band | chain | pendant | earrings | bracelet
    # ring/band
    size_system: str = "us"
    size_value: float = 6.0
    shank_width_mm: float = 2.4
    shank_thickness_mm: float = 1.8
    shank_profile: str = "comfort_fit"
    setting: str = "prong"
    stone_cut: str = "round_brilliant"
    stone_diameter_mm: float = 6.5
    stone_material: str = "diamond"
    prong_count: int = 4
    prong_diameter_mm: float = 0.9
    metal: str = "gold_18k_yellow"
    cathedral: bool = False
    accent_stones: int = 0
    # chain
    chain_style: str = "cable"
    link_count: int = 24
    wire_diameter_mm: float = 0.8
    # pendant
    pendant_shape: str = "disc"
    pendant_size_mm: float = 14.0
    # earrings
    earring_style: str = "hoop"
    # bracelet
    bracelet_style: str = "bangle"
    bracelet_inner_diameter_mm: float = 58.0


class ValidateBody(BaseModel):
    min_wall_mm: Optional[float] = None
    do_repair: bool = True


class ResizeBody(BaseModel):
    size_system: str = "us"
    size_value: float = 7.0


class AnalyzeBody(BaseModel):
    known_length_mm: Optional[float] = None
    reference_box_px: Optional[List[int]] = None  # [x0,y0,x1,y1]


class GenerateResponse(BaseModel):
    project_id: str
    category: str
    components: int
    mesh_summary: dict
    release_gate: int


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def _project_path(pid: str) -> str:
    return os.path.join(PROJECT_DIR, f"{pid}.json")


def _load_rec(pid: str) -> dict:
    p = _project_path(pid)
    if not os.path.exists(p):
        raise HTTPException(404, f"project {pid} not found")
    with open(p) as f:
        return json.load(f)


def _save_rec(rec: dict) -> None:
    rec["updated_at"] = time.time()
    with open(_project_path(rec["project_id"]), "w") as f:
        json.dump(rec, f, indent=2, default=str)


def _build_assembly(body: GenerateBody):
    from jewelforge.cad.jewelry import (BraceletSpec, ChainSpec,
                                        EarringSpec, PendantSpec,
                                        build_bracelet, build_chain,
                                        build_earrings, build_pendant)
    from jewelforge.cad.ring import PlainBandSpec, SolitaireSpec, \
        build_plain_band, build_solitaire

    if body.category == "ring":
        return build_solitaire(SolitaireSpec(
            size_system=body.size_system, size_value=body.size_value,
            shank_width_mm=body.shank_width_mm,
            shank_thickness_mm=body.shank_thickness_mm,
            shank_profile=body.shank_profile,
            setting=body.setting,
            stone_cut=body.stone_cut,
            stone_diameter_mm=body.stone_diameter_mm,
            stone_material=body.stone_material,
            prong_count=body.prong_count,
            prong_diameter_mm=body.prong_diameter_mm,
            metal=body.metal, cathedral=body.cathedral,
            accent_stones=body.accent_stones,
            name="Solitaire Ring"))
    if body.category == "band":
        return build_plain_band(PlainBandSpec(
            size_system=body.size_system, size_value=body.size_value,
            width_mm=body.shank_width_mm,
            thickness_mm=body.shank_thickness_mm,
            shank_profile=body.shank_profile,
            metal=body.metal, name="Plain Band"))
    if body.category == "chain":
        return build_chain(ChainSpec(
            style=body.chain_style, link_count=body.link_count,
            wire_diameter_mm=body.wire_diameter_mm, metal=body.metal))
    if body.category == "pendant":
        return build_pendant(PendantSpec(
            shape=body.pendant_shape, size_mm=body.pendant_size_mm,
            metal=body.metal,
            gem=body.stone_cut if body.stone_diameter_mm > 0 else None,
            gem_diameter_mm=body.stone_diameter_mm,
            gem_material=body.stone_material))
    if body.category == "earrings":
        return build_earrings(EarringSpec(
            style=body.earring_style,
            gem=body.stone_cut, gem_diameter_mm=body.stone_diameter_mm,
            gem_material=body.stone_material, metal=body.metal))
    if body.category == "bracelet":
        return build_bracelet(BraceletSpec(
            style=body.bracelet_style,
            inner_diameter_mm=body.bracelet_inner_diameter_mm,
            metal=body.metal))
    raise HTTPException(400, f"unknown category '{body.category}'")


def _combined(asm):
    meshes = [c.mesh for c in asm.components.values()
              if c.mesh is not None and len(c.mesh.faces)]
    if not meshes:
        raise HTTPException(400, "assembly has no meshes")
    from jewelforge.core.mesh import boolean_union
    if len(meshes) == 1:
        return meshes[0]
    return boolean_union(meshes)


# ---------------------------------------------------------------------------
# routes
# ---------------------------------------------------------------------------

@app.get("/api/health")
def health():
    return {"status": "ok", "version": __version__,
            "agent": AGENT_ID, "project": PROJECT_NAME}


@app.get("/api/materials")
def materials():
    from jewelforge.materials import list_gems, list_metals, DB_VERSION
    return {"metals": list_metals(), "gemstones": list_gems(),
            "db_version": DB_VERSION}


@app.get("/api/sizes")
def sizes():
    from jewelforge.sizing.standards import conversion_table
    return {"table": conversion_table(),
            "source": "published ring size charts (MEASURED), "
                      "see jewelforge/sizing/standards.py"}


@app.get("/api/profiles")
def profiles():
    from jewelforge.manufacturing import list_profiles, PROFILES
    return {"profiles": list_profiles(),
            "detail": {k: v.to_dict() for k, v in PROFILES.items()}}


@app.get("/api/cuts")
def cuts():
    from jewelforge.materials import CUTS
    return {"cuts": CUTS}


@app.post("/api/projects")
def create_project(body: NewProject):
    from jewelforge.pipeline import ProjectRecord, new_project_id
    now = time.time()
    rec = ProjectRecord(project_id=new_project_id(), name=body.name,
                        created_at=now, updated_at=now,
                        engine_versions={"jewelforge": __version__})
    _save_rec(rec.to_dict())
    return {"project_id": rec.project_id, "name": rec.name}


@app.get("/api/projects")
def list_projects():
    out = []
    for fn in sorted(os.listdir(PROJECT_DIR)):
        if not fn.endswith(".json"):
            continue
        with open(os.path.join(PROJECT_DIR, fn)) as f:
            r = json.load(f)
        out.append({"project_id": r["project_id"], "name": r["name"],
                    "version": r.get("version", 1),
                    "release_gate": r.get("release_gate", 0),
                    "approval_status": r.get("approval_status", "draft"),
                    "updated_at": r.get("updated_at")})
    return {"projects": out}


@app.get("/api/projects/{pid}")
def get_project(pid: str):
    return _load_rec(pid)


@app.delete("/api/projects/{pid}")
def delete_project(pid: str):
    p = _project_path(pid)
    if not os.path.exists(p):
        raise HTTPException(404, "not found")
    os.remove(p)
    with _CACHE_LOCK:
        _ASM_CACHE.pop(pid, None)
    return {"deleted": pid}


@app.post("/api/projects/{pid}/images")
async def upload_image(pid: str, file: UploadFile = File(...)):
    rec = _load_rec(pid)
    ext = os.path.splitext(file.filename or "img.png")[1].lower()
    if ext not in (".png", ".jpg", ".jpeg", ".webp"):
        raise HTTPException(400, "only JPEG/PNG/WebP allowed")
    dest = os.path.join(UPLOAD_DIR, f"{pid}_{uuid.uuid4().hex[:8]}{ext}")
    with open(dest, "wb") as f:
        shutil.copyfileobj(file.file, f)
    # basic validation: open with PIL
    try:
        from PIL import Image
        with Image.open(dest) as im:
            im.verify()
    except Exception:
        os.remove(dest)
        raise HTTPException(400, "corrupt image file")
    entry = {"path": dest, "filename": file.filename,
             "uploaded_at": time.time()}
    rec.setdefault("images", []).append(entry)
    _save_rec(rec)
    return {"uploaded": entry}


@app.post("/api/projects/{pid}/analyze")
def analyze(pid: str, body: AnalyzeBody):
    from jewelforge.reconstruction import analyze_image
    rec = _load_rec(pid)
    imgs = rec.get("images", [])
    if not imgs:
        raise HTTPException(400, "no images uploaded")
    results = []
    for im in imgs:
        r = analyze_image(
            im["path"],
            known_length_mm=body.known_length_mm,
            reference_box_px=tuple(body.reference_box_px)
            if body.reference_box_px else None)
        results.append(r.to_dict())
    rec["image_analysis"] = results
    _save_rec(rec)
    return {"analysis": results}


@app.post("/api/projects/{pid}/generate", response_model=GenerateResponse)
def generate(pid: str, body: GenerateBody):
    rec = _load_rec(pid)
    asm = _build_assembly(body)
    with _CACHE_LOCK:
        _ASM_CACHE[pid] = asm
    from jewelforge.pipeline import build_project_record, finalize_gate
    # merge into existing record (preserve images/analysis)
    new_rec = build_project_record(rec["name"], asm,
                                   image_records=rec.get("images", []),
                                   image_analysis=rec.get("image_analysis", []),
                                   parameters=body.model_dump())
    new_rec.project_id = pid
    new_rec.created_at = rec.get("created_at", new_rec.created_at)
    new_rec.version = rec.get("version", 1) + 1
    # carry resize history
    new_rec.resize_history = rec.get("resize_history", [])
    finalize_gate(new_rec)
    rec_out = new_rec.to_dict()
    # persist the parametric spec for B-rep STEP rebuild + resize fidelity
    spec = dict(body.model_dump())
    # inner diameter from the chosen size (same table the builder used)
    try:
        from jewelforge.sizing.standards import resolve
        st = resolve(body.size_system, body.size_value)
        spec["inner_diameter_mm"] = st.diameter_mm if st else 17.0
    except Exception:
        spec["inner_diameter_mm"] = 17.0
    rec_out["spec"] = spec
    rec_out["category"] = body.category
    _save_rec(rec_out)
    mesh = _combined(asm)
    from jewelforge.core.mesh import stats as mesh_stats
    return GenerateResponse(
        project_id=pid, category=body.category,
        components=len(asm.components),
        mesh_summary=mesh_stats(mesh).to_dict(),
        release_gate=new_rec.release_gate)


@app.post("/api/projects/{pid}/validate")
def validate(pid: str, body: ValidateBody):
    rec = _load_rec(pid)
    with _CACHE_LOCK:
        asm = _ASM_CACHE.get(pid)
    if asm is None:
        raise HTTPException(409, "assembly not in cache — regenerate "
                                 "(meshes are not persisted in JSON)")
    from jewelforge.pipeline import finalize_gate, run_validation_stage
    mesh = _combined(asm)
    prong_d = [c.dimensions.diameter_mm for c in asm.components.values()
               if c.type.value == "prong" and c.dimensions.diameter_mm]
    # per-component validation: each component must be a single valid solid
    per = {}
    all_ok = True
    for c in asm.components.values():
        if c.mesh is None:
            continue
        r, fixed = run_validation_stage(
            c.mesh, min_wall_mm=body.min_wall_mm, do_repair=body.do_repair)
        per[c.id] = {"name": c.name, **r}
        all_ok = all_ok and bool(r.get("passed"))
        if r.get("repaired_mesh_changed"):
            c.mesh = fixed
    # combined assembly: multi-material by design (metal + stones are
    # intentionally separate bodies; stone↔metal grip is setting contact,
    # not self-intersection) — validated with multi-body expectations.
    # Structural single-body check applies to the METAL union (the pattern
    # that gets cast/printed).
    from jewelforge.materials import GEMS as _G
    metal_meshes = [c.mesh for c in asm.components.values()
                    if c.mesh is not None and c.material not in _G]
    if metal_meshes:
        from jewelforge.core.mesh import boolean_union
        metal_union = (metal_meshes[0] if len(metal_meshes) == 1
                       else boolean_union(metal_meshes))
        r_metal, fixed_metal = run_validation_stage(
            metal_union, min_wall_mm=body.min_wall_mm,
            do_repair=body.do_repair)
        if r_metal.get("repaired_mesh_changed"):
            # propagate fixed metal back is non-trivial; record only
            r_metal["note"] = "repair applied to metal union copy"
    else:
        r_metal = {"passed": all_ok}
    combined = _combined(asm)
    from jewelforge.validation import validate_mesh as _vm
    r_comb = _vm(combined, min_wall_mm=body.min_wall_mm,
                 expect_single_component=False,
                 check_self_intersection=False).to_dict()
    # assembly passes when every component passes AND metal union passes
    passed = all_ok and bool(r_metal.get("passed"))
    rec["validation"] = {"per_component": per,
                         "metal_union": r_metal,
                         "combined": {"final": r_comb, "passed": passed},
                         "passed": passed}
    rec["repair_log"] = r.get("repair")
    finalize_gate(rec)
    _save_rec(rec)
    return rec["validation"]


@app.post("/api/projects/{pid}/manufacturing")
def manufacturing(pid: str):
    from jewelforge.manufacturing import assessment_for_all_profiles
    rec = _load_rec(pid)
    with _CACHE_LOCK:
        asm = _ASM_CACHE.get(pid)
    if asm is None:
        raise HTTPException(409, "assembly not in cache — regenerate")
    mesh = _combined(asm)
    prong_d = [c.dimensions.diameter_mm for c in asm.components.values()
               if c.type.value == "prong" and c.dimensions.diameter_mm]
    mfg = assessment_for_all_profiles(mesh, prong_diameters=prong_d or None)
    rec["manufacturing"] = mfg
    from jewelforge.pipeline import finalize_gate
    finalize_gate(rec)
    _save_rec(rec)
    return mfg


@app.post("/api/projects/{pid}/physics")
def physics(pid: str):
    from jewelforge.physics import (component_collisions,
                                    compute_mass_properties)
    rec = _load_rec(pid)
    with _CACHE_LOCK:
        asm = _ASM_CACHE.get(pid)
    if asm is None:
        raise HTTPException(409, "assembly not in cache — regenerate")
    out = {"mass_properties": compute_mass_properties(asm).to_dict(),
           "collisions": component_collisions(asm)}
    rec["physics"] = out
    _save_rec(rec)
    return out


@app.post("/api/projects/{pid}/resize")
def resize(pid: str, body: ResizeBody):
    from jewelforge.sizing.resize import resize_plain_band, resize_solitaire
    from jewelforge.cad.ring import PlainBandSpec, SolitaireSpec
    from jewelforge.pipeline import finalize_gate
    rec = _load_rec(pid)
    params = rec.get("parameters", {}) or {}
    cat = params.get("category", "ring")
    # rebuild spec from stored params
    if cat == "band":
        spec = PlainBandSpec(
            size_system=params.get("size_system", "us"),
            size_value=params.get("size_value", 7.0),
            width_mm=params.get("shank_width_mm", 4.0),
            thickness_mm=params.get("shank_thickness_mm", 1.8),
            shank_profile=params.get("shank_profile", "comfort_fit"),
            metal=params.get("metal", "gold_18k_yellow"))
        asm2, result = resize_plain_band(
            Assembly_tmp(), spec, body.size_system, body.size_value)
    else:
        spec = SolitaireSpec(
            size_system=params.get("size_system", "us"),
            size_value=params.get("size_value", 6.0),
            shank_width_mm=params.get("shank_width_mm", 2.4),
            shank_thickness_mm=params.get("shank_thickness_mm", 1.8),
            shank_profile=params.get("shank_profile", "comfort_fit"),
            setting=params.get("setting", "prong"),
            stone_cut=params.get("stone_cut", "round_brilliant"),
            stone_diameter_mm=params.get("stone_diameter_mm", 6.5),
            stone_material=params.get("stone_material", "diamond"),
            prong_count=params.get("prong_count", 4),
            prong_diameter_mm=params.get("prong_diameter_mm", 0.9),
            metal=params.get("metal", "gold_18k_yellow"),
            cathedral=params.get("cathedral", False),
            accent_stones=params.get("accent_stones", 0))
        asm2, result = resize_solitaire(
            Assembly_tmp(), spec, body.size_system, body.size_value)
    with _CACHE_LOCK:
        _ASM_CACHE[pid] = asm2
    rec.setdefault("resize_history", []).append(result.to_dict())
    params["size_system"] = body.size_system
    params["size_value"] = body.size_value
    rec["parameters"] = params
    rec["assembly"] = asm2.to_dict()
    finalize_gate(rec)
    _save_rec(rec)
    return {"resize": result.to_dict(),
            "release_gate": rec["release_gate"]}


def Assembly_tmp():
    from jewelforge.core.assembly import Assembly
    return Assembly(id="resize-ctx", name="resize", category="ring")


@app.post("/api/projects/{pid}/export")
def export(pid: str, formats: str = "stl,obj,glb,gltf,3mf"):
    from jewelforge.export import (export_3mf, export_glb, export_gltf,
                                   export_obj_mtl, export_stl, export_step)
    rec = _load_rec(pid)
    with _CACHE_LOCK:
        asm = _ASM_CACHE.get(pid)
    if asm is None:
        raise HTTPException(409, "assembly not in cache — regenerate")
    mesh = _combined(asm)
    out_dir = os.path.join(EXPORT_DIR, pid)
    os.makedirs(out_dir, exist_ok=True)
    base = (rec.get("name", pid).replace(" ", "_").lower() or pid)
    wanted = {f.strip() for f in formats.split(",") if f.strip()}
    records = []
    # material color from first metal component
    color = (1.0, 0.84, 0.0)
    metal_key = "gold_18k_yellow"
    for c in asm.components.values():
        if c.material and c.type.value in ("shank", "head", "bangle"):
            metal_key = c.material
            break
    from jewelforge.materials import optical
    opt = optical(metal_key)
    color = (opt.get("f0_r", 0.72), opt.get("f0_g", 0.58),
             opt.get("f0_b", 0.30))
    if "stl" in wanted:
        records.append(export_stl(mesh, os.path.join(out_dir, base + ".stl")))
    if "obj" in wanted:
        records.append(export_obj_mtl(
            mesh, os.path.join(out_dir, base + ".obj"),
            material_name=metal_key, color_rgb=color))
    if "glb" in wanted:
        records.append(export_glb(
            mesh, os.path.join(out_dir, base + ".glb"),
            material_key=metal_key, color_rgb=color,
            roughness=opt.get("roughness_polished", 0.1)))
    if "gltf" in wanted:
        records.append(export_gltf(
            mesh, os.path.join(out_dir, base + ".gltf")))
    if "3mf" in wanted:
        records.append(export_3mf(
            mesh, os.path.join(out_dir, base + ".3mf")))
    if "step" in wanted:
        # STEP is rebuilt from the SAME parametric spec that generated
        # the mesh (traceable link recorded in the manifest). Mesh soup
        # cannot become B-rep losslessly — documented in limitations.
        from jewelforge.export.brep import step_ring_band, step_ring_solitaire
        spath = os.path.join(out_dir, base + ".step")
        spec = rec.get("spec") or {}
        step_ok, step_detail = False, ""
        try:
            cat = (rec.get("category")
                   or (rec.get("parameters") or {}).get("category")
                   or (rec.get("spec") or {}).get("category"))
            if cat in ("ring", "engagement_ring", "wedding_band",
                       "band", "signet"):
                inner = spec.get("inner_diameter_mm", 17.0)
                width = spec.get("shank_width_mm", spec.get("width_mm", 2.4))
                thick = spec.get("shank_thickness_mm",
                                 spec.get("thickness_mm", 1.8))
                prof = spec.get("shank_profile",
                                spec.get("profile", "comfort_fit"))
                stone_d = spec.get("stone_diameter_mm", 0)
                wants_stone = cat != "band" and stone_d and                     spec.get("setting", "prong") in ("prong", "bezel")
                if wants_stone:
                    r2 = step_ring_solitaire(
                        inner, spath,
                        width_mm=width, thickness_mm=thick, profile=prof,
                        stone_diameter_mm=stone_d,
                        setting=spec.get("setting", "prong"))
                else:
                    r2 = step_ring_band(
                        inner, spath,
                        width_mm=width, thickness_mm=thick, profile=prof)
                step_ok = r2 is not None and os.path.exists(spath)
                # verify by reimporting the STEP through OCC
                if step_ok:
                    try:
                        from jewelforge.export.step_kernel import (
                            ensure_step_kernel)
                        ensure_step_kernel()
                        import cadquery as cq
                        sh = cq.importers.importStep(spath)
                        vols = [s.Volume() for s in sh.solids().vals()]
                        step_ok = bool(vols) and sum(vols) > 1.0
                        step_detail = (
                            f"B-rep reimport OK: {len(vols)} solid(s), "
                            f"vol {sum(vols):.1f} mm3; same parametric "
                            "spec as mesh (export.brep); gem facets in "
                            "mesh formats only" if step_ok else
                            "reimport gave empty/degenerate solid")
                    except Exception as ve:
                        step_ok = False
                        step_detail = f"reimport failed: {ve}"
                else:
                    step_detail = "B-rep rebuild returned None"
            else:
                step_detail = ("STEP for non-ring categories requires "
                               "B-rep builders not yet implemented — "
                               "documented gap (mesh formats available)")
        except Exception as e:
            step_detail = f"STEP rebuild error: {e}"
        from jewelforge.export import ExportRecord, _sha256
        if step_ok:
            rec_out = ExportRecord(
                format="STEP", path=spath,
                bytes=os.path.getsize(spath),
                sha256=_sha256(spath), verified=True,
                verify_method="OCP B-rep reimport (cadquery importStep)",
                verify_detail=step_detail,
                reloaded_stats={})
        else:
            rec_out = ExportRecord(
                format="STEP", path="", bytes=0, sha256="",
                verified=False, verify_method="parametric B-rep rebuild",
                verify_detail=step_detail, reloaded_stats={})
        records.append(rec_out)
    rec.setdefault("exports", []).extend([r.to_dict() for r in records])
    _save_rec(rec)
    return {"exports": [r.to_dict() for r in records],
            "download_dir": out_dir}


@app.get("/api/projects/{pid}/download/{fname}")
def download(pid: str, fname: str):
    path = os.path.join(EXPORT_DIR, pid, os.path.basename(fname))
    if not os.path.exists(path):
        raise HTTPException(404, "file not found")
    return FileResponse(path, filename=os.path.basename(path))


@app.post("/api/projects/{pid}/render")
def render(pid: str, views: str = "iso,front,top,side"):
    rec = _load_rec(pid)
    with _CACHE_LOCK:
        asm = _ASM_CACHE.get(pid)
    if asm is None:
        raise HTTPException(409, "assembly not in cache — regenerate")
    from jewelforge.render import render_assembly
    out_dir = os.path.join(RENDER_DIR, pid)
    os.makedirs(out_dir, exist_ok=True)
    metal_key = "gold_18k_yellow"
    for c in asm.components.values():
        if c.material and c.type.value in ("shank", "head", "bangle"):
            metal_key = c.material
            break
    from jewelforge.materials import optical
    opt = optical(metal_key)
    color = (opt.get("f0_r", 0.72), opt.get("f0_g", 0.58),
             opt.get("f0_b", 0.30))
    view_list = [{"name": v.strip(),
                  "dir": {"iso": (0.75, -1.0, 0.55),
                          "front": (0, -1, 0), "top": (0, 0, 1),
                          "side": (1, 0, 0), "back": (0, 1, 0),
                          "bottom": (0, 0, -1)}.get(v.strip(), (0.75, -1, 0.55))}
                 for v in views.split(",") if v.strip()]
    paths = render_assembly(asm, os.path.join(out_dir, "render.png"),
                            views=view_list, material_color=color,
                            roughness=opt.get("roughness_polished", 0.1))
    rec["renders"] = paths
    _save_rec(rec)
    return {"renders": paths}


@app.get("/api/projects/{pid}/render/{fname}")
def get_render(pid: str, fname: str):
    path = os.path.join(RENDER_DIR, pid, os.path.basename(fname))
    if not os.path.exists(path):
        raise HTTPException(404, "not found")
    return FileResponse(path)


# static web UI (mounted last so /api wins)
if os.path.isdir(WEB_DIR):
    app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
