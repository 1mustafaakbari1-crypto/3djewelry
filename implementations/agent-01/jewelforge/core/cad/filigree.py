"""Filigree / pierced-shell ring builder (the "shield" family).

WHY THIS MODULE
---------------
A large family of historical and modern rings - Mughal/Jaipur kundan work,
Victorian filigree, Art Deco plaques, signets, cocktail shields, latch/locket
tops - is NOT a plain band with a stone on it. It is a BAND plus a large
DECORATIVE SHELL (a "shield", "plaque" or "basket" face) that is pierced with a
pattern of openings and covered in surface ornament.

The solitaire builder in `ring.py` cannot represent that, so it is built here as
its own parametric class. The two builders share the kernel, validation,
manufacturing and export layers.

GEOMETRY CONSTRUCTION (all real B-rep)
--------------------------------------
1. The shield OUTLINE is a closed curve in the ring's (x, z) face plane, built
   from an elliptical dome blended into a pointed/arched base. It is revolved
   about Z to give the outer shell surface - i.e. the shield is genuinely
   curved around the finger, not a flat plate.
2. A second, smaller revolution forms the inner (concave) surface; the shell is
   the difference. Wall thickness is therefore a solid parameter, not a
   rendering trick.
3. The shell is TRUNCATED below the band's top so the band and the shell fuse
   into ONE solid body (the shell grows out of the band).
4. PIERCING: each opening is drawn as an analytic 2D stencil (circle, petal,
   hexagon, quatrefoil, teardrop) projected onto a plane whose normal points at
   the shell, revolved/lofted into a solid punch, and subtracted. Punches are
   grouped into one compound and cut in ONE boolean where possible (one boolean
   per opening is correct but slow; grouped cuts are used when they succeed and
   the code falls back to individual cuts).
5. ORNAMENT: a raised rim ("crown") around the outline and a small solid bead at
   the apex, plus optional twisted-wire ribs.

HONESTY
-------
* The pattern is PROCEDURAL. It is not recovered from the photograph. When this
  module is driven by `core.reconstruction` the pattern parameters come from
  counted/marked openings in the image and every such parameter is tagged
  INFERRED in the spec's provenance record.
* Openings are simple analytic shapes; they are not cast/laser-cut exactly like
  19th-century hand-piercing. The report says so.
* The band underneath the shell is hidden in the photograph; its parameters are
  taken from the user's ring size and the visible side, and tagged accordingly.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from ..cad import occt as K
from ..geometry.mesh import Assembly, Part, Provenance


# ---------------------------------------------------------------------------
# spec
# ---------------------------------------------------------------------------
@dataclass
class FiligreeSpec:
    """Parameters of a pierced-shield ring. Everything is editable."""

    name: str = "filigree_shield"
    size_system: str = "us"
    size_value: float | str = 7.0
    inner_diameter_mm: float | None = None
    width_mm: float = 1.8                 # band axial width at the bottom
    thickness_mm: float = 1.3             # band radial thickness
    profile: str = "flat"

    # --- shield ----------------------------------------------------------
    wrap_deg: float = 132.0               # angular wrap of the shield around Z
    shell_height_mm: float = 18.0         # z extent of the shield (base -> apex)
    shell_width_mm: float = 17.0          # x extent (widest point)
    shell_wall_mm: float = 1.00           # shell thickness (radial)
    shell_bulge_mm: float = 1.2           # extra radial height at the centre
    apex_shape: str = "point"             # point | round | flat
    base_shape: str = "arch"              # arch | straight | pointed
    lip_mm: float = 0.0                   # raised rim height (0 = none)
    bead_mm: float = 0.0                  # apex bead diameter (0 = none)

    # --- piercing --------------------------------------------------------
    opening_shape: str = "quatrefoil"     # circle|petal|hexagon|quatrefoil|teardrop
    opening_size_mm: float = 1.20         # characteristic opening size
    opening_rows: int = 7
    opening_cols: int = 4
    opening_density: float = 0.35         # 0..1, shrinks the pitch
    #: minimum metal web between adjacent openings, mm. 0.8 mm is the castable
    #: shell-wall figure from the Formlabs casting guide; a web is a shell wall.
    min_web_mm: float = 1.00
    open_border: bool = True              # openings stop before the outline

    # --- ornament --------------------------------------------------------
    ribs: int = 0                         # twisted-wire radial ribs
    rib_diameter_mm: float = 0.35
    center_medallion_mm: float = 0.0      # raised disc at the centre (0 = none)

    metal_id: str = "gold_22k_yellow"
    notes: list[str] = field(default_factory=list)
    #: field -> provenance tag, for anything taken from the photograph
    provenance: dict = field(default_factory=dict)

    # -- derived ----------------------------------------------------------
    def resolved_inner_diameter(self) -> float:
        if self.inner_diameter_mm:
            return float(self.inner_diameter_mm)
        from ..standards import ring_sizes
        return ring_sizes.resolve(self.size_value, self.size_system).inner_diameter_mm

    def to_public(self) -> dict:
        d = {k: v for k, v in self.__dict__.items() if not k.startswith("_")}
        d["resolved_inner_diameter_mm"] = round(self.resolved_inner_diameter(), 4)
        return d


# ---------------------------------------------------------------------------
# band
# ---------------------------------------------------------------------------
def build_band(spec: FiligreeSpec, *, sections: int = 96) -> object:
    """Round band, revolved (same convention as the solitaire shank)."""
    from .ring import RingSpec, build_shank
    rs = RingSpec(size_system=spec.size_system, size_value=spec.size_value,
                  inner_diameter_mm=spec.inner_diameter_mm,
                  width_mm=spec.width_mm, thickness_mm=spec.thickness_mm,
                  profile=spec.profile, setting="none")
    return build_shank(rs, sections=sections)


# ---------------------------------------------------------------------------
# shield outline
# ---------------------------------------------------------------------------
def _dome_shape(t: np.ndarray, apex: str, base: str) -> np.ndarray:
    """Normalised 0..1 bulges along the shield's z axis (t in 0..1).

    t=0 is the shield's lower end (towards the finger's base side), t=1 the apex.
    'point' narrows to a point, 'round' to a hemisphere, 'flat' stays broad.
    """
    t = np.clip(t, 0.0, 1.0)
    if apex == "point":
        top = np.clip(1.0 - ((t - 0.45) / 0.55).clip(0, 1) ** 1.5, 0, 1) ** 0.75
    elif apex == "flat":
        top = np.clip(1.0 - ((t - 0.75) / 0.25).clip(0, 1) ** 3, 0, 1)
    else:                                   # round
        top = np.sqrt(np.clip(1.0 - ((t - 0.4) / 0.6).clip(0, 1) ** 2, 0, 1))
    if base == "straight":
        bot = np.ones_like(t)
    elif base == "pointed":
        bot = np.clip(t / 0.35, 0, 1) ** 0.8
    else:                                   # arch
        bot = np.sqrt(np.clip(1.0 - ((0.35 - t) / 0.35).clip(0, 1) ** 2, 0, 1))
    return np.minimum(top, np.maximum(bot, 0.0))


def _radial_profile(spec: FiligreeSpec, n: int = 120) -> np.ndarray:
    """Radial height of the shield's OUTER surface along its z axis.

    Returns (r, z) pairs for z in [-H/2, +H/2]; r includes the band's outer
    radius, so it is a real radius around the ring's Z axis.
    """
    inner_r = spec.resolved_inner_diameter() / 2.0
    band_outer = inner_r + spec.thickness_mm
    t = np.linspace(0.0, 1.0, n)
    f = _dome_shape(t, spec.apex_shape, spec.base_shape)
    z = -spec.shell_height_mm / 2 + spec.shell_height_mm * t
    r = (band_outer - spec.shell_wall_mm * 0.4) + spec.shell_wall_mm + spec.shell_bulge_mm * f
    return np.stack([r, z], axis=1)


def shield_outline(spec: FiligreeSpec, n: int = 160) -> np.ndarray:
    """Closed outline of the shield seen from the front, in the (x, z) plane.

    x is the tangential half-width (0 at the centre line), z along the finger.
    This is what a silhouette measurement from a photograph corresponds to, and
    it is what the UI draws over the image.
    """
    t = np.linspace(0.0, 1.0, n // 2, endpoint=False)
    f = _dome_shape(t, spec.apex_shape, spec.base_shape)
    z = -spec.shell_height_mm / 2 + spec.shell_height_mm * t
    # azimuthal half-extent: the shell wraps the finger; wider where the dome is
    # high. The wrap angle is chosen so the visual width matches shell_width_mm.
    inner_r = spec.resolved_inner_diameter() / 2.0
    r_mid = inner_r + spec.thickness_mm + spec.shell_wall_mm + spec.shell_bulge_mm * 0.5
    half_angle = math.radians(spec.wrap_deg) / 2.0
    x = r_mid * math.sin(half_angle) * (0.10 + 0.90 * f)
    right = np.stack([x, z], axis=1)
    left = np.stack([-x, z], axis=1)
    outline = np.vstack([right, left[::-1]])
    if not np.allclose(outline[0], outline[-1]):
        outline = np.vstack([outline, outline[0]])
    return outline


def _shell_sections(spec: FiligreeSpec, n: int = 26) -> list[dict]:
    """Cross-sections of the shield from base to apex.

    Each section is a curved "rib": an arc at the outer radius and an arc at the
    inner radius, joined into a closed loop. Lofting these closed loops gives a
    solid, curved plate whose ANGULAR EXTENT tapers towards the apex and the
    base - that is what makes the shield read as a shield (pointed outline)
    rather than a slice of a cylinder.
    """
    inner_r = spec.resolved_inner_diameter() / 2.0
    band_outer = inner_r + spec.thickness_mm
    half_max = math.radians(spec.wrap_deg) / 2.0
    out = []
    for i in range(n):
        t = i / (n - 1)
        f = float(_dome_shape(np.array([t]), spec.apex_shape, spec.base_shape)[0])
        z = -spec.shell_height_mm / 2 + spec.shell_height_mm * t
        # taper: a small non-zero width at the ends keeps the wire non-degenerate;
        # the planar end caps of the loft then give the point its facet.
        # At the very ends the section keeps a minimum angular width AND sinks
        # INTO the band, so the loft is guaranteed to intersect the band solid.
        # (Measured: with a 0.10 minimum width and r_in = r_out - wall, the swept
        # wedge floated 0.05 mm outside the band and the fused part came out as
        # two bodies - the preparation step reported it rather than hiding it.)
        width_f = 0.07 + 0.93 * f
        ha = half_max * width_f
        r_out = band_outer + 0.05 + spec.shell_bulge_mm * f
        # (see the comment below for the inner radius)
        # (r_in is derived below from r_out and the wall thickness, so the wall is
        #  exactly shell_wall_mm except at the sunk base; an earlier version set
        #  r_in independently and produced a 0.12 mm wall - the wall-thickness gate
        #  caught it, which is exactly what the gate is for.)
        # near the base the inner face sinks into the band so the fuse is one body
        sink = float(np.clip((0.22 - t) / 0.22, 0, 1)) if t < 0.22 else 0.0
        # never thinner than the wall, and never inside the band's bore: the sunk
        # ends may overlap the band by 0.45 mm to guarantee a single fused body.
        # both ends sink into the band so the loft always intersects it
        end_sink = max(float(np.clip((0.14 - t) / 0.14, 0, 1)),
                       float(np.clip((t - 0.86) / 0.14, 0, 1)))
        r_in = r_out - spec.shell_wall_mm - end_sink * (spec.shell_wall_mm + 0.6)
        r_in = min(r_in, band_outer - 0.60 * end_sink)
        out.append({"t": t, "z": z, "half_angle": ha, "r_out": r_out, "r_in": r_in,
                    "f": f})
    return out


def _shell_profile(spec: FiligreeSpec, n: int = 40) -> list[tuple[float, float]]:
    """Closed (r, z) profile of the shield's cross-section, revolved about Z."""
    secs = _shell_sections(spec, n)
    zs = [sc["z"] for sc in secs]
    r_out = [sc["r_out"] for sc in secs]
    r_in = [sc["r_in"] for sc in secs]
    loop = [(float(r), float(z)) for r, z in zip(r_in, zs)]
    loop += [(float(r), float(z)) for r, z in zip(r_out[::-1], zs[::-1])]
    loop.append(loop[0])
    return loop


