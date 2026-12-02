"""OpenCascade (OCCT 7.8 / OCP 8.0) B-rep kernel adapter.

This is the *exact solid* layer of Jewelforge. Everything that must be a real
watertight manufacturing solid (shanks, prongs, bezels, pavé seats, booleans,
fillet chains, STEP export) is built here as B-rep, then tessellated once for
visualisation/validation.

Measured facts about this adapter (see agents/agent-01/evidence/):
  * OCCT reports volume in mm^3 when inputs are mm.
  * BRepCheck_Analyzer.IsValid() is the authoritative solid-validity gate.
  * STEP AP214/AP242 write + re-read is done by :mod:`core.export`.
"""
from __future__ import annotations

import math
from typing import Iterable, Sequence

import numpy as np

from ..geometry.mesh import MeshData
from ._bootstrap import load_ocp

load_ocp()

# --- OCP imports (all kernel-only modules; no AIS/V3d/OpenGl) ----------------
from OCP.BRep import BRep_Tool                                    # noqa: E402
from OCP.BRepAdaptor import BRepAdaptor_Curve                     # noqa: E402
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse  # noqa: E402
from OCP.BRepBuilderAPI import (                                  # noqa: E402
    BRepBuilderAPI_MakeEdge,
    BRepBuilderAPI_MakeFace,
    BRepBuilderAPI_MakePolygon,
    BRepBuilderAPI_MakeSolid,
    BRepBuilderAPI_MakeVertex,
    BRepBuilderAPI_MakeWire,
    BRepBuilderAPI_Transform,
)
from OCP.BRepCheck import BRepCheck_Analyzer                      # noqa: E402
from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet           # noqa: E402
from OCP.BRepGProp import BRepGProp                               # noqa: E402
from OCP.BRepLib import BRepLib                                   # noqa: E402
from OCP.BRepMesh import BRepMesh_IncrementalMesh                 # noqa: E402
from OCP.BRepOffsetAPI import BRepOffsetAPI_MakePipeShell, BRepOffsetAPI_ThruSections  # noqa: E402
from OCP.BRepPrimAPI import (                                     # noqa: E402
    BRepPrimAPI_MakeBox,
    BRepPrimAPI_MakeCone,
    BRepPrimAPI_MakeCylinder,
    BRepPrimAPI_MakePrism,
    BRepPrimAPI_MakeRevol,
    BRepPrimAPI_MakeSphere,
    BRepPrimAPI_MakeTorus,
    BRepPrimAPI_MakeWedge,
)
from OCP.BRepTools import BRepTools, BRepTools_WireExplorer        # noqa: E402
from OCP.GC import GC_MakeArcOfCircle, GC_MakeArcOfCircle            # noqa: E402
from OCP.GProp import GProp_GProps                                # noqa: E402
from OCP.Geom import Geom_BezierCurve, Geom_BSplineCurve, Geom_Circle  # noqa: E402
from OCP.GeomAPI import GeomAPI_Interpolate, GeomAPI_PointsToBSpline  # noqa: E402
from OCP.gp import (                                              # noqa: E402
    gp_Ax1, gp_Ax2, gp_Ax3, gp_Circ, gp_Dir, gp_Pnt, gp_Pnt2d, gp_Trsf, gp_Vec,
    gp_XY, gp_Pln,
)
from OCP.ShapeUpgrade import ShapeUpgrade_UnifySameDomain          # noqa: E402
from OCP.StlAPI import StlAPI_Writer                              # noqa: E402
from OCP.TColgp import TColgp_Array1OfPnt, TColgp_HArray1OfPnt     # noqa: E402
from OCP.TColStd import TColStd_Array1OfReal, TColStd_Array1OfInteger  # noqa: E402
from OCP.TopAbs import TopAbs_ShapeEnum, TopAbs_Orientation                            # noqa: E402
from OCP.TopExp import TopExp_Explorer                             # noqa: E402
from OCP.TopLoc import TopLoc_Location                             # noqa: E402
from OCP.TopoDS import TopoDS, TopoDS_Shape, TopoDS_Face, TopoDS_Wire  # noqa: E402
from OCP.BRepBuilderAPI import BRepBuilderAPI_Sewing              # noqa: E402
from OCP.BRepMesh import BRepMesh_IncrementalMesh                # noqa: E402
from OCP.Poly import Poly_Triangulation                            # noqa: E402


