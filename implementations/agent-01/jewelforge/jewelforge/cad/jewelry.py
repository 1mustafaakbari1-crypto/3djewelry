"""Jewelry category builders beyond rings (spec §05).

Earrings (studs, hoops, drops), necklaces/pendants, chains (cable, box,
figaro, rope-style link), bracelets (bangle, link with clasp).

Each builder returns an Assembly with real component meshes.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import List, Optional

import numpy as np
import trimesh

from jewelforge.core.assembly import (Assembly, Component, ComponentType,
                                      Dimensions, Provenance, new_id)
from jewelforge.core.mesh import (boolean_union, lathe, transform,
                                  tube_along_polyline)
from jewelforge.cad.gemstone import GemSpec, build_gem


# ---------------------------------------------------------------------------
# Chain links
# ---------------------------------------------------------------------------

def _torus_link(R: float, r: float, elongate: float = 1.0,
                segments: int = 48, tube_segments: int = 16) -> trimesh.Trimesh:
    """Torus stretched along X by elongate (cable-link shape)."""
    m = trimesh.creation.torus(major_radius=R, minor_radius=r,
                               major_sections=segments,
                               minor_sections=tube_segments)
    if abs(elongate - 1.0) > 1e-9:
        S = np.eye(4); S[0, 0] = elongate
        m.apply_transform(S)
    return m


@dataclass
class ChainSpec:
    style: str = "cable"           # cable | box | figaro | belcher
    link_length_mm: float = 5.0
    link_width_mm: float = 3.0
    wire_diameter_mm: float = 0.8
    link_count: int = 24
    metal: str = "gold_18k_yellow"
    name: str = "Chain"


def build_chain(spec: ChainSpec) -> Assembly:
    asm = Assembly(id=new_id("asm"), name=spec.name, category="necklace",
                   parameters={"style": spec.style,
                               "link_count": spec.link_count,
                               "wire_diameter_mm": spec.wire_diameter_mm,
                               "metal": spec.metal},
                   metadata={"builder": "build_chain", "builder_version": "1.0"})
    r = spec.wire_diameter_mm / 2.0
    step = spec.link_length_mm * 0.62   # interlock overlap
    for i in range(spec.link_count):
        if spec.style == "box":
            # box link: rounded rectangular tube loop
            link = _box_link(spec.link_length_mm, spec.link_width_mm,
                             spec.wire_diameter_mm)
        elif spec.style == "figaro":
            # pattern: 3 round + 1 elongated
            elong = 1.9 if (i % 4 == 3) else 1.0
            link = _torus_link(spec.link_length_mm / 2 * elong,
                               r, elongate=1.0)
            if elong > 1:
                S = np.eye(4); S[0, 0] = elong
                link.apply_transform(S)
        elif spec.style == "belcher":
            link = _torus_link(spec.link_length_mm / 2, r * 1.15,
                               segments=40, tube_segments=20)
        else:  # cable
            link = _torus_link(spec.link_length_mm / 2, r,
                               segments=40, tube_segments=14)
        # alternate orientation 90° for interlocking
        rot = (0, 90, 0) if i % 2 else (0, 0, 0)
        link = transform(link, rotate_deg=rot,
                         translate=(i * step, 0, 0))
        c = Component(id=new_id("cmp"), type=ComponentType.CHAIN_LINK,
                      name=f"Link {i + 1}",
                      parameters={"index": i,
                                  "style": spec.style},
                      dimensions=Dimensions(
                          length_mm=spec.link_length_mm,
                          thickness_mm=spec.wire_diameter_mm),
                      material=spec.metal,
                      provenance={"geometry": Provenance.INFERRED},
                      confidence=0.9,
                      assumptions=["idealized interlock; links do not "
                                   "physically intertwine in this builder "
                                   "(positions approximate)"],
                      mesh=link)
        asm.add(c)
    return asm


def _box_link(L: float, W: float, wire: float) -> trimesh.Trimesh:
    """Rectangular loop of round wire (box-chain style).

    Built as a revolved-square sweep: union of 4 cylinders + 4 corner
    spheres gives a guaranteed-watertight closed loop (a tube along a
    closed polyline leaves an open seam unless specially handled).
    """
    r = wire / 2
    hx, hz = L / 2 - r, W / 2 - r
    parts = []
    # 4 straight sides (cylinders)
    for (p0, p1) in [((-hx, 0, -hz), (hx, 0, -hz)),
                     ((hx, 0, -hz), (hx, 0, hz)),
                     ((hx, 0, hz), (-hx, 0, hz)),
                     ((-hx, 0, hz), (-hx, 0, -hz))]:
        a = np.array(p0, dtype=float); b = np.array(p1, dtype=float)
        mid = (a + b) / 2
        d = b - a
        length = np.linalg.norm(d)
        cyl = trimesh.creation.cylinder(radius=r, height=length, sections=16)
        # orient +Z to d
        z = np.array([0, 0, 1.0])
        v = np.cross(z, d / length)
        c = np.dot(z, d / length)
        if np.linalg.norm(v) > 1e-9:
            ang = np.arccos(np.clip(c, -1, 1))
            R = trimesh.transformations.rotation_matrix(ang, v / np.linalg.norm(v))
            cyl.apply_transform(R)
        cyl.apply_transform(
            trimesh.transformations.translation_matrix(mid))
        parts.append(cyl)
    # 4 corner spheres
    for corner in [(-hx, 0, -hz), (hx, 0, -hz), (hx, 0, hz), (-hx, 0, hz)]:
        s = trimesh.creation.icosphere(subdivisions=2, radius=r)
        s.apply_transform(
            trimesh.transformations.translation_matrix(corner))
        parts.append(s)
    return boolean_union(parts)


# ---------------------------------------------------------------------------
# Pendants
# ---------------------------------------------------------------------------

@dataclass
class PendantSpec:
    shape: str = "disc"             # disc | teardrop | bar | heart
    size_mm: float = 14.0
    thickness_mm: float = 1.6
    bail: bool = True
    gem: Optional[str] = None       # gem cut name, e.g. round_brilliant
    gem_diameter_mm: float = 5.0
    gem_material: str = "diamond"
    metal: str = "gold_18k_yellow"
    name: str = "Pendant"


def build_pendant(spec: PendantSpec) -> Assembly:
    asm = Assembly(id=new_id("asm"), name=spec.name, category="necklace",
                   parameters={"shape": spec.shape, "size_mm": spec.size_mm,
                               "thickness_mm": spec.thickness_mm,
                               "metal": spec.metal},
                   metadata={"builder": "build_pendant",
                             "builder_version": "1.0"})
    t = spec.thickness_mm
    if spec.shape == "disc":
        # avoid r=0 pole degeneracy: start at r=1e-3 (invisible step)
        eps = 1e-3
        body = lathe(np.array([[eps, -t / 2], [spec.size_mm / 2, -t / 2],
                               [spec.size_mm / 2, t / 2], [eps, t / 2],
                               [eps, -t / 2]]), segments=96, closed=True)
    elif spec.shape == "teardrop":
        pts = []
        n = 64
        for i in range(n):
            a = 2 * math.pi * i / n
            pinch = 1.0 - 0.5 * max(0.0, math.cos(a))
            x = spec.size_mm / 2 * math.sin(a) * pinch
            y = -spec.size_mm / 2 * math.cos(a)
            pts.append((x, y))
        body = _extrude_polygon(np.array(pts), t)
    elif spec.shape == "bar":
        L, W = spec.size_mm, spec.size_mm * 0.22
        body = trimesh.creation.box(
            extents=(L, W, t),
            transform=trimesh.transformations.identity_matrix())
    elif spec.shape == "heart":
        pts = []
        n = 72
        for i in range(n):
            a = 2 * math.pi * i / n
            hx = 16 * math.sin(a) ** 3
            hy = (13 * math.cos(a) - 5 * math.cos(2 * a)
                  - 2 * math.cos(3 * a) - math.cos(4 * a))
            pts.append((hx / 32.0 * spec.size_mm, hy / 32.0 * spec.size_mm))
        body = _extrude_polygon(np.array(pts), t)
    else:
        raise KeyError(f"unknown pendant shape '{spec.shape}'")

    body_c = Component(id=new_id("cmp"), type=ComponentType.OTHER,
                       name="Pendant body",
                       parameters={"shape": spec.shape},
                       dimensions=Dimensions(
                           length_mm=spec.size_mm, thickness_mm=t),
                       material=spec.metal,
                       provenance={"geometry": Provenance.USER_SUPPLIED},
                       confidence=1.0, mesh=body)
    asm.add(body_c)

    if spec.bail:
        # torus bail at top
        bail_r = spec.size_mm * 0.14
        bail = trimesh.creation.torus(
            major_radius=bail_r, minor_radius=t * 0.32,
            major_sections=40, minor_sections=14)
        top = spec.size_mm / 2 if spec.shape != "bar" else spec.size_mm * 0.11
        y_off = 0 if spec.shape != "teardrop" and spec.shape != "heart" \
            else spec.size_mm * 0.42
        bail = transform(bail, rotate_deg=(90, 0, 0),
                         translate=(0, y_off, top + bail_r * 0.55))
        bc = Component(id=new_id("cmp"), type=ComponentType.BAIL,
                       name="Bail",
                       parameters={"inner_diameter_mm": 2 * bail_r},
                       dimensions=Dimensions(diameter_mm=2 * bail_r),
                       material=spec.metal,
                       parent=body_c.id,
                       provenance={"geometry": Provenance.INFERRED},
                       confidence=0.9, mesh=bail)
        asm.add(bc)

    if spec.gem:
        gem = build_gem(GemSpec(cut=spec.gem,
                                diameter_mm=spec.gem_diameter_mm,
                                material=spec.gem_material))
        gem = transform(gem, translate=(0, y_off if spec.bail else 0, 0.0))
        # sit on front face
        gem = transform(gem, rotate_deg=(90, 0, 0),
                        translate=(0, 0, t / 2))
        gc = Component(id=new_id("cmp"), type=ComponentType.STONE,
                       name=f"{spec.gem_material} {spec.gem}",
                       parameters={"cut": spec.gem,
                                   "diameter_mm": spec.gem_diameter_mm},
                       dimensions=Dimensions(
                           diameter_mm=spec.gem_diameter_mm),
                       material=spec.gem_material, parent=body_c.id,
                       provenance={"dimensions": Provenance.USER_SUPPLIED},
                       confidence=1.0, mesh=gem)
        asm.add(gc)
    return asm


def _extrude_polygon(pts: np.ndarray, thickness: float) -> trimesh.Trimesh:
    """Extrude a 2D polygon (N,2) along Z by thickness (centered)."""
    from jewelforge.core.mesh import as_mesh
    n = len(pts)
    z0, z1 = -thickness / 2, thickness / 2
    verts = np.vstack([
        np.column_stack([pts, np.full(n, z0)]),
        np.column_stack([pts, np.full(n, z1)]),
    ])
    faces = []
    # fan triangulation (polygons here are star-shaped enough for fan from
    # centroid — add centroid vertices)
    c0 = len(verts)
    c1 = c0 + 1
    verts = np.vstack([verts,
                       [pts[:, 0].mean(), pts[:, 1].mean(), z0],
                       [pts[:, 0].mean(), pts[:, 1].mean(), z1]])
    for i in range(n):
        j = (i + 1) % n
        faces.append([c0, j, i])           # bottom (normal -Z)
        faces.append([c1, n + i, n + j])   # top
        faces.append([i, j, n + j])
        faces.append([i, n + j, n + i])    # side
    m = as_mesh(verts, faces)
    m.merge_vertices()
    from jewelforge.core.mesh import _ensure_outward
    _ensure_outward(m)
    return m


# ---------------------------------------------------------------------------
# Earrings
# ---------------------------------------------------------------------------

@dataclass
class EarringSpec:
    style: str = "stud"              # stud | hoop | drop
    hoop_diameter_mm: float = 12.0
    wire_diameter_mm: float = 0.7
    drop_length_mm: float = 18.0
    gem: str = "round_brilliant"
    gem_diameter_mm: float = 5.0
    gem_material: str = "diamond"
    metal: str = "gold_18k_yellow"
    name: str = "Earring"


def build_earrings(spec: EarringSpec) -> Assembly:
    """Builds a PAIR (two components mirrored)."""
    asm = Assembly(id=new_id("asm"), name=spec.name, category="earrings",
                   parameters={"style": spec.style,
                               "metal": spec.metal},
                   metadata={"builder": "build_earrings",
                             "builder_version": "1.0",
                             "pair": True})
    for side in (-1, 1):
        tag = "L" if side < 0 else "R"
        if spec.style == "hoop":
            R = spec.hoop_diameter_mm / 2
            r = spec.wire_diameter_mm / 2
            hoop = trimesh.creation.torus(
                major_radius=R, minor_radius=r,
                major_sections=72, minor_sections=14)
            hoop = transform(hoop, rotate_deg=(90, 0, 0),
                             translate=(side * 14.0, 0, 0))
            c = Component(id=new_id("cmp"), type=ComponentType.OTHER,
                          name=f"Hoop {tag}",
                          parameters={"diameter_mm": spec.hoop_diameter_mm},
                          dimensions=Dimensions(
                              diameter_mm=spec.hoop_diameter_mm,
                              thickness_mm=spec.wire_diameter_mm),
                          material=spec.metal,
                          provenance={"geometry": Provenance.USER_SUPPLIED},
                          confidence=1.0, mesh=hoop)
            asm.add(c)
        elif spec.style == "drop":
            # post + drop bar + gem at bottom
            post = trimesh.creation.cylinder(
                radius=0.35, height=10.0, sections=20)
            post = transform(post, rotate_deg=(90, 0, 0),
                             translate=(side * 14.0, 5.0, 6.0))
            bar = trimesh.creation.box(
                extents=(1.2, 0.6, spec.drop_length_mm))
            bar = transform(bar,
                            translate=(side * 14.0, 0,
                                       6.0 - spec.drop_length_mm / 2))
            gem = build_gem(GemSpec(cut=spec.gem,
                                    diameter_mm=spec.gem_diameter_mm,
                                    material=spec.gem_material))
            gem = transform(gem,
                            translate=(side * 14.0, 0,
                                       6.0 - spec.drop_length_mm))
            united = boolean_union([post, bar])
            c = Component(id=new_id("cmp"), type=ComponentType.OTHER,
                          name=f"Drop {tag}",
                          parameters={"drop_mm": spec.drop_length_mm},
                          dimensions=Dimensions(
                              height_mm=spec.drop_length_mm),
                          material=spec.metal,
                          provenance={"geometry": Provenance.INFERRED},
                          confidence=0.9, mesh=united)
            asm.add(c)
            g = Component(id=new_id("cmp"), type=ComponentType.STONE,
                          name=f"Gem {tag}",
                          parameters={"diameter_mm": spec.gem_diameter_mm},
                          dimensions=Dimensions(
                              diameter_mm=spec.gem_diameter_mm),
                          material=spec.gem_material, parent=c.id,
                          provenance={"dimensions": Provenance.USER_SUPPLIED},
                          confidence=1.0, mesh=gem)
            asm.add(g)
        else:  # stud
            gem = build_gem(GemSpec(cut=spec.gem,
                                    diameter_mm=spec.gem_diameter_mm,
                                    material=spec.gem_material))
            gem = transform(gem, translate=(side * 14.0, 0, 0))
            post = trimesh.creation.cylinder(
                radius=0.3, height=8.0, sections=16)
            post = transform(post, rotate_deg=(90, 0, 0),
                             translate=(side * 14.0, 4.0, 0))
            c = Component(id=new_id("cmp"), type=ComponentType.STONE,
                          name=f"Stud {tag}",
                          parameters={"diameter_mm": spec.gem_diameter_mm},
                          dimensions=Dimensions(
                              diameter_mm=spec.gem_diameter_mm),
                          material=spec.gem_material,
                          provenance={"dimensions": Provenance.USER_SUPPLIED},
                          confidence=1.0, mesh=gem)
            asm.add(c)
            p = Component(id=new_id("cmp"), type=ComponentType.EARRING_POST,
                          name=f"Post {tag}",
                          parameters={"length_mm": 8.0},
                          dimensions=Dimensions(length_mm=8.0),
                          material=spec.metal, parent=c.id,
                          provenance={"geometry": Provenance.INFERRED},
                          confidence=0.95, mesh=post)
            asm.add(p)
    return asm


# ---------------------------------------------------------------------------
# Bracelets
# ---------------------------------------------------------------------------

@dataclass
class BraceletSpec:
    style: str = "bangle"           # bangle | link | cuff
    inner_diameter_mm: float = 58.0  # bangle ID (wrist ~57mm)
    thickness_mm: float = 2.0
    width_mm: float = 6.0
    link_count: int = 18
    clasp: bool = True
    metal: str = "gold_18k_yellow"
    name: str = "Bracelet"


def build_bracelet(spec: BraceletSpec) -> Assembly:
    asm = Assembly(id=new_id("asm"), name=spec.name, category="bracelet",
                   parameters={"style": spec.style,
                               "inner_diameter_mm": spec.inner_diameter_mm,
                               "metal": spec.metal},
                   metadata={"builder": "build_bracelet",
                             "builder_version": "1.0"})
    if spec.style in ("bangle", "cuff"):
        ri = spec.inner_diameter_mm / 2
        ro = ri + spec.thickness_mm
        hw = spec.width_mm / 2
        prof = np.array([
            [ri, -hw], [ro, -hw], [ro, hw], [ri, hw], [ri, -hw],
        ])
        if spec.style == "cuff":
            # cut an opening (arc ~70°) for cuff style
            body = lathe(prof, segments=128, closed=True)
            ang = math.radians(35)
            box = trimesh.creation.box(
                extents=(ro * 2.5, ro * 2.5 * math.tan(ang) * 2, spec.width_mm * 3),
                transform=trimesh.transformations.translation_matrix(
                    (0, -ro * 1.4, 0)))
            # rotate box to cut at -Y side
            body = _cut_sector(body, opening_deg=70)
        else:
            body = lathe(prof, segments=128, closed=True)
        c = Component(id=new_id("cmp"),
                      type=ComponentType.BANGLE if spec.style == "bangle"
                      else ComponentType.CUFF,
                      name="Bangle" if spec.style == "bangle" else "Cuff",
                      parameters={"inner_diameter_mm": spec.inner_diameter_mm},
                      dimensions=Dimensions(
                          diameter_mm=spec.inner_diameter_mm,
                          width_mm=spec.width_mm,
                          thickness_mm=spec.thickness_mm),
                      material=spec.metal,
                      provenance={"geometry": Provenance.USER_SUPPLIED},
                      confidence=1.0, mesh=body)
        asm.add(c)
    else:  # link bracelet with clasp
        r = spec.thickness_mm / 2
        R = spec.inner_diameter_mm / 2 + r
        step = 2 * math.pi / spec.link_count
        for i in range(spec.link_count):
            a = i * step
            link = trimesh.creation.torus(
                major_radius=3.2, minor_radius=r,
                major_sections=40, minor_sections=12)
            # elongate tangentially
            S = np.eye(4); S[0, 0] = 1.5
            link.apply_transform(S)
            rot_z = math.degrees(a) + (90 if i % 2 else 0)
            link = transform(link, rotate_deg=(90 if i % 2 else 0, 0, rot_z),
                             translate=(R * math.cos(a), R * math.sin(a), 0))
            c = Component(id=new_id("cmp"), type=ComponentType.CHAIN_LINK,
                          name=f"Link {i + 1}",
                          parameters={"index": i},
                          dimensions=Dimensions(thickness_mm=spec.thickness_mm),
                          material=spec.metal,
                          provenance={"geometry": Provenance.INFERRED},
                          confidence=0.9,
                          assumptions=["link placement approximates tangency; "
                                       "physical interlock not simulated"],
                          mesh=link)
            asm.add(c)
        if spec.clasp:
            a = 0.0
            clasp = trimesh.creation.box(
                extents=(6.0, 3.0, 3.0))
            clasp = transform(clasp,
                              translate=(R * math.cos(a), R * math.sin(a), 0))
            cc = Component(id=new_id("cmp"), type=ComponentType.CLASP,
                           name="Clasp",
                           parameters={"type": "box_clasp"},
                           dimensions=Dimensions(length_mm=6.0),
                           material=spec.metal,
                           provenance={"geometry": Provenance.INFERRED},
                           confidence=0.85,
                           assumptions=["simplified box clasp; opening "
                                        "mechanism not modelled"],
                           mesh=clasp)
            asm.add(cc)
    return asm


def _cut_sector(mesh: trimesh.Trimesh, opening_deg: float) -> trimesh.Trimesh:
    """Remove an angular sector (centered at -Y) from a lathe body."""
    from jewelforge.core.mesh import boolean_difference
    half = opening_deg / 2
    # big box rotated to cover the sector
    L = float(np.linalg.norm(mesh.extents)) * 2
    box = trimesh.creation.box(extents=(L, L, L * 2))
    # rotate so box occupies the wedge: approximate with a wedge from two
    # half-spaces — simpler: rotate box to cover angle range at -Y
    R = trimesh.transformations.rotation_matrix(
        math.radians(90 + half), (0, 0, 1))
    box2 = box.copy(); box2.apply_transform(R)
    box2.apply_transform(
        trimesh.transformations.translation_matrix((0, -L * 0.75, 0)))
    return boolean_difference(mesh, box2)
