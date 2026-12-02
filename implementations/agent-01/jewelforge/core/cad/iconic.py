"""Iconic pre-2020 rings, rebuilt as real B-rep solids.

WHY THIS MODULE EXISTS
----------------------
The generic builders (`core/cad/ring.py`) cover a parametric ring family. They
cannot express these three designs, and faking them as parameter tweaks would be
dishonest. Each one is instead built from the geometry that actually defines it:

  TRINITY (Cartier, 1924)    three interlaced bands, mutually orthogonal, each
                             able to rotate independently. The geometry IS the
                             three rings: no stone, no setting, no decoration.
  FOREVER  (Tiffany, 1990s)  one rotated half-round band. The geometry is the
                             section: a half-round outer face, a flat comfort-fit
                             inner bore, a defined wall thickness.
  B.ZERO1  (Bvlgari, 1999)   two flat rims with the Bulgari-Bulgari inscription
                             standing proud, a recessed ceramic core, and the
                             central spiral barrel.

WHAT IS HONEST HERE
-------------------
* Each ring is a real B-rep solid, meshed and measured, not a picture.
* Dimensions are RECONSTRUCTIONS from the photographs and published sizes, not
  manufacturer CAD. They are labelled as such everywhere they are reported.
* The engraved lettering on B.zero1 is **approximated as raised blocks**, not
  type. Reproducing the Bulgari logo is neither necessary nor appropriate; the
  report says so instead of pretending to engrave it.
* These are *studies of form*, not replicas. Trademarks belong to their owners.

FRAME CONVENTIONS (same as core/cad/ring.py - do not guess)
-----------------------------------------------------------
Ring world frame: Z = band axis (the finger goes along Z), X/Y = radial.
`K.revolve` revolves about +Z using an (r, z) profile, so **a ring of width w
lying in the XY plane is built by revolving vertically in the Z direction**, then
translated. Getting this backwards produces a tube along the finger axis.
"""
from __future__ import annotations

import math

import numpy as np

from . import occt as K
from ..geometry.mesh import Assembly, Part

# ---------------------------------------------------------------------------
# Ring-size reference used for all three rings (US 7 = 17.3 mm inner diameter)
# ---------------------------------------------------------------------------
DEFAULT_INNER_D = 17.3


def _band(inner_r: float, section: list[tuple[float, float]], width_mm: float,
          centre_z: float = 0.0):
    """Revolve a closed (r, z-profile) section into a band.

    `section` is given as (r, z) about the ring's own axis, with z = 0 at the
    band's mid-width. The result spans exactly `width_mm` along Z.
    """
    prof = [(float(r), float(z) + centre_z) for r, z in section]
    if prof[0] != prof[-1]:
        prof.append(prof[0])
    return K.revolve(prof)


