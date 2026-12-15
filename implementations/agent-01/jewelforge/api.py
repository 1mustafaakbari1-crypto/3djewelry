"""JEWELFORGE INDUSTRIAL FastAPI Application Server (Sections 11, 17, 18).

Serves the interactive Three.js PBR web application + complete parametric CAD,
image reconstruction, sizing, physics, manufacturing, validation, and export API.
"""

from __future__ import annotations

from collections import OrderedDict
import copy
import json
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple
from fastapi import FastAPI, HTTPException, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from jewelforge import __version__ as APP_VERSION, ENGINE_NAME
from jewelforge.materials import list_materials, METALS, GEMSTONES
from jewelforge.sizing import get_conversion_table, RING_PROFILES, parse_ring_size
from jewelforge.cad.assemblies import (
    BUILDERS,
    RING_TYPES,
    build_jewelry_assembly,
    resize_ring_assembly,
    generate_ring_size_family,
)
from jewelforge.validation import validate_assembly, repair_mesh_safely, evaluate_release_gate
from jewelforge.physics import run_full_physics_suite
from jewelforge.manufacturing import assess_manufacturing, list_manufacturing_profiles
from jewelforge.exporters import export_all_deliverables
from jewelforge.reconstruction import reconstruct_from_images
from jewelforge.critic import render_inspection_sheet, run_independent_critic_loop
from jewelforge.projects import ProjectStore

BASE_DIR = Path(__file__).resolve().parent.parent
ROOT_DIR = Path(__file__).resolve().parents[3]
WEB_DIR = BASE_DIR / "web"
DATA_DIR = BASE_DIR / "data" / "projects"

store = ProjectStore(DATA_DIR)

app = FastAPI(
    title="JEWELFORGE INDUSTRIAL — Agent-01 Engineering Platform",
    version=APP_VERSION,
    description="Parametric Jewelry CAD, Image-to-3D Reconstruction, Physics, Manufacturing QC & PBR Web Viewer",
)

# Permissive CORS for Arena live preview proxy host (expose Content-Disposition for fetch/Blob exports)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition", "Content-Length", "X-Enhance-Meta"],
)
# GZip compression slashes JS/HTML/GLB/OBJ/STL/STEP payload sizes by ~3.5x-4x on the wire!
app.add_middleware(GZipMiddleware, minimum_size=500, compresslevel=6)


@app.get("/vendor/three-bundle.js")
def serve_three_bundle_cached():
    p = WEB_DIR / "vendor" / "three-bundle.js"
    if not p.exists():
        raise HTTPException(status_code=404, detail="three-bundle.js not found")
    return FileResponse(
        str(p),
        media_type="application/javascript; charset=utf-8",
        headers={"Cache-Control": "public, max-age=604800, immutable"},
    )


if (WEB_DIR / "vendor").exists():
    app.mount("/vendor", StaticFiles(directory=str(WEB_DIR / "vendor")), name="vendor")
if (WEB_DIR / "static").exists():
    app.mount("/static", StaticFiles(directory=str(WEB_DIR / "static")), name="static")
app.mount("/implementations/agent-01/web", StaticFiles(directory=str(WEB_DIR)), name="workspace-web-assets")
SHOWCASE_DIR = BASE_DIR / "data" / "showcase"
SHOWCASE_DIR.mkdir(parents=True, exist_ok=True)
# Serve the static archive's relative asset paths under the same origin as the hub.
app.mount("/implementations/agent-01/data/showcase", StaticFiles(directory=str(SHOWCASE_DIR)), name="archive-showcase-assets")
WORKSPACE_EXPORTS_DIR = BASE_DIR.parent.parent / "exports"
_EXPORT_BYTE_CACHE: "OrderedDict[Tuple[str, str, int], Tuple[bytes, str]]" = OrderedDict()
_EXPORT_CACHE_MAX = 4


@app.get("/showcase-assets/{ring_id}/model.glb")
def serve_showcase_glb_cached(ring_id: str):
    """Serve compact GLB with long-lived browser caching (cache-busted cleanly via ?v=<mtime>)."""
    safe_id = Path(ring_id).name
    p = SHOWCASE_DIR / safe_id / "model.glb"
    if not p.exists():
        raise HTTPException(status_code=404, detail=f"GLB for {safe_id} not found")
    st = p.stat()
    etag = f'"{st.st_mtime_ns}-{st.st_size}"'
    return FileResponse(
        str(p),
        media_type="model/gltf-binary",
        headers={
            "Cache-Control": "public, max-age=86400",
            "ETag": etag,
        },
    )


@app.get("/showcase-assets/{ring_id}/model.obj")
def stream_showcase_obj(ring_id: str):
    """Stream editable multi-part grouped Wavefront OBJ (separate editable objects: shank, crown, prongs, gemstones)."""
    from jewelforge.showcase_engine import export_editable_grouped_obj

    safe_id = Path(ring_id).name
    rdir = SHOWCASE_DIR / safe_id
    if not (rdir / "model.3mf").exists() and not (rdir / "model.glb").exists():
        raise HTTPException(status_code=404, detail=f"Ring {safe_id} not found")
    obj_bytes = export_editable_grouped_obj(rdir)
    return Response(
        content=obj_bytes,
        media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{safe_id}_editable.obj"'},
    )


@app.get("/showcase-assets/{ring_id}/editable_cad_bundle.zip")
def download_showcase_bundle(ring_id: str):
    """Stream complete editable CAD bundle ZIP (grouped OBJ, multi-part 3MF, castable STL, GLB, STEP, JSON recipe)."""
    from jewelforge.showcase_engine import export_editable_cad_bundle_zip

    safe_id = Path(ring_id).name
    rdir = SHOWCASE_DIR / safe_id
    if not (rdir / "model.glb").exists():
        raise HTTPException(status_code=404, detail=f"Editable CAD bundle for {safe_id} not found")
    zip_bytes = export_editable_cad_bundle_zip(rdir, safe_id)
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{safe_id}_editable_cad_bundle.zip"'},
    )


