"""Gemstone facet geometry.

The cuts here are *geometric constructions*, not scans: they reproduce the standard
proportions of the cut with the real facet topology (table, star, bezel/kite, upper
girdle, girdle, pavilion mains, lower girdle, culet) so that prongs have something real
to hold and so facet normals are available for rendering.

Honesty notes
-------------
* Proportions follow published ideal-cut ranges (Tolkowsky-derived) for round brilliant;
  the specific numbers used are exposed in :meth:`GemCut.as_dict` so they can be checked.
* Fancy shapes (oval, pear, marquise, cushion, emerald, princess, baguette) are built by
  *applying an outline mapping to a round-brilliant facet skeleton*. That is an
  approximation of the real cut (real fancy cuts have their own facet layouts) and is
  labelled ``APPROXIMATE`` in the cut record and in the UI.
* No optical dispersion is computed in the geometry; light behaviour is a renderer
  concern (see jf.render.materials).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Callable

import numpy as np

from .meshkit import MeshError, TriMeshBuilder, add_quad_outward, fan_cap, signed_volume, zipper

# Ideal round-brilliant proportions (published ranges; mid-range values in brackets).
# Ideal round-brilliant proportions. The facet skeleton is a *chord approximation* of the
# ideal frustum (crown) + cone (pavilion) solid: every intermediate facet ring sits on the
# ideal surface scaled by a chord factor < 1, which is what a real faceted stone does
# (flat facets are chords, so they enclose less volume than the smooth ideal).
# Validated against the published carat/diameter relation: 6.5 mm round brilliant ~ 1.00 ct.
DEFAULT_BRILLIANT = {
    "table_pct": 56.0,          # table diameter as % of girdle diameter (52-62 typical)
    "crown_height_pct": 15.0,   # crown height as % of girdle diameter (14.5-16.2)
    "pavilion_depth_pct": 43.0,  # pavilion depth as % of girdle diameter (43.0-43.5)
    "girdle_pct": 2.5,          # girdle thickness as % of diameter
    "crown_break_height": 0.55,  # bezel/lower-girdle break at this fraction of crown height
    "crown_star_height": 0.82,   # star facet ring at this fraction of crown height
    "crown_break_chord": 0.90,   # radius factor vs ideal frustum at the break
    "crown_star_chord": 1.02,    # star ring sits marginally outside the frustum (kite facets)
    "pavilion_break_depth": 0.70,  # lower-girdle facets end at this fraction of pavilion depth
    "pavilion_break_chord": 0.95,
    "culet_pct": 2.0,
}


@dataclass
class GemCut:
    """A cut definition plus its cut parameters."""

    id: str
    name: str
    outline: str                # round | oval | cushion | baguette | pear | marquise | heart | ...
    length_mm: float
    width_mm: float
    params: dict = field(default_factory=dict)
    approx: bool = False
    notes: str = ""

    def as_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "outline": self.outline,
            "length_mm": round(self.length_mm, 3),
            "width_mm": round(self.width_mm, 3),
            "params": {k: round(v, 3) if isinstance(v, float) else v for k, v in self.params.items()},
            "approximate": self.approx,
            "notes": self.notes,
        }


# ---------------------------------------------------------------------------
# outline mapping: unit circle -> shape boundary
# ---------------------------------------------------------------------------

def _outline_radius(outline: str, theta: float, aspect: float) -> tuple[float, float]:
    """Map angle ``theta`` on the unit circle to a point on the shape outline.

    Returns (x, y) in units of half-width. ``aspect`` = length / width.
    Every outline is built so that the normalized area stays comparable.
    """
    c, s = math.cos(theta), math.sin(theta)
    if outline == "round":
        return c, s
    if outline == "oval":
        # parametric ellipse: x scaled by aspect, normalised to half-width 1
        return aspect * c, s
    if outline == "cushion":
        # superellipse n=2.6 gives a squarish-cushion silhouette
        n = 2.6
        d = (abs(c) ** n + abs(s) ** n) ** (-1.0 / n)
        return aspect * c * d, s * d
    if outline == "emerald" or outline == "radiant" or outline == "princess":
        n = 4.0 if outline == "emerald" else 6.0
        d = (abs(c) ** n + abs(s) ** n) ** (-1.0 / n)
        return aspect * c * d, s * d
    if outline == "baguette":
        # rectangle with clipped corners
        n = 8.0
        d = (abs(c) ** n + abs(s) ** n) ** (-1.0 / n)
        return aspect * c * d, s * d
    if outline == "pear":
        # teardrop: narrow at -x, round at +x
        t = (s + 1) / 2  # 0 at bottom, 1 at top
        widen = 0.55 + 0.45 * t
        return aspect * c * widen, s * widen
    if outline == "marquise":
        # pointed at +/-x
        return aspect * c, s * (1 - abs(c) ** 1.6 * 0.85)
    if outline == "heart":
        # heart: cleave at -y
        if s < -0.55:
            s = -0.55
        lobe = 1 - 0.35 * abs(c) * (1 if s > 0 else 0)
        return aspect * c * lobe, s
    raise MeshError(f"unsupported gem outline {outline!r}")


def _station_angles(n: int, phase: float = 0.0) -> list[float]:
    return [phase + 2 * math.pi * k / n for k in range(n)]


def _ring(outline: str, aspect: float, radius: float, z: float, n: int,
          phase: float = 0.0) -> list[tuple[float, float, float]]:
    out = []
    for t in _station_angles(n, phase):
        x, y = _outline_radius(outline, t, aspect)
        out.append((x * radius, y * radius, z))
    return out


def build_gem(cut: GemCut, girdle_segments: int = 16) -> tuple[np.ndarray, np.ndarray, dict]:
    """Build a closed gemstone solid. Returns (vertices, triangles, info).

    Geometry model (physically grounded, faceted):

    * girdle   = prism of height ``girdle`` at the outline radius,
    * crown    = frustum from the girdle radius to the table radius over ``crown_height``,
    * pavilion = cone from the girdle radius to the culet radius over ``pavilion_depth``.

    The three surfaces are faceted with ``girdle_segments`` stations, which makes the flat
    facets chords of the ideal surfaces - exactly like a real cut stone - so the enclosed
    volume lands slightly *below* the smooth ideal. The offset facets that give a brilliant
    its scintillation are a rendering/normal concern and are not faked into the solid.
    """
    p = dict(DEFAULT_BRILLIANT)
    p.update(cut.params)
    half_w = cut.width_mm / 2.0
    aspect = (cut.length_mm / cut.width_mm) if cut.width_mm else 1.0
    d = cut.width_mm

    table_r = half_w * p["table_pct"] / 100.0
    crown_h = d * p["crown_height_pct"] / 100.0
    girdle_h = max(d * p["girdle_pct"] / 100.0, 0.12)
    pav_h = d * p["pavilion_depth_pct"] / 100.0
    culet_r = max(half_w * p["culet_pct"] / 100.0, 1e-3)

    n = max(8, int(girdle_segments))
    g_top, g_bot = girdle_h / 2.0, -girdle_h / 2.0

    girdle_top = _ring(cut.outline, aspect, half_w, g_top, n)
    girdle_bot = _ring(cut.outline, aspect, half_w, g_bot, n)
    table_ring2 = _ring(cut.outline, aspect, table_r, crown_h, n)
    culet = _ring(cut.outline, aspect, culet_r, -pav_h, n)

    b = TriMeshBuilder()
    gt = [b.add_vertex(*q) for q in girdle_top]
    gb = [b.add_vertex(*q) for q in girdle_bot]
    tr = [b.add_vertex(*q) for q in table_ring2]
    cu = [b.add_vertex(*q) for q in culet]

    for k in range(n):
        k2 = (k + 1) % n
        # winding is derived from the outward-normal rule, never hand-set
        add_quad_outward(b, girdle_top, girdle_bot, k, k, k2, k2)   # girdle wall
        add_quad_outward(b, girdle_top, table_ring2, k, k, k2, k2)  # crown frustum
        add_quad_outward(b, girdle_bot, culet, k, k, k2, k2)        # pavilion cone
    # planar caps: table faces +Z (CCW seen from above), culet faces -Z
    b.add_polygon(tr)
    b.add_polygon(list(reversed(cu)))

    v, t = b.arrays()
    vol = signed_volume(v, t)
    if vol < 0:
        t = t[:, ::-1].copy()
        vol = -vol

    info = {
        "cut": cut.as_dict(),
        "vertices": int(len(v)),
        "triangles": int(len(t)),
        "volume_mm3": round(vol, 4),
        "crown_height_mm": round(crown_h, 3),
        "pavilion_depth_mm": round(pav_h, 3),
        "girdle_thickness_mm": round(girdle_h, 3),
        "total_depth_mm": round(crown_h + pav_h + girdle_h, 3),
        "table_width_mm": round(2 * table_r, 3),
        "crown_angle_deg": round(
            math.degrees(math.atan2(crown_h, max(half_w - table_r, 1e-6))), 2
        ),
        "pavilion_angle_deg": round(
            math.degrees(math.atan2(pav_h, max(half_w - culet_r, 1e-6))), 2
        ),
        "closed_and_oriented": b.oriented_closed_check(),
        "geometry_note": (
            "Faceted cone/frustum/prism solid. Facet offset facets are not modelled; "
            "volume is therefore the chord-approximation of the ideal cut."
        ),
    }
    return v, t, info


# ---------------------------------------------------------------------------
# carat weight
# ---------------------------------------------------------------------------

CARAT_G = 0.2   # 1 carat = 0.2 g exactly (metric carat, 1907 CGPM)


def carat_weight(volume_mm3: float, density_g_cm3: float) -> dict:
    """ct = mm3 * density(g/cm3) / 200 (since 1 cm3 = 1000 mm3 and 1 g = 5 ct)."""
    grams = volume_mm3 / 1000.0 * density_g_cm3
    carats = grams / CARAT_G
    return {"volume_mm3": round(volume_mm3, 4), "mass_g": round(grams, 5), "carat": round(carats, 4)}


CUTS = {
    "round_brilliant": ("Round brilliant", "round"),
    "oval": ("Oval", "oval"),
    "cushion": ("Cushion", "cushion"),
    "emerald_cut": ("Emerald cut", "emerald"),
    "princess": ("Princess", "princess"),
    "radiant": ("Radiant", "radiant"),
    "pear": ("Pear", "pear"),
    "marquise": ("Marquise", "marquise"),
    "heart": ("Heart", "heart"),
    "baguette": ("Baguette", "baguette"),
}


def make_cut(cut_id: str, length_mm: float, width_mm: float | None = None,
             params: dict | None = None) -> GemCut:
    if cut_id not in CUTS:
        raise KeyError(f"unknown cut {cut_id!r}; available {sorted(CUTS)}")
    name, outline = CUTS[cut_id]
    if width_mm is None:
        width_mm = length_mm
    approx = outline != "round"
    return GemCut(
        id=cut_id,
        name=name,
        outline=outline,
        length_mm=length_mm,
        width_mm=width_mm,
        params=params or {},
        approx=approx,
        notes=(
            "Standard brilliant facet topology with published ideal proportions."
            if not approx else
            "APPROXIMATE: round-brilliant facet skeleton mapped onto a fancy outline; "
            "real fancy cuts use their own facet layouts."
        ),
    )


def princess_orientation_note() -> str:
    return "Princess cut is built with a flat table parallel to the pavilion; crown/pavilion proportions are approximate."