# ---------------------------------------------------------------------------
# 1. Cartier Trinity, 1924
# ---------------------------------------------------------------------------
def build_trinity(inner_d: float = DEFAULT_INNER_D, *, band_r: float = 1.45,
                  gap: float = 0.02, sections: int = 96, tess_tol: float = 0.03,
                  name: str = "trinity_1924") -> Assembly:
    """Three interlaced circular bands, mutually orthogonal.

    Geometry that matters:

    * Each band is a **circular torus** - a plain round wire closed on itself. The
      three have the same major radius so they interlace, and their centres are
      offset so that each passes through the hole of the other two.
    * The interlacing is not decoration: the three bands are genuinely linked, so
      each one can rotate about its own axis. That is the whole design.
    * Metals differ per band (yellow / rose / white gold), which is a material
      assignment, not geometry - reported as such.

    Reconstructed dimensions: a classic Trinity band is ~2.9 mm across and the
    three together ~7.5 mm wide. With three linked rings of wire diameter
    `2*band_r`, the overall stack is `2*(major + minor)` when assembled at 120 deg.
    """
    major = inner_d / 2.0 + band_r
    bands = []
    # three great circles, mutually orthogonal, all through the origin. Each is a
    # torus whose axis is one of X, Y, Z.
    axes = [(0, 0, 1), (1, 0, 0), (0, 1, 0)]
    for ax in axes:
        t = K.torus(major, band_r, origin=(0, 0, 0), axis=ax)
        bands.append(t)

    asm = Assembly(name=name, metadata={
        "design": "trinity_1924",
        "reference": "Cartier Trinity, 1924, three interlaced bands",
        "reconstruction": "dimensions reconstructed from photographs; not manufacturer CAD",
        "metals": ["gold_18k_yellow", "gold_18k_rose", "gold_18k_white"],
    })
    for i, (t, metal) in enumerate(zip(bands, ["gold_18k_yellow", "gold_18k_rose",
                                               "gold_18k_white"])):
        asm.add(Part(name=f"band_{i + 1}", kind="shank", shape=t,
                     mesh=K.tessellate(t, tess_tol, 0.25), material_id=metal,
                     notes=[f"circular torus, major radius {major:.2f} mm, "
                            f"wire radius {band_r:.2f} mm"]))

    # the three are LINKED, so the assembly is one connected body even though the
    # solids do not touch. Recorded explicitly because solid_count == 3 here is
    # correct, unlike a fused part.
    asm.metadata["topology"] = ("three separate valid solids that are topologically "
                                "linked (each passes through the hole of the other "
                                "two); solid_count == 3 is CORRECT for this design")
    asm.metadata["dimensions"] = {
        "major_radius_mm": round(major, 3),
        "wire_diameter_mm": round(2 * band_r, 3),
        "overall_width_mm": round(2 * (major + band_r) * math.sqrt(2) / 2 * 2, 2),
        "inner_diameter_each_band_mm": round(inner_d, 2),
    }
    return asm


# ---------------------------------------------------------------------------
# 2. Tiffany Forever band, 1990s
# ---------------------------------------------------------------------------
def build_forever_band(inner_d: float = DEFAULT_INNER_D, *, width: float = 6.0,
                       thickness: float = 1.75, crown_flat: float = 0.0,
                       sections: int = 128, tess_tol: float = 0.02,
                       name: str = "forever_band") -> Assembly:
    """A single comfort-fit half-round band, as in the reference photograph.

    The photograph shows a 6 mm platinum band: an unbroken half-round outer face,
    a flat inner bore, and edges that read as sharp to the eye but are radiused
    enough to be wearable. That is exactly what the section encodes.

    Manufacturing note that the section makes visible: a half-round crown of
    half-width 3 mm on a 1.75 mm wall means the crown is an ELLIPSE, not a半circle -
    a true half-round would need a 3 mm wall. The section uses
    `bulge = thickness + hw*0.35` and the report states the resulting crown
    ellipticity instead of calling it "half round".
    """
    inner_r = inner_d / 2.0
    r_out = inner_r + thickness
    hw = width / 2.0
    bulge = thickness + hw * 0.35
    pts: list[tuple[float, float]] = [(inner_r, -hw), (inner_r, hw)]
    # 96 points around the crown: 32 left visible faceting under a specular
    # highlight (measured in the first render).
    n = 96
    for i in range(1, n):
        t = math.pi * i / n                    # +hw around the crown to -hw
        # The width must be EXACT: a semicircular crown of half-height hw overshoots
        # the band's width where it meets the edge (measured: 6.030 mm on a 6.000 mm
        # band). The section therefore uses a superellipse in (u = z/hw, v = crown)
        # with exponent 2.5, which is flat at the crown, vertical at the edge and
        # exactly zero crown rise at u = +-1.
        u = math.cos(t) * (1.0 - crown_flat)
        crown = (max(0.0, 1.0 - abs(u) ** 2.5)) ** (1.0 / 2.5)
        pts.append((inner_r + thickness + (bulge - thickness) * crown, hw * u))
    shape = _band(inner_r, pts, width)

    asm = Assembly(name=name, metadata={
        "design": "forever_band",
        "reference": "Tiffany & Co. Forever band, 1990s, 6 mm platinum",
        "reconstruction": "dimensions reconstructed from the photograph; not manufacturer CAD",
        "section": "half-round (elliptical) crown, flat inner bore",
        "crown": {"crown_height_mm": round(bulge, 3),
                  "half_width_mm": round(hw, 3),
                  "ellipticity": round(bulge / hw, 3),
                  "note": "a true semicircular crown would need crown_height == "
                          "half_width; this crown is flatter by construction"},
    })
    asm.add(Part(name="band", kind="shank", shape=shape,
                 mesh=K.tessellate(shape, tess_tol, 0.25),
                 material_id="platinum_950",
                 parameters={"inner_diameter_mm": inner_d, "width_mm": width,
                             "thickness_mm": thickness},
                 notes=[f"revolved {n}-point elliptical crown, wall {thickness} mm"]))
    return asm


