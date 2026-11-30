"""FastAPI application for JEWELFORGE INDUSTRIAL.

Every endpoint returns measured data from the real engine. Long-running geometry
work is executed synchronously; the UI shows a busy state rather than a fake
progress bar.
"""
from __future__ import annotations

import os
import json
import time
import traceback
from pathlib import Path

import numpy as np
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from ..config import AGENT_ID, PROJECTS_ROOT, VERSION, WEB_ROOT, capability_report
from ..cad import sizing
from ..cad import ring as ring_mod
from ..cad.gemstone import gem_catalogue, estimate_width_for_carat
from ..materials import catalogue as material_catalogue, dataset_version
from ..manufacturing.assess import assess, list_profiles
from ..physics.engineering import full_report as physics_report
from ..project.store import ProjectStore
from ..validate.checks import check_assembly
from ..validate.repair import repair_mesh

app = FastAPI(title="JEWELFORGE INDUSTRIAL", version=VERSION)
store = ProjectStore()

_BUILD_CACHE: dict[str, object] = {}
_LAST_RENDER: dict[str, object] = {}


# ---------------------------------------------------------------------------
# models
# ---------------------------------------------------------------------------
class NewProject(BaseModel):
    name: str = "Untitled"
    description: str = ""


class RingSpecIn(BaseModel):
    spec: dict


class ResizeIn(BaseModel):
    version: int | None = None
    size_system: str = "us"
    size_value: float | str = 7


class ManufactureIn(BaseModel):
    profile: str
    version: int | None = None
    overrides: dict | None = None


class ExportIn(BaseModel):
    version: int | None = None
    formats: list[str] | None = None
    profiles: list[str] | None = None
    render: bool = True


class OpenworkIn(BaseModel):
    version: int | None = None
    spec: dict | None = None
    from_photo: bool = False
    image: str | None = None
    size_system: str = "us"
    size_value: float | str = 7
    params: dict | None = None


class ReconstructIn(BaseModel):
    images: list[str] | None = None
    ring_size_system: str | None = None
    ring_size_value: float | str | None = None
    known_dimension_mm: float | None = None
    label: str = ""


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def _build(pid: str, spec_dict: dict, parent: int | None = None):
    # strict: a misspelt or nested parameter must fail loudly, never fall back to
    # defaults (see RingSpec.from_dict docstring)
    spec = ring_mod.RingSpec.from_dict(spec_dict, strict=True)
    t0 = time.time()
    assembly = ring_mod.build_ring(spec)
    build_s = time.time() - t0
    n, vdir = store.new_version(pid, {"ring_spec": spec.to_dict(), "kind": "ring"}, parent)
    key = f"{pid}:{n}"
    _BUILD_CACHE[key] = assembly
    summary = {
        "build_seconds": round(build_s, 2),
        "category": assembly.category,
        "components": len(assembly.components),
        "mass_g": assembly.mass_report()["total_mass_g"],
        "fuse_ok": assembly.fuse_report.get("ok"),
        "size": assembly.params["size"],
        "warnings": assembly.warnings,
    }
    store.finish_version(pid, n, [], summary)
    return n, assembly, summary


def _cache_get(pid: str, version: int | None):
    meta = store.load(pid)
    n = version or meta.get("current_version")
    if not n:
        raise HTTPException(400, "no model version exists yet")
    key = f"{pid}:{n}"
    if key not in _BUILD_CACHE:
        # rebuild deterministically from the stored spec so the cache is never
        # the source of truth
        entry = next((v for v in meta["versions"] if v["version"] == n), None)
        if not entry:
            raise HTTPException(404, f"version {n} not found")
        spec = ring_mod.RingSpec.from_dict(entry["spec"]["ring_spec"])
        _BUILD_CACHE[key] = ring_mod.build_ring(spec, assembly_id=f"{pid}_v{n}")
    return _BUILD_CACHE[key], n


# ---------------------------------------------------------------------------
# meta
# ---------------------------------------------------------------------------
@app.get("/api/health")
def health():
    from ..occt_kernel import kernel_selftest
    return {"ok": True, "version": VERSION, "agent_id": AGENT_ID,
            "capabilities": capability_report(),
            "kernel_selftest": kernel_selftest(),
            "material_dataset_version": dataset_version()}


@app.get("/api/materials")
def materials():
    return material_catalogue()


@app.get("/api/gems/cuts")
def gem_cuts():
    return {"cuts": gem_catalogue(), "note": "proportions are parametric reconstructions; "
                                             "see each cut's confidence field"}


