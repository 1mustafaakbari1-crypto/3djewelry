"""Manufacturing profiles and process assessment.

Position taken by this implementation, and enforced in code:

**There is no universal minimum wall thickness for jewellery.** Limits depend on the
process, the machine, the material and the supplier. Every profile below therefore carries
an explicit ``limits_status``:

    "sourced"      - a published figure we could cite, with the citation
    "configurable" - no reliable public source was available; the number is a placeholder
                     the operator MUST replace with the value from their own supplier
    "unverified"   - not even a typical industry figure could be justified

The assessment output always names the profile version and the limits status, so a
"passing" report can never be mistaken for a certification. Final release is
ENGINEERING-REVIEWED only after a qualified human signs off (level 5 in RELEASE.md).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import trimesh

from .inspect.validate import measure_min_wall


@dataclass
class ProcessProfile:
    id: str
    name: str
    limits_status: str
    min_feature_mm: float | None
    min_wall_mm: float | None
    max_overhang_deg: float | None
    supports_required: bool | None
    drainage_required: bool | None
    notes: list[str] = field(default_factory=list)
    source: str = ""
    review_required: bool = True

    def as_dict(self) -> dict:
        return {
            "id": self.id, "name": self.name, "limits_status": self.limits_status,
            "min_feature_mm": self.min_feature_mm, "min_wall_mm": self.min_wall_mm,
            "max_overhang_deg": self.max_overhang_deg,
            "supports_required": self.supports_required,
            "drainage_required": self.drainage_required,
            "notes": self.notes, "source": self.source,
            "review_required": self.review_required,
        }


# NOTE ON SOURCING: the numbers marked "typical" below are widely published *industry
# rules of thumb*. They are NOT equipment-specific limits and must not be used as
# acceptance criteria without the supplier's own datasheet. The honest label for them is
# "configurable default, unverified for your machine".
PROFILES: dict[str, ProcessProfile] = {
    "castable_resin": ProcessProfile(
        id="castable_resin",
        name="Castable resin + lost-wax casting",
        limits_status="configurable",
        min_feature_mm=0.35,
        min_wall_mm=0.55,
        max_overhang_deg=None,
        supports_required=True,
        drainage_required=True,
        notes=[
            "Default values are industry rules of thumb for castable photopolymer, NOT the "
            "limits of any specific printer or resin. Replace with the resin datasheet.",
            "Check that the printed pattern drains: enclosed volumes need vent holes.",
            "Burnout schedule and flask temperature belong to the foundry, not to this tool.",
            "Fine prongs print but may not fill in casting; the prong root is the usual "
            "casting failure point.",
        ],
        source="Published jewellery-3D-printing guidance (rules of thumb). No machine-specific "
               "datasheet was available in this environment, so limits_status=configurable.",
    ),
    "direct_metal": ProcessProfile(
        id="direct_metal",
        name="Direct metal printing (DMLS/SLM)",
        limits_status="configurable",
        min_feature_mm=0.20,
        min_wall_mm=0.30,
        max_overhang_deg=45.0,
        supports_required=True,
        drainage_required=False,
        notes=[
            "Support removal from inside a closed band and under the basket is the main risk.",
            "Powder removal needs access; enclosed hollows must be vented.",
            "Residual stress / distortion and the need for stress relief are machine specific.",
        ],
        source="Published DMLS design guidance (rules of thumb). Machine and alloy specific "
               "limits must come from the service provider.",
    ),
    "cnc": ProcessProfile(
        id="cnc",
        name="CNC milling",
        limits_status="unverified",
        min_feature_mm=None,
        min_wall_mm=None,
        max_overhang_deg=None,
        supports_required=False,
        drainage_required=False,
        notes=[
            "No general minimum is asserted: the limit is the smallest tool the shop will "
            "run and the internal radius that tool can reach.",
            "Undercuts in a closed ring cannot be machined from a single setup.",
            "This profile therefore only reports tool-access geometry, never a pass/fail on "
            "wall thickness.",
        ],
        source="No reliable universal figure could be sourced; limits intentionally left "
               "unset rather than invented.",
    ),
    "traditional_casting": ProcessProfile(
        id="traditional_casting",
        name="Traditional lost-wax casting",
        limits_status="configurable",
        min_feature_mm=0.40,
        min_wall_mm=0.60,
        max_overhang_deg=None,
        supports_required=False,
        drainage_required=True,
        notes=[
            "Fed by a sprue; thin sections may not fill before the metal freezes.",
            "Thickness transitions should be gradual to avoid shrinkage porosity.",
        ],
        source="Bench rules of thumb. Foundry specific.",
    ),
    "wax_milling": ProcessProfile(
        id="wax_milling",
        name="Wax milling",
        limits_status="unverified",
        min_feature_mm=None,
        min_wall_mm=None,
        max_overhang_deg=None,
        supports_required=False,
        drainage_required=False,
        notes=["Dominated by tool access and wax brittleness; no general limits asserted."],
        source="No sourced universal limits.",
    ),
}


def assess(mesh: trimesh.Trimesh, profile_id: str, metal_only: bool = True,
           prong_contacts: list | None = None,
           drawn_min_wall_mm: float | None = None) -> dict:
    """Run the checks a profile actually supports, and say which ones it cannot run.

    ``prong_contacts`` is the CAD engine's per-prong stone-overlap record
    (``build["prong_stone_contact"]``). When given, a prong that does not touch its
    stone fails the assessment: a stone held by nothing is not a wearable item.

    ``drawn_min_wall_mm`` is the thinnest wall the MODEL was drawn to. When a builder can
    state it, it decides the wall check; otherwise the ray-based probe does. The probe is
    a sample of a stochastic estimator and has been observed to move by 40% between
    designs whose drawn walls were the same, so a reproducible dimension is preferred
    where one exists.
    """
    prof = PROFILES.get(profile_id)
    if prof is None:
        raise KeyError(f"unknown profile {profile_id!r}; available {sorted(PROFILES)}")

    results: list[dict] = []

    def add(check, status, value=None, unit="", detail="", method=""):
        results.append({"check": check, "status": status, "value": value, "unit": unit,
                        "detail": detail, "method": method})

    # --- watertight / manifold (always applicable) ---
    add("watertight", "pass" if mesh.is_watertight else "fail", bool(mesh.is_watertight),
        detail="a non-watertight solid cannot be sliced reliably",
        method="every edge shared by exactly two triangles")
    add("winding_consistent", "pass" if mesh.is_winding_consistent else "fail",
        bool(mesh.is_winding_consistent), method="normals consistently outward")

    comps = mesh.split(only_watertight=False)
    small = [c for c in comps if abs(float(c.volume)) < 0.05]
    add("no_floating_fragments", "pass" if not small else "warn", len(small), "components",
        detail="fragments below 0.05 mm3 are unusable as printed parts",
        method="connected component volumes")

    # --- wall thickness (only if the profile has a limit) ---
    if prof.min_wall_mm is not None:
        from .inspect.validate import measure_wall_distribution
        wd = measure_wall_distribution(mesh)
        if not wd.get("available"):
            add("min_wall", "info", detail=wd.get("reason", "not measurable"))
        else:
            # The MINIMUM ray hit is a single worst-case sample; the 2nd percentile is the
            # robust screen. Both are reported and the pass/fail uses the 2nd percentile,
            # with the true minimum shown so a thin spot can never be hidden.
            drawn = drawn_min_wall_mm
            if drawn is not None:
                # A DRAWN wall, when the caller can supply one, is the quantity a caster
                # measures and the only one that is reproducible: it is a dimension of the
                # model, not a sample. The ray probe's 2nd percentile is still reported next
                # to it, because it is useful evidence - but on this project it has been
                # seen to swing 0.489 -> 0.699 mm between designs whose drawn web was
                # identical, so it cannot carry a pass/fail on its own.
                status = "pass" if drawn >= prof.min_wall_mm else "fail"
                add("min_wall", status, drawn, "mm",
                    detail=(f"profile limit {prof.min_wall_mm} mm ({prof.limits_status}); "
                            f"DRAWN minimum wall {drawn} mm (the modelled dimension); "
                            f"ray probe for reference: min {wd['min_mm']} / "
                            f"p2 {wd['p2_mm']} / median {wd['median_mm']} mm"),
                    method="drawn geometry; ray probe reported for comparison")
            else:
                status = "pass" if wd["p2_mm"] >= prof.min_wall_mm else "fail"
                add("min_wall", status, wd["p2_mm"], "mm",
                    detail=(f"profile limit {prof.min_wall_mm} mm ({prof.limits_status}); "
                            f"distribution: min {wd['min_mm']} / p10 {wd['p10_mm']} / "
                            f"median {wd['median_mm']} mm over {wd['samples_used']} rays"),
                    method="ray cast inward from sampled faces, 2nd percentile")
            add("min_wall_worst_sample", "info", wd["min_mm"], "mm",
                detail="single worst ray sample, reported for inspection rather than pass/fail",
                method="minimum of all inward rays")
    else:
        add("min_wall", "not_run", detail="this profile asserts no wall-thickness limit")

    # --- prong grip: a prong that does not contact its stone is not a setting ---
    if prong_contacts is not None:
        bad = [c for c in prong_contacts if not c.get("contact_mm3")]
        add("prong_grip", "pass" if not bad else "fail", len(prong_contacts) - len(bad),
            "prongs in contact",
            detail=("every prong overlaps its stone; a prong with no overlap holds nothing"
                    if not bad else f"{len(bad)} prong(s) do not touch the stone"),
            method="boolean intersection of each prong solid with the stone solid")
        if prong_contacts and all(c.get("contact_mm3") for c in prong_contacts):
            vals = [c["contact_mm3"] for c in prong_contacts]
            add("prong_grip_depth", "info", round(min(vals), 5), "mm3 per prong",
                detail=f"range {min(vals)}-{max(vals)} mm3; grip is intentional overlap, "
                       "not a modelling error",
                method="stone/prong intersection volume per prong")

    # --- minimum feature: thinnest prong measured from geometry ---
    if prof.min_feature_mm is not None:
        # measured proxy: the smallest bbox dimension of each metal component
        feat = min(float(np.min(c.bounds[1] - c.bounds[0])) for c in comps) if comps else None
        add("min_feature", "pass" if feat and feat >= prof.min_feature_mm else "warn",
            None if feat is None else round(feat, 3), "mm",
            detail=f"profile limit {prof.min_feature_mm} mm; measured as the smallest "
                   f"component bounding dimension (a proxy, not a true feature size)",
            method="component bounding boxes")
    else:
        add("min_feature", "not_run", detail="this profile asserts no minimum feature size")

    # --- overhang analysis (for printing profiles) ---
    if prof.max_overhang_deg is not None:
        normals = mesh.face_normals
        areas = mesh.area_faces
        # downward-facing area whose angle from vertical exceeds the limit
        down = -normals[:, 2]
        over = (down > np.cos(np.radians(90 - prof.max_overhang_deg))) & (normals[:, 2] < 0)
        frac = float(areas[over].sum() / max(areas.sum(), 1e-9))
        add("overhang_area_fraction", "warn" if frac > 0.12 else "pass", round(100 * frac, 2), "%",
            detail=f"area steeper than {prof.max_overhang_deg} deg from the build plate; "
                   f"profile-specific support rules apply",
            method="face normal angle, build plate = XY")
    else:
        add("overhang_area_fraction", "not_run", detail="profile does not specify an overhang limit")

    # --- drainage for investment casting ---
    if prof.drainage_required:
        genus = int(mesh.euler_number)
        # a closed ring is genus-1 per through-hole; report it so the operator can see
        add("through_holes", "info", genus, "euler characteristic",
            detail="closed bands and hollows hold investment; vent holes are added at the "
                   "foundry, this tool only reports the topology",
            method="Euler characteristic of the metal solid")

    statuses = [r["status"] for r in results]
    worst = "fail" if "fail" in statuses else ("warn" if "warn" in statuses else "pass")
    return {
        "profile": prof.as_dict(),
        "profile_version": "2026.11.30",
        "results": results,
        "status": worst,
        "limits_disclosure": (
            f"Limits are '{prof.limits_status}'. " +
            ("This tool's defaults are rules of thumb; they are NOT the limits of your "
             "machine or material." if prof.limits_status != "sourced" else
             "Limits are sourced - see the profile record.")
        ),
        "release_note": (
            "A pass here is a PROCESS-ASSESSED result (level 4) at most. Manufacturing "
            "release requires qualified human review (level 5) of dimensions, alloy and "
            "the foundry's own constraints."
        ),
        "review_required": True,
    }
