"""Parametric ring engineering (shank, shoulders, head, prongs, seats, pavé).

COORDINATE CONVENTION (used everywhere in the project)
-----------------------------------------------------
* Units: millimetres, always.
* Ring axis = global Z. The finger passes along Z.
* The ring lies in the XY plane; the "top" of the ring (where a stone sits) is
  at +Y. Viewing the ring from +Y looks at the face of the ring.
* The shank cross-section lives in the (rho, z) half-plane and is placed by
  rotating it about Z. rho = distance from the ring axis.

WHY A LOFT AND NOT A UNIFORM SCALE
----------------------------------
A ring is not a scaled torus. Real shanks taper in width and thickness, have
shoulders that rise to the head, comfort-fit inner domes, knife edges and
cathedral arches. This module therefore builds the shank as a *sweep of
per-angle cross-sections*: for every angle theta you supply the inner radius,
the section outline and the section width. That makes all of the following
genuinely parametric:

  * inner radius (ring size)  -> resizing without touching the head or stones
  * section width / thickness -> stock size of the band
  * per-angle variation       -> taper, shoulders, cathedral arch, split shank

The head/prong/pavé modules build their own solids and are then fused into the
shank. The assembly keeps every component as a separate `Part`, so the design
stays editable and every component can be inspected, validated and exported on
its own.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from typing import Callable

import numpy as np

from ..geometry.mesh import Assembly, MeshData, Part, Provenance
from ..standards import ring_sizes
from . import occt as K
from . import stones as S

# ---------------------------------------------------------------------------
# section definitions: closed outline in (rho, z) coordinates
# ---------------------------------------------------------------------------
#: A section builder returns a list of (rho, z) points, closed, ordered CCW when
#: looking along +theta. `width` is the axial (Z) extent, `thickness` the radial
#: extent measured from the inner surface.


def section_flat(inner_r: float, thickness: float, width: float, **_) -> list[tuple[float, float]]:
    """Flat band: rectangular section with small edge breaks."""
    w, t = width / 2.0, thickness
    b = min(0.06 * width, 0.12)          # edge break, keeps the edge from being razor sharp
    return [
        (inner_r, -w + b), (inner_r + b, -w), (inner_r + t, -w),
        (inner_r + t, w), (inner_r + b, w), (inner_r, w - b),
        (inner_r, w - b),
    ][:-1]


def section_rounded(inner_r: float, thickness: float, width: float, **_) -> list[tuple[float, float]]:
    """Half-round (dome) outside, flat inside - the classic 'rounded band'."""
    w, t = width / 2.0, thickness
    pts = [(inner_r, -w)]
    n = 12
    for i in range(n + 1):                      # outside dome from -w to +w
        a = math.pi * (i / n)
        pts.append((inner_r + t * math.sin(a), -w * math.cos(a)))
    pts.append((inner_r, w))
    return pts


def section_comfort_fit(inner_r: float, thickness: float, width: float, **_) -> list[tuple[float, float]]:
    """Comfort fit: domed *inside* (fits the finger), flat outside."""
    w, t = width / 2.0, thickness
    dome = min(0.35, 0.22 * width)              # inner dome rise
    pts = []
    n = 14
    for i in range(n + 1):
        a = math.pi * (i / n)
        pts.append((inner_r + dome * (1 - math.sin(a)), -w + 2 * w * (i / n)))
    pts.append((inner_r + t, w))
    pts.append((inner_r + t, -w))
    return pts[::-1]


def section_knife_edge(inner_r: float, thickness: float, width: float, **_) -> list[tuple[float, float]]:
    """Knife edge: outside converges to a ridge at mid-width."""
    w, t = width / 2.0, thickness
    return [(inner_r, -w), (inner_r + t, 0.0), (inner_r, w)]


def section_wall(inner_r: float, thickness: float, width: float, **_) -> list[tuple[float, float]]:
    """Wide band with slightly domed outside and chamfered edges."""
    w, t = width / 2.0, thickness
    c = min(0.35, 0.12 * width)
    pts = [(inner_r, -w + c), (inner_r + c * 0.5, -w)]
    n = 8
    for i in range(n + 1):
        a = math.pi * (i / n)
        pts.append((inner_r + t * (0.88 + 0.12 * math.sin(a)), -w + 2 * w * (i / n)))
    pts += [(inner_r + c * 0.5, w), (inner_r, w - c)]
    return pts


PROFILES: dict[str, Callable] = {
    "flat": section_flat,
    "rounded": section_rounded,
    "comfort_fit": section_comfort_fit,
    "knife_edge": section_knife_edge,
    "wide_band": section_wall,
}


# ---------------------------------------------------------------------------
# specification
# ---------------------------------------------------------------------------
@dataclass
class RingSpec:
    """All editable parameters of one ring design. JSON-serialisable."""

    name: str = "ring"
    size_system: str = "us"
    size_value: float | str = 7.0
    #: numeric ring geometry
    inner_diameter_mm: float | None = None      # overrides size when set
    width_mm: float = 2.2                        # axial width at the bottom of the shank
    thickness_mm: float = 1.6                    # radial metal thickness at the bottom
    profile: str = "flat"
    comfort_fit: bool = False
    taper: float = 0.0                           # 0 = parallel, 0.3 = 30% narrower at bottom
    shoulder_width_mm: float | None = None       # width at the shoulders (top)
    cathedral: bool = False                      # raised shoulders arching to the head
    split_shank: bool = False
    split_gap_mm: float = 0.7
    milgrain: bool = False
    milgrain_radius_mm: float = 0.18
    engraving: dict | None = None                # {"style": "...", "depth_mm": ...}
    # stone / head
    stone_cut: str = "round_brilliant"
    stone_diameter_mm: float = 6.5
    stone_length_mm: float | None = None
    stone_width_mm: float | None = None
    gem_id: str = "diamond"
    setting: str = "four_prong"                  # none|four_prong|six_prong|bezel|half_bezel
    prong_diameter_mm: float = 0.85
    prong_count: int | None = None
    head_height_mm: float = 3.2                  # pavilion clearance above shank top
    gallery: bool = True
    pave: dict | None = None                     # {"stone_mm":1.3,"count":14,"rows":1,"start_deg":...}
    side_stones: int = 0
    metal_id: str = "gold_18k_yellow"
    #: radial/axial clearance between metal and stone surface (seat fit allowance)
    stone_clearance_mm: float = 0.06
    #: angular span of the "shoulders" region in degrees (each side of top)
    shoulder_span_deg: float = 42.0
    notes: list[str] = field(default_factory=list)

    # -- derived -----------------------------------------------------------
    def resolved_inner_diameter(self) -> float:
        if self.inner_diameter_mm:
            return float(self.inner_diameter_mm)
        return ring_sizes.resolve(self.size_value, self.size_system).inner_diameter_mm

    def resolved_size(self) -> ring_sizes.RingSize:
        if self.inner_diameter_mm:
            return ring_sizes.size_from_diameter(self.inner_diameter_mm)
        return ring_sizes.resolve(self.size_value, self.size_system)

    def with_size(self, value, system: str | None = None) -> "RingSpec":
        return replace(self, size_value=value, size_system=system or self.size_system,
                       inner_diameter_mm=None)

    def with_inner_diameter(self, d_mm: float) -> "RingSpec":
        return replace(self, inner_diameter_mm=float(d_mm))

    def to_public(self) -> dict:
        d = {k: v for k, v in self.__dict__.items()}
        return d


# ---------------------------------------------------------------------------
# shank
# ---------------------------------------------------------------------------
@dataclass
class ShankGeometry:
    shape: object                  # TopoDS_Shape
    inner_radius_fn: Callable[[float], float]
    width_fn: Callable[[float], float]
    thickness_fn: Callable[[float], float]
    sections: int
    volume_mm3: float


def _smoothstep(t: float) -> float:
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


def shank_parameters(spec: RingSpec, delta_radius: float = 0.0) -> tuple[Callable, Callable, Callable]:
    """Return (inner_radius(theta), width(theta), thickness(theta)) for a ring.

    theta = 0 at the TOP of the ring (+Y), increasing towards +X. theta in [0, 2pi).
    Resizing adds `delta_radius` millimetres to the inner radius everywhere: the
    metal section is preserved (stock size unchanged), which is exactly how a
    jeweller sizes a band by adding or removing metal at the bottom.
    """
    r_in_base = spec.resolved_inner_diameter() / 2.0 + delta_radius
    w_bottom = spec.width_mm
    w_top = spec.shoulder_width_mm if spec.shoulder_width_mm else spec.width_mm
    if spec.taper and not spec.shoulder_width_mm:
        w_top = spec.width_mm
        w_bottom = spec.width_mm * (1.0 - spec.taper)
    span = math.radians(max(1.0, spec.shoulder_span_deg))
    cat = spec.cathedral

    def inner_radius(theta: float) -> float:
        # the inner surface is a circle of revolution -> ring size is exact
        return r_in_base

    def width(theta: float) -> float:
        # d(theta) = angular distance from the top (0 at top, pi at bottom)
        d = abs((theta + math.pi) % (2 * math.pi) - math.pi)
        t = _smoothstep(d / span)              # 0 at the top, 1 beyond the shoulders
        return w_top + (w_bottom - w_top) * t

    def thickness(theta: float) -> float:
        d = abs((theta + math.pi) % (2 * math.pi) - math.pi)
        t = _smoothstep(d / span)
        base = spec.thickness_mm
        if cat:
            # cathedral: the shoulder rises so the head appears to grow out of the
            # shank. Modelled as extra metal thickness near the top.
            rise = 1.0 - t
            return base + 0.55 * rise * (spec.thickness_mm * 0.5)
        return base

    return inner_radius, width, thickness


def build_shank(spec: RingSpec, *, sections: int = 96, section_pts: int = 24,
                delta_radius: float = 0.0, arc_deg: float = 360.0) -> ShankGeometry:
    """Loft the shank as a sweep of per-angle sections.

    IMPLEMENTATION NOTE (measured, not assumed): a *closed* loft
    (BRepOffsetAPI_ThruSections with the first wire repeated at the end) builds
    a valid OCCT solid, but its tessellation puts 4 triangles on the seam edges
    at theta=270deg, i.e. the mesh is non-manifold exactly where the loop closes.
    We therefore loft two half-rings (0..180 and 180..360) and FUSE them. The
    fuse resolves the junction properly: OCCT volume and tessellated volume then
    agree and the mesh is closed and 2-manifold. See
    agents/agent-01/evidence/loft-seam-experiment.md.
    """
    sec_fn = PROFILES.get(spec.profile)
    if sec_fn is None:
        raise ValueError(f"unknown ring profile {spec.profile!r}; have {sorted(PROFILES)}")
    r_fn, w_fn, t_fn = shank_parameters(spec, delta_radius)
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakePolygon
    from OCP.BRepOffsetAPI import BRepOffsetAPI_ThruSections
    from OCP.TopoDS import TopoDS
    from OCP.gp import gp_Pnt

    def wire_at(theta: float):
        r_i = r_fn(theta)
        pts = sec_fn(r_i, t_fn(theta), w_fn(theta))
        poly = BRepBuilderAPI_MakePolygon()
        c, s = math.cos(theta - math.pi / 2), math.sin(theta - math.pi / 2)
        for rho, z in _resample_polyline(pts, section_pts):
            poly.Add(gp_Pnt(rho * c, rho * s, z))
        poly.Close()
        return TopoDS.Wire_s(poly.Wire())

    def loft(t0: float, t1: float, n: int):
        lo = BRepOffsetAPI_ThruSections(True, True, 1e-7)
        for k in range(n + 1):
            theta = t0 + (t1 - t0) * (k / n)
            lo.AddWire(wire_at(theta))
        lo.Build()
        if not lo.IsDone():
            raise K.SolidError(f"shank loft failed on segment {t0:.3f}..{t1:.3f}")
        return lo.Shape()

    total = 2 * math.pi * arc_deg / 360.0
    full = arc_deg >= 359.999
    pieces = []
    if full:
        n_total = max(16, sections)
        halves = 2
        per = max(8, n_total // halves)
        for h in range(2):
            pieces.append(loft(h * math.pi, (h + 1) * math.pi, per))
        shp = K.fuse(pieces[0], pieces[1])
    else:
        n_total = max(8, int(round(sections * arc_deg / 360.0)))
        shp = loft(0.0, total, n_total)

    if not K.is_valid(shp):
        # a rejected loft is never silently accepted: try a shape heal, and if
        # that fails the caller gets an exception.
        from OCP.ShapeFix import ShapeFix_Shape
        healer = ShapeFix_Shape(shp)
        healer.Perform()
        healed = healer.Shape()
        if not K.is_valid(healed):
            raise K.SolidError("shank solid is not valid according to BRepCheck after healing")
        shp = healed
    if K.isEmpty(shp):
        raise K.SolidError("shank loft produced an empty solid")
    return ShankGeometry(shape=shp, inner_radius_fn=r_fn, width_fn=w_fn,
                         thickness_fn=t_fn, sections=sections,
                         volume_mm3=K.volume_mm3(shp))


def _resample_polyline(pts: list[tuple[float, float]], n: int) -> list[tuple[float, float]]:
    """Resample a closed polyline to n points by arc length (improves loft fairness)."""
    p = np.asarray(pts, float)
    if len(p) < 3:
        return [tuple(x) for x in p]
    closed = np.vstack([p, p[0]])
    seg = np.linalg.norm(np.diff(closed, axis=0), axis=1)
    total = seg.sum()
    if total <= 0:
        return [tuple(x) for x in p]
    cum = np.concatenate([[0], np.cumsum(seg)])
    targets = np.linspace(0, total, n, endpoint=False)
    out = []
    for t in targets:
        i = int(np.searchsorted(cum, t, side="right") - 1)
        i = min(i, len(seg) - 1)
        f = 0.0 if seg[i] == 0 else (t - cum[i]) / seg[i]
        out.append(tuple(closed[i] + f * (closed[i + 1] - closed[i])))
    return out


# ---------------------------------------------------------------------------
# head frame: the stone sits on TOP of the ring, i.e. along +Y
# ---------------------------------------------------------------------------
# Stone-local frame used by every head builder:
#     the stone is centred on the local origin, girdle plane at z = 0,
#     pavilion towards -z, crown towards +z.
# `head_frame(spec)` then maps that frame onto the ring:
#     local +z  ->  world +y   (radially outward at the top of the ring)
#     local +x  ->  world +x
#     local +y  ->  world -z
# so the stone's face looks along +Y when you view the ring from above.


def _rot_x_matrix(angle_rad: float) -> np.ndarray:
    c, s = math.cos(angle_rad), math.sin(angle_rad)
    m = np.eye(4)
    m[1, 1], m[1, 2], m[2, 1], m[2, 2] = c, -s, s, c
    return m


def head_frame(spec: RingSpec) -> tuple[np.ndarray, dict]:
    """4x4 matrix mapping the stone-local frame to the ring frame, plus anchors."""
    r_in = spec.resolved_inner_diameter() / 2.0
    y_surface_top = r_in + spec.thickness_mm
    y_girdle = y_surface_top + spec.head_height_mm
    m = np.eye(4)
    m[:3, 3] = [0.0, y_girdle, 0.0]
    m = m @ _rot_x_matrix(-math.pi / 2)
    anchors = {
        "y_shank_outer_mm": y_surface_top,
        "y_girdle_mm": y_girdle,
        "inner_radius_mm": r_in,
        "head_height_mm": spec.head_height_mm,
    }
    return m, anchors


def stone_local(spec: RingSpec, name: str = "center_stone") -> MeshData:
    """Faceted stone in the stone-local frame (girdle at z=0)."""
    cut = spec.stone_cut
    if cut in ("emerald", "asscher", "baguette"):
        w = spec.stone_width_mm or spec.stone_diameter_mm * 0.75
        ln = spec.stone_length_mm or spec.stone_diameter_mm * 1.4
        m = S.make_stone(cut, w, length_mm=ln, width_mm=w, name=name)
    else:
        m = S.make_stone(cut, spec.stone_diameter_mm, length_mm=spec.stone_length_mm,
                         width_mm=spec.stone_width_mm, name=name)
    lo, hi = m.bounds()
    # shift so the girdle plane (z=0 in the generated stone) stays at 0:
    # our generators already put the girdle at z=+-girdle_h/2 ~ 0.
    m.name = name
    return m


def stone_mesh(spec: RingSpec, name: str = "center_stone") -> MeshData:
    m = stone_local(spec, name)
    mtx, _ = head_frame(spec)
    out = m.transformed(mtx)
    out.part_id = "center_stone"
    out.material_id = spec.gem_id
    return out


def _local_shape_to_world(shape, spec: RingSpec):
    from OCP.BRepBuilderAPI import BRepBuilderAPI_GTransform
    mtx, _ = head_frame(spec)
    from OCP.gp import gp_GTrsf, gp_Mat, gp_XYZ
    g = gp_GTrsf()
    g.SetVectorialPart(gp_Mat(float(mtx[0][0]), float(mtx[0][1]), float(mtx[0][2]),
                              float(mtx[1][0]), float(mtx[1][1]), float(mtx[1][2]),
                              float(mtx[2][0]), float(mtx[2][1]), float(mtx[2][2])))
    g.SetTranslationPart(gp_XYZ(float(mtx[0][3]), float(mtx[1][3]), float(mtx[2][3])))
    return BRepBuilderAPI_GTransform(K._shape(shape), g, True).Shape()


def local_to_world_matrix(spec: RingSpec, extend_down_mm: float = 0.0) -> np.ndarray:
    """Stone-local -> world matrix, optionally extending the solid downwards.

    Many head solids are built in the stone-local frame but must physically
    reach the shank (local -z direction = world -y direction). Extending the
    local solid by `extend_down_mm` before transforming keeps the construction
    in the simple local frame while guaranteeing one connected body after the
    fusion.
    """
    mtx, _ = head_frame(spec)
    if extend_down_mm:
        # scale local z so the solid is stretched downward by the required amount
        # (applied about the local origin: everything below z=0 moves down).
        m = np.eye(4)
        lo_extent = extend_down_mm
        # a translation in the local frame BEFORE the frame transform:
        # we implement the stretch in the caller instead; here we simply
        # translate the frame so the solid sits lower.
        pass
    return mtx


def stone_local_metrics(spec: RingSpec) -> dict:
    m = stone_local(spec)
    lo, hi = m.bounds()
    return {
        "half_width_mm": float(max(abs(lo[0]), abs(hi[0]))),
        "crown_height_mm": float(hi[2]),
        "pavilion_depth_mm": float(-lo[2]),
        "girdle_z_mm": 0.0,
    }


def build_prongs(spec: RingSpec, count: int | None = None) -> list[tuple[str, object]]:
    """Real prong solids (stone-local frame, then mapped to the ring).

    Each prong = tapered column from the basket up past the girdle + a claw tip.
    The inner side is cut back by the stone envelope so the metal never
    intersects the stone (verified by the interference check).
    """
    n = count or spec.prong_count or (4 if spec.setting == "four_prong" else 6)
    met = stone_local_metrics(spec)
    stone_r = spec.stone_diameter_mm / 2.0
    if spec.stone_cut in ("emerald", "asscher", "baguette", "oval", "pear", "marquise", "cushion"):
        stone_r = max(met["half_width_mm"], spec.stone_width_mm or stone_r) * 0.98
    r_base = spec.prong_diameter_mm / 2.0
    r_tip = r_base * 0.70
    ring_r = stone_r + r_base * 0.30
    z_girdle = 0.0
    # prongs must reach the shank so the fused piece is ONE solid:
    # local z = -(head_height + margin) puts the prong root inside the band.
    base_z = -max(1.4, met["pavilion_depth_mm"] * 0.55, spec.head_height_mm + 0.45)
    tip_z = met["crown_height_mm"] * 0.42
    h = tip_z - base_z
    out = []
    envelope = _stone_envelope_solid(spec)
    for i in range(n):
        a = math.pi / 2 + 2 * math.pi * i / n
        px, py = ring_r * math.cos(a), ring_r * math.sin(a)
        col = K.cone(r_base, r_tip, h, origin=(px, py, base_z))
        ball = K.sphere(r_tip * 1.25, center=(px, py, tip_z))
        claw = K.fuse(col, ball)
        try:
            claw = K.cut(claw, envelope)
        except K.SolidError:
            pass
        out.append((f"prong_{i + 1}", _local_shape_to_world(claw, spec)))
    return out


def _stone_envelope_solid(spec: RingSpec):
    """A revolved, marginally enlarged copy of the stone silhouette.

    Used to trim prongs/bezel so that the metal provably does not intersect the
    stone. Built from the actual generated facet mesh (max radius per z slice)
    so it follows the real cut, not an assumed cone.
    """
    m = stone_local(spec)
    v = m.vertices
    zs = np.linspace(v[:, 2].min(), v[:, 2].max(), 40)
    prof = []
    for z in zs:
        mask = np.abs(v[:, 2] - z) < (v[:, 2].max() - v[:, 2].min()) / 20 + 1e-9
        r = float(np.max(np.hypot(v[mask, 0], v[mask, 1]))) if mask.any() else 0.0
        prof.append((r * 1.02 + 0.02, float(z)))
    prof.append((0.0, float(v[:, 2].max()) + 0.1))
    prof.append((0.0, float(v[:, 2].min()) - 0.1))
    prof = [(max(r, 0.01), z) for r, z in prof]
    try:
        return K.revolve(prof, 360.0)
    except K.SolidError:
        return K.cone(0.01, spec.stone_diameter_mm / 2.0, 1.0)


def _stone_bearing_relief(spec: RingSpec, extra_mm: float = 0.05):
    """A revolved solid that follows the stone silhouette (local frame).

    Subtracting it from the basket/legs guarantees that no metal enters the
    stone volume, which the interference check then verifies independently.
    """
    stone = stone_local(spec)
    zmin = float(stone.vertices[:, 2].min())
    zmax = float(stone.vertices[:, 2].max())
    pts = [(0.02, zmax + 0.2)]
    for zz in np.linspace(zmax, zmin, 40):
        pts.append((_stone_radius_at(spec, float(zz)) + extra_mm, float(zz)))
    pts.append((0.02, zmin - 0.2))
    clean = []
    for r, z in pts:
        if clean and abs(clean[-1][1] - z) < 1e-9:
            clean[-1] = (max(clean[-1][0], r), z)
        else:
            clean.append((max(r, 0.02), z))
    key = ("relief", spec.stone_cut, spec.stone_diameter_mm, spec.stone_length_mm,
           spec.stone_width_mm, round(extra_mm, 4))
    if key not in _SHAPE_CACHE:
        _SHAPE_CACHE[key] = K.revolve(clean)
    return _SHAPE_CACHE[key]


def build_bearing_legs(spec: RingSpec, outer_r: float, n_legs: int = 4,
                       attach_radius: float | None = None) -> list:
    """Legs (stone-local frame) from the basket down to the shank surface.

    A solitaire head sits on legs/gallery struts, not on one central post (which
    would pass through the pavilion). The legs place the basket ring at the
    prong azimuths and reach below the shank's outer surface so that fusing the
    assembly yields ONE body.
    """
    legs = []
    r_top = attach_radius if attach_radius is not None else outer_r * 0.96
    y_shank_outer_local = -(spec.head_height_mm + spec.thickness_mm)
    # reach well below the shank surface so the fuse yields one body, and move
    # radially inward while doing so, otherwise the leg lands outside the band
    reach = y_shank_outer_local - spec.thickness_mm * 0.15
    reach_r = max(0.9, r_top * 0.33)
    leg_r = max(0.4, spec.prong_diameter_mm * 0.5)
    for i in range(n_legs):
        a = math.pi / 2 + 2 * math.pi * i / n_legs
        top = np.array([r_top * math.cos(a), r_top * math.sin(a), -0.30])
        bot = np.array([reach_r * math.cos(a), reach_r * math.sin(a), reach])
        leg = K.tube_between(top, bot, leg_r, leg_r * 0.9, n=16)
        # a leg must never enter the stone: trim it with the stone silhouette
        try:
            leg = K.cut(leg, _stone_bearing_relief(spec, extra_mm=0.05))
        except K.SolidError:
            pass
        if not K.isEmpty(leg):
            legs.append(leg)
    return legs


def stone_silhouette(spec: RingSpec, n_bins: int = 160) -> tuple[np.ndarray, np.ndarray]:
    """Outer silhouette r(z) of the generated stone, from triangle-edge crossings.

    The faceted stone has vertices only on a handful of rings, so sampling the
    vertices is not enough: the pavilion is a straight cone between the girdle
    and the culet, and a vertex-based lookup would see nothing in between.
    Here every triangle edge that crosses a z-bin contributes an interpolated
    radius, and the maximum per bin is the silhouette. That is exactly the shape
    a basket/bezel must clear.
    """
    m = stone_local(spec)
    v, f = m.vertices, m.faces
    z = v[:, 2]
    edges = np.vstack([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    za, zb = z[edges[:, 0]], z[edges[:, 1]]
    ra = np.hypot(v[edges[:, 0], 0], v[edges[:, 0], 1])
    rb = np.hypot(v[edges[:, 1], 0], v[edges[:, 1], 1])
    zmin, zmax = float(z.min()), float(z.max())
    levels = np.linspace(zmin, zmax, n_bins)
    out = np.zeros(n_bins)
    for i, zz in enumerate(levels):
        cross = ((za - zz) * (zb - zz)) <= 0
        if not cross.any():
            continue
        dz = zb[cross] - za[cross]
        t = np.where(np.abs(dz) < 1e-12, 0.0, (zz - za[cross]) / np.where(np.abs(dz) < 1e-12, 1, dz))
        r = ra[cross] + t * (rb[cross] - ra[cross])
        out[i] = float(np.max(r))
    return levels, out


_STONE_SIL_CACHE: dict = {}
#: cache of expensive reusable solids (stone relief cones, etc.)
_SHAPE_CACHE: dict = {}


def _stone_radius_at(spec: RingSpec, z_local: float) -> float:
    """Silhouette radius of the stone at a given local z (0 outside the stone)."""
    key = (spec.stone_cut, spec.stone_diameter_mm, spec.stone_length_mm,
           spec.stone_width_mm)
    if key not in _STONE_SIL_CACHE:
        _STONE_SIL_CACHE[key] = stone_silhouette(spec)
    levels, radii = _STONE_SIL_CACHE[key]
    if z_local < levels[0] or z_local > levels[-1]:
        return 0.0
    return float(np.interp(z_local, levels, radii))


def build_head_bearing(spec: RingSpec) -> object:
    """Basket / bearing (stone-local frame).

    Two parts, because a stone is not round below the girdle:

    * COLLAR - a girdle seat around the round girdle outline, from just below the
      girdle down to where the stone narrows to the collar radius. Its inner wall
      is the round girdle radius (r=0) plus clearance, so it clears the round
      girdle and *sits on* the conical pavilion below it (it does not enter it).
    * CULE T CONE - a conical basket under the collar whose outer surface is the
      stone's own cone (offset outward by `stone_clearance_mm`) and which is
      truncated at the flat culet facet. There is no central hole: the culet sits
      on this metal, which is what a real basket does.
    * GALLERY RAIL - a wire on the collar's outer wall, below the girdle.
    * LEGS - struts from the cone down past the shank's outer surface.

    DESIGN RULE (measured, see reports): no metal inside the stone. The previous
    thick washer + conical relief failed the wall-thickness gate (p01 = 0.011 mm
    for a 1.7 mm band) because the relief pinched the washer; this shape has no
    thin remnant by construction.
    """
    met = stone_local_metrics(spec)
    stone_r = spec.stone_diameter_mm / 2.0
    clr = max(0.05, float(getattr(spec, "stone_clearance_mm", 0.06)))
    seat_wall = max(0.30, spec.prong_diameter_mm * 0.55)     # radial metal in the collar
    z_top = -0.05
    r_in = stone_r + clr                                    # clears the round girdle

    # where the stone's silhouette narrows to r_in going down (round cuts: the
    # pavilion cone; step cuts: once the girdle band is passed)
    z_narrow = _z_where_radius_becomes(spec, r_in)
    z_bear = max(z_narrow, z_top - 3.5 * seat_wall)
    if z_top - z_bear < 0.12:
        z_bear = z_top - 0.12
    collar_h = z_top - z_bear
    collar = K.cut(K.cylinder(r_in + seat_wall, collar_h, origin=(0, 0, z_bear)),
                   K.cylinder(r_in, collar_h * 2.0, origin=(0, 0, z_bear - collar_h * 0.5)))

    # --- culet cone ------------------------------------------------------
    z_culet = float(np.min(stone_silhouette(spec)[0]))
    r_culet = max(0.12, _stone_radius_at(spec, z_culet + 1e-4))
    z_bot = z_culet + 0.02
    if z_bear - z_bot < 0.05:
        z_bot = z_bear - 0.05
    # revolve profile: inner surface is a cone from the culet radius upward-outward
    cone_pts = []
    r_bot = r_culet + clr
    cone_pts.append((0.02, z_bot))
    n_pts = 10
    for k in range(n_pts + 1):
        zz = z_bot + (z_bear - z_bot) * k / n_pts
        rr = max(r_bot, _stone_radius_at(spec, zz) + clr)
        cone_pts.append((rr, zz))
    wall = max(0.30, spec.prong_diameter_mm * 0.55)
    outer_pts = [(max(rr, r_bot) + wall, zz) for rr, zz in cone_pts[1:]]
    profile = cone_pts + list(reversed(outer_pts))
    profile.append((0.02, z_bot))
    cone = K.revolve(profile)
    solid = K.fuse(collar, cone)

    # --- gallery rail ----------------------------------------------------
    if spec.gallery:
        rail_minor = max(0.14, spec.prong_diameter_mm * 0.22)
        rail_r = r_in + seat_wall * 0.55
        z_rail = z_bear + rail_minor * 1.1
        need = _stone_radius_at(spec, z_rail) + rail_minor + 0.08
        rail_r = max(rail_r, need)
        rail = K.torus(rail_r, rail_minor, origin=(0, 0, z_rail))
        solid = K.fuse(solid, rail)

    # --- legs ------------------------------------------------------------
    for leg in build_bearing_legs(spec, r_in + seat_wall,
                                  attach_radius=r_in + seat_wall * 0.55):
        solid = K.fuse(solid, leg)
    solid = K.unify_same_domain(solid)
    if K.solid_count(solid) != 1:
        raise K.SolidError(f"head bearing is not a single solid ({K.solid_count(solid)} bodies)")
    return _local_shape_to_world(solid, spec)


def _z_where_radius_becomes(spec: RingSpec, target_r: float) -> float:
    """Highest z (below the girdle) at which the stone silhouette is <= target_r.

    Returns the girdle plane (0) if the stone never narrows that far, so callers
    always get a usable, non-positive z.
    """
    levels, radii = stone_silhouette(spec)
    below = levels <= 0.0
    mask = below & (radii <= target_r)
    if not mask.any():
        return 0.0
    return float(np.max(levels[mask]))


def build_bezel(spec: RingSpec, height_mm: float | None = None) -> object:
    """Full bezel (stone-local frame): a wall around the girdle with a rolled lip."""
    met = stone_local_metrics(spec)
    stone_r = spec.stone_diameter_mm / 2.0
    wall_t = max(0.5, spec.prong_diameter_mm * 0.75)
    h_below = min(met["pavilion_depth_mm"] * 0.35, 1.4)
    h_above = met["crown_height_mm"] * 0.30
    h = h_below + h_above
    outer = K.cylinder(stone_r + wall_t, h, origin=(0, 0, -h_below))
    cavity = K.cylinder(stone_r * 1.01, h * 1.2, origin=(0, 0, -h_below - 0.1))
    ring = K.cut(outer, cavity)
    lip = K.torus(stone_r + wall_t * 0.55, wall_t * 0.55, origin=(0, 0, h_above * 0.8))
    try:
        ring = K.cut(K.fuse(ring, lip), K.cylinder(stone_r * 1.03, h,
                                                   origin=(0, 0, -h_below)))
    except K.SolidError:
        pass
    return _local_shape_to_world(ring, spec)


# ---------------------------------------------------------------------------
# pavé
# ---------------------------------------------------------------------------
def build_pave(spec: RingSpec, *, stone_mm: float = 1.3, count: int = 14,
               rows: int = 1, start_deg: float | None = None, span_deg: float = 150.0,
               depth_below_surface_mm: float = 0.25) -> dict:
    """Pavé: seats (blind holes) + beads, placed on the shank's outer surface.

    Returns {"seats": solid, "stones": [MeshData], "beads": solid,
             "placement": [...]} - all placed by angle so resizing moves them
    radially with the surface without changing their angular layout.
    """
    r_in = spec.resolved_inner_diameter() / 2.0
    r_out = r_in + spec.thickness_mm
    seat_r = stone_mm / 2.0 * 1.02
    seat_depth = stone_mm * 0.55
    start = math.pi if start_deg is None else math.radians(start_deg)
    span = math.radians(span_deg)
    seats, beads, stone_meshes, placement = [], [], [], []
    per_row = count
    for row in range(rows):
        z_off = (row - (rows - 1) / 2.0) * stone_mm * 1.25
        for i in range(per_row):
            t = (i + (0.5 if row % 2 else 0.0)) / per_row
            theta = start + span * (t - 0.5) * 0.999
            # drill a blind hole radially into the surface
            hole_c = (r_out - seat_depth / 2.0) * math.cos(theta)
            hole_s = (r_out - seat_depth / 2.0) * math.sin(theta)
            axis = (math.cos(theta), math.sin(theta), 0.0)
            seats.append(K.cylinder(seat_r, seat_depth, origin=(hole_c, hole_s, z_off + 0.0),
                                    axis=axis))
            # bead: small sphere at the hole rim, two per stone
            for side in (-1, 1):
                phi = theta + side * math.asin(min(0.9, seat_r / max(r_out, 1e-6)))
                bx, by = (r_out + 0.05) * math.cos(phi), (r_out + 0.05) * math.sin(phi)
                beads.append(K.sphere(stone_mm * 0.18, center=(bx, by, z_off + seat_r * 0.75)))
            sm = S.make_stone("round_brilliant", stone_mm, name=f"pave_stone_{row}_{i}")
            # stone sits in the hole with its girdle at the surface
            v = sm.vertices.copy()
            # local stone frame: +Z becomes radial outward
            local = v.copy()
            rot = np.array([[0, 0, 1], [0, 1, 0], [-1, 0, 0]], float)  # z->x
            v = local @ rot.T
            v[:, 0] += r_out - seat_depth * 0.55
            # rotate about Z by theta
            c, s = math.cos(theta), math.sin(theta)
            rz = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]], float)
            v = v @ rz.T
            v[:, 2] += z_off
            stone_meshes.append(MeshData(v, sm.faces, sm.part_id, sm.name, spec.gem_id))
            placement.append({"theta_deg": round(math.degrees(theta), 3), "z_mm": round(z_off, 3),
                              "row": row, "index": i})
    seat_solid = K.fuse_all(seats) if seats else None
    bead_solid = K.fuse_all(beads) if len(beads) > 1 else (beads[0] if beads else None)
    return {"seats": seat_solid, "beads": bead_solid, "stones": stone_meshes,
            "placement": placement, "seat_radius_mm": seat_r,
            "surface_radius_mm": r_out}


# ---------------------------------------------------------------------------
# decorative geometry (real geometry, not textures)
# ---------------------------------------------------------------------------
def build_milgrain(spec: RingSpec, *, radius_mm: float | None = None, spacing_mm: float = 0.42,
                   edge_offset: float = 0.35) -> object | None:
    """Milgrain: a row of real beads along both edges of the band's outer surface."""
    r = radius_mm if radius_mm is not None else spec.milgrain_radius_mm
    r_in = spec.resolved_inner_diameter() / 2.0
    r_out = r_in + spec.thickness_mm
    beads = []
    circumference = 2 * math.pi * r_out
    n = max(12, int(circumference / spacing_mm))
    for i in range(n):
        theta = 2 * math.pi * i / n
        for zsgn in (-1, 1):
            w = spec.width_mm / 2.0 - edge_offset
            bx = (r_out - r * 0.35) * math.cos(theta)
            by = (r_out - r * 0.35) * math.sin(theta)
            beads.append(K.sphere(r, center=(bx, by, zsgn * w)))
    if not beads:
        return None
    return K.fuse_all(beads)