@app.get("/api/sizes/reference")
def sizes_reference():
    return sizing.reference_check()


@app.get("/api/manufacturing/profiles")
def manufacturing_profiles():
    return {"profiles": list_profiles(),
            "statement": "limits are process/vendor specific and carry verification state"}


# ---------------------------------------------------------------------------
# projects
# ---------------------------------------------------------------------------
@app.get("/api/projects")
def projects():
    return {"projects": store.list()}


@app.post("/api/projects")
def create_project(body: NewProject):
    return store.create(body.name, body.description)


@app.get("/api/projects/{pid}")
def get_project(pid: str):
    try:
        return store.load(pid)
    except KeyError as exc:
        raise HTTPException(404, str(exc))


@app.post("/api/projects/{pid}/images")
async def upload_image(pid: str, file: UploadFile = File(...)):
    try:
        store.load(pid)
    except KeyError as exc:
        raise HTTPException(404, str(exc))
    data = await file.read()
    if len(data) > 25 * 1024 * 1024:
        raise HTTPException(413, "image exceeds 25 MB")
    if not data[:4] in (b"\x89PNG", b"\xff\xd8\xff\xe0", b"\xff\xd8\xff\xe1", b"\xff\xd8\xff\xdb", b"RIFF") \
            and not data[:2] == b"\xff\xd8":
        raise HTTPException(415, "only JPEG/PNG/WebP images are accepted")
    rec = store.add_image(pid, file.filename or "upload.jpg", data)
    return rec


@app.post("/api/projects/{pid}/analyse")
def analyse(pid: str, body: ReconstructIn):
    from ..reconstruction.spec import analyze as img_analyze, to_ring_spec
    meta = store.load(pid)
    names = body.images or [i["stored_as"] for i in meta["images"]]
    if not names:
        raise HTTPException(400, "no images uploaded")
    paths = [str(store.image_path(pid, n)) for n in names]
    ring_size = None
    if body.ring_size_system and body.ring_size_value is not None:
        ring_size = sizing.parse(body.ring_size_system, body.ring_size_value)
    spec = img_analyze(paths, ring_size=ring_size, known_dimension_mm=body.known_dimension_mm)
    conversion = to_ring_spec(spec)
    payload = {"spec": spec.as_dict(), "ring_conversion": conversion,
               "spec_digest": spec.digest()}
    store.log(pid, "reconstruction.analysed", f"{len(paths)} image(s)",
              digest=spec.digest(), category=spec.category)
    store.save_report(pid, meta.get("current_version") or 1, "reconstruction.json", payload) \
        if meta.get("current_version") else None
    (store.project_dir(pid) / "reconstruction.json").write_text(json.dumps(payload, indent=2))
    return payload


# ---------------------------------------------------------------------------
# modelling
# ---------------------------------------------------------------------------
@app.post("/api/projects/{pid}/model")
def create_model(pid: str, body: RingSpecIn):
    try:
        store.load(pid)
    except KeyError as exc:
        raise HTTPException(404, str(exc))
    try:
        n, assembly, summary = _build(pid, body.spec)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    except Exception as exc:
        raise HTTPException(500, f"model build failed: {exc}\n{traceback.format_exc()[-800:]}")
    store.log(pid, "model.built", f"v{n}", mass_g=summary["mass_g"])
    return {"version": n, "summary": summary, "assembly": assembly.summary()}


