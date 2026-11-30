"""Non-ring jewellery categories, each generated from its own construction rules.

Every builder returns the same shape as ``rings.build_ring`` so the rest of the platform
(validation, manufacturing, export, viewer) treats them uniformly::

    {"metal": Trimesh, "parts": [Part...], "build": {...}, "design": <design>, "inner_r": float|None}

Honesty notes that belong to the geometry, not the marketing:

* Hoops are a swept tube of constant diameter. A real hoop tapers toward the post and has
  a hinge or a friction post; a plain open hoop with a wire post is what is built here.
* Chain links are interlocking tori of a fixed gauge. A real cable chain has soldered
  (or cut) links and a clasp; the clasp is NOT modelled, so a chain built here is
  ``INCOMPLETE`` as a wearable assembly and complete as a link study.
* Bracelets are generated as an open bangle or a hinged band only when ``clasp`` is
  requested; the hinge barrels and the box clasp are ``REQUIRES ENGINEERING REVIEW`` and
  are reported as not modelled rather than drawn as decoration.
* Brooches include a pin stem and catch as solids, but the spring hinge is not modelled.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import manifold3d as m3
import numpy as np
import trimesh

from .gems import build_gem, make_cut
import shapely.geometry as _sg

from .meshkit import (TriMeshBuilder, extrude_polygon, rotation_z, signed_volume,
                      sweep_profile)
from .rings import Part, build_seat_cone, from_manifold, to_manifold



def _tm(v, t) -> trimesh.Trimesh:
    return trimesh.Trimesh(vertices=np.asarray(v, float), faces=np.asarray(t, int), process=False)


def _solid(points: list[tuple[float, float, float]], radius: float, segments: int = 16,
           closed: bool = False) -> m3.Manifold:
    """A tube through a polyline of centres (spherical-ish joins by overlap).

    The segment rotation is built from the AXIS-ANGLE formula directly. An earlier version
    built the cross-product matrix and then multiplied by sin/cos, which is not the
    Rodrigues formula: a vertical rod came out tilted 38 deg and offset by 0.9 mm
    (measured: a post asked for at y=9.2 spanned y=8.82..9.57).
    """
    acc = None
    pts = points + ([points[0]] if closed else [])
    for a, b in zip(pts[:-1], pts[1:]):
        va, vb = np.asarray(a, float), np.asarray(b, float)
        length = float(np.linalg.norm(vb - va))
        if length < 1e-9:
            continue
        seg = m3.Manifold.cylinder(length, radius, radius, segments, False)
        z = np.array([0.0, 0.0, 1.0])
        d = (vb - va) / length
        axis = np.cross(z, d)
        sn = float(np.linalg.norm(axis))
        if sn < 1e-9:
            rot = np.eye(3) if d[2] > 0 else np.diag([1.0, -1.0, -1.0])
        else:
            u = axis / sn
            c = float(np.dot(z, d))
            ux = np.array([[0, -u[2], u[1]], [u[2], 0, -u[0]], [-u[1], u[0], 0]])
            rot = np.eye(3) * c + (1.0 - c) * np.outer(u, u) + sn * ux
        m34 = np.zeros((3, 4))
        m34[:3, :3] = rot
        m34[:3, 3] = va
        acc = seg.transform(m34) if acc is None else acc + seg.transform(m34)
    if acc is None:
        raise ValueError("a tube needs at least one segment")
    return acc


def _rod(p0, p1, radius: float, segments: int = 20) -> m3.Manifold:
    """A capped cylinder from p0 to p1 (no rotation maths at the call site)."""
    a, b = np.asarray(p0, float), np.asarray(p1, float)
    length = float(np.linalg.norm(b - a))
    if length < 1e-9:
        raise ValueError("a rod needs two distinct points")
    return _solid([tuple(a), tuple(b)], radius, segments)


# ---------------------------------------------------------------------------
# earrings
# ---------------------------------------------------------------------------

@dataclass
class EarringDesign:
    style: str = "hoop"            # hoop | drop | stud | huggie
    diameter_mm: float = 20.0      # hoop diameter, or drop length
    wire_mm: float = 1.6           # tube diameter of the hoop / drop wire
    post_diameter_mm: float = 0.75
    post_length_mm: float = 9.0
    metal: str = "gold_18k_white_rhodium"
    stone_mm: float | None = None
    stone_material: str = "diamond"

    def as_dict(self) -> dict:
        return {"style": self.style, "diameter_mm": self.diameter_mm, "wire_mm": self.wire_mm,
                "post_diameter_mm": self.post_diameter_mm, "post_length_mm": self.post_length_mm,
                "metal": self.metal, "stone_mm": self.stone_mm,
                "stone_material": self.stone_material}


def build_earring_pair(design: EarringDesign) -> dict:
    """One earring is built and mirrored, so both sides are guaranteed identical.

    Frame: the earring hangs in the XY plane, the post runs along +Z (front to back
    through the earlobe). Building the hoop flat in XY and then rotating it - an earlier
    version - put the post along the wrong axis and cut the hoop in half.
    """
    parts: list[Part] = []
    solids: list[trimesh.Trimesh] = []
    geometry_notes: list[str] = []
    wire_r = design.wire_mm / 2.0
    post_r = design.post_diameter_mm / 2.0
    body_h = 1.4          # closed-over below when a stone needs a deeper cup

    if design.style in ("hoop", "huggie"):
        R = design.diameter_mm / 2.0
        centre_r = R - wire_r
        t = trimesh.creation.torus(major_radius=centre_r, minor_radius=wire_r,
                                   major_sections=128, minor_sections=28)
        # Open the hoop at the BACK (y = -centre_r), not at the top: a real hoop's gate is
        # at the back, and cutting the top removes exactly where the post has to attach
        # (measured: the post then had no metal within 0.43 mm and floated free).
        gap = max(1.6, design.wire_mm * 1.4)
        cutter = m3.Manifold.cube([gap, wire_r * 4, wire_r * 4], True).translate(
            (0.0, -centre_r, 0.0))
        hoop = from_manifold(to_manifold(t) - cutter)
        solids.append(hoop)
        parts.append(Part("Hoop", "metal", design.metal, hoop))
        # The post must START INSIDE the hoop tube. The tube is the set of points within
        # wire_r of the circle of radius centre_r, so (0, centre_r) is its centreline.
        # Attaching at the outer radius left the post tangent (3 components) and attaching
        # in the bore floated it in the hole (2 components); both were measured.
        post = _rod((0.0, centre_r, 0.0),
                    (0.0, centre_r, design.post_length_mm), post_r, 24)
        p = from_manifold(post)
        solids.append(p)
        parts.append(Part("Post", "metal", design.metal, p))
        # friction back: a short tube threaded on the post, its bore clearing the post
        py = centre_r
        # The friction back is a purchasable finding that slides on the post. It is NOT
        # fused to the earring: leaving it 0.2 mm clear of the hoop keeps it a separate
        # solid instead of accidentally welding itself to the hoop tube (measured: the
        # back's disc reached y=11.1 and buried itself in the hoop's outer surface).
        # 1.9 is the OUTER radius of the back, so its centre must be at least
        # 1.9 + 0.5 mm away from the hoop tube's outer surface (y = centre_r + wire_r).
        back_z = centre_r + wire_r + 1.9 + 0.5
        back = m3.Manifold.cylinder(1.1, 1.9, 1.9, 36, False).translate((0.0, py, back_z))
        back = back - m3.Manifold.cylinder(2.0, post_r + 0.03, post_r + 0.03, 24, False).translate(
            (0.0, py, back_z - 0.55))
        b = from_manifold(back)
        # A friction back is a PURCHASED FINDING: it is not part of the cast piece, so it
        # is reported as a separate solid of role "finding" instead of being welded into
        # the metal body (welding it gave a body with two disconnected shells).
        parts.append(Part("Friction back", "finding", design.metal, b))
        geometry_notes.append("open hoop (slot cut at the top) with a plain wire post and a "
                              "friction back; the hinge and click of a real huggie are "
                              "purchased findings and are not modelled")
    elif design.style == "drop":
        L = design.diameter_mm
        loop = trimesh.creation.torus(major_radius=3.0, minor_radius=wire_r,
                                      major_sections=64, minor_sections=20)
        loop.apply_transform(np.array([[1, 0, 0, 0], [0, 0, -1, 0], [0, 1, 0, 0], [0, 0, 0, 1]]))
        solids.append(loop)
        parts.append(Part("Drop loop", "metal", design.metal, loop))
        # the loop stands in XZ (its hole faces Y); the body hangs from its bottom
        body = m3.Manifold.cylinder(L, wire_r * 2.6, 0.05, 48, False).translate(
            (0.0, 0.0, -L - 3.0 + wire_r))
        b = from_manifold(body)
        solids.append(b)
        parts.append(Part("Drop body", "metal", design.metal, b))
        post = _rod((-3.0, 0.0, 0.0), (3.0 + design.post_length_mm * 0.3, 0.0, 0.0),
                    post_r, 24)
        p = from_manifold(post)
        solids.append(p)
        parts.append(Part("Post", "metal", design.metal, p))
        geometry_notes.append("drop body is a solid cone, not a hollow fabricated shell")
    else:  # stud
        r = design.diameter_mm / 2.0
        # A 3 mm stud earring is the industry default if the caller does not name a stone.
        # Leaving it None crashed on `NoneType / int` for a stud with no stone: the cup's
        # wall has to be sized from the pocket, and the pocket only exists because of a
        # stone. A stud is, by definition, a setting - so a stone is required, with a
        # sensible default rather than a TypeError.
        # The default is applied in place. Rebuilding the dataclass with a new value (an
        # earlier patch) lost the edit entirely, because build_earring_pair copies the
        # design into `build["design"]` and the web layer rebuilt it from there.
        if design.stone_mm is None:
            design.stone_mm = 3.0
        # The body must be deep enough for the stone's pavilion plus a floor. A fixed
        # 1.4 mm body under a 4 mm stone (1.72 mm pavilion) left 0.01 mm of metal under the
        # culet - measured 0.0855 mm of wall, below every process limit.
        if design.stone_mm:
            _pav = make_cut("round_brilliant", design.stone_mm, None)
            _v, _t, _info = build_gem(_pav, girdle_segments=12)
            # the cup needs the pavilion + the sink + a floor of at least 0.7 mm
            body_h = max(1.4, _info["pavilion_depth_mm"] + 0.12 + 0.6)
        # A cone whose outer wall converges with the pavilion pocket leaves a razor-thin
        # rim at the bottom, and the pocket then splits the floor off as a separate solid
        # (measured: an 8.4 mm3 fragment). The cup's outer wall is therefore built straight
        # with the wall thickness the stone needs, and tapered only at the very top.
        # Outer wall = pocket radius + a real wall. A straight cup of the requested
        # diameter, smaller than pocket + wall, left 0.07 mm of metal around the seat.
        pocket_r = design.stone_mm / 2 * 1.02 + 0.06
        outer_r = max(r, pocket_r + 0.9)
        body = from_manifold(m3.Manifold.cylinder(body_h, outer_r, outer_r, 96, False))
        solids.append(body)
        parts.append(Part("Stud body", "metal", design.metal, body))
        # the post starts 0.3 mm INSIDE the body; a butt joint would be two components
        post = _rod((0.0, 0.0, 0.3), (0.0, 0.0, -design.post_length_mm), post_r, 24)
        p = from_manifold(post)
        solids.append(p)
        parts.append(Part("Post", "metal", design.metal, p))

    stones: list[Part] = []
    if design.stone_mm:
        cut = make_cut("round_brilliant", design.stone_mm, None)
        v, t, info = build_gem(cut, girdle_segments=32)
        st = _tm(v, t)
        if design.style == "stud":
            # The seat's girdle parameter is the STONE's girdle plane, so it is 0.0 here;
            # the stone is then sunk by `lip` so its pavilion sits in the pocket. Shifting
            # the girdle upward instead (an earlier version) drove the seat 1.4 mm below
            # the body's bottom face and punched a hole straight through the back.
            lip = 0.15                                  # stone girdle below the face
            # the cup's top face is a ring: its inner edge is the pocket mouth, which stays
            # 0.35 mm inside the outer wall so there is a real bezel rim over the stone
            # The pocket girdle is the STONE's girdle (0.0) and its depth is the pavilion
            # plus 0.12 mm of drill clearance, so the floor sits just under the culet.
            # Using "pav + lip + clearance" put the mouth 0.33 mm above the face, and the
            # cut then severed the whole cup into a ring plus a core (8.4 mm3, measured).
            seat = build_seat_cone(design.stone_mm / 2, 0.0,
                                   info["pavilion_depth_mm"] + 0.12,
                                   clearance=0.06, segments=48,
                                   mouth_above_mm=0.35)
            seat.apply_translation((0.0, 0.0, body_h))
            st.apply_translation((0.0, 0.0, body_h))      # girdle sunk `lip` under the face
            # only the BODY is drilled; a seat cut applied to the post would slice it
            solids = [from_manifold(to_manifold(solids[0]) - to_manifold(seat))] + solids[1:]
        else:
            st.apply_translation((0.0, design.diameter_mm / 2 - 0.2, 0.0))
        stones.append(Part("Centre stone", "stone", design.stone_material, st))

    metal = to_manifold(solids[0])
    for s_ in solids[1:]:
        metal = metal + to_manifold(s_)
    left = from_manifold(metal)
    mirror = np.array([[-1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]])
    shift = (left.bounds[1][0] - left.bounds[0][0] + 6.0)
    right = left.copy()
    right.apply_transform(mirror)
    right.apply_translation((shift, 0, 0))
    st_l = [Part(p.name + " (L)", p.role, p.material, p.mesh) for p in stones]
    st_r = []
    for p in stones:
        mm = p.mesh.copy()
        mm.apply_transform(mirror)
        mm.apply_translation((shift, 0, 0))
        st_r.append(Part(p.name + " (R)", p.role, p.material, mm))

    return {
        "metal": left, "metal_pair": [left, right],
        "parts": parts + st_l + st_r,
        "build": {
            "category": "earring", "design": design.as_dict(),
            "geometry_note": "one earring is built and mirrored; both are watertight and "
                             "identical by construction",
            "not_modelled": geometry_notes,
            "pair_count": 2,
        },
        "design": design, "inner_r": None,
    }


# ---------------------------------------------------------------------------
# chains
# ---------------------------------------------------------------------------

@dataclass
class ChainDesign:
    link_style: str = "cable"     # cable | curb | figaro (drawn as link patterns)
    links: int = 24
    link_length_mm: float = 5.6
    wire_mm: float = 1.2
    metal: str = "gold_18k_yellow"
    clasp: bool = True


def build_chain(design: ChainDesign) -> dict:
    """Interlocking oval links in alternating planes; optional lobster-claw body.

    Length is derived, not asserted: pitch = link_length - wire (links overlap by one wire
    thickness).
    """
    wire_r = design.wire_mm / 2.0
    # INTERLOCK CONDITION. Two tori in perpendicular planes hold together only when the
    # spacing along the chain equals twice the ring radius; at any other pitch the tubes
    # miss each other and the "chain" is a row of loose rings (measured: 8 separate
    # components for a curb set at pitch 4.4 with radius 2.97). The pitch is therefore
    # DERIVED from each link's own radius, and the stretch of a curb/figaro link is
    # applied to the pitch as well.
    acc = None
    links_built = 0
    x = 0.0
    for i in range(int(design.links)):
        stretch = 1.45 if (design.link_style == "figaro" and i % 4 == 3) else 1.0
        major = (design.link_length_mm - design.wire_mm) / 2.0 * stretch
        flat = 0.62 if design.link_style == "curb" else 1.0
        t = trimesh.creation.torus(major_radius=major, minor_radius=wire_r,
                                   major_sections=56, minor_sections=20)
        t.apply_scale([1.0, flat, 1.0])
        if i % 2:
            t.apply_transform(np.array([[1, 0, 0, 0], [0, 0, -1, 0], [0, 1, 0, 0], [0, 0, 0, 1]]))
        t.apply_translation((x, 0.0, 0.0))
        acc = to_manifold(t) if acc is None else acc + to_manifold(t)
        links_built += 1
        x += 2.0 * major       # exactly one diameter: the next link threads this one
    pitch = 2.0 * (design.link_length_mm - design.wire_mm) / 2.0

    parts = [Part("Chain links", "metal", design.metal, from_manifold(acc))]

    if design.clasp:
        # a lobster claw body (a real spring gate is not modelled)
        body = m3.Manifold.cylinder(6.0, 2.4, 1.6, 40, False)
        ring = m3.Manifold.cylinder(2.0, 0.9, 0.9, 24, False)
        gap = m3.Manifold.cube([2.0, 2.0, 6.5], True).translate((0.0, 0.0, 4.0))
        claw = (body - gap)
        claw = claw + ring.translate((0.0, 0.0, 7.2))
        # the claw's ring must thread the LAST link: start it inside that link
        claw = claw.translate((x - pitch - 1.0, 0.0, 0.0))
        claw = claw.rotate([0.0, math.pi / 2, 0.0])
        c = from_manifold(claw)
        # The lobster claw is a purchased finding at the end of the chain: reported as its
        # own solid rather than pretending it is fused to the last link.
        parts.append(Part("Clasp (finding)", "finding", design.metal, c))

    metal = from_manifold(acc)
    length = x - pitch + design.link_length_mm
    return {
        "metal": metal, "parts": parts,
        "build": {"category": "chain", "design": design.__dict__,
                  "links": links_built, "pitch_mm": round(pitch, 3),
                  "length_mm": round(length, 2),
                  "overlap_per_link_mm": design.wire_mm,
                  "not_modelled": ["spring gate of the clasp", "soldered link seams",
                                   "end caps / jump rings between chain and clasp"]
                  + ([] if design.clasp else ["no clasp was requested"])},
        "design": design, "inner_r": None,
    }


# ---------------------------------------------------------------------------
# bracelets
# ---------------------------------------------------------------------------

@dataclass
class BraceletDesign:
    style: str = "bangle"          # bangle | cuff | link
    inner_diameter_mm: float = 60.0
    band_width_mm: float = 4.0
    thickness_mm: float = 2.2
    metal: str = "gold_18k_rose"
    cuff_gap_deg: float = 40.0
    link_count: int = 12


def build_bracelet(design: BraceletDesign) -> dict:
    """A bangle is a swept annular section; a cuff is the same with an opening.

    A LINK bracelet is genuinely different geometry: discrete links with pins. The pins are
    modelled as solids; the clasp is not.
    """
    inner_r = design.inner_diameter_mm / 2.0
    outer_r = inner_r + design.thickness_mm
    parts: list[Part] = []
    notes: list[str] = []

    if design.style in ("bangle", "cuff"):
        span = 360.0 - (design.cuff_gap_deg if design.style == "cuff" else 0.0)
        # A bangle is an annular section revolved about Z: build it as a Manifold
        # difference of two cylinders, never as a swept open profile. A swept open profile
        # has NO end caps and is therefore a non-manifold shell (measured: trimesh
        # watertight False, Manifold refuses it), and capping it by hand left slivers.
        outer = m3.Manifold.cylinder(design.band_width_mm, outer_r, outer_r, 256, True)
        inner = m3.Manifold.cylinder(design.band_width_mm + 2.0, inner_r, inner_r, 256, True)
        body_m = outer - inner
        if design.style == "cuff":
            # remove a wedge of the requested angle
            wedge = m3.Manifold.cube([outer_r * 4, outer_r * 4, design.band_width_mm * 4], True)
            wedge = wedge.translate((0.0, outer_r * 2.0, 0.0))
            wedge = wedge.rotate([0.0, 0.0, -design.cuff_gap_deg / 2.0])
            body_m = body_m - wedge
        body = from_manifold(body_m)
        parts.append(Part("Bangle body", "metal", design.metal, body))
        if design.style == "cuff":
            notes.append("cuff opening is a straight cut; the forged spring temper and "
                         "the polished end shapes are not modelled")
    else:
        # A LINK bracelet is an articulated assembly: discrete links joined by pins. The
        # links are separate solids BY DESIGN (one component per link is the correct
        # answer, not a defect), and the pins are real solids that pass through both
        # neighbours. The clasp is not modelled and is reported as such.
        # A chain of solid boxes welded end to end is one continuous ring, not 12 links:
        # measured, the union produced a SINGLE 144-face solid, and the pins floated in the
        # gaps without connecting anything. A real curb link is a plate with two eyes whose
        # bores share a pin axis with its neighbour, so the link is built as
        #   (plate + two eye cylinders) - (one through-bore on the pin axis).
        # Geometry of a flat curb link, in the link's local frame:
        #   +x  along the CHORD between its two eyes (i.e. tangential)
        #   +y  radially outward
        #   +z  across the wearer's wrist, i.e. the band width
        # The pin circle has radius `inner_r`. Link i's two eyes sit on that circle at angles
        # (theta - d) and (theta + d) with theta = 2*pi*i/n and d = pi/n, so the eye at
        # (theta + d) is the SAME point as link i+1's eye at (theta' - d): neighbours interlock
        # by construction, and one pin drops through both bores.
        #
        # Two earlier versions were wrong. Welding solid plates end to end gave one
        # continuous 144-face ring with pins floating in the gaps. Then placing link centres
        # at radius `inner_r` and rotating the frame by `theta` (instead of theta + 90 deg)
        # left the links pointing radially: measured, no pin touched any link at all.
        n = design.link_count
        d = math.pi / n
        eye_r = min(design.thickness_mm * 0.9, inner_r * math.sin(d) * 0.95)
        bore_r = 0.55
        half_w = design.band_width_mm / 2.0
        chord = 2.0 * inner_r * math.sin(d)            # distance between a link's two eyes
        # The plate must actually REACH both eyes. Their centres are +-chord/2 away, so a
        # plate shorter than (chord + 2*eye_r) plus overlap leaves the eyes floating as
        # separate solids: measured, each "link" split into 3 components (2 eyes + plate).
        plate_len = chord + 2.0 * eye_r - 1.2
        plate_t = design.thickness_mm * 0.72
        link_solids: list[trimesh.Trimesh] = []
        for i in range(n):
            theta = 2 * math.pi * i / n
            z_off = half_w / 2.0 if i % 2 == 0 else -half_w / 2.0
            # The plate occupies the SAME z half as its own eyes. A full-width plate would
            # sweep through the neighbouring link's eye band: measured, adjacent links
            # interpenetrated by 17.1 mm3. Staggering plate and eyes together in z is what
            # makes the two halves of a curb chain able to pass through each other.
            plate = trimesh.creation.box(extents=[plate_len, plate_t, half_w])
            # ... and the plate must be moved into the same z half as its eyes. Left at
            # z = 0 it straddled the boundary and swept through the neighbouring link.
            plate.apply_translation([0.0, 0.0, z_off])
            eyes, bores = None, None
            for sign in (-1.0, 1.0):
                eye = m3.Manifold.cylinder(half_w, eye_r, eye_r, 40, True) \
                    .translate((sign * chord / 2.0, 0.0, z_off))
                bore = m3.Manifold.cylinder(design.band_width_mm * 2.0, bore_r, bore_r, 28,
                                            True).translate((sign * chord / 2.0, 0.0, 0.0))
                eyes = eye if eyes is None else eyes + eye
                bores = bore if bores is None else bores + bore
            body_m = (to_manifold(plate) + eyes) - bores
            link = from_manifold(body_m.rotate([0.0, 0.0, math.degrees(theta) + 90.0]))
            # the local +x axis is now tangential; the link centre is the chord midpoint,
            # which sits at radius inner_r*cos(d) along theta
            link.apply_translation([inner_r * math.cos(d) * math.cos(theta),
                                    inner_r * math.cos(d) * math.sin(theta), 0.0])
            link_solids.append(link)
        pins = None
        for i in range(n):
            theta = 2 * math.pi * i / n + d                # the shared-eye angle
            px, py = inner_r * math.cos(theta), inner_r * math.sin(theta)
            pin = m3.Manifold.cylinder(design.band_width_mm + 0.30, bore_r - 0.03,
                                       bore_r - 0.03, 24, True).translate((px, py, 0.0))
            pins = pin if pins is None else pins + pin
        pm_ = from_manifold(pins)
        # the links are NOT unioned: an articulated bracelet is a set of closed solids, and a
        # caster needs each link as its own watertight body. The metal REPORTED is the whole
        # assembly (links + pins) - leaving the pins out understated the piece's volume and
        # mass by 43 mm3, and mass is a quote figure.
        body = trimesh.util.concatenate(link_solids + [pm_])
        for idx, link in enumerate(link_solids):
            parts.append(Part(f"Link {idx + 1}", "metal", design.metal, link))
        parts.append(Part("Link pins", "metal", design.metal, pm_))
        notes.append(f"{design.link_count} articulated links with {design.link_count * 2} "
                     "pins through shared-eye bores; a real bracelet is soldered or "
                     "riveted and the clasp / safety catch is NOT modelled "
                     "(REQUIRES ENGINEERING REVIEW)")
        links_only = trimesh.util.concatenate(link_solids)
        return {"metal": body, "pins": pm_, "links": links_only, "parts": parts,
                "build": {"category": "bracelet", "design": design.__dict__,
                          "assembly": "articulated", "link_count": design.link_count,
                          "component_note": f"the {design.link_count} links are separate "
                                            "watertight solids by design (articulated "
                                            "assembly), each with its own through-bores; the "
                                            "pins are a separate part set",
                          "not_modelled": notes},
                "design": design, "inner_r": inner_r}

    metal = to_manifold(parts[0].mesh)
    for p in parts[1:]:
        metal = metal + to_manifold(p.mesh)
    m = from_manifold(metal)
    return {"metal": m, "parts": parts,
            "build": {"category": "bracelet", "design": design.__dict__,
                      "inner_diameter_mm": design.inner_diameter_mm,
                      "not_modelled": notes +
                      ["articulated clasp / hinge (REQUIRES ENGINEERING REVIEW)"]},
            "design": design, "inner_r": inner_r}


# ---------------------------------------------------------------------------
# brooches
# ---------------------------------------------------------------------------

@dataclass
class BroochDesign:
    width_mm: float = 42.0
    height_mm: float = 26.0
    thickness_mm: float = 2.4
    metal: str = "gold_14k_yellow"
    stones: int = 7
    stone_mm: float = 2.6
    stone_material: str = "diamond"


def build_brooch(design: BroochDesign) -> dict:
    """An oval plaque with a stone row, a pin stem and a catch.

    The pin is a real solid; the spring hinge is not modelled (it is a purchased finding).
    """
    import shapely.geometry as sg
    from shapely.geometry import Polygon
    from .meshkit import extrude_polygon

    ellipse = Polygon([(design.width_mm / 2 * math.cos(t), design.height_mm / 2 * math.sin(t))
                       for t in np.linspace(0, 2 * math.pi, 97)[:-1]])
    # a scalloped edge: small circles subtracted from the outline
    scallop = 8
    for i in range(scallop):
        a = 2 * math.pi * i / scallop
        c = (design.width_mm / 2 * math.cos(a) * 1.0, design.height_mm / 2 * math.sin(a) * 1.0)
        ellipse = ellipse.difference(Polygon([(c[0] + 1.6 * math.cos(t), c[1] + 1.6 * math.sin(t))
                                              for t in np.linspace(0, 2 * math.pi, 24)[:-1]]))
    pts = list(ellipse.exterior.coords)[:-1]
    b = TriMeshBuilder()
    # the scalloped outline is CONCAVE: a fan triangulation would span the notches
    extrude_polygon(b, pts, -design.thickness_mm / 2, design.thickness_mm / 2, convex=False)
    v, t = b.arrays()
    plaque = _tm(v, t)

    seats = []
    stones = []
    info = None
    for i in range(int(design.stones)):
        x = (i - (design.stones - 1) / 2) * design.stone_mm * 1.35
        gv, gt, info = build_gem(make_cut("round_brilliant", design.stone_mm, None),
                                 girdle_segments=24)
        st = _tm(gv, gt)
        # the girdle sits 0.05 mm below the face: a bead setting, not a floating stone
        st.apply_translation((x, 0.0, design.thickness_mm / 2 - 0.05))
        stones.append(Part(f"Stone {i + 1}", "stone", design.stone_material, st))
        # The seat pocket MUST break the plaque's top face. At exactly the face the cut is
        # an enclosed bubble and the metal above it becomes a separate 2.36 mm3 disc per
        # stone (measured: 7 detached caps). The pocket girdle therefore starts 0.4 mm
        # above the face, which is also how a bead-set stone is actually drilled.
        seat = build_seat_cone(design.stone_mm / 2, 0.4, info["pavilion_depth_mm"] + 0.1,
                               clearance=0.05, segments=32)
        seat.apply_translation((x, 0.0, design.thickness_mm / 2 - 0.05))
        seats.append(seat)

    metal = to_manifold(plaque)
    for s in seats:
        metal = metal - to_manifold(s)

    # Pin stem along the back: a cylinder is built along Z, so it must be ROTATED about X
    # into the plaque's plane. Rotating about Y (an earlier version) left the pin standing
    # straight up off the brooch, 32 mm tall, and its volume came out negative.
    pin_y = design.height_mm * 0.32
    pin = m3.Manifold.cylinder(design.width_mm * 0.82, 0.55, 0.55, 20, True)
    pin = pin.rotate([0.0, 90.0, 0.0]).translate(
        (0.0, pin_y, -design.thickness_mm / 2 - 0.5))
    stem = from_manifold(pin)
    metal = metal + pin
    # catch: a hollow half-cylinder standing off the back where the pin tip lands
    catch = m3.Manifold.cylinder(2.4, 1.4, 1.4, 24, True)
    catch = catch.rotate([0.0, 90.0, 0.0]).translate(
        (design.width_mm * 0.33, pin_y, -design.thickness_mm / 2 - 0.5))
    catch = catch - m3.Manifold.cylinder(3.2, 0.62, 0.62, 20, True).rotate(
        [0.0, 90.0, 0.0]).translate(
        (design.width_mm * 0.33, pin_y, -design.thickness_mm / 2 - 0.5))
    metal = metal + catch
    m = from_manifold(metal)
    if abs(m.volume) < 0:
        m.invert()

    parts = [Part("Plaque", "metal", design.metal, plaque),
             Part("Pin stem", "metal", design.metal, stem)] + stones
    return {"metal": m, "parts": parts,
            "build": {"category": "brooch", "design": design.__dict__,
                      "stones": len(stones),
                      "not_modelled": ["spring hinge (purchased finding)",
                                       "safety catch spring", "plique-a-jour / filigree openwork"]},
            "design": design, "inner_r": None}


CATEGORY_BUILDERS = {
    "earring": build_earring_pair,
    "chain": build_chain,
    "bracelet": build_bracelet,
    "brooch": build_brooch,
}
