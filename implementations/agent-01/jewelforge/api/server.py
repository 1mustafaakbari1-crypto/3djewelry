"""Jewelforge HTTP API (FastAPI + uvicorn).

Serves
  * the web UI (static, from web/),
  * the reconstruction endpoint (image -> measured prior),
  * the build endpoint (spec -> real geometry -> QC -> exports),
  * job artifacts (glTF/STL/STEP/3MF/OBJ + report.json),
  * the reference/manufacturing/material data used by the UI.

DESIGN NOTES
  * No fake data endpoints. Everything returned is computed or read from the
    repository's data files.
  * Builds are long (10-60 s) and CPU heavy, so they run in a single-worker thread
    pool and the client polls a job id. Two builds at once are allowed but the
    UI only queues one at a time.
  * The static mount also serves from a sandboxed preview host: no origin
    allow-list, no host check (this is a single-user local tool, not a
    multi-tenant service). CORS is enabled for the preview origin.
"""
from __future__ import annotations

import io
import json
import os
import shutil
import threading
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
JOBS = Path(os.environ.get("JEWELFORGE_JOBS", "/tmp/jewelforge_jobs"))
STORE_ROOT = Path(os.environ.get("JEWELFORGE_STORE", str(ROOT / "store")))
JOBS.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="Jewelforge", version="0.9")
app.add_middleware(
    CORSMiddleware, allow_origins=["*"], allow_credentials=False,
    allow_methods=["*"], allow_headers=["*"],
)

_executor = ThreadPoolExecutor(max_workers=1)
_jobs: dict[str, dict] = {}
_lock = threading.Lock()


def _job_dir(job_id: str) -> Path:
    d = JOBS / job_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def _set(job_id: str, **kw) -> None:
    with _lock:
        _jobs.setdefault(job_id, {}).update(kw)
        _jobs[job_id]["updated"] = time.time()


# ---------------------------------------------------------------------------
# data endpoints
# ---------------------------------------------------------------------------
@app.get("/api/health")
def health():
    out = {"ok": True, "service": "jewelforge", "time": time.time()}
    try:
        from core.cad import occt  # noqa: F401
        out["cad_kernel"] = "OCP available"
    except Exception as exc:  # noqa: BLE001
        out["cad_kernel"] = f"UNAVAILABLE: {exc}"
        out["ok"] = False
    return out


@app.get("/api/profiles")
def profiles():
    from core.manufacturing import profiles as mp
    return {"profiles": mp.list_profiles()}


@app.get("/api/materials")
def materials():
    from core.materials import library as ml
    lib = ml.MaterialLibrary()
    return lib.catalogue()


@app.get("/api/ring_sizes")
def ring_sizes():
    from core.standards import ring_sizes as rs
    return {"table": [s.as_dict() for s in rs.table()], "tolerance_mm": rs.SIZE_TOLERANCE_MM,
            "basis": "ISO 8653:2016 (inner circumference) with US/EU/UK correspondences"}


@app.get("/api/spec_schema")
def spec_schema():
    """Everything the UI needs to render the design form."""
    from core.cad import ring as ringmod
    from core.cad import filigree as fil
    import dataclasses

    def fields(cls):
        out = []
        for f in dataclasses.fields(cls):
            t = str(f.type)
            default = f.default if f.default is not dataclasses.MISSING else None
            if default is not None and not isinstance(default, (int, float, str, bool, type(None))):
                default = None
            out.append({"name": f.name, "type": t, "default": default})
        return out

    return {
        "solitaire": fields(ringmod.RingSpec),
        "filigree": fields(fil.FiligreeSpec),
        "profiles": [p["id"] for p in ringmod.PROFILES.values()],
        "settings": ["none", "four_prong", "six_prong", "bezel", "half_bezel"],
        "opening_shapes": ["circle", "petal", "hexagon", "quatrefoil", "teardrop"],
    }