@app.post("/api/projects/{pid}/openwork")
def build_openwork_endpoint(pid: str, body: OpenworkIn):
    """Build a pierced openwork (bell/veil) ring, optionally from the uploaded photo.

    This is the filigree family: real pierced sheet geometry, not a texture. When
    ``from_photo`` is set, only the bell aspect ratio is taken from the image -
    every other parameter is the caller's declared choice and is echoed back in
    ``derivation``.
    """
    import time as _time
    from ..cad.openwork import OpenworkSpec, build_openwork, spec_from_measurement
    meta = store.load(pid)
    derivation = None
    if body.from_photo:
        from ..reconstruction.bell import measure
        names = [body.image] if body.image else [i["stored_as"] for i in meta["images"]]
        if not names:
            raise HTTPException(400, "upload a photograph first, or pass from_photo=false")
        path = store.image_path(pid, names[-1])
        meas = measure(str(path))
        params = dict(body.params or {})
        # the height cap is a design limit, not an optional extra: without it the
        # same photograph produced a 29.3 mm bell over the API and a 26.0 mm bell
        # from the CLI (11.26 g vs 12.23 g) - the same inputs must build one model
        params.setdefault("height_cap_mm", 26.0)
        spec, derivation = spec_from_measurement(
            meas, size_system=body.size_system, size_value=body.size_value, **params)
    else:
        spec = OpenworkSpec.from_dict({**(body.spec or {}),
                                       "size_system": body.size_system,
                                       "size_value": body.size_value})
    t0 = _time.time()
    asm = build_openwork(spec)
    build_s = _time.time() - t0
    n, vdir = store.new_version(pid, {"kind": "openwork", "openwork_spec": spec.to_dict()})
    _BUILD_CACHE[f"{pid}:{n}"] = asm
    summary = {
        "build_seconds": round(build_s, 2),
        "category": asm.category,
        "components": len(asm.components),
        "mass_g": asm.mass_report()["total_mass_g"],
        "fuse_ok": asm.fuse_report.get("ok"),
        "faces": asm.fuse_report.get("faces"),
        "bbox_mm": [round(float(x), 3) for x in asm.metal_mesh().dimensions()],
        "size": spec.ring_size.as_dict(),
        "spec": spec.to_dict(),
        "warnings": asm.warnings,
    }
    store.finish_version(pid, n, [], summary)
    store.log(pid, "openwork.built", f"v{n}", mass_g=summary["mass_g"],
              from_photo=body.from_photo)
    return {"version": n, "summary": summary, "derivation": derivation,
            "assembly": asm.summary() if hasattr(asm, "summary") else None}


@app.post("/api/projects/{pid}/resize")
def resize_model(pid: str, body: ResizeIn):
    meta = store.load(pid)
    n_old = body.version or meta.get("current_version")
    entry = next((v for v in meta["versions"] if v["version"] == n_old), None)
    if not entry:
        raise HTTPException(404, "source version not found")
    if "ring_spec" not in (entry.get("spec") or {}):
        raise HTTPException(
            422, f"version {n_old} is a '{entry['spec'].get('kind', 'unknown')}' build, not a "
                 "parametric ring: resizing it would be a different design, not a resize")
    old, _ = _cache_get(pid, n_old)
    spec_dict = dict(entry["spec"]["ring_spec"])
    spec_dict.update(size_system=body.size_system, size_value=body.size_value)
    n, new_assembly, summary = _build(pid, spec_dict, parent=n_old)
    report = ring_mod.resize_report(old, new_assembly)
    store.log(pid, "model.resized", f"v{n_old} -> v{n}",
              **{k: report[k] for k in ("mass_delta_g",)})
    store.save_report(pid, n, "resize_report.json", report)
    return {"version": n, "summary": summary, "resize": report}


@app.post("/api/projects/{pid}/family")
def size_family(pid: str, body: dict):
    meta = store.load(pid)
    n = body.get("version") or meta.get("current_version")
    entry = next((v for v in meta["versions"] if v["version"] == n), None)
    if not entry:
        raise HTTPException(404, "version not found")
    spec = ring_mod.RingSpec.from_dict(entry["spec"]["ring_spec"])
    rows = ring_mod.size_family(spec, body.get("system", "us"),
                                body.get("values", [5, 6, 7, 8, 9]),
                                build_geometry=bool(body.get("build_geometry", False)))
    return {"family": rows, "note": "each row is a parametric rebuild, not a scale"}


@app.post("/api/projects/{pid}/validate")
def validate(pid: str, body: dict | None = None):
    body = body or {}
    assembly, n = _cache_get(pid, body.get("version"))
    min_wall = body.get("min_wall_mm", 0.4)
    qc = check_assembly(assembly, min_wall_mm=min_wall)
    store.save_report(pid, n, "quality_control.json", qc)
    store.log(pid, "quality.validated", f"v{n} verdict={qc['verdict']}")
    return {"version": n, "qc": qc}


@app.post("/api/projects/{pid}/repair")
def repair(pid: str, body: dict | None = None):
    body = body or {}
    assembly, n = _cache_get(pid, body.get("version"))
    target = body.get("target", "metal")
    mesh = assembly.metal_mesh() if target == "metal" else assembly.merged_mesh()
    session = repair_mesh(mesh, name=f"v{n}_{target}")
    payload = session.to_dict()
    store.save_report(pid, n, f"repair_{target}.json", payload)
    store.log(pid, "quality.repaired", f"v{n} {len(session.records)} repair(s)")
    return {"version": n, "repair": payload,
            "note": "the repaired mesh is recorded as a derived artefact; the model version "
                    "itself is not overwritten"}


