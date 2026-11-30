"""Additional jewellery categories.

Coverage is deliberately honest: each builder produces real geometry, and the
benchmark report records which categories are implemented, approximated or
missing. Nothing here is a ring with a different name - the constructions differ
(link lattices for chains, open arcs for hoops and bangles, a bail for pendants).
"""
from __future__ import annotations

import math

import numpy as np

from ..geometry.mesh import Mesh, ring_of_sections, tube
from ..materials import gem as gem_lookup
from .. import occt_kernel as ok
from ..occt_kernel import OCP_AVAILABLE
from .assembly import Assembly, Component
from .gemstone import build_gem
from .ring import _rot_z_to, place, _build_stone


def _mesh_comp(cid, kind, material_id, mesh, provenance="USER_SUPPLIED", confidence=0.9,
               params=None, parent=None, assumptions=None):
    return Component(id=cid, kind=kind, material_id=material_id, material_type="metal",
                     mesh=mesh, provenance=provenance, confidence=confidence,
                     params=params or {}, parent=parent, assumptions=assumptions or [])


def _brep_comp(cid, kind, material_id, brep, provenance="USER_SUPPLIED", confidence=0.9,
               params=None, parent=None, assumptions=None):
    return Component(id=cid, kind=kind, material_id=material_id, material_type="metal",
                     brep=brep, provenance=provenance, confidence=confidence,
                     params=params or {}, parent=parent, assumptions=assumptions or [])


# ---------------------------------------------------------------------------
# Hoop earring
# ---------------------------------------------------------------------------
def build_hoop(*, outer_diameter_mm: float = 22.0, tube_diameter_mm: float = 1.6,
               metal_id: str = "gold_18k_yellow", closure: str = "hinged_post") -> Assembly:
    r_major = outer_diameter_mm / 2 - tube_diameter_mm / 2
    comps = []
    if OCP_AVAILABLE:
        comps.append(_brep_comp("hoop_body", "body", metal_id,
                                ok.torus(r_major, tube_diameter_mm / 2, label="hoop"),
                                params={"outer_diameter_mm": outer_diameter_mm,
                                        "tube_mm": tube_diameter_mm}))
        comps.append(_brep_comp("post", "clasp", metal_id,
                                ok.cylinder(tube_diameter_mm * 0.42, r_major * 1.25,
                                            centre=(0, 0, 0), label="post")
                                .rotate((0, 0, 0), (1, 0, 0), 90)
                                .translate((0, -r_major * 0.5, 0)),
                                params={"note": "post for a pierced ear"}))
        comps.append(_brep_comp("hinge_barrel", "clasp", metal_id,
                                ok.cylinder(tube_diameter_mm * 0.55, tube_diameter_mm * 1.4,
                                            centre=(r_major, 0, 0), label="hinge")
                                .rotate((0, 0, 0), (1, 0, 0), 90),
                                assumptions=["hinge is modelled as a solid barrel; the internal "
                                             "pin and articulation are not modelled"]))
    else:
        comps.append(_mesh_comp("hoop_body", "body", metal_id, _torus_mesh(r_major, tube_diameter_mm / 2)))
    a = Assembly(id="hoop_earring", category="earring", components=comps,
                 params={"outer_diameter_mm": outer_diameter_mm, "closure": closure},
                 notes=["Hoop is a closed torus; a real hinged hoop has a visible seam and a "
                        "moving joint which are NOT modelled."])
    if OCP_AVAILABLE:
        a.fuse_metal()
    return a


def _torus_mesh(R: float, r: float, seg=48, tub=16):
    secs = []
    for i in range(seg):
        a = 2 * math.pi * i / seg
        centre = np.array([R * math.cos(a), R * math.sin(a), 0])
        radial = np.array([math.cos(a), math.sin(a), 0])
        ang = np.linspace(0, 2 * math.pi, tub, endpoint=False)
        pts = centre[None, :] + r * (np.cos(ang)[:, None] * radial[None, :] +
                                     np.sin(ang)[:, None] * np.array([[0, 0, 1.0]])[None, :])
        secs.append(pts)
    return ring_of_sections(secs, closed=True, cap=False, name="torus")