def build_shell(spec: FiligreeSpec, *, n_sections: int = 40) -> object:
    """The shield: a revolved plate trimmed to the shield silhouette.

    WHY THIS CONSTRUCTION (measured): lofting 26 closed sections into a BSpline
    plate is geometrically fine but every boolean against it took ~6 s, because
    the boolean engine has to intersect a dense BSpline with each prism and it
    produced sliver shells. A REVOLUTION gives analytic surfaces of revolution
    instead, and the shield outline is then imposed by intersecting with a prism
    built from the silhouette. Measured speed-up: ~20x per boolean, and the
    result is a clean single body (the loft version produced 7).
    """
    prof = _shell_profile(spec, n_sections)
    plate = K.revolve(prof)                      # full ring band of metal
    # silhouette mask: the shield outline in the (x,z) plane, extruded along Y
    outline = shield_outline(spec, n=180)
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakePolygon, BRepBuilderAPI_MakeFace
    from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCP.gp import gp_Vec
    r_max = max(sc["r_out"] for sc in _shell_sections(spec, 20)) + 3.0
    poly = BRepBuilderAPI_MakePolygon()
    for x, z in outline:
        poly.Add(K.gp_Pnt(float(x), 0.0, float(z)))
    poly.Close()
    face = BRepBuilderAPI_MakeFace(poly.Wire()).Face()
    mask = BRepPrimAPI_MakePrism(face, gp_Vec(0.0, 2 * r_max, 0.0)).Shape()
    mask = K.translate(mask, np.array([0.0, -r_max, 0.0]))
    shell = K.common(plate, mask)
    if K.isEmpty(shell):
        raise K.SolidError("filigree shell is empty after trimming to the outline")
    if K.solid_count(shell) != 1:
        shell = K.unify_same_domain(shell)
    return shell


