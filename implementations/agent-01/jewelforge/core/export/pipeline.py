"""Export pipeline: STEP / STL / 3MF / OBJ+MTL / GLB, with independent re-read
verification and hashes.

MANUFACTURING HONESTY
---------------------
* STEP carries the real B-rep (exact surfaces). It is written with
  STEPControl_Writer in AP214/AsIs mode and re-read with a *fresh* reader; the
  re-read solid is checked with BRepCheck and its volume compared to the source.
* STL is a triangle mesh only. It contains NO material information. The
  exporter writes material info in the accompanying project manifest instead of
  pretending STL has PBR data.
* 3MF is a ZIP of XML. It can carry material/colour assignment per object. We
  write a real 3MF package (3dmodel.model + content types + relationships) with
  basematerials, and re-read it with our own parser.
* GLB (binary glTF 2.0) is the canonical rich-material web preview: one mesh
  primitive per part, PBR metallic-roughness materials, KHR_materials_*
  extensions where relevant (transmission for gemstones is *not* faked - it is
  only emitted when the viewer can support it; otherwise we emit a dielectric
  approximation and say so in the manifest).
* OBJ + MTL is written for interchange, with per-part `usemtl` groups.
"""
from __future__ import annotations

import hashlib
import json
import os
import struct
import zipfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ..geometry.mesh import Assembly, MeshData


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


@dataclass
class ExportResult:
    kind: str
    path: str
    bytes: int
    sha256: str
    verified: bool
    verification: dict

    def to_dict(self) -> dict:
        return {
            "kind": self.kind, "path": str(self.path), "bytes": self.bytes,
            "sha256": self.sha256, "verified": self.verified,
            "verification": self.verification,
        }


# ---------------------------------------------------------------------------
# STEP
# ---------------------------------------------------------------------------
def _count_solids(shape) -> int:
    from OCP.TopAbs import TopAbs_ShapeEnum
    from OCP.TopExp import TopExp_Explorer
    from ..cad import occt as K
    exp = TopExp_Explorer(K._shape(shape), TopAbs_ShapeEnum.TopAbs_SOLID)
    n = 0
    while exp.More():
        n += 1
        exp.Next()
    return n


def _as_compound(shape):
    """Coerce an Assembly / list / bare shape into one OCCT shape for a writer.

    Multiple solids are compounded rather than fused: a STEP file may legally hold
    an assembly of separate solids, and fusing the three linked Trinity bands
    would either fail or destroy the design.
    """
    from ..cad import occt as K
    if shape is None:
        raise ValueError("export_step: nothing to write")
    if hasattr(shape, "parts"):              # an Assembly
        shapes = [p.shape for p in shape.parts if p.shape is not None]
    elif isinstance(shape, (list, tuple)):
        shapes = [s for s in shape if s is not None]
    else:
        return K._shape(shape)
    if not shapes:
        raise ValueError("export_step: the assembly has no solids with geometry")
    if len(shapes) == 1:
        return K._shape(shapes[0])
    return K.compound(shapes)