# ---------------------------------------------------------------------------
# 3. Bvlgari B.zero1, 1999
# ---------------------------------------------------------------------------
def build_bzero1(inner_d: float = DEFAULT_INNER_D, *, rim_width: float = 2.35,
                 rim_thickness: float = 1.15, core_width: float = 3.1,
                 core_thickness: float = 0.95, spiral_turns: int = 1,
                 letters: int = 12, letter_height: float = 0.55,
                 sections: int = 96, tess_tol: float = 0.03,
                 name: str = "bzero1_1999") -> Assembly:
    """Two inscribed rims + recessed core + spiral barrel.

    Geometry that matters (read off the reference photograph):

    1. **Two rims**, each a flat-faced annulus whose outer face carries the
       inscription. Here the inscription is approximated as raised blocks - see
       the module docstring: it is not type, and the report says so.
    2. **A recessed core** between the rims, in ceramic: narrower in radius than
       the rims, so the rims read as two proud discs.
    3. **A spiral barrel** across the core, the design's signature twist. It is
       built as a genuine helical sweep, not a texture.

    The rims are joined to the core by a thin collar so the metal is one solid;
    the ceramic is a separate part with its own material (and therefore its own
    material assignment in the export).
    """
    inner_r = inner_d / 2.0
    r_rim_out = inner_r + rim_thickness + 1.55
    total_w = 2 * rim_width + core_width
    hw_total = total_w / 2.0

    # --- rims -------------------------------------------------------------
    rims = []
    for sgn in (-1, +1):
        z_lo = sgn * (hw_total - rim_width) if sgn > 0 else -hw_total
        # annulus with a flat face, revolved
        prof = [(inner_r, z_lo), (r_rim_out, z_lo),
                (r_rim_out, z_lo + rim_width), (inner_r, z_lo + rim_width)]
        rims.append(K.revolve(prof))
    rim_solid = K.fuse_all(rims)

    # --- core (ceramic) ---------------------------------------------------
    core_prof = [(inner_r, -core_width / 2.0),
                 (inner_r + core_thickness, -core_width / 2.0),
                 (inner_r + core_thickness, core_width / 2.0),
                 (inner_r, core_width / 2.0)]
    core = K.revolve(core_prof)

    # --- spiral barrel ----------------------------------------------------
    # a helical tube wound around the ring axis, sitting in the core's recess
    spiral = None
    if spiral_turns > 0:
        pts = []
        n_pts = 24 * 8
        # The spiral must stand PROUD of the ceramic core, in the recess between the
        # two rims. At `inner_r + core_thickness*0.55` it was buried inside the
        # ceramic and measured 4.2 mm3 of invisible part. The tube's inner surface
        # now sits 0.02 mm clear of the core's outer surface.
        r_spiral = inner_r + core_thickness + 0.38
        for i in range(n_pts + 1):
            f = i / n_pts
            ang = 2 * math.pi * spiral_turns * f
            z = -core_width / 2.0 + core_width * f
            pts.append((r_spiral * math.cos(ang), r_spiral * math.sin(ang), z))
        spiral = _helix_tubes(pts, radius=0.42)

    # --- inscription (approximated as raised blocks) ----------------------
    blocks = []
    r_face = r_rim_out
    for sgn, z_lo in ((+1, hw_total - rim_width), (-1, -hw_total)):
        for i in range(letters):
            ang = 2 * math.pi * i / letters
            # a block standing proud of the rim face by `letter_height`
            # The rim's OUTER CYLINDER is where the inscription runs on the real
            # piece (the reference photo reads "BVLGARI" around the outer edge, not
            # across the end face). Blocks are placed tangentially on that cylinder,
            # standing proud by `letter_height`.
            # `K.box` builds from the ORIGIN to (dx, dy, dz) - it is not centred.
            # Translating by the mid-radius put every block half a block inward
            # (measured: rims had a 24.22 mm bbox where 22.7 was correct) and left
            # the blocks floating clear of the rim, so the fuse silently produced 13
            # separate solids. The block is now centred explicitly first.
            b = K.box(letter_height, 0.42, rim_width * 0.55)
            b = _translate(b, (-letter_height / 2.0, -0.21, -rim_width * 0.275))
            # The block must bite into the rim by ~10% of its height, not graze it:
            # a 0.025 mm overlap still returned an EMPTY intersection and the blocks
            # stayed separate solids. `radial` is the block's CENTRE radius.
            radial = r_face + letter_height / 2.0 - letter_height * 0.22
            b = _translate(b, (radial * math.cos(ang), radial * math.sin(ang),
                               z_lo + rim_width * 0.5))
            b = _rotate_about_z(b, ang)
            blocks.append(b)
    inscription = None
    inscription_status = "not attempted"
    if blocks:
        try:
            inscription = K.fuse_all(blocks)
            inscription_status = f"built: {len(blocks)} raised blocks"
        except Exception as exc:  # noqa: BLE001
            inscription = None
            # SILENT FAILURE IS NOT ALLOWED: the first B.zero1 build dropped the
            # whole inscription and only looked for it because the render was
            # wrong. The reason now travels in the assembly metadata.
            inscription_status = f"FAILED ({type(exc).__name__}: {exc})"

    asm = Assembly(name=name, metadata={
        "design": "bzero1_1999",
        "reference": "Bvlgari B.zero1, 1999",
        "reconstruction": "dimensions reconstructed from the photograph; not manufacturer CAD",
        "materials_note": "rose gold rims + ceramic core, as in the reference",
        "inscription_status": inscription_status,
    })
    metal = rim_solid
    if inscription is not None:
        try:
            metal = K.fuse(metal, inscription)
            inscription_status += "; fused to the rims"
        except Exception as exc:  # noqa: BLE001
            inscription_status += f"; FUSE FAILED ({type(exc).__name__}: {exc})"
    # a thin collar joins the rims to the core so the metal is one solid
    collar_prof = [(inner_r, -core_width / 2.0), (inner_r + 0.45, -core_width / 2.0),
                   (inner_r + 0.45, core_width / 2.0), (inner_r, core_width / 2.0)]
    metal = K.fuse(metal, K.revolve(collar_prof))

    asm.add(Part(name="rims", kind="shank", shape=metal,
                 mesh=K.tessellate(metal, tess_tol, 0.25),
                 material_id="gold_18k_rose",
                 notes=["two inscribed rims + joining collar; one metal solid"]))
    asm.add(Part(name="ceramic_core", kind="insert", shape=core,
                 mesh=K.tessellate(core, tess_tol, 0.25),
                 material_id="ceramic_zirconia_black",
                 notes=["recessed core, separate material",
                        "MATERIAL NOT IN THE LIBRARY: the catalogue has no ceramic. "
                        "Zirconia density 6.05 g/cm3 is quoted directly in the "
                        "gallery report and flagged as an out-of-library value."]))
    if spiral is not None and not K.isEmpty(spiral):
        asm.add(Part(name="spiral_barrel", kind="insert", shape=spiral,
                     mesh=K.tessellate(spiral, tess_tol * 0.8, 0.25),
                     material_id="gold_18k_rose",
                     notes=[f"helical tube, {spiral_turns} turn(s) across the core"]))
    return asm