# ---------------------------------------------------------------------------
# reconstruction
# ---------------------------------------------------------------------------
@app.post("/api/analyse")
async def analyse(file: UploadFile = File(...),
                  known_size_mm: float | None = Form(None),
                  reference_mm: float | None = Form(None),
                  reference_px: float | None = Form(None),
                  category: str | None = Form(None)):
    from core.reconstruction import image_analysis as IA
    data = await file.read()
    if len(data) > 24 * 1024 * 1024:
        raise HTTPException(413, "image larger than 24 MB")
    try:
        res = IA.analyse_image(data, file.filename or "upload", known_ring_size_mm=known_size_mm,
                               reference_mm=reference_mm, reference_px=reference_px,
                               category_hint=category)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(400, f"could not analyse image: {type(exc).__name__}: {exc}")
    jid = uuid.uuid4().hex[:12]
    d = _job_dir(jid)
    (d / "upload.png").write_bytes(data)
    (d / "analysis.json").write_text(json.dumps(res, indent=1, default=str))
    res["analysis_id"] = jid
    return JSONResponse(res)


@app.get("/api/analysis/{analysis_id}/overlay.png")
def overlay(analysis_id: str):
    p = JOBS / analysis_id / "analysis.json"
    if not p.exists():
        raise HTTPException(404, "unknown analysis")
    import base64
    res = json.loads(p.read_text())
    return Response(base64.b64decode(res["overlay_png_base64"]), media_type="image/png")


# ---------------------------------------------------------------------------
# build
# ---------------------------------------------------------------------------
def _derive_filigree_from_analysis(spec_kwargs: dict, analysis: dict | None) -> dict:
    """Fill filigree parameters from measured image ratios.

    Only RATIOS are used (they survive without a scale reference); absolute
    dimensions come from the ring size. Every derived value is recorded in
    provenance so the report can show what came from the photo.
    """
    from core.cad import filigree as fil
    spec = fil.FiligreeSpec(**spec_kwargs)
    prov = dict(spec.provenance)
    if not analysis:
        return {"spec": spec, "provenance": prov}
    sil = analysis.get("silhouette") or {}
    if sil.get("ok"):
        ar = sil.get("aspect_ratio", 1.0)
        inner = spec.resolved_inner_diameter()
        band_outer = inner + spec.thickness_mm
        # visible shield height / width ratio from the silhouette
        # (the photo is oblique, so this is a PRIOR, not a measurement)
        # The photo is OBLIQUE, so the silhouette's aspect ratio is not the shield's
        # height/width. Measured: the reference photo gave ar = 1.64 and this rule
        # produced a 26 mm shield on a 17.3 mm ring - taller than the ring is wide,
        # which the photo does not show. The prior is therefore anchored to the ring
        # diameter instead, with the aspect ratio only allowed a small correction.
        h = band_outer * 1.15 * min(1.15, max(0.9, ar / 1.35))
        spec.shell_height_mm = round(max(9.0, min(20.0, h)), 2)
        prov["shell_height_mm"] = ("inferred from the silhouette aspect ratio "
                                   f"{ar:.2f} and the ring size, not measured")
        blob_count = len(analysis.get("stone_candidates") or [])
        if blob_count:
            prov["openings"] = (f"{blob_count} bright regions detected; opening grid set to "
                                "opening_rows x opening_cols from the user, not from the count")
    return {"spec": spec, "provenance": prov}


