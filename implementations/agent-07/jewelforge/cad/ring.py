"""Parametric ring engine.

Coordinate convention
---------------------
Ring axis = +Z, ring lies in the XY plane, the stone sits at +Y ("12 o'clock").
The band therefore occupies |z| <= band_width/2 with the inner surface at
r = inner_radius. All dimensions are millimetres.

Resizing philosophy
-------------------
`resize()` does NOT scale the design. It re-runs the same construction with a new
inner radius, so:
  * the band section (width, thickness, profile) is preserved,
  * the stone, its cut, its carat and the prong count are untouched,
  * the head is re-positioned on the new outer radius,
  * the shoulder transition is regenerated from the new geometry.
What is preserved and what moves is reported by `resize_report()` so the change
is auditable rather than claimed.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, asdict

import numpy as np

from ..geometry.mesh import Mesh
from ..materials import gem as gem_lookup
from .. import occt_kernel as ok
from ..occt_kernel import KernelUnavailable, OCP_AVAILABLE
from .assembly import Assembly, Component
from .gemstone import CUTS, build_gem
from .profiles import band_profile, analytic_band_volume
from . import sizing

HEAD_STYLES = ["none", "solitaire", "bezel", "halo", "pave", "eternity", "three_stone"]
SEAT_METHODS = ["gem_shadow", "cone", "none"]


@dataclass
class RingSpec:
    size_system: str = "us"
    size_value: float | str = 7
    band_profile: str = "domed"
    band_width_mm: float = 2.2
    band_thickness_mm: float = 1.7
    metal_id: str = "gold_18k_yellow"
    head: str = "solitaire"
    gem_cut: str = "round_brilliant"
    gem_id: str = "diamond"
    carat: float | None = 1.0
    gem_width_mm: float | None = None
    prong_count: int = 4
    prong_diameter_mm: float = 0.75
    gallery_wire_mm: float = 0.6
    halo_stone_mm: float = 1.4
    halo_count: int = 14
    pave_stone_mm: float = 1.3
    pave_count_per_side: int = 5
    eternity_count: int = 20
    side_carat: float | None = 0.5
    seat_method: str = "cone"
    milgrain: bool = False
    engraving_groove: bool = False
    band_taper: float = 0.0
    shoulder_flare: float = 0.0
    seed: int = 20261130
    notes: list = field(default_factory=list)

    # ------------------------------------------------------------------ helpers
    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict, strict: bool = True) -> "RingSpec":
        """Build a spec from a dict.

        ``strict`` is the default: an unknown key raises instead of being dropped.
        Silently ignoring keys is how a misspelt parameter becomes a default ring
        that looks like a success (this happened with a nested {"ring_spec": ...}
        payload, which built a 1.0 ct solitaire instead of the 0.5 ct analysed
        design). A nested ``ring_spec`` wrapper from the reconstruction endpoint is
        unwrapped, because that is a shape the API itself emits.
        """
        data = dict(data or {})
        if set(data) == {"ring_spec"} and isinstance(data["ring_spec"], dict):
            data = dict(data["ring_spec"])
        # documented aliases (the shorter names appear in reports and examples)
        aliases = {"gem": "gem_id", "metal": "metal_id", "cut": "gem_cut",
                   "size": "size_value", "stone_mm": "gem_width_mm"}
        for src, dst in aliases.items():
            if src in data and dst not in data:
                data[dst] = data.pop(src)
        allowed = {f for f in cls.__dataclass_fields__}
        # 'category' is informational and carried by several callers; it is not a
        # parameter. Everything else that is unknown is an error.
        informational = {"category", "kind", "description", "name"}
        unknown = sorted(set(data) - allowed - informational)
        if unknown and strict:
            raise ValueError(
                f"unknown ring parameters {unknown}; valid parameters are "
                f"{sorted(allowed)}")
        clean = {k: v for k, v in data.items() if k in allowed}
        spec = cls(**clean)
        spec.validate()
        return spec

    def validate(self) -> None:
        if self.band_profile not in ("flat", "domed", "comfort_fit", "knife_edge", "d_shape",
                                     "wide_flat", "cathedral"):
            raise ValueError(f"unknown band_profile '{self.band_profile}'")
        if self.head not in HEAD_STYLES:
            raise ValueError(f"unknown head '{self.head}' (use {HEAD_STYLES})")
        if self.gem_cut not in CUTS:
            raise ValueError(f"unknown gem_cut '{self.gem_cut}'")
        if self.seat_method not in SEAT_METHODS:
            raise ValueError(f"unknown seat_method '{self.seat_method}'")
        if not (1.0 <= self.band_width_mm <= 14.0):
            raise ValueError("band_width_mm must be within 1..14 mm")
        if not (0.6 <= self.band_thickness_mm <= 6.0):
            raise ValueError("band_thickness_mm must be within 0.6..6 mm")
        if self.prong_count not in (0, 3, 4, 6, 8):
            raise ValueError("prong_count must be 0, 3, 4, 6 or 8")
        if self.carat is None and self.gem_width_mm is None:
            raise ValueError("supply carat or gem_width_mm")
        if self.head == "none" and self.carat:
            self.notes.append("carat ignored: head style 'none'")


# ---------------------------------------------------------------------------
# geometry helpers
# ---------------------------------------------------------------------------
def _rot_z_to(direction) -> np.ndarray:
    """4x4 rotation that maps local +Z onto `direction`."""
    n = np.asarray(direction, dtype=float)
    n = n / np.linalg.norm(n)
    z = np.array([0.0, 0.0, 1.0])
    v = np.cross(z, n)
    c = float(np.dot(z, n))
    if np.linalg.norm(v) < 1e-9:
        return np.eye(4) if c > 0 else np.diag([1.0, -1.0, -1.0, 1.0])
    vx = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    r = np.eye(3) + vx + vx @ vx * (1 / (1 + c))
    m = np.eye(4)
    m[:3, :3] = r
    return m


def place(mesh: Mesh, direction, position) -> Mesh:
    m = _rot_z_to(direction)
    m[:3, 3] = np.asarray(position, dtype=float)
    return mesh.transformed(m, name=mesh.name)


def _torus_at_y(major_r: float, minor_r: float, y: float, label: str):
    """OCCT torus in the XZ plane (axis +Y)."""
    t = ok.torus(major_r, minor_r, label=label)
    return t.rotate((0, 0, 0), (1, 0, 0), -90.0).translate((0, y, 0))


def _cone_along_y(r_top_at_apex: float, r_base: float, height: float, y_apex: float, label: str):
    c = ok.cone(r_top_at_apex, r_base, height, label=label)
    return c.rotate((0, 0, 0), (1, 0, 0), -90.0).translate((0, y_apex, 0))


# ---------------------------------------------------------------------------
# builder
# ---------------------------------------------------------------------------
def build_ring(spec: RingSpec, assembly_id: str = "ring") -> Assembly:
    spec.validate()
    size = sizing.parse(spec.size_system, spec.size_value)
    ri = size.inner_diameter_mm / 2.0
    t = spec.band_thickness_mm
    ro = ri + t
    width = spec.band_width_mm
    comps: list[Component] = []
    warnings: list[str] = []
    notes = list(spec.notes)

    # ---------------------------------------------------------------- shank
    prof = band_profile(spec.band_profile, ri, width, t)
    shank_brep = None
    if OCP_AVAILABLE:
        try:
            shank_brep = ok.revolve_profile(prof, "shank")
            if not shank_brep.is_valid():
                warnings.append("shank B-rep reports invalid topology from OCCT")
        except Exception as exc:
            warnings.append(f"shank B-rep failed ({exc}); falling back to mesh revolve")
            shank_brep = None
    shank_mesh = None
    if shank_brep is None:
        from ..geometry.mesh import revolve_mesh
        shank_mesh = revolve_mesh(np.array(prof), 240)
    comps.append(Component(
        id="shank", kind="shank", material_id=spec.metal_id, material_type="metal",
        brep=shank_brep, mesh=shank_mesh, provenance="USER_SUPPLIED", confidence=1.0,
        params={"inner_diameter_mm": round(ri * 2, 4), "band_width_mm": width,
                "band_thickness_mm": t, "profile": spec.band_profile,
                "outer_diameter_mm": round(ro * 2, 4)},
        assumptions=[f"Band section = {spec.band_profile}; cross-section area "
                     f"{_section_area(prof):.3f} mm^2 held constant across sizes."],
    ))

    # ------------------------------------------------------------ main stone
    gem_build = None
    if spec.head not in ("none", "eternity"):
        gem_build = _build_stone(spec.gem_cut, spec.gem_id, spec.carat, spec.gem_width_mm)
        comps.append(Component(
            id="center_stone", kind="gem", material_id=spec.gem_id, material_type="gem",
            mesh=gem_build.mesh, parent="head",
            provenance="USER_SUPPLIED", confidence=0.9,
            params={"cut": spec.gem_cut, "width_mm": round(gem_build.width_mm, 4),
                    "depth_mm": round(gem_build.depth_mm, 4),
                    "carat": round(gem_build.carat, 4), "facets": gem_build.facets,
                    "crown_angle_deg": gem_build.params["crown_angle_deg"],
                    "pavilion_angle_deg": gem_build.params["pavilion_angle_deg"],
                    "table_pct": gem_build.params["table_pct"]},
            assumptions=[f"Cut proportions: {gem_build.cut.note} "
                         f"(facet confidence {gem_build.cut.confidence}).",
                         "Carat is computed from generated volume x gem density, not from a table."],
        ))

    head_breps = []
    seat_cutters = []
    if gem_build is not None:
        w = gem_build.width_mm
        r_eq = _outline_radius(gem_build)
        pav_h = r_eq * math.tan(math.radians(gem_build.params["pavilion_angle_deg"]))
        girdle = gem_build.girdle_mm
        culet_clear = 0.35
        y_culet = ro + culet_clear
        y_girdle = y_culet + pav_h
        rp = w / 2.0 * 1.02

        # place the stone: local +Z -> world +Y, girdle centred on y_girdle
        placed = place(gem_build.mesh.copy(), (0, 1, 0), (0, y_girdle, 0))
        comps[-1].mesh = placed
        comps[-1].params.update({"position_y_mm": round(y_girdle, 4),
                                 "culet_y_mm": round(y_culet, 4)})

        head_style = spec.head
        if head_style in ("solitaire", "halo", "pave", "three_stone") and spec.prong_count:
            n = spec.prong_count
            prong_r = spec.prong_diameter_mm / 2.0
            for i in range(n):
                alpha = math.pi / 2 + 2 * math.pi * i / n  # start at 12 o'clock
                cx, cz = rp * math.cos(alpha), rp * math.sin(alpha)
                base_r = math.hypot(cx, cz)
                y_base = math.sqrt(max(ro ** 2 - base_r ** 2, 0.0)) - 0.35
                path = [
                    (cx, y_base, cz),
                    (cx * 1.02, y_base + (y_girdle - y_base) * 0.45, cz * 1.02),
                    (cx * 1.0, y_girdle - pav_h * 0.22, cz * 1.0),
                    (cx, y_girdle + 0.16, cz),
                    (cx * 0.88, y_girdle + 0.34, cz * 0.88),
                ]
                if OCP_AVAILABLE:
                    try:
                        pb = ok.pipe_along_path(path, prong_r, f"prong_{i}")
                        head_breps.append(pb)
                        comps.append(Component(
                            id=f"prong_{i}", kind="prong", material_id=spec.metal_id,
                            material_type="metal", brep=pb, parent="head",
                            provenance="USER_SUPPLIED", confidence=0.85,
                            params={"azimuth_deg": round(math.degrees(alpha) % 360, 2),
                                    "diameter_mm": spec.prong_diameter_mm,
                                    "tip_y_mm": round(y_girdle + 0.34, 4)},
                            assumptions=["Curved prong approximates a hand-drawn claw; "
                                         "the seat is cut by the stone shadow."],
                        ))
                    except Exception as exc:
                        warnings.append(f"prong {i} B-rep failed: {exc}")
                else:
                    from ..geometry.mesh import tube
                    tm = tube(np.array(path, dtype=float), prong_r, 12, name=f"prong_{i}")
                    comps.append(Component(id=f"prong_{i}", kind="prong", material_id=spec.metal_id,
                                           material_type="metal", mesh=tm, parent="head",
                                           provenance="USER_SUPPLIED", confidence=0.85))
            # gallery wire
            if spec.gallery_wire_mm > 0 and OCP_AVAILABLE:
                try:
                    gal = _torus_at_y(rp * 0.86, spec.gallery_wire_mm / 2.0,
                                      y_girdle - pav_h * 0.30, "gallery")
                    head_breps.append(gal)
                    comps.append(Component(
                        id="gallery", kind="gallery", material_id=spec.metal_id,
                        material_type="metal", brep=gal, parent="head",
                        provenance="USER_SUPPLIED", confidence=0.9,
                        params={"wire_diameter_mm": spec.gallery_wire_mm}))
                except Exception as exc:
                    warnings.append(f"gallery failed: {exc}")

        elif head_style == "bezel":
            wall = 0.9
            r_in = r_eq * 1.005
            bezel_prof = [(r_in, -0.7), (r_in + wall, -0.7), (r_in + wall + 0.25, 0.35),
                          (r_in + 0.15, 0.35), (r_in, -0.7)]
            if OCP_AVAILABLE:
                try:
                    bz = ok.revolve_profile(bezel_prof, "bezel")
                    bz = bz.rotate((0, 0, 0), (1, 0, 0), -90.0).translate((0, y_girdle, 0))
                    head_breps.append(bz)
                    comps.append(Component(
                        id="bezel", kind="bezel", material_id=spec.metal_id,
                        material_type="metal", brep=bz, parent="head",
                        provenance="USER_SUPPLIED", confidence=0.9,
                        params={"wall_mm": wall}))
                except Exception as exc:
                    warnings.append(f"bezel failed: {exc}")
            else:
                warnings.append("bezel requires the OCCT kernel; not generated")

        # halo
        if head_style == "halo":
            halo_r = r_eq + spec.halo_stone_mm * 0.62
            stones, beads = _halo(spec, halo_r, spec.halo_stone_mm, y_girdle - 0.05,
                                  r_eq, warnings)
            comps.extend(stones)
            head_breps.extend(beads)

        # pave shoulders (or eternity ring of stones)
        if head_style == "pave":
            comps.extend(_pave(spec, ro, t, width, warnings, full_circle=False))
        if head_style == "eternity":
            comps.extend(_pave(spec, ro, t, width, warnings, full_circle=True,
                               count=spec.eternity_count))
        if head_style == "three_stone" and spec.side_carat:
            comps.extend(_three_stone(spec, size, ri, t, ro, warnings))

    # --------------------------------------------------------- milgrain / engraving
    if spec.milgrain and OCP_AVAILABLE:
        try:
            comps.append(_milgrain(spec, ri, t, width))
        except Exception as exc:
            warnings.append(f"milgrain failed: {exc}")
    if spec.engraving_groove and OCP_AVAILABLE:
        try:
            cutter = _groove_cutter(ri, t, width)
            comps.append(Component(
                id="engraving_cutter", kind="tooling", material_id=spec.metal_id,
                material_type="metal", brep=cutter, provenance="USER_SUPPLIED",
                confidence=1.0, params={"note": "subtracted from the shank, not exported"},
                assumptions=["Simplified circumferential groove; pattern engraving is "
                             "NOT implemented in round 1."]))
        except Exception as exc:
            warnings.append(f"engraving cutter failed: {exc}")

    assembly = Assembly(id=assembly_id, category="ring", components=comps,
                        params={"spec": spec.to_dict(), "size": size.as_dict(),
                                "sizing": size.as_dict()},
                        notes=notes, warnings=warnings)

    # --------------------------------------------------------------- tooling
    if OCP_AVAILABLE:
        # order matters: fuse the metal first, then subtract the seats. A fuse
        # after the cut silently discarded the cut geometry (real defect found by
        # the seat-cut report being empty in the benchmark run).
        assembly.fuse_metal()
        _apply_cuts(assembly, spec, gem_build, size, warnings)
    else:
        assembly.warnings.append("OCCT unavailable: assembly is mesh-only, STEP export disabled")

    return assembly


def _apply_cuts(assembly: Assembly, spec: RingSpec, gem_build, size, warnings: list) -> None:
    """Subtract stone seats / seats / engraving from the metal, then re-fuse."""
    if not OCP_AVAILABLE:
        return
    cutters: list = []
    if gem_build is not None and spec.seat_method == "gem_shadow":
        try:
            shadow = gem_build.mesh.scaled(1.008)
            shadow = place(shadow, (0, 1, 0), (0, _girdle_y(assembly), 0))
            cutters.append(ok.mesh_to_brep(shadow, "seat_cutter"))
        except Exception as exc:
            warnings.append(f"gem-shadow seat failed ({exc}); falling back to cone seat")
    if gem_build is not None and spec.seat_method == "cone":
        try:
            r_eq = _outline_radius(gem_build)
            pav_h = r_eq * math.tan(math.radians(gem_build.params["pavilion_angle_deg"]))
            y_culet = _girdle_y(assembly) - pav_h
            cutters.append(_cone_along_y(0.05, r_eq * 1.005, pav_h, y_culet, "cone_seat"))
        except Exception as exc:
            warnings.append(f"cone seat failed: {exc}")
    for c in assembly.components:
        if c.kind == "tooling" and c.brep is not None:
            cutters.append(c.brep)
    if not cutters:
        return
    if assembly.fused_metal_brep is None:
        assembly.fuse_metal()
    target = assembly.fused_metal_brep
    if target is None:
        warnings.append("seat cuts skipped: no fused metal body")
        return
    report = []
    before = target.volume()
    merged_cutter = None
    if len(cutters) > 1:
        try:
            merged_cutter = cutters[0]
            for c in cutters[1:]:
                merged_cutter = merged_cutter.boolean(c, "fuse")
            report.append({"cut": "all seat cutters (fused)", "count": len(cutters)})
        except Exception as exc:
            warnings.append(f"seat cutter fusion failed ({exc}); cutting one at a time")
            merged_cutter = None
    if merged_cutter is not None:
        try:
            target = target.boolean(merged_cutter, "cut")
        except Exception as exc:
            warnings.append(f"combined seat cut failed: {exc}")
            merged_cutter = None
            target = assembly.fused_metal_brep
    if merged_cutter is None:
        for cut in cutters:
            try:
                target = target.boolean(cut, "cut")
                report.append({"cut": cut.label})
            except Exception as exc:
                warnings.append(f"seat cut '{cut.label}' failed: {exc}")
    try:
        report.append({"removed_mm3": round(before - target.volume(), 4),
                       "valid_after_cut": target.is_valid()})
    except Exception:
        pass
    assembly.fused_metal_brep = target
    assembly.fuse_report["seat_cuts"] = report


def _girdle_y(assembly: Assembly) -> float:
    for c in assembly.components:
        if c.id == "center_stone":
            return float(c.params.get("position_y_mm", 0.0))
    return 0.0


def _section_area(prof) -> float:
    from .profiles import profile_area
    return profile_area(prof)


def _outline_radius(gem_build) -> float:
    pts = gem_build.mesh.vertices
    return float((np.max(np.abs(pts[:, 0])) + np.max(np.abs(pts[:, 1]))) / 2.0)


def _build_stone(cut: str, gem_id: str, carat, width):
    if width:
        return build_gem(cut, float(width), gem_id)
    from .gemstone import estimate_width_for_carat
    w = estimate_width_for_carat(float(carat), cut, gem_id)
    return build_gem(cut, w, gem_id)


# ---------------------------------------------------------------------------
# hips, halos, pave, eternity, three-stone
# ---------------------------------------------------------------------------
def _halo(spec: RingSpec, halo_r: float, stone_mm: float, y: float, r_eq: float,
          warnings: list) -> tuple[list[Component], list]:
    comps: list[Component] = []
    beads = []
    n = spec.halo_count
    for i in range(n):
        a = 2 * math.pi * i / n
        pos = (halo_r * math.cos(a), y, halo_r * math.sin(a))
        b = build_gem("round_brilliant", stone_mm, spec.gem_id)
        m = place(b.mesh, (0, 1, 0), pos)
        comps.append(Component(
            id=f"halo_stone_{i}", kind="gem", material_id=spec.gem_id, material_type="gem",
            mesh=m, parent="halo", provenance="USER_SUPPLIED", confidence=0.85,
            params={"width_mm": stone_mm, "carat": round(b.carat, 4),
                    "azimuth_deg": round(math.degrees(a), 2)},
            assumptions=["Halo layout is a uniform ring; real designs often vary spacing."]))
        if OCP_AVAILABLE:
            try:
                bead = ok.sphere(stone_mm * 0.16, centre=(halo_r * math.cos(a + math.pi / n),
                                                          y + stone_mm * 0.18,
                                                          halo_r * math.sin(a + math.pi / n)),
                                 label=f"halo_bead_{i}")
                beads.append(bead)
            except Exception as exc:
                warnings.append(f"halo bead {i} failed: {exc}")
    if OCP_AVAILABLE:
        try:
            plate_prof = [(halo_r - stone_mm * 0.55, -0.55), (halo_r + stone_mm * 0.55, -0.55),
                          (halo_r + stone_mm * 0.55, 0.2), (halo_r - stone_mm * 0.55, 0.2),
                          (halo_r - stone_mm * 0.55, -0.55)]
            plate = ok.revolve_profile(plate_prof, "halo_plate")
            plate = plate.rotate((0, 0, 0), (1, 0, 0), -90.0).translate((0, y, 0))
            beads.append(plate)
        except Exception as exc:
            warnings.append(f"halo plate failed: {exc}")
    return comps, beads


def _pave(spec: RingSpec, ro: float, t: float, width: float, warnings: list,
          full_circle: bool, count: int | None = None) -> list[Component]:
    comps: list[Component] = []
    stone = spec.pave_stone_mm if not full_circle else spec.pave_stone_mm
    if full_circle:
        n = count or spec.eternity_count
        angles = [2 * math.pi * i / n for i in range(n)]
    else:
        n = spec.pave_count_per_side
        # stones are placed on the shoulders, clear of the head (>= 26 deg away)
        spread = math.radians(min(52.0, 10.0 * n))
        angles = []
        for side in (-1, 1):
            for i in range(n):
                angles.append(math.pi / 2 + side * (math.radians(26.0) + spread * (i / max(n - 1, 1))))
    for i, a in enumerate(sorted(angles)):
        normal = np.array([math.cos(a), math.sin(a), 0.0])
        pos = normal * (ro + 0.12)
        b = build_gem("round_brilliant", stone, spec.gem_id)
        m = place(b.mesh, normal, pos)
        comps.append(Component(
            id=f"pave_stone_{i}", kind="gem", material_id=spec.gem_id, material_type="gem",
            mesh=m, parent="pave", provenance="USER_SUPPLIED", confidence=0.7,
            params={"width_mm": stone, "carat": round(b.carat, 4),
                    "azimuth_deg": round(math.degrees(a) % 360, 2)},
            assumptions=["Stones sit on the radial normal of the band centreline; "
                         "seat depth is cut with spheres, beads are cosmetic metal.",
                         "Pave spacing is uniform - real bead setting varies with stone size."]))
        if OCP_AVAILABLE:
            try:
                seat = ok.sphere(stone * 0.46, centre=tuple(normal * (ro - stone * 0.18)),
                                 label=f"pave_seat_{i}")
                comps.append(Component(id=f"pave_seat_{i}", kind="tooling",
                                       material_id=spec.metal_id, material_type="metal",
                                       brep=seat, provenance="USER_SUPPLIED", confidence=0.7,
                                       params={"note": "sphere seat cutter"}))
                for k in (-1, 1):
                    ba = a + k * math.radians(360.0 / max(len(angles), 1)) * 0.5
                    bn = np.array([math.cos(ba), math.sin(ba), 0.0])
                    bead = ok.sphere(stone * 0.14, centre=tuple(bn * (ro + stone * 0.12)),
                                     label=f"pave_bead_{i}_{k}")
                    comps.append(Component(id=f"pave_bead_{i}_{k}", kind="bead",
                                           material_id=spec.metal_id, material_type="metal",
                                           brep=bead, provenance="USER_SUPPLIED",
                                           confidence=0.6,
                                           params={"diameter_mm": round(stone * 0.28, 3)}))
            except Exception as exc:
                warnings.append(f"pave seat {i} failed: {exc}")
    return comps


def _three_stone(spec: RingSpec, size, ri: float, t: float, ro: float,
                 warnings: list) -> list[Component]:
    comps: list[Component] = []
    from .gemstone import estimate_width_for_carat
    w_side = estimate_width_for_carat(float(spec.side_carat), spec.gem_cut, spec.gem_id)
    r_eq_side = w_side / 2.0
    offset = math.radians(34.0)
    for k, side in enumerate((-1, 1)):
        a = math.pi / 2 + side * offset
        normal = np.array([math.cos(a), math.sin(a), 0.0])
        pos = normal * (ro + 0.1 + w_side * 0.55)
        b = build_gem(spec.gem_cut, w_side, spec.gem_id)
        m = place(b.mesh, normal, pos)
        comps.append(Component(
            id=f"side_stone_{k}", kind="gem", material_id=spec.gem_id, material_type="gem",
            mesh=m, parent="head", provenance="USER_SUPPLIED", confidence=0.8,
            params={"width_mm": round(w_side, 3), "carat": round(b.carat, 4),
                    "azimuth_deg": round(math.degrees(a) % 360, 2)},
            assumptions=["Side stones are tilted onto the radial normal; three-stone "
                         "angle is a design parameter, not measured from a reference."]))
        if OCP_AVAILABLE and spec.prong_count:
            try:
                for i in range(4):
                    pa = a + 2 * math.pi * i / 4
                    cx = math.cos(pa) * (r_eq_side * 1.05)
                    cy = math.sin(pa) * (r_eq_side * 1.05)
                    base = normal * ro
                    path = [tuple(base + np.array([cx * 0.2, cy * 0.2, 0])),
                            tuple(normal * (ro + w_side * 0.35) + np.array([cx, cy, 0]) * 0.8),
                            tuple(pos + np.array([cx, cy, 0]) * 0.9)]
                    pb = ok.pipe_along_path(path, spec.prong_diameter_mm / 2.2,
                                            f"side_prong_{k}_{i}")
                    comps.append(Component(id=f"side_prong_{k}_{i}", kind="prong",
                                           material_id=spec.metal_id, material_type="metal",
                                           brep=pb, parent="head",
                                           provenance="USER_SUPPLIED", confidence=0.7))
            except Exception as exc:
                warnings.append(f"side prongs {k} failed: {exc}")
    return comps


def _milgrain(spec: RingSpec, ri: float, t: float, width: float) -> Component:
    beads = []
    n = max(48, int(2 * math.pi * (ri + t) / 0.55))
    for k, z in enumerate((-width / 2 + 0.18, width / 2 - 0.18)):
        for i in range(n):
            a = 2 * math.pi * i / n
            r = ri + t * 0.5
            beads.append(ok.sphere(0.11, centre=(r * math.cos(a), r * math.sin(a), z),
                                   label=f"milgrain_{k}_{i}"))
    used = beads[:90]  # keep booleans bounded; documented limitation
    fused = used[0]
    for b in used[1:]:
        try:
            fused = fused.boolean(b, "fuse")
        except Exception:
            continue
    return Component(id="milgrain", kind="detail", material_id=spec.metal_id,
                     material_type="metal", brep=fused, provenance="USER_SUPPLIED",
                     confidence=0.5,
                     params={"bead_diameter_mm": 0.22, "beads_per_edge": len(used) // 2},
                     assumptions=["Milgrain is real fused geometry (not a texture); "
                                  "bead count is capped at 90 for boolean stability."])


def _groove_cutter(ri: float, t: float, width: float):
    r_mid = ri + t * 0.5
    prof = [(r_mid - 0.25, -width / 2 + 0.4), (r_mid + 0.25, -width / 2 + 0.4),
            (r_mid + 0.25, -width / 2 + 0.75), (r_mid - 0.25, -width / 2 + 0.75),
            (r_mid - 0.25, -width / 2 + 0.4)]
    return ok.revolve_profile(prof, "groove_cutter")


# ---------------------------------------------------------------------------
# resizing
# ---------------------------------------------------------------------------
def resize(spec: RingSpec, size_system: str, size_value, assembly_id: str = "ring") -> Assembly:
    new_spec = RingSpec(**{**spec.to_dict(), "size_system": size_system, "size_value": size_value})
    new_spec.validate()
    return build_ring(new_spec, assembly_id)


def resize_report(old: Assembly, new: Assembly) -> dict:
    """Explicit before/after for everything a resize is expected to change."""
    def stone(a):
        for c in a.components:
            if c.id == "center_stone":
                return c.params
        return None

    def shank(a):
        for c in a.components:
            if c.id == "shank":
                return c.params
        return None

    so, sn = stone(old), stone(new)
    ko, kn = shank(old), shank(new)
    unchanged = []
    changed = []
    if so and sn:
        for key in ("width_mm", "depth_mm", "carat", "facets", "cut"):
            if key in so and key in sn:
                (unchanged if so[key] == sn[key] else changed).append(f"stone.{key}")
    if ko and kn:
        for key in ("inner_diameter_mm", "outer_diameter_mm"):
            if ko.get(key) != kn.get(key):
                changed.append(f"shank.{key}")
        for key in ("band_width_mm", "band_thickness_mm", "profile"):
            if ko.get(key) == kn.get(key):
                unchanged.append(f"shank.{key}")
    prongs_old = len(old.by_kind("prong"))
    prongs_new = len(new.by_kind("prong"))
    (unchanged if prongs_old == prongs_new else changed).append("prong_count")
    m_old = old.mass_report()["total_mass_g"]
    m_new = new.mass_report()["total_mass_g"]
    return {
        "from": old.params["size"], "to": new.params["size"],
        "changed": changed, "unchanged": unchanged,
        "mass_g_before": m_old, "mass_g_after": m_new,
        "mass_delta_g": round((m_new or 0) - (m_old or 0), 4),
        "method": "parametric rebuild (new inner radius, same band section) - NOT a uniform scale",
        "max_radius_scale": None,
    }


def size_family(spec: RingSpec, system: str, values: list, build_geometry: bool = False) -> list[dict]:
    out = []
    for v in values:
        s = sizing.parse(system, v)
        row = {"requested": v, "system": system, **s.as_dict()}
        if build_geometry:
            a = build_ring(RingSpec(**{**spec.to_dict(), "size_system": system, "size_value": v}))
            row["mass_g"] = a.mass_report()["total_mass_g"]
            row["components"] = len(a.components)
        out.append(row)
    return out