@app.post("/api/projects/{pid}/manufacture")
def manufacture(pid: str, body: ManufactureIn):
    assembly, n = _cache_get(pid, body.version)
    try:
        result = assess(body.profile, assembly, overrides=body.overrides)
    except KeyError as exc:
        raise HTTPException(404, str(exc))
    store.save_report(pid, n, f"manufacturing_{body.profile}.json", result)
    store.log(pid, "manufacturing.assessed", f"v{n} {body.profile} {result['verdict']}")
    return {"version": n, "assessment": result}


@app.post("/api/projects/{pid}/physics")
def physics(pid: str, body: dict | None = None):
    body = body or {}
    assembly, n = _cache_get(pid, body.get("version"))
    rep = physics_report(assembly)
    store.save_report(pid, n, "engineering.json", rep)
    return {"version": n, "engineering": rep}


@app.get("/api/projects/{pid}/report/{version}")
def report(pid: str, version: int):
    try:
        vdir = store.version_dir(pid, version)
    except KeyError as exc:
        raise HTTPException(404, str(exc))
    out = {}
    for f in vdir.glob("*.json"):
        try:
            out[f.name] = json.loads(f.read_text())
        except Exception:
            out[f.name] = "unreadable"
    return {"version": version, "reports": out,
            "files": sorted(p.name for p in vdir.iterdir())}


# ---------------------------------------------------------------------------
# export
# ---------------------------------------------------------------------------
@app.post("/api/projects/{pid}/export")
def export_all(pid: str, body: ExportIn):
    from ..export.mesh_io import (read_3mf, read_glb, read_obj, read_stl, write_3mf,
                                  write_glb, write_obj, write_stl)
    from ..export.presentation import display_items
    from ..occt_kernel import OCP_AVAILABLE, import_step
    from ..render.raster import render_views
    from ..project.store import sha256_file

    assembly, n = _cache_get(pid, body.version)
    vdir = store.version_dir(pid, n)
    formats = body.formats or ["stl", "obj", "glb", "3mf", "step"]
    manifest: list[dict] = []
    verification: dict = {}

    metal = assembly.metal_mesh(0.025)
    full = assembly.merged_mesh(0.03)

    if "stl" in formats:
        p = vdir / "metal.stl"
        info = write_stl(metal, p)
        info["frame"] = "authored (ring axis = +Z)"
        manifest.append({**info, "verification": read_stl(p)})
        if assembly.gems:
            p2 = vdir / "full_with_stones.stl"
            info2 = write_stl(full, p2)
            manifest.append({**info2, "verification": read_stl(p2),
                             "note": "for visualisation only - a casting pattern is "
                                     "metal-only"})
    if "obj" in formats:
        from ..materials import pbr_metal
        p = vdir / "metal.obj"
        info = write_obj(metal, p, material={**pbr_metal(_main_metal(assembly)), "metallic": 1})
        manifest.append({**info, "verification": read_obj(p)})
    if "glb" in formats:
        p = vdir / "model.glb"
        info = write_glb(assembly, p, title=f"{pid} v{n}")
        manifest.append({**info, "verification": read_glb(p)})
    if "3mf" in formats:
        p = vdir / "metal.3mf"
        info = write_3mf(assembly, p, title=f"{pid} v{n}")
        manifest.append({**info, "verification": read_3mf(p)})
    if "step" in formats and OCP_AVAILABLE:
        if assembly.fused_metal_brep is None:
            assembly.fuse_metal()
        if assembly.fused_metal_brep is not None:
            p = vdir / "metal.step"
            from ..export import step_feasibility
            feas = step_feasibility(assembly.fused_metal_brep)
            if not feas["ok"]:
                verification["step"] = feas["reason"]
            else:
                info = assembly.fused_metal_brep.export_step(p)
                info.update(format="STEP AP203/214 (OCCT writer)", frame="authored",
                            brep_volume_mm3=round(assembly.fused_metal_brep.volume(), 4))
                manifest.append({**info, "verification": import_step(p)})
        else:
            verification["step"] = "skipped - metal fuse unavailable"
    if "step" in formats and not OCP_AVAILABLE:
        verification["step"] = "skipped - OCCT kernel unavailable in this interpreter"

    if body.render:
        try:
            items = display_items(assembly, 0.05)
            views = render_views(items, vdir / "renders", "view", width=760, height=620,
                                 distance_mm=78, target=(0, 0, 2))
            manifest.extend([{**v, "kind": "render"} for v in views])
            _LAST_RENDER[pid] = views
        except Exception as exc:
            verification["render"] = f"render failed: {exc}"

    # every file in the manifest must report its size on disk, not just the STL
    for entry in manifest:
        if entry.get("bytes") is None and entry.get("path"):
            try:
                entry["bytes"] = os.path.getsize(entry["path"])
            except OSError:
                entry["bytes"] = None

    # manufacturing profile assessments
    profiles = body.profiles or ["castable_resin_lost_wax", "dmls_metal", "traditional_casting"]
    man = {}
    for prof in profiles:
        try:
            man[prof] = assess(prof, assembly)
            store.save_report(pid, n, f"manufacturing_{prof}.json", man[prof])
        except Exception as exc:
            man[prof] = {"error": str(exc)}

    qc = check_assembly(assembly, min_wall_mm=0.4)
    store.save_report(pid, n, "quality_control.json", qc)
    phys = physics_report(assembly)
    store.save_report(pid, n, "engineering.json", phys)

    files = store.register_files(pid, n, vdir)
    manifest_with_hash = []
    for item in manifest:
        p = Path(item["path"])
        if p.exists() and p.parent == vdir:
            item["sha256"] = sha256_file(p)
            item["download"] = f"/api/projects/{pid}/file/{n}/{p.name}"
        manifest_with_hash.append(item)

    summary_md = _summary_markdown(pid, n, assembly, qc, man, files)
    (vdir / "SUMMARY.md").write_text(summary_md)
    pkg = store.package(pid, n)
    store.finish_version(pid, n, store.register_files(pid, n, vdir), {
        "mass_g": assembly.mass_report()["total_mass_g"],
        "qc_verdict": qc["verdict"],
        "manufacturing": {k: v.get("verdict") for k, v in man.items()},
        "files": len(files) + 1,
    })
    store.log(pid, "export.completed", f"v{n}", files=len(files))
    return {
        "version": n,
        "manifest": manifest_with_hash,
        "verification": verification,
        "quality_control": qc["summary"],
        "qc_verdict": qc["verdict"],
        "manufacturing": {k: {"verdict": v.get("verdict"),
                              "checks": [(c["check"], c["status"]) for c in v.get("checks", [])]}
                          for k, v in man.items()},
        "engineering": phys,
        "package": {"path": str(pkg), "bytes": pkg.stat().st_size,
                    "download": f"/api/projects/{pid}/package/{n}"},
        "release_level": _release_level(qc, man),
    }