@app.get("/showcase-assets/{ring_id}/model.3mf")
def download_showcase_3mf(ring_id: str):
    """Stream lossless multi-part 3MF from disk or multi-node GLB."""
    from jewelforge.showcase_engine import export_3mf_bytes

    safe_id = Path(ring_id).name
    rdir = SHOWCASE_DIR / safe_id
    if not rdir.exists():
        raise HTTPException(status_code=404, detail=f"3MF for {safe_id} not found")
    data = export_3mf_bytes(rdir)
    return Response(
        content=data,
        media_type="model/3mf",
        headers={
            "Content-Disposition": f'attachment; filename="{safe_id}_multipart.3mf"',
            "Cache-Control": "no-store",
        },
    )


@app.get("/showcase-assets/{ring_id}/model.step")
def download_showcase_step(ring_id: str):
    from jewelforge.showcase_engine import export_editable_step

    safe_id = Path(ring_id).name
    rdir = SHOWCASE_DIR / safe_id
    if not (rdir / "model.glb").exists() and not (rdir / "castable.stl").exists():
        raise HTTPException(status_code=404, detail=f"STEP for {safe_id} not found")
    step_bytes = export_editable_step(rdir, safe_id)
    return Response(
        content=step_bytes,
        media_type="application/step",
        headers={"Content-Disposition": f'attachment; filename="{safe_id}_cad.step"'},
    )


@app.get("/showcase-assets/{ring_id}/castable.stl")
def download_showcase_stl(ring_id: str):
    """Stream watertight castable metal STL directly from disk or multi-node GLB."""
    from jewelforge.showcase_engine import export_castable_stl_bytes

    safe_id = Path(ring_id).name
    rdir = SHOWCASE_DIR / safe_id
    if not rdir.exists():
        raise HTTPException(status_code=404, detail=f"STL for {safe_id} not found")
    data = export_castable_stl_bytes(rdir)
    return Response(
        content=data,
        media_type="model/stl",
        headers={
            "Content-Disposition": f'attachment; filename="{safe_id}_castable_metal.stl"',
            "Cache-Control": "no-store",
        },
    )


@app.get("/showcase-assets/{ring_id}/recipe.json")
def download_showcase_recipe(ring_id: str):
    safe_id = Path(ring_id).name
    p = SHOWCASE_DIR / safe_id / "recipe.json"
    if not p.exists():
        raise HTTPException(status_code=404, detail=f"Recipe for {safe_id} not found")
    return FileResponse(str(p), media_type="application/json", filename=f"{safe_id}_parametric_recipe.json")


def _serve_ref_jpg(ring_id: str, fname: str):
    safe_id = Path(ring_id).name
    cand = SHOWCASE_DIR / safe_id / fname
    if not cand.exists():
        suffix = fname.replace("reference", "").replace(".jpg", "")
        fallback = WEB_DIR / "static" / "refs" / f"{safe_id}{suffix}.jpg"
        if fallback.exists():
            cand = fallback
        else:
            raise HTTPException(status_code=404, detail=f"Reference image '{fname}' not found for '{safe_id}'")
    st = cand.stat()
    return FileResponse(
        str(cand),
        media_type="image/jpeg",
        headers={
            "Cache-Control": "public, max-age=3600",
            "ETag": f'"{st.st_mtime_ns}-{st.st_size}"',
        },
    )


@app.get("/showcase-assets/{ring_id}/reference.jpg")
def serve_showcase_ref_main(ring_id: str):
    return _serve_ref_jpg(ring_id, "reference.jpg")


@app.get("/showcase-assets/{ring_id}/reference_side.jpg")
def serve_showcase_ref_side(ring_id: str):
    return _serve_ref_jpg(ring_id, "reference_side.jpg")


@app.get("/showcase-assets/{ring_id}/reference_angle.jpg")
def serve_showcase_ref_angle(ring_id: str):
    return _serve_ref_jpg(ring_id, "reference_angle.jpg")


class ShowcaseCustomizeRequest(BaseModel):
    ring_id: str
    size_system: str = "us"
    size_value: Any = 7.0
    scale_xy: Optional[float] = None
    sheet_thickness_mm: Optional[float] = None
    band_width_mm: Optional[float] = None
    band_thickness_mm: Optional[float] = None
    dome_height_mm: Optional[float] = None
    edge_softness: Optional[float] = None
    surface_roughness: Optional[float] = None
    stone_mode: Optional[str] = None
    stone_material: Optional[str] = None
    stone_size_mm: Optional[float] = None
    metal_material: Optional[str] = None
    alloy: Optional[str] = None
    part_transforms: Optional[Dict[str, Any]] = None
    fast_qc: bool = True


def _update_collection_manifest(rec: Dict[str, Any]) -> None:
    cpath = SHOWCASE_DIR / "collection.json"
    items: List[Dict[str, Any]] = []
    if cpath.exists():
        try:
            items = json.loads(cpath.read_text(encoding="utf-8"))
        except Exception:
            items = []
    updated = False
    for idx, it in enumerate(items):
        if it.get("id") == rec["id"]:
            items[idx] = rec
            updated = True
            break
    if not updated:
        items.append(rec)
    cpath.write_text(json.dumps(items, indent=2), encoding="utf-8")


GOOGLE_DRIVE_FOLDER_URL = "https://drive.google.com/drive/folders/1uIMAOqxDTdSKN38axyfzq55TgH8Q4MMk"
FLORAL_30_MASTER_DRIVE_ID = "1kyTnSfhcGeO8ftlzbyS269UsflSA1c7Y"


def _drive_id_for_ring(ring_id: str) -> Optional[str]:
    if ring_id in GOOGLE_DRIVE_CAD_IDS:
        return GOOGLE_DRIVE_CAD_IDS[ring_id]
    if ring_id.startswith("fl_"):
        return FLORAL_30_MASTER_DRIVE_ID
    return None

