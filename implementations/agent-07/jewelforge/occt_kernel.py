"""Exact B-rep kernel adapter built directly on OCCT (via the OCP bindings).

Design notes / evidence
-----------------------
* CadQuery 2.5 is NOT importable in this image: the available `cadquery-ocp`
  wheel is OCCT 8.0.1 while cadquery pins the 7.7/7.8 OCP ABI
  (`ImportError: cannot import name 'TColgp_HArray1OfPnt'`).  Rather than pin an
  unavailable wheel, the project talks to OCCT directly through OCP 8.0.1 -
  fewer layers, full control, same kernel.  Recorded in
  knowledge/failed-experiments/.
* OCCT's `BRepPrimAPI_MakeRevol` only yields the correct *solid* when the
  profile plane is swept around the axis that is normal to it (profile points
  given as (r, 0, z), axis = +Z). Revolving the same profile about +Y around a
  face offset in Y produced a valid-looking but zero-volume solid
  (see knowledge/failed-experiments/occt-revolve-axis.md).  All builders here
  therefore use the (r, z) profile convention with a +Z revolution axis.
* Tessellation is done by OCCT's incremental mesher; vertices are welded
  afterwards because OCCT emits per-face nodes along shared edges.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from .config import OCP_AVAILABLE


class KernelUnavailable(RuntimeError):
    pass


class KernelError(RuntimeError):
    pass


def require_kernel() -> None:
    if not OCP_AVAILABLE:
        raise KernelUnavailable(
            "OCCT (OCP) is not importable in this interpreter. Launch the app with "
            "bin/jewelforge (it injects the headless libGL stub) or run with "
            "JEWELFORGE_ALLOW_MESH_ONLY=1 to use the analytic mesh kernel only."
        )


# ---------------------------------------------------------------------------
# OCCT imports (lazy so the mesh-only path never touches OCP)
# ---------------------------------------------------------------------------
_OCCT_QUIET = False


def silence_occt() -> None:
    """Silence OCCT's console message printer (STEP writer prints progress)."""
    global _OCCT_QUIET
    if _OCCT_QUIET:
        return
    try:
        from OCP.Message import Message
        Message.DefaultMessenger_s().ChangePrinters().Clear()
        _OCCT_QUIET = True
    except Exception:
        pass


def _ocp():
    require_kernel()
    silence_occt()
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse, BRepAlgoAPI_Common
    from OCP.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon,
        BRepBuilderAPI_MakeSolid, BRepBuilderAPI_MakeVertex, BRepBuilderAPI_MakeWire,
        BRepBuilderAPI_Transform,
    )
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet
    from OCP.BRepGProp import BRepGProp
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.BRepOffsetAPI import BRepOffsetAPI_MakePipeShell
    from OCP.BRepPrimAPI import (
        BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCone, BRepPrimAPI_MakeCylinder,
        BRepPrimAPI_MakeRevol, BRepPrimAPI_MakeSphere, BRepPrimAPI_MakeTorus,
    )
    from OCP.BRep import BRep_Tool
    from OCP.GProp import GProp_GProps
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPControl import STEPControl_Reader, STEPControl_StepModelType, STEPControl_Writer
    from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_REVERSED, TopAbs_SHELL, TopAbs_SOLID
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopoDS import TopoDS
    from OCP.gp import gp_Ax1, gp_Ax2, gp_Circ, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec

    return locals()


# ---------------------------------------------------------------------------
# Data containers
# ---------------------------------------------------------------------------
@dataclass
class MeshData:
    vertices: np.ndarray          # (n, 3) float64, millimetres
    faces: np.ndarray             # (m, 3) int64
    face_groups: dict = field(default_factory=dict)   # group name -> face indices

    def summary(self) -> dict:
        return {"vertices": int(len(self.vertices)), "faces": int(len(self.faces)),
                "groups": {k: int(len(v)) for k, v in self.face_groups.items()}}


@dataclass
class BRepResult:
    ok: bool
    shape: object | None = None
    error: str | None = None
    warnings: list = field(default_factory=list)