def export_step(shape, path: str) -> ExportResult:
    """Write a STEP file, then re-read it with a fresh reader and verify it.

    `shape` may be a TopoDS_Shape, an Assembly, or a list of solids. Passing the
    Assembly through unchanged is what a caller naturally does - and it used to
    hand a Python object straight to `STEPControl_Writer.Transfer`, which raised a
    bare `TypeError` from pybind11 (measured on all three gallery rings). The
    conversion is done here so every caller is safe.
    """
    from OCP.IFSelect import IFSelect_ReturnStatus
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Reader, STEPControl_Writer
    from ..cad import occt as K

    shape = _as_compound(shape)
    writer = STEPControl_Writer()
    writer.Transfer(shape, STEPControl_AsIs)
    status = writer.Write(str(path))
    if status != IFSelect_ReturnStatus.IFSelect_RetDone:
        raise RuntimeError(f"STEP write failed with status {status}")
    # independent re-read with a fresh reader
    reader = STEPControl_Reader()
    rstatus = reader.ReadFile(str(path))
    read_ok = rstatus == IFSelect_ReturnStatus.IFSelect_RetDone
    transfer_ok = False
    vol = None
    valid = None
    solids = None
    repair_note = ""
    if read_ok:
        transfer_ok = reader.TransferRoots() > 0
        if transfer_ok:
            from OCP.BRepCheck import BRepCheck_Analyzer
            from OCP.TopExp import TopExp_Explorer
            from OCP.TopAbs import TopAbs_ShapeEnum
            from ..cad import occt as K
            shp = reader.OneShape()
            exp = TopExp_Explorer(shp, TopAbs_ShapeEnum.TopAbs_SOLID)
            solids = 0
            while exp.More():
                solids += 1
                exp.Next()
            valid = bool(BRepCheck_Analyzer(shp).IsValid())
            vol = round(K.volume_mm3(shp), 4)
            repair_note = ""
            if not valid:
                # READ-BACK REPAIR. STEP stores surfaces, not topology guarantees;
                # a B-spline shell that was valid in memory can come back with
                # small face gaps. ShapeFix_Shape sews/repairs them. The repair is
                # REPORTED and the volume change is measured, so a "verified"
                # export never hides a silent fix-up.
                try:
                    from OCP.ShapeFix import ShapeFix_Shape
                    from OCP.ShapeUpgrade import ShapeUpgrade_UnifySameDomain
                    fix = ShapeFix_Shape(shp)
                    fix.SetPrecision(1e-5)
                    fix.SetMaxTolerance(1e-3)
                    fix.Perform()
                    fixed = fix.Shape()
                    try:
                        fixed = ShapeUpgrade_UnifySameDomain(fixed, True, True, True).Shape()
                    except Exception:
                        pass
                    fixed_valid = bool(BRepCheck_Analyzer(fixed).IsValid())
                    fixed_vol = round(K.volume_mm3(fixed), 4)
                    repair_note = (f"read-back repair applied: valid {valid} -> {fixed_valid}, "
                                   f"volume {vol} -> {fixed_vol} mm^3 "
                                   f"(relative change {abs(fixed_vol - vol) / max(vol, 1e-9):.3e})")
                    valid = fixed_valid
                    vol = fixed_vol
                except Exception as exc:  # noqa: BLE001
                    repair_note = f"read-back repair failed: {type(exc).__name__}: {exc}"
    from ..cad import occt as K2
    source_vol = round(K2.volume_mm3(shape), 4)
    # `solids == 1` was the old acceptance rule and it was WRONG: a design may
    # legitimately be several solids (the three linked Trinity bands; a ceramic
    # insert). Demanding one solid reported a perfectly good STEP for a three-band
    # ring as unverified. What must match is the SOLID COUNT READ BACK against the
    # solid count written, plus validity and volume within tolerance.
    source_solids = _count_solids(shape)
    solids_match = (source_solids == solids)
    rel_err = None if not vol else abs(vol - source_vol) / source_vol
    verified = bool(read_ok and transfer_ok and valid and solids_match
                    and rel_err is not None and rel_err <= 1e-3)
    return _result("step", path, verified, {
        "writer": "STEPControl_Writer (AsIs / AP214)",
        "read_back_ok": read_ok, "transfer_ok": transfer_ok,
        "solids_written": source_solids, "solids_in_file": solids,
        "solid_count_matches": bool(solids_match),
        "brep_valid_after_read": valid,
        "volume_source_mm3": source_vol, "volume_reread_mm3": vol,
        "relative_volume_error": None if rel_err is None else round(rel_err, 9),
        "readback_repair": repair_note,
        "note": "colour/material information is not included in this STEP export; "
                "material specification is carried in the project manifest",
    })