def _main_metal(assembly) -> str:
    for c in assembly.metals:
        if c.kind == "shank":
            return c.material_id
    return "gold_18k_yellow"


def _release_level(qc: dict, man: dict) -> dict:
    """Industrial release gates (Level 1-5) with the evidence that was reached."""
    levels = []
    levels.append({"level": 1, "name": "visual reconstruction", "reached": True,
                   "evidence": "3D model rendered from real geometry"})
    levels.append({"level": 2, "name": "editable parametric model", "reached": True,
                   "evidence": "parametric ring spec rebuilds any size without scaling"})
    levels.append({"level": 3, "name": "geometrically valid", "reached": qc["verdict"] == "PASS",
                   "evidence": f"{qc['summary']['pass']}/{qc['summary']['total']} checks passed, "
                               f"{qc['summary']['blocking_failures']} blocking"})
    best = max((v.get("verdict") for v in man.values()), default=None,
               key=lambda x: {"PASS": 3, "REQUIRES_ENGINEERING_REVIEW": 2, "FAIL": 1}.get(x, 0))
    levels.append({"level": 4, "name": "process assessed", "reached": best == "PASS",
                   "evidence": f"best manufacturing verdict: {best}"})
    levels.append({"level": 5, "name": "engineering reviewed", "reached": False,
                   "evidence": "requires a qualified human sign-off - never issued by software"})
    return {"levels": levels,
            "current_level": max([l["level"] for l in levels if l["reached"]] or [0]),
            "statement": "Level 5 is never granted automatically."}