@app.post("/api/build")
def build(payload: dict):
    """Start a build. Returns a job id immediately."""
    kind = payload.get("kind", "filigree")
    spec_kwargs = payload.get("spec") or {}
    profile_id = payload.get("profile_id", "formlabs_castable_wax_resin_v1")
    analysis_id = payload.get("analysis_id")
    quality = payload.get("quality", "standard")
    quality_map = {"draft": (24, 0.08), "standard": (48, 0.04), "fine": (72, 0.025)}
    sections, tess = quality_map.get(quality, (48, 0.04))
    analysis = None
    if analysis_id:
        p = JOBS / analysis_id / "analysis.json"
        if p.exists():
            analysis = json.loads(p.read_text())
    job_id = uuid.uuid4().hex[:12]
    d = _job_dir(job_id)
    _set(job_id, status="queued", kind=kind, started=time.time(), progress="queued")

    def work():
        _set(job_id, status="running", progress="building geometry")
        t0 = time.time()
        try:
            from core.cad import ring as ringmod
            from core.cad import filigree as fil
            from core.manufacturing import prepare as prep
            from core.manufacturing import profiles as mprof
            from core.project import pipeline as P
            from core.geometry import validate as V
            from core.export import pipeline as ex
            from core.materials import library as matlib
            from core.physics import properties as phys
            from core.render import headless as R

            if kind == "filigree":
                built = _derive_filigree_from_analysis(spec_kwargs, analysis)
                spec = built["spec"]
                spec.provenance = built["provenance"]
                # The lofted shell is used for every quality level: it is the only
                # construction that yields ONE fused body for a pierced shield
                # (the revolved plate leaves a second body at the sunk ends and
                # also creates tangent wedges at the outline's left/right extremes).
                asm = fil.build_filigree_shield(spec, sections=sections, tess_tol=tess,
                                                shell_mode="loft")
                spec_public = spec.to_public()
            else:
                spec = ringmod.RingSpec(**spec_kwargs)
                asm = ringmod.build_ring(spec, sections=sections, tess_tol=tess)
                spec_public = spec.to_public()

            _set(job_id, progress="fusing manufacturing solid")
            prepared = prep.build_manufacturing_solid(asm, tess_tol=tess)
            prep_d = prepared.to_dict()

            _set(job_id, progress="validating")
            validation = None
            if prepared.mesh is not None:
                vr = V.check_mesh(prepared.mesh).to_dict()
                brep = None
                if prepared.shape is not None:
                    brep = V.check_brep(prepared.shape).to_dict()
                validation = {"mesh": vr, "brep": brep,
                              "ok": bool(vr["summary"]["valid"]),
                              "brep_valid": bool(brep["summary"]["valid"]) if brep else False}

            _set(job_id, progress="verifying pierced openings")
            openings = {"ok": True, "note": "not a pierced design"}
            if kind == "filigree":
                try:
                    openings = fil.verify_openings(asm, spec)
                except Exception as exc:  # noqa: BLE001
                    openings = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

            _set(job_id, progress="checking interference and mass properties")
            interf = P.interference_report(asm) if kind != "filigree" else {
                "ok": True, "tolerance_mm3": P.INTERFERENCE_LIMIT_MM3, "worst_mm3": 0.0,
                "pairs": [], "note": "this design has no gemstones; nothing to intersect"}
            try:
                physics = phys.assembly_properties(asm, matlib.MaterialLibrary())
                physics = json.loads(json.dumps(physics, default=str))
            except Exception as exc:  # noqa: BLE001
                physics = {"error": f"{type(exc).__name__}: {exc}"}

            _set(job_id, progress="assessing manufacturing profile")
            ctx = dict(prep_d)
            ctx["mesh"] = prepared.mesh
            assessment = mprof.assess(asm, profile_id, prepared=ctx).to_dict()
            assessment["overall"] = (
                "fail" if any(r.get("status") == "fail" for r in assessment["rules"])
                else ("warn" if any(r.get("status") in ("warn", "requires_review")
                                    for r in assessment["rules"]) else "pass"))

            _set(job_id, progress="exporting")
            # REAL PBR MATERIALS in the glTF/3MF/OBJ exports. Without this the
            # viewer showed a "metal" with metallicFactor 0 - a plastic-looking
            # default - even though the material library knows the alloy. The
            # colour is an appearance parameter of the named alloy, not a
            # measurement (the library says so too).
            glb_materials = None
            try:
                cat = matlib.MaterialLibrary().catalogue()
                by_id = {m["id"]: m for m in cat["metals"]}
                by_id.update({g["id"]: g for g in cat["gemstones"]})
                glb_materials = {}
                for p in asm.parts:
                    mid = p.material_id or "gold_18k_yellow"
                    src = by_id.get(mid, {})
                    is_gem = mid in {g["id"] for g in cat["gemstones"]}
                    col = (src.get("color_linear_rgb") or src.get("appearance_rgb")
                           or ([0.85, 0.72, 0.35] if not is_gem else [0.92, 0.95, 1.0]))
                    glb_materials[mid] = {
                        "kind": "gem" if is_gem else "metal",
                        "color_linear_rgb": list(col)[:3],
                        "metalness": 0.0 if is_gem else float(src.get("metalness", 1.0)),
                        "roughness": (0.05 if is_gem
                                      else float(src.get("roughness_polished", 0.22))),
                        "transmission": 0.9 if is_gem else 0.0,
                        "ior": float(src.get("refractive_index", 2.42 if is_gem else 1.0)),
                        "name": src.get("name", mid),
                    }
            except Exception as exc:  # noqa: BLE001
                glb_materials = None
                report_notes = f"material lookup failed: {exc}"
            exports = {}
            for fmt, fn in (("glb", lambda p: ex.export_glb(asm, p, materials=glb_materials)),
                            ("stl", lambda p: ex.export_mesh_stl(prepared.mesh, p)
                             if prepared.mesh else ex.export_stl(prepared.shape, p)),
                            ("step", lambda p: ex.export_step(prepared.shape, p)),
                            ("3mf", lambda p: ex.export_3mf(asm, p, materials=glb_materials)),
                            ("obj", lambda p: ex.export_obj(asm, p, materials=glb_materials))):
                path = str(d / f"model.{fmt}")
                try:
                    r = fn(path).to_dict()
                    r["bytes"] = os.path.getsize(path) if os.path.exists(path) else 0
                except Exception as exc:  # noqa: BLE001
                    r = {"verified": False, "error": f"{type(exc).__name__}: {exc}"}
                exports[fmt] = r

            _set(job_id, progress="rendering")
            renders = []
            cols = [0.86, 0.70, 0.32]
            meshes = [p.mesh for p in asm.parts if p.mesh is not None]
            for i, eye in enumerate(((0, 72, 2), (48, 60, 26), (0, 0, 88))):
                img = R.render(meshes, width=760, height=620, eye=eye, fov_deg=28,
                               base_colour=cols, supersample=2)
                name = f"render_{i}.png"
                R.save_png(img, str(d / name))
                renders.append(name)

            levels = P._release_levels(spec_info=spec_public, validation=validation,
                                       interference=interf, assessment=assessment,
                                       exports=exports, repair={})
            # A pierced design whose openings are not actually open has failed its
            # own design intent, so LEVEL 2 depends on the opening verification too.
            if kind == "filigree":
                o = openings or {}
                ok_open = bool(o.get("ok"))
                levels["LEVEL_2_design_intent"]["evidence"]["openings_open"] = (
                    f"{o.get('openings_open')}/{o.get('openings_planned')}")
                if not ok_open:
                    levels["LEVEL_2_design_intent"]["passed"] = False
                    levels["LEVEL_2_design_intent"]["blocking"].append(
                        f"{o.get('openings_blocked')} opening(s) are not through-holes")
            gaps = P._honest_gaps(interf, assessment, exports, {})
            report = {
                "job_id": job_id, "kind": kind, "profile_id": profile_id,
                "quality": quality, "sections": sections, "tess_tol": tess,
                "spec": spec_public,
                "elapsed_s": round(time.time() - t0, 2),
                "preparation": prep_d,
                "validation": validation,
                "interference": interf,
                "openings": openings,
                "physics": physics,
                "manufacturing": assessment,
                "exports": exports,
                "renders": renders,
                "release_levels": levels,
                "honest_gaps": gaps,
                "note": ("Renders are produced by a numpy z-buffer rasteriser with a "
                         "Blinn-Phong model - real geometry, approximate optics. The "
                         "interactive viewer is three.js with a glTF/PBR pipeline."),
            }
            (d / "report.json").write_text(json.dumps(report, indent=1, default=str))
            # traceability manifest: every artifact hashed, plus the tool versions
            try:
                from core.project.store import ProjectStore
                store = ProjectStore(STORE_ROOT)
                store_row = {"job_dir_relative": f"jobs/{job_id}"}
                # copy the job into the store so history outlives the temp dir
                import shutil as _sh
                dst = store.job_dir(job_id)
                if dst != d:
                    _sh.copytree(d, dst, dirs_exist_ok=True)
                manifest = store.write_manifest(
                    job_id, kind=kind, profile_id=profile_id, spec=spec_public,
                    artifacts=sorted(os.listdir(d)), inputs=["upload.png"],
                    notes=[f"quality={quality}", f"sections={sections}",
                           f"tess_tol={tess}"])
                report["manifest"] = {k: manifest[k] for k in
                                      ("schema", "job_id", "tools", "git_commit")}
                report["manifest"]["artifacts"] = len(manifest["artifacts"])
                (d / "report.json").write_text(json.dumps(report, indent=1, default=str))
                store_row["manifest_artifacts"] = len(manifest["artifacts"])
            except Exception as exc:  # noqa: BLE001
                report["manifest"] = {"error": f"{type(exc).__name__}: {exc}"}
            (d / "report.json").write_text(json.dumps(report, indent=1, default=str))
            _set(job_id, status="done", progress="done", report=report)
        except Exception as exc:  # noqa: BLE001
            (d / "error.txt").write_text(traceback.format_exc())
            from core.cad.ring import SpecError as RingSpecError
            from core.cad.filigree import SpecError as FilSpecError
            if isinstance(exc, (RingSpecError, FilSpecError)):
                # a rejected design is a USER error with a fixable message, not a crash
                _set(job_id, status="error", progress="design rejected",
                     error=f"Design rejected: {exc}",
                     user_error=True)
            else:
                _set(job_id, status="error", progress="failed",
                     error=f"{type(exc).__name__}: {exc}",
                     traceback=traceback.format_exc())

    _executor.submit(work)
    return {"job_id": job_id, "status": "queued"}