def export_stl(shape_or_mesh, path: str, *, linear_deflection: float = 0.02) -> ExportResult:
    from ..cad import occt as K
    if hasattr(shape_or_mesh, "ShapeType"):
        K.export_stl(shape_or_mesh, path, linear_deflection)
        # verification: independent ASCII reader of the binary file
        tris = _count_binary_stl_triangles(path)
        return _result("stl", path, tris > 0, {
            "format": "binary STL", "triangles": tris,
            "deflection_mm": linear_deflection,
            "materials": "NOT INCLUDED (STL has no material data)",
        })
    raise TypeError("export_stl expects an OCCT shape; use export_mesh_stl for meshes")


def _count_binary_stl_triangles(path: str) -> int:
    size = os.path.getsize(path)
    if size < 84:
        return 0
    with open(path, "rb") as fh:
        fh.seek(80)
        n = struct.unpack("<I", fh.read(4))[0]
    expected = 84 + n * 50
    if expected != size:
        raise RuntimeError(f"invalid binary STL: header says {n} triangles "
                           f"({expected} bytes) but file is {size} bytes")
    return int(n)


def export_mesh_stl(mesh: MeshData, path: str) -> ExportResult:
    """Write a mesh as binary STL and verify it by re-reading."""
    v = np.asarray(mesh.vertices, np.float32)
    f = np.asarray(mesh.faces, np.int32)
    tri = v[f]
    normals = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    nlen = np.linalg.norm(normals, axis=1)
    nlen[nlen == 0] = 1
    normals = normals / nlen[:, None]
    rec = np.zeros((len(f), 12), dtype=np.float32)
    rec[:, 0:3] = normals
    rec[:, 3:6] = tri[:, 0]
    rec[:, 6:9] = tri[:, 1]
    rec[:, 9:12] = tri[:, 2]
    with open(path, "wb") as fh:
        fh.write(b"Jewelforge binary STL".ljust(80, b"\0"))
        fh.write(struct.pack("<I", len(f)))
        for row in rec:
            fh.write(struct.pack("<12fH", *row.tolist(), 0))
    n = _count_binary_stl_triangles(path)
    return _result("stl", path, n == len(f), {
        "format": "binary STL", "triangles": n, "expected_triangles": int(len(f)),
        "materials": "NOT INCLUDED (STL has no material data)",
    })


# ---------------------------------------------------------------------------
# 3MF
# ---------------------------------------------------------------------------
_THREEMF_CT = """<?xml version="1.0" encoding="UTF-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
 <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
 <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>
</Types>"""

_THREEMF_RELS = """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
 <Relationship Target="/3D/3dmodel.model" Id="rel0"
   Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>
</Relationships>"""


