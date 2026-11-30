"""Pierced openwork dome ring ("bell" ring) - the filigree family, built for real.

The photograph this was written against shows a gold bell/dome that covers the
finger from the knuckle forward: an openwork shell with diamond-shaped piercings,
a solid scalloped rim, a solid shoulder panel and a round boss, carried on a plain
shank at the back.

This module builds that class as *real geometry*:

  * the shell is a surface of revolution in (theta, t) parameter space with a real
    wall thickness: an outer skin, an inner skin offset along the surface normal,
    and walls around every piercing, so the result is a closed manifold;
  * the piercings are removed cells, not a texture - the ribs between them are
    material and the QC thickness measurement sees them;
  * the rim is scalloped with a real periodic radius modulation;
  * the bell is unioned with the shank and the boss by an exact mesh boolean.

What it does **not** do: reproduce the specific lattice pattern of the photograph.
The hole count, pitch and rib width are parametric and the pattern is synthetic
(superellipse lattice with alternating offset). Every parameter used here is
recorded on the components, and the ones inferred from the photograph say so.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from ..geometry.mesh import Mesh
from ..materials import metal as metal_lookup
from . import sizing
from .assembly import Assembly, Component


@dataclass
class OpenworkSpec:
    """Parameters of a pierced bell ring. All lengths in millimetres."""

    size_system: str = "us"
    size_value: float = 7.0
    band_width_mm: float = 1.9
    band_thickness_mm: float = 1.35
    bell_height_mm: float = 17.0
    bell_flare: float = 1.05           # mouth radius / base radius
    bell_bulge: float = 0.19           # extra radius at mid-height, as a fraction of
                                       # the base radius (the photograph shows a barrel,
                                       # not a cone)
    bell_wall_mm: float = 0.6
    rib_width_mm: float = 0.75
    hole_bands: int = 6
    hole_columns: int = 18
    hole_exponent: float = 1.0         # 1.0 = diamond, 2.0 = oval
    hole_row_offset: float = 0.0       # 0 = aligned rows (guarantees the ligament);
                                       # 0.5 = staggered, which pinches the diagonal
                                       # ligament (measured: 0.004 mm between holes)
    rim_solid_mm: float = 1.4          # solid band at the mouth (axial)
    base_solid_mm: float = 2.2         # solid band at the shank end
    hood_span_deg: float = 252.0       # angular cover of the veil; the remainder is
                                       # the palm-side opening where the shank shows
    hood_centre_deg: float = 90.0      # 90 deg = +Y = the top of the finger
    scallop: float = 0.02              # rim scallop depth as a fraction of radius
    scallop_lobes: int = 9
    solid_wedge_deg: float = 46.0      # solid shoulder panel width
    solid_wedge_centre_deg: float = 0.0
    boss_mm: float = 2.3
    boss_at_deg: float = 90.0
    boss_at_t: float = 0.52
    metal_id: str = "gold_18k_yellow"
    mesh_quality: str = "standard"     # draft | standard | fine (piercing smoothness)
    seed: int = 20261130
    notes: list = field(default_factory=list)

    def __post_init__(self) -> None:
        # fail at construction: a spec that cannot be cast should not exist long
        # enough to become a pretty model (see validate() for the floors)
        self.validate()

    # ------------------------------------------------------------------ checks
    def to_dict(self) -> dict:
        return {k: getattr(self, k) for k in self.__dataclass_fields__}

    @classmethod
    def from_dict(cls, data: dict, strict: bool = True) -> "OpenworkSpec":
        data = dict(data or {})
        if set(data) == {"ring_spec"} and isinstance(data["ring_spec"], dict):
            data = dict(data["ring_spec"])
        allowed = set(cls.__dataclass_fields__)
        informational = {"category", "kind", "name", "description"}
        unknown = sorted(set(data) - allowed - informational)
        if unknown and strict:
            raise ValueError(f"unknown openwork parameters {unknown}; valid: {sorted(allowed)}")
        spec = cls(**{k: v for k, v in data.items() if k in allowed})
        spec.validate()
        return spec

    def validate(self) -> None:
        if not 1.0 <= self.band_width_mm <= 6.0:
            raise ValueError("band_width_mm must be within 1..6 mm")
        if not 0.8 <= self.band_thickness_mm <= 4.0:
            raise ValueError("band_thickness_mm must be within 0.8..4 mm")
        if not 8.0 <= self.bell_height_mm <= 30.0:
            raise ValueError("bell_height_mm must be within 8..30 mm")
        if not 1.0 <= self.bell_flare <= 1.6:
            raise ValueError("bell_flare must be within 1.0..1.6")
        if not 0.0 <= self.bell_bulge <= 0.45:
            raise ValueError("bell_bulge must be within 0..0.45")
        if self.mesh_quality not in ("draft", "standard", "fine"):
            raise ValueError("mesh_quality must be draft, standard or fine")
        if not 150.0 <= self.hood_span_deg <= 360.0:
            raise ValueError("hood_span_deg must be within 150..360 (360 = closed barrel)")
        if not 0.35 <= self.bell_wall_mm <= 2.0:
            raise ValueError("bell_wall_mm must be within 0.35..2 mm")
        if not 0.35 <= self.rib_width_mm <= 3.0:
            raise ValueError("rib_width_mm must be within 0.35..3 mm")
        if self.hole_bands < 1 or self.hole_columns < 4:
            raise ValueError("need at least one hole band and four columns")
        if self.hole_row_offset > 0.2:
            raise ValueError(
                "hole_row_offset above 0.2 pinches the diagonal ligament below the "
                "declared rib width; staggered lattices need a wider rib and are not "
                "supported by this construction")
        # a rib thinner than the wall is not castable; refuse it here instead of
        # producing a pretty model that cannot be made
        if self.rib_width_mm < 0.35:
            raise ValueError("rib_width_mm below 0.35 mm is not castable")

    # ---------------------------------------------------------------- derived
    @property
    def ring_size(self):
        return sizing.parse(self.size_system, self.size_value)

    @property
    def inner_radius(self) -> float:
        return self.ring_size.inner_diameter_mm / 2.0

    @property
    def base_radius(self) -> float:
        # the bell grows out of the shank's outer surface
        return self.inner_radius + self.band_thickness_mm

    @property
    def mouth_radius(self) -> float:
        return self.base_radius * self.bell_flare

    @property
    def max_radius(self) -> float:
        return self.base_radius * (1.0 + self.bell_bulge)


# ---------------------------------------------------------------------------
# the pierced shell
# ---------------------------------------------------------------------------
def _profile(spec: OpenworkSpec, n_v: int):
    """Bell profile: radius and height as functions of the parameter t in [0,1].

    t = 0 at the shank end (solid), t = 1 at the mouth. The flare is convex so the
    silhouette reads as a bell rather than a cone.
    """
    ts = np.linspace(0.0, 1.0, n_v + 1)
    rb, rm = spec.base_radius, spec.mouth_radius
    # barrel: linear taper from shank to mouth plus a sine bulge in the middle
    radius = (rb + (rm - rb) * ts
              + spec.base_radius * spec.bell_bulge * np.sin(np.pi * ts) ** 1.25)
    z0 = spec.band_width_mm - 0.45          # overlap the shank for the boolean
    height = spec.bell_height_mm
    z = z0 + height * ts
    return ts, radius, z


def _surface(spec: OpenworkSpec, ts, radius, z, theta):
    """Outer surface points and normals on the (theta, t) grid."""
    th, tt = np.meshgrid(theta, ts, indexing="ij")   # (n_u, n_v+1)
    r2 = np.broadcast_to(radius[None, :], th.shape)
    z2 = np.broadcast_to(z[None, :], th.shape)
    # scalloped rim: the modulation is local, it dies out towards the shank
    weight = np.clip((tt - 0.82) / 0.18, 0.0, 1.0) ** 2
    r2 = r2 * (1.0 + spec.scallop * weight *
               np.cos(spec.scallop_lobes * th))
    pts = np.stack([r2 * np.cos(th), r2 * np.sin(th), z2], axis=-1)
    # normals from the two tangents (d/dtheta, d/dt) - exact enough for an offset
    d_th = np.gradient(pts, axis=0)
    d_t = np.gradient(pts, axis=1)
    nrm = np.cross(d_th, d_t)
    ln = np.linalg.norm(nrm, axis=-1, keepdims=True)
    nrm = nrm / np.where(ln < 1e-12, 1.0, ln)
    # point the normal outwards (away from the axis)
    radial = np.stack([pts[..., 0], pts[..., 1], np.zeros_like(pts[..., 0])], axis=-1)
    flip = np.sum(nrm * radial, axis=-1) < 0
    nrm[flip] *= -1.0
    return pts, nrm


def _kept_cell(spec: OpenworkSpec, th_c: float, t_c: float, r_c: float,
               t0: float, t1: float, pierced_h: float,
               r_ref: float | None = None, holes: bool = True) -> bool:
    """Material or hole for a cell whose centre is at (theta, t)?

    With ``holes=False`` the lattice is ignored and only the structural openings
    (palm-side hood, solid wedge, rim and shoulder) are reported, which is what the
    boolean-cutter path needs: the openings are cut exactly, not cell by cell.
    """
    if t_c <= t0 or t_c >= t1:
        return True                                   # solid rim / solid shoulder
    if not spec.hood_span_deg >= 359.0:
        centre = math.radians(spec.hood_centre_deg)
        half = math.radians(spec.hood_span_deg) / 2.0
        d = abs((th_c - centre + math.pi) % (2 * math.pi) - math.pi)
        if d > half:
            return False                              # palm-side opening
    if spec.solid_wedge_deg > 0:
        centre = math.radians(spec.solid_wedge_centre_deg)
        half = math.radians(spec.solid_wedge_deg) / 2.0
        d = abs((th_c - centre + math.pi) % (2 * math.pi) - math.pi)
        if d < half:
            return True                               # solid engraved panel
    if not holes:
        return True
    h = (t_c - t0) / max(1e-9, (t1 - t0)) * pierced_h
    pitch_h = pierced_h / spec.hole_bands
    # a single reference radius keeps the columns aligned band to band; using the
    # local radius made the lattice drift and produced ragged openings
    pitch_s = 2.0 * math.pi * (r_ref or r_c) / spec.hole_columns
    j = math.floor(h / pitch_h)
    offset = spec.hole_row_offset * pitch_s if (j % 2) else 0.0
    # nearest hole centre in the (arc-length, height) plane
    s = th_c * r_c
    i = math.floor((s - offset) / pitch_s)
    cs = (i + 0.5) * pitch_s + offset
    ch = (j + 0.5) * pitch_h
    ds, dh = s - cs, h - ch
    wx = pitch_s / 2.0 - spec.rib_width_mm / 2.0
    wy = pitch_h / 2.0 - spec.rib_width_mm / 2.0
    if wx <= 0.05 or wy <= 0.05:
        return True
    p = spec.hole_exponent
    return (abs(ds) / wx) ** p + (abs(dh) / wy) ** p >= 1.0


def _hole_cutters(spec: OpenworkSpec, segments: int = 28) -> Mesh:
    """One closed prism per opening: the true superellipse boundary of each hole.

    Cutting holes by deleting grid cells leaves a staircase on every edge (one cell
    is ~0.35 mm at standard resolution), which looks torn and is not a castable edge.
    These prisms are extruded radially through the wall, so the boolean gives the
    exact superellipse perimeter at any mesh resolution.
    """
    ts, radius, z = _profile(spec, 400)
    t0 = spec.base_solid_mm / spec.bell_height_mm
    t1 = 1.0 - spec.rim_solid_mm / spec.bell_height_mm
    if t1 <= t0 + 0.05:
        raise ValueError("rim_solid_mm + base_solid_mm leave no pierced area")
    pierced_h = (t1 - t0) * spec.bell_height_mm
    r_ref = float(np.max(radius))
    pitch_h = pierced_h / spec.hole_bands
    pitch_s = 2.0 * math.pi * r_ref / spec.hole_columns
    dtheta = 2.0 * math.pi / spec.hole_columns
    # The ribs must be constant *in millimetres of arc*. Columns are placed on a
    # fixed angular grid (so they stay aligned band to band), but the local radius
    # falls towards the mouth, so a half-width computed once at r_ref made the
    # openings overlap in the narrow bands: thin slivers (0.17 mm measured) and a
    # small cross-shaped defect where two holes broke into each other.
    wy0 = pitch_h / 2.0 - spec.rib_width_mm / 2.0 - 0.01
    if wy0 <= 0.05:
        raise ValueError(f"rib {spec.rib_width_mm} mm does not fit the band pitch "
                         f"{pitch_h:.2f} mm")
    p = spec.hole_exponent

    # the extrusion must follow the local surface normal, not the radius: over the
    # shoulder the radial direction leaves the shell at a grazing angle and the
    # boolean produced sawtooth notches in the openings
    dr = np.gradient(radius, ts)
    dz = np.gradient(z, ts)

    # the accent boss needs solid metal under it: an opening underneath left it as a
    # separate floating body (caught by the single-component test)
    boss_hit = None
    if spec.boss_mm > 0:
        t_b = float(np.clip(spec.boss_at_t, 0.0, 1.0))
        boss_hit = (math.radians(spec.boss_at_deg),
                    float(np.interp(t_b, ts, z)),
                    spec.boss_mm / 2.0 + spec.rib_width_mm / 2.0 + 0.2)

    verts: list = []
    faces: list = []
    count = 0
    for j in range(spec.hole_bands):
        h = (j + 0.5) * pitch_h
        t_c = t0 + h / spec.bell_height_mm
        z_c = float(np.interp(t_c, ts, z))
        r_c = float(np.interp(t_c, ts, radius))
        # 0.01 mm inset: the boolean left a vertex pinch where a cutter grazed a
        # patch boundary; a hair of clearance removes the tangency
        wx = r_c * (dtheta / 2.0 - (spec.rib_width_mm / 2.0) / r_c) - 0.01
        wy = wy0
        if wx <= 0.05:
            raise ValueError(f"rib {spec.rib_width_mm} mm does not fit the angular "
                             f"pitch at r={r_c:.2f} mm")
        offset = spec.hole_row_offset * pitch_s if (j % 2) else 0.0
        for i in range(spec.hole_columns):
            cs = (i + 0.5) * pitch_s + offset
            th_c = (cs / r_ref) % (2.0 * math.pi)
            # place a cutter wherever the *structure* is material: holes=False asks
            # only about the hood / solid wedge / rim, not about the lattice
            if not _kept_cell(spec, th_c, t_c, r_c, t0, t1, pierced_h, r_ref,
                              holes=False):
                continue
            # leave a solid margin along every structural edge. A hole cut by the
            # window boundary ends in a knife edge (measured 0.19 mm against a
            # 0.55 mm wall); bit of solid border is also what real openwork does
            margin = wx + 0.60
            if not _clear_of_structural_edges(spec, th_c, r_c, margin):
                continue
            if boss_hit is not None:
                th_b, z_b, reach = boss_hit
                ds = abs((th_c - th_b + math.pi) % (2 * math.pi) - math.pi) * r_c
                if math.hypot(ds, z_c - z_b) < reach:
                    continue
            e_r = np.array([math.cos(th_c), math.sin(th_c), 0.0])       # radial
            e_t = np.array([-math.sin(th_c), math.cos(th_c), 0.0])      # tangent
            drc = float(np.interp(t_c, ts, dr))
            dzc = float(np.interp(t_c, ts, dz))
            ln = math.hypot(drc, dzc) or 1.0
            nr, nz = dzc / ln, -drc / ln                                # outward
            e_n = nr * e_r + np.array([0.0, 0.0, nz])                   # surface normal
            e_u = -nz * e_r + np.array([0.0, 0.0, nr])                  # up the profile
            base = len(verts)
            for k in range(segments):
                phi = 2.0 * math.pi * k / segments
                cs_ = math.cos(phi)
                sn_ = math.sin(phi)
                a = wx * math.copysign(abs(cs_) ** (2.0 / p), cs_)
                b = wy * math.copysign(abs(sn_) ** (2.0 / p), sn_)
                for depth in (-3.0, 3.0):        # through the 0.55 mm wall either way
                    verts.append(np.array([r_c * math.cos(th_c), r_c * math.sin(th_c), z_c])
                                 + e_n * depth + e_t * a + e_u * b)
            inner = base
            outer = base + 1
            for k in range(segments):
                k2 = (k + 1) % segments
                ia, ia2 = inner + 2 * k, inner + 2 * k2
                oa, oa2 = outer + 2 * k, outer + 2 * k2
                faces.append([ia, ia2, oa2])
                faces.append([ia, oa2, oa])
            base_pt = np.array([r_c * math.cos(th_c), r_c * math.sin(th_c), z_c])
            ci = len(verts)
            verts.append(base_pt - e_n * 3.0)
            co = len(verts)
            verts.append(base_pt + e_n * 3.0)
            for k in range(segments):
                k2 = (k + 1) % segments
                faces.append([ci, inner + 2 * k2, inner + 2 * k])
                faces.append([co, outer + 2 * k, outer + 2 * k2])
            count += 1
    if not count:
        raise ValueError("no openings generated - check hood span and rib width")
    mesh = Mesh(np.asarray(verts, dtype=float), np.asarray(faces, dtype=np.int64),
                name="hole_cutters", metadata={"cutters": count})
    mesh = mesh.weld(1e-7).orient_consistently()
    if not mesh.is_watertight():
        raise ValueError("hole cutters are not watertight")
    return mesh


def _clear_of_structural_edges(spec: OpenworkSpec, th: float, r: float,
                               margin: float) -> bool:
    """Is this angle at least ``margin`` (mm of arc) from a structural edge?"""
    tol = margin / max(r, 1e-6)
    for centre_deg, span_deg in ((spec.hood_centre_deg, spec.hood_span_deg),
                                 (spec.solid_wedge_centre_deg, spec.solid_wedge_deg)):
        if span_deg <= 0 or span_deg >= 359.0:
            continue
        centre = math.radians(centre_deg)
        half = math.radians(span_deg) / 2.0
        d = abs((th - centre + math.pi) % (2 * math.pi) - math.pi)
        if abs(d - half) < tol:
            return False
    return True


def pierced_bell(spec: OpenworkSpec, n_u: int | None = None, n_v: int | None = None,
                 hole_cut: str = "boolean") -> Mesh:
    """Build the pierced shell as a closed manifold (outer skin, inner skin, walls).

    The grid resolution decides how smooth the piercings look: a hole needs roughly
    ten cells across to avoid a staircase edge. Resolution is a spec parameter so a
    fast draft (``mesh_quality='draft'``) and a presentation build are the same code.
    """
    if n_u is None or n_v is None:
        n_u = {"draft": 120, "standard": 168, "fine": 210}.get(spec.mesh_quality, 168)
        n_v = {"draft": 54, "standard": 76, "fine": 96}.get(spec.mesh_quality, 76)
    ts, radius, z = _profile(spec, n_v)
    theta = np.linspace(0.0, 2.0 * math.pi, n_u, endpoint=False)
    pts, nrm = _surface(spec, ts, radius, z, theta)
    inner = pts - nrm * spec.bell_wall_mm

    t0 = spec.base_solid_mm / spec.bell_height_mm
    t1 = 1.0 - spec.rim_solid_mm / spec.bell_height_mm
    if t1 <= t0 + 0.05:
        raise ValueError("rim_solid_mm + base_solid_mm leave no pierced area")
    pierced_h = (t1 - t0) * spec.bell_height_mm

    r_ref = float(np.max(radius))
    dth = 2.0 * math.pi / n_u
    keep = np.zeros((n_u, n_v), dtype=bool)
    for j in range(n_v):
        for i in range(n_u):
            # sample the four corners of the cell: keep the cell if any corner is
            # material, so an opening never eats into the declared rib width
            # centre sample: the cell is pierced when its centre falls inside the
            # opening. A corner test inflates every rib by a full cell on each side
            # (measured: 0.55 mm ribs became 1.3 mm), which closes the lace up.
            th_c = (i + 0.5) * dth
            t_c = 0.5 * (ts[j] + ts[j + 1])
            r_c = 0.5 * (radius[j] + radius[j + 1])
            keep[i, j] = _kept_cell(spec, th_c, t_c, r_c, t0, t1, pierced_h, r_ref,
                                    holes=(hole_cut == "cells"))

    verts: list = []
    index: dict = {}

    def vid(kind: str, i: int, j: int) -> int:
        key = (kind, i % n_u, j)
        if key not in index:
            p = pts[key[1], key[2]] if kind == "o" else inner[key[1], key[2]]
            index[key] = len(verts)
            verts.append(p)
        return index[key]

    faces: list = []

    def quad(a, b, c, d):
        faces.append([a, b, c])
        faces.append([a, c, d])

    for j in range(n_v):
        for i in range(n_u):
            if not keep[i, j]:
                continue
            i2 = (i + 1) % n_u
            o00, o10 = vid("o", i, j), vid("o", i2, j)
            o11, o01 = vid("o", i2, j + 1), vid("o", i, j + 1)
            i00, i10 = vid("i", i, j), vid("i", i2, j)
            i11, i01 = vid("i", i2, j + 1), vid("i", i, j + 1)
            quad(o00, o10, o11, o01)              # outer skin
            quad(i00, i01, i11, i10)              # inner skin (opposite winding)
            # walls wherever the neighbour cell is material-free
            if j == 0 or not keep[i, j - 1]:
                quad(o00, i00, i10, o10)
            if j == n_v - 1 or not keep[i, j + 1]:
                quad(o01, o11, i11, i01)
            if not keep[(i - 1) % n_u, j]:
                quad(o00, o01, i01, i00)
            if not keep[i2, j]:
                quad(o10, i10, i11, o11)

    mesh = Mesh(np.asarray(verts, dtype=float), np.asarray(faces, dtype=np.int64),
                name="bell_shell")
    mesh = mesh.weld(1e-7).orient_consistently()
    if not mesh.is_watertight():
        raise ValueError("pierced bell is not watertight - hole pattern touched a boundary")
    if len(mesh.components()) != 1:
        raise ValueError("pierced bell broke into disconnected pieces - widen the ribs "
                         "or reduce the hole count")
    if hole_cut == "boolean":
        cutters = _hole_cutters(spec)
        before = len(mesh.faces)
        mesh = mesh.difference(cutters, name="bell_shell")
        mesh.metadata.update({"hole_cut": "boolean", "cutters": cutters.metadata["cutters"],
                              "faces_before_cut": before})
    else:
        mesh.metadata.update({"hole_cut": "cells"})
    mesh.metadata.update({"open_cells": int((~keep).sum()), "cells": int(keep.size),
                          "rib_width_mm": spec.rib_width_mm,
                          "wall_mm": spec.bell_wall_mm})
    return mesh


def _shank(spec: OpenworkSpec, segments: int = 192) -> Mesh:
    """Plain shank: a solid ring of the declared section, sitting under the bell."""
    from ..geometry.mesh import revolve_mesh
    ri = spec.inner_radius
    ro = spec.base_radius
    w = spec.band_width_mm
    # slight comfort-fit: the inner wall is domed outward in the middle
    prof = [(ri, 0.0), (ro - 0.25, 0.0), (ro, 0.25), (ro, w - 0.25),
            (ro - 0.25, w), (ri, w)]
    return revolve_mesh(prof, segments=segments, name="shank")


def _boss(spec: OpenworkSpec) -> Mesh | None:
    """Round accent on the shell, as a rivet head that really intersects it.

    The first implementation built the dome in the world Z frame; on a barrel the
    surface normal at the accent is roughly radial, so the dome ended up tangent to
    the shell and the boolean union left it as a separate floating body (caught by
    the component-count test). This version is a sphere centred slightly *inside*
    the shell, so it always overlaps.
    """
    if spec.boss_mm <= 0:
        return None
    ts, radius, z = _profile(spec, 400)
    t = float(np.clip(spec.boss_at_t, 0.0, 1.0))
    idx = int(round(t * 400))
    r = float(radius[idx])
    zz = float(z[idx])
    th = math.radians(spec.boss_at_deg)
    surface = np.array([r * math.cos(th), r * math.sin(th), zz])
    # radial normal of the barrel at that height (dz/dr term ignored: the bulge is
    # shallow, and the accent only has to overlap the wall)
    normal = np.array([math.cos(th), math.sin(th), 0.0])
    radius_b = spec.boss_mm / 2.0
    centre = surface - normal * (radius_b - 0.45 * spec.bell_wall_mm)

    rings, segs = 14, 24
    verts = [centre + np.array([0, 0, -radius_b])]
    for a in range(1, rings):
        phi = math.pi * a / rings                     # 0..pi from the south pole
        zc = -radius_b * math.cos(phi)
        rc = radius_b * math.sin(phi)
        for b in range(segs):
            psi = 2 * math.pi * b / segs
            verts.append(centre + np.array([rc * math.cos(psi), rc * math.sin(psi), zc]))
    verts.append(centre + np.array([0, 0, radius_b]))
    top = len(verts) - 1
    faces = []
    for b in range(segs):
        faces.append([0, 1 + (b + 1) % segs, 1 + b])
    for a in range(rings - 2):
        base0, base1 = 1 + a * segs, 1 + (a + 1) * segs
        for b in range(segs):
            b2 = (b + 1) % segs
            faces.append([base0 + b, base0 + b2, base1 + b2])
            faces.append([base0 + b, base1 + b2, base1 + b])
    last = 1 + (rings - 2) * segs
    for b in range(segs):
        faces.append([top, last + b, last + (b + 1) % segs])
    out = Mesh(np.asarray(verts), np.asarray(faces, dtype=np.int64), name="boss")
    out = out.weld(1e-7).orient_consistently()
    if not out.is_watertight():
        raise ValueError("boss sphere is not watertight")
    return out


def build_openwork(spec: OpenworkSpec, assembly_id: str = "openwork") -> Assembly:
    """Build the ring: pierced bell + shank + boss, fused into one metal body."""
    spec.validate()
    metal = metal_lookup(spec.metal_id)
    shell = pierced_bell(spec)
    shank = _shank(spec)
    boss = _boss(spec)

    parts = [shell, shank] + ([boss] if boss is not None else [])
    fused = None
    fuse_note = "not attempted"
    try:
        acc = parts[0]
        for p in parts[1:]:
            acc = acc.union([p], name="metal")
        fused = acc
        fuse_note = f"manifold3d union of {len(parts)} solids"
    except Exception as exc:
        fuse_note = f"union failed ({exc}); components kept separate"
        fused = None

    comps = [
        Component(id="bell_shell", kind="shell", material_id=spec.metal_id,
                  material_type="metal", mesh=shell,
                  provenance="INFERRED", confidence=0.45,
                  params={"wall_mm": spec.bell_wall_mm, "rib_width_mm": spec.rib_width_mm,
                          "row_offset": spec.hole_row_offset,
                          "hole_bands": spec.hole_bands, "hole_columns": spec.hole_columns,
                          "pierced_cells": shell.metadata.get("pierced_cells"),
                          "mouth_radius_mm": round(spec.mouth_radius, 3),
                          "max_radius_mm": round(spec.max_radius, 3),
                          "base_radius_mm": round(spec.base_radius, 3),
                          "bell_height_mm": spec.bell_height_mm},
                  assumptions=["Openwork lattice is synthetic (superellipse, alternating "
                               "offset): it is NOT a copy of the photograph's pattern.",
                               "Hole count, pitch and rib width were chosen to satisfy the "
                               "castability floor, not measured from the photograph."]),
        Component(id="shank", kind="shank", material_id=spec.metal_id,
                  material_type="metal", mesh=shank,
                  provenance="USER_SUPPLIED", confidence=0.9,
                  params={"band_width_mm": spec.band_width_mm,
                          "band_thickness_mm": spec.band_thickness_mm,
                          "inner_diameter_mm": round(spec.ring_size.inner_diameter_mm, 3),
                          **spec.ring_size.as_dict()},
                  assumptions=["Shank section taken from the design brief, sized from the "
                               "declared ring size."]),
    ]
    if boss is not None:
        comps.append(Component(id="boss", kind="boss", material_id=spec.metal_id,
                               material_type="metal", mesh=boss,
                               provenance="OBSERVED", confidence=0.6,
                               params={"diameter_mm": spec.boss_mm,
                                      "at_deg": spec.boss_at_deg, "at_t": spec.boss_at_t},
                               assumptions=["Round accent position estimated from the "
                                            "photograph; its 3D stand-off is invented."]))

    asm = Assembly(id=assembly_id, category="openwork_ring", components=comps)
    asm.params = {"category": "openwork_ring", "kind": "openwork",
                  "openwork_spec": spec.to_dict(), "metal_id": spec.metal_id,
                  "metal_mass_factor": metal.density_g_cm3,
                  "size": spec.ring_size.as_dict(),
                  "fuse_note": fuse_note}
    asm.warnings = []
    brep_note = "no exact B-rep: this family is mesh-native"
    if fused is not None:
        try:
            from ..occt_kernel import OCP_AVAILABLE, mesh_to_brep
            if OCP_AVAILABLE:
                candidate = mesh_to_brep(fused, "openwork_metal")
                if candidate is not None and candidate.is_valid():
                    asm.fused_metal_brep = candidate
                    brep_note = ("sewn from the fused mesh and accepted by "
                                 "BRepCheck_Analyzer; STEP volume is the sewn solid's")
                else:
                    # a STEP file that fails OCCT's own validity check is worse than
                    # no STEP file: a machine shop cannot rely on it
                    brep_note = ("B-rep sewing produced an invalid solid - STEP is "
                                 "deliberately not offered for this body (STL/3MF/OBJ/"
                                 "GLB are verified instead)")
        except Exception as exc:
            brep_note = f"B-rep sewing failed: {exc}"
    if fused is not None:
        asm.fused_metal_mesh = fused
        asm.fuse_report = {"ok": True, "note": fuse_note, "brep": brep_note,
                           "volume_mm3": round(float(fused.volume()), 4),
                           "faces": int(len(fused.faces)),
                           "watertight": bool(fused.is_watertight())}
    else:
        asm.fuse_report = {"ok": False, "note": fuse_note}
        asm.warnings.append(fuse_note)
    return asm


# ---------------------------------------------------------------------------
# photograph -> parameters (the honest part)
# ---------------------------------------------------------------------------
def spec_from_measurement(measurement: dict, *,
                          size_system: str = "us", size_value: float = 7.0,
                          band_width_mm: float = 1.9,
                          band_thickness_mm: float = 1.35,
                          bell_wall_mm: float = 0.60,
                          rib_width_mm: float = 0.75,
                          hole_bands: int = 5, hole_columns: int = 17,
                          height_cap_mm: float = 30.0,
                          mesh_quality: str = "standard",
                          metal_id: str = "gold_18k_yellow",
                          bell_flare: float = 1.05, bell_bulge: float = 0.19,
                          hood_span_deg: float = 252.0, scallop: float = 0.02,
                          scallop_lobes: int = 9, boss_mm: float = 2.3,
                          solid_wedge_deg: float = 46.0) -> tuple["OpenworkSpec", dict]:
    """Turn photo measurements into parameters, recording which came from where.

    Only one quantity is taken from the photograph: the bell's aspect ratio
    (length along the finger / width across it). Everything else is a declared
    engineering choice, because a single oblique photograph cannot supply it.
    """
    aspect = float(measurement.get("bell_aspect") or 0.0)
    if not 1.0 <= aspect <= 2.5:
        raise ValueError(f"implausible bell aspect {aspect}; measurement failed?")
    probe = OpenworkSpec(size_system=size_system, size_value=size_value,
                         band_width_mm=band_width_mm,
                         band_thickness_mm=band_thickness_mm, bell_wall_mm=bell_wall_mm)
    max_diameter = 2.0 * probe.max_radius
    height = aspect * max_diameter - band_width_mm
    capped = False
    if height > height_cap_mm:
        height, capped = height_cap_mm, True
    spec = OpenworkSpec(
        size_system=size_system, size_value=size_value, metal_id=metal_id,
        band_width_mm=band_width_mm, band_thickness_mm=band_thickness_mm,
        bell_height_mm=round(height, 2), bell_wall_mm=bell_wall_mm,
        bell_flare=bell_flare, bell_bulge=bell_bulge,
        hood_span_deg=hood_span_deg, scallop=scallop, scallop_lobes=scallop_lobes,
        boss_mm=boss_mm, solid_wedge_deg=solid_wedge_deg,
        rib_width_mm=rib_width_mm, hole_bands=hole_bands, hole_columns=hole_columns,
        mesh_quality=mesh_quality)
    spec.validate()
    derivation = {
        "from_photograph": {
            "bell_aspect": aspect,
            "openness_lower_bound": measurement.get("openness"),
            "principal_angle_deg": measurement.get("principal_angle_deg"),
            "shank_width_px": measurement.get("shank_width_px"),
            "use": "bell height = aspect x max bell diameter - band width",
        },
        "from_declared_assumption": {
            "ring_size": f"{size_system} {size_value} (declared - not measurable here)",
            "band_width_mm": band_width_mm,
            "band_thickness_mm": band_thickness_mm,
            "bell_wall_mm": bell_wall_mm,
            "rib_width_mm": rib_width_mm,
            "hole_pattern": f"{hole_bands} bands x {hole_columns} columns, synthetic "
                            "superellipse lattice (NOT the photograph's pattern)",
            "mesh_quality": mesh_quality,
        },
        "computed": {
            "base_radius_mm": round(spec.base_radius, 3),
            "max_radius_mm": round(spec.max_radius, 3),
            "mouth_radius_mm": round(spec.mouth_radius, 3),
            "max_diameter_mm": round(max_diameter, 3),
            "bell_height_mm": spec.bell_height_mm,
            "height_capped": capped,
            "uncapped_height_mm": round(aspect * max_diameter - band_width_mm, 2),
        },
        "not_inferred": [
            "wall thickness", "hole size and pattern", "boss stand-off",
            "metal alloy", "surface finish", "anything hidden behind the visible face",
        ],
    }
    return spec, derivation