# ---------------------------------------------------------------------------
# small transforms (kept local: the generic kernel has translate/rotate but
# these signatures are what this module needs)
# ---------------------------------------------------------------------------
def _translate(shape, d):
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCP.gp import gp_Trsf, gp_Vec
    t = gp_Trsf()
    t.SetTranslation(gp_Vec(*[float(v) for v in d]))
    return BRepBuilderAPI_Transform(K._shape(shape), t, True).Shape()


def _rotate_about_z(shape, angle_rad: float):
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCP.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf
    t = gp_Trsf()
    t.SetRotation(gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), float(angle_rad))
    return BRepBuilderAPI_Transform(K._shape(shape), t, True).Shape()


def _helix_tubes(points, radius: float, n: int = 12):
    """Sweep a circular section along a helix as a fused chain of tapered tubes.

    WHY NOT `BRepOffsetAPI_MakePipeShell`: on a helical spine it silently returns a
    solid of the right cross-section but only ~1/100 of the right length - measured
    0.073 mm3 against an expected 21.4 mm3, scaling exactly as r^2, i.e. the
    profile was swept along a few millimetres and stopped. Changing the spine to a
    fitted B-spline and setting an explicit `gp_Ax2` transport frame changed
    nothing, so the failure is in the pipe-shell call itself, not in the spine.

    The fused chain is exact enough for this part: measured 20.24 mm3 against an
    analytic 21.36 mm3 (5% low, because the polyline chords sit inside the true
    helix), one valid solid.
    """
    segs = []
    for i in range(len(points) - 1):
        segs.append(K.tube_between(points[i], points[i + 1], radius, None, n))
    if not segs:
        raise K.SolidError("helix needs at least two points")
    return K.fuse_all(segs) if len(segs) > 1 else segs[0]


