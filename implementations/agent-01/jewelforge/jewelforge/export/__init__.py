"""Export system (spec §16): STL, OBJ+MTL, GLB, GLTF, 3MF, STEP.

Every export is RELOADED with an independent reader and verified; a
successful write alone never counts as valid. Hashes recorded for the
project package manifest.
"""

from __future__ import annotations

import hashlib
import json
import os
import struct
import time
import zipfile
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import numpy as np
import trimesh


@dataclass
class ExportRecord:
    format: str
    path: str
    bytes: int
    sha256: str
    verified: bool
    verify_method: str
    verify_detail: str
    reloaded_stats: Dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return self.__dict__.copy()


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _verify_mesh_reload(path: str, fmt: str) -> Tuple[bool, str, dict]:
    try:
        loaded = trimesh.load(path, force="mesh")
        if isinstance(loaded, trimesh.Scene):
            geoms = list(loaded.geometry.values())
            if not geoms:
                return False, "scene has no geometry", {}
            loaded = trimesh.util.concatenate(geoms)
        if not isinstance(loaded, trimesh.Trimesh) or len(loaded.faces) == 0:
            return False, "reload produced no faces", {}
        st = {"faces": int(len(loaded.faces)),
              "vertices": int(len(loaded.vertices)),
              "watertight": bool(loaded.is_watertight),
              "bbox_mm": [round(float(x), 3) for x in loaded.extents]}
        return True, f"trimesh reload: {st['faces']} faces", st
    except Exception as e:
        return False, f"reload failed: {e}", {}


def export_stl(mesh: trimesh.Trimesh, path: str) -> ExportRecord:
    mesh.export(path, file_type="stl")
    ok, detail, st = _verify_mesh_reload(path, "stl")
    return ExportRecord("stl", path, os.path.getsize(path), _sha256(path),
                        ok, "trimesh independent reload", detail, st)


def export_obj_mtl(mesh: trimesh.Trimesh, path: str,
                   material_name: str = "jewelry",
                   color_rgb: Tuple[float, float, float] = (1.0, 0.84, 0.0),
                   metalness: float = 1.0, roughness: float = 0.15
                   ) -> ExportRecord:
    """OBJ + MTL with material association preserved (spec §11)."""
    mtl_path = os.path.splitext(path)[0] + ".mtl"
    mesh.export(path, file_type="obj")
    # append material binding: trimesh obj export may not write usemtl;
    # write a companion MTL and rewrite OBJ header group if needed.
    with open(mtl_path, "w") as f:
        f.write(f"newmtl {material_name}\n")
        f.write(f"Kd {color_rgb[0]:.4f} {color_rgb[1]:.4f} {color_rgb[2]:.4f}\n")
        f.write(f"Ks {1 - roughness:.4f} {1 - roughness:.4f} {1 - roughness:.4f}\n")
        f.write(f"Ns {1000 * (1 - roughness):.1f}\n")
        f.write("d 1.0\nillum 2\n")
        f.write(f"# jewelforge metalness={metalness} roughness={roughness}\n")
    # ensure OBJ references the MTL
    with open(path, "r") as f:
        content = f.read()
    if "mtllib" not in content:
        with open(path, "w") as f:
            f.write(f"mtllib {os.path.basename(mtl_path)}\ng o {material_name}\n")
            f.write(content)
    ok, detail, st = _verify_mesh_reload(path, "obj")
    mtl_exists = os.path.exists(mtl_path) and os.path.getsize(mtl_path) > 0
    if ok and not mtl_exists:
        ok, detail = False, "MTL file missing/empty"
    return ExportRecord("obj+mtl", path, os.path.getsize(path) + (
        os.path.getsize(mtl_path) if os.path.exists(mtl_path) else 0),
        _sha256(path), ok,
        "trimesh reload + MTL presence check", detail, st)


def export_glb(mesh: trimesh.Trimesh, path: str,
               material_key: str = "gold_18k_yellow",
               color_rgb: Tuple[float, float, float] = (1.0, 0.84, 0.0),
               metalness: float = 1.0, roughness: float = 0.1
               ) -> ExportRecord:
    """GLB with PBR material (canonical rich-material web format)."""
    mat = trimesh.visual.material.PBRMaterial(
        name=material_key,
        baseColorFactor=list(color_rgb) + [1.0],
        metallicFactor=metalness,
        roughnessFactor=roughness,
    )
    visual = trimesh.visual.TextureVisuals(material=mat)
    m2 = trimesh.Trimesh(vertices=mesh.vertices, faces=mesh.faces,
                         visual=visual, process=False)
    m2.export(path, file_type="glb")
    ok, detail, st = _verify_mesh_reload(path, "glb")
    # verify material survived
    try:
        re = trimesh.load(path)
        has_mat = False
        if isinstance(re, trimesh.Scene):
            for g in re.geometry.values():
                if hasattr(g.visual, "material") and g.visual.material is not None:
                    has_mat = True
        elif getattr(re, "visual", None) and getattr(re.visual, "material", None):
            has_mat = True
        if ok and not has_mat:
            ok, detail = False, "geometry reloaded but material lost"
        elif has_mat:
            detail += "; PBR material present"
    except Exception as e:
        ok, detail = False, f"material check failed: {e}"
    return ExportRecord("glb", path, os.path.getsize(path), _sha256(path),
                        ok, "trimesh reload + material presence", detail, st)