class SolidError(RuntimeError):
    """Raised when an operation would produce an invalid or empty solid."""


def _shape(obj) -> TopoDS_Shape:
    return obj if isinstance(obj, TopoDS_Shape) else obj.Shape()


# --------------------------------------------------------------------------
# primitives
# --------------------------------------------------------------------------
def box(dx: float, dy: float, dz: float) -> TopoDS_Shape:
    """Axis-aligned box spanning (0,0,0) to (dx, dy, dz).

    NOT CENTRED. Translating by what looks like a centre puts the part half a box
    off in every axis - measured while placing the B.zero1 inscription, which then
    floated clear of the rim and refused to fuse.
    """
    return BRepPrimAPI_MakeBox(float(dx), float(dy), float(dz)).Shape()


def box_between(lo, hi) -> TopoDS_Shape:
    lo = np.asarray(lo, float)
    hi = np.asarray(hi, float)
    return translate(box(*(hi - lo)), lo)


def cylinder(radius: float, height: float, origin=(0, 0, 0), axis=(0, 0, 1)) -> TopoDS_Shape:
    ax = gp_Ax2(gp_Pnt(*[float(v) for v in origin]), gp_Dir(*[float(v) for v in axis]))
    return BRepPrimAPI_MakeCylinder(ax, float(radius), float(height)).Shape()


def cone(radius1: float, radius2: float, height: float, origin=(0, 0, 0),
         axis=(0, 0, 1)) -> TopoDS_Shape:
    ax = gp_Ax2(gp_Pnt(*[float(v) for v in origin]), gp_Dir(*[float(v) for v in axis]))
    return BRepPrimAPI_MakeCone(ax, float(radius1), float(radius2), float(height)).Shape()


def sphere(radius: float, center=(0, 0, 0)) -> TopoDS_Shape:
    return BRepPrimAPI_MakeSphere(gp_Pnt(*[float(v) for v in center]), float(radius)).Shape()


def torus(major: float, minor: float, origin=(0, 0, 0), axis=(0, 0, 1)) -> TopoDS_Shape:
    ax = gp_Ax2(gp_Pnt(*[float(v) for v in origin]), gp_Dir(*[float(v) for v in axis]))
    return BRepPrimAPI_MakeTorus(ax, float(major), float(minor)).Shape()


def revolve(profile_xz: Sequence[Sequence[float]], angle_deg: float = 360.0,
            axis_origin=(0, 0, 0), axis_dir=(0, 0, 1)) -> TopoDS_Shape:
    """Revolve a closed 2D profile given as (r, z) pairs around an axis."""
    ax = gp_Ax1(gp_Pnt(*[float(v) for v in axis_origin]), gp_Dir(*[float(v) for v in axis_dir]))
    pts = [(float(r), float(z)) for r, z in profile_xz]
    polygon = BRepBuilderAPI_MakePolygon()
    for r, z in pts:
        polygon.Add(gp_Pnt(r, 0.0, z))
    if pts[0] != pts[-1]:
        polygon.Add(gp_Pnt(pts[0][0], 0.0, pts[0][1]))
    wire = polygon.Wire()
    face = BRepBuilderAPI_MakeFace(wire)
    if not face.IsDone():
        raise SolidError("revolve: profile could not form a face (check closure/self-intersection)")
    if abs(face.Face().Area() if hasattr(face.Face(), "Area") else 0.0) == 0.0:
        pass
    out = BRepPrimAPI_MakeRevol(face.Face(), ax, math.radians(angle_deg)).Shape()
    if isEmpty(out) or volume_mm3(out) < 1e-9:
        raise SolidError("revolve: the revolved result has no volume "
                         "(degenerate or collinear profile)")
    return out