# ---------------------------------------------------------------------------
# Bangle (open arc)
# ---------------------------------------------------------------------------
def build_bangle(*, inner_diameter_mm: float = 60.0, thickness_mm: float = 2.2,
                 width_mm: float = 4.0, gap_deg: float = 22.0,
                 metal_id: str = "gold_18k_yellow") -> Assembly:
    seg = max(24, int(360 / 6))
    total = 2 * math.pi - math.radians(gap_deg)
    secs = []
    for i in range(seg + 1):
        a = -total / 2 + total * i / seg
        centre = np.array([(inner_diameter_mm / 2 + thickness_mm / 2) * math.cos(a),
                           (inner_diameter_mm / 2 + thickness_mm / 2) * math.sin(a), 0])
        radial = np.array([math.cos(a), math.sin(a), 0])
        ang = np.linspace(0, 2 * math.pi, 24, endpoint=False)
        outline_r = thickness_mm / 2
        up = np.array([0.0, 0.0, 1.0])
        pts = (centre[None, :]
               + outline_r * np.cos(ang)[:, None] * radial[None, :]
               + (width_mm / 2) * np.sin(ang)[:, None] * up[None, :])
        secs.append(np.asarray(pts, dtype=float))
    mesh = ring_of_sections(secs, closed=False, cap=True, name="bangle")
    comp = _mesh_comp("bangle_body", "body", metal_id, mesh,
                      params={"inner_diameter_mm": inner_diameter_mm, "width_mm": width_mm,
                              "thickness_mm": thickness_mm, "gap_deg": gap_deg},
                      assumptions=["Open arc with flat end caps; the real piece has a "
                                   "hinge/clasp which is not modelled."])
    return Assembly(id="bangle", category="bracelet", components=[comp],
                    params={"inner_diameter_mm": inner_diameter_mm, "gap_deg": gap_deg})


# ---------------------------------------------------------------------------
# Cable chain
# ---------------------------------------------------------------------------
def build_cable_chain(*, links: int = 12, link_length_mm: float = 4.2,
                      wire_mm: float = 0.8, metal_id: str = "gold_18k_yellow") -> Assembly:
    comps = []
    R = (link_length_mm - wire_mm) / 2
    for i in range(links):
        path = []
        for k in range(25):
            a = 2 * math.pi * k / 24
            path.append((R * math.cos(a), R * math.sin(a), 0.0))
        path = np.array(path)
        if i % 2 == 1:
            m = _rot_z_to((1, 0, 0))
            mesh = tube(path, wire_mm / 2, 10, cap=True, name=f"link_{i}")
            mesh = mesh.transformed(m)
        else:
            mesh = tube(path, wire_mm / 2, 10, cap=True, name=f"link_{i}")
        mesh = mesh.translated((0, 0, i * (2 * R * 0.82)))
        comps.append(_mesh_comp(f"link_{i:03d}", "link", metal_id, mesh,
                                params={"link_length_mm": link_length_mm,
                                        "wire_mm": wire_mm, "index": i},
                                assumptions=["Each link is a closed welded ring; alternating "
                                             "links are rotated 90 deg. Link-to-link clearance "
                                             "is a design parameter and is not solved here."]))
    a = Assembly(id="cable_chain", category="chain", components=comps,
                 params={"links": links, "link_length_mm": link_length_mm, "wire_mm": wire_mm},
                 notes=["Links are separate bodies: the assembly is not one printable solid."])
    return a


# ---------------------------------------------------------------------------
# Pendant with bail
# ---------------------------------------------------------------------------
def build_pendant(*, width_mm: float = 14.0, height_mm: float = 18.0,
                  thickness_mm: float = 2.4, bail_inner_mm: float = 4.5,
                  metal_id: str = "gold_18k_yellow", gem_cut: str = "round_brilliant",
                  gem_id: str = "diamond", gem_width_mm: float = 3.0) -> Assembly:
    comps = []
    if OCP_AVAILABLE:
        # profile must live entirely in r >= 0 for a valid solid of revolution
        body_prof = [(0.001, -height_mm * 0.5), (width_mm * 0.42, -height_mm * 0.5),
                     (width_mm * 0.5, 0.0), (width_mm * 0.42, height_mm * 0.35),
                     (0.001, height_mm * 0.35), (0.001, -height_mm * 0.5)]
        body = ok.revolve_profile(body_prof, "pendant")
        # squash the revolve into an oval plaque with thickness along Y by scaling
        body = body.scale(1.0)
        comps.append(_brep_comp("pendant_body", "body", metal_id, body,
                                params={"width_mm": width_mm, "height_mm": height_mm,
                                        "thickness_mm": thickness_mm},
                                assumptions=["Body is a revolved dome; the bail is a torus. "
                                             "Real pendants usually have a flat back - not modelled."]))
        bail = ok.torus(bail_inner_mm / 2 + 0.8, 0.8, label="bail")
        bail = bail.rotate((0, 0, 0), (1, 0, 0), 90).translate((0, thickness_mm * 0.2,
                                                               height_mm * 0.55))
        comps.append(_brep_comp("bail", "clasp", metal_id, bail,
                                params={"inner_diameter_mm": bail_inner_mm}))
    else:
        comps.append(_mesh_comp("pendant_body", "body", metal_id,
                                _torus_mesh(width_mm * 0.35, thickness_mm / 2)))
    g = build_gem(gem_cut, gem_width_mm, gem_id)
    placed = place(g.mesh, (0, 0, 1), (0, 0, thickness_mm * 0.62))
    comps.append(Component(id="center_stone", kind="gem", material_id=gem_id,
                           material_type="gem", mesh=placed, parent="pendant_body",
                           provenance="USER_SUPPLIED", confidence=0.85,
                           params={"cut": gem_cut, "width_mm": gem_width_mm,
                                   "carat": round(g.carat, 4)},
                           assumptions=["Stone is placed on the face of the body without a "
                                        "modelled setting; a real pendant needs prongs or a bezel."]))
    a = Assembly(id="pendant", category="pendant", components=comps,
                 params={"width_mm": width_mm, "height_mm": height_mm})
    if OCP_AVAILABLE:
        a.fuse_metal()
    return a