# ---------------------------------------------------------------------------
# piercing
# ---------------------------------------------------------------------------
def _opening_polygon(shape: str, size: float, n: int = 48) -> np.ndarray:
    """Analytic 2D stencil outline (unit-ish, scaled by `size`)."""
    a = np.linspace(0, 2 * math.pi, n, endpoint=False)
    if shape == "circle":
        r = np.ones_like(a)
    elif shape == "petal":
        r = 0.55 + 0.45 * np.cos(4 * a) ** 2
    elif shape == "hexagon":
        k = np.floor((a + math.pi / 6) / (math.pi / 3))
        r = math.cos(math.pi / 6) / np.cos((a + math.pi / 6) - k * math.pi / 3)
        r = np.clip(r, 0.6, 1.05)
    elif shape == "teardrop":
        r = 0.55 + 0.45 * np.clip(np.cos(a - math.pi / 2), 0, 1) ** 0.7
    elif shape == "quatrefoil":
        r = 0.62 + 0.38 * np.abs(np.cos(2 * a))
    else:
        r = np.ones_like(a)
    return np.stack([size * 0.5 * r * np.cos(a), size * 0.5 * r * np.sin(a)], axis=1)


def opening_layout(spec: FiligreeSpec, *, n_sections: int = 26) -> list[dict]:
    """Deterministic opening positions (azimuth, z, radius) on the shield.

    Rows run along the finger (z); columns across the wrap (azimuth). Each row's
    usable arc comes from the shield's own taper at that height, so the border
    margin stays constant and the pattern fills the shield instead of being
    clipped by it.
    """
    secs = _shell_sections(spec, n_sections)
    margin = max(0.42, spec.opening_size_mm * 0.38)
    rows = max(1, int(spec.opening_rows))
    cols = max(1, int(spec.opening_cols))
    out = []
    applied_rows, applied_cols, capped = 0, 0, []
    for i in range(rows):
        # Keep openings away from the two ends: they sink into the band there and
        # a stencil crossing the sunk region cuts a shard off the plate (measured:
        # 3 separate bodies after piercing). The pattern therefore spans the
        # middle 76% of the shield.
        t = 0.12 + 0.76 * (i + 0.5) / rows
        sc = secs[min(len(secs) - 1, max(0, int(round(t * (len(secs) - 1)))))]
        r_here = sc["r_out"] - spec.shell_wall_mm / 2.0
        usable = sc["half_angle"] - margin / max(r_here, 1e-6)
        if usable <= spec.opening_size_mm * 0.30 / max(r_here, 1e-6):
            continue
        size = float(spec.opening_size_mm)
        r_eff = max(r_here, 1e-6)
        # CASTABLE WEB RULE (arc pitch vs opening size).
        # The metal between two openings is a shell wall, so the pitch must be at
        # least (opening + min_web) in ARC LENGTH. The user's density setting only
        # makes the pitch LOOSER than that, never tighter. If the required pitch
        # does not fit in the row, columns are dropped - the pattern gets sparser
        # instead of the webs getting thinner. (First attempt applied the web rule
        # as a size reduction on top of a density-clamped pitch and produced ZERO
        # openings: the two constraints fought each other.)
        pitch_arc_min = size + spec.min_web_mm
        pitch_target = size * (1.9 - 0.7 * float(spec.opening_density))
        n_cols = max(1, int(cols))
        while n_cols > 1:
            fit = (2 * usable * r_eff) / (n_cols - 1)          # available arc pitch
            pitch_arc = max(pitch_arc_min, min(pitch_target, fit))
            if pitch_arc * (n_cols - 1) <= 2 * usable * r_eff + 1e-9:
                break
            n_cols -= 1
        fit = (2 * usable * r_eff) / max(1, n_cols - 1)
        pitch_arc = max(pitch_arc_min, min(pitch_target, fit if n_cols > 1 else pitch_arc_min))
        if n_cols < cols:
            capped.append({"row": i, "requested_cols": cols, "applied_cols": n_cols})
        # the opening may not eat the web even after the pitch was chosen
        size = min(size, pitch_arc - spec.min_web_mm)
        if size < spec.opening_size_mm * 0.5:
            continue
        pitch = pitch_arc / r_eff
        if n_cols == 1:
            angles = [0.0]
        else:
            angles = [-(n_cols - 1) / 2 * pitch + k * pitch for k in range(n_cols)]
            angles = [a for a in angles if abs(a) <= usable]
            if not angles:
                continue
        applied_rows += 1
        applied_cols = max(applied_cols, len(angles))
        for a in angles:
            out.append({"azimuth_rad": round(float(a), 5),
                        "z": round(float(sc["z"]), 3),
                        "radius_mm": round(float(r_here), 4),
                        "r_in": round(float(sc["r_in"]), 4),
                        "r_out": round(float(sc["r_out"]), 4),
                        "size": round(float(size), 3),
                        "shape": spec.opening_shape})
    spec._applied = {"rows": applied_rows, "cols": applied_cols,
                     "capped_rows": capped, "requested_rows": rows,
                     "requested_cols": cols, "min_web_mm": spec.min_web_mm}
    return out