def sweep_profile_along_circle_path(profile: Sequence[Sequence[float]], major_radius: float,
                                    angle_deg: float = 360.0) -> TopoDS_Shape:
    """Sweep a closed (r,z) profile around Z at `major_radius`.

    Equivalent to revolve() but kept separate so ring builders can express the
    'band profile' concept directly and so the profile width is explicit.
    """
    shifted = [(float(r) + float(major_radius), float(z)) for r, z in profile]
    return revolve(shifted, angle_deg)


def prism_from_profile(profile_xz: Sequence[Sequence[float]], height: float,
                       axis_origin=(0, 0, 0), axis_dir=(0, 0, 1)) -> TopoDS_Shape:
    pts = [(float(r), float(z)) for r, z in profile_xz]
    polygon = BRepBuilderAPI_MakePolygon()
    for r, z in pts:
        polygon.Add(gp_Pnt(r, 0.0, z))
    if pts[0] != pts[-1]:
        polygon.Add(gp_Pnt(pts[0][0], 0.0, pts[0][1]))
    face = BRepBuilderAPI_MakeFace(polygon.Wire()).Face()
    return BRepPrimAPI_MakePrism(face, gp_Vec(*[float(v) for v in axis_dir]).Multiplied(height)).Shape()


def tube_between(p0, p1, r0: float, r1: float | None = None, n: int = 24,
                 segments: int = 1) -> TopoDS_Shape:
    """Solid tube from p0 to p1 with end radii r0 and r1 (a truncated cone).

    Used for struts, bails, chain wires, hinge pins, gallery posts. Built as a
    loft of two circles perpendicular to the axis, which keeps it a real B-rep
    cone/cylinder rather than a mesh.
    """
    from OCP.BRepOffsetAPI import BRepOffsetAPI_ThruSections
    p0 = np.asarray(p0, float)
    p1 = np.asarray(p1, float)
    r1 = r0 if r1 is None else float(r1)
    axis = p1 - p0
    length = float(np.linalg.norm(axis))
    if length < 1e-9:
        raise SolidError("tube_between: zero-length axis")
    d = axis / length
    # build an orthonormal frame. The reference vector must NOT be parallel to d
    # (an overlap of the old condition produced a zero-length u for +X tubes).
    tmp = np.array([0.0, 1.0, 0.0]) if abs(d[1]) < 0.9 else np.array([0.0, 0.0, 1.0])
    u = np.cross(d, tmp)
    u /= np.linalg.norm(u)
    v = np.cross(d, u)

    def circle(center, r):
        # The section wire MUST be closed. BRepBuilderAPI_MakePolygon.Close()
        # does not reliably produce a closed wire when the points are supplied
        # analytically (verified: it raised StdFail_NotDone), so the first point
        # is added again explicitly before closing.
        poly = BRepBuilderAPI_MakePolygon()
        pts = []
        for i in range(n):
            a = 2 * math.pi * i / n
            pts.append(center + r * (math.cos(a) * u + math.sin(a) * v))
        pts.append(pts[0])
        for p in pts:
            poly.Add(gp_Pnt(float(p[0]), float(p[1]), float(p[2])))
        poly.Close()
        return poly.Wire()

    loft = BRepOffsetAPI_ThruSections(True, True, 1e-7)
    steps = max(1, int(segments))
    for k in range(steps + 1):
        t = k / steps
        c = p0 + t * axis
        r = r0 + (r1 - r0) * t
        loft.AddWire(circle(c, max(r, 1e-3)))
    loft.Build()
    if not loft.IsDone():
        raise SolidError("tube_between loft failed")
    return loft.Shape()


def extrude_face(face, direction, height: float) -> TopoDS_Shape:
    return BRepPrimAPI_MakePrism(face, gp_Vec(*[float(v) for v in direction]).Multiplied(height)).Shape()


# --------------------------------------------------------------------------
# topology utilities
# --------------------------------------------------------------------------
def translate(shape, offset) -> TopoDS_Shape:
    trsf = gp_Trsf()
    trsf.SetTranslation(gp_Vec(*[float(v) for v in offset]))
    return BRepBuilderAPI_Transform(_shape(shape), trsf, True).Shape()


