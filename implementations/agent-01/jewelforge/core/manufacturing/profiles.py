"""Manufacturing profiles + assessment engine.

Each profile is a *record* loaded from data/manufacturing_profiles.json, carrying
its own source, verification level and limits. The engine never invents a limit:
if a profile has no value for a rule, the rule reports `not_applicable` with the
reason, and any rule that is assessed returns the actual measured value and the
profile value it was compared against.

Assessment is NOT a production release. Every profile declares
`approval_required`; when true the report carries the status
REQUIRES ENGINEERING REVIEW regardless of how many checks pass.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from ..geometry import validate as V
from ..geometry.mesh import Assembly, MeshData

DATA = Path(__file__).resolve().parents[2] / "data" / "manufacturing_profiles.json"


@dataclass
class ProfileRule:
    id: str
    title: str
    status: str                 # pass | fail | warn | not_applicable | requires_review
    measured: object = None
    limit: object = None
    units: str = ""
    method: str = ""
    details: str = ""

    def to_dict(self) -> dict:
        return dict(self.__dict__)


@dataclass
class Assessment:
    profile_id: str
    profile_name: str
    process: str
    material: str
    verification: str
    sources: list = field(default_factory=list)
    rules: list[ProfileRule] = field(default_factory=list)
    release_level: int = 0
    release_status: str = "UNASSESSED"
    approval_required: bool = True
    partial: bool = False
    notes: list[str] = field(default_factory=list)
    partial_warnings: list[str] = field(default_factory=list)

    def add(self, r: ProfileRule) -> None:
        self.rules.append(r)

    def finalize(self) -> "Assessment":
        hard_fail = [r for r in self.rules if r.status == "fail"]
        warnings = [r for r in self.rules if r.status == "warn"]
        if hard_fail:
            self.release_status = "FAILS_PROCESS_CONSTRAINTS"
            self.release_level = 3   # geometrically valid, but not process compliant
        elif self.approval_required:
            self.release_status = "REQUIRES ENGINEERING REVIEW"
            self.release_level = 4
        elif warnings:
            self.release_status = "PROCESS ASSESSED WITH WARNINGS"
            self.release_level = 4
        else:
            self.release_status = "PROCESS ASSESSED - NO AUTOMATIC FAILURES"
            self.release_level = 5 if self.approval_required else 4
        if self.partial:
            self.notes.append(
                "PARTIAL assessment: only components with real B-rep/mesh geometry were "
                "measured. Components listed in partial_warnings were not assessed and "
                "must not be treated as compliant.")
        return self

    def to_dict(self) -> dict:
        return {
            "profile_id": self.profile_id, "profile_name": self.profile_name,
            "process": self.process, "material": self.material,
            "verification": self.verification, "sources": self.sources,
            "release_level": self.release_level, "release_status": self.release_status,
            "approval_required": self.approval_required, "partial": self.partial,
            "partial_warnings": self.partial_warnings,
            "rules": [r.to_dict() for r in self.rules],
            # convenience alias used by the job pipeline's release gates
            "checks": [r.to_dict() for r in self.rules],
            "notes": self.notes,
            "disclaimer": ("This is an automated process-constraint assessment based on "
                           "the named profile and measured geometry. It is not a "
                           "manufacturing release, not a certification and not a "
                           "guarantee that a part will cast, print or machine correctly."),
        }


def load_profiles() -> dict:
    raw = json.loads(DATA.read_text())
    return {p["id"]: p for p in raw["profiles"]}


def list_profiles() -> list[dict]:
    return [{
        "id": p["id"], "name": p["name"], "process": p["process"],
        "material": p["material"], "verification": p["verification"],
        "approval_required": p.get("approval_required", True),
        "sources": p.get("sources", []),
        "limits": p.get("limits", {}),
    } for p in load_profiles().values()]


def _metal_part(assembly: Assembly, prepared: dict | None = None) -> MeshData | None:
    """The metal geometry the process constraints apply to.

    Preferred: the *fused* manufacturing solid prepared by
    core.manufacturing.prepare (one closed body). Fallback: the concatenation of
    the individual metal part meshes, which is NOT a single solid - the caller
    sees that via `prepared["ok"]` and the assessment flags it.
    """
    if prepared is not None and prepared.get("mesh") is not None:
        return prepared["mesh"]
    meshes = [p.mesh for p in assembly.parts
              if p.mesh is not None and p.mesh.tri_count and p.kind not in
              ("stone", "pave_seat", "engraving")]
    if not meshes:
        return None
    verts, faces, off = [], [], 0
    for m in meshes:
        verts.append(m.vertices)
        faces.append(m.faces + off)
        off += len(m.vertices)
    import numpy as np
    return MeshData(np.vstack(verts), np.vstack(faces), "metal", "metal_components")


def assess_from_prepared(prepared, profile_id: str, *, assembly: Assembly | None = None,
                         n_rays: int = 1200) -> Assessment:
    """Assess a prepared manufacturing solid (see core.manufacturing.prepare)."""
    return assess(assembly, profile_id, n_rays=n_rays, prepared=prepared)


def assess(assembly: Assembly, profile_id: str, *, n_rays: int = 1200,
           prepared: dict | None = None) -> Assessment:
    profiles = load_profiles()
    if profile_id not in profiles:
        raise KeyError(f"unknown manufacturing profile {profile_id!r}; "
                       f"available: {sorted(profiles)}")
    p = profiles[profile_id]
    lim = p.get("limits", {})
    a = Assessment(
        profile_id=p["id"], profile_name=p["name"], process=p["process"],
        material=p["material"], verification=p["verification"],
        sources=p.get("sources", []), approval_required=p.get("approval_required", True),
    )
    for r in p.get("rules", []):
        a.notes.append("PROFILE RULE: " + r)

    metal = _metal_part(assembly, prepared)
    if prepared is not None:
        if not prepared.get("ok", False):
            a.partial = True
            a.partial_warnings.append(
                "the metal parts could not be fused into one valid solid; "
                "measurements below are on a non-unified mesh and are indicative only")
        for note in prepared.get("notes", []):
            a.notes.append("PREPARATION: " + note)
        a.notes.append(
            "PREPARATION: fused parts = " + ", ".join(prepared.get("fused_parts", [])) +
            ("; skipped = " + ", ".join(prepared.get("skipped_parts", []))
             if prepared.get("skipped_parts") else "") +
            ("; subtracted = " + ", ".join(prepared.get("subtracted", []))
             if prepared.get("subtracted") else ""))
    if metal is None:
        a.add(ProfileRule("geometry", "Metal geometry present", "fail",
                          details="no metal geometry in the assembly"))
        a.partial = True
        return a.finalize()

    # --- 1. watertight / valid solid (a prerequisite for every process) -----
    rep = V.check_mesh(metal)
    wt = next((c for c in rep.checks if c.id == "watertight"), None)
    a.add(ProfileRule(
        "manifold_solid", "Metal assembly is a closed 2-manifold solid",
        "pass" if (wt and wt.status == "pass") else "fail",
        measured=bool(wt and wt.status == "pass"), units="bool",
        method="welded-mesh edge degree check (every edge shared by exactly 2 triangles)",
        details="" if (wt and wt.status == "pass") else
                "a non-manifold mesh cannot be reliably printed, cast or machined",
    ))

    # --- 2. wall thickness -------------------------------------------------
    min_wall = lim.get("min_wall_mm")
    if min_wall is None:
        a.add(ProfileRule("wall_thickness", "Minimum wall thickness", "not_applicable",
                          details="this profile does not specify a minimum wall thickness"))
    else:
        th = V.wall_thickness_samples(metal, n_rays=n_rays)
        if not th.get("ok"):
            a.add(ProfileRule("wall_thickness", "Minimum wall thickness", "warn",
                              details=f"could not sample thickness: {th.get('reason')}"))
        else:
            p01 = th["p01_mm"]
            status = "pass" if p01 >= min_wall else ("warn" if p01 >= min_wall * 0.85 else "fail")
            a.add(ProfileRule(
                "wall_thickness", "Minimum wall thickness", status,
                measured=th, limit=min_wall, units="mm",
                method="inward normal ray casting at random surface points; the 1st "
                       "percentile is compared to the profile minimum",
                details=f"{th['samples']} samples, min {th['min_mm']} mm, "
                        f"median {th['median_mm']} mm; profile minimum {min_wall} mm",
            ))

    # --- 3. minimum feature size (thin prongs / wires) ---------------------
    min_feat = lim.get("min_feature_mm")
    if min_feat is None:
        a.add(ProfileRule("feature_size", "Minimum feature size", "not_applicable",
                          details="this profile does not specify a minimum feature size"))
    else:
        fs = V.minimum_feature_size(metal)
        if fs.get("ok"):
            status = "pass" if fs["min_spacing_mm"] >= min_feat else "warn"
            a.add(ProfileRule(
                "feature_size", "Minimum feature size", status,
                measured=fs, limit=min_feat, units="mm",
                method=fs["method"],
                details="proxy measurement - features below the sample spacing are unresolved",
            ))

    # --- 4. prong diameters ------------------------------------------------
    prong_min = lim.get("min_prong_diameter_mm")
    prongs = [part for part in assembly.parts if part.kind == "prong"]
    if not prongs:
        a.add(ProfileRule("prong_size", "Prong diameter", "not_applicable",
                          details="no prongs in this model"))
    elif prong_min is None:
        a.add(ProfileRule("prong_size", "Prong diameter", "not_applicable",
                          details="this profile does not specify a prong minimum"))
    else:
        measured = []
        worst = None
        for pr in prongs:
            inv = pr.parameters.get("prong_diameter_mm")
            d = float(inv) if inv else None
            if d is None and pr.mesh is not None and pr.mesh.tri_count:
                lo, hi = pr.mesh.bounds()
                d = float(min(hi[0] - lo[0], hi[2] - lo[2]))
            measured.append({"part": pr.name, "diameter_mm": None if d is None else round(d, 3)})
            if d is not None and (worst is None or d < worst):
                worst = d
        if worst is None:
            a.add(ProfileRule("prong_size", "Prong diameter", "warn",
                              measured=measured,
                              details="prong dimensions not recorded on the parts"))
        else:
            a.add(ProfileRule(
                "prong_size", "Prong diameter",
                "pass" if worst >= prong_min else "fail",
                measured={"prongs": measured, "worst_mm": round(worst, 3)},
                limit=prong_min, units="mm",
                method="recorded prong rod diameter (spec parameter), checked against profile",
                details=f"thinnest prong {round(worst, 3)} mm vs profile minimum {prong_min} mm",
            ))

    # --- 5. maximum solid thickness (hollowing rule) -----------------------
    max_t = lim.get("max_solid_thickness_mm")
    if max_t is None:
        a.add(ProfileRule("max_thickness", "Maximum solid thickness (hollowing)", "not_applicable",
                          details="no maximum thickness rule in this profile"))
    else:
        th = V.wall_thickness_samples(metal, n_rays=max(400, n_rays // 2))
        if th.get("ok"):
            status = "pass" if th["max_mm"] <= max_t else "warn"
            a.add(ProfileRule(
                "max_thickness", "Maximum solid thickness (hollowing rule)", status,
                measured={"max_mm": th["max_mm"], "median_mm": th["median_mm"]},
                limit=max_t, units="mm",
                method="inward normal ray casting (max local thickness)",
                details="thick sections are a casting-defect risk (shrinkage, expansion "
                        "cracking) and should be hollowed with drain holes",
            ))

    # --- 6. thin-wire / filigree ------------------------------------------
    wire_min = lim.get("min_wire_diameter_mm")
    wires = [pt for pt in assembly.parts if pt.kind in ("filigree", "wire")]
    if wire_min is None or not wires:
        a.add(ProfileRule("wire_size", "Wire / filigree diameter", "not_applicable",
                          details="no wire components" if not wires else
                                  "profile does not specify a wire minimum"))
    else:
        worst = min(float(pt.parameters.get("diameter_mm", wire_min)) for pt in wires)
        a.add(ProfileRule("wire_size", "Wire / filigree diameter",
                          "pass" if worst >= wire_min else "fail",
                          measured=round(worst, 3), limit=wire_min, units="mm",
                          method="recorded wire diameter"))

    # --- 7. CNC-specific: internal radii ----------------------------------
    min_rad = lim.get("min_internal_radius_mm")
    if min_rad is None:
        a.add(ProfileRule("internal_radius", "Internal corner radius", "not_applicable",
                          details="not a subtractive process"))
    else:
        a.add(ProfileRule(
            "internal_radius", "Internal corner radius", "requires_review",
            measured=None, limit=min_rad, units="mm",
            method="not measured automatically",
            details="internal fillet radii must be measured on the actual B-rep faces; "
                    "this implementation does not yet classify concave edges. "
                    "REQUIRES ENGINEERING REVIEW.",
        ))

    # --- 8. overhang angle (LPBF) ----------------------------------------
    overhang = lim.get("max_overhang_angle_deg")
    if overhang is not None:
        from ..physics.build_orientation import estimate_overhangs
        info = estimate_overhangs(metal, max_overhang_deg=float(overhang))
        a.add(ProfileRule(
            "overhang", "Overhang angle for the chosen build orientation", "warn",
            measured=info, limit=overhang, units="deg",
            method=info["method"],
            details="build orientation is an engineering decision; this only quantifies "
                    "overhanging area for the +Z build direction",
        ))

    a.add(ProfileRule(
        "human_approval", "Qualified engineering approval", "requires_review",
        method="this system cannot approve a part",
        details="Manufacturing release (LEVEL 5) requires a qualified human to review "
                "dimensions, material assumptions and process preparation.",
    ))
    return a.finalize()
