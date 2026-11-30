"""Export writers AND independent readers for every interchange format.

The readers exist so an export can be verified: writing a file proves nothing on
its own. Each reader is written against the format specification, independently
of the writer, and reports what it actually found.
"""
from __future__ import annotations

import json
import struct
import zipfile
from pathlib import Path

import numpy as np

from ..geometry.mesh import Mesh
from ..materials import pbr_gem, pbr_metal


# ---------------------------------------------------------------------------
# STL
# ---------------------------------------------------------------------------
def write_stl(mesh: Mesh, path, header: str = "JEWELFORGE binary STL") -> dict:
    path = Path(path)
    tris = mesh.triangle_vertices
    normals = mesh.face_normals()
    with path.open("wb") as fh:
        fh.write(header.encode("ascii", "ignore")[:80].ljust(80, b" "))
        fh.write(struct.pack("<I", len(tris)))
        rec = np.zeros(len(tris), dtype=[("n", "<3f4"), ("v", "<9f4"), ("a", "<u2")])
        rec["n"] = normals
        rec["v"] = tris.reshape(-1, 9)
        rec["a"] = 0
        fh.write(rec.tobytes())
    return {"path": str(path), "triangles": int(len(tris)), "bytes": path.stat().st_size,
            "format": "binary STL", "contains_materials": False,
            "note": "STL carries no material, colour or unit information."}


def read_stl(path) -> dict:
    data = Path(path).read_bytes()
    if len(data) < 84:
        return {"ok": False, "error": "file shorter than STL header"}
    count = struct.unpack("<I", data[80:84])[0]
    expected = 84 + count * 50
    ok = len(data) == expected
    verts = np.frombuffer(data[84:], dtype=np.uint8)
    tris = np.zeros((count, 3, 3), dtype=np.float32)
    if ok:
        rec = np.frombuffer(data[84:], dtype=[("n", "<3f4"), ("v", "<9f4"), ("a", "<u2")],
                            count=count)
        tris = rec["v"].reshape(-1, 3, 3)
    lo = tris.reshape(-1, 3).min(axis=0) if ok and count else np.zeros(3)
    hi = tris.reshape(-1, 3).max(axis=0) if ok and count else np.zeros(3)
    return {"ok": ok, "triangles": int(count), "bytes": len(data),
            "expected_bytes": expected, "bbox_min": lo.round(4).tolist(),
            "bbox_max": hi.round(4).tolist()}


# ---------------------------------------------------------------------------
# OBJ + MTL
# ---------------------------------------------------------------------------
def write_obj(mesh: Mesh, path, mtl_path=None, material_name: str = "jf_material",
              material: dict | None = None, groups: dict | None = None) -> dict:
    path = Path(path)
    mtl_path = Path(mtl_path) if mtl_path else path.with_suffix(".mtl")
    groups = groups or mesh.metadata.get("face_groups") or {}
    with path.open("w") as fh:
        fh.write("# JEWELFORGE INDUSTRIAL OBJ export\n")
        fh.write("# units: millimetres\n")
        fh.write(f"mtllib {mtl_path.name}\n")
        for v in mesh.vertices:
            fh.write(f"v {v[0]:.6f} {v[1]:.6f} {v[2]:.6f}\n")
        normals = mesh.vertex_normals()
        for n in normals:
            fh.write(f"vn {n[0]:.6f} {n[1]:.6f} {n[2]:.6f}\n")
        fh.write(f"usemtl {material_name}\n")
        if groups:
            for name, idx in groups.items():
                fh.write(f"g {name}\n")
                for i in idx:
                    f = mesh.faces[i] + 1
                    fh.write(f"f {f[0]}//{f[0]} {f[1]}//{f[1]} {f[2]}//{f[2]}\n")
        else:
            fh.write("g default\n")
            for f in mesh.faces + 1:
                fh.write(f"f {f[0]}//{f[0]} {f[1]}//{f[1]} {f[2]}//{f[2]}\n")
    m = material or {}
    col = m.get("base_color", [0.8, 0.7, 0.3])
    with mtl_path.open("w") as fh:
        fh.write("# JEWELFORGE MTL - approximate material for interchange only\n")
        fh.write(f"newmtl {material_name}\n")
        fh.write(f"Kd {col[0]:.4f} {col[1]:.4f} {col[2]:.4f}\n")
        fh.write("Ka 0.05 0.05 0.05\nKs 0.9 0.9 0.9\nNs 400\nNi 1.45\nd 1.0\n")
        if m.get("metallic", 0) > 0.5:
            fh.write("illum 3\n")
        else:
            fh.write("illum 4\n")
    return {"path": str(path), "mtl": str(mtl_path), "vertices": int(len(mesh.vertices)),
            "faces": int(len(mesh.faces)), "groups": len(groups),
            "format": "Wavefront OBJ + MTL",
            "note": "MTL carries an approximate diffuse/colour only; PBR transmission is "
                    "NOT represented in MTL."}