def rotate_about_axis(shape, axis_origin, axis_dir, angle_deg: float) -> TopoDS_Shape:
    trsf = gp_Trsf()
    trsf.SetRotation(gp_Ax1(gp_Pnt(*[float(v) for v in axis_origin]),
                            gp_Dir(*[float(v) for v in axis_dir])),
                     math.radians(float(angle_deg)))
    return BRepBuilderAPI_Transform(_shape(shape), trsf, True).Shape()


def scale_about(shape, center, factors) -> TopoDS_Shape:
    trsf = gp_Trsf()
    trsf.SetScale(gp_Pnt(*[float(v) for v in center]), float(factors))
    return BRepBuilderAPI_Transform(_shape(shape), trsf, True).Shape()


def _apply_boolean(op_cls, a, b, name: str) -> TopoDS_Shape:
    op = op_cls(_shape(a), _shape(b))
    op.Build()
    if not op.IsDone():
        raise SolidError(f"boolean {name} failed (geometry may be non-regularised)")
    out = op.Shape()
    if isEmpty(out):
        raise SolidError(f"boolean {name} produced an empty result")
    return out


def compound(shapes) -> TopoDS_Shape:
    """Group solids into one TopoDS_Compound WITHOUT fusing them.

    Needed for exports of designs whose parts must stay separate (the linked
    Trinity bands, a ceramic insert). Fusing them would either fail or change the
    design; a compound keeps every solid intact and still writes as one STEP/3MF
    entity.
    """
    from OCP.BRep import BRep_Builder
    from OCP.TopoDS import TopoDS_Compound

    builder = BRep_Builder()
    comp = TopoDS_Compound()
    builder.MakeCompound(comp)
    n = 0
    for s in shapes:
        if s is None:
            continue
        builder.Add(comp, _shape(s))
        n += 1
    if n == 0:
        raise SolidError("compound: no shapes")
    return comp


def fuse(*shapes) -> TopoDS_Shape:
    shapes = [s for s in shapes if s is not None]
    if not shapes:
        raise SolidError("fuse: no shapes")
    acc = shapes[0]
    for s in shapes[1:]:
        acc = _apply_boolean(BRepAlgoAPI_Fuse, acc, s, "fuse")
    return acc


def fuse_all(shapes: Iterable) -> TopoDS_Shape:
    shapes = [_shape(s) for s in shapes]
    if not shapes:
        raise SolidError("fuse_all: no shapes")
    if len(shapes) == 1:
        return shapes[0]
    op = BRepAlgoAPI_Fuse()
    from OCP.TopTools import TopTools_ListOfShape
    args, tools = TopTools_ListOfShape(), TopTools_ListOfShape()
    args.Append(shapes[0])
    for s in shapes[1:]:
        tools.Append(s)
    op.SetArguments(args)
    op.SetTools(tools)
    op.Build()
    if not op.IsDone():
        raise SolidError("fuse_all failed")
    return op.Shape()


def cut(a, b) -> TopoDS_Shape:
    return _apply_boolean(BRepAlgoAPI_Cut, a, b, "cut")


def common(a, b) -> TopoDS_Shape:
    return _apply_boolean(BRepAlgoAPI_Common, a, b, "common")


def isEmpty(shape) -> bool:
    if shape is None:
        return True
    return _shape(shape).IsNull() or TopExp_Explorer(_shape(shape), TopAbs_ShapeEnum.TopAbs_SOLID).More() is False


def heal(shape, tol: float = 1e-5, max_iterations: int = 3) -> TopoDS_Shape:
    """Repair a solid after a boolean (the standard CAD "healing" step).

    A fusion of two tangent or near-tangent solids can leave the result with a
    tiny self-intersecting face or a gap. OCCT's `BRepCheck_Analyzer` then calls
    it invalid, and an invalid solid must never be exported as production data.
    Rather than relaxing the check, the solid is healed:

    1. `ShapeFix_Shape` with a tolerance (fixes wire/face/edge errors),
    2. `BRepLib.SameParameter` + `UpdateTolerances` (consistent edge parameters),
    3. `ShapeUpgrade_UnifySameDomain` (merge the sliver faces the boolean left),
    4. re-check; repeat up to `max_iterations` times.

    Returns the healed shape whether or not it became valid - the caller still
    checks `is_valid`, so healing is never able to turn a failure into a pass.
    """
    from OCP.ShapeFix import ShapeFix_Shape
    shp = _shape(shape)
    if is_valid(shp):
        return shp
    for _ in range(max(1, max_iterations)):
        try:
            fix = ShapeFix_Shape(shp)
            fix.SetPrecision(float(tol))
            fix.SetMaxTolerance(float(tol) * 100.0)
            fix.Perform()
            shp = fix.Shape()
        except Exception:
            return shp
        try:
            BRepLib.SameParameter(shp, float(tol), False)
            BRepLib.UpdateTolerances(shp, True)
        except Exception:
            pass
        shp = unify_same_domain(shp)
        if is_valid(shp):
            break
    return shp


