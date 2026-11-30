"""Multi-Format Exporter (GLB, GLTF, Binary STL, 3MF, OBJ+MTL, STEP AP214, ZIP)
with Independent Disk Reload Verification & SHA-256 Provenance Hashes.
"""

from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np
import trimesh

from ..cad.builders import BuiltAssembly
from ..materials import get_gemstone, get_metal
from .step_exporter import export_meshes_to_step, verify_step_file


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _hex_to_rgba(hex_str: str, alpha: int = 255) -> List[int]:
    s = hex_str.lstrip("#")
    return [int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16), alpha]


def _build_pbr_scene(assembly: BuiltAssembly) -> trimesh.Scene:
    """Create a multi-node trimesh.Scene with distinct PBR materials for each metal & gemstone component."""
    scene = trimesh.Scene()
    finish = assembly.design.metal_finish

    for part in assembly.parts:
        m_copy = part.mesh.copy()
        if part.spec.material_kind == "metal":
            mat = get_metal(part.spec.material_id)
            rough = mat.default_roughness_brushed if finish == "brushed" else mat.default_roughness_polished
            rgba = _hex_to_rgba(mat.base_color_hex, 255)
            if finish == "blackened":
                rgba = [48, 48, 52, 255]
                rough = 0.24
            pbr = trimesh.visual.material.PBRMaterial(
                name=f"mat_{mat.id}_{finish}",
                baseColorFactor=rgba,
                metallicFactor=1.0,
                roughnessFactor=rough,
            )
        else:
            gem = get_gemstone(part.spec.material_id)
            rgba = _hex_to_rgba(gem.color_hex, int(max(95, (1.0 - gem.transmission * 0.55) * 255)))
            pbr = trimesh.visual.material.PBRMaterial(
                name=f"gem_{gem.id}",
                baseColorFactor=rgba,
                metallicFactor=0.0,
                roughnessFactor=gem.roughness,
            )
        m_copy.visual = trimesh.visual.TextureVisuals(material=pbr)
        scene.add_geometry(m_copy, node_name=part.spec.component_id, geom_name=part.spec.component_id)
    return scene


def verify_exported_mesh_file(path: Path, fmt: str) -> Dict:
    """Independently reload exported file from disk and check integrity."""
    if fmt == "step":
        return verify_step_file(path)

    loaded = trimesh.load(str(path))
    if isinstance(loaded, trimesh.Scene):
        geoms = list(loaded.geometry.values())
        meshes = [g for g in geoms if isinstance(g, trimesh.Trimesh)]
        total_verts = sum(len(g.vertices) for g in meshes)
        total_faces = sum(len(g.faces) for g in meshes)
        all_wt = all(g.is_watertight for g in meshes) if meshes else False
        vol = sum(float(g.volume) for g in meshes if g.is_watertight)
        return {
            "valid": bool(total_faces > 0 and all_wt),
            "format": fmt,
            "geometry_count": len(meshes),
            "vertices": total_verts,
            "faces": total_faces,
            "all_watertight": all_wt,
            "volume_mm3": round(vol, 3),
            "file_bytes": path.stat().st_size,
        }
    else:
        wt = bool(loaded.is_watertight)
        vol = float(loaded.volume) if wt else 0.0
        return {
            "valid": bool(len(loaded.faces) > 0 and wt and vol > 0),
            "format": fmt,
            "geometry_count": 1,
            "vertices": len(loaded.vertices),
            "faces": len(loaded.faces),
            "all_watertight": wt,
            "volume_mm3": round(vol, 3),
            "file_bytes": path.stat().st_size,
        }