@app.get("/api/job/{job_id}")
def job(job_id: str):
    with _lock:
        j = dict(_jobs.get(job_id) or {})
    if not j:
        raise HTTPException(404, "unknown job")
    j.pop("traceback", None)
    return JSONResponse(json.loads(json.dumps(j, default=str)))


@app.get("/api/job/{job_id}/report")
def job_report(job_id: str):
    p = JOBS / job_id / "report.json"
    if not p.exists():
        raise HTTPException(404, "no report yet")
    return JSONResponse(json.loads(p.read_text()))


@app.get("/api/projects")
def projects_list():
    from core.project.store import ProjectStore
    return {"projects": ProjectStore(STORE_ROOT).list_projects()}


@app.post("/api/projects")
def project_create(payload: dict):
    from core.project.store import ProjectStore
    try:
        p = ProjectStore(STORE_ROOT).create_project(
            payload["id"], payload.get("name", payload["id"]),
            job_id=payload.get("job_id"), description=payload.get("description", ""))
    except KeyError as exc:
        raise HTTPException(400, str(exc))
    return p


@app.post("/api/projects/{project_id}/attach")
def project_attach(project_id: str, payload: dict):
    from core.project.store import ProjectStore
    try:
        return ProjectStore(STORE_ROOT).attach_job(project_id, payload["job_id"],
                                                   payload.get("note", ""))
    except KeyError as exc:
        raise HTTPException(404, str(exc))