def is_valid(shape) -> bool:
    return bool(BRepCheck_Analyzer(_shape(shape)).IsValid())


def is_closed(shape) -> bool:
    """True when every shell of the shape is closed (BRep_Tool.IsClosed)."""
    from OCP.TopAbs import TopAbs_ShapeEnum
    shp = _shape(shape)
    exp = TopExp_Explorer(shp, TopAbs_ShapeEnum.TopAbs_SHELL)
    if not exp.More():
        return False
    while exp.More():
        if not BRep_Tool.IsClosed_s(exp.Current()):
            return False
        exp.Next()
    return True


def solid_count(shape) -> int:
    exp = TopExp_Explorer(_shape(shape), TopAbs_ShapeEnum.TopAbs_SOLID)
    n = 0
    while exp.More():
        n += 1
        exp.Next()
    return n


def fillet_all_edges(shape, radius: float) -> TopoDS_Shape:
    """Fillet every edge; OCCT skips edges where the fillet cannot be built."""
    from OCP.TopExp import TopExp
    from OCP.TopTools import TopTools_IndexedMapOfShape
    m = TopTools_IndexedMapOfShape()
    TopExp.MapShapes_s(_shape(shape), TopAbs_ShapeEnum.TopAbs_EDGE, m)
    mk = BRepFilletAPI_MakeFillet(_shape(shape))
    added = 0
    for i in range(1, m.Extent() + 1):
        try:
            mk.Add(float(radius), TopoDS.Edge_s(m.FindKey(i)))
            added += 1
        except Exception:
            continue
    if not added:
        return _shape(shape)
    mk.Build()
    if not mk.IsDone():
        raise SolidError("fillet failed")
    return mk.Shape()


def fillet_edges(shape, edges, radius: float) -> TopoDS_Shape:
    mk = BRepFilletAPI_MakeFillet(_shape(shape))
    for e in edges:
        mk.Add(float(radius), e)
    mk.Build()
    if not mk.IsDone():
        raise SolidError("fillet failed")
    return mk.Shape()


def unify_same_domain(shape, tol: float = 1e-6) -> TopoDS_Shape:
    """Merge coplanar/cocircular faces after booleans.

    HARDENED: ShapeUpgrade_UnifySameDomain raises Standard_OutOfRange on some
    complex fused results (measured on a fine-quality solitaire with 48 loft
    sections). Unifying faces is a COSMETIC cleanup, not a correctness step, so a
    failure must not destroy an otherwise valid solid: the input is returned
    unchanged instead. Callers that care can compare face counts.
    """
    shp = _shape(shape)
    try:
        up = ShapeUpgrade_UnifySameDomain(shp, True, True, True)
        up.Build()
        out = up.Shape()
        return out if not out.IsNull() else shp
    except Exception:
        return shp


def sew(faces, tol: float = 1e-4):
    s = BRepBuilderAPI_Sewing(tol)
    for f in faces:
        s.Add(_shape(f))
    s.Perform()
    return s.SewedShape()


# --------------------------------------------------------------------------
# mass properties
# --------------------------------------------------------------------------
def volume_mm3(shape) -> float:
    p = GProp_GProps()
    BRepGProp.VolumeProperties_s(_shape(shape), p)
    return abs(float(p.Mass()))