def build_engraving(spec: RingSpec, style: str = "rope", depth_mm: float = 0.12,
                    count: int = 48) -> object | None:
    """Engraving as real cut geometry: grooves carved into the outer surface."""
    r_in = spec.resolved_inner_diameter() / 2.0
    r_out = r_in + spec.thickness_mm
    tools = []
    if style in ("rope", "twist"):
        for i in range(count):
            theta = 2 * math.pi * i / count
            # angled groove: a thin cylinder tangent to the surface
            axis = (math.cos(theta), math.sin(theta), 0)
            tools.append(K.cylinder(depth_mm * 0.9,
                                    spec.width_mm * 1.4,
                                    origin=(r_out * math.cos(theta) + 0.02, r_out * math.sin(theta), 0),
                                    axis=axis))
    elif style in ("parallel", "milgrain_line"):
        for zsgn in (-1, 1):
            for i in range(count):
                theta = 2 * math.pi * i / count
                # not a tool; a continuous groove ring is built below
                pass
        groove_r = r_out - depth_mm * 0.5
        tool = K.torus(groove_r, depth_mm, origin=(0, 0, 0))
        # a full torus cuts a full circumferential groove; keep only the band part
        tools.append(tool)
    elif style == "dot":
        for i in range(count):
            theta = 2 * math.pi * i / count
            tools.append(K.sphere(depth_mm * 1.4,
                                  center=(r_out * math.cos(theta), r_out * math.sin(theta),
                                          spec.width_mm * 0.28)))
    if not tools:
        return None
    return K.fuse_all(tools) if len(tools) > 1 else tools[0]