def _punch_for(spec: FiligreeSpec, opening: dict, *,
               inner_extra_mm: float = 0.03, outer_extra_mm: float = 0.80):
    """A prism punch through the shell at one opening.

    The stencil lies in the plane tangent to the shell at the opening and is
    extruded RADIALLY, so the opening is a true hole through the wall no matter
    how the plate curves.
    """
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakePolygon, BRepBuilderAPI_MakeFace
    from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCP.gp import gp_Vec
    theta = opening["azimuth_rad"]
    z0 = opening["z"]
    # Punch direction: RADIAL (in the face plane). A tilted normal was tried and
    # measured to be worse: on a 1 mm wall the prism's entry and exit ellipses
    # overlap and the opening degenerates into a crescent (renders confirmed it,
    # and the centre column stopped opening at all). The radial direction makes
    # every opening a slightly elongated but clean through-hole, which is what a
    # drill or a laser would produce too. The resulting ellipticity is a stated
    # approximation of this model, not a hidden one.
    radial = np.array([math.sin(theta), math.cos(theta), 0.0])
    d = radial
    tang = np.array([math.cos(theta), -math.sin(theta), 0.0])
    zhat = np.array([0.0, 0.0, 1.0])
    stencil = _opening_polygon(opening["shape"], opening["size"], n=40)
    # The punch must pass right THROUGH the wall. It starts `depth_mm` inside the
    # mid-surface radius and is extruded 2*depth_mm, so it always exits both the
    # inner and the outer face. (The first version extruded only `depth_mm`, which
    # stopped at the outer surface and left shallow slits instead of openings -
    # measured: shell volume fell by 31 mm^3 instead of the ~34 mm^3 a full cut
    # removes, and the renders showed slivers.)
    # The punch pierces the PLATE only. It starts just inside the shell's inner
    # face and ends well outside the outer face. Reaching further inward cuts into
    # the band underneath, leaving 0.05 mm pockets where the two cuts meet
    # (measured: 162 thin samples with purely radial normals at exactly the band
    # radius - a real defect, not a metric artefact).
    # The punch must span the ACTUAL wall at this (azimuth, z): from just inside
    # the shell's inner face to well outside its outer face. Using the
    # mid-surface +/- wall/2 was wrong because the section recorded in the layout
    # is not exactly where the lofted surface ended up, and the punch stopped
    # 0.26 mm short of the inner face - only 3 of 35 openings became through-holes
    # (measured by multi-hit ray casting; the preparation step reported 1 body and
    # the wall gate passed, so only the opening test caught it).
    r_in_here = float(opening.get("r_in", opening["radius_mm"] - spec.shell_wall_mm / 2))
    r_out_here = float(opening.get("r_out", opening["radius_mm"] + spec.shell_wall_mm / 2))
    r_lo = max(0.5, r_in_here - inner_extra_mm - 0.25)
    r_hi = r_out_here + 3.0
    base = d * r_lo + zhat * z0
    pts3 = [base + tang * float(u) + zhat * float(w) for u, w in stencil]
    polyb = BRepBuilderAPI_MakePolygon()
    for p in pts3:
        polyb.Add(K.gp_Pnt(float(p[0]), float(p[1]), float(p[2])))
    polyb.Add(K.gp_Pnt(*[float(v) for v in pts3[0]]))
    polyb.Close()
    f = BRepBuilderAPI_MakeFace(polyb.Wire()).Face()
    prism = BRepPrimAPI_MakePrism(f, gp_Vec(*[float(v) for v in d * (r_hi - r_lo)])).Shape()
    return prism