def read_obj(path) -> dict:
    path = Path(path)
    v = 0
    f = 0
    groups = 0
    lo = np.full(3, np.inf)
    hi = np.full(3, -np.inf)
    mtllib = None
    for line in path.read_text(errors="ignore").splitlines():
        if line.startswith("v "):
            v += 1
            parts = line.split()
            p = np.array([float(parts[1]), float(parts[2]), float(parts[3])])
            lo = np.minimum(lo, p)
            hi = np.maximum(hi, p)
        elif line.startswith("f "):
            f += 1
        elif line.startswith("g "):
            groups += 1
        elif line.startswith("mtllib "):
            mtllib = line.split(None, 1)[1].strip()
    mtl_ok = None
    if mtllib:
        mtl_ok = (path.parent / mtllib).exists()
    return {"ok": v > 0 and f > 0, "vertices": v, "faces": f, "groups": groups,
            "bbox_min": lo.round(4).tolist() if v else None,
            "bbox_max": hi.round(4).tolist() if v else None,
            "mtllib": mtllib, "mtl_present": mtl_ok}


# ---------------------------------------------------------------------------
# GLB (canonical rich-material web format)
# ---------------------------------------------------------------------------
class _GlbBuilder:
    def __init__(self):
        self.blobs: list[bytes] = []
        self.offset = 0
        self.buffer_views: list[dict] = []
        self.accessors: list[dict] = []

    def add(self, array: np.ndarray, component_type: int, type_str: str, target: int,
            minmax: bool = False) -> int:
        arr = np.ascontiguousarray(array)
        data = arr.tobytes()
        pad = (4 - len(data) % 4) % 4
        self.blobs.append(data + b"\x00" * pad)
        view = {"buffer": 0, "byteOffset": self.offset, "byteLength": len(data),
                "target": target}
        self.buffer_views.append(view)
        acc = {"bufferView": len(self.buffer_views) - 1, "componentType": component_type,
               "count": int(arr.shape[0] if arr.ndim else len(arr)), "type": type_str}
        if minmax:
            acc["min"] = [float(x) for x in arr.min(axis=0)]
            acc["max"] = [float(x) for x in arr.max(axis=0)]
        self.accessors.append(acc)
        self.offset += len(data) + pad
        return len(self.accessors) - 1


