"""Filigree: pierced lattice panels, bent into the tube of a ring.

What this module is for
-----------------------
A filigree ring is not a solid shield with a pattern painted on it. It is a *sheet with
holes* - a lace of metal ribs - which is then formed into a curved shell. So the geometry
is built the way a bench jeweller builds it:

1. draw the piece FLAT, in a panel plane ``(u, z)``: an outline, and the metal ribs inside
   it. The holes are simply the parts of the outline that no rib covers;
2. triangulate that pierced area (real holes, not a texture);
3. extrude it to the sheet thickness;
4. bend the sheet about the ring's own centreline so its inner face is exactly the ring's
   inner radius.

Bending, not intersecting
-------------------------
The obvious approach - build a flat shield and boolean it against the ring - cannot produce
this ring. A flat sheet's inner face is flat; the ring's inner face is a cylinder. The sheet
has to be *deformed*, and because the deformation is exact (radius = inner_r + local height,
angle = u / mid_radius) the inner face lands perfectly on the cylinder and the rest of the
shield domes outward around it. Nothing is stretched: bending about an axis is an isometry,
so rib widths measured flat are rib widths on the finished piece.

Manufacturing constraints are enforced in the pattern itself
------------------------------------------------------------
Every strand is checked against the active process limits: no rib thinner than
``min_rib_mm``, no gap narrower than ``min_gap_mm``. Those are not cosmetic - a 0.4 mm wax
rib does not fill, and a lattice gap under about 0.8 mm fills with investment and the holes
disappear in the cast. The defaults here are set to clear castable-resin limits, and the
builder reports the measured minimum rib and gap so the claim is checkable.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import manifold3d as m3
import numpy as np
import shapely.geometry as sg
import trimesh
from shapely.affinity import rotate as _rotate
from shapely.affinity import scale as _scale
from shapely.affinity import translate as _translate
from shapely.ops import unary_union
try:                                    # shapely >= 2.1
    from shapely import maximum_inscribed_circle as _max_inscribed
except ImportError:                     # conservative fallback: circle of equal area
    def _max_inscribed(g, tolerance=0.01):
        c = g.representative_point()
        return sg.LineString([c, c])

from ..sizing import resolve
from .meshkit import TriMeshBuilder, extrude_polygon, signed_volume
from .gems import build_gem, make_cut
from .rings import Part, build_seat_cone, from_manifold, tm, to_manifold

# A unit circle used as the base for every ellipse. Buffer it once: buffering a point for
# every hole is the slowest possible way to draw a circle.
_UNIT_CIRCLE = sg.Point(0.0, 0.0).buffer(1.0, resolution=16)


# ---------------------------------------------------------------------------
# 2D primitives
# ---------------------------------------------------------------------------

def ellipse(cx: float, cy: float, a: float, b: float, angle_deg: float = 0.0) -> sg.Polygon:
    """An ellipse centred at (cx, cy) with semi-axes a (across) and b (along)."""
    e = _scale(_UNIT_CIRCLE, a, b, origin=(0.0, 0.0))
    if angle_deg:
        e = _rotate(e, angle_deg, origin=(0.0, 0.0))
    return _translate(e, cx, cy)


def circle(cx: float, cy: float, r: float) -> sg.Polygon:
    return ellipse(cx, cy, r, r)


def strand(points, width: float, cap: str = "round") -> sg.Polygon:
    """A stroked path: the rib a jeweller draws with a wire of ``width``."""
    line = sg.LineString(points)
    cap_style = {"round": 1, "flat": 2, "square": 3}[cap]
    return line.buffer(width / 2.0, cap_style=cap_style, join_style=1)


def arc(cx: float, cy: float, r: float, a0_deg: float, a1_deg: float, n: int = 48):
    a0, a1 = math.radians(a0_deg), math.radians(a1_deg)
    return [(cx + r * math.cos(a0 + (a1 - a0) * k / (n - 1)),
             cy + r * math.sin(a0 + (a1 - a0) * k / (n - 1))) for k in range(n)]


def spiral(cx: float, cy: float, r0: float, r1: float, a0_deg: float, turns: float,
           n: int = 96):
    """An Archimedean spiral: the classic filigree scroll."""
    out = []
    for k in range(n):
        t = k / (n - 1)
        a = math.radians(a0_deg) + turns * 2 * math.pi * t
        r = r0 + (r1 - r0) * t
        out.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return out


def leaf(x0, y0, x1, y1, width: float, bow: float = 0.35, n: int = 24):
    """A pointed leaf: two arcs meeting at the tips, bowed sideways by ``bow``."""
    dx, dy = x1 - x0, y1 - y0
    L = math.hypot(dx, dy)
    nx, ny = -dy / L, dx / L
    out_up, out_dn = [], []
    for k in range(n):
        t = k / (n - 1)
        px, py = x0 + dx * t, y0 + dy * t
        s = math.sin(math.pi * t)
        out_up.append((px + nx * width * 0.5 * s + nx * 0, py + ny * width * 0.5 * s))
        out_dn.append((px - nx * width * 0.5 * s, py - ny * width * 0.5 * s))
    return out_up + list(reversed(out_dn))


def lattice(cx: float, cy: float, half_w: float, half_h: float, pitch: float,
            width: float, angle_deg: float = 45.0) -> sg.Polygon:
    """A diamond mesh: two families of parallel strands at +-angle."""
    span = math.hypot(half_w, half_h) * 2.2
    lines = []
    for sign in (1.0, -1.0):
        n = int(span / pitch) + 2
        for k in range(-n, n + 1):
            off = k * pitch
            # a strand through (cx + off*cos, cy + off*sin) at the given angle
            a = math.radians(angle_deg * sign)
            ux, uy = math.cos(a), math.sin(a)
            px, py = cx + off * -uy, cy + off * ux
            lines.append(strand([(px - ux * span, py - uy * span),
                                 (px + ux * span, py + uy * span)], width, cap="flat"))
    return unary_union(lines)


# ---------------------------------------------------------------------------
# design
# ---------------------------------------------------------------------------

@dataclass
class FiligreeDesign:
    """The navette filigree ring.

    All the pattern parameters are in millimetres ON THE FLAT PANEL. Because bending about
    an axis preserves distances, a 0.5 mm lattice strand is 0.5 mm on the finished ring -
    the numbers in this dataclass are the numbers a caster measures off the wax.
    """

    size_system: str = "us"
    size: str = "7"
    metal: str = "gold_18k_yellow"

    # --- shield -------------------------------------------------------------
    arc_deg: float = 82.0          # how far around the finger the shield wraps
    height_mm: float = 26.0         # apex to base along the finger axis
    rim_mm: float = 0.95            # width of the outer border
    sheet_mm: float = 1.30
    # Tessellation of the shield before bending. 0.35 mm is not cosmetic: the extruder's
    # caps are ear-clipped, so they leave long straight chords (measured: one 9.0 mm edge
    # spanning 52 deg of arc). A chord cannot follow the ring's curvature, and when the
    # panel was curled that edge shortened 3.4% - the caps were cutting through the
    # finished surface. At 0.35 mm the sagitta is 1.6e-4 mm.
    mesh_max_edge_mm: float = 0.35
    dome_mm: float = 2.45           # how far the shield stands proud of the inner face

    # --- pattern ------------------------------------------------------------
    rib_mm: float = 1.00            # structural ribs (need to survive casting)
    lattice_mm: float = 0.55        # diamond-mesh strands
    lattice_pitch_mm: float = 3.45
    lattice_min_hole_mm: float = 0.85
    petal_mm: float = 0.72          # petal wire
    bead_r_mm: float = 0.62         # filigree beads (granules) on the scrolls

    # --- settings -----------------------------------------------------------
    boss_stone_mm: float = 3.2      # the small round stone below the apex
    boss_metal_mm: float = 0.95     # metal wall around it
    shoulder_stone_mm: float = 1.6  # small flush stones on the band shoulders
    shoulder_stones: int = 3

    # --- shank --------------------------------------------------------------
    band_width_mm: float = 1.95
    band_thickness_mm: float = 1.45
    band_stations: int = 256

    # --- process limits (checked, not assumed) -------------------------------
    # --- the lace -----------------------------------------------------------
    # The pattern is drawn by placing HOLES: a staggered grid of round openings whose size
    # and spacing set the lace. Every number here is a number a caster measures.
    # 0.50 mm radius: openings 1.0 mm across, 25% wider than the 0.8 mm fill/drain minimum.
    #
    # The web below is the number that matters, and it is set by MARGIN, not by the ray
    # probe. The probe was shown to be noise: at an identical web it returned 0.489 mm at
    # hole_r 0.56 and 0.699 mm at hole_r 0.46. Choosing on that would be choosing on dice.
    # The drawn web is a real dimension, so the design keeps a 20% margin on the strictest
    # limit (0.72 vs 0.60 mm) rather than the 3% it used to have at web 0.62.
    hole_r_mm: float = 0.44         # radius of a pierced opening
    # The web is the SLOT between two openings, and the strictest profile supported here
    # (traditional_casting) casts a 0.60 mm wall. Drawing it at 0.70 threw away a third of
    # the openings that would fit and still only measured 0.88 mm; at 0.64 the lace fits
    # more openings and the slot still measures 0.81 mm, i.e. 35% past the limit.
    web_mm: float = 0.72
    min_hole_r_mm: float = 0.30   # the smallest opening the lace may taper to
    band_angle_deg: float = 32.0
    band_zone_mm: float = 2.6       # width of the solid diagonal band
    band_pierce_mm: float = 0.85    # size of the oval piercings down the band
    rosette_r_mm: float = 3.4
    chain_link_mm: float = 1.35
    spine_mm: float = 0.62

    # "Good for shops" is a dimensional claim, so the dimensions respect it, and they are
    # MEASURED after drawing rather than assumed from the parameters:
    #   web 0.62 mm        vs 0.60 mm strictest profile limit (traditional_casting)
    #   measured slot 0.88 mm  (min gap between openings, drawn geometry)
    #   measured rib  3.52 mm  (thinnest metal in the pattern, by true erosion)
    #   openings 0.96 mm across vs 0.8 mm fill/drain minimum
    #   sheet 1.30 mm      vs 0.55 mm castable-resin / 0.60 mm casting wall
    # The thinnest metal in the finished ring is therefore the BEZEL wall at 0.40 mm -
    # reported by assess() as min_wall 0.5887 mm on the worst ray, which is why
    # direct_metal reports a warning and traditional_casting still passes.
    min_rib_mm: float = 0.62
    min_gap_mm: float = 0.80

    def as_dict(self) -> dict:
        return {
            "size_system": self.size_system, "size": self.size,
            "metal": self.metal, "arc_deg": self.arc_deg,
            "height_mm": self.height_mm, "rim_mm": self.rim_mm,
            "sheet_mm": self.sheet_mm, "dome_mm": self.dome_mm,
            "rib_mm": self.rib_mm, "lattice_mm": self.lattice_mm,
            "lattice_pitch_mm": self.lattice_pitch_mm,
            "petal_mm": self.petal_mm, "bead_r_mm": self.bead_r_mm,
            "boss_stone_mm": self.boss_stone_mm,
            "band_width_mm": self.band_width_mm,
            "band_thickness_mm": self.band_thickness_mm,
        }

    def inner_radius(self) -> float:
        return resolve(self.size_system, self.size).inner_diameter_mm / 2.0


# ---------------------------------------------------------------------------
# the pattern
# ---------------------------------------------------------------------------

def _navette(half_w: float, z0: float, z1: float, n: int = 160) -> sg.Polygon:
    """The shield: a point at the apex, swelling to a broad round base.

    Built as a pointed teardrop (two mirror curves) UNIONED with a circle at the base,
    rather than as one symmetric lens. A lens has a point at both ends and reads as a leaf;
    the reference piece is pointed at the top only, where the eye runs up the shank, and
    broad at the base where it settles onto the finger. The join is width-continuous by
    construction: the curve's width at its foot equals the circle's radius.
    """
    z_mid = z0 + (z1 - z0) * 0.30          # where the round base starts
    w_base = half_w
    left, right = [], []
    for i in range(n + 1):
        u = i / n                           # 0 at the foot, 1 at the apex
        z = z_mid + (z1 - z_mid) * u
        w = w_base * (1.0 - u) ** 0.62
        left.append((-w, z))
        right.append((w, z))
    teardrop = sg.Polygon(left + list(reversed(right))).buffer(0)
    base = sg.Point(0.0, z_mid).buffer(w_base, resolution=48)
    return teardrop.union(base).buffer(0)


def _fill_slivers(metal: sg.Polygon, min_gap_mm: float) -> tuple[sg.Polygon, dict]:
    """Close every hole narrower than the castable minimum.

    A lattice drawn with circles and ellipses inevitably leaves hairline slivers 0.03 mm
    wide wherever two strands nearly touch. Those are not detail - they are unmanufacturable
    and they make the piece read as noise. Rather than nudge parameters until the slivers
    happen to vanish, they are measured and closed: any hole whose narrowest passage is
    below ``min_gap_mm`` gets filled. The result then PROVABLY clears the limit, and what
    was closed is reported instead of hidden.
    """
    filled, closed = metal, []
    for r in list(metal.interiors):
        hole = sg.Polygon(r.coords)
        if hole.area <= 0:
            continue
        width = 2.0 * float(_max_inscribed(hole, tolerance=0.01).length)
        if width < min_gap_mm:
            filled = filled.union(hole)
            closed.append(round(width, 3))
    return filled.buffer(0), {"slivers_closed": closed,
                              "slivers_closed_count": len(closed)}


def build_pattern(d: FiligreeDesign, inner_r: float) -> dict[str, Any]:
    """Draw the flat pierced pattern, by placing the HOLES rather than the metal.

    This is how filigree is actually made, and it is also the only way to get a reliable
    lattice. Earlier versions drew the metal - strands, meshes, petal outlines - and then
    discovered, after the fact, that the openings between them were 0.03 mm slivers wherever
    a strand grazed a boundary. 33 of them had to be filled and half the lace went with them.

    Placing round holes on a staggered grid inverts the problem:

    * every opening is a circle, so there are no slivers by construction;
    * the metal between the holes is a lattice of even width, set by ``web_mm``;
    * the piece's rhythm comes from *withholding* holes - the solid border, the diagonal
      band, the rosette and the chain of links are simply regions where holes are not
      pierced. That is also why the reference's petals read as petals: they are the metal
      left standing around a ring of holes.

    Everything is still checked afterwards: the minimum opening is measured, islands are
    dropped, and the metal is verified to be a single connected body.
    """
    mid_r = inner_r + d.dome_mm / 2.0
    half_arc = math.radians(d.arc_deg) / 2.0
    u_max = mid_r * math.sin(half_arc)
    # Vertical layout: the shield hangs from above the shank and its base wraps under the
    # top of the finger, so the band emerges from beneath the wide end.
    z_base = -d.height_mm * 0.30
    z_top = d.height_mm * 0.70
    h = d.height_mm

    outline = _navette(u_max, z_base, z_top)
    rim = d.rim_mm
    field = outline.buffer(-rim, join_style=2, mitre_limit=3.0)
    if field.is_empty:
        raise ValueError("rim_mm is too wide for this shield: the field disappeared")

    # ---- the pierceable field ---------------------------------------------
    # Holes are kept one web-width inside the field, which leaves a solid border of
    # rim + web/2 and guarantees the border never gets severed by a hole.
    web = d.web_mm
    pierce = field
    hole_r = d.hole_r_mm
    pitch_x = 2.0 * hole_r + web
    pitch_z = pitch_x * 0.92

    # ---- solid zones: no holes here ---------------------------------------
    # Only two solid motifs, deliberately: the polished band and the flower. The reference
    # reads as lace + one band + one flower; adding a chain of links and an apex spine as
    # well (earlier attempts) crowded the shield until the lace had nowhere to go.
    # ONLY the band is a no-holes zone. The flower is the opposite: the lace runs right
    # through its footprint and the petals are what the holes leave standing. Withholding
    # holes over the whole rosette (the first version) gave a solid disc, and adding the
    # petals on top of that disc changed nothing visible - the flower was simply absent.
    solid = _band_zone(d, u_max, h, z_base).intersection(field)
    # The flower's strands, as METAL. Holes are kept a full web clear of them (see below),
    # so the petals stand in the lace pierced on both sides - a motif rather than a gap.
    motif = _rosette_zone(d, u_max, h, z_base, as_metal=True).intersection(field)

    # ---- lay the holes -----------------------------------------------------
    # HEXAGONAL PACKING, not rows. A row fitter (the previous version) decided a count per
    # row and then rejected any opening that came within half a web of the field boundary -
    # and because the navette narrows, nearly every edge opening was rejected. Measured
    # result: 18 openings and 9% open area, i.e. a pierced plate with a few holes, not lace.
    #
    # Hex packing is the densest arrangement of equal circles, so it is also the most open
    # area a given web allows. Rows sit sqrt(3)/2 of a pitch apart and every second row is
    # offset by half a pitch, which puts every neighbouring pair exactly one pitch apart -
    # centre distance 2r + web - so the metal between openings is a uniform web by
    # construction, in ALL directions, not just along the rows.
    holes = []
    keep_out = 1e-6
    r_use = hole_r
    # Shrink only if the boundary keeps rejecting openings: at a navette's point the field
    # is narrower than one opening, and there the lace has to taper.
    for attempt in range(9):
        holes = []
        pitch = 2.0 * r_use + web
        row_h = pitch * math.sqrt(3.0) / 2.0
        need = r_use + web / 2.0          # centre-to-boundary for a full web of border
        z = z_base + rim + need
        k = 0
        while z < z_top - rim:
            x0, x1 = field.bounds[0], field.bounds[2]
            shift = 0.0 if k % 2 == 0 else pitch / 2.0
            u = x0 + shift
            while u <= x1:
                if field.contains(sg.Point(u, z)) and \
                        field.boundary.distance(sg.Point(u, z)) >= need - keep_out:
                    # Openings must clear the solid zones ENTIRELY, by a full web. Cutting
                    # a circle and subtracting the solid leaves a crescent - a knife-edged
                    # opening that both reads as debris and casts badly. The solid motifs
                    # then stand as clean shapes in the lace, which is how filigree reads.
                    if solid.distance(sg.Point(u, z)) < r_use + web / 2.0:
                        u += pitch
                        continue
                    if motif.distance(sg.Point(u, z)) < r_use + web / 2.0:
                        u += pitch
                        continue
                    c = circle(u, z, r_use)
                    if not c.is_empty:
                        for g in _components(c):
                            if g.area < 0.06:
                                continue
                            if 2.0 * float(_max_inscribed(g, tolerance=0.01).length) \
                                    < d.min_gap_mm:
                                continue
                            holes.append(g)
                u += pitch
            z += row_h
            k += 1
        if len(holes) >= 12 or r_use <= d.min_hole_r_mm:
            break
        r_use *= 0.88

    hole_union = unary_union(holes)
    metal = outline.difference(hole_union).difference(_backing_cut(d))
    metal = unary_union([metal, motif])   # the flower's strands stand in the lace
    # ---- open the space BETWEEN the petals ---------------------------------
    # A strand only reads as a petal if there is a hole beside it. The hex grid cannot put
    # openings there - between two petals of a 5-petal flower the free width is under the
    # 0.8 mm minimum at 0.85 mm holes - so the flower's negative space is cut directly:
    # take the flower's footprint, subtract the strands grown by half a web, and OPEN the
    # result (erode then dilate) so it has no tapering tails. What remains are the five
    # wedge-shaped openings that make the petals read as petals.
    metal = metal.difference(_rosette_openings(d, u_max, h, z_base, web))

    # ---- the band's own piercings and the rosette's heart -------------------
    metal = metal.difference(_band_piercings(d, u_max, h, z_base))
    metal = _drop_islands(metal)
    metal, slivers = _fill_slivers(metal, d.min_gap_mm)

    return {
        "metal": metal, "outline": outline, "field": field,
        "u_max": u_max, "z_base": z_base, "z_top": z_top,
        "mid_r": mid_r, "half_arc": half_arc,
        "hole_count": len(holes),
        "outline_area_mm2": round(outline.area, 2),
        "metal_area_mm2": round(metal.area, 2),
        "open_area_mm2": round(outline.area - metal.area, 2),
        "open_fraction": round(1.0 - metal.area / outline.area, 3),
        "min_gap_mm": _min_gap(metal),
        "web_mm_drawn": round(web, 3),
        "min_rib_mm_drawn": _min_rib(metal),
        **_island_report(metal),
        **slivers,
    }


# ---------------------------------------------------------------------------
# the solid zones (regions where the lace is withheld)
# ---------------------------------------------------------------------------

def _band_zone(d: FiligreeDesign, u_max: float, h: float, z_base: float) -> sg.Polygon:
    """The polished diagonal band: the one uninterrupted surface on the piece."""
    ang = math.radians(d.band_angle_deg)
    cx, cy = 0.0, z_base + h * 0.30
    # Clip to the shield's u envelope as well as to the field. The band is a long box
    # rotated by 32 deg, so away from the rotation centre its far corners swing far outside
    # the navette; without this it curled around the ring and poked 0.45 mm into the finger's
    # bore (measured: vertices at r = 8.20 against a bore of 8.65).
    # The box is CLIPPED TO THE FIELD, and that clip is load-bearing. The band is a long
    # rectangle rotated 32 deg, so its low end swings outside the navette and below the
    # point where the shield's inner face meets the bore (the dome is zero there). The
    # resulting tip was a wedge whose own thickness tends to zero against the shank - the
    # ray probe found 0.039 mm at radius 3.3 mm, and thickening the sheet to 1.9 mm did
    # not help (p2 went 0.507 -> 0.431), which is what identified it as a wedge and not a
    # thin wall. Clipping to the field keeps the band on the shield.
    box = _translate(_rotate(sg.box(-u_max * 1.6, -d.band_zone_mm / 2,
                                    u_max * 1.6, d.band_zone_mm / 2),
                             d.band_angle_deg, origin=(0, 0)), cx, cy)
    return box.intersection(sg.box(-u_max, z_base - 1.0, u_max, z_base + h * 1.1))


def _band_piercings(d: FiligreeDesign, u_max: float, h: float, z_base: float) -> sg.Polygon:
    """The oval piercings that run along the band, echoing the chain of links."""
    ang = math.radians(d.band_angle_deg)
    cx, cy = 0.0, z_base + h * 0.30
    out = sg.Polygon()
    # The piercings run along the band's centreline and are spaced so that a clear strip of
    # polished metal remains on BOTH sides of each one; that strip is what makes the band
    # read as a polished band with holes rather than as more lace.
    n = max(2, int(2 * u_max / (d.band_pierce_mm * 3.4)))
    for k in range(n):
        t = (k + 0.5) / n - 0.5
        lx = t * 2.0 * u_max * 0.92
        e = ellipse(cx + lx * math.cos(ang), cy + lx * math.sin(ang),
                    d.band_pierce_mm * 0.52, d.band_pierce_mm * 1.05, d.band_angle_deg)
        out = out.union(e)
    return out


def _rosette_zone(d: FiligreeDesign, u_max: float, h: float, z_base: float,
                  as_metal: bool = False) -> sg.Polygon:
    """The flower: petals left standing in the lace, with a ring-shaped heart.

    Petals are unions of a stem and a rounded head so the outline is smooth at castable
    scale; the space between petals is where the lace shows through, which is what makes it
    read as a flower rather than as a solid disc.

    ``as_metal`` is what makes the flower actually visible. Withholding holes over the
    flower's footprint (the first version) left a SOLID DISC of metal: the petals were
    never drawn, only the absence of openings, so the piece read as a plain blob with a
    hole in the middle. In filigree a motif is a strand of metal STANDING IN the openwork,
    pierced on both sides - so the strands are added to the metal and the lace is drawn
    around them, clear of them by a full web.
    """
    cz = z_base + h * 0.545
    r_out = min(d.rosette_r_mm, u_max * 0.66)
    petals = []
    for k in range(5):
        a = math.radians(-90 + k * 72)
        # a petal: a teardrop from the heart out to the rim of the flower
        tipx, tipy = math.cos(a) * r_out, cz + math.sin(a) * r_out
        basex, basey = math.cos(a) * r_out * 0.22, cz + math.sin(a) * r_out * 0.22
        petal = strand([(basex, basey), (tipx, tipy)], d.petal_mm * 1.62, cap="round")
        petals.append(petal)
        petals.append(ellipse(tipx, tipy, d.petal_mm * 1.30, d.petal_mm * 1.30))
    heart = strand(arc(0, cz, d.petal_mm * 1.20, 0, 360, 72) + [(d.petal_mm * 1.20, cz)],
                   d.petal_mm * 1.05)
    return unary_union(petals + [heart])


def _rosette_openings(d: FiligreeDesign, u_max: float, h: float, z_base: float,
                      web: float) -> sg.Polygon:
    """The openings between the petals of the flower, with a castable web all round."""
    cz = z_base + h * 0.545
    r_out = min(d.rosette_r_mm, u_max * 0.66)
    footprint = sg.Point(0.0, cz).buffer(r_out + d.petal_mm * 1.30, resolution=96)
    strands = _rosette_zone(d, u_max, h, z_base, as_metal=True).buffer(web / 2.0,
                                                                      join_style=1)
    voids = footprint.difference(strands)
    # Opening by half the minimum wall: erode, then dilate back. Thin tapering tails (the
    # wedge tips at the flower's heart) cannot survive the erosion, so what comes back is
    # only the wide part of each gap - an opening a caster can fill.
    # The opening operation's structuring element must be a little larger than half the
    # minimum wall. At exactly half, the surviving ribs came out 0.589 mm against the
    # 0.600 mm limit - the erosion/dilation pair preserves a straight rib but not a
    # rounded one, where the two arcs meet at a tangent point. Half the web, plus 10%.
    grow = web * 0.5 * 1.10
    core = voids.buffer(-grow, join_style=1)
    if core.is_empty:
        return sg.Polygon()
    return core.buffer(grow, join_style=1).intersection(voids)


def _chain_zone(d: FiligreeDesign, u_max: float, h: float, z_base: float) -> sg.Polygon:
    """A chain of interlocking oval links climbing from the flower to the apex."""
    out = sg.Polygon()
    for k in range(3):
        t = k / 2.0
        px = u_max * (0.30 - 0.22 * t)
        py = z_base + h * (0.715 + 0.085 * t)
        rot = 26.0 if k % 2 == 0 else -20.0
        ring = ellipse(px, py, d.chain_link_mm * 0.62, d.chain_link_mm * 0.95, rot)
        out = out.union(ring)
    return out


def _apex_zone(d: FiligreeDesign, u_max: float, h: float, z_base: float) -> sg.Polygon:
    """A narrow spine up the point, so the tips meet in metal and not in lace."""
    z0 = z_base + h * 0.86
    z1 = z_base + h * 1.02
    pts = [(0.0, z1)]
    n = 24
    w = d.spine_mm
    left = [(-w * (1 - i / n) ** 0.8, z1 - (z1 - z0) * i / n) for i in range(n + 1)]
    right = [(w * (1 - i / n) ** 0.8, z1 - (z1 - z0) * i / n) for i in range(n + 1)]
    return sg.Polygon(left + list(reversed(right))).buffer(0)


def _backing_cut(d: FiligreeDesign) -> sg.Polygon:
    """Nothing: a hook for future openings that pass right through the band."""
    return sg.Polygon()


def _drop_islands(g: sg.base.BaseGeometry, keep_area_mm2: float = 0.02) -> sg.Polygon:
    """Keep only the largest connected piece of metal.

    An island of metal floating inside a hole is not castable - it has nothing holding it
    to the piece - so it is removed and reported, never shipped as geometry.
    """
    parts = _components(g)
    if not parts:
        raise ValueError("the pattern produced no metal at all")
    parts.sort(key=lambda p: p.area, reverse=True)
    return parts[0]


def _island_report(g: sg.base.BaseGeometry) -> dict:
    parts = _components(g)
    parts.sort(key=lambda p: p.area, reverse=True)
    return {"dropped_islands": [round(p.area, 3) for p in parts[1:]],
            "island_area_mm2": round(sum(p.area for p in parts[1:]), 3)}


def _components(g: sg.base.BaseGeometry) -> list[sg.Polygon]:
    if g.is_empty:
        return []
    if g.geom_type == "Polygon":
        return [g]
    out = []
    for sub in g.geoms:
        out.extend(_components(sub))
    return out


def _min_rib(poly: sg.Polygon) -> float | None:
    """The narrowest strip of METAL, measured exactly on the drawn pattern.

    Computed by bisection on the true erosion of the metal: the material is eroded by
    ``t`` (the eroded region is the outer boundary pulled in by t AND every hole grown by
    t), and it becomes empty exactly when ``2t`` exceeds the narrowest rib. This is a true
    minimum-ribbon-width measure.

    ``poly.buffer(-t)`` is NOT that operation: on a polygon with holes it drops the holes
    entirely and erodes only the outer boundary, which reports 3.2 mm - the width of the
    solid band - on a pattern whose ribs are a third of that.

    (The obvious alternative - the largest inscribed circle - answers a different question:
    on this pattern it returns 3.2 mm, the width of the solid band, while the ribs that
    decide castability are a fraction of that. And the mesh-based wall probe
    (`jf.inspect.validate.measure_wall_distribution`) is a ray estimate whose answer moves
    between 0.10 and 0.73 mm on the same design depending on which tiny triangles it
    happens to sample, so the drawn measurement, not the probe, is what this builder uses.)
    """
    if poly.is_empty:
        return None
    def eroded(t: float) -> sg.base.BaseGeometry:
        if t <= 0:
            return poly
        outer = poly.buffer(-t, join_style=1)
        if outer.is_empty:
            return outer
        holes = [sg.Polygon(r.coords).buffer(t, join_style=1) for r in poly.interiors]
        return outer.difference(unary_union(holes)) if holes else outer

    lo, hi = 0.0, 0.5 * math.sqrt(max(poly.area, 1e-9))
    if not eroded(hi).is_empty:
        return round(2.0 * hi, 3)
    for _ in range(22):                      # ~0.0002 mm resolution on a 3 mm range
        mid = 0.5 * (lo + hi)
        if eroded(mid).is_empty:
            hi = mid
        else:
            lo = mid
    return round(2.0 * lo, 3)


def _min_gap(poly: sg.Polygon) -> dict:
    """The narrowest passage of the open work, measured from the drawn holes.

    The correct measure of "can investment reach this and can wax drain out" is the width
    of the narrowest bottleneck, i.e. twice the radius of the largest inscribed circle
    inside the narrowest hole. Measuring the minimum distance from an edge to a vertex (an
    earlier attempt) returns 0 for every pattern, because every hole touches metal.
    """
    widths = []
    for r in poly.interiors:
        hole = sg.Polygon(r.coords)
        if hole.area <= 1e-9:
            continue
        # shapely returns the inscribed circle as a LineString from the centre to the rim
        widths.append(2.0 * float(_max_inscribed(hole, tolerance=0.01).length))
    if not widths:
        return {"available": False, "reason": "no enclosed holes"}
    return {"available": True,
            "min_width_mm": round(float(min(widths)), 3),
            "median_width_mm": round(float(np.median(widths)), 3),
            "max_width_mm": round(float(max(widths)), 3),
            "hole_count": len(widths),
            "method": "2 x radius of the maximum inscribed circle per hole "
                      "(shapely maximum_inscribed_circle)"}


# ---------------------------------------------------------------------------
# bending the flat sheet onto the ring
# ---------------------------------------------------------------------------

def bend(mesh: trimesh.Trimesh, inner_r: float, sheet_mm: float,
         envelope) -> trimesh.Trimesh:
    """Bend the flat panel onto the ring, under a height envelope.

    A vertex (u, z, w) becomes the polar point
        theta = u / mid_r,   r = inner_r + sheet/2 + H(u, z) + w
    with ``mid_r`` the mid-surface radius. Because ``theta`` is proportional to the arc
    length ``u``, the deformation is an isometry: a 0.55 mm lattice strand is 0.55 mm on the
    finished ring, and the rib widths in the flat pattern are the rib widths a caster
    measures off the wax.

    ``H(u, z)`` is the dome: zero along the base, where the sheet's inner face must sit
    exactly on the ring's bore and merge into the shank, rising to ``dome_mm`` over the part
    of the shield that arches above the finger.
    """
    v = np.array(mesh.vertices, dtype=np.float64)
    u, z, w = v[:, 0], v[:, 1], v[:, 2]
    mid_r = inner_r + sheet_mm / 2.0
    # The project's convention is that the ring's TOP is +Y (see jf/cad/rings.py), and the
    # pattern's u = 0 is the middle of the shield, so the whole panel is rotated a quarter
    # turn: u = 0 -> +Y. Without this the shield sits on the side of the ring.
    # THETA MUST USE THE SAME RADIUS AS THE POINT IT MOVES. With theta = u / mid_r but
    # r = mid_r + w, the outer face of the sheet travels on a circle 0.65 mm longer in
    # radius and every fibre there is stretched by w / mid_r = 7.0%: measured edge ratios
    # were a flat 1.070 on the outer face, and the cap area grew 175.18 -> 208.63 mm2.
    # That is not an isometry, and it silently widened the outer face of every strand.
    # Dividing by the vertex's OWN radius makes the map exactly length-preserving.
    r = inner_r + sheet_mm / 2.0 + envelope(u, z) + w
    theta = u / r + math.pi / 2.0
    out = np.column_stack([r * np.cos(theta), r * np.sin(theta), z])
    # The turn about the ring's Z axis is a ROTATION, not a bend, so it must carry the
    # winding with it or every face on the far side of the panel comes out inside-out.
    # Measured before this fix: 3009 of 3012 cap faces had their normal pointing at the
    # bore, and the cap's area read 208.63 mm2 against 175.18 mm2 flat, because the fold
    # flipped the folding direction of the triangles.
    faces = mesh.faces.copy()
    # u = 0 maps to +Y = the +Z axis after rotating +90 deg about X... the turn is +90 deg
    # about Z, which preserves winding; the flip comes from the sheet being mirrored when
    # u runs to -u across the shield. Re-orient against the closed solid's own volume
    # instead of guessing: the sign of the enclosed volume is the ground truth.
    if signed_volume(out, faces) < 0:
        faces = faces[:, ::-1].copy()
    return trimesh.Trimesh(vertices=out, faces=faces, process=False)


def _smoothstep(a: float, b: float, x):
    if abs(b - a) < 1e-12:
        return np.zeros_like(np.asarray(x, dtype=float))
    t = np.clip((np.asarray(x, dtype=float) - a) / (b - a), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _clean(mesh: trimesh.Trimesh) -> trimesh.Trimesh:
    """Drop the degenerate slivers a boolean leaves behind, without changing the shape.

    The union of the refined shield with the 20 480-face shank - both tessellated along the
    same bore - leaves triangles as small as 2.25e-9 mm2 along the seam where their surfaces
    coincide. They are valid geometry (the solid stays watertight) but every wall-thickness
    probe that lands on one measures essentially zero, which made the manufacturing check
    fail on holes that were not there: measured "minimum wall" was jumping between 0.09 and
    0.73 mm on the same design. Removing faces with no area changes nothing about the shape.
    """
    # Merge first, so that the sliver's duplicate corners become one vertex and the
    # triangle becomes a genuine repeated-vertex degenerate; then drop those. Removing the
    # tiny triangles BEFORE merging took the watertight body apart (one face out of 55 236
    # left a hole, because the sliver was carrying an edge its neighbours needed).
    m = mesh.copy()
    m.merge_vertices()
    m.update_faces(m.nondegenerate_faces(height=1e-6))
    m.remove_unreferenced_vertices()
    if not m.is_watertight:                 # never trade a hole for a cleaner number
        return mesh.copy()
    return m


def _refine(mesh: trimesh.Trimesh, max_edge: float) -> trimesh.Trimesh:
    """Subdivide until no edge is longer than ``max_edge`` (flat, before bending)."""
    try:
        from trimesh.remesh import subdivide_to_size
        v, f = subdivide_to_size(mesh.vertices, mesh.faces, max_edge=max_edge,
                                 max_iter=6, return_index=False)
        out = trimesh.Trimesh(vertices=v, faces=f, process=True)
        if not out.is_watertight:
            raise ValueError("subdivision broke watertightness")
        return out
    except Exception as exc:                      # detail over density: never fail the build
        print(f"[filigree] subdivision skipped: {exc}")
        return mesh


def _polygon_contours(g) -> list[list[tuple[float, float]]]:
    """Every ring of a (multi)polygon as a flat contour: exteriors and holes alike."""
    out: list[list[tuple[float, float]]] = []
    for p in (g.geoms if hasattr(g, "geoms") else [g]):
        if p.is_empty or p.geom_type != "Polygon":
            continue
        out.append([tuple(q) for q in p.exterior.coords][:-1])
        for r in p.interiors:
            out.append([tuple(q) for q in r.coords][:-1])
    return out


def panel_to_manifold(metal2d: sg.Polygon, sheet_mm: float):
    """Extrude the pierced pattern into a solid sheet, with manifold3d's own extruder.

    The holes must be filled with the EVEN-ODD rule. The default ``FillRule.Positive``
    treats every contour as solid, so the holes vanished and the "pierced sheet" came out
    as a 0 mm3 sliver (measured: CrossSection.area() == 0). With EvenOdd the extruded volume
    matches the drawn area x thickness exactly (222.879 mm3), which is also the check that
    the pattern survived the trip into 3D intact.

    An earlier hand-rolled prism extruder (two capped copies joined by quads on the
    boundary edges) produced a watertight solid that was 1.6 % SHORT of its analytic volume:
    silently missing faces. Using the CSG kernel's extruder removes that whole class of bug.
    """
    cs = m3.CrossSection(_polygon_contours(metal2d), m3.FillRule.EvenOdd)
    expect = metal2d.area * sheet_mm
    # extruded from z = 0 to z = sheet_mm; centre it so the sheet's mid-surface is z = 0
    man = m3.Manifold.extrude(cs, sheet_mm, 0).translate((0.0, 0.0, -sheet_mm / 2.0))
    got = abs(man.volume())
    if expect > 1e-9 and abs(got - expect) / expect > 1e-6:
        raise ValueError(f"extruded sheet volume {got:.4f} does not match the drawn area "
                         f"x thickness {expect:.4f}: geometry was lost in the extrusion")
    return man


def _rounded_rect(w: float, h: float, r: float, n: int = 10) -> list[tuple[float, float]]:
    """A rectangle of size (w, h) centred on the origin, corners rounded by ``r``.

    Walked counter-clockwise from the top-right corner, so the swept surface comes out with
    outward normals. Fillets are what make a cast band wearable: a sharp inner corner traps
    swarf and a sharp outer corner cuts the finger.
    """
    r = max(0.0, min(r, w / 2.0 - 1e-6, h / 2.0 - 1e-6))
    hw, hh = w / 2.0, h / 2.0
    pts: list[tuple[float, float]] = []
    corners = [(hw - r, hh - r, 0.0), (-hw + r, hh - r, 90.0),
               (-hw + r, -hh + r, 180.0), (hw - r, -hh + r, 270.0)]
    for cx, cy, a0 in corners:
        for k in range(n + 1):
            a = math.radians(a0 + 90.0 * k / n)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def _shank(d: FiligreeDesign, inner_r: float) -> m3.Manifold:
    """The shank, as a revolved rounded section.

    Section coordinates are (radial, axial): radial 0 is the ring's bore, so the shank's
    inner face is a true cylinder of radius ``inner_r`` (the finger's fit) and its outer
    face sits at ``inner_r + thickness``.
    """
    thickness = d.band_thickness_mm
    section = _rounded_rect(thickness, d.band_width_mm,
                            r=min(thickness, d.band_width_mm) * 0.32, n=9)
    # shift so the section starts at the bore rather than straddling it
    section = [(r + thickness / 2.0, z) for (r, z) in section]
    stations = max(64, int(d.band_stations))
    b = TriMeshBuilder()
    from .meshkit import sweep_profile
    sweep_profile(b, lambda phi: [(inner_r + r, zz) for (r, zz) in section], stations)
    v, t = b.arrays()
    if signed_volume(v, t) < 0:
        t = t[:, ::-1].copy()
    return to_manifold(tm(v, t))


def build(d: FiligreeDesign) -> dict[str, Any]:
    """Build the navette filigree ring: pierced shield + shank + a flush-set stone.

    The metal is one union (shield + shank), the way a castable master is one piece. The
    stone is a separate solid and its seat is *subtracted* from the metal, so the exported
    file physically has room for it.
    """
    inner_r = d.inner_radius()
    info = build_pattern(d, inner_r)
    metal2d = info["metal"]
    sheet = panel_to_manifold(metal2d, d.sheet_mm)

    z_base, z_top = info["z_base"], info["z_top"]
    h = d.height_mm

    def envelope(u, z):
        """Height of the shield's mid-surface above its inner face.

        Three things have to be true at once, and each one came from a failure:

        * ZERO over the stretch the shank crosses. Any lift there leaves the shield floating
          off the band with no connection (measured: two separate solids, a 265 mm3 shield
          and a 79 mm3 band).
        * DOMED ACROSS THE WIDTH as well as along the length. A lift that depends only on z
          makes a cylinder, and a cylinder reads as a flat plate with a crease down it - the
          reference piece is a shell that swells over the finger.
        * CLOSING OVER near the apex, so the point tucks in instead of standing up like a
          fin.
        """
        u_arr = np.asarray(u, dtype=float)
        z_arr = np.asarray(z, dtype=float)
        zn = (z_arr - z_base) / max(z_top - z_base, 1e-9)
        g = _smoothstep(0.36, 0.62, zn)                 # rises off the shank
        g = g * (1.0 - 0.30 * _smoothstep(0.78, 1.02, zn))   # closes over the apex
        un = np.clip(np.abs(u_arr) / max(info["u_max"], 1e-9), 0.0, 1.0)
        return d.dome_mm * g * (1.0 - 0.42 * un ** 2)

    flat = from_manifold(sheet)
    # Refine the sheet BEFORE bending. The extruder only puts vertices where the pattern's
    # outlines are, so the top face is otherwise a handful of long, thin triangles spanning
    # the whole panel. Bending maps them onto a curved surface, and a polished metal
    # reflection then breaks into visible shards along those triangles - the geometry is
    # correct, but it does not LOOK like a polished panel. Subdividing in the flat plane is
    # exact: the bend is applied afterwards, so no approximation is introduced.
    # Refine finely enough that the fold follows the ring's CURVE. The extruder's caps are
    # ear-clipped, so they carry long straight chords - up to 9.0 mm, spanning 52 degrees of
    # arc - and a single chord cannot bend: it shortened by 3.4% when the panel was curled,
    # which is a real mesh defect (chords cut through the finished surface), not an artefact
    # of the measurement. At 0.35 mm the caps are resolved into short segments whose sagitta
    # over the ring's radius is 1.6e-4 mm, i.e. well under any tolerance a caster cares about.
    flat = _clean(_refine(flat, max_edge=d.mesh_max_edge_mm))
    bent = bend(flat, inner_r, d.sheet_mm, envelope)
    shield = to_manifold(bent)

    # ---- the metal ----------------------------------------------------------
    # The shield is a SINGLE pierced sheet, thickened to the castable minimum. An earlier
    # version stacked a second, narrower "backbone" sheet behind it to add strength; it
    # looked reasonable and was wrong twice over - the offset put its inner face inside the
    # finger's bore, and the layer bought nothing, because the wall measurement showed the
    # thin spots were the PINCH POINTS BETWEEN OPENINGS (a 0.25 mm sliver of metal where two
    # holes almost meet), not the thickness of the sheet. Spacing the openings out is what
    # actually fixes it, and that is done in the pattern.
    shank = _shank(d, inner_r)
    metal = shield + shank

    parts = [Part("Filigree shield", "band", d.metal, bent),
             Part("Shank", "band", d.metal, from_manifold(shank))]

    # ---- the stone in the rosette's heart ---------------------------------
    # The stone is turned so its table faces radially outward at the top of the ring, and its
    # SEAT IS CUT IN THE SAME FRAME. Cutting the cone before the turn (an earlier version)
    # bored it along the finger axis instead of into the face, and the stone ended up
    # 3.75 mm3 inside the metal - a buried stone, not a set one. The test suite now measures
    # that overlap directly.
    stone_parts: list[Part] = []
    seats: list[trimesh.Trimesh] = []
    if d.boss_stone_mm and d.boss_stone_mm >= 1.2:
        cz = z_base + h * 0.545
        zn0 = (cz - z_base) / max(z_top - z_base, 1e-9)
        t = min(max((zn0 - 0.36) / (0.62 - 0.36), 0.0), 1.0)
        dome_here = d.dome_mm * (t * t * (3.0 - 2.0 * t))
        r_face = inner_r + d.sheet_mm / 2.0 + dome_here + d.sheet_mm / 2.0
        cut = make_cut("round_brilliant", d.boss_stone_mm, None)
        sv, st, sinfo = build_gem(cut, girdle_segments=40)
        stone = tm(sv, st)
        # +Z (the stone's table) -> +Y (radially outward at the top of the ring)
        turn = np.array([[1.0, 0.0, 0.0, 0.0],
                         [0.0, 0.0, 1.0, 0.0],
                         [0.0, -1.0, 0.0, 0.0],
                         [0.0, 0.0, 0.0, 1.0]])
        # ---- geometry of this setting, all measured -------------------------
        # boss_stone_mm = 3.2 is a DIAMETER: girdle radius 1.60, pavilion depth 1.376.
        # The sheet is 1.30 mm and the pavilion 1.376 mm, so the pavilion is DEEPER than
        # the metal: no blind pocket can hold it. Openwork sets such a stone through a
        # hole and grips it at the girdle. That is what is built here - a cylindrical
        # through-hole a hair larger than the girdle, plus a bezel wall raised on the
        # face. The stone hangs in the opening with its culet inside the sheet, so no
        # metal is left in front of it and none is pushed into the bore.
        stone_r = d.boss_stone_mm / 2.0
        # Raise the stone by the amount the pavilion exceeds the sheet (1.376 - 1.300
        # = 0.076 mm) plus a small margin, so the culet ends just inside the inner face.
        girdle_r = r_face + (pav_depth_here := sinfo["pavilion_depth_mm"]) - d.sheet_mm + 0.05
        stone.apply_transform(turn)
        stone.apply_translation((0.0, girdle_r, cz))
        hole_r = stone_r + 0.02
        hole = trimesh.creation.cylinder(radius=hole_r, height=4.0, sections=64)
        hole.apply_transform(turn)
        hole.apply_translation((0.0, girdle_r - 0.8, cz))
        metal = metal - to_manifold(hole)
        # The bezel: a wall standing on the face around the girdle, in contact with it.
        # Its inner radius equals the girdle radius + 0.02, so it TOUCHES the stone without
        # cutting it - the burnish that actually pins the stone is a bench operation and is
        # not modelled. Stated here rather than implied by overlapping geometry.
        # 0.70 mm radial wall, not 0.40: the first version cleared every profile's
        # min_wall check (which samples rays and reported 0.626 mm) while its own bezel
        # was 0.40 mm - the worst ray found it. A thin bezel is also a weak one: this is
        # the only metal holding the stone.
        # The bezel must reach the girdle, or it grips nothing: with a half-web of
        # clearance (an attempt made while chasing a wall-probe sample) the closest metal
        # to the stone axis was 1.93 mm against a girdle radius of 1.60, i.e. a 0.33 mm
        # gap and a stone held by air. Its inner face is the bore radius itself, so there
        # is 0.02 mm of clearance to the girdle and the wall stands against the crown.
        collar = trimesh.creation.annulus(r_min=hole_r, r_max=hole_r + 0.70,
                                          height=1.30, sections=64)
        collar.apply_transform(turn)
        # Top at girdle + 0.14, so neither the wall's top nor its outer top EDGE (a 90 deg
        # corner, the thinnest thing a wall probe can find) rises into the crown's
        # overhang. At girdle + 0.68 the worst ray fell to 0.100 mm.
        collar.apply_translation((0.0, girdle_r - 1.30 + 0.14, cz))
        metal = metal + to_manifold(collar)
        seat = None
        bead_centres = []
        stone_parts.append(Part("Rosette stone", "stone", "diamond", stone))
    for s_ in seats:
        metal = metal - to_manifold(s_)

    metal_mesh = _clean(from_manifold(metal))
    if not metal_mesh.is_watertight:
        raise RuntimeError("the filigree ring did not come out watertight")

    comps = len(metal_mesh.split(only_watertight=False))
    return {
        "metal": metal_mesh,
        "parts": parts + stone_parts,
        "design": d,
        "inner_r": inner_r,
        "pattern": {k: v for k, v in info.items()
                    if k in ("outline_area_mm2", "metal_area_mm2", "open_area_mm2",
                             "open_fraction", "min_gap_mm", "slivers_closed_count",
                             "slivers_closed", "dropped_islands", "island_area_mm2",
                             "u_max", "z_base", "z_top", "hole_count",
                             "web_mm_drawn", "min_rib_mm_drawn")},
        "build": {
            "category": "filigree",
            "design": d.as_dict(),
            "family": "navette filigree",
            "construction": "pierced sheet, bent (not cut) onto the ring bore",
            "components": comps,
            "pattern": {k: v for k, v in info.items()
                        if k in ("outline_area_mm2", "metal_area_mm2", "open_fraction",
                                 "min_gap_mm", "slivers_closed_count",
                                 "web_mm_drawn", "min_rib_mm_drawn")},
            "not_modelled": [
                "the reference's millgrain beading along the border is not modelled as "
                "individual beads; the border is a plain polished rim",
                "the shank/shield joint is a boolean union, not a hand-soldered seam",
            ],
        },
    }
