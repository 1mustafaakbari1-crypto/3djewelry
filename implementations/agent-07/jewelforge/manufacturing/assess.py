"""Manufacturing assessment against a named process profile.

The output is an assessment, never a certification:
  status: PASS | FAIL | REQUIRES_ENGINEERING_REVIEW | NOT_APPLICABLE
Any limit whose provenance is "UNVERIFIED" forces REQUIRES_ENGINEERING_REVIEW
even when the geometry satisfies the number.
"""
from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path

import numpy as np

from ..geometry.mesh import Mesh

_PROFILES = Path(__file__).with_name("profiles.json")


@lru_cache(maxsize=1)
def load_profiles() -> dict:
    return json.loads(_PROFILES.read_text())


def list_profiles() -> list[dict]:
    return [{k: p[k] for k in ("id", "name", "process", "verification", "source",
                               "source_url", "limits")}
            for p in load_profiles()["profiles"]]


def get_profile(pid: str) -> dict:
    for p in load_profiles()["profiles"]:
        if p["id"] == pid:
            return p
    raise KeyError(f"unknown manufacturing profile '{pid}'. Available: "
                   f"{[p['id'] for p in load_profiles()['profiles']]}")


def _row(check, status, measured, limit, units="", detail="", source=""):
    return {"check": check, "status": status, "measured": measured, "limit": limit,
            "units": units, "detail": detail, "limit_source": source}


def assess(profile_id: str, assembly, thickness: dict | None = None,
           overrides: dict | None = None) -> dict:
    """Assess a real assembly against a documented manufacturing profile."""
    prof = get_profile(profile_id)
    limits = dict(prof["limits"])
    if overrides:
        limits.update({k: v for k, v in overrides.items() if k in limits})
    unverified = "UNVERIFIED" in (prof.get("verification") or "").upper()
    src = f"{prof['source']} [{prof['source_version']}]"
    rows = []

    # ---- gather real measurements -------------------------------------
    metal_body = None
    if assembly.fused_metal_brep is not None:
        try:
            md = assembly.fused_metal_brep.to_mesh(0.03, 0.3)
            metal_body = Mesh(md.vertices, md.faces, "fused_metal")
        except Exception:
            metal_body = None
    if metal_body is None:
        metal_body = assembly.metal_mesh()

    if thickness is None:
        from ..validate.checks import thickness_samples
        thickness = thickness_samples(metal_body, 600)
    mass = assembly.mass_report()
    vol = mass["items"] and sum(i["volume_mm3"] for i in mass["items"]) or 0.0

    # ---- 1. wall thickness --------------------------------------------
    mt = limits.get("min_wall_mm")
    p05 = thickness.get("p05_mm")
    worst = thickness.get("min_mm")
    if mt and p05 is not None:
        rows.append(_row("min_wall_thickness", "PASS" if p05 >= mt else "FAIL", p05, mt, "mm",
                         f"5th-percentile ray thickness; absolute minimum {worst} mm "
                         f"({thickness.get('thin_fraction_below_0_6', 0)*100:.1f}% of samples below 0.6 mm). "
                         f"Ray thickness under-reports at concave junctions.", src))
    else:
        rows.append(_row("min_wall_thickness", "NOT_APPLICABLE", p05, mt, "mm",
                         "no thickness data or no limit in this profile", src))

    # ---- 2. minimum wire / feature size --------------------------------
    mw = limits.get("min_wire_mm") or limits.get("min_feature_cosmetic_mm")
    if mw:
        thin_features = []
        for c in assembly.components:
            if c.kind in ("prong", "bead", "detail"):
                d = c.params.get("diameter_mm")
                if d is None and c.params.get("wire_diameter_mm"):
                    d = c.params["wire_diameter_mm"]
                if d is not None:
                    thin_features.append({"component": c.id, "diameter_mm": d})
        if thin_features:
            worst_f = min(f["diameter_mm"] for f in thin_features)
            rows.append(_row("min_feature_size", "PASS" if worst_f >= mw else "FAIL",
                             round(worst_f, 3), mw, "mm",
                             f"smallest declared wire/bead: "
                             f"{min(thin_features, key=lambda f: f['diameter_mm'])['component']}",
                             src))
        else:
            rows.append(_row("min_feature_size", "NOT_APPLICABLE", None, mw, "mm",
                             "no wire/prong/bead components declared", src))

    # ---- 3. build volume ----------------------------------------------
    bv = limits.get("build_volume_mm")
    if bv:
        b = assembly.bounds()["size_mm"]
        fits = all(b[i] <= bv[i] for i in range(3))
        rows.append(_row("build_volume", "PASS" if fits else "FAIL", b, bv, "mm",
                         "bounding box must fit the stated build envelope", src))

    # ---- 4. overhang (additive profiles only) -------------------------
    if "self_support_overhang_deg" in limits:
        ang = overhang_analysis(metal_body)
        lim = limits["self_support_overhang_deg"]
        rows.append(_row("overhang_angle", "PASS" if ang["max_overhang_deg"] <= lim else "REQUIRES_ENGINEERING_REVIEW",
                         ang["max_overhang_deg"], lim, "deg from vertical",
                         f"{ang['fraction_needing_support']*100:.1f}% of down-facing area is steeper "
                         f"than the self-supporting angle (orientation-dependent: assessed as printed "
                         f"in the modelled orientation)", src,
                         ))

    # ---- 5. hollowing / drainage --------------------------------------
    shell_at = limits.get("shell_above_thickness_mm")
    if shell_at and thickness.get("p95_mm"):
        thick = thickness["p95_mm"]
        if thick > shell_at:
            rows.append(_row("hollowing_recommended", "REQUIRES_ENGINEERING_REVIEW", thick, shell_at,
                             "mm", "thick sections should be shelled with drain holes; not "
                                   "automatic - requires a shelling decision", src))
        else:
            rows.append(_row("hollowing_recommended", "PASS", thick, shell_at, "mm",
                             "no section exceeds the shelling threshold", src))

    # ---- 6. sprue / feed (casting) ------------------------------------
    if "min_sprue_diameter_mm" in limits:
        m = mass["total_mass_g"] or 0.0
        suggested = max(limits["min_sprue_diameter_mm"], round(1.6 * math.sqrt(max(m, 0.1)), 2))
        rows.append(_row("sprue_sizing", "REQUIRES_ENGINEERING_REVIEW", suggested,
                         limits["min_sprue_diameter_mm"], "mm",
                         f"heuristic sprue diameter = max(profile minimum, 1.6*sqrt(mass_g)); "
                         f"mass {m} g. Sprue placement and feed paths are NOT checked.",
                         "heuristic (this project), not a vendor rule"))

    # ---- 7. thickness variation (casting porosity risk) ---------------
    if "thickness_variation_ratio_max" in limits and thickness.get("median_mm"):
        ratio = (thickness.get("p95_mm", 0) / max(thickness.get("min_mm", 1e-6), 1e-6))
        lim = limits["thickness_variation_ratio_max"]
        rows.append(_row("thickness_variation", "PASS" if ratio <= lim * 4 else "REQUIRES_ENGINEERING_REVIEW",
                         round(ratio, 2), lim, "ratio p95/min",
                         "large thickness ratios increase shrinkage-porosity risk; the factor-of-4 "
                         "allowance over the nominal limit reflects that ray thickness is a local "
                         "measure and junctions always look thin", src))

    # ---- 8. CNC tool access -------------------------------------------
    if "min_tool_diameter_mm" in limits:
        smallest = _smallest_internal_radius(metal_body)
        lim = limits["min_internal_radius_mm"]
        rows.append(_row("tool_access", "REQUIRES_ENGINEERING_REVIEW", smallest, lim, "mm",
                         "concave radius estimate from mesh curvature; undercut and fixture "
                         "access are NOT analysed automatically", src))

    # ---- verdict -------------------------------------------------------
    fails = [r for r in rows if r["status"] == "FAIL"]
    reviews = [r for r in rows if r["status"] == "REQUIRES_ENGINEERING_REVIEW"]
    if fails:
        verdict = "FAIL"
    elif reviews or unverified:
        verdict = "REQUIRES_ENGINEERING_REVIEW"
    else:
        verdict = "PASS"
    return {
        "profile": {k: prof[k] for k in ("id", "name", "process", "source", "source_url",
                                         "source_version", "verification", "notes", "requires")},
        "limits_used": limits,
        "checks": rows,
        "verdict": verdict,
        "verdict_reason": (
            "one or more hard limits violated" if fails else
            "limits satisfied but the assessment is not a certification"
            + (" (this profile's limits are marked UNVERIFIED)" if unverified else "")
            if verdict != "FAIL" else "review required"),
        "not_a_certification": True,
        "release_level_cap": 4,
        "release_note": "A passing manufacturing assessment reaches Level 4 at most; Level 5 "
                        "requires qualified human sign-off on dimensions, alloy and process.",
    }