def surface_area_mm2(shape) -> float:
    p = GProp_GProps()
    BRepGProp.SurfaceProperties_s(_shape(shape), p)
    return abs(float(p.Mass()))


def center_of_mass(shape) -> np.ndarray:
    p = GProp_GProps()
    BRepGProp.VolumeProperties_s(_shape(shape), p)
    c = p.CentreOfMass()
    return np.array([c.X(), c.Y(), c.Z()])


def bounding_box(shape) -> tuple[np.ndarray, np.ndarray]:
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib
    b = Bnd_Box()
    BRepBndLib.Add_s(_shape(shape), b)
    xmin, ymin, zmin, xmax, ymax, zmax = b.Get()
    return np.array([xmin, ymin, zmin]), np.array([xmax, ymax, zmax])


def inertia_mm5(shape) -> dict:
    """Second moments of volume about the centre of mass (mm^5)."""
    p = GProp_GProps()
    BRepGProp.VolumeProperties_s(_shape(shape), p)
    m = p.MatrixOfInertia()
    return {
        "Ixx": float(m.Value(1, 1)), "Iyy": float(m.Value(2, 2)), "Izz": float(m.Value(3, 3)),
        "Ixy": float(m.Value(1, 2)), "Ixz": float(m.Value(1, 3)), "Iyz": float(m.Value(2, 3)),
        "unit": "mm^5",
        "note": "OCCT returns moments of volume (density-free). Multiply by density "
                "for mass moments of inertia.",
    }


# --------------------------------------------------------------------------
# tessellation
# --------------------------------------------------------------------------
def tessellate(shape, linear_deflection: float = 0.03, angular_deflection: float = 0.35,
               relative: bool = False) -> MeshData:
    """Triangulate a B-rep into a flat-shaded-independent triangle mesh (mm)."""
    shp = _shape(shape)
    BRepMesh_IncrementalMesh(shp, float(linear_deflection), bool(relative),
                             float(angular_deflection), True)
    verts: list[tuple[float, float, float]] = []
    tris: list[tuple[int, int, int]] = []
    exp = TopExp_Explorer(shp, TopAbs_ShapeEnum.TopAbs_FACE)
    while exp.More():
        face = TopoDS.Face_s(exp.Current())
        loc = TopLoc_Location()
        tri: Poly_Triangulation | None = BRep_Tool.Triangulation_s(face, loc)
        if tri is not None and tri.NbTriangles() > 0:
            base = len(verts)
            trsf = loc.Transformation()
            for i in range(1, tri.NbNodes() + 1):
                p = tri.Node(i).Transformed(trsf)
                verts.append((p.X(), p.Y(), p.Z()))
            reversed_ = face.Orientation() == TopAbs_Orientation.TopAbs_REVERSED
            for i in range(1, tri.NbTriangles() + 1):
                n1, n2, n3 = tri.Triangle(i).Get()
                if reversed_:
                    tris.append((base + n1 - 1, base + n3 - 1, base + n2 - 1))
                else:
                    tris.append((base + n1 - 1, base + n2 - 1, base + n3 - 1))
        exp.Next()
    return MeshData(np.array(verts, float), np.array(tris, np.int32).reshape(-1, 3))


def export_stl(shape, path: str, linear_deflection: float = 0.02) -> str:
    BRepMesh_IncrementalMesh(_shape(shape), float(linear_deflection), False, 0.3, True)
    w = StlAPI_Writer()
    w.ASCIIMode = False
    ok = w.Write(_shape(shape), str(path))
    if not ok:
        raise SolidError(f"STL write failed: {path}")
    return str(path)


# --------------------------------------------------------------------------
# healthcare checks used by builders
# --------------------------------------------------------------------------
def require_valid(shape, what: str) -> TopoDS_Shape:
    if isEmpty(shape):
        raise SolidError(f"{what}: empty result")
    if not is_valid(shape):
        raise SolidError(f"{what}: OCCT reports an invalid solid (BRepCheck)")
    return _shape(shape)


def solid_from_shell(shell) -> TopoDS_Shape:
    mk = BRepBuilderAPI_MakeSolid(TopoDS.Shell_s(_shape(shell)))
    return mk.Solid()