# ---------------------------------------------------------------------------
# Shape wrapper
# ---------------------------------------------------------------------------
class Shape:
    """A thin, validated wrapper around a TopoDS_Shape."""

    def __init__(self, shape, label: str = "shape"):
        self.shape = shape
        self.label = label

    # -- measurement -------------------------------------------------------
    def volume(self) -> float:
        o = _ocp()
        props = o["GProp_GProps"]()
        o["BRepGProp"].VolumeProperties_s(self.shape, props)
        return float(props.Mass())

    def surface_area(self) -> float:
        o = _ocp()
        props = o["GProp_GProps"]()
        o["BRepGProp"].SurfaceProperties_s(self.shape, props)
        return float(props.Mass())

    def centre_of_mass(self) -> tuple[float, float, float]:
        o = _ocp()
        props = o["GProp_GProps"]()
        o["BRepGProp"].VolumeProperties_s(self.shape, props)
        c = props.CentreOfMass()
        return (float(c.X()), float(c.Y()), float(c.Z()))

    def inertia(self) -> np.ndarray:
        """Inertia tensor about the centre of mass, in g*mm^2 for density 1 g/mm^3."""
        o = _ocp()
        props = o["GProp_GProps"]()
        o["BRepGProp"].VolumeProperties_s(self.shape, props)
        m = props.MatrixOfInertia()
        return np.array([[m.Value(i, j) for j in (1, 2, 3)] for i in (1, 2, 3)], dtype=float)

    def is_valid(self) -> bool:
        o = _ocp()
        try:
            return bool(o["BRepCheck_Analyzer"](self.shape).IsValid())
        except Exception:
            return False

    def bbox(self) -> tuple[np.ndarray, np.ndarray]:
        v, _ = self.tessellate(0.2, 0.5)
        return v.min(axis=0), v.max(axis=0)

    def count(self, kind: str = "face") -> int:
        o = _ocp()
        enum = {"face": o["TopAbs_FACE"], "edge": o["TopAbs_EDGE"], "solid": o["TopAbs_SOLID"],
                "shell": o["TopAbs_SHELL"]}[kind]
        ex = o["TopExp_Explorer"](self.shape, enum)
        n = 0
        while ex.More():
            n += 1
            ex.Next()
        return n

    # -- tessellation ------------------------------------------------------
    def tessellate(self, linear_deflection: float = 0.05, angular_deflection: float = 0.35) -> tuple[np.ndarray, np.ndarray]:
        o = _ocp()
        try:
            o["BRepMesh_IncrementalMesh"](self.shape, linear_deflection, False, angular_deflection, True)
        except Exception as exc:  # pragma: no cover
            raise KernelError(f"tessellation failed: {exc}") from exc
        verts: list = []
        tris: list = []
        face_groups: dict[str, list[int]] = {}
        fex = o["TopExp_Explorer"](self.shape, o["TopAbs_FACE"])
        while fex.More():
            face = o["TopoDS"].Face(fex.Current())
            loc = o["TopLoc_Location"]()
            tri = o["BRep_Tool"].Triangulation_s(face, loc)
            if tri is not None and tri.NbNodes() > 0:
                trsf = loc.Transformation()
                offset = len(verts)
                for i in range(1, tri.NbNodes() + 1):
                    p = tri.Node(i).Transformed(trsf)
                    verts.append((p.X(), p.Y(), p.Z()))
                reversed_face = face.Orientation() == o["TopAbs_REVERSED"]
                for i in range(1, tri.NbTriangles() + 1):
                    a, b, c = tri.Triangle(i).Get()
                    if reversed_face:
                        a, c = c, a
                    tris.append((offset + a - 1, offset + b - 1, offset + c - 1))
            fex.Next()
        return np.asarray(verts, dtype=float), np.asarray(tris, dtype=np.int64)

    def to_mesh(self, linear_deflection: float = 0.05, angular_deflection: float = 0.35,
                weld_tol: float = 1e-6) -> MeshData:
        """Tessellate and weld coincident vertices produced per OCCT face."""
        v, f = self.tessellate(linear_deflection, angular_deflection)
        if len(v) == 0:
            return MeshData(v, f)
        key = np.round(v / weld_tol).astype(np.int64)
        _, first, inverse = np.unique(key, axis=0, return_index=True, return_inverse=True)
        remap = np.zeros(len(v), dtype=np.int64)
        remap[first] = np.arange(len(first))
        for old, new in enumerate(inverse.ravel()):
            remap[old] = new
        vv = v[first]
        ff = remap[f]
        # drop degenerate triangles created by welding
        keep = (ff[:, 0] != ff[:, 1]) & (ff[:, 1] != ff[:, 2]) & (ff[:, 0] != ff[:, 2])
        return MeshData(vv, ff[keep])

    # -- operations --------------------------------------------------------
    def translate(self, vec) -> "Shape":
        o = _ocp()
        tr = o["gp_Trsf"]()
        tr.SetTranslation(o["gp_Vec"](*[float(x) for x in vec]))
        return Shape(o["BRepBuilderAPI_Transform"](self.shape, tr, True).Shape(), self.label)

    def rotate(self, axis_point, axis_dir, angle_deg: float) -> "Shape":
        o = _ocp()
        tr = o["gp_Trsf"]()
        tr.SetRotation(o["gp_Ax1"](o["gp_Pnt"](*axis_point), o["gp_Dir"](*axis_dir)),
                       math.radians(angle_deg))
        return Shape(o["BRepBuilderAPI_Transform"](self.shape, tr, True).Shape(), self.label)

    def scale(self, factor: float) -> "Shape":
        o = _ocp()
        tr = o["gp_Trsf"]()
        tr.SetScale(o["gp_Pnt"](0, 0, 0), float(factor))
        return Shape(o["BRepBuilderAPI_Transform"](self.shape, tr, True).Shape(), self.label)

    def boolean(self, other: "Shape", op: str = "cut") -> "Shape":
        o = _ocp()
        cls = {"cut": o["BRepAlgoAPI_Cut"], "fuse": o["BRepAlgoAPI_Fuse"], "common": o["BRepAlgoAPI_Common"]}[op]
        algo = cls(self.shape, other.shape)
        algo.Build()
        if not algo.IsDone():
            raise KernelError(f"boolean {op} failed between {self.label} and {other.label}")
        return Shape(algo.Shape(), f"({self.label} {op} {other.label})")

    def fillet(self, radius: float, edge_filter=None) -> "Shape":
        o = _ocp()
        mk = o["BRepFilletAPI_MakeFillet"](self.shape)
        ex = o["TopExp_Explorer"](self.shape, o["TopAbs_EDGE"])
        n = 0
        while ex.More():
            edge = o["TopoDS"].Edge(ex.Current())
            if edge_filter is None or edge_filter(edge):
                try:
                    mk.Add(float(radius), edge)
                    n += 1
                except Exception:
                    pass
            ex.Next()
        if n == 0:
            return self
        mk.Build()
        if not mk.IsDone():
            raise KernelError(f"fillet radius={radius} failed for {self.label}")
        return Shape(mk.Shape(), f"fillet({self.label})")

    # -- export ------------------------------------------------------------
    def export_step(self, path) -> dict:
        o = _ocp()
        writer = o["STEPControl_Writer"]()
        writer.Transfer(self.shape, o["STEPControl_StepModelType"].STEPControl_AsIs)
        status = writer.Write(str(path))
        ok = status == o["IFSelect_RetDone"]
        return {"ok": bool(ok), "path": str(path), "status": int(status)}