GOOGLE_DRIVE_CAD_IDS: Dict[str, str] = {
    "ring_6_artdeco_1920": "15DVXGNmCyC25FI4_Uxn8Ch0KzNbZ7yj9",
    "ring_0_original": "1p6aHLfJYnoWt-9i8PflGPFMGzYGDSfhB",
    "ring_1_sunburst": "10MY8kWG6DfPBQB9_9MoAmueEdmndialz",
    "ring_2_scalloped": "1aQxZjU49U8PBTr1FgOdBeEBDg8ssEJL2",
    "ring_3_mandala": "1tDt8m98eIRukWw3A7ypYqiajb1okdnXZ",
    "ring_4_marquise_diamond": "1vMdGoMV6UdbW7_GNY5NdNuyAv5HLSXMr",
    "ring_5_floral_diamond": "13qM18RgnbpTLAY_MMc8qhMqHQrLkT9fa",
    "ring_7_indian_rajkamal_kundan": "1fdkPJJkr7r3FT3nMspcBGui_nc2JZv0z",
    "ring_8_indian_rajmohini_paisley": "102Gl2MrKSWnKks8Ys3lzfRXxVbn-sl1c",
    "ring_9_indian_rajwadi_butterfly": "1mjExmMJQ2CXBeYsZbz2PsNfWnkFGI2OI",
    "ring_10_indian_jaali_dome": "1_Ee-3z7bbWXWJjDEiR5tdW_kOvCDQs3t",
    "ring_11_indian_bridal_band": "1TNfDHt_l84tyAlMn2ZwBiRvaLI_wRt5u",
    "ring_12_arabic_alfanan_diamond": "1zU_iz7hctAq1DWLUYx5u4Mkc03JOXm10",
    "ring_13_arabic_mashrabiya_panel": "11mOHqcwH1CaEjTrDTFZVzZ5bHSIz-4Ym",
    "ring_14_arabic_bahraini_oval": "1qIo8BJxpJdFKbhtkX5kacrKFDhKdzl43",
    "ring_15_arabic_bahraini_navette": "1W8jX2IKzj-naIb6ywelxjkSxhQkLxPBb",
    "ring_16_arabic_calligraphy_lace": "1oQx08pfBaCbOvcgvT_kOxMM8cthTh-fH",
}


@app.get("/api/showcase/collection")
def get_showcase_collection():
    cpath = SHOWCASE_DIR / "collection.json"
    if not cpath.exists():
        return {"rings": [], "drive_folder_url": GOOGLE_DRIVE_FOLDER_URL}
    rings = json.loads(cpath.read_text(encoding="utf-8"))
    for r in rings:
        rid = r.get("id", "")
        # The Atelier consumes a compact viewer schema, while the archive catalog
        # uses model_url/preview_url/title. Bridge those fields here so catalog
        # concepts render exactly like the older hand-curated entries.
        r.setdefault("name", r.get("short") or r.get("title") or rid)
        if not r.get("glb_url"):
            r["glb_url"] = r.get("model_url") or f"/showcase-assets/{rid}/model.glb"
        preview_url = r.get("preview_url") or ""
        image_url = r.get("reference_image_url") or ""
        if r.get("concept_only"):
            # Listing pages are not image sources. Prefer a direct reference photo
            # when present, and always keep the local concept render as fallback.
            # Keep the curated Atelier reference pane on the crisp local studio
            # renders; source-page/candidate photos remain linked separately and
            # are not presented as verified product photography.
            r["reference_url"] = preview_url or image_url
            r["ref_url"] = r["reference_url"]
            valid_views = [
                view for view in r.get("ref_views", [])
                if str(view.get("url", "")).split("?", 1)[0].lower().endswith(
                    (".jpg", ".jpeg", ".png", ".webp", ".gif")
                )
            ]
            if preview_url and not any(view.get("url") == preview_url for view in valid_views):
                valid_views.append({"label": "3D concept render", "url": preview_url})
            r["ref_views"] = valid_views or ([{"label": "3D concept render", "url": preview_url}] if preview_url else [])
        elif not r.get("reference_url"):
            r["reference_url"] = r.get("ref_url") or image_url or preview_url
        glb_p = SHOWCASE_DIR / rid / "model.glb"
        if glb_p.exists():
            st = glb_p.stat()
            r["glb_ver"] = int(st.st_mtime_ns // 1_000_000)
            r["glb_size_kb"] = round(st.st_size / 1024.0, 1)
        fid = _drive_id_for_ring(rid)
        if fid:
            r["drive_download_url"] = f"https://drive.google.com/uc?id={fid}&export=download"
            r["drive_view_url"] = f"https://drive.google.com/file/d/{fid}/view"
    return {"rings": rings, "drive_folder_url": GOOGLE_DRIVE_FOLDER_URL}


def _build_cached_export_bytes(safe_id: str, fmt_l: str) -> Tuple[bytes, str]:
    """Generate (or return cached) binary CAD payload for a showcase ring."""
    from jewelforge.showcase_engine import (
        export_3mf_bytes,
        export_castable_stl_bytes,
        export_editable_cad_bundle_zip,
        export_editable_grouped_obj,
        export_editable_step,
        export_materials_mtl,
    )

    rdir = SHOWCASE_DIR / safe_id
    if not rdir.exists():
        raise HTTPException(status_code=404, detail=f"Ring '{safe_id}' not found")

    glb_p = rdir / "model.glb"
    mtime_key = glb_p.stat().st_mtime_ns if glb_p.exists() else 0
    cache_key = (safe_id, fmt_l, mtime_key)
    if cache_key in _EXPORT_BYTE_CACHE:
        _EXPORT_BYTE_CACHE.move_to_end(cache_key)
        return _EXPORT_BYTE_CACHE[cache_key]

    if fmt_l == "zip":
        data = export_editable_cad_bundle_zip(rdir, safe_id)
        fname = f"{safe_id}_production_cad.zip"
    elif fmt_l == "obj":
        data = export_editable_grouped_obj(rdir, safe_id)
        fname = f"{safe_id}_editable.obj"
    elif fmt_l == "mtl":
        data = export_materials_mtl(rdir, safe_id)
        fname = f"{safe_id}_materials.mtl"
    elif fmt_l == "step":
        data = export_editable_step(rdir, safe_id)
        fname = f"{safe_id}_solid.step"
    elif fmt_l == "stl":
        data = export_castable_stl_bytes(rdir)
        fname = f"{safe_id}_castable.stl"
    elif fmt_l == "3mf":
        data = export_3mf_bytes(rdir)
        fname = f"{safe_id}_multipart.3mf"
    elif fmt_l == "glb":
        if not glb_p.exists():
            raise HTTPException(status_code=404, detail="GLB not found")
        data = glb_p.read_bytes()
        fname = f"{safe_id}_3d.glb"
    elif fmt_l == "json":
        p = rdir / "recipe.json"
        if not p.exists():
            raise HTTPException(status_code=404, detail="Recipe JSON not found")
        data = p.read_bytes()
        fname = f"{safe_id}_parameters.json"
    else:
        raise HTTPException(status_code=400, detail=f"Unsupported export format '{fmt_l}'")

    _EXPORT_BYTE_CACHE[cache_key] = (data, fname)
    while len(_EXPORT_BYTE_CACHE) > _EXPORT_CACHE_MAX:
        _EXPORT_BYTE_CACHE.popitem(last=False)
    return data, fname


@app.get("/api/showcase/download/{ring_id}/{fmt}")
def download_showcase_direct(ring_id: str, fmt: str):
    """Universal cross-browser direct download endpoint: streams all CAD formats cleanly
    with Content-Disposition: attachment + Access-Control-Expose-Headers.
    """
    safe_id = Path(ring_id).name
    fmt_l = fmt.lower().strip()
    data, fname = _build_cached_export_bytes(safe_id, fmt_l)
    return Response(
        content=data,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f'attachment; filename="{fname}"; filename*=UTF-8\'\'{fname}',
            "Content-Length": str(len(data)),
            "Access-Control-Expose-Headers": "Content-Disposition, Content-Length",
            "Cache-Control": "no-store, no-cache, must-revalidate",
            "X-Content-Type-Options": "nosniff",
        },
    )