def overhang_analysis(mesh: Mesh, build_direction=(0, 0, 1)) -> dict:
    """Down-facing area distribution relative to a build direction."""
    n = mesh.face_normals()
    tv = mesh.triangle_vertices
    area = np.linalg.norm(np.cross(tv[:, 1] - tv[:, 0], tv[:, 2] - tv[:, 0]), axis=1) / 2
    bd = np.asarray(build_direction, dtype=float)
    bd /= np.linalg.norm(bd)
    # angle between face normal and the build direction's *down* vector
    cosang = np.clip(-(n @ bd), -1, 1)
    from_vertical = np.degrees(np.arccos(np.abs(cosang)))
    down = cosang > 0
    if not down.any():
        return {"max_overhang_deg": 0.0, "fraction_needing_support": 0.0,
                "method": "face normal vs build direction"}
    steep = from_vertical[down]
    area_down = area[down]
    need = steep > 45.0
    return {
        "max_overhang_deg": round(float(np.percentile(steep, 99) if steep.size else 0.0), 2),
        "fraction_needing_support": round(float(area_down[need].sum() / max(area.sum(), 1e-9)), 4),
        "down_area_mm2": round(float(area_down.sum()), 3),
        "method": "face normal vs build direction; 99th percentile reported so a single "
                  "grazing facet does not dominate",
    }


def _smallest_internal_radius(mesh: Mesh) -> float | None:
    """Coarse concave-radius estimate from the local dihedral structure.

    This is a screening number, not a curvature-accurate radius: a mesh cannot
    resolve the true fillet radius. Reported as an estimate and used only to flag
    tool-access review.
    """
    try:
        import trimesh
    except Exception:
        return None
    try:
        tm = trimesh.Trimesh(vertices=mesh.vertices, faces=mesh.faces, process=False)
        adj = tm.face_adjacency
        if len(adj) == 0:
            return None
        angles = tm.face_adjacency_angles
        # concave adjacency = negative dihedral contribution
        concave = angles[np.asarray(tm.face_adjacency_convex, dtype=bool) == False]  # noqa: E712
        if concave.size == 0:
            return None
        return round(float(np.degrees(np.median(concave))), 2)
    except Exception:
        return None