def import_step(path) -> dict:
    """Read a STEP file back with the kernel and report what was found."""
    o = _ocp()
    reader = o["STEPControl_Reader"]()
    status = reader.ReadFile(str(path))
    report = {"ok": False, "roots": 0, "volume": None, "error": None}
    if status != o["IFSelect_RetDone"]:
        report["error"] = f"STEPControl_Reader.ReadFile status={int(status)}"
        return report
    reader.TransferRoots()
    roots = reader.NbShapes()
    report["roots"] = int(roots)
    if roots == 0:
        report["error"] = "no transferable roots"
        return report
    shape = Shape(reader.OneShape(), "imported")
    report.update(ok=True, volume=shape.volume(), area=shape.surface_area(),
                  valid=shape.is_valid(), faces=shape.count("face"))
    return report


# ---------------------------------------------------------------------------
# Builders
# ---------------------------------------------------------------------------
def make_polygon_wire(points2d, clockwise: bool = False):
    """Closed polygon wire in the XZ plane, points given as (r, z)."""
    o = _ocp()
    pts = list(points2d)
    if clockwise:
        pts = pts[::-1]
    poly = o["BRepBuilderAPI_MakePolygon"]()
    for r, z in pts:
        poly.Add(o["gp_Pnt"](float(r), 0.0, float(z)))
    poly.Close()
    if not poly.IsDone():
        raise KernelError("failed to build profile wire")
    return poly.Wire()


def revolve_profile(points2d, label: str = "revolved") -> Shape:
    """Revolve a closed (r, z) profile 360 deg around +Z - the ring convention."""
    o = _ocp()
    wire = make_polygon_wire(points2d)
    face = o["BRepBuilderAPI_MakeFace"](wire).Face()
    rev = o["BRepPrimAPI_MakeRevol"](face, o["gp_Ax1"](o["gp_Pnt"](0, 0, 0), o["gp_Dir"](0, 0, 1)),
                                    2 * math.pi, True)
    if not rev.IsDone():
        raise KernelError("revolve failed")
    out = Shape(rev.Shape(), label)
    # Guard: OCCT returns a "valid" zero-volume solid for degenerate profiles.
    if out.volume() <= 1e-9:
        raise KernelError(
            f"revolve of '{label}' produced a zero-volume solid - the profile "
            f"must enclose an area with r >= 0 and be revolved about +Z")
    return out