def write_glb(assembly, path, deflection: float = 0.03,
              title: str = "JEWELFORGE model", upright: bool = True) -> dict:
    """Write a GLB with one mesh node per component and real PBR materials."""
    path = Path(path)
    b = _GlbBuilder()
    meshes, nodes, materials = [], [], []
    mat_index: dict[str, int] = {}

    def material_for(comp) -> int:
        key = f"{comp.material_type}:{comp.material_id}"
        if key in mat_index:
            return mat_index[key]
        if comp.material_type == "gem":
            p = pbr_gem(comp.material_id)
            mat = {
                "name": comp.material_id,
                "pbrMetallicRoughness": {
                    "baseColorFactor": [*p["base_color"], 1.0],
                    "metallicFactor": 0.0,
                    "roughnessFactor": p.get("roughness", 0.02),
                },
                "extensions": {
                    "KHR_materials_transmission": {"transmissionFactor": 1.0},
                    "KHR_materials_ior": {"ior": p.get("ior") or 1.5},
                    "KHR_materials_volume": {"thicknessFactor": 2.0,
                                             "attenuationColor": [*p["base_color"]],
                                             "attenuationDistance": 20.0},
                },
                "doubleSided": False,
            }
        else:
            p = pbr_metal(comp.material_id)
            mat = {
                "name": comp.material_id,
                "pbrMetallicRoughness": {
                    "baseColorFactor": [*p["base_color"], 1.0],
                    "metallicFactor": 1.0,
                    "roughnessFactor": p.get("roughness", 0.06),
                },
            }
        materials.append(mat)
        mat_index[key] = len(materials) - 1
        return mat_index[key]

    for comp in assembly.components:
        if comp.kind == "tooling":
            continue
        try:
            mesh = comp.to_mesh(deflection)
        except Exception:
            continue
        if len(mesh.faces) == 0:
            continue
        pos = b.add(mesh.vertices.astype(np.float32), 5126, "VEC3", 34962, minmax=True)
        nrm = b.add(mesh.vertex_normals().astype(np.float32), 5126, "VEC3", 34962)
        idx = b.add(mesh.faces.astype(np.uint32).reshape(-1), 5125, "SCALAR", 34963)
        prim = {"attributes": {"POSITION": pos, "NORMAL": nrm}, "indices": idx,
                "material": material_for(comp), "mode": 4}
        meshes.append({"name": comp.id, "primitives": [prim]})
        nodes.append({
            "name": comp.id, "mesh": len(meshes) - 1,
            "extras": {"kind": comp.kind, "material_id": comp.material_id,
                       "material_type": comp.material_type, "provenance": comp.provenance,
                       "confidence": comp.confidence,
                       "params": _jsonable(comp.params)},
        })

    bin_data = b"".join(b.blobs)
    scene_nodes = list(range(len(nodes)))
    if upright:
        from .presentation import presentation_quaternion
        nodes.append({"name": "presentation_root",
                      "rotation": presentation_quaternion(),
                      "children": scene_nodes})
        scene_nodes = [len(nodes) - 1]
    gltf = {
        "asset": {"version": "2.0", "generator": "JEWELFORGE INDUSTRIAL",
                  "extras": {"units": "millimetres", "title": title,
                             "coordinate_note": "authored ring axis = +Z, stone = +Y; "
                                                "the presentation_root node rotates +90 deg "
                                                "about X so the stone points up in the viewer. "
                                                "STL/STEP/3MF keep the authored frame."}},
        "scene": 0,
        "scenes": [{"nodes": scene_nodes}],
        "nodes": nodes, "meshes": meshes, "materials": materials,
        "accessors": b.accessors, "bufferViews": b.buffer_views,
        "buffers": [{"byteLength": len(bin_data)}],
        "extensionsUsed": ["KHR_materials_transmission", "KHR_materials_ior",
                           "KHR_materials_volume"],
    }
    json_bytes = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    json_bytes += b" " * ((4 - len(json_bytes) % 4) % 4)
    bin_len = len(bin_data)
    bin_data += b"\x00" * ((4 - bin_len % 4) % 4)
    total = 12 + 8 + len(json_bytes) + 8 + len(bin_data)
    with path.open("wb") as fh:
        fh.write(struct.pack("<III", 0x46546C67, 2, total))
        fh.write(struct.pack("<II", len(json_bytes), 0x4E4F534A))
        fh.write(json_bytes)
        fh.write(struct.pack("<II", len(bin_data), 0x004E4942))
        fh.write(bin_data)
    return {"path": str(path), "bytes": total, "nodes": len(nodes), "meshes": len(meshes),
            "materials": len(materials), "format": "GLB 2.0",
            "materials_note": "PBR metallic-roughness + KHR transmission for gems"}


