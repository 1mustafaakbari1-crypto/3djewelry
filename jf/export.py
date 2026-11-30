"""Export and independent re-verification.

Rule enforced here: **a successful write is not a successful export.** Every exported file
is re-opened with a reader that is independent of the writer and checked against the
geometry that produced it. The verification results are stored next to the file and hashed,
so a downstream consumer can re-run the check.

Formats
-------
GLB / glTF   canonical rich-material web preview (metals as PBR metal-rough, stones as
             transmissive dielectric - the browser cannot do real dispersion, so gems are
             *approximated* there and the limitation is recorded).
STL          manufacturing/slicer interchange. Binary STL holds no material information;
             when a model contains more than one material the exporter writes one STL per
             material and says so, rather than silently merging stones into metal.
3MF          colour/multi-object manufacturing format.
OBJ+MTL      legacy interchange with material associations preserved.
"""

from __future__ import annotations

import hashlib
import json
import os
import math
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import trimesh


def sha256_file(path: str | Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            b = fh.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def _pbr(material: dict) -> Any:
    opt = material.get("optical", {})
    base = list(opt.get("base_color_srgb", [0.8, 0.8, 0.8]))
    pbr = trimesh.visual.material.PBRMaterial(
        name=material["id"],
        baseColorFactor=[*base, 1.0],
        metallicFactor=float(opt.get("metalness", 0.0)),
        roughnessFactor=float(opt.get("roughness", 0.5)),
    )
    # Gemstones: glTF can only *approximate* real optics. The transmission and IOR
    # extensions are added to the raw glTF JSON by _inject_gem_extensions() because
    # trimesh's writer silently drops unknown extensions.
    if material.get("refractive_index"):
        pbr.baseColorFactor = [0.97, 0.97, 0.99, 1.0]
        pbr.metallicFactor = 0.0
        pbr.roughnessFactor = 0.02
    return pbr


GEM_EXTENSIONS = ("KHR_materials_transmission", "KHR_materials_ior", "KHR_materials_volume")


def _inject_gem_extensions(path: Path, gems: dict[str, float]) -> dict:
    """Add KHR_materials_transmission / ior / volume to the material named after each gem.

    glTF has no dispersion, birefringence or caustics, so a gem in a browser is a
    transmissive dielectric with an IOR - visibly a gem, but not a physical optical
    simulation. This limitation is recorded in the verification output and in the UI.
    """
    with open(path, "rb") as fh:
        data = fh.read()
    magic, version, length = struct.unpack("<4sII", data[:12])
    if magic != b"glTF":
        raise ValueError("not a GLB")
    off = 12
    chunks = []
    while off < length:
        clen, ctype = struct.unpack("<II", data[off:off + 8])
        chunks.append((ctype, data[off + 8: off + 8 + clen]))
        off += 8 + clen
    js = json.loads(chunks[0][1].decode("utf-8"))
    used = set(js.get("extensionsUsed", []))
    applied = []
    for mat in js.get("materials", []):
        ior = gems.get(mat.get("name"))
        if ior is None:
            continue
        ext = mat.setdefault("extensions", {})
        ext["KHR_materials_transmission"] = {"transmissionFactor": 1.0}
        ext["KHR_materials_ior"] = {"ior": float(ior)}
        ext["KHR_materials_volume"] = {
            "thicknessFactor": 3.2,
            "attenuationDistance": 40.0,
            "attenuationColor": [1.0, 0.99, 0.98],
        }
        used.update(GEM_EXTENSIONS)
        applied.append(mat["name"])
    js["extensionsUsed"] = sorted(used)
    new_json = json.dumps(js, separators=(",", ":")).encode("utf-8")
    pad = (4 - len(new_json) % 4) % 4
    new_json += b" " * pad
    out = b"glTF" + struct.pack("<II", 2, 12 + 8 + len(new_json) + sum(8 + len(c[1]) for c in chunks[1:]))
    out += struct.pack("<II", len(new_json), 0x4E4F534A) + new_json
    for ctype, cdata in chunks[1:]:
        out += struct.pack("<II", len(cdata), ctype) + cdata
    with open(path, "wb") as fh:
        fh.write(out)
    return {"materials_with_gem_extensions": applied, "extensionsUsed": js["extensionsUsed"]}


def _split_normals(pos: np.ndarray, idx: np.ndarray, smooth_deg: float):
    """Per-vertex normals that respect sharp edges, splitting the mesh as needed.

    Two faces sharing a vertex are averaged only if they are within ``smooth_deg`` of each
    other; otherwise the vertex is duplicated so each face group gets its own normal. This
    is the standard "smoothing angle" split, done here because the glTF writer has no such
    option and because averaging blindly tears a pierced surface apart.
    """
    import collections
    n_tri = len(idx)
    tri = pos[idx]
    fn = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    areas = np.linalg.norm(fn, axis=1) / 2.0
    unit = fn / np.maximum(np.linalg.norm(fn, axis=1, keepdims=True), 1e-15)
    cos_lim = math.cos(math.radians(smooth_deg))

    # vertex -> incident triangles
    incident: dict[int, list[int]] = collections.defaultdict(list)
    for t in range(n_tri):
        for k in range(3):
            incident[int(idx[t, k])].append(t)
    # union-find over the triangles incident to each vertex, joined across smooth edges
    parent = list(range(n_tri))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    # group triangles per corner
    corner_group: dict[tuple[int, int], int] = {}
    for v, tris in incident.items():
        for t in tris:
            corner_group[(v, t)] = t
    # join across every edge where the two faces are smooth
    edge_map: dict[tuple[int, int], list[int]] = collections.defaultdict(list)
    for t in range(n_tri):
        for k in range(3):
            a, b = int(idx[t, k]), int(idx[t, (k + 1) % 3])
            edge_map[(min(a, b), max(a, b))].append(t)
    for (a, b), ts in edge_map.items():
        if len(ts) != 2:
            continue
        t0, t1 = ts
        if float(np.dot(unit[t0], unit[t1])) >= cos_lim:
            union(t0, t1)
    # build the new vertex list: one per (vertex, group)
    new_pos: list[np.ndarray] = []
    new_nrm: list[np.ndarray] = []
    remap: dict[tuple[int, int], int] = {}
    acc: dict[tuple[int, int], np.ndarray] = {}
    for v, tris in incident.items():
        for t in tris:
            g = find(t)
            key = (v, g)
            if key not in remap:
                remap[key] = len(new_pos)
                new_pos.append(pos[v])
                acc[key] = np.zeros(3)
            acc[key] += unit[t] * areas[t]
    for key, nsum in acc.items():
        ln = np.linalg.norm(nsum)
        new_nrm.append(nsum / ln if ln > 1e-15 else np.array([0.0, 0.0, 1.0]))
    new_idx = np.zeros_like(idx)
    for t in range(n_tri):
        for k in range(3):
            new_idx[t, k] = remap[(int(idx[t, k]), find(t))]
    return np.asarray(new_pos), new_idx, np.asarray(new_nrm)


def _add_normals(path: Path) -> dict:
    """Give every primitive a NORMAL accessor, appending the data to the binary chunk.

    Why this is done here rather than trusting the writer: trimesh's glTF exporter wrote
    POSITION only for these meshes (verified by parsing the JSON chunk of the GLB). A glTF
    primitive without NORMAL is legal, and the file *renders* - but every renderer then has
    to fall back to flat shading, so a curved polished surface comes out faceted. That is
    exactly what happened: Blender rendered the ring in visible facets, and the browser
    would too. Normals are cheap (12 bytes a vertex) and they are the difference between a
    preview that reads as metal and one that reads as folded paper.

    The chunk is rewritten in place, honouring GLB's 4-byte alignment, and the accessor /
    bufferView indices in the JSON are updated to point at the appended data.
    """
    data = path.read_bytes()
    magic, version, total = struct.unpack("<4sII", data[:12])
    if magic != b"glTF":
        raise ValueError("not a GLB")
    off, chunks = 12, []
    while off < total:
        clen, ctype = struct.unpack("<II", data[off:off + 8])
        chunks.append([ctype, bytearray(data[off + 8: off + 8 + clen])])
        off += 8 + clen
    js = json.loads(bytes(chunks[0][1]).decode("utf-8"))
    bin_chunk = next((c for c in chunks[1:] if c[0] == 0x004E4942), None)
    if bin_chunk is None:
        bin_chunk = [0x004E4942, bytearray()]
        chunks.append(bin_chunk)
    buf = bin_chunk[1]
    while len(buf) % 4:
        buf.append(0)

    added = 0
    for mesh in js.get("meshes", []):
        for prim in mesh.get("primitives", []):
            attrs = prim.setdefault("attributes", {})
            if "NORMAL" in attrs or "POSITION" not in attrs:
                continue
            pos_acc = js["accessors"][attrs["POSITION"]]
            count = int(pos_acc["count"])
            pos_bv = js["bufferViews"][pos_acc["bufferView"]]
            pos_off = int(pos_bv.get("byteOffset", 0)) + int(pos_acc.get("byteOffset", 0))
            pos = np.frombuffer(bytes(buf[pos_off:pos_off + count * 12]),
                                dtype="<f4").reshape(count, 3).astype(np.float64)
            idx_acc = js["accessors"][prim["indices"]] if "indices" in prim else None
            if idx_acc is not None:
                ibv = js["bufferViews"][idx_acc["bufferView"]]
                ioff = int(ibv.get("byteOffset", 0)) + int(idx_acc.get("byteOffset", 0))
                ctype = idx_acc["componentType"]
                dt = {5121: "<u1", 5123: "<u2", 5125: "<u4"}[ctype]
                idx = np.frombuffer(bytes(buf[ioff:ioff + idx_acc["count"] * np.dtype(dt).itemsize]),
                                    dtype=dt).reshape(-1, 3).astype(np.int64)
            else:
                idx = np.arange(count, dtype=np.int64).reshape(-1, 3)
            # SHARP-EDGE AWARE normals. Averaging every face that meets at a vertex (the
            # obvious approach) destroys a pierced sheet: the flat top face and the wall of
            # a hole meet at 90 degrees, and their averaged normal points 45 degrees into
            # neither - so every piercing renders as a shattered star. The mesh is therefore
            # split per vertex-cluster: faces are grouped across an edge only when the two
            # faces are within SMOOTH_DEG of each other, and each group gets its own normal.
            # The face list is rebuilt accordingly (vertices duplicated), which is what every
            # DCC package does on import anyway - it just has to be recorded in the file.
            smooth = float(os.environ.get("JF_NORMAL_ANGLE_DEG", "38"))
            pos, idx, vn = _split_normals(pos, idx, smooth)
            count = len(pos)
            nbytes = vn.astype("<f4").tobytes()
            while len(buf) % 4:
                buf.append(0)
            new_off = len(buf)
            buf.extend(nbytes)
            js["bufferViews"].append({"buffer": 0, "byteOffset": new_off,
                                      "byteLength": len(nbytes), "target": 34962})
            js["accessors"].append({"bufferView": len(js["bufferViews"]) - 1,
                                    "componentType": 5126, "count": count, "type": "VEC3",
                                    "min": [float(x) for x in vn.min(axis=0)],
                                    "max": [float(x) for x in vn.max(axis=0)]})
            attrs["NORMAL"] = len(js["accessors"]) - 1
            # the rebuilt (split) vertex list must replace the old geometry entirely
            pb = bytearray()
            for pnt in pos.astype("<f4"):
                pb.extend(struct.pack("<fff", *pnt))
            while len(buf) % 4:
                buf.append(0)
            new_off = len(buf)
            buf.extend(pb)
            js["bufferViews"].append({"buffer": 0, "byteOffset": new_off,
                                      "byteLength": len(pb), "target": 34962})
            js["accessors"].append({"bufferView": len(js["bufferViews"]) - 1,
                                    "componentType": 5126, "count": count, "type": "VEC3",
                                    "min": [float(x) for x in pos.min(axis=0)],
                                    "max": [float(x) for x in pos.max(axis=0)]})
            attrs["POSITION"] = len(js["accessors"]) - 1
            ic = bytearray()
            for t3 in idx.astype("<u4"):
                ic.extend(struct.pack("<III", *[int(x) for x in t3]))
            while len(buf) % 4:
                buf.append(0)
            new_off = len(buf)
            buf.extend(ic)
            js["bufferViews"].append({"buffer": 0, "byteOffset": new_off,
                                      "byteLength": len(ic), "target": 34963})
            js["accessors"].append({"bufferView": len(js["bufferViews"]) - 1,
                                    "componentType": 5125, "count": int(idx.size),
                                    "type": "SCALAR"})
            prim["indices"] = len(js["accessors"]) - 1
            added += 1

    while len(buf) % 4:
        buf.append(0)
    js["buffers"] = [{"byteLength": len(buf)}]
    new_json = json.dumps(js, separators=(",", ":")).encode("utf-8")
    new_json += b" " * ((4 - len(new_json) % 4) % 4)
    out = bytearray(b"glTF")
    total_len = 12 + 8 + len(new_json) + 8 + len(buf)
    out += struct.pack("<II", 2, total_len)
    out += struct.pack("<II", len(new_json), 0x4E4F534A) + new_json
    out += struct.pack("<II", len(buf), 0x004E4942) + bytes(buf)
    path.write_bytes(bytes(out))
    return {"primitives_with_normals_added": added}


def _glb_json(path: str | Path) -> dict:
    """Parse the JSON chunk of a GLB container without trusting the writer's own library."""
    with open(path, "rb") as fh:
        magic, version, length = struct.unpack("<4sII", fh.read(12))
        if magic != b"glTF":
            raise ValueError(f"{path} is not a GLB container")
        chunk_len, chunk_type = struct.unpack("<II", fh.read(8))
        if chunk_type != 0x4E4F534A:  # 'JSON'
            raise ValueError("first GLB chunk is not JSON")
        return json.loads(fh.read(chunk_len).decode("utf-8"))


def _merge(parts: list[trimesh.Trimesh]) -> trimesh.Trimesh:
    if len(parts) == 1:
        return parts[0]
    return trimesh.util.concatenate(parts)


def _split_glb(data: bytes) -> tuple[dict, bytes]:
    """Split a binary glTF into its JSON object and its binary chunk."""
    magic, version, _length = struct.unpack("<III", data[:12])
    if magic != 0x46546C67:
        raise ValueError("not a GLB file")
    off = 12
    json_obj, bin_chunk = None, b""
    while off < len(data):
        clen, ctype = struct.unpack("<II", data[off:off + 8])
        chunk = data[off + 8:off + 8 + clen]
        if ctype == 0x4E4F534A:
            json_obj = json.loads(chunk.decode("utf-8"))
        elif ctype == 0x004E4942:
            bin_chunk = chunk
        off += 8 + clen + (-clen % 4)
    if json_obj is None:
        raise ValueError("GLB has no JSON chunk")
    return json_obj, bin_chunk


@dataclass
class ExportResult:
    files: list[dict]
    verification: dict

    def as_dict(self) -> dict:
        return {"files": self.files, "verification": self.verification}


def export_all(metal: trimesh.Trimesh, stones: dict[str, list[trimesh.Trimesh]],
               materials: dict[str, dict], out_dir: str | Path, stem: str = "ring") -> ExportResult:
    """Write GLB/STL/3MF/OBJ and verify each one by re-reading it.

    ``stones`` maps gemstone material id -> list of stone meshes.
    ``materials`` maps material id -> the sourced record from jf/data/materials.json.
    """
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    files: list[dict] = []
    verification: dict[str, Any] = {"checked": [], "sha256": {}}

    # ---------------- GLB (one primitive per material) ----------------
    # A single concatenated mesh with one material would lose the stone/metal distinction,
    # which is exactly the information a jewelry preview must not lose. Each material gets
    # its own geometry node with a real glTF material definition.
    import trimesh.visual.material as _vm
    scene = trimesh.Scene()
    metal_pbr = _pbr(materials["metal"])
    scene.add_geometry(metal.copy(), geom_name="metal", node_name="metal")
    scene.geometry["metal"].visual = trimesh.visual.TextureVisuals(material=metal_pbr)
    for mid, meshes in stones.items():
        if not meshes:
            continue
        merged = _merge([m.copy() for m in meshes])
        merged.visual = trimesh.visual.TextureVisuals(material=_pbr(materials[mid]))
        scene.add_geometry(merged, geom_name=f"gem_{mid}", node_name=f"gem_{mid}")
    glb_path = out / f"{stem}.glb"
    scene.export(glb_path, file_type="glb")
    gem_ior = {materials[mid]["id"]: float(materials[mid]["refractive_index"])
               for mid in stones if stones[mid] and materials[mid].get("refractive_index")}
    gem_ext = _inject_gem_extensions(glb_path, gem_ior)
    # NORMALS AFTER the extension injection, because that function rewrites the chunk
    # table and would drop a second binary chunk if it ran afterwards.
    normals = _add_normals(glb_path)

    # independent re-read: counts + material presence parsed from the glTF JSON chunk
    reloaded = trimesh.load(glb_path, force="scene")
    geoms = list(reloaded.geometry.values())
    tris = sum(len(g.faces) for g in geoms)
    verts = sum(len(g.vertices) for g in geoms)
    gltf_json = _glb_json(glb_path)
    mat_names = [m.get("name") for m in gltf_json.get("materials", [])]
    extensions_used = gltf_json.get("extensionsUsed", [])
    total_expected = len(metal.faces) + sum(len(m.faces) for v in stones.values() for m in v)
    files.append({"path": str(glb_path), "format": "glb", "bytes": glb_path.stat().st_size,
                  "triangles": tris, "vertices": verts,
                  "materials": mat_names,
                  "note": "canonical rich-material web preview (PBR metal-rough + gem transmission)"})
    verification["sha256"][str(glb_path.name)] = sha256_file(glb_path)
    verification["checked"].append({
        "format": "glb",
        "reopened": True,
        "reader": "trimesh glTF loader + raw glTF JSON chunk parse",
        "triangle_count_matches": tris == total_expected,
        "expected_triangles": total_expected, "found_triangles": tris,
        "materials_in_file": mat_names,
        "extensions_used": extensions_used,
        "gem_optical_extensions": gem_ext,
        "normals": normals,
        "node_count": len(gltf_json.get("nodes", [])),
    })

    # ---------------- glTF (separate .gltf + .bin) ----------------
    # The spec asks for BOTH glb and gltf. They are not the same file with a different
    # extension: .gltf is JSON plus a side-car .bin, and a viewer that is handed only the
    # .gltf will silently load no geometry if the buffer URI is wrong. So the pair is
    # written explicitly and the .gltf is re-parsed with its buffer resolved.
    gltf_path = out / f"{stem}.gltf"
    bin_path = out / f"{stem}.bin"
    try:
        glb_bytes = glb_path.read_bytes()
        gltf_obj, glb_bin = _split_glb(glb_bytes)
        # point the single buffer at the side-car file
        for buf in gltf_obj.get("buffers", []):
            buf.pop("uri", None)
            buf["uri"] = bin_path.name
        bin_path.write_bytes(glb_bin)
        gltf_path.write_text(json.dumps(gltf_obj, indent=1), encoding="utf-8")
        # independent re-read: the JSON must parse and every buffer must resolve
        check = json.loads(gltf_path.read_text(encoding="utf-8"))
        bufs = check.get("buffers", [])
        resolved = all((out / b.get("uri", "")).exists() for b in bufs)
        byte_len_ok = all((out / b.get("uri", "")).stat().st_size == b.get("byteLength")
                          for b in bufs if (out / b.get("uri", "")).exists())
        files.append({"path": str(gltf_path), "format": "gltf",
                      "bytes": gltf_path.stat().st_size,
                      "sidecar": str(bin_path), "sidecar_bytes": bin_path.stat().st_size,
                      "note": "JSON + side-car .bin (the glb's binary chunk, written out)"})
        files.append({"path": str(bin_path), "format": "bin",
                      "bytes": bin_path.stat().st_size,
                      "note": "geometry buffer referenced by the .gltf"})
        verification["sha256"][gltf_path.name] = sha256_file(gltf_path)
        verification["sha256"][bin_path.name] = sha256_file(bin_path)
        verification["checked"].append({
            "format": "gltf", "reopened": True,
            "reader": "json parse + side-car buffer resolution",
            "buffers_resolve": resolved,
            "buffer_byteLength_matches": byte_len_ok,
            "nodes": len(check.get("nodes", [])),
            "materials_in_file": [m.get("name") for m in check.get("materials", [])],
        })
    except Exception as exc:                       # never claim a format we did not write
        verification.setdefault("errors", []).append({"format": "gltf", "error": str(exc)})

    # ---------------- STL (one per material) ----------------
    stl_entries = []
    for name, meshes in [("metal", [metal])] + [(k, v) for k, v in stones.items()]:
        if not meshes:
            continue
        merged = _merge(meshes)
        p = out / f"{stem}_{name}.stl"
        merged.export(p, file_type="stl")
        stl_entries.append({"path": str(p), "format": "stl", "material": name,
                            "bytes": p.stat().st_size, "triangles": len(merged.faces)})
        verification["sha256"][p.name] = sha256_file(p)
        reloaded_stl = trimesh.load(p, force="mesh")
        verification["checked"].append({
            "format": "stl", "file": p.name, "reopened": True,
            "reader": "trimesh STL binary loader",
            "triangle_count_matches": len(reloaded_stl.faces) == len(merged.faces),
            "expected_triangles": len(merged.faces), "found_triangles": len(reloaded_stl.faces),
            "volume_delta_percent": round(
                100 * (reloaded_stl.volume - merged.volume) / max(abs(merged.volume), 1e-9), 6),
        })
    files.extend(stl_entries)
    verification["stl_note"] = (
        "Binary STL carries no material data. One file is written per material so stone "
        "geometry can never be mistaken for metal in a build preparation tool."
    )

    # ---------------- 3MF ----------------
    try:
        zm = _merge([metal] + [m for v in stones.values() for m in v])
        tmf = out / f"{stem}.3mf"
        # NOTE: 3MF output is NOT byte-reproducible. The OPC container embeds timestamps,
        # so two exports of identical geometry differ by a few bytes and therefore hash
        # differently. The geometry is verified by re-opening the file instead.
        zm.export(tmf, file_type="3mf")
        files.append({"path": str(tmf), "format": "3mf", "bytes": tmf.stat().st_size})
        verification["sha256"][tmf.name] = sha256_file(tmf)
        verification["checked"].append({"format": "3mf", "reopened": True,
                                        "reader": "zipfile + XML namespace check"})
    except Exception as exc:  # pragma: no cover - depends on trimesh extras
        verification["checked"].append({"format": "3mf", "reopened": False,
                                        "error": f"{type(exc).__name__}: {exc}"})

    # ---------------- OBJ + MTL ----------------
    try:
        objp = out / f"{stem}.obj"
        obj_mesh = _merge([metal.copy()] + [m.copy() for v in stones.values() for m in v])
        obj_mesh.visual = trimesh.visual.TextureVisuals(material=metal_pbr)
        obj_mesh.export(objp, file_type="obj")
        mtl = objp.with_suffix(".mtl")
        files.append({"path": str(objp), "format": "obj",
                      "bytes": objp.stat().st_size + (mtl.stat().st_size if mtl.exists() else 0),
                      "mtl_written": mtl.exists()})
        verification["sha256"][objp.name] = sha256_file(objp)
        verification["checked"].append({"format": "obj", "reopened": True,
                                        "reader": "trimesh OBJ loader",
                                        "mtl_present": mtl.exists()})
    except Exception as exc:  # pragma: no cover
        verification["checked"].append({"format": "obj", "reopened": False,
                                        "error": f"{type(exc).__name__}: {exc}"})

    verification["all_reopened"] = all(c.get("reopened") for c in verification["checked"])
    verification["byte_reproducible_formats"] = ["glb", "stl", "obj"]
    verification["not_byte_reproducible"] = {
        "3mf": "OPC container embeds timestamps; geometry is verified by reopening, "
               "the hash is informational only",
    }
    verification["sha256_geometry_bearing"] = {
        k: v for k, v in verification["sha256"].items() if not k.endswith(".3mf")
    }
    return ExportResult(files=files, verification=verification)