def pipe_shell_solid(profile2d, path_radius: float, label: str = "swept") -> Shape:
    """Sweep a closed (r, z) profile along a circle of radius path_radius in the XY plane."""
    o = _ocp()
    circ = o["gp_Circ"](o["gp_Ax2"](o["gp_Pnt"](0, 0, 0), o["gp_Dir"](0, 0, 1)), float(path_radius))
    spine = o["BRepBuilderAPI_MakeWire"](o["BRepBuilderAPI_MakeEdge"](circ).Edge()).Wire()
    prof = make_polygon_wire(profile2d)
    ps = o["BRepOffsetAPI_MakePipeShell"](spine)
    ps.Add(prof, False, True)
    ps.Build()
    if not ps.IsDone():
        raise KernelError("pipe shell sweep failed")
    ps.MakeSolid()
    return Shape(ps.Shape(), label)


def box(dx: float, dy: float, dz: float, centre=(0, 0, 0), label: str = "box") -> Shape:
    o = _ocp()
    s = o["BRepPrimAPI_MakeBox"](float(dx), float(dy), float(dz)).Shape()
    return Shape(s, label).translate(centre)


def cylinder(radius: float, height: float, centre=(0, 0, 0), label: str = "cylinder") -> Shape:
    o = _ocp()
    s = o["BRepPrimAPI_MakeCylinder"](float(radius), float(height)).Shape()
    return Shape(s, label).translate((centre[0], centre[1], centre[2] - height / 2.0))


def cone(r1: float, r2: float, height: float, centre=(0, 0, 0), label: str = "cone") -> Shape:
    o = _ocp()
    s = o["BRepPrimAPI_MakeCone"](float(r1), float(r2), float(height)).Shape()
    return Shape(s, label).translate((centre[0], centre[1], centre[2]))


def sphere(radius: float, centre=(0, 0, 0), label: str = "sphere") -> Shape:
    o = _ocp()
    return Shape(o["BRepPrimAPI_MakeSphere"](float(radius)).Shape(), label).translate(centre)


def torus(major_radius: float, minor_radius: float, centre=(0, 0, 0), label: str = "torus") -> Shape:
    o = _ocp()
    return Shape(o["BRepPrimAPI_MakeTorus"](float(major_radius), float(minor_radius)).Shape(),
                 label).translate(centre)


def fuse_all(shapes: list, label: str = "fused") -> Shape:
    if not shapes:
        raise KernelError("fuse_all with no shapes")
    out = shapes[0]
    for s in shapes[1:]:
        out = out.boolean(s, "fuse")
    out.label = label
    return out


def kernel_selftest() -> dict:
    """Verify analytic volumes against the kernel; used by tests and /api/health."""
    if not OCP_AVAILABLE:
        return {"available": False, "status": "unavailable"}
    result = {"available": True, "tests": []}
    # 1. revolve: washer profile, exact volume pi*(R^2-r^2)*h
    shape = revolve_profile([(17, -1), (19, -1), (19, 1), (17, 1)], "selftest-revolve")
    expected = math.pi * (19 ** 2 - 17 ** 2) * 2
    result["tests"].append({"name": "revolve_washer_volume", "measured": shape.volume(),
                            "expected": expected, "rel_error": abs(shape.volume() - expected) / expected,
                            "valid": shape.is_valid()})
    # 2. torus
    t = torus(18, 1)
    expected_t = 2 * math.pi ** 2 * 18 * 1
    result["tests"].append({"name": "torus_volume", "measured": t.volume(), "expected": expected_t,
                            "rel_error": abs(t.volume() - expected_t) / expected_t, "valid": t.is_valid()})
    # 3. boolean
    o = cylinder(5, 10, centre=(0, 0, 5))
    i = cylinder(2, 20, centre=(0, 0, 5))
    cut = o.boolean(i, "cut")
    expected_c = math.pi * (25 - 4) * 10
    result["tests"].append({"name": "cylinder_cut_volume", "measured": cut.volume(), "expected": expected_c,
                            "rel_error": abs(cut.volume() - expected_c) / expected_c, "valid": cut.is_valid()})
    # 4. tessellation quality vs analytic volume
    mesh = shape.to_mesh(0.02, 0.2)
    result["tests"].append({"name": "tessellation_volume_drift",
                            "vertices": len(mesh.vertices), "faces": len(mesh.faces),
                            "mesh_volume": _signed_volume(mesh), "brep_volume": shape.volume()})
    result["all_valid"] = all(t.get("valid", True) and t.get("rel_error", 0) < 1e-6 for t in result["tests"]
                              if "rel_error" in t)
    return result