def _summary_markdown(pid, n, assembly, qc, man, files) -> str:
    mass = assembly.mass_report()
    lines = [f"# JEWELFORGE delivery summary - {pid} v{n}", "",
             f"- category: {assembly.category}",
             f"- size: {assembly.params.get('size')}",
             f"- total mass: {mass['total_mass_g']} g", "",
             "## Materials", ""]
    for it in mass["items"]:
        lines.append(f"- {it['material_type']} `{it['material_id']}`: "
                     f"{it['volume_mm3']} mm³, {it['mass_g']} g")
    lines += ["", "## Quality control", "",
              f"- verdict: **{qc['verdict']}**",
              f"- checks: {qc['summary']['total']} total, {qc['summary']['pass']} pass, "
              f"{qc['summary']['fail']} fail, {qc['summary']['blocking_failures']} blocking"]
    if qc["blocking_issues"]:
        lines += [f"  - BLOCKING: {b}" for b in qc["blocking_issues"]]
    lines += ["", "## Manufacturing", ""]
    for k, v in man.items():
        lines.append(f"- `{k}`: **{v.get('verdict')}** "
                     f"({', '.join(c['check'] + '=' + c['status'] for c in v.get('checks', []))})")
    lines += ["", "## Files", ""]
    for f in files:
        lines.append(f"- `{f['name']}` ({f['bytes']} bytes, sha256 {f['sha256'][:16]}...)")
    lines += ["", "## Statements", "",
              "- STL/STEP/3MF use the authored frame (ring axis +Z); GLB is rotated for display.",
              "- Manufacturing files contain metal only; stones are set after casting.",
              "- No manufacturing certification is issued. Level 5 requires human review."]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# files
# ---------------------------------------------------------------------------
@app.get("/api/projects/{pid}/file/{version}/{name}")
def get_file(pid: str, version: int, name: str):
    try:
        vdir = store.version_dir(pid, version)
    except KeyError as exc:
        raise HTTPException(404, str(exc))
    p = vdir / name
    if not p.exists() or p.parent != vdir:
        raise HTTPException(404, name)
    return FileResponse(p, filename=name)


@app.get("/api/projects/{pid}/package/{version}")
def get_package(pid: str, version: int):
    try:
        vdir = store.version_dir(pid, version)
    except KeyError as exc:
        raise HTTPException(404, str(exc))
    pkg = vdir.parent / f"{pid}_v{version:03d}_package.zip"
    if not pkg.exists():
        pkg = store.package(pid, version)
    return FileResponse(pkg, filename=pkg.name, media_type="application/zip")


@app.get("/api/projects/{pid}/compare/{a}/{b}")
def compare(pid: str, a: int, b: int):
    try:
        return store.compare(pid, a, b)
    except KeyError as exc:
        raise HTTPException(404, str(exc))


@app.get("/api/projects/{pid}/glb/{version}")
def glb(pid: str, version: int):
    """Serve (and cache) a GLB for the viewer, building it if needed."""
    from ..export.mesh_io import write_glb
    assembly, n = _cache_get(pid, version)
    vdir = store.version_dir(pid, n)
    p = vdir / f"viewer_v{n}.glb"
    if not p.exists():
        write_glb(assembly, p, title=f"{pid} v{n}")
    return FileResponse(p, media_type="model/gltf-binary", filename=p.name)


@app.get("/api/benchmarks/run")
def run_benchmarks():
    from ..benchmarks import run_all
    import io
    import contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        run_all()
    from ..config import ARTIFACT_ROOT
    p = ARTIFACT_ROOT / "benchmarks" / "results.json"
    return json.loads(p.read_text()) if p.exists() else {"error": "benchmark output missing"}


@app.get("/api/sizes/family")
def sizes_family(system: str = "us", values: str = "4,5,6,7,8,9"):
    vals = [float(v) for v in values.split(",")]
    return {"family": sizing.family(system, vals[0], vals, system=system)}


@app.get("/api/gem/size-for-carat")
def size_for_carat(carat: float = 1.0, cut: str = "round_brilliant", gem_id: str = "diamond"):
    w = estimate_width_for_carat(carat, cut, gem_id)
    return {"carat": carat, "cut": cut, "gem_id": gem_id, "width_mm": round(w, 4),
            "method": "bisection on the parametric facet generator; mass = volume x density"}


# ---------------------------------------------------------------------------
# static web app
# ---------------------------------------------------------------------------
if (WEB_ROOT / "index.html").exists():
    app.mount("/", StaticFiles(directory=str(WEB_ROOT), html=True), name="web")


def run(host: str = "0.0.0.0", port: int = 8000):
    import uvicorn
    uvicorn.run(app, host=host, port=port, log_level="info")