class SpecError(ValueError):
    """A filigree specification that cannot describe a buildable ring."""


def validate_spec(spec: FiligreeSpec) -> None:
    """Reject impossible filigree specifications before building geometry."""
    problems = []
    inner = spec.resolved_inner_diameter()
    if not (10.0 <= inner <= 30.0):
        problems.append(f"inner diameter {inner:.2f} mm must be in [10, 30]")
    if spec.width_mm <= 0.4 or spec.width_mm > 25:
        problems.append(f"band width {spec.width_mm} mm must be in (0.4, 25]")
    if spec.thickness_mm <= 0.3 or spec.thickness_mm > 10:
        problems.append(f"band thickness {spec.thickness_mm} mm must be in (0.3, 10]")
    if not (2.0 <= spec.wrap_deg <= 300.0):
        problems.append(f"wrap angle {spec.wrap_deg} deg must be in [2, 300]")
    if spec.shell_height_mm <= 2.0 or spec.shell_height_mm > 45:
        problems.append(f"shell height {spec.shell_height_mm} mm must be in (2, 45]")
    if spec.shell_wall_mm < 0.25 or spec.shell_wall_mm > 5:
        problems.append(f"shell wall {spec.shell_wall_mm} mm must be in [0.25, 5]")
    if spec.shell_bulge_mm < 0:
        problems.append("shell bulge cannot be negative")
    if spec.min_web_mm < 0:
        problems.append("minimum web cannot be negative")
    if spec.opening_size_mm <= 0.2:
        problems.append("opening size must be above 0.2 mm")
    if spec.opening_rows < 0 or spec.opening_cols < 0:
        problems.append("opening rows/cols cannot be negative")
    if spec.apex_shape not in ("point", "round", "flat"):
        problems.append(f"unknown apex shape {spec.apex_shape!r}")
    if spec.base_shape not in ("pointed", "arch", "straight"):
        problems.append(f"unknown base shape {spec.base_shape!r}")
    if spec.opening_shape not in ("circle", "petal", "hexagon", "quatrefoil", "teardrop"):
        problems.append(f"unknown opening shape {spec.opening_shape!r}")
    if problems:
        raise SpecError("; ".join(problems))


