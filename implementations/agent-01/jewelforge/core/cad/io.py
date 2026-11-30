"""Import: STL/OBJ/PLY meshes -> MeshData -> optional OCCT shell/solid.

The importer is used by the *reconstruction* pipeline: measured components from
photographs are built as parametric solids where possible, and as meshes where
they are not (organic relief, filigree scanned from a reference). To keep one
pipeline, everything ends up as a MeshData; meshes that must be manufacturing
solids are converted with `mesh_to_solid()` and then validated like any other
B-rep, with the conversion result reported honestly (a mesh sewn into a shell is
often NOT a valid solid and we say so).
"""
from __future__ import annotations

import numpy as np

from ..geometry.mesh import MeshData
from . import occt as K


def read_stl(path: str) -> MeshData:
    from OCP.StlAPI import StlAPI_Reader
    from OCP.TopoDS import TopoDS_Shape
    from OCP.BRep import BRep_Tool
    from OCP.TopAbs import TopAbs_ShapeEnum
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopLoc import TopLoc_Location
    from OCP.Poly import Poly_Triangulation

    shape = TopoDS_Shape()
    ok = StlAPI_Reader().Read(shape, str(path))
    if not ok or shape.IsNull():
        raise RuntimeError(f"could not read STL: {path}")
    return _shape_to_mesh(shape, "stl_import")


def _shape_to_mesh(shape, name: str) -> MeshData:
    from OCP.BRep import BRep_Tool
    from OCP.TopAbs import TopAbs_Orientation, TopAbs_ShapeEnum
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopoDS import TopoDS
    from OCP.Poly import Poly_Triangulation

    verts, tris = [], []
    exp = TopExp_Explorer(shape, TopAbs_ShapeEnum.TopAbs_FACE)
    while exp.More():
        face = TopoDS.Face_s(exp.Current())
        loc = TopLoc_Location()
        tri = BRep_Tool.Triangulation_s(face, loc)
        if tri is not None and tri.NbTriangles() > 0:
            base = len(verts)
            trsf = loc.Transformation()
            for i in range(1, tri.NbNodes() + 1):
                p = tri.Node(i).Transformed(trsf)
                verts.append((p.X(), p.Y(), p.Z()))
            rev = face.Orientation() == TopAbs_Orientation.TopAbs_REVERSED
            for i in range(1, tri.NbTriangles() + 1):
                a, b, c = tri.Triangle(i).Get()
                if rev:
                    tris.append((base + a - 1, base + c - 1, base + b - 1))
                else:
                    tris.append((base + a - 1, base + b - 1, base + c - 1))
        exp.Next()
    return MeshData(np.array(verts, float), np.array(tris, np.int32).reshape(-1, 3), name=name)


def read_obj(path: str) -> MeshData:
    verts, faces = [], []
    with open(path, "r", errors="replace") as fh:
        for line in fh:
            if line.startswith("v "):
                _, x, y, z = line.split()[:4]
                verts.append((float(x), float(y), float(z)))
            elif line.startswith("f "):
                parts = line.split()[1:]
                idx = []
                for p in parts:
                    v = int(p.split("/")[0])
                    idx.append(v - 1 if v > 0 else len(verts) + v)
                for k in range(1, len(idx) - 1):
                    faces.append((idx[0], idx[k], idx[k + 1]))
    return MeshData(np.array(verts, float), np.array(faces, np.int32).reshape(-1, 3),
                    name="obj_import")


def read_ply(path: str) -> MeshData:
    import trimesh
    tm = trimesh.load(path, process=True)
    return MeshData(np.asarray(tm.vertices), np.asarray(tm.faces), name="ply_import")


def read_any(path: str) -> MeshData:
    low = str(path).lower()
    if low.endswith(".stl"):
        return read_stl(path)
    if low.endswith(".obj"):
        return read_obj(path)
    if low.endswith(".ply"):
        return read_ply(path)
    raise ValueError(f"unsupported import format: {path}")


def mesh_to_solid(mesh: MeshData, *, sew_tolerance: float = 1e-4) -> dict:
    """Attempt to build an OCCT solid from a triangle mesh.

    Returns a report; `solid` is None when the conversion failed. The failure
    is reported, never hidden: most decorative meshes do not convert cleanly and
    the caller must decide whether to keep them as mesh-only parts.
    """
    from OCP.BRepBuilderAPI import (BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon,
                                    BRepBuilderAPI_MakeSolid, BRepBuilderAPI_Sewing)
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.TopoDS import TopoDS
    from OCP.gp import gp_Pnt

    w = mesh
    faces = []
    for a, b, c in w.faces:
        p = w.vertices[[a, b, c]]
        poly = BRepBuilderAPI_MakePolygon()
        for q in p:
            poly.Add(gp_Pnt(float(q[0]), float(q[1]), float(q[2])))
        poly.Close()
        if not poly.IsDone():
            continue
        try:
            mk = BRepBuilderAPI_MakeFace(poly.Wire())
            if mk.IsDone():
                faces.append(mk.Face())
        except Exception:
            continue
    if not faces:
        return {"ok": False, "reason": "no faces could be built", "solid": None}
    sewing = BRepBuilderAPI_Sewing(sew_tolerance)
    for f in faces:
        sewing.Add(f)
    sewing.Perform()
    sewn = sewing.SewedShape()
    free = sewing.NbFreeEdges()
    multiple = sewing.NbMultipleEdges()
    report = {"faces_built": len(faces), "faces_input": int(mesh.tri_count),
              "free_edges": int(free), "multiple_edges": int(multiple)}
    try:
        solid = BRepBuilderAPI_MakeSolid(TopoDS.Shell_s(sewn)).Solid()
    except Exception as exc:
        report.update({"ok": False, "reason": f"solid construction failed: {exc}", "solid": None})
        return report
    valid = bool(BRepCheck_Analyzer(solid).IsValid())
    report.update({
        "ok": valid and free == 0,
        "solid": solid if (valid and free == 0) else None,
        "brep_valid": valid,
        "reason": None if (valid and free == 0) else
                  ("sewn shell has free edges" if free else "BRepCheck rejected the solid"),
    })
    return report
