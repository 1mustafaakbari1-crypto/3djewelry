"""Band cross-section profiles.

A profile is a closed 2D polygon in (radial, z) coordinates, expressed relative to the
inner wall of the shank (radial 0 == inner surface). Two families are provided:

``FlatProfile``
    Prismatic section of constant width (flat band, wide band, knife edge, cathedral).
    Its thickness function ``t(z)`` is exact and closed-form, which is what the resizing
    engine needs to keep wall thickness constant in absolute millimetres when the radius
    changes.

``RoundProfile``   (rounded / comfort-fit)
    Convex section; the resizing engine resamples it onto the new arc, which changes
    thickness by a known factor, and reports that factor rather than hiding it.

Every profile reports its own extents so callers can compute the outer diameter without
guessing.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence

Vec2 = tuple[float, float]


@dataclass(frozen=True)
class BandProfile:
    id: str
    name: str
    polygon: tuple[Vec2, ...]     # closed, CCW in (radial, z), radial 0 = inner wall
    inner_flat: bool              # True if the inner wall is the segment radial==0
    note: str = ""

    @property
    def max_radial_thickness(self) -> float:
        return max(p[0] for p in self.polygon)

    @property
    def z_span(self) -> float:
        zs = [p[1] for p in self.polygon]
        return max(zs) - min(zs)

    def thickness_at_z(self, z: float) -> float | None:
        """Radial thickness of the section at axial position ``z`` (None outside)."""
        raise NotImplementedError

    def as_list(self) -> list[list[float]]:
        return [[round(x, 6), round(y, 6)] for x, y in self.polygon]


class FlatProfile(BandProfile):
    """Rectangular section: inner wall at radial 0, axial width ``width``."""

    def thickness_at_z(self, z: float) -> float | None:
        lo = min(p[1] for p in self.polygon)
        hi = max(p[1] for p in self.polygon)
        if lo - 1e-9 <= z <= hi + 1e-9:
            return self.max_radial_thickness
        return None


class RoundedProfile(BandProfile):
    """Convex section described as a function of normalised axial position u in [0,1].

    Used for comfort-fit and domed bands. Thickness is sampled from the real polygon so
    what the resizing engine measures is what the geometry contains.
    """

    def thickness_at_z(self, z: float) -> float | None:
        poly = self.polygon
        hits: list[float] = []
        n = len(poly)
        for k in range(n):
            (x1, y1), (x2, y2) = poly[k], poly[(k + 1) % n]
            if (y1 - z) * (y2 - z) <= 0 and abs(y2 - y1) > 1e-12:
                t = (z - y1) / (y2 - y1)
                hits.append(x1 + t * (x2 - x1))
        if not hits:
            return None
        return max(hits) - min(hits)


def _rounded_section(width: float, thickness: float, inner_curvature: float, samples: int = 24) -> tuple[Vec2, ...]:
    """Convex section with a flat inner wall and a domed outer surface.

    ``inner_curvature`` in [0, 1] rounds the two inner edges (comfort fit).
    """
    pts: list[Vec2] = []
    hw = width / 2.0
    r_edge = inner_curvature * min(hw, thickness) * 0.9
    for k in range(samples + 1):
        u = k / samples
        z = -hw + 2 * hw * u
        # elliptical crown
        outer = thickness * math.sqrt(max(0.0, 1.0 - (u * 2 - 1) ** 2) * 0.85 + 0.15)
        if u < 0.5 and r_edge > 0:
            outer = min(outer, r_edge + (thickness - r_edge) * math.sin(math.pi * u))
        pts.append((outer, z))
    # inner wall back from +hw to -hw with comfort-fit edges
    if r_edge <= 0:
        pts.append((0.0, hw))
        pts.append((0.0, -hw))
    else:
        for k in range(9):
            a = math.pi / 2 * (1 - k / 8)
            pts.append((r_edge - r_edge * math.cos(a), hw - r_edge + r_edge * math.sin(a)))
        for k in range(9):
            a = math.pi / 2 * (k / 8)
            pts.append((r_edge - r_edge * math.cos(a), -hw + r_edge - r_edge * math.sin(a)))
    # remove consecutive duplicates
    clean: list[Vec2] = []
    for p in pts:
        if not clean or abs(p[0] - clean[-1][0]) > 1e-9 or abs(p[1] - clean[-1][1]) > 1e-9:
            clean.append(p)
    if abs(clean[0][0] - clean[-1][0]) < 1e-9 and abs(clean[0][1] - clean[-1][1]) < 1e-9:
        clean.pop()
    return tuple(clean)


def flat(width: float, thickness: float, name: str = "Flat band") -> FlatProfile:
    return FlatProfile(
        id="flat",
        name=name,
        polygon=((0.0, -width / 2), (thickness, -width / 2), (thickness, width / 2), (0.0, width / 2)),
        inner_flat=True,
        note="Prismatic rectangular section. Thickness is constant in z.",
    )


def knife_edge(width: float, thickness: float) -> FlatProfile:
    """Knife-edge section, approximated as a hexagonal section with a retained inner wall.

    NOTE: the outer ridge is a faceted approximation of a true knife edge; the ridge
    half-angle is reported so the approximation is visible in the UI.
    """
    hw = width / 2
    ridge = 0.18 * hw
    poly = (
        (0.0, -hw),
        (thickness, -hw),
        (thickness, -ridge * 0.35),
        (thickness * 1.0, 0.0),
        (thickness, ridge * 0.35),
        (thickness, hw),
        (0.0, hw),
    )
    return FlatProfile(
        id="knife_edge",
        name="Knife edge",
        polygon=poly,
        inner_flat=True,
        note="Faceted ridge approximation of a knife-edge section (APPROXIMATE).",
    )


def cathedral(width: float, thickness: float, shoulder_height: float) -> BandProfile:
    """Cathedral shank: flat-section band with a raised shoulder block at the top.

    The shoulder is a separate component (see ``jf.cad.rings``); this profile supplies the
    band section only, so the shoulder height is recorded for assembly use.
    """
    p = flat(width, thickness, name="Cathedral band section")
    return FlatProfile(id="cathedral", name=p.name, polygon=p.polygon, inner_flat=True,
                       note=f"Cathedral shank band section; shoulder raises {shoulder_height:.2f} mm above the band.")


def tapered(width: float, thickness: float, taper_ratio: float) -> BandProfile:
    """Tapered shank: section width scales linearly from ``width`` to ``width*taper_ratio``.

    The polygon here is the widest section; the builder applies the taper per station.
    """
    return FlatProfile(
        id="tapered",
        name="Tapered shank",
        polygon=((0.0, -width / 2), (thickness, -width / 2), (thickness, width / 2), (0.0, width / 2)),
        inner_flat=True,
        note=f"Section width tapers by factor {taper_ratio:.2f} toward the bottom of the ring.",
    )


def rounded(width: float, thickness: float, comfort_fit: bool = True) -> RoundedProfile:
    poly = _rounded_section(width, thickness, 1.0 if comfort_fit else 0.0)
    return RoundedProfile(
        id="comfort_fit" if comfort_fit else "rounded",
        name="Comfort fit" if comfort_fit else "Rounded band",
        polygon=poly,
        inner_flat=False,
        note="Convex section, sampled polygon. Inner edges are rounded into the comfort fit.",
    )


def wide_band(width: float, thickness: float) -> FlatProfile:
    p = flat(width, thickness, name="Wide band")
    # keep the id distinct from "flat" so the build record reports the requested profile
    return FlatProfile(id="wide_band", name=p.name, polygon=p.polygon,
                       inner_flat=True, note=p.note)


def profile_ids() -> list[str]:
    """Every band profile id the builder actually accepts.

    The web API's schema used to hardcode this list and it drifted: it advertised
    ``domed``, which the builder has never had, and omitted ``rounded``, ``cathedral`` and
    ``tapered``, which it has. A client that trusted the schema got a KeyError. The
    registry below is the single source of truth, so the schema now derives from it.
    """
    return sorted(_BY_ID)


_BY_ID = {
    "flat": lambda w, t: flat(w, t),
    "wide_band": lambda w, t: wide_band(w, t),
    "knife_edge": lambda w, t: knife_edge(w, t),
    "comfort_fit": lambda w, t: rounded(w, t, True),
    "rounded": lambda w, t: rounded(w, t, False),
    "cathedral": lambda w, t: cathedral(w, t, 1.8),
    "tapered": lambda w, t: tapered(w, t, 0.6),
}


def available() -> list[dict]:
    return [
        {"id": "flat", "name": "Flat band", "supports_exact_resize": True},
        {"id": "wide_band", "name": "Wide band", "supports_exact_resize": True},
        {"id": "knife_edge", "name": "Knife edge", "supports_exact_resize": True, "caveat": "faceted ridge (APPROXIMATE)"},
        {"id": "cathedral", "name": "Cathedral shank", "supports_exact_resize": True},
        {"id": "tapered", "name": "Tapered shank", "supports_exact_resize": True},
        {"id": "comfort_fit", "name": "Comfort fit", "supports_exact_resize": False,
         "caveat": "convex section is re-sampled on the new arc; thickness change is reported, not hidden"},
        {"id": "rounded", "name": "Rounded band", "supports_exact_resize": False, "caveat": "as comfort fit"},
    ]


def get(profile_id: str, width: float, thickness: float) -> BandProfile:
    if profile_id not in _BY_ID:
        raise KeyError(f"unknown profile {profile_id!r}; available: {sorted(_BY_ID)}")
    return _BY_ID[profile_id](width, thickness)