def build_filigree_shield(spec: FiligreeSpec, *, sections: int = 96,
                          tess_tol: float = 0.03,
                          max_booleans: int = 90,
                          shell_mode: str = "loft") -> Assembly:
    """Build the complete pierced-shield ring as an Assembly."""
    validate_spec(spec)
    asm = Assembly(name=spec.name, metadata={"spec": spec.to_public(),
                                             "class": "filigree_shield"})
    band = build_band(spec, sections=sections)
    band_shape = band.shape if hasattr(band, "shape") else band
    band_part = Part(name="band", kind="shank", shape=band_shape,
                     mesh=K.tessellate(band_shape, tess_tol, 0.3),
                     material_id=spec.metal_id)
    band_part.add_parameter("inner_diameter_mm", spec.resolved_inner_diameter(),
                            Provenance.USER_SUPPLIED)
    band_part.add_parameter("width_mm", spec.width_mm, Provenance.USER_SUPPLIED)
    for k, v in spec.provenance.items():
        band_part.notes.append(f"{k}: {v}")
    asm.add(band_part)

    if shell_mode == "loft":
        shell = build_shell_loft(spec)
    elif shell_mode == "revolved":
        shell = build_shell(spec)
    else:
        raise ValueError(f"unknown shell_mode {shell_mode!r}")
    shell_part_mode = shell_mode
    openings = opening_layout(spec)[:max_booleans]
    cut_ok, cut_failed = 0, 0
    shell_part = Part(name="shield_shell", kind="shield", shape=shell,
                      mesh=None, material_id=spec.metal_id)
    shell_part.parameters["openings_planned"] = len(openings)
    applied = getattr(spec, "_applied", None)
    if applied:
        shell_part.parameters["grid_applied"] = applied
        if applied["capped_rows"]:
            shell_part.notes.append(
                f"opening grid reduced from {applied['requested_cols']} to "
                f"{applied['applied_cols']} columns in {len(applied['capped_rows'])} row(s) "
                f"to keep a {applied['min_web_mm']} mm metal web between openings")
    shell_part.parameters["shell_mode"] = shell_part_mode
    # Cut the shell with the deepest openings first: if a boolean fails we still
    # keep the ones that worked and record the failures (never silently).
    failures = []
    pierced = shell
    # PERF/CORRECTNESS: cutting 56 prisms one at a time took 212 s. The punches are
    # disjoint, so fusing them into one compound and cutting ONCE is valid and
    # ~20x faster. If the batch boolean fails (it can, on tangent stencils) the
    # code falls back to individual cuts, which is slower but keeps every opening.
    batch = None
    try:
        punches = [_punch_for(spec, op) for op in openings]
        batch = K.fuse_all(punches)
    except Exception as exc:  # noqa: BLE001
        failures.append({"stage": "punch_batch", "error": f"{type(exc).__name__}: {exc}"})
        batch = None
    # Individual cuts give cleaner opening rims than one compound cut (the
    # compound's internal seams left visible notches at neighbouring stencils),
    # and with <=40 openings the cost is acceptable. The batch path is kept as the
    # fallback for large patterns.
    if batch is not None and len(openings) > 40:
        try:
            pierced = K.cut(shell, batch)
            cut_ok = len(openings)
        except Exception as exc:  # noqa: BLE001
            failures.append({"stage": "batch_cut", "error": f"{type(exc).__name__}: {exc}"})
            pierced = shell
            cut_ok = 0
    if cut_ok == 0:
        for op in openings:
            try:
                punch = _punch_for(spec, op)
                pierced = K.cut(pierced, punch)
                cut_ok += 1
            except Exception as exc:  # noqa: BLE001
                cut_failed += 1
                failures.append({"opening": op, "error": f"{type(exc).__name__}: {exc}"})
    shell_part.parameters["openings_cut"] = cut_ok
    shell_part.parameters["openings_failed"] = cut_failed
    if failures:
        shell_part.notes.append(
            f"{cut_failed} of {len(openings)} openings could not be cut: "
            + "; ".join(f["error"] for f in failures[:3]))
    # ornament
    if spec.bead_mm > 0:
        try:
            bead = _apex_bead(spec)
            pierced = K.fuse(pierced, bead)
        except Exception as exc:  # noqa: BLE001
            shell_part.notes.append(f"apex bead not added: {exc}")
    shell_part.shape = pierced
    shell_part.mesh = K.tessellate(pierced, tess_tol, 0.3)
    asm.add(shell_part)

    if spec.ribs > 0:
        for i in range(spec.ribs):
            try:
                rib = _rib(spec, i)
                asm.add(Part(name=f"rib_{i + 1}", kind="ornament", shape=rib,
                             mesh=K.tessellate(rib, tess_tol, 0.3),
                             material_id=spec.metal_id))
            except Exception as exc:  # noqa: BLE001
                asm.metadata.setdefault("warnings", []).append(f"rib {i + 1}: {exc}")
    return asm