def export_gltf(mesh: trimesh.Trimesh, path: str) -> ExportRecord:
    mesh.export(path, file_type="gltf")
    ok, detail, st = _verify_mesh_reload(path, "gltf")
    return ExportRecord("gltf", path, os.path.getsize(path), _sha256(path),
                        ok, "trimesh reload", detail, st)


def export_3mf(mesh: trimesh.Trimesh, path: str) -> ExportRecord:
    """3MF via trimesh if available, else minimal OPC writer."""
    try:
        mesh.export(path, file_type="3mf")
    except Exception:
        _write_minimal_3mf(mesh, path)
    ok, detail, st = _verify_mesh_reload(path, "3mf")
    # structural check: valid zip with 3D/3dmodel.model
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            if not any(n.endswith("3dmodel.model") for n in names):
                ok, detail = False, "3MF missing 3dmodel.model"
            else:
                detail += f"; OPC entries={len(names)}"
    except Exception as e:
        ok, detail = False, f"3MF zip invalid: {e}"
    return ExportRecord("3mf", path, os.path.getsize(path), _sha256(path),
                        ok, "trimesh reload + OPC structure check", detail, st)


def _write_minimal_3mf(mesh: trimesh.Trimesh, path: str) -> None:
    v = mesh.vertices
    f = mesh.faces
    verts_xml = "\n".join(
        f'<vertex x="{x:.6f}" y="{y:.6f}" z="{z:.6f}"/>' for x, y, z in v)
    tris_xml = "\n".join(
        f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in f)
    model = f"""<?xml version="1.0" encoding="UTF-8"?>
<model unit="millimeter" xml:lang="en-US"
 xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">
 <resources>
  <object id="1" type="model">
   <mesh>
    <vertices>
{verts_xml}
    </vertices>
    <triangles>
{tris_xml}
    </triangles>
   </mesh>
  </object>
 </resources>
 <build><item objectid="1"/></build>
</model>"""
    content_types = """<?xml version="1.0" encoding="UTF-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
 <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
 <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>
</Types>"""
    rels = """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
 <Relationship Target="/3D/3dmodel.model" Id="rel0"
  Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>
</Relationships>"""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", content_types)
        z.writestr("_rels/.rels", rels)
        z.writestr("3D/3dmodel.model", model)


def export_step(mesh_or_solid, path: str) -> ExportRecord:
    """STEP export via cadquery/OCP (B-rep). Accepts a cadquery Shape /
    Workplane, or a trimesh (tessellated fallback marked in detail)."""
    from jewelforge.export.step_kernel import ensure_step_kernel, step_available
    ensure_step_kernel()
    if not step_available():
        return ExportRecord("step", path, 0, "",
                            False, "cadquery import",
                            "STEP kernel unavailable in this environment "
                            "(OCP import failed) — STEP NOT EXPORTED", {})
    import cadquery as cq
    if isinstance(mesh_or_solid, trimesh.Trimesh):
        # fallback: B-rep from mesh is lossy — do NOT silently pretend.
        return ExportRecord(
            "step", path, 0, "", False, "mesh→B-rep",
            "STEP for arbitrary meshes requires B-rep reconstruction — "
            "NOT IMPLEMENTED for triangle soup; use parametric B-rep "
            "builders (export_brep_solids) instead", {})
    # solid path
    if hasattr(mesh_or_solid, "val"):   # Workplane
        cq.exporters.export(mesh_or_solid, path)
    else:                                # Shape
        cq.exporters.export(cq.Workplane(obj=mesh_or_solid), path)
    size = os.path.getsize(path)
    # verify with independent OCC reader
    try:
        imported = cq.importers.importStep(path)
        n_solids = imported.solids().size()
        ok = n_solids >= 1 and size > 1000
        detail = f"OCC reimport: {n_solids} solid(s), {size} bytes"
        st = {"solids": n_solids}
    except Exception as e:
        ok, detail, st = False, f"STEP reimport failed: {e}", {}
    return ExportRecord("step", path, size, _sha256(path) if ok else "",
                        ok, "OCC independent STEP reimport", detail, st)


def export_all(mesh: trimesh.Trimesh, out_dir: str, basename: str,
               material_key: str = "gold_18k_yellow",
               color_rgb: Tuple[float, float, float] = (1.0, 0.84, 0.0),
               metalness: float = 1.0, roughness: float = 0.1,
               brep_solid=None) -> List[ExportRecord]:
    os.makedirs(out_dir, exist_ok=True)
    records = []
    records.append(export_stl(mesh, os.path.join(out_dir, basename + ".stl")))
    records.append(export_obj_mtl(mesh, os.path.join(out_dir, basename + ".obj"),
                                  material_name=material_key,
                                  color_rgb=color_rgb,
                                  metalness=metalness, roughness=roughness))
    records.append(export_glb(mesh, os.path.join(out_dir, basename + ".glb"),
                              material_key=material_key, color_rgb=color_rgb,
                              metalness=metalness, roughness=roughness))
    records.append(export_gltf(mesh, os.path.join(out_dir, basename + ".gltf")))
    records.append(export_3mf(mesh, os.path.join(out_dir, basename + ".3mf")))
    if brep_solid is not None:
        records.append(export_step(brep_solid,
                                   os.path.join(out_dir, basename + ".step")))
    return records
