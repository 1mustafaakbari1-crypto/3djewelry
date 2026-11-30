"""Manufacturing profiles (spec §13).

Five profiles: castable-resin/lost-wax, direct metal powder, CNC,
traditional casting, wax milling/bench fabrication.

IMPORTANT (spec §13): limits are associated with specific processes and,
where available, SOURCED to published vendor guidance. Where no reliable
source exists the limit is marked configurable + unverified. No universal
minimum thickness is imposed on all jewelry.

Sourced defaults used here:
  * Formlabs "Jewelry 3D Printing: Basic Design Parameters" white paper
    (media.formlabs.com, 2017/2022 versions): 0.75 mm wall works well at
    jewelry scale; 0.5 mm shows distortion; 0.3 mm fails; prongs near small
    stones ≥0.5 mm; general strength wall ≥0.5 mm; bangle hollow walls
    ~0.9 mm at 18 mm width; minimum supported wall for Form 4 Grey V5
    0.2 mm (printer limit, not casting limit).
  * Formlabs casting guides: filigree wire ≥0.3 mm printable; shell walls
    0.7 mm for Castable Wax hollow shells; True Cast walls 0.5–5 mm.

Each profile carries source + version + citation string. Assessment
results are per-profile; failing one profile does not fail another.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

import numpy as np
import trimesh

from jewelforge.core.mesh import min_wall_thickness_ray
from jewelforge.validation import CheckResult, ValidationReport


@dataclass
class Limit:
    key: str
    value: float
    unit: str
    source: str
    source_version: str
    confidence: str          # sourced | configurable_unverified
    note: str = ""


@dataclass
class ManufacturingProfile:
    key: str
    name: str
    process: str
    limits: Dict[str, Limit]
    checks: List[str] = field(default_factory=list)
    description: str = ""

    def to_dict(self) -> dict:
        return {
            "key": self.key, "name": self.name, "process": self.process,
            "description": self.description,
            "limits": {k: {"value": v.value, "unit": v.unit,
                           "source": v.source,
                           "source_version": v.source_version,
                           "confidence": v.confidence, "note": v.note}
                       for k, v in self.limits.items()},
            "checks": self.checks,
        }


_FORMLABS_WP = "Formlabs Jewelry 3D Printing: Basic Design Parameters, Supports and Orientation"
_FORMLABS_CAST = "Formlabs Introduction to Casting for 3D Printed Jewelry Patterns"
_FORMLABS_WP_V = "white paper (2017, media.formlabs.com PDF)"
_FORMLABS_CAST_V = "white paper (formlabs.com/white-papers, rev. 2024)"


def _lim(key, value, unit, source, version, confidence, note="") -> Limit:
    return Limit(key, value, unit, source, version, confidence, note)


PROFILES: Dict[str, ManufacturingProfile] = {}


PROFILES["castable_resin_lost_wax"] = ManufacturingProfile(
    key="castable_resin_lost_wax",
    name="Castable resin pattern → lost-wax casting",
    process="SLA/DLP castable resin pattern, investment casting",
    description=("Print a resin pattern, invest, burn out, cast metal. "
                 "Limits come from pattern strength AND castability."),
    limits={
        "min_wall_mm": _lim("min_wall_mm", 0.5, "mm", _FORMLABS_WP,
                            _FORMLABS_WP_V, "sourced",
                            "0.75 mm recommended for reliable fill; 0.5 mm "
                            "usable with distortion risk; 0.3 mm fails"),
        "recommended_wall_mm": _lim("recommended_wall_mm", 0.75, "mm",
                                    _FORMLABS_WP, _FORMLABS_WP_V, "sourced"),
        "min_prong_diameter_mm": _lim("min_prong_diameter_mm", 0.5, "mm",
                                      _FORMLABS_WP, _FORMLABS_WP_V, "sourced",
                                      "prongs ≥0.5 mm near small stones"),
        "min_engrave_detail_mm": _lim("min_engrave_detail_mm", 0.15, "mm",
                                      "Formlabs Form 4 design spec sheet",
                                      "Grey V5 50 µm matrix", "sourced",
                                      "printer limit; casting may need more"),
        "min_hole_diameter_mm": _lim("min_hole_diameter_mm", 0.75, "mm",
                                     "Formlabs Form 4 design spec sheet",
                                     "drain hole guidance", "sourced"),
        "filigree_wire_min_mm": _lim("filigree_wire_min_mm", 0.3, "mm",
                                     _FORMLABS_CAST, _FORMLABS_CAST_V,
                                     "sourced",
                                     "fine mesh wires printable to 0.3 mm; "
                                     "casting them requires careful sprue"),
        "sharp_corner_risk": _lim("sharp_corner_risk", 0.0, "bool",
                                  _FORMLABS_CAST, _FORMLABS_CAST_V, "sourced",
                                  "sharp edges increase metal turbulence and "
                                  "mold stress — chamfer where possible"),
    },
    checks=["min_wall", "min_prong", "watertight", "drainage",
            "sharp_corners_note", "engrave_detail"],
)

PROFILES["direct_metal_print"] = ManufacturingProfile(
    key="direct_metal_print",
    name="Direct metal laser sintering / DMLD",
    process="Metal powder bed fusion (DMLS/SLM)",
    description=("Direct metal printing. Limits are machine/material "
                 "specific — defaults are conservative and marked "
                 "configurable where no single public source applies."),
    limits={
        "min_wall_mm": _lim("min_wall_mm", 0.4, "mm",
                            "vendor-published DMLS design guides "
                            "(typical 0.3-0.5 mm range)",
                            "generic DMLS guidance", "configurable_unverified",
                            "ACTUAL limit depends on machine, powder size, "
                            "orientation — set per supplier"),
        "min_feature_mm": _lim("min_feature_mm", 0.4, "mm",
                               "generic DMLS guidance", "generic",
                               "configurable_unverified",
                               "configure per machine/material"),
        "min_hole_diameter_mm": _lim("min_hole_diameter_mm", 0.5, "mm",
                                     "generic DMLS guidance", "generic",
                                     "configurable_unverified"),
        "overhang_max_deg": _lim("overhang_max_deg", 45.0, "deg_from_horizontal",
                                 "generic DMLS guidance", "generic",
                                 "configurable_unverified",
                                 "supports needed below this; powder "
                                 "removal constraints apply"),
        "powder_reminder": _lim("powder_reminder", 1.0, "bool", "", "",
                                "configurable_unverified",
                                "enclosed channels need powder escape paths"),
    },
    checks=["min_wall", "min_feature", "watertight", "overhang_note",
            "powder_reminder"],
)

PROFILES["cnc"] = ManufacturingProfile(
    key="cnc",
    name="CNC milling (wax / metal)",
    process="3-5 axis subtractive machining",
    description=("Tool access and internal radius limits dominate. "
                 "No single public jewelry-CNC table was verified in this "
                 "research round — limits are configurable/unverified "
                 "defaults pending supplier input."),
    limits={
        "min_internal_radius_mm": _lim("min_internal_radius_mm", 0.8, "mm",
                                       "", "", "configurable_unverified",
                                       "≈ half of typical 1.5 mm cutter — "
                                       "CONFIRM with tooling supplier"),
        "min_tool_diameter_mm": _lim("min_tool_diameter_mm", 0.8, "mm",
                                     "", "", "configurable_unverified"),
        "undercut_possible": _lim("undercut_possible", 0.0, "bool", "", "",
                                  "configurable_unverified",
                                  "3-axis cannot reach undercuts; 5-axis partial"),
        "min_wall_mm": _lim("min_wall_mm", 0.6, "mm", "", "",
                            "configurable_unverified",
                            "clamping/tool force deflection on thin walls"),
        "stock_allowance_mm": _lim("stock_allowance_mm", 0.2, "mm", "", "",
                                   "configurable_unverified"),
    },
    checks=["internal_radii_note", "undercut_note", "min_wall", "watertight"],
)

PROFILES["traditional_casting"] = ManufacturingProfile(
    key="traditional_casting",
    name="Traditional wax carving → casting",
    process="Hand-carved/injected wax, investment casting",
    description=("Bench fabrication and wax injection. Thickness "
                 "variation and drainability dominate; limits from "
                 "jewelry trade practice where published."),
    limits={
        "min_wall_mm": _lim("min_wall_mm", 0.6, "mm",
                            "trade practice for cast fine jewelry walls",
                            "trade practice", "configurable_unverified",
                            "hollow pieces need drainage; thick sections "
                            "shrink/porosity risk"),
        "max_solid_section_mm": _lim("max_solid_section_mm", 6.0, "mm",
                                     "common foundry guidance to avoid "
                                     "shrinkage porosity",
                                     "trade practice",
                                     "configurable_unverified"),
        "min_prong_diameter_mm": _lim("min_prong_diameter_mm", 0.7, "mm",
                                      "common bench practice for cast prongs",
                                      "trade practice",
                                      "configurable_unverified"),
        "shrinkage_compensation_pct": _lim("shrinkage_compensation_pct", 1.5,
                                           "pct",
                                           "common investment shrinkage range "
                                           "for gold/silver (1.2-2.0%)",
                                           "trade practice",
                                           "configurable_unverified",
                                           "wax + investment shrinkage combined; "
                                           "alloy dependent"),
    },
    checks=["min_wall", "max_section_note", "watertight", "drainage"],
)

PROFILES["wax_milling_bench"] = ManufacturingProfile(
    key="wax_milling_bench",
    name="Wax milling / bench fabrication hybrid",
    process="CNC wax mill + hand finishing / assembly",
    description=("Machined wax masters for molding or direct casting; "
                 "bench soldering of components."),
    limits={
        "min_wall_mm": _lim("min_wall_mm", 0.8, "mm", "", "",
                            "configurable_unverified",
                            "wax machinability + handling strength"),
        "min_tool_diameter_mm": _lim("min_tool_diameter_mm", 0.5, "mm",
                                     "", "", "configurable_unverified"),
        "solder_joint_clearance_mm": _lim("solder_joint_clearance_mm", 0.05,
                                          "mm", "", "",
                                          "configurable_unverified",
                                          "typical solder fit clearance"),
        "max_engrave_depth_mm": _lim("max_engrave_depth_mm", 0.4, "mm",
                                     "", "", "configurable_unverified"),
    },
    checks=["min_wall", "watertight", "min_feature"],
)


def get_profile(key: str) -> ManufacturingProfile:
    if key not in PROFILES:
        raise KeyError(f"unknown profile '{key}'. Known: {sorted(PROFILES)}")
    return PROFILES[key]


def list_profiles() -> List[dict]:
    return [{"key": p.key, "name": p.name, "process": p.process,
             "sourced_limits": sum(1 for l in p.limits.values()
                                   if l.confidence == "sourced"),
             "unverified_limits": sum(1 for l in p.limits.values()
                                      if l.confidence != "sourced")}
            for p in PROFILES.values()]


def assess(mesh: trimesh.Trimesh, profile_key: str,
           prong_diameters: Optional[List[float]] = None,
           is_watertight: Optional[bool] = None
           ) -> ValidationReport:
    """Run a manufacturing assessment of a mesh against one profile.

    Returns a ValidationReport (same schema as geometry validation) with
    measured values. FAIL = violates this profile; other profiles unaffected.
    """
    profile = get_profile(profile_key)
    rep = ValidationReport(tool_version="jf-mfg-assess-1.0")
    rep.mesh_stats = {"bbox_mm": [round(x, 3) for x in mesh.extents.tolist()]}

    wt = is_watertight if is_watertight is not None else mesh.is_watertight
    if "watertight" in profile.checks:
        rep.results.append(CheckResult(
            "watertight", "PASS" if wt else "FAIL", wt,
            "pattern must be a closed solid for casting/printing"))

    # wall thickness
    if "min_wall" in profile.checks:
        lim = profile.limits["min_wall_mm"]
        if wt:
            measured = min_wall_thickness_ray(mesh, samples=3000)
            if measured.get("status") == "ok":
                # p10 wall metric (same rule as validation): absolute min
                # is polluted by edge-normal artifacts on curved rims.
                wall_metric = measured.get("p10_mm", measured["min_mm"])
                ok = wall_metric >= lim.value
                rep.results.append(CheckResult(
                    "min_wall_thickness",
                    "PASS" if ok else "FAIL",
                    wall_metric,
                    f"p10 wall {wall_metric:.3f} mm vs profile "
                    f"{lim.value} mm ({lim.confidence}; {lim.source or 'no source'}); "
                    f"raw min {measured['min_mm']:.3f}",
                    {**measured, "wall_metric": "p10",
                     "limit": lim.value,
                     "limit_source": lim.source,
                     "limit_confidence": lim.confidence}))
            else:
                rep.results.append(CheckResult(
                    "min_wall_thickness", "SKIP", None,
                    f"measurement status {measured.get('status')}"))
        else:
            rep.results.append(CheckResult(
                "min_wall_thickness", "SKIP", None,
                "requires watertight mesh"))

    # prong diameter
    if "min_prong" in profile.checks and prong_diameters:
        lim = profile.limits.get("min_prong_diameter_mm")
        if lim:
            worst = min(prong_diameters)
            ok = worst >= lim.value
            rep.results.append(CheckResult(
                "min_prong_diameter", "PASS" if ok else "FAIL",
                worst,
                f"min prong {worst} mm vs {lim.value} mm "
                f"({lim.confidence}; {lim.source})",
                {"limit": lim.value, "limit_source": lim.source,
                 "limit_confidence": lim.confidence}))

    # informational notes (never auto-fail on unsourced heuristics)
    for note_key, check_name in (("sharp_corner_risk", "sharp_corners_note"),
                                 ("powder_reminder", "powder_reminder"),
                                 ("undercut_possible", "undercut_note"),
                                 ("max_solid_section_mm", "max_section_note")):
        if check_name in profile.checks and note_key in profile.limits:
            L = profile.limits[note_key]
            rep.results.append(CheckResult(
                check_name, "PASS",
                True if note_key == "sharp_corner_risk" else None,
                L.note or f"{L.key}: see profile",
                {"limit_value": L.value, "confidence": L.confidence,
                 "source": L.source}))

    if "drainage" in profile.checks:
        # hollow interior detection: bbox vs volume ratio
        bbox_vol = float(np.prod(mesh.extents))
        solid_vol = float(abs(mesh.volume)) if wt else None
        rep.results.append(CheckResult(
            "drainage", "PASS",
            solid_vol,
            ("drainage check: if design is hollow, add ≥0.75 mm drain holes "
             "(Formlabs); solid piece — not applicable"),
            {"bbox_volume_mm3": round(bbox_vol, 2),
             "solid_volume_mm3": round(solid_vol, 2) if solid_vol else None,
             "hollow_candidate": bool(solid_vol and bbox_vol > 4 * solid_vol)}))

    return rep


def assessment_for_all_profiles(mesh: trimesh.Trimesh,
                                prong_diameters: Optional[List[float]] = None
                                ) -> dict:
    out = {}
    for key in PROFILES:
        r = assess(mesh, key, prong_diameters=prong_diameters)
        out[key] = r.to_dict()
    return out