def export_assembly_bundle(
    assembly: BuiltAssembly,
    out_dir: Path,
    base_name: str = "jewelforge_model",
    metadata_extra: Optional[Dict] = None,
) -> Dict:
    """Export GLB, GLTF, Binary STL, 3MF, OBJ+MTL, STEP AP214, and verified manifest ZIP."""
    out_dir.mkdir(parents=True, exist_ok=True)
    scene = _build_pbr_scene(assembly)
    metal_or_all = assembly.combined_metal_mesh or assembly.combined_all_mesh

    files: Dict[str, Path] = {}
    verifications: Dict[str, Dict] = {}
    hashes: Dict[str, str] = {}

    # 1. GLB (Canonical PBR web format)
    glb_path = out_dir / f"{base_name}.glb"
    glb_path.write_bytes(scene.export(file_type="glb"))
    files["glb"] = glb_path

    # 2. GLTF (JSON text format)
    gltf_path = out_dir / f"{base_name}.gltf"
    gltf_bytes = scene.export(file_type="gltf")
    if isinstance(gltf_bytes, dict):
        # trimesh returns dict of filename -> bytes for multi-file gltf
        gltf_main = gltf_bytes.get("model.gltf") or next(iter(gltf_bytes.values()))
        gltf_path.write_bytes(gltf_main if isinstance(gltf_main, (bytes, bytearray)) else str(gltf_main).encode("utf-8"))
        for k, v in gltf_bytes.items():
            if k != "model.gltf":
                (out_dir / k).write_bytes(v if isinstance(v, (bytes, bytearray)) else str(v).encode("utf-8"))
    else:
        gltf_path.write_bytes(gltf_bytes)
    files["gltf"] = gltf_path

    # 3. Binary STL (Manufacturing metal mesh — explicitly notes STL carries no PBR materials)
    stl_path = out_dir / f"{base_name}.stl"
    metal_or_all.export(str(stl_path), file_type="stl")
    files["stl"] = stl_path

    # 4. 3MF (Compressed multi-body manufacturing format with millimeter metadata)
    threemf_path = out_dir / f"{base_name}.3mf"
    scene.export(str(threemf_path), file_type="3mf")
    files["3mf"] = threemf_path

    # 5. OBJ + MTL (Preserves metal & gemstone material groups)
    obj_path = out_dir / f"{base_name}.obj"
    obj_out = scene.export(file_type="obj")
    if isinstance(obj_out, tuple):
        obj_str, mtl_dict = obj_out
        obj_path.write_text(obj_str if isinstance(obj_str, str) else obj_str.decode("utf-8"), encoding="utf-8")
        for mname, mdata in mtl_dict.items():
            (out_dir / mname).write_bytes(mdata if isinstance(mdata, (bytes, bytearray)) else str(mdata).encode("utf-8"))
    else:
        obj_path.write_text(obj_out if isinstance(obj_out, str) else obj_out.decode("utf-8"), encoding="utf-8")
    files["obj"] = obj_path

    # 6. STEP AP214 FACETED_BREP
    step_path = out_dir / f"{base_name}.step"
    named_meshes = [(p.spec.component_id, p.mesh) for p in assembly.parts]
    export_meshes_to_step(named_meshes, step_path, project_name=base_name)
    files["step"] = step_path

    # Independent reload verification + SHA-256 hashes
    for fmt, fpath in files.items():
        hashes[fmt] = sha256_file(fpath)
        verifications[fmt] = verify_exported_mesh_file(fpath, fmt)

    # Write manifest JSON
    manifest = {
        "base_name": base_name,
        "design_spec": assembly.design.model_dump(),
        "ring_size": assembly.ring_size.to_dict() if assembly.ring_size else None,
        "components": [p.spec.model_dump() for p in assembly.parts],
        "sha256": hashes,
        "roundtrip_verifications": verifications,
        "format_notes": {
            "stl": "Binary STL contains metal geometry only; STL format does not encode PBR material or color data.",
            "step": "ISO 10303-21 AP214 FACETED_BREP closed shell solid in millimeters (triangulated planar B-Rep faces; not analytical NURBS).",
            "glb": "Canonical binary glTF 2.0 PBR preview format.",
        },
        "engineering_report": metadata_extra or {},
    }
    manifest_path = out_dir / f"{base_name}_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    files["manifest"] = manifest_path
    hashes["manifest"] = sha256_file(manifest_path)

    # Create complete deliverable ZIP package
    zip_path = out_dir / f"{base_name}_package.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for f in out_dir.iterdir():
            if f.is_file() and f != zip_path:
                zf.write(f, arcname=f.name)
    files["package_zip"] = zip_path
    hashes["package_zip"] = sha256_file(zip_path)

    return {
        "files": {k: str(v) for k, v in files.items()},
        "sha256": hashes,
        "verifications": verifications,
        "all_verified": all(v.get("valid", False) for v in verifications.values()),
    }
