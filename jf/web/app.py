"""JewelForge web service: a real API over the real CAD engine.

Every endpoint here calls the same code the tests call. Nothing is mocked: the viewer's
mesh comes from ``build_ring``/``build_bracelet``/..., the mass from ``jf.physics``, the
manufacturing verdict from ``jf.manufacturing``, and the export from ``jf.export``.

Honesty rules enforced in this file:
* an unknown design id is a 404, never a canned mesh;
* a validation failure is returned as a failure with the checks attached;
* fields that the engine cannot measure are ``null`` with a ``reason``, not a zero.

Run:  uvicorn jf.web.app:app --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import io
import json
import math
import tempfile
import time
from pathlib import Path
from typing import Any

import numpy as np
import trimesh
from fastapi import Body, FastAPI, HTTPException, Query, Response
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from ..cad.other import (BraceletDesign, BroochDesign, ChainDesign, EarringDesign,
                         build_bracelet, build_brooch, build_chain, build_earring_pair)
from ..cad.rings import HEAD_TYPES, RingDesign, StoneSpec, build_ring, measure_ring
from ..cad.resize import size_family
from ..data_access import gemstone, metal
from ..export import export_all
from ..inspect.validate import measure_wall_distribution, validate_mesh
from ..manufacturing import PROFILES, assess
from ..physics import assembly_clearance, mass_summary, shank_bending_screen
from ..data_access import list_gemstones, list_metals
from ..sizing import resolve

# the size systems the resolver actually understands (see jf/sizing.resolve)
SIZE_SYSTEMS = ["us", "uk", "iso", "diameter", "circumference"]

HERE = Path(__file__).resolve().parent
VENDOR = HERE / "vendor"

app = FastAPI(title="JewelForge Industrial", version="0.1.0",
              description="Parametric jewellery CAD, validation and manufacturing API.")


# --------------------------------------------------------------------------- helpers

def _jsonable(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    if isinstance(obj, (np.floating, np.integer)):
        return obj.item()
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    if isinstance(obj, float) and (math.isnan(obj) or math.isinf(obj)):
        return None
    return obj


def _mesh_payload(meshes: dict[str, trimesh.Trimesh], meta: dict) -> None:
    """Attach GLB bytes to a response dict (base64-free: the browser fetches /glb)."""
    meta["mesh_stats"] = {
        name: {"triangles": int(len(m.vertices) and len(m.faces)),
               "vertices": int(len(m.vertices)),
               "watertight": bool(m.is_watertight)}
        for name, m in meshes.items()
    }


def _scene(meshes: dict[str, trimesh.Trimesh], material_records: dict[str, dict]) -> bytes:
    """Build the viewer GLB through the SAME material path the exporter uses.

    Using trimesh's PBRMaterial directly here (an earlier version) dropped the gem's
    optical extensions, so the browser got an opaque grey stone and no transmission. The
    exporter already knows how to write and re-verify those extensions, so the viewer
    reuses it instead of re-implementing a weaker version.
    """
    from ..export import _inject_gem_extensions, _pbr

    metal_rec = material_records.get("metal")
    for rec in material_records.values():
        if isinstance(rec, dict) and rec.get("id") == "metal":
            metal_rec = rec
    scene = trimesh.Scene()
    stones: dict[str, list[trimesh.Trimesh]] = {}
    for name, m in meshes.items():
        rec = material_records.get(name)
        if not rec or not isinstance(rec, dict) or "id" not in rec:
            # derive a record from the aggregated materials dict
            agg = material_records.get("__agg__", {}).get(name)
            rec = agg if agg and "id" in agg else metal_rec
        if rec is metal_rec and name != "metal":
            rec = metal_rec
        if name == "metal":
            mm = m.copy()
            mm.visual = trimesh.visual.TextureVisuals(material=_pbr(rec))
            scene.add_geometry(mm, geom_name="metal", node_name="metal")
        else:
            stones.setdefault(name, []).append(m)

    import tempfile
    from pathlib import Path as _P
    from ..export import _merge
    for mid, group in stones.items():
        rec = material_records.get(mid) or material_records.get("__agg__", {}).get(mid) or {}
        merged = _merge([g.copy() for g in group])
        if "id" in rec:
            merged.visual = trimesh.visual.TextureVisuals(material=_pbr(rec))
        scene.add_geometry(merged, geom_name=f"gem_{mid}", node_name=f"gem_{mid}")

    tmp = _P(tempfile.mkdtemp(prefix="jf_viewer_")) / "viewer.glb"
    scene.export(tmp, file_type="glb")
    iors = {}
    for mid in stones:
        rec = material_records.get(mid) or material_records.get("__agg__", {}).get(mid) or {}
        if rec.get("refractive_index"):
            iors[mid] = float(rec["refractive_index"])
    if iors:
        _inject_gem_extensions(tmp, iors)
    return tmp.read_bytes()


def _materials_for(parts, design_metal: str) -> dict[str, dict]:
    out: dict[str, dict] = {}
    try:
        mt = metal(design_metal)
        out["metal"] = {"baseColorFactor": list(mt.get("pbr", {}).get("base_color", [0.94, 0.78, 0.37])) + [1.0],
                        "metallicFactor": 1.0, "roughnessFactor": 0.15,
                        "density_g_cm3": mt.get("density_g_cm3")}
    except Exception:
        out["metal"] = {"baseColorFactor": [0.94, 0.78, 0.37, 1.0], "metallicFactor": 1.0,
                        "roughnessFactor": 0.15}
    for p in parts:
        if p.role in ("stone", "halo", "pave"):
            try:
                g = gemstone(p.material)
                out[p.material] = {
                    "baseColorFactor": list(g.get("pbr", {}).get("base_color", [0.95, 0.95, 1.0])) + [1.0],
                    "metallicFactor": 0.0, "roughnessFactor": 0.02,
                    "transmission": 1.0, "ior": g.get("ior", 1.54),
                }
            except Exception:
                out[p.material] = {"baseColorFactor": [0.95, 0.95, 1.0, 1.0],
                                   "metallicFactor": 0.0, "roughnessFactor": 0.02}
    return out


def _material_records(obj: dict, category: str) -> dict:
    """Full sourced material records (+ an aggregated view for stones by material id)."""
    design = obj.get("design")
    metal_id = getattr(design, "metal", None) or \
        (obj.get("build", {}).get("design") or {}).get("metal") or "gold_18k_yellow"
    recs: dict[str, dict] = {"__agg__": {}}
    try:
        recs["metal"] = metal(metal_id)
    except Exception:
        recs["metal"] = {}
    for p in obj["parts"]:
        if p.role in ("stone", "halo", "pave"):
            try:
                rec = gemstone(p.material)
            except Exception:
                continue
            recs.setdefault("__agg__", {})[p.material] = rec
    return recs


def _built(obj: dict) -> dict:
    """Turn a builder result into the JSON the viewer and the panels need."""
    metal_mesh: trimesh.Trimesh = obj["metal"]
    parts = obj["parts"]
    design = obj.get("design")
    design_metal = getattr(design, "metal", None) or obj.get("build", {}).get("design", {}).get("metal")
    v = validate_mesh(metal_mesh)
    wall = measure_wall_distribution(metal_mesh, samples=800)
    contacts = (obj.get("build") or {}).get("prong_stone_contact") or None
    # A builder that knows the wall it DREW can say so; the wall check then uses that
    # dimension instead of the stochastic ray probe. The filigree pattern reports its web.
    pattern = obj.get("pattern") or {}
    drawn_wall = pattern.get("web_mm_drawn")
    mfg = {pid: assess(metal_mesh, pid, prong_contacts=contacts,
                       drawn_min_wall_mm=drawn_wall) for pid in PROFILES}
    out = {
        "status": "ok",
        "build": obj.get("build"),
        "validation": v,
        "wall": wall,
        "measure": measure_ring(metal_mesh) if getattr(design, "size", None) is not None else {
            "volume_mm3": round(float(abs(metal_mesh.volume)), 4),
            "bbox_mm": [round(float(x), 3) for x in (metal_mesh.bounds[1] - metal_mesh.bounds[0])],
            "watertight": bool(metal_mesh.is_watertight),
            "components": int(len(metal_mesh.split(only_watertight=False))),
            "method": "divergence volume and bounding box; this category has no bore to measure",
            "inner_diameter_mm": None, "outer_diameter_mm": None,
        },
        "manufacturing": {pid: {"status": a["status"],
                                "limits_status": a["profile"]["limits_status"],
                                "checks": a["results"]} for pid, a in mfg.items()},
        "parts": [{"name": p.name, "role": p.role, "material": p.material,
                   "volume_mm3": round(float(abs(p.mesh.volume)), 4)} for p in parts],
        "materials": _materials_for(parts, design_metal or "gold_18k_yellow"),
        "mass": mass_summary(parts),
    }
    if obj.get("inner_r") and design is not None and hasattr(design, "band_thickness_mm"):
        out["bending"] = shank_bending_screen(obj["inner_r"], design.band_width_mm or 6.0,
                                              design.band_thickness_mm or 2.0, design.metal)
    stone_parts = [p for p in parts if p.role in ("stone", "halo", "pave")]
    if stone_parts:
        out["assembly"] = assembly_clearance(stone_parts, metal_mesh)
    if contacts:
        out["prong_grip"] = contacts
    return _jsonable(out)


# --------------------------------------------------------------------------- design API

DESIGN_SCHEMA = {
    "ring": {"fields": {
        "size_system": {"type": "enum", "values": list(SIZE_SYSTEMS)},
        "size": {"type": "string"}, "profile": {"type": "enum",
                                                "values": ["flat", "comfort_fit", "knife_edge",
                                                           "domed", "wide_band"]},
        "head": {"type": "enum", "values": list(HEAD_TYPES)},
        "metal": {"type": "enum", "values": ["gold_18k_yellow", "gold_18k_rose",
                                             "gold_18k_white_rhodium", "platinum_pt950",
                                             "sterling_silver", "palladium_pd950"]},
        "band_width_mm": {"type": "number", "min": 1.5, "max": 14},
        "band_thickness_mm": {"type": "number", "min": 1.0, "max": 4},
        "stone_length_mm": {"type": "number", "min": 0.8, "max": 15},
        "stone_cut": {"type": "enum", "values": ["round_brilliant", "oval", "princess",
                                                 "emerald", "pear", "marquise"]},
        "stone_material": {"type": "enum", "values": ["diamond", "sapphire", "ruby",
                                                      "emerald", "moissanite",
                                                      "cubic_zirconia"]},
        "pave": {"type": "boolean"}, "pave_stone_mm": {"type": "number", "min": 0.7, "max": 3.0},
        # A filigree ring is a different family of construction (a pierced sheet bent onto
        # the bore, not a swept band), so it is selected by `family`, not by `head`.
        "family": {"type": "enum", "values": ["solitaire", "filigree"]},
        "filigree_arc_deg": {"type": "number", "min": 50, "max": 130},
        "filigree_height_mm": {"type": "number", "min": 14, "max": 40},
        "filigree_hole_r_mm": {"type": "number", "min": 0.35, "max": 1.3},
        "filigree_web_mm": {"type": "number", "min": 0.5, "max": 1.6},
        "filigree_sheet_mm": {"type": "number", "min": 0.6, "max": 2.0},
    }},
    "earring": {"fields": {"style": {"type": "enum", "values": ["hoop", "huggie", "stud", "drop"]},
                           "diameter_mm": {"type": "number", "min": 4, "max": 60},
                           "wire_mm": {"type": "number", "min": 0.6, "max": 4},
                           "metal": {"type": "enum", "values": ["gold_18k_yellow",
                                                                "gold_18k_rose",
                                                                "gold_18k_white_rhodium"]},
                           "stone_mm": {"type": "number", "min": 0, "max": 8}}},
    "chain": {"fields": {"link_style": {"type": "enum", "values": ["cable", "curb", "figaro"]},
                         "links": {"type": "integer", "min": 2, "max": 80},
                         "link_length_mm": {"type": "number", "min": 2, "max": 16},
                         "wire_mm": {"type": "number", "min": 0.5, "max": 3},
                         "clasp": {"type": "boolean"}}},
    "bracelet": {"fields": {"style": {"type": "enum", "values": ["bangle", "cuff", "link"]},
                            "inner_diameter_mm": {"type": "number", "min": 40, "max": 80},
                            "band_width_mm": {"type": "number", "min": 2, "max": 20},
                            "thickness_mm": {"type": "number", "min": 1, "max": 5}}},
    "brooch": {"fields": {"width_mm": {"type": "number", "min": 12, "max": 90},
                          "height_mm": {"type": "number", "min": 8, "max": 60},
                          "stones": {"type": "integer", "min": 0, "max": 15},
                          "stone_mm": {"type": "number", "min": 1, "max": 5}}},
}


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "version": "0.1.0",
            "engine": "manifold3d + trimesh",
            "capabilities": ["ring", "earring", "chain", "bracelet", "brooch",
                             "resize", "validate", "manufacture", "export"],
            "profiles": list(PROFILES), "size_systems": list(SIZE_SYSTEMS),
            "heads": list(HEAD_TYPES),
            "time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}


@app.get("/api/schema")
def schema() -> dict:
    return _jsonable({"design": DESIGN_SCHEMA, "profiles": PROFILES,
                      "size_systems": SIZE_SYSTEMS})


def _validate_spec(category: str, spec: dict) -> None:
    """Reject a request the engine cannot honour, instead of silently building something.

    A design tool that quietly accepts a 0.1 mm band and then reports a wall failure has
    hidden the problem in the wrong place: the geometry is invalid, not merely thin.
    """
    fields = DESIGN_SCHEMA.get(category, {}).get("fields", {})
    for name, rule in fields.items():
        if name not in spec or spec[name] is None:
            continue
        val = spec[name]
        kind = rule["type"]
        if kind in ("number", "integer"):
            try:
                f = float(val)
            except (TypeError, ValueError):
                raise HTTPException(422, f"{name} must be a number, got {val!r}")
            if kind == "integer" and abs(f - round(f)) > 1e-9:
                raise HTTPException(422, f"{name} must be an integer, got {val!r}")
            lo, hi = rule.get("min"), rule.get("max")
            if lo is not None and f < lo:
                raise HTTPException(422, f"{name}={f} is below the minimum {lo} mm this "
                                         "engine builds")
            if hi is not None and f > hi:
                raise HTTPException(422, f"{name}={f} is above the maximum {hi} mm this "
                                         "engine builds")
        elif kind == "enum" and str(val) not in rule["values"]:
            raise HTTPException(422, f"{name}={val!r} is not one of {rule['values']}")
    if category == "ring":
        w = float(spec.get("band_width_mm") or 6.0)
        t = float(spec.get("band_thickness_mm") or 2.0)
        if w < 2 * t * 0.6:
            raise HTTPException(
                422, f"a {w} mm wide band cannot carry a {t} mm section: the seat pocket "
                     "would remove the shank. Widen the band or thin the section.")


def _build_from_spec(category: str, spec: dict) -> tuple[dict, dict]:
    _validate_spec(category, spec)
    category = (category or "ring").lower()
    if category == "ring" and spec.get("family") == "filigree":
        from ..cad.filigree import FiligreeDesign, build as build_filigree
        d = FiligreeDesign(
            size_system=spec.get("size_system", "us"), size=str(spec.get("size", "7")),
            metal=spec.get("metal", "gold_18k_yellow"),
            arc_deg=float(spec.get("filigree_arc_deg", 82.0)),
            height_mm=float(spec.get("filigree_height_mm", 26.0)),
            hole_r_mm=float(spec.get("filigree_hole_r_mm", 0.72)),
            web_mm=float(spec.get("filigree_web_mm", 0.66)),
            sheet_mm=float(spec.get("filigree_sheet_mm", 1.0)),
        )
        return build_filigree(d), {"category": "filigree"}
    if category == "ring":
        stone = StoneSpec(
            cut=spec.get("stone_cut", "round_brilliant"),
            length_mm=float(spec.get("stone_length_mm", 6.5)),
            material=spec.get("stone_material", "diamond"))
        design = RingDesign(
            size_system=spec.get("size_system", "us"),
            size=str(spec.get("size", "7")),
            profile=spec.get("profile", "flat"),
            head=spec.get("head", "prong4"),
            metal=spec.get("metal", "gold_18k_yellow"),
            band_width_mm=spec.get("band_width_mm"),
            band_thickness_mm=spec.get("band_thickness_mm"),
            stone=stone,
            pavé=bool(spec.get("pave", False)),
            pavé_stone_mm=float(spec.get("pave_stone_mm", 1.3)),
        )
        return build_ring(design), {"category": "ring"}
    if category == "earring":
        d = EarringDesign(style=spec.get("style", "hoop"),
                          diameter_mm=float(spec.get("diameter_mm", 20)),
                          wire_mm=float(spec.get("wire_mm", 1.6)),
                          metal=spec.get("metal", "gold_18k_white_rhodium"),
                          stone_mm=float(spec["stone_mm"]) if spec.get("stone_mm") else None)
        return build_earring_pair(d), {"category": "earring"}
    if category == "chain":
        d = ChainDesign(link_style=spec.get("link_style", "cable"),
                        links=int(spec.get("links", 12)),
                        link_length_mm=float(spec.get("link_length_mm", 5.6)),
                        wire_mm=float(spec.get("wire_mm", 1.2)),
                        clasp=bool(spec.get("clasp", True)))
        return build_chain(d), {"category": "chain"}
    if category == "bracelet":
        d = BraceletDesign(style=spec.get("style", "bangle"),
                           inner_diameter_mm=float(spec.get("inner_diameter_mm", 60)),
                           band_width_mm=float(spec.get("band_width_mm", 4)),
                           thickness_mm=float(spec.get("thickness_mm", 2.2)))
        return build_bracelet(d), {"category": "bracelet"}
    if category == "brooch":
        d = BroochDesign(width_mm=float(spec.get("width_mm", 42)),
                         height_mm=float(spec.get("height_mm", 26)),
                         stones=int(spec.get("stones", 7)),
                         stone_mm=float(spec.get("stone_mm", 2.6)))
        return build_brooch(d), {"category": "brooch"}
    raise HTTPException(404, f"unknown category {category!r}; have ring, earring, chain, "
                             "bracelet, brooch")


_SCENE_CACHE: dict[str, bytes] = {}


def _scene_bytes(category: str, spec: dict) -> tuple[bytes, dict]:
    obj, meta = _build_from_spec(category, spec)
    payload = _built(obj)
    meshes: dict[str, trimesh.Trimesh] = {"metal": obj["metal"]}
    if category == "ring":
        for p in obj["parts"]:
            if p.role in ("stone", "halo", "pave"):
                meshes.setdefault(p.material, trimesh.Trimesh(
                    vertices=np.zeros((0, 3)), faces=np.zeros((0, 3), int)))
                meshes[p.material] = trimesh.util.concatenate(
                    [meshes[p.material], p.mesh]) if len(meshes[p.material].faces) else p.mesh
    else:
        for p in obj["parts"]:
            if p.role in ("stone", "halo", "pave"):
                meshes.setdefault(p.material, p.mesh)
    records = _material_records(obj, category)
    glb = _scene(meshes, records)
    payload["mesh_names"] = list(meshes)
    payload["mesh_stats"] = {
        name: {"triangles": int(len(m.faces)), "vertices": int(len(m.vertices)),
               "watertight": bool(m.is_watertight)}
        for name, m in meshes.items()
    }
    return glb, payload


@app.post("/api/design")
def design(body: dict = Body(...)) -> JSONResponse:
    """Build a design. The body is ``{"category": ..., "spec": {...}}``.

    The envelope is unwrapped HERE. Passing the envelope straight through as the spec -
    which an earlier version did - silently ignored every parameter, so an impossible
    request came back as a perfectly valid default ring.
    """
    category = body.get("category", "ring")
    spec = body.get("spec", body)
    spec = {k: v for k, v in spec.items() if k != "category"}
    try:
        _, payload = _scene_bytes(category, spec)
    except HTTPException:
        raise
    except Exception as exc:                      # a real error is reported as a real error
        raise HTTPException(422, f"{type(exc).__name__}: {exc}")
    key = json.dumps({"c": category, "s": spec}, sort_keys=True)
    _SCENE_CACHE[key] = (json.dumps(payload, sort_keys=True), category, spec)
    payload["glb_url"] = "/api/glb?key=" + str(abs(hash(key)))
    _SCENE_BY_HASH[str(abs(hash(key)))] = (category, spec)
    return JSONResponse(payload)


_SCENE_BY_HASH: dict[str, tuple[str, dict]] = {}


@app.get("/api/glb")
def glb(key: str = Query(...)) -> Response:
    if key not in _SCENE_BY_HASH:
        raise HTTPException(404, "no scene cached under this key; POST /api/design first")
    category, spec = _SCENE_BY_HASH[key]
    data, _ = _scene_bytes(category, spec)
    return Response(content=data, media_type="model/gltf-binary",
                    headers={"Content-Disposition": f'inline; filename="{category}.glb"'})


@app.post("/api/resize")
def resize(spec: dict = Body(...)) -> JSONResponse:
    """Resize the CURRENT design and report the measured result. Never a uniform scale."""
    target = spec.get("target", {})
    system = target.get("system", "us")
    value = target.get("value", "8")
    base = spec.get("design", {})
    try:
        stone = StoneSpec(cut=base.get("stone_cut", "round_brilliant"),
                          length_mm=float(base.get("stone_length_mm", 6.5)),
                          material=base.get("stone_material", "diamond"))
        d = RingDesign(size_system=base.get("size_system", "us"),
                       size=str(base.get("size", "7")),
                       profile=base.get("profile", "flat"), head=base.get("head", "prong4"),
                       metal=base.get("metal", "gold_18k_yellow"),
                       band_width_mm=base.get("band_width_mm"),
                       band_thickness_mm=base.get("band_thickness_mm"), stone=stone)
        from ..cad.resize import resize_ring
        res = resize_ring(d, system, value)
        out = _jsonable(res["report"])
        out["glb_url"] = "/api/resize/glb?" + "&".join(
            f"{k}={v}" for k, v in {"system": system, "value": value,
                                    "head": d.head, "profile": d.profile}.items())
        new_spec = dict(base)
        new_spec.update({"category": "ring", "size_system": system, "size": str(value)})
        key = str(abs(hash(json.dumps(new_spec, sort_keys=True))))
        _SCENE_BY_HASH[key] = ("ring", new_spec)
        out["glb_url"] = f"/api/glb?key={key}"
        return JSONResponse(out)
    except Exception as exc:
        raise HTTPException(422, f"{type(exc).__name__}: {exc}")


@app.get("/api/export")
def export(category: str = Query("ring"), fmt: str = Query("stl"),
           spec_json: str = Query("{}")) -> Response:
    """Export the real geometry in the requested format, then re-open it to verify."""
    spec = json.loads(spec_json or "{}")
    obj, _ = _build_from_spec(category, spec)
    stones = {}
    for p in obj["parts"]:
        if p.role in ("stone", "halo", "pave"):
            stones.setdefault(p.material, []).append(p.mesh)
    mats = {"metal": metal(getattr(obj.get("design"), "metal", "gold_18k_yellow"))}
    for k in stones:
        mats[k] = gemstone(k)
    tmp = Path(tempfile.mkdtemp(prefix="jf_export_"))
    res = export_all(obj["metal"], stones, mats, tmp, "viewer")
    want = {"stl": "stl", "glb": "glb", "gltf": "gltf", "obj": "obj", "3mf": "3mf"}.get(fmt)
    if want is None:
        raise HTTPException(422, f"unsupported format {fmt!r}")
    files = [f for f in res.files if f["path"].endswith("." + want)]
    if not files:
        raise HTTPException(500, f"export did not produce a .{want} file")
    path = Path(files[0]["path"])
    media = {"stl": "model/stl", "glb": "model/gltf-binary", "gltf": "model/gltf+json",
             "obj": "text/plain", "3mf": "model/3mf"}[want]
    return FileResponse(str(path), media_type=media, filename=path.name)


@app.get("/api/sizes")
def sizes() -> dict:
    return _jsonable({"systems": SIZE_SYSTEMS,
                      "reference": {f"{s}-{v}": resolve(s, v).as_dict()
                                    for s, v in [("us", "5"), ("us", "7"), ("us", "9"),
                                                 ("uk", "N"), ("iso", "54"),
                                                 ("diameter", "17.3")]}})


@app.get("/api/materials")
def materials() -> dict:
    return _jsonable({"metals": list_metals(), "gemstones": list_gemstones()})


# --------------------------------------------------------------------------- static UI

if VENDOR.exists():
    app.mount("/vendor", StaticFiles(directory=str(VENDOR)), name="vendor")


@app.get("/", response_class=HTMLResponse)
def index() -> HTMLResponse:
    return HTMLResponse((HERE / "index.html").read_text())