def _jsonable(obj):
    if isinstance(obj, dict):
        return {str(k): _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    if isinstance(obj, (np.floating, np.integer)):
        return obj.item()
    if isinstance(obj, (str, int, float, bool)) or obj is None:
        return obj
    return str(obj)


def read_glb(path) -> dict:
    """Independent GLB validation: header, chunk structure, JSON, accessor bounds."""
    data = Path(path).read_bytes()
    if len(data) < 20:
        return {"ok": False, "error": "too short"}
    magic, version, length = struct.unpack("<III", data[:12])
    out = {"magic_ok": magic == 0x46546C67, "version": version,
           "declared_length": length, "actual_length": len(data),
           "length_ok": length == len(data)}
    if not out["magic_ok"] or version != 2:
        out.update(ok=False, error="bad magic or version")
        return out
    off = 12
    json_chunk = None
    bin_chunk = None
    while off < len(data):
        clen, ctype = struct.unpack("<II", data[off:off + 8])
        payload = data[off + 8: off + 8 + clen]
        if ctype == 0x4E4F534A:
            json_chunk = json.loads(payload.decode("utf-8"))
        elif ctype == 0x004E4942:
            bin_chunk = payload
        off += 8 + clen
    if json_chunk is None:
        out.update(ok=False, error="no JSON chunk")
        return out
    out["nodes"] = len(json_chunk.get("nodes", []))
    out["meshes"] = len(json_chunk.get("meshes", []))
    out["materials"] = [m.get("name") for m in json_chunk.get("materials", [])]
    out["extensions"] = json_chunk.get("extensionsUsed", [])
    out["units"] = (json_chunk.get("asset", {}).get("extras") or {}).get("units")
    # verify POSITION accessor bounds against the binary payload
    positions = []
    for mesh in json_chunk.get("meshes", []):
        for prim in mesh.get("primitives", []):
            ai = prim["attributes"].get("POSITION")
            if ai is None:
                continue
            acc = json_chunk["accessors"][ai]
            view = json_chunk["bufferViews"][acc["bufferView"]]
            start = view["byteOffset"] + acc.get("byteOffset", 0)
            count = acc["count"]
            if bin_chunk is None:
                continue
            arr = np.frombuffer(bin_chunk[start:start + count * 12], dtype="<f4").reshape(-1, 3)
            positions.append((acc.get("min"), acc.get("max"), float(arr.min()), float(arr.max())))
    mismatches = []
    for declared_min, declared_max, actual_min, actual_max in positions:
        if declared_min is None or declared_max is None:
            continue
        if abs(min(declared_min) - actual_min) > 1e-3 or abs(max(declared_max) - actual_max) > 1e-3:
            mismatches.append({"declared": [declared_min, declared_max],
                              "actual": [actual_min, actual_max]})
    out["position_bounds_mismatches"] = len(mismatches)
    out["ok"] = out["magic_ok"] and out["length_ok"] and len(mismatches) == 0
    return out


# ---------------------------------------------------------------------------
# 3MF
# ---------------------------------------------------------------------------
CONTENT_TYPES = """<?xml version="1.0" encoding="UTF-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>
</Types>"""

RELS = """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>
</Relationships>"""


def write_3mf(assembly, path, deflection: float = 0.03, unit: str = "millimeter",
              metal_only: bool = True, title: str = "JEWELFORGE") -> dict:
    """Write a 3MF package: one object per component, per-object base materials."""
    path = Path(path)
    comps = [c for c in assembly.components
             if c.kind != "tooling" and (not metal_only or c.material_type == "metal")]
    materials = []
    mat_index = {}
    for c in comps:
        if c.material_id in mat_index:
            continue
        if c.material_type == "gem":
            col = pbr_gem(c.material_id)["base_color"]
        else:
            col = pbr_metal(c.material_id)["base_color"]
        mat_index[c.material_id] = len(materials)
        materials.append({"id": c.material_id, "color": col, "type": c.material_type})

    objects = []
    build_items = []
    for oid, c in enumerate(comps, start=1):
        mesh = c.to_mesh(deflection)
        verts = "\n".join(f'<vertex x="{v[0]:.6f}" y="{v[1]:.6f}" z="{v[2]:.6f}"/>'
                          for v in mesh.vertices)
        tris = "\n".join(f'<triangle v1="{f[0]}" v2="{f[1]}" v3="{f[2]}" '
                         f'p1="{mat_index[c.material_id]}" p2="{mat_index[c.material_id]}" '
                         f'p3="{mat_index[c.material_id]}"/>' for f in mesh.faces)
        objects.append(
            f'<object id="{oid}" type="model" name="{c.id}">\n<mesh>\n<vertices>\n{verts}\n'
            f'</vertices>\n<triangles>\n{tris}\n</triangles>\n</mesh>\n</object>')
        build_items.append(f'<item objectid="{oid}"/>')

    basematerials = "\n".join(
        f'<base name="{m["id"]}" displaycolor="#{int(m["color"][0]*255):02X}'
        f'{int(m["color"][1]*255):02X}{int(m["color"][2]*255):02X}FF"/>' for m in materials)
    model = f"""<?xml version="1.0" encoding="UTF-8"?>
<model unit="{unit}" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">
 <metadata name="Title">{title}</metadata>
 <metadata name="Application">JEWELFORGE INDUSTRIAL</metadata>
 <metadata name="Description">Metal-only 3D-printable geometry; gemstones excluded from
 manufacturing files by design (stones are set after casting).</metadata>
 <resources>
  <basematerials id="1">
{basematerials}
  </basematerials>
{chr(10).join(objects)}
 </resources>
 <build>
{chr(10).join(build_items)}
 </build>
</model>
"""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", CONTENT_TYPES)
        z.writestr("_rels/.rels", RELS)
        z.writestr("3D/3dmodel.model", model)
    return {"path": str(path), "objects": len(objects), "materials": len(materials),
            "unit": unit, "metal_only": metal_only, "format": "3MF core specification",
            "bytes": path.stat().st_size}


def read_3mf(path) -> dict:
    import xml.etree.ElementTree as ET
    path = Path(path)
    out = {"ok": False, "error": None}
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            out["parts"] = names
            if "3D/3dmodel.model" not in names:
                out["error"] = "missing 3D/3dmodel.model"
                return out
            xml = z.read("3D/3dmodel.model")
    except Exception as exc:
        out["error"] = str(exc)
        return out
    ns = {"m": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"}
    try:
        root = ET.fromstring(xml)
    except Exception as exc:
        out["error"] = f"XML parse failed: {exc}"
        return out
    out["unit"] = root.get("unit")
    objects = root.findall(".//m:object", ns)
    out["objects"] = len(objects)
    out["triangles"] = sum(len(o.findall(".//m:triangle", ns)) for o in objects)
    out["vertices"] = sum(len(o.findall(".//m:vertex", ns)) for o in objects)
    out["build_items"] = len(root.findall(".//m:build/m:item", ns))
    out["ok"] = out["objects"] > 0 and out["triangles"] > 0 and out["build_items"] > 0
    return out