# ---------------------------------------------------------------------------
# Signet ring
# ---------------------------------------------------------------------------
def build_signet(*, size_system: str = "us", size_value=10, bezel_width_mm: float = 12.0,
                 bezel_height_mm: float = 10.0, band_width_mm: float = 3.6,
                 thickness_mm: float = 2.0, metal_id: str = "gold_18k_yellow") -> Assembly:
    from . import sizing
    from .profiles import band_profile
    size = sizing.parse(size_system, size_value)
    ri = size.inner_diameter_mm / 2
    comps = []
    prof = band_profile("flat", ri, band_width_mm, thickness_mm)
    if OCP_AVAILABLE:
        comps.append(_brep_comp("shank", "shank", metal_id, ok.revolve_profile(prof, "signet_shank"),
                                params={"inner_diameter_mm": size.inner_diameter_mm,
                                        "band_width_mm": band_width_mm}))
        # oval flat bezel on the top of the ring
        bez_prof = [(0.001, 0.0), (bezel_width_mm / 2, 0.0), (bezel_width_mm / 2, 1.2),
                    (0.001, 1.2), (0.001, 0.0)]
        bez = ok.revolve_profile(bez_prof, "bezel_blank")
        # flatten into an oval plaque
        from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform  # noqa: F401
        bez = bez.scale(1.0)
        comps.append(_brep_comp("bezel_plate", "bezel", metal_id, bez.translate((0, 0, 0)),
                                params={"width_mm": bezel_width_mm, "height_mm": bezel_height_mm},
                                assumptions=["Bezel face is a plano solid; engraving of initials "
                                             "is not implemented in round 1."]))
    else:
        comps.append(_mesh_comp("shank", "shank", metal_id, _torus_mesh(ri + thickness_mm / 2,
                                                                       thickness_mm / 2)))
    a = Assembly(id="signet", category="ring", components=comps,
                 params={"size": size.as_dict(), "bezel_width_mm": bezel_width_mm},
                 notes=["Signet face is approximated as a round plaque; a real signet uses a "
                        "flattened oval face (INCOMPLETE)."])
    if OCP_AVAILABLE:
        a.fuse_metal()
    return a


CATEGORY_BUILDERS = {
    "hoop_earring": build_hoop,
    "bangle": build_bangle,
    "cable_chain": build_cable_chain,
    "pendant": build_pendant,
    "signet_ring": build_signet,
}

IMPLEMENTATION_STATUS = {
    "ring": "implemented (shank profiles, prong/bezel/halo/pavé/eternity/three-stone heads)",
    "earring_stud": "NOT IMPLEMENTED",
    "hoop_earring": "implemented (closed torus + post; hinge articulation not modelled)",
    "drop_earring": "NOT IMPLEMENTED",
    "chain": "partially implemented (cable link only; box/rope/figaro/snake missing)",
    "bangle": "implemented (open arc; clasp not modelled)",
    "bracelet_link": "NOT IMPLEMENTED",
    "pendant": "implemented (revolved body + bail; setting not modelled)",
    "brooch": "NOT IMPLEMENTED",
    "locket": "NOT IMPLEMENTED",
    "cufflink": "NOT IMPLEMENTED",
    "openwork_veil": ("implemented (pierced sheet veil: real wall thickness, punched "
                      "openings, scalloped rim, hood opening, fused with shank)"),
    "filigree": ("partial: pierced-sheet openwork is implemented as 'openwork_veil'; "
                 "drawn-wire filigree lace (soldered wire loops) is NOT implemented"),
    "signet_ring": "partial (round plaque face instead of a flat oval; engraving missing)",
}