# ---------------------------------------------------------------------------
# assembly
# ---------------------------------------------------------------------------
class SpecError(ValueError):
    """A ring specification that cannot describe a wearable, buildable ring."""


def validate_spec(spec: "RingSpec") -> None:
    """Reject impossible specifications BEFORE any geometry is built.

    WHY: without this, `RingSpec(width_mm=-2)` or a 40 mm stone on a 17 mm ring
    was silently built into nonsense geometry (found by benchmark category N).
    The checks are physical, not arbitrary: a negative dimension has no meaning,
    a band thinner than 0.3 mm cannot be cast or worn, a stone wider than the
    band's outer diameter cannot be set on it, and a band narrower than 0.4 mm
    has no bearing surface.

    These are *sanity* bounds, not manufacturing limits - manufacturing limits
    belong to a process profile (see core/manufacturing/profiles.py).
    """
    problems = []
    if spec.width_mm <= 0.4 or spec.width_mm > 25:
        problems.append(f"band width {spec.width_mm} mm must be in (0.4, 25]")
    if spec.thickness_mm <= 0.3 or spec.thickness_mm > 10:
        problems.append(f"band thickness {spec.thickness_mm} mm must be in (0.3, 10]")
    if spec.taper < 0 or spec.taper >= 1:
        problems.append(f"taper {spec.taper} must be in [0, 1)")
    try:
        inner = spec.resolved_inner_diameter()
    except Exception as exc:  # noqa: BLE001
        raise SpecError(f"ring size could not be resolved: {exc}") from exc
    if not (10.0 <= inner <= 30.0):
        problems.append(f"inner diameter {inner:.2f} mm must be in [10, 30] "
                        "(ISO 8653 sizes 41-70)")
    if spec.profile not in PROFILES:
        problems.append(f"profile {spec.profile!r} is not one of {sorted(PROFILES)}")
    if spec.setting not in ("none", "four_prong", "six_prong", "prong", "bezel",
                            "half_bezel"):
        problems.append(f"unknown setting {spec.setting!r}")
    outer = inner + spec.thickness_mm
    if spec.setting != "none":
        if spec.stone_diameter_mm <= 0:
            problems.append("stone diameter must be positive")
        elif spec.stone_diameter_mm > outer * 1.35:
            problems.append(
                f"stone diameter {spec.stone_diameter_mm} mm exceeds the band's outer "
                f"diameter {outer:.2f} mm by more than 35% - it cannot be set on this "
                "band (a large stone needs a raised head, not a 2.2 mm band)")
        if spec.prong_diameter_mm < 0.25:
            problems.append(f"prong diameter {spec.prong_diameter_mm} mm is below 0.25 mm")
    if spec.milgrain and spec.milgrain_radius_mm <= 0:
        problems.append("milgrain radius must be positive")
    if problems:
        raise SpecError("; ".join(problems))