@app.post("/api/showcase/save-to-workspace/{ring_id}/{fmt}")
def save_showcase_export_to_workspace(ring_id: str, fmt: str):
    """Persist the exported CAD file directly into /home/user/3djewelry/exports/ so it is
    always saved on disk and downloadable natively from the workspace file tree even when
    an embedded browser iframe restricts browser downloads/popups.
    """
    safe_id = Path(ring_id).name
    fmt_l = fmt.lower().strip()
    data, fname = _build_cached_export_bytes(safe_id, fmt_l)
    WORKSPACE_EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = WORKSPACE_EXPORTS_DIR / fname
    out_path.write_bytes(data)
    # Keep at most 3 latest files in exports/ so workspace stays strictly under 100 MB
    existing = sorted(WORKSPACE_EXPORTS_DIR.glob("*"), key=lambda p: p.stat().st_mtime, reverse=True)
    for stale in existing[3:]:
        if stale.is_file():
            stale.unlink(missing_ok=True)
    fid = _drive_id_for_ring(safe_id)
    return {
        "ok": True,
        "filename": fname,
        "saved_path": f"exports/{fname}",
        "size_bytes": len(data),
        "direct_download_url": f"/api/showcase/download/{safe_id}/{fmt_l}",
        "drive_download_url": f"https://drive.google.com/uc?id={fid}&export=download" if fid else None,
    }


@app.get("/download/{ring_id}/{fmt}", response_class=HTMLResponse)
def download_top_level_page(ring_id: str, fmt: str):
    """Top-level browser tab download landing page: bypasses sandboxed preview iframe
    download restrictions by running in a top-level tab and auto-triggering native OS save!
    """
    safe_id = Path(ring_id).name
    fmt_l = fmt.lower().strip()
    if fmt_l not in ("zip", "obj", "mtl", "stl", "3mf", "step", "glb", "json"):
        raise HTTPException(status_code=400, detail=f"Unsupported format '{fmt}'")
    rdir = SHOWCASE_DIR / safe_id
    if not rdir.exists():
        raise HTTPException(status_code=404, detail=f"Ring '{safe_id}' not found")
    api_url = f"/api/showcase/download/{safe_id}/{fmt_l}"
    fid = _drive_id_for_ring(safe_id)
    drive_html = (
        f'<a class="btn sec" href="https://drive.google.com/uc?id={fid}&export=download" target="_blank" rel="noopener">Download Full ZIP from Google Drive</a>'
        if fid else ""
    )
    html = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Downloading {safe_id} ({fmt_l.upper()}) — Atelier 3D</title>