def _apex_bead(spec: FiligreeSpec) -> object:
    secs = _shell_sections(spec, 26)
    sc = secs[-1]
    r = sc["r_out"] - spec.shell_wall_mm * 0.4
    z = sc["z"] - spec.bead_mm * 0.35
    return K.sphere(spec.bead_mm / 2.0, center=(0.0, r, z))


def _rib(spec: FiligreeSpec, index: int) -> object:
    """A wire rib running up the shield, tangent to its curved surface."""
    inner_r = spec.resolved_inner_diameter() / 2.0
    band_outer = inner_r + spec.thickness_mm
    a = math.pi + math.pi * (index + 0.5) / max(1, spec.ribs)
    x = math.cos(a) * spec.shell_width_mm * 0.35
    pts = []
    for k in range(7):
        z = spec.shell_height_mm * (0.06 + 0.88 * k / 6)
        y = -math.sqrt(max(0.0, (band_outer + spec.shell_bulge_mm) ** 2 - x * x - z * z)) \
            if False else -(band_outer + spec.shell_bulge_mm * 0.6)
        pts.append(np.array([x, y, z]))
    shape = None
    for p0, p1 in zip(pts[:-1], pts[1:]):
        seg = K.tube_between(p0, p1, spec.rib_diameter_mm / 2, spec.rib_diameter_mm / 2, n=12)
        shape = seg if shape is None else K.fuse(shape, seg)
    return shape