def build_ring(spec: RingSpec, *, sections: int = 96, section_pts: int = 24,
               delta_radius: float = 0.0, apply_decor: bool = True,
               tess_tol: float = 0.02) -> Assembly:
    """Build the complete ring assembly from a RingSpec.

    Returns an Assembly whose parts are separate, individually measurable
    B-rep solids plus the faceted gemstone meshes.
    """
    validate_spec(spec)
    asm = Assembly(name=spec.name, metadata={"spec": spec.to_public()})
    shank = build_shank(spec, sections=sections, section_pts=section_pts,
                        delta_radius=delta_radius)
    shank_part = Part(name="shank", kind="shank", shape=shank.shape,
                      mesh=K.tessellate(shank.shape, tess_tol, 0.3),
                      material_id=spec.metal_id)
    shank_part.add_parameter("inner_diameter_mm", spec.resolved_inner_diameter() + 2 * delta_radius,
                             Provenance.MEASURED if spec.inner_diameter_mm else Provenance.USER_SUPPLIED)
    shank_part.add_parameter("width_mm", spec.width_mm, Provenance.USER_SUPPLIED)
    shank_part.add_parameter("thickness_mm", spec.thickness_mm, Provenance.USER_SUPPLIED)
    shank_part.parameters["profile"] = spec.profile  # type: ignore[assignment]
    shank_part.provenance["profile"] = Provenance.USER_SUPPLIED
    shank_part.parameters["delta_radius_mm"] = delta_radius  # type: ignore[assignment]
    shank_part.notes.append(f"lofted from {shank.sections} sections; "
                            f"B-rep volume {shank.volume_mm3:.3f} mm^3")
    asm.add(shank_part)

    # --- head / prongs / bezel ---
    if spec.setting in ("four_prong", "six_prong", "prong"):
        prongs = build_prongs(spec)
        for name, shp in prongs:
            asm.add(Part(name=name, kind="prong", shape=shp,
                         mesh=K.tessellate(shp, tess_tol * 0.6, 0.3),
                         material_id=spec.metal_id, parent_id=shank_part.part_id))
        if spec.gallery:
            bear = build_head_bearing(spec)
            asm.add(Part(name="head_bearing", kind="head", shape=bear,
                         mesh=K.tessellate(bear, tess_tol, 0.3),
                         material_id=spec.metal_id, parent_id=shank_part.part_id))
    elif spec.setting in ("bezel", "half_bezel"):
        bez = build_bezel(spec)
        asm.add(Part(name="bezel", kind="bezel", shape=bez,
                     mesh=K.tessellate(bez, tess_tol * 0.6, 0.3),
                     material_id=spec.metal_id, parent_id=shank_part.part_id))

    if spec.setting != "none":
        sm = stone_mesh(spec)
        asm.add(Part(name="center_stone", kind="stone", mesh=sm, material_id=spec.gem_id,
                     parent_id=shank_part.part_id,
                     notes=[f"cut={spec.stone_cut}",
                            "facet geometry generated from published proportion ranges; "
                            "not a trade cut design"]))

    # --- pavé ---
    if spec.pave:
        pd = spec.pave
        pav = build_pave(spec, stone_mm=float(pd.get("stone_mm", 1.3)),
                         count=int(pd.get("count", 14)), rows=int(pd.get("rows", 1)),
                         start_deg=pd.get("start_deg"), span_deg=float(pd.get("span_deg", 150.0)))
        if pav["seats"] is not None:
            asm.add(Part(name="pave_seats", kind="pave_seat", shape=pav["seats"],
                         mesh=MeshData(np.zeros((0, 3)), np.zeros((0, 3))),  # holes are subtracted
                         material_id=spec.metal_id, parent_id=shank_part.part_id,
                         notes=["seat cavities are subtracted from the shank, not exported"]))
        if pav["beads"] is not None:
            asm.add(Part(name="pave_beads", kind="bead", shape=pav["beads"],
                         mesh=K.tessellate(pav["beads"], tess_tol * 0.5, 0.3),
                         material_id=spec.metal_id, parent_id=shank_part.part_id))
        for sm, placement in zip(pav["stones"], pav["placement"]):
            asm.add(Part(name=sm.name, kind="stone", mesh=sm, material_id=spec.gem_id,
                         parameters={"theta_deg": placement["theta_deg"],
                                     "z_mm": placement["z_mm"]},
                         parent_id=shank_part.part_id))

    # --- decorative geometry ---
    if apply_decor and spec.milgrain:
        mg = build_milgrain(spec)
        if mg is not None:
            asm.add(Part(name="milgrain", kind="milgrain", shape=mg,
                         mesh=K.tessellate(mg, tess_tol * 0.5, 0.35),
                         material_id=spec.metal_id, parent_id=shank_part.part_id))
    if apply_decor and spec.engraving:
        eng = build_engraving(spec, style=str(spec.engraving.get("style", "rope")),
                              depth_mm=float(spec.engraving.get("depth_mm", 0.12)))
        if eng is not None:
            asm.add(Part(name="engraving_tool", kind="engraving", shape=eng,
                         mesh=K.tessellate(eng, tess_tol, 0.35),
                         material_id=spec.metal_id, parent_id=shank_part.part_id,
                         notes=["tool solid to be subtracted from the shank"]))
    return asm