<style>
  body{{margin:0;min-height:100vh;display:grid;place-items:center;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;background:#faf8f4;color:#1b1917}}
  .card{{max-width:460px;padding:32px;border-radius:18px;background:#fff;border:1px solid #e7e1d6;box-shadow:0 18px 50px rgba(0,0,0,.07);text-align:center}}
  h1{{margin:0 0 8px;font-size:20px;font-weight:600}}
  p{{margin:0 0 22px;font-size:14px;color:#57534e;line-height:1.5}}
  .btn{{display:inline-block;padding:12px 22px;border-radius:10px;background:#1c1917;color:#fff;text-decoration:none;font-size:14px;font-weight:600;margin:6px}}
  .btn.sec{{background:#f5efe4;color:#1c1917;border:1px solid #d6c8ad}}
</style></head>
<body><div class="card">
  <h1>Preparing Your CAD Download</h1>
  <p><strong>{safe_id}</strong> &middot; <strong>{fmt_l.upper()}</strong><br>Your download is starting automatically into your Downloads folder.</p>
  <a id="dl" class="btn" href="{api_url}" download>Save {fmt_l.upper()} File Now</a>
  {drive_html}
</div>
<script>
  window.addEventListener('DOMContentLoaded', () => {{
    setTimeout(() => {{ window.location.href = {json.dumps(api_url)}; }}, 180);
  }});
</script>
</body></html>"""
    return HTMLResponse(content=html, headers={"Cache-Control": "no-store"})


@app.get("/api/showcase/export-stats/{ring_id}")
def get_showcase_export_stats(ring_id: str):
    """Return exact CAD export file sizes & Google Drive 100 MB safety check for a showcase ring."""
    safe_id = Path(ring_id).name
    rdir = SHOWCASE_DIR / safe_id
    if not rdir.exists():
        raise HTTPException(status_code=404, detail=f"Ring '{safe_id}' not found")
    files = {
        "glb": rdir / "model.glb",
        "stl": rdir / "castable.stl",
        "3mf": rdir / "model.3mf",
        "json": rdir / "recipe.json",
        "zip": rdir / f"{safe_id}_editable_cad.zip",
    }
    sizes = {}
    total_bytes = 0
    for k, p in files.items():
        if p.exists():
            sz = p.stat().st_size
            sizes[k] = {"bytes": sz, "mb": round(sz / (1024 * 1024), 2)}
            total_bytes += sz
    return {
        "ring_id": safe_id,
        "formats": sizes,
        "total_mb": round(total_bytes / (1024 * 1024), 2),
        "under_drive_100mb_limit": all(v["mb"] < 100.0 for v in sizes.values()),
        "drive_limit_mb": 100.0,
    }


HISTORY_PATH = SHOWCASE_DIR / "history_backup.json"
CUSTOM_DIR = SHOWCASE_DIR / "custom_uploads"


def _load_history_entries() -> list:
    if not HISTORY_PATH.exists():
        return []
    try:
        data = json.loads(HISTORY_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save_history_entries(entries: list) -> None:
    HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    HISTORY_PATH.write_text(json.dumps(entries[:100], indent=2), encoding="utf-8")


class HistoryEntryRequest(BaseModel):
    action: str = "Snapshot"
    ring_id: str
    ring_name: str
    payload: Dict[str, Any] = Field(default_factory=dict)


@app.get("/api/showcase/history")
def list_showcase_history():
    return {"entries": _load_history_entries()}


@app.post("/api/showcase/history")
def save_showcase_history(req: HistoryEntryRequest):
    import time, uuid
    entries = _load_history_entries()
    entry = {
        "id": f"snap_{uuid.uuid4().hex[:10]}",
        "timestamp": int(time.time() * 1000),
        "action": req.action,
        "ring_id": req.ring_id,
        "ring_name": req.ring_name,
        "payload": req.payload,
    }
    entries.insert(0, entry)
    _save_history_entries(entries)
    return {"entry": entry, "count": len(entries)}


@app.delete("/api/showcase/history/{snap_id}")
def delete_showcase_history(snap_id: str):
    entries = [e for e in _load_history_entries() if e.get("id") != snap_id]
    _save_history_entries(entries)
    return {"ok": True, "count": len(entries)}


@app.get("/api/showcase/backup/download")
def download_full_history_backup():
    entries = _load_history_entries()
    raw = json.dumps({"studio": "Atelier 3D", "history": entries}, indent=2).encode("utf-8")
    return Response(
        content=raw,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": 'attachment; filename="atelier3d_history_backup.json"',
            "Cache-Control": "no-store",
        },
    )


@app.post("/api/showcase/upload-asset")
async def upload_custom_asset(file: UploadFile = File(...)):
    """Upload a custom 3D model (.obj, .glb, .stl) OR reference image (.png, .jpg, .webp) into the Top Asset Shelf."""
    import uuid, trimesh
    CUSTOM_DIR.mkdir(parents=True, exist_ok=True)
    orig_name = Path(file.filename or "upload").name
    ext = Path(orig_name).suffix.lower()
    raw = await file.read()
    uid = f"custom_{uuid.uuid4().hex[:8]}"

    if ext in (".png", ".jpg", ".jpeg", ".webp", ".gif"):
        from jewelforge.studio_renders_3side import analyze_gold_vs_nongold_air
        dest = CUSTOM_DIR / f"{uid}{ext}"
        dest.write_bytes(raw)
        mat_info = analyze_gold_vs_nongold_air(dest)
        return {
            "kind": "image",
            "id": uid,
            "name": Path(orig_name).stem[:26],
            "material_analysis": mat_info,
            "reference_url": f"/showcase-assets/custom_uploads/{dest.name}",
            "size_kb": round(len(raw) / 1024, 1),
        }

    if ext in (".obj", ".stl", ".glb", ".gltf", ".ply"):
        src = CUSTOM_DIR / f"{uid}{ext}"
        src.write_bytes(raw)
        if ext == ".glb":
            glb_name = src.name
        else:
            loaded = trimesh.load(str(src), force="scene")
            glb_path = CUSTOM_DIR / f"{uid}.glb"
            glb_path.write_bytes(loaded.export(file_type="glb"))
            glb_name = glb_path.name
        return {
            "kind": "model",
            "id": uid,
            "name": Path(orig_name).stem[:26],
            "glb_url": f"/showcase-assets/custom_uploads/{glb_name}",
            "source_url": f"/showcase-assets/custom_uploads/{src.name}",
            "size_kb": round(len(raw) / 1024, 1),
        }

    raise HTTPException(status_code=400, detail=f"Unsupported file format '{ext}'. Use OBJ, GLB, STL, PNG, or JPG.")


def _invalidate_export_cache(ring_id: str) -> None:
    stale_keys = [k for k in _EXPORT_BYTE_CACHE.keys() if k[0] == ring_id]
    for k in stale_keys:
        _EXPORT_BYTE_CACHE.pop(k, None)


def _attach_live_ring_meta(rec: Dict[str, Any], safe_id: str) -> Dict[str, Any]:
    import time
    bust = int(time.time() * 1000)
    resp = dict(rec)
    glb_p = SHOWCASE_DIR / safe_id / "model.glb"
    if glb_p.exists():
        st = glb_p.stat()
        resp["glb_ver"] = int(st.st_mtime_ns // 1_000_000)
        resp["glb_size_kb"] = round(st.st_size / 1024.0, 1)
    else:
        resp["glb_ver"] = bust
    fid = _drive_id_for_ring(safe_id)
    if fid:
        resp["drive_download_url"] = f"https://drive.google.com/uc?id={fid}&export=download"
        resp["drive_view_url"] = f"https://drive.google.com/file/d/{fid}/view"
    resp["cache_bust"] = bust
    resp["glb_url_live"] = f"{rec['glb_url']}?v={resp['glb_ver']}"
    return resp


@app.post("/api/showcase/customize")
def customize_showcase_ring(req: ShowcaseCustomizeRequest):
    """Rebuild any showcase ring live with custom finger size, delicacy/weight, alloy, or small diamonds + regenerate all editable CAD exports."""
    from jewelforge.showcase_engine import RING_CATALOG, build_and_export_showcase_ring

    safe_id = Path(req.ring_id).name
    if safe_id not in RING_CATALOG:
        raise HTTPException(status_code=404, detail=f"Unknown showcase ring_id '{safe_id}'")

    overrides: Dict[str, Any] = {
        "size_system": req.size_system,
        "size_value": req.size_value,
    }
    for k in (
        "scale_xy", "sheet_thickness_mm", "band_width_mm", "band_thickness_mm",
        "dome_height_mm", "edge_softness", "surface_roughness",
        "stone_mode", "stone_material", "stone_size_mm", "metal_material",
        "part_transforms",
    ):
        val = getattr(req, k)
        if val is not None:
            overrides[k] = val
    if req.metal_material is None and req.alloy is not None:
        overrides["metal_material"] = req.alloy

    rdir = SHOWCASE_DIR / safe_id
    try:
        rec = build_and_export_showcase_ring(safe_id, rdir, overrides=overrides, fast_qc=req.fast_qc)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Rebuild failed: {exc}")

    _invalidate_export_cache(safe_id)
    _update_collection_manifest(rec)
    return _attach_live_ring_meta(rec, safe_id)


@app.post("/api/showcase/reset/{ring_id}")
def reset_showcase_ring(ring_id: str):
    """Reset a showcase ring cleanly back to its delicate shop-standard defaults."""
    from jewelforge.showcase_engine import RING_CATALOG, build_and_export_showcase_ring

    safe_id = Path(ring_id).name
    if safe_id not in RING_CATALOG:
        raise HTTPException(status_code=404, detail=f"Unknown showcase ring_id '{safe_id}'")
    rec = build_and_export_showcase_ring(safe_id, SHOWCASE_DIR / safe_id, overrides=None, fast_qc=True)
    _invalidate_export_cache(safe_id)
    _update_collection_manifest(rec)
    return _attach_live_ring_meta(rec, safe_id)


class ShowcaseEnhanceRequest(BaseModel):
    iterations: int = 4
    max_delta_mm: float = 0.009


@app.post("/api/showcase/enhance/{ring_id}")
def enhance_showcase_ring(ring_id: str, req: ShowcaseEnhanceRequest = ShowcaseEnhanceRequest()):
    """Apply non-destructive Taubin volume-preserving micro-polish (<= 0.009 mm clamp — zero design change!)."""
    from jewelforge.showcase_engine import RING_CATALOG, enhance_showcase_mesh_taubin

    safe_id = Path(ring_id).name
    if safe_id not in RING_CATALOG:
        raise HTTPException(status_code=404, detail=f"Unknown showcase ring_id '{safe_id}'")
    try:
        return enhance_showcase_mesh_taubin(
            SHOWCASE_DIR / safe_id,
            safe_id,
            iterations=req.iterations,
            max_delta_mm=req.max_delta_mm,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Enhance failed: {exc}")


@app.post("/api/enhance-image")
async def enhance_input_image(
    ring_id: Optional[str] = Form(default=None),
    upscale: float = Form(default=1.5),
    denoise: float = Form(default=0.45),
    clarity: float = Form(default=0.50),
    sharpness: float = Form(default=0.60),
    white_balance: float = Form(default=0.30),
    file: Optional[UploadFile] = File(default=None),
):
    """Non-destructive Pro Input Image Enhancer (OpenCV Lanczos-4 + Bilateral + CIE-LAB CLAHE + Unsharp)."""
    from jewelforge.image_enhancer import enhance_jewelry_photo

    raw_bytes: Optional[bytes] = None
    fname = "enhanced_ring.png"
    if file is not None:
        raw_bytes = await file.read()
        fname = f"{Path(file.filename or 'ring').stem}_enhanced.png"
    elif ring_id:
        safe_id = Path(ring_id).name
        ref_path = SHOWCASE_DIR / safe_id / "reference.jpg"
        if not ref_path.exists():
            ref_path = WEB_DIR / "static" / "refs" / f"{safe_id}.jpg"
        if not ref_path.exists():
            raise HTTPException(status_code=404, detail=f"Input image not found for '{safe_id}'")
        raw_bytes = ref_path.read_bytes()
        fname = f"{safe_id}_enhanced.png"
    else:
        raise HTTPException(status_code=400, detail="Provide either 'file' or 'ring_id'")

    try:
        png_bytes, meta = enhance_jewelry_photo(
            raw_bytes,
            upscale=upscale,
            denoise=denoise,
            clarity=clarity,
            sharpness=sharpness,
            white_balance=white_balance,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Image enhance failed: {exc}")

    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={
            "Content-Disposition": f'inline; filename="{fname}"',
            "Cache-Control": "no-store",
            "X-Enhance-Meta": json.dumps(meta),
        },
    )


app.mount("/showcase-assets", StaticFiles(directory=str(SHOWCASE_DIR)), name="showcase-assets")


# ---------------------------------------------------------------------------
# Request Schemas
# ---------------------------------------------------------------------------

class CreateProjectRequest(BaseModel):
    name: str = "Untitled Jewelry Project"
    description: str = ""
    private: bool = True


class GenerateModelRequest(BaseModel):
    jewelry_type: str = "solitaire_ring"
    parameters: Dict[str, Any] = Field(default_factory=dict)
    manufacturing_profile: str = "castable_wax_40"
    include_step: bool = True
    render_inspection: bool = True


class ResizeRequest(BaseModel):
    source_version: Optional[int] = None
    target_system: str = "us"
    target_value: str | float = 8.0
    manufacturing_profile: str = "castable_wax_40"


class SizeFamilyRequest(BaseModel):
    source_version: Optional[int] = None
    size_system: str = "us"
    sizes: List[float | str] = Field(default_factory=lambda: [5.0, 6.0, 7.0, 8.0, 9.0, 10.0])


class MaterialUpdateRequest(BaseModel):
    source_version: Optional[int] = None
    metal_material: Optional[str] = None
    head_metal_material: Optional[str] = None
    gemstone_material: Optional[str] = None
    component_overrides: Dict[str, str] = Field(default_factory=dict)
    manufacturing_profile: Optional[str] = None


class AssessRequest(BaseModel):
    source_version: Optional[int] = None
    manufacturing_profile: str = "castable_wax_40"


class ApprovalRequest(BaseModel):
    version: Optional[int] = None
    reviewer_name: str
    reviewer_role: str = "Senior Bench Jeweler / CAD Engineer"
    notes: str = "Dimensions, prong thickness, and casting allowances reviewed."


# ---------------------------------------------------------------------------
# Internal Pipeline Helper
# ---------------------------------------------------------------------------

def _execute_and_persist_version(
    project_id: str,
    action: str,
    assembly,
    manufacturing_profile: str,
    include_step: bool = True,
    render_inspection: bool = True,
    reconstruction_report: Optional[Dict[str, Any]] = None,
    resize_report: Optional[Dict[str, Any]] = None,
    reference_image_bytes: Optional[bytes] = None,
) -> Dict[str, Any]:
    version, vdir = store.allocate_version_dir(project_id)

    # Run critic + automatic inspection/repair loop
    insp_path = (vdir / f"{assembly.jewelry_type}_inspection.png") if render_inspection else None
    critic = run_independent_critic_loop(
        assembly,
        inspection_png_path=insp_path,
        reference_image_bytes=reference_image_bytes,
    )
    validation = critic["final_validation"]
    physics = run_full_physics_suite(assembly)
    manufacturing = assess_manufacturing(assembly, profile_id=manufacturing_profile, validation_report=validation)
    release_gate = evaluate_release_gate(
        geometry_validation=validation,
        manufacturing_report=manufacturing,
        has_parametric_source=True,
        human_approved=False,
    )

    exports = export_all_deliverables(
        assembly=assembly,
        out_dir=vdir,
        validation_report=validation,
        physics_report=physics,
        manufacturing_report=manufacturing,
        release_gate=release_gate,
        repair_log={"repairs_attempted": critic["repairs_attempted"], "logs": critic["repair_logs"]},
        reconstruction_report=reconstruction_report,
        include_step=include_step,
    )

    return store.record_version(
        project_id=project_id,
        version=version,
        action=action,
        jewelry_type=assembly.jewelry_type,
        parameters=assembly.parameters,
        manufacturing_profile=manufacturing_profile,
        assembly_meta=assembly.to_metadata(),
        validation=validation,
        physics=physics,
        manufacturing=manufacturing,
        release_gate=release_gate,
        exports=exports,
        inspection_render=critic["inspection_render"],
        repair_log={
            "repairs_attempted": critic["repairs_attempted"],
            "logs": critic["repair_logs"],
            "visual_comparison": critic["visual_comparison"],
        },
        reconstruction=reconstruction_report,
        resize_report=resize_report,
    )


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.get("/", response_class=HTMLResponse)
def serve_index():
    """Unified entry point for the archive, atelier, and parametric CAD studio."""
    portal = WEB_DIR / "portal.html"
    if portal.exists():
        return HTMLResponse(portal.read_text(encoding="utf-8"), headers={"Cache-Control": "no-store"})
    return HTMLResponse("<h1>JEWELFORGE INDUSTRIAL API Running</h1>")


@app.get("/archive", response_class=HTMLResponse)
def serve_archive():
    archive = ROOT_DIR / "index.html"
    if not archive.exists():
        raise HTTPException(status_code=404, detail="Static jewelry archive not found")
    return HTMLResponse(archive.read_text(encoding="utf-8"), headers={"Cache-Control": "no-store"})


@app.get("/atelier", response_class=HTMLResponse)
def serve_atelier():
    atelier = WEB_DIR / "showcase.html"
    if not atelier.exists():
        raise HTTPException(status_code=404, detail="Atelier viewer not found")
    return HTMLResponse(atelier.read_text(encoding="utf-8"), headers={"Cache-Control": "no-store"})


@app.get("/studio", response_class=HTMLResponse)
def serve_studio():
    idx = WEB_DIR / "index.html"
    if not idx.exists():
        return HTMLResponse("<h1>JEWELFORGE INDUSTRIAL API Running</h1>")
    return HTMLResponse(idx.read_text(encoding="utf-8"))


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "engine": ENGINE_NAME,
        "version": APP_VERSION,
        "builders": sorted(BUILDERS.keys()),
    }


@app.get("/api/catalog")
def get_catalog():
    return {
        "engine": ENGINE_NAME,
        "version": APP_VERSION,
        "materials": list_materials(),
        "ring_profiles": RING_PROFILES,
        "ring_size_table": get_conversion_table(),
        "jewelry_types": [
            {"id": k, "is_ring": k in RING_TYPES} for k in BUILDERS.keys()
        ],
        "manufacturing_profiles": list_manufacturing_profiles(),
    }


@app.get("/api/ring-size/convert")
def convert_ring_size(system: str = "us", value: str = "7"):
    try:
        return parse_ring_size(system, value).to_dict()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/projects")
def create_project(req: CreateProjectRequest):
    return store.create_project(name=req.name, description=req.description, private=req.private)


@app.get("/api/projects")
def list_projects():
    return {"projects": store.list_projects()}


@app.get("/api/projects/{project_id}")
def get_project(project_id: str):
    try:
        meta = store.get_project(project_id)
        latest = None
        if meta["latest_version"] > 0:
            latest = store.get_version(project_id, meta["latest_version"])
        return {"project": meta, "latest_version_detail": latest}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get("/api/projects/{project_id}/versions/{version}")
def get_version(project_id: str, version: int):
    try:
        return store.get_version(project_id, version)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.post("/api/projects/{project_id}/generate")
def generate_model(project_id: str, req: GenerateModelRequest):
    try:
        store.get_project(project_id)
        asm = build_jewelry_assembly(req.jewelry_type, req.parameters)
        return _execute_and_persist_version(
            project_id=project_id,
            action=f"generate:{req.jewelry_type}",
            assembly=asm,
            manufacturing_profile=req.manufacturing_profile,
            include_step=req.include_step,
            render_inspection=req.render_inspection,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/projects/{project_id}/reconstruct")
async def reconstruct_model(
    project_id: str,
    files: List[UploadFile] = File(...),
    view_labels: str = Form("front"),
    jewelry_type: Optional[str] = Form(None),
    ring_size_system: str = Form("us"),
    ring_size_value: Optional[str] = Form(None),
    reference_width_mm: Optional[float] = Form(None),
    metal_material: Optional[str] = Form(None),
    gemstone_material: Optional[str] = Form(None),
    manufacturing_profile: str = Form("castable_wax_40"),
):
    try:
        store.get_project(project_id)
        labels = [x.strip() for x in view_labels.split(",") if x.strip()]
        img_tuples = []
        saved_refs = []
        for idx, up in enumerate(files):
            raw = await up.read()
            lbl = labels[idx] if idx < len(labels) else f"view_{idx+1}"
            rec = store.save_reference_image(project_id, up.filename or f"photo_{idx}.png", raw, view_label=lbl)
            saved_refs.append(rec)
            img_tuples.append((lbl, raw))

        size_val = ring_size_value.strip() if (ring_size_value and ring_size_value.strip()) else None
        recon = reconstruct_from_images(
            images=img_tuples,
            user_jewelry_type=(jewelry_type.strip() if jewelry_type and jewelry_type.strip() else None),
            user_ring_size_system=ring_size_system,
            user_ring_size_value=size_val,
            user_reference_width_mm=reference_width_mm,
            user_metal_material=(metal_material.strip() if metal_material and metal_material.strip() else None),
            user_gemstone_material=(gemstone_material.strip() if gemstone_material and gemstone_material.strip() else None),
        )
        recon_spec = recon["specification"]
        recon_spec["saved_references"] = saved_refs

        return _execute_and_persist_version(
            project_id=project_id,
            action=f"reconstruct:{len(img_tuples)}_views",
            assembly=recon["assembly"],
            manufacturing_profile=manufacturing_profile,
            include_step=True,
            render_inspection=True,
            reconstruction_report=recon_spec,
            reference_image_bytes=img_tuples[0][1],
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/projects/{project_id}/resize")
def resize_model(project_id: str, req: ResizeRequest):
    try:
        meta = store.get_project(project_id)
        src_v = req.source_version or meta["latest_version"]
        if src_v <= 0:
            raise HTTPException(status_code=400, detail="Project has no existing model version to resize.")
        prev = store.get_version(project_id, src_v)
        asm, resize_rep = resize_ring_assembly(
            jewelry_type=prev["jewelry_type"],
            original_params=prev["parameters"],
            target_system=req.target_system,
            target_value=req.target_value,
        )
        return _execute_and_persist_version(
            project_id=project_id,
            action=f"resize:{req.target_system}_{req.target_value}",
            assembly=asm,
            manufacturing_profile=req.manufacturing_profile,
            include_step=True,
            render_inspection=True,
            resize_report=resize_rep,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/projects/{project_id}/size-family")
def create_size_family(project_id: str, req: SizeFamilyRequest):
    try:
        meta = store.get_project(project_id)
        src_v = req.source_version or meta["latest_version"]
        if src_v <= 0:
            raise HTTPException(status_code=400, detail="Project has no existing model version.")
        prev = store.get_version(project_id, src_v)
        fam = generate_ring_size_family(
            jewelry_type=prev["jewelry_type"],
            base_params=prev["parameters"],
            size_system=req.size_system,
            sizes=req.sizes,
        )
        return {
            "jewelry_type": prev["jewelry_type"],
            "size_system": req.size_system,
            "count": len(fam),
            "family": [{k: v for k, v in item.items() if k != "assembly"} for item in fam],
        }
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/projects/{project_id}/material")
def update_materials(project_id: str, req: MaterialUpdateRequest):
    try:
        meta = store.get_project(project_id)
        src_v = req.source_version or meta["latest_version"]
        if src_v <= 0:
            raise HTTPException(status_code=400, detail="No model version to edit.")
        prev = store.get_version(project_id, src_v)
        params = copy.deepcopy(prev["parameters"])
        if req.metal_material:
            params["metal_material"] = req.metal_material
        if req.head_metal_material is not None:
            params["head_metal_material"] = req.head_metal_material or None
        if req.gemstone_material:
            params["gemstone_material"] = req.gemstone_material

        asm = build_jewelry_assembly(prev["jewelry_type"], params)
        # Apply optional per-component material overrides
        for comp in asm.components:
            if comp.component_id in req.component_overrides:
                comp.material_id = req.component_overrides[comp.component_id]

        return _execute_and_persist_version(
            project_id=project_id,
            action="material_update",
            assembly=asm,
            manufacturing_profile=req.manufacturing_profile or prev["manufacturing_profile"],
            include_step=True,
            render_inspection=False,
        )
    except (FileNotFoundError, ValueError, KeyError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/projects/{project_id}/assess")
def assess_profile(project_id: str, req: AssessRequest):
    try:
        meta = store.get_project(project_id)
        src_v = req.source_version or meta["latest_version"]
        prev = store.get_version(project_id, src_v)
        asm = build_jewelry_assembly(prev["jewelry_type"], prev["parameters"])
        return _execute_and_persist_version(
            project_id=project_id,
            action=f"assess:{req.manufacturing_profile}",
            assembly=asm,
            manufacturing_profile=req.manufacturing_profile,
            include_step=False,
            render_inspection=False,
        )
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/projects/{project_id}/approve")
def approve_version(project_id: str, req: ApprovalRequest):
    try:
        meta = store.get_project(project_id)
        ver = req.version or meta["latest_version"]
        return store.record_human_approval(
            project_id=project_id,
            version=ver,
            reviewer_name=req.reviewer_name,
            reviewer_role=req.reviewer_role,
            notes=req.notes,
        )
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/projects/{project_id}/compare")
def compare_versions(project_id: str, v1: int, v2: int):
    try:
        return store.compare_versions(project_id, v1, v2)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get("/api/projects/{project_id}/versions/{version}/files/{filename}")
def download_version_file(project_id: str, version: int, filename: str):
    try:
        fpath = store.resolve_version_file(project_id, version, filename)
        media_map = {
            ".glb": "model/gltf-binary",
            ".stl": "application/sla",
            ".obj": "text/plain",
            ".mtl": "text/plain",
            ".3mf": "model/3mf",
            ".step": "application/step",
            ".png": "image/png",
            ".json": "application/json",
            ".zip": "application/zip",
        }
        return FileResponse(str(fpath), media_type=media_map.get(fpath.suffix.lower(), "application/octet-stream"), filename=fpath.name)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