def _signed_volume(mesh: MeshData) -> float:
    v, f = mesh.vertices, mesh.faces
    a, b, c = v[f[:, 0]], v[f[:, 1]], v[f[:, 2]]
    return float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6.0)


# ---------------------------------------------------------------------------
# Path sweeps and mesh -> B-rep bridging
# ---------------------------------------------------------------------------
def pipe_along_path(points, radius: float, label: str = "pipe") -> Shape:
    """Sweep a circular section of `radius` along a 3D polyline (prongs, wires)."""
    o = _ocp()
    pts = [o["gp_Pnt"](float(p[0]), float(p[1]), float(p[2])) for p in points]
    poly = o["BRepBuilderAPI_MakePolygon"]()
    for p in pts:
        poly.Add(p)
    if not poly.IsDone():
        raise KernelError("pipe path polygon failed")
    spine = poly.Wire()
    prof_pts = [(radius * math.cos(a), radius * math.sin(a))
                for a in np.linspace(0, 2 * math.pi, 16, endpoint=False)]
    prof = make_polygon_wire(prof_pts, )
    # profile must be perpendicular to the spine start; build it in the plane of
    # the first tangent instead of the XY plane.
    p0 = np.asarray(points[0], dtype=float)
    t0 = np.asarray(points[1], dtype=float) - p0
    t0 /= np.linalg.norm(t0)
    ref = np.array([0.0, 0.0, 1.0]) if abs(t0[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
    u = np.cross(t0, ref)
    u /= np.linalg.norm(u)
    v = np.cross(t0, u)
    prof = o["BRepBuilderAPI_MakePolygon"]()
    for a in np.linspace(0, 2 * math.pi, 16, endpoint=False):
        pt = p0 + radius * (math.cos(a) * u + math.sin(a) * v)
        prof.Add(o["gp_Pnt"](float(pt[0]), float(pt[1]), float(pt[2])))
    prof.Close()
    ps = o["BRepOffsetAPI_MakePipeShell"](spine)
    ps.Add(prof.Wire(), False, True)
    ps.Build()
    if not ps.IsDone():
        raise KernelError("pipe sweep along path failed")
    ps.MakeSolid()
    return Shape(ps.Shape(), label)


def mesh_to_brep(mesh, label: str = "mesh_solid", sewing_tol: float = 1e-4) -> Shape:
    """Convert a closed triangle mesh into a B-rep solid (for booleans / STEP).

    Each triangle becomes a planar face; faces are sewn into a shell and
    solidified. This is exact for planar-faceted bodies such as gemstones. It is
    O(n) in triangles and intended for small meshes (gems, claws), not for
    tessellated organic surfaces.
    """
    o = _ocp()
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Sewing
    verts = [o["BRepBuilderAPI_MakeVertex"](o["gp_Pnt"](float(x), float(y), float(z))).Vertex()
             for x, y, z in mesh.vertices]
    faces = []
    for tri in mesh.faces:
        poly = o["BRepBuilderAPI_MakePolygon"]()
        for idx in tri:
            poly.Add(o["gp_Pnt"](*[float(c) for c in mesh.vertices[idx]]))
        poly.Close()
        try:
            faces.append(o["BRepBuilderAPI_MakeFace"](poly.Wire()).Face())
        except Exception:
            continue
    if not faces:
        raise KernelError("mesh_to_brep: no faces built")
    compound = o["TopoDS"].Compound(o["BRep_Builder"]() if False else None) if False else None
    from OCP.BRep import BRep_Builder
    from OCP.TopoDS import TopoDS_Compound
    builder = BRep_Builder()
    comp = TopoDS_Compound()
    builder.MakeCompound(comp)
    for f in faces:
        builder.Add(comp, f)
    sewing = BRepBuilderAPI_Sewing(sewing_tol)
    sewing.Add(comp)
    sewing.Perform()
    sewn = sewing.SewedShape()
    solid = o["BRepBuilderAPI_MakeSolid"]()
    ex = o["TopExp_Explorer"](sewn, o["TopAbs_SHELL"])
    while ex.More():
        solid.Add(o["TopoDS"].Shell(ex.Current()))
        ex.Next()
    solid.Build()
    if not solid.IsDone():
        raise KernelError("mesh_to_brep: could not solidify sewn shell")
    return Shape(solid.Shape(), label)