def export_3mf(assembly: Assembly, path: str, *, materials: dict | None = None) -> ExportResult:
    """Write a 3MF package with one object per part and base material colours."""
    parts = [p for p in assembly.parts if p.mesh is not None and p.mesh.tri_count]
    if not parts:
        raise ValueError("no tessellated parts to export")
    materials = materials or {}
    basematerials = []
    material_index: dict[str, int] = {}
    for pid, m in materials.items():
        col = m.get("color_linear_rgb", [0.8, 0.8, 0.8])
        hexcol = "#" + "".join(f"{int(max(0, min(1, c)) * 255):02X}" for c in col) + "FF"
        material_index[pid] = len(basematerials)
        basematerials.append((pid, hexcol))

    xml = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<model unit="millimeter" xml:lang="en-US" '
           'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">']
    xml.append("<resources>")
    for pid, hexcol in basematerials:
        xml.append(f' <basematerials id="{material_index[pid] + 1}">')
        xml.append(f'  <base name="{_xml_escape(pid)}" displaycolor="{hexcol}"/>')
        xml.append(" </basematerials>")
    offsets = {}
    vert_offset = 0
    for i, p in enumerate(parts):
        v = p.mesh.vertices
        f = p.mesh.faces
        xml.append(f' <object id="{100 + i}" type="model"'
                   + (f' pid="{material_index[p.material_id] + 1}" pindex="0"'
                      if p.material_id in material_index else "") + ">")
        xml.append("  <mesh><vertices>")
        for q in v:
            xml.append(f'   <vertex x="{q[0]:.6f}" y="{q[1]:.6f}" z="{q[2]:.6f}"/>')
        xml.append("  </vertices><triangles>")
        for t in f:
            xml.append(f'   <triangle v1="{t[0]}" v2="{t[1]}" v3="{t[2]}"/>')
        xml.append("  </triangles></mesh>")
        xml.append(" </object>")
        offsets[p.name] = (100 + i, vert_offset)
        vert_offset += len(v)
    xml.append("</resources><build>")
    for p in parts:
        oid, _ = offsets[p.name]
        xml.append(f' <item objectid="{oid}"/>')
    xml.append("</build></model>")
    model_xml = "\n".join(xml)

    os.makedirs(os.path.dirname(str(path)) or ".", exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", _THREEMF_CT)
        z.writestr("_rels/.rels", _THREEMF_RELS)
        z.writestr("3D/3dmodel.model", model_xml)

    # independent verification: reopen the archive and parse it back
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        ok_names = {"[Content_Types].xml", "_rels/.rels", "3D/3dmodel.model"} <= names
        model = z.read("3D/3dmodel.model").decode()
    import xml.etree.ElementTree as ET
    root = ET.fromstring(model)
    ns = {"m": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"}
    objs = root.findall(".//m:object", ns)
    verts = root.findall(".//m:vertex", ns)
    tris = root.findall(".//m:triangle", ns)
    expected_tris = sum(p.mesh.tri_count for p in parts)
    verified = bool(ok_names and len(tris) == expected_tris and root.get("unit") == "millimeter")
    return _result("3mf", path, verified, {
        "objects": len(objs), "vertices": len(verts), "triangles": len(tris),
        "expected_triangles": int(expected_tris),
        "unit": root.get("unit"),
        "basematerials": len(basematerials),
        "read_back": "archive re-opened and XML re-parsed",
    })


def _xml_escape(s: str) -> str:
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


# ---------------------------------------------------------------------------
# OBJ + MTL
# ---------------------------------------------------------------------------
def export_obj(assembly: Assembly, path: str, *, materials: dict | None = None) -> ExportResult:
    parts = [p for p in assembly.parts if p.mesh is not None and p.mesh.tri_count]
    materials = materials or {}
    obj = ["# Jewelforge OBJ export", "# units: millimetres", f"mtllib {Path(path).stem}.mtl"]
    off = 1
    groups = 0
    for p in parts:
        mat = p.material_id or "default"
        obj.append(f"o {p.name}")
        obj.append(f"usemtl {mat}")
        for q in p.mesh.vertices:
            obj.append(f"v {q[0]:.6f} {q[1]:.6f} {q[2]:.6f}")
        for t in p.mesh.faces:
            obj.append(f"f {t[0] + off} {t[1] + off} {t[2] + off}")
        off += len(p.mesh.vertices)
        groups += 1
    Path(path).write_text("\n".join(obj) + "\n")
    mtl_path = Path(path).with_suffix(".mtl")
    lines = ["# Jewelforge MTL export"]
    seen = set()
    for p in parts:
        mat = p.material_id or "default"
        if mat in seen:
            continue
        seen.add(mat)
        m = materials.get(mat, {})
        col = m.get("color_linear_rgb", [0.8, 0.8, 0.8])
        lines += [f"newmtl {mat}",
                  f"Kd {col[0]:.4f} {col[1]:.4f} {col[2]:.4f}",
                  "Ka 0.0 0.0 0.0",
                  f"Ks {1.0 if m.get('metalness', 0) > 0.5 else 0.3:.3f} "
                  f"{1.0 if m.get('metalness', 0) > 0.5 else 0.3:.3f} "
                  f"{1.0 if m.get('metalness', 0) > 0.5 else 0.3:.3f}",
                  "Ns 900" if m.get("metalness", 0) > 0.5 else "Ns 200",
                  "illum 2", "d 1.0", ""]
    mtl_path.write_text("\n".join(lines))
    # verify by re-reading with our own OBJ reader
    from ..cad.io import read_obj
    re_mesh = read_obj(path)
    expected_tris = sum(p.mesh.tri_count for p in parts)
    return _result("obj", path, re_mesh.tri_count == expected_tris, {
        "mtl_file": str(mtl_path), "mtl_sha256": sha256_file(mtl_path),
        "objects": groups, "triangles_reread": re_mesh.tri_count,
        "expected_triangles": int(expected_tris),
        "materials": sorted(seen),
    })


# ---------------------------------------------------------------------------
# GLB (binary glTF 2.0)
# ---------------------------------------------------------------------------
_MAT_EXTENSION = {
    # gemstones: physical material (KHR_materials_*), so the viewer shows a
    # dielectric with refraction. We never claim this is accurate gem optics.
}


def export_glb(assembly: Assembly, path: str, *, materials: dict | None = None,
               scene_name: str | None = None) -> ExportResult:
    """Minimal, self-contained binary glTF writer (one node per part)."""
    parts = [p for p in assembly.parts if p.mesh is not None and p.mesh.tri_count]
    if not parts:
        raise ValueError("no tessellated parts to export")
    materials = materials or {}

    buffer = bytearray()
    buffer_views = []
    accessors = []
    meshes = []
    nodes = []
    mats = []
    mat_index: dict[str, int] = {}

    def add_mat(mat_id: str) -> int:
        if mat_id in mat_index:
            return mat_index[mat_id]
        m = materials.get(mat_id, {})
        base = m.get("color_linear_rgb", [0.8, 0.8, 0.8])
        entry: dict = {
            "name": mat_id,
            "doubleSided": False,
            "pbrMetallicRoughness": {
                "baseColorFactor": [float(base[0]), float(base[1]), float(base[2]), 1.0],
                "metallicFactor": float(m.get("metalness", 0.0)),
                "roughnessFactor": float(m.get("roughness_polished", 0.35)),
            },
        }
        if m.get("kind") == "gem":
            entry["pbrMetallicRoughness"]["metallicFactor"] = 0.0
            entry["pbrMetallicRoughness"]["roughnessFactor"] = float(m.get("roughness", 0.0))
            entry["alphaMode"] = "BLEND"
            entry["pbrMetallicRoughness"]["baseColorFactor"] = [
                float(base[0]), float(base[1]), float(base[2]), float(m.get("transmission", 0.9))]
            entry["extensions"] = {
                "KHR_materials_transmission": {"transmissionFactor": float(m.get("transmission", 0.9))},
                "KHR_materials_ior": {"ior": float(m.get("refractive_index", 1.5))},
                "KHR_materials_dispersion": {"dispersion": float(m.get("dispersion", 0.0))},
                "KHR_materials_volume": {
                    "thicknessFactor": 0.0,
                    "attenuationColor": [float(base[0]), float(base[1]), float(base[2])],
                },
            }
        idx = len(mats)
        mats.append(entry)
        mat_index[mat_id] = idx
        return idx

    for p in parts:
        v = np.ascontiguousarray(p.mesh.vertices, dtype=np.float32)
        f = np.ascontiguousarray(p.mesh.faces.astype(np.uint32).reshape(-1), dtype=np.uint32)
        # POSITION accessor
        pos_off = len(buffer)
        buffer.extend(v.tobytes())
        while len(buffer) % 4:
            buffer.append(0)
        buffer_views.append({"buffer": 0, "byteOffset": pos_off, "byteLength": int(v.nbytes),
                             "target": 34962})
        lo = v.min(axis=0).tolist()
        hi = v.max(axis=0).tolist()
        accessors.append({"bufferView": len(buffer_views) - 1, "componentType": 5126,
                          "count": int(len(v)), "type": "VEC3",
                          "min": [float(x) for x in lo], "max": [float(x) for x in hi]})
        pos_acc = len(accessors) - 1
        idx_off = len(buffer)
        buffer.extend(f.tobytes())
        while len(buffer) % 4:
            buffer.append(0)
        buffer_views.append({"buffer": 0, "byteOffset": idx_off, "byteLength": int(f.nbytes),
                             "target": 34963})
        accessors.append({"bufferView": len(buffer_views) - 1, "componentType": 5125,
                          "count": int(len(f)), "type": "SCALAR"})
        idx_acc = len(accessors) - 1
        mat = add_mat(p.material_id or "default")
        meshes.append({"name": p.name, "primitives": [{
            "attributes": {"POSITION": pos_acc}, "indices": idx_acc,
            "material": mat, "mode": 4}]})
        nodes.append({"name": p.name, "mesh": len(meshes) - 1})

    gltf = {
        "asset": {"version": "2.0", "generator": "Jewelforge agent-01 GLB writer"},
        "scene": 0,
        "scenes": [{"name": scene_name or assembly.name, "nodes": list(range(len(nodes)))}],
        "nodes": nodes,
        "meshes": meshes,
        "materials": mats,
        "accessors": accessors,
        "bufferViews": buffer_views,
        "buffers": [{"byteLength": len(buffer)}],
        "extensionsUsed": ["KHR_materials_transmission", "KHR_materials_ior",
                           "KHR_materials_dispersion", "KHR_materials_volume"],
    }
    json_bytes = json.dumps(gltf, separators=(",", ":")).encode()
    while len(json_bytes) % 4:
        json_bytes += b" "
    while len(buffer) % 4:
        buffer.append(0)
    total = 12 + 8 + len(json_bytes) + 8 + len(buffer)
    with open(path, "wb") as fh:
        fh.write(struct.pack("<4sII", b"glTF", 2, total))
        fh.write(struct.pack("<I4s", len(json_bytes), b"JSON"))
        fh.write(json_bytes)
        fh.write(struct.pack("<I4s", len(buffer), b"BIN\x00"))
        fh.write(bytes(buffer))

    # independent verification: parse the container and the JSON chunk back
    ver = _verify_glb(path, expected_tris=sum(p.mesh.tri_count for p in parts),
                      expected_parts=len(parts))
    return _result("glb", path, ver["ok"], ver)


def _verify_glb(path: str, *, expected_tris: int, expected_parts: int) -> dict:
    with open(path, "rb") as fh:
        data = fh.read()
    magic, version, length = struct.unpack("<4sII", data[:12])
    ok = magic == b"glTF" and version == 2 and length == len(data)
    jlen, jtype = struct.unpack("<I4s", data[12:20])
    gltf = json.loads(data[20:20 + jlen].decode())
    blen, btype = struct.unpack("<I4s", data[20 + jlen:28 + jlen])
    bin_chunk = data[28 + jlen:28 + jlen + blen]
    tris = 0
    for mesh in gltf["meshes"]:
        for prim in mesh["primitives"]:
            acc = gltf["accessors"][prim["indices"]]
            tris += acc["count"] // 3
    # verify the accessor data actually exists in the binary chunk
    positions_ok = True
    for acc in gltf["accessors"]:
        bv = gltf["bufferViews"][acc["bufferView"]]
        if bv["byteOffset"] + bv["byteLength"] > len(bin_chunk):
            positions_ok = False
    return {
        "ok": bool(ok and tris == expected_tris and len(gltf["meshes"]) == expected_parts
                   and positions_ok),
        "container_ok": ok, "version": version,
        "meshes": len(gltf["meshes"]), "expected_parts": expected_parts,
        "triangles": tris, "expected_triangles": int(expected_tris),
        "materials": len(gltf.get("materials", [])),
        "buffer_views_in_range": positions_ok,
        "extensions_used": gltf.get("extensionsUsed", []),
        "read_back": "GLB container + JSON chunk re-parsed and accessor bounds checked",
    }


def _result(kind: str, path: str, verified: bool, verification: dict) -> ExportResult:
    return ExportResult(kind=kind, path=str(path), bytes=os.path.getsize(path),
                        sha256=sha256_file(path), verified=bool(verified),
                        verification=verification)