@app.get("/api/projects/{project_id}")
def project_get(project_id: str):
    from core.project.store import ProjectStore
    try:
        return ProjectStore(STORE_ROOT).load_project(project_id)
    except KeyError as exc:
        raise HTTPException(404, str(exc))


@app.get("/api/job/{job_id}/verify")
def job_verify(job_id: str):
    from core.project.store import ProjectStore
    return ProjectStore(STORE_ROOT).verify_artifacts(job_id)


@app.post("/api/job/{job_id}/delete")
def job_delete(job_id: str):
    p = JOBS / job_id
    if p.exists():
        shutil.rmtree(p)
    with _lock:
        _jobs.pop(job_id, None)
    return {"deleted": job_id}




# --------------------------------------------------------------------------
# GENERIC JOB FILE ROUTE
# --------------------------------------------------------------------------
# MUST be registered AFTER every specific `/api/job/{id}/...` route (so `/report`
# and `/verify` win) and BEFORE the static `Mount("/")` (so the mount does not
# swallow it). Both halves of that were measured failures:
#   * registered before `/report`: a finished job answered {"detail":"not found"}
#     for a report.json that existed on disk, because Starlette does not fall
#     through on a 404 raised inside a handler;
#   * registered after the static mount: every model file answered 404 because
#     `Mount("/")` matches every path.
# tests/test_api_routes.py asserts the resulting ORDER explicitly.
@app.get("/api/job/{job_id}/{filename}")
def job_file(job_id: str, filename: str):
    p = (JOBS / job_id / filename).resolve()
    if not str(p).startswith(str(JOBS.resolve())) or not p.exists():
        raise HTTPException(404, "not found")
    media = {
        ".glb": "model/gltf-binary", ".stl": "model/stl", ".step": "application/step",
        ".3mf": "model/3mf", ".obj": "text/plain", ".png": "image/png",
        ".json": "application/json",
    }.get(p.suffix.lower(), "application/octet-stream")
    return FileResponse(str(p), media_type=media, filename=p.name)