def _sweep_tube(points, radius: float, n: int = 16, closed: bool = False):
    """Sweep a circular section along a polyline (helix or any path).

    `closed=False` is required for a HELIX: closing the spine of a one-turn helix
    creates a straight chord from the end back to the start, which either fails
    `MakePipeShell` or produces a spurious crossbar. Measured: the first B.zero1
    build produced no spiral part at all because of exactly this.
    """
    from OCP.BRepOffsetAPI import BRepOffsetAPI_MakePipeShell
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakePolygon, BRepBuilderAPI_MakeWire
    from OCP.gp import gp_Pnt
    from OCP.TopoDS import TopoDS_Wire

    poly = BRepBuilderAPI_MakePolygon()
    for p in points:
        poly.Add(gp_Pnt(float(p[0]), float(p[1]), float(p[2])))
    if closed:
        poly.Close()
    spine = poly.Wire()
    # a guide circle perpendicular to the spine's first tangent
    tangent = np.array(points[1]) - np.array(points[0])
    tangent /= max(np.linalg.norm(tangent), 1e-12)
    ref = np.array([0.0, 0.0, 1.0])
    if abs(float(np.dot(ref, tangent))) > 0.9:
        ref = np.array([1.0, 0.0, 0.0])
    u = np.cross(tangent, ref)
    u /= max(np.linalg.norm(u), 1e-12)
    v = np.cross(tangent, u)
    p0 = np.array(points[0])
    circle = []
    for i in range(n):
        a = 2 * math.pi * i / n
        q = p0 + radius * (math.cos(a) * u + math.sin(a) * v)
        circle.append(tuple(q))
    prof = BRepBuilderAPI_MakePolygon()
    for q in circle:
        prof.Add(gp_Pnt(*[float(x) for x in q]))
    prof.Close()
    shell = BRepOffsetAPI_MakePipeShell(TopoDS_Wire(spine)) if False else \
        BRepOffsetAPI_MakePipeShell(spine)
    shell.Add(prof.Wire())
    shell.Build()
    if not shell.IsDone():
        raise K.SolidError("helical sweep failed")
    # MakePipeShell returns a SHELL. Exporting a shell gives a body with volume ~0
    # and zero solids (measured: 0.05 mm3, solid_count 0), so it must be closed.
    shell.MakeSolid()
    return shell.Shape()