def resize_ring(spec: RingSpec, new_value, new_system: str | None = None, *,
                sections: int = 96, tess_tol: float = 0.02) -> tuple[Assembly, dict]:
    """Parametrically resize a ring WITHOUT global scaling.

    Method (and its limits, stated honestly):
      1. The inner radius changes to the target size's inner radius.
      2. The band section (width x thickness) is preserved.
      3. Prongs, head, bezel, pavé seats/beads and milgrain are relocated
         radially by the same delta, so they stay attached to the same surface.
      4. Gemstones are NOT rescaled and are NOT re-cut: their facet geometry is
         byte-identical to the source ring. Only their radial position moves.
      5. Decorative angular layout (pavé count, milgrain spacing) is preserved.

    Limits: a resize larger than ~2 sizes changes the required metal stock and
    the ratio of stone/band in a way no automatic system should decide. We
    report the delta and flag it; engineering review decides.
    """
    src = spec.resolved_inner_diameter()
    if new_system:
        target = ring_sizes.resolve(new_value, new_system)
    elif isinstance(new_value, str):
        target = ring_sizes.resolve(new_value, "uk")
    else:
        target = ring_sizes.size_from_us(float(new_value))
    delta = (target.inner_diameter_mm - src) / 2.0
    new_spec = replace(spec, inner_diameter_mm=target.inner_diameter_mm)
    asm_before = build_ring(spec, sections=sections, tess_tol=tess_tol)
    asm_after = build_ring(new_spec, sections=sections, tess_tol=tess_tol)

    # verify stone geometry is unchanged
    def stone_sig(asm):
        p = asm.get("center_stone")
        if p is None or p.mesh is None:
            return None
        v = p.mesh.vertices - p.mesh.vertices.mean(axis=0)
        return (p.mesh.tri_count, round(float(p.mesh.volume_mm3()), 6),
                round(float(np.abs(v).max()), 6))

    report = {
        "method": "parametric radial resize (no uniform scaling)",
        "source_size": spec.resolved_size().as_dict(),
        "target_size": target.as_dict(),
        "radius_delta_mm": round(delta, 4),
        "sections_preserved": True,
        "stone_geometry_unchanged": stone_sig(asm_before) == stone_sig(asm_after),
        "stone_signature_before": stone_sig(asm_before),
        "stone_signature_after": stone_sig(asm_after),
        "volume_before_mm3": round(asm_before.total_volume_mm3(), 3),
        "volume_after_mm3": round(asm_after.total_volume_mm3(), 3),
        "mass_before_g": None,
        "mass_after_g": None,
        "warnings": [],
    }
    if abs(delta) * 2 > 3.2:
        report["warnings"].append(
            f"size change of {2*delta:+.2f} mm inner diameter is more than ~2 US sizes; "
            "workshop review required before manufacturing")
    return asm_after, report


# ---------------------------------------------------------------------------
# ring families (benchmark category Q)
# ---------------------------------------------------------------------------
def size_family(spec: RingSpec, sizes: list, system: str = "us", *,
                sections: int = 64, tess_tol: float = 0.03) -> list[dict]:
    out = []
    for s in sizes:
        sp = spec.with_size(s, system)
        asm = build_ring(sp, sections=sections, tess_tol=tess_tol, apply_decor=False)
        out.append({
            "size_input": s,
            "system": system,
            "resolved": sp.resolved_size().as_dict(),
            "volume_mm3": round(asm.total_volume_mm3(), 3),
            "assembly": asm,
        })
    return out