# ---------------------------------------------------------------------------
# iconic pre-2020 gallery (real B-rep reconstructions)
# ---------------------------------------------------------------------------
GALLERY = ROOT / "gallery"


@app.get("/api/gallery")
def gallery():
    """The three pre-2020 rings, with the measured numbers behind each render.

    Served from `gallery/measurements.json`, which is written by
    `benchmarks/build_gallery.py` from the geometry itself - not typed in. A ring
    whose render exists but whose measurements do not is reported as
    `render_only` rather than guessed.
    """
    man = GALLERY / "measurements.json"
    if not man.exists():
        raise HTTPException(404, "gallery has not been built; run "
                                 "python benchmarks/build_gallery.py")
    data = json.loads(man.read_text())
    for key, item in data.items():
        item["render_url"] = f"/gallery/render/{key}.png"
        item["model_url"] = f"/gallery/model/{key}.glb"
        # DO NOT overwrite `exports`: it holds the per-format VERIFICATION result
        # (bytes, verified flag, read-back detail) that the page displays. The
        # first version of this endpoint replaced it with URL strings, so the UI
        # would have shown "0/4 verified" for four verified files. URLs live in
        # their own key.
        item["export_urls"] = {
            fmt: f"/gallery/export/{key}.{fmt}"
            for fmt in ("step", "stl", "3mf", "obj", "glb")
        }
    return {"rings": data, "order": ["trinity", "forever", "bzero1"]}


# ---------------------------------------------------------------------------
# static site (mounted last so /api wins)
# ---------------------------------------------------------------------------
_static = ROOT / "web"
# `/gallery` is mounted BEFORE `/` because Starlette matches mounts in order and
# `Mount("/")` swallows every path. (Same failure mode as the job-file route.)
if GALLERY.exists():
    app.mount("/gallery", StaticFiles(directory=str(GALLERY), html=True), name="gallery")
if _static.exists():
    app.mount("/", StaticFiles(directory=str(_static), html=True), name="web")


def main():  # pragma: no cover - entry point
    import uvicorn
    port = int(os.environ.get("PORT", "8000"))
    uvicorn.run(app, host="0.0.0.0", port=port, log_level="info")


if __name__ == "__main__":  # pragma: no cover
    main()