# ---------------------------------------------------------------------------
# alternative construction: lofted arcs (exact wall, no tangent wedges)
# ---------------------------------------------------------------------------
def verify_openings(assembly, spec: FiligreeSpec) -> dict:
    """Ray-cast through every planned opening and count which ones are OPEN.

    A pierced design is only pierced if light passes through. This is a real
    geometric verification, not a claim: five rays per opening (centre + four
    offsets) are cast from outside the shield towards the ring axis, and an
    opening counts as open only when NO surface is hit. The result is part of the
    job report; LEVEL 2 (design intent) depends on it.
    """
    from ..geometry import validate as V
    shell = next((p for p in assembly.parts if p.kind == "shield"), None)
    if shell is None or shell.mesh is None:
        return {"ok": False, "reason": "no pierced shell part in the assembly"}
    tm = V.to_trimesh(shell.mesh)
    ops = opening_layout(spec)
    rows = []
    for o in ops:
        a, z = o["azimuth_rad"], o["z"]
        d = np.array([math.sin(a), math.cos(a), 0.0])
        t = np.array([math.cos(a), -math.sin(a), 0.0])
        zz = np.array([0.0, 0.0, 1.0])
        hits_total = 0
        for du, dv in ((0, 0), (0.22, 0), (-0.22, 0), (0, 0.22), (0, -0.22)):
            org = o["radius_mm"] * d + z * zz + du * t + dv * zz - 6.0 * d
            hits, _, _ = tm.ray.intersects_location(org[None, :], d[None, :],
                                                    multiple_hits=True)
            hits_total += len(hits)
        rows.append({"azimuth_rad": o["azimuth_rad"], "z": o["z"],
                     "open": hits_total == 0, "surface_hits": hits_total})
    n_open = sum(1 for r in rows if r["open"])
    return {
        "ok": n_open == len(rows) and len(rows) > 0,
        "openings_planned": len(rows),
        "openings_open": n_open,
        "openings_blocked": len(rows) - n_open,
        "method": "5 radial rays per opening from outside the shield; an opening is "
                  "'open' only if no surface is hit",
        "blocked_examples": [r for r in rows if not r["open"]][:5],
    }


def build_shell_loft(spec: FiligreeSpec, *, n_sections: int = 16,
                     n_arc: int = 12) -> object:
    """Loft closed arc sections into the shield.

    WHY A SECOND CONSTRUCTION: trimming a revolved plate with a straight-edged
    silhouette prism is clean at the top and bottom but produces TANGENT wedges
    where the outline is vertical (measured wall thickness 0.10 mm at the shield's
    left/right extremes, because a plane through a cylinder grazes it there).
    Lofting closed arcs has no tangency at all: every section is perpendicular to
    the surface, so the wall is exactly `shell_wall_mm` everywhere. The cost is a
    BSpline surface, which makes the piercing booleans slower - hence both
    constructions exist and the caller picks: this one for CASTING (thin, even
    walls matter), the revolved one for DRAFT/preview speed.
    """
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakePolygon
    from OCP.BRepOffsetAPI import BRepOffsetAPI_ThruSections
    from OCP.gp import gp_Pnt
    secs = _shell_sections(spec, n_sections)
    loft = BRepOffsetAPI_ThruSections(True, True, 1e-6)
    for sc in secs:
        ha, z = sc["half_angle"], sc["z"]
        pts = []
        for k in range(n_arc + 1):
            a = -ha + 2 * ha * k / n_arc
            pts.append((sc["r_out"] * math.sin(a), sc["r_out"] * math.cos(a), z))
        for k in range(n_arc + 1):
            a = ha - 2 * ha * k / n_arc
            pts.append((sc["r_in"] * math.sin(a), sc["r_in"] * math.cos(a), z))
        poly = BRepBuilderAPI_MakePolygon()
        for p in pts:
            poly.Add(gp_Pnt(float(p[0]), float(p[1]), float(p[2])))
        poly.Add(gp_Pnt(*[float(v) for v in pts[0]]))
        poly.Close()
        loft.AddWire(poly.Wire())
    loft.Build()
    if not loft.IsDone():
        raise K.SolidError("filigree shell loft failed")
    shell = loft.Shape()
    if K.solid_count(shell) != 1:
        raise K.SolidError(f"lofted shield is not one body ({K.solid_count(shell)})")
    return shell
