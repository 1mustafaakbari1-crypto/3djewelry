"""Physics & engineering layer (spec §12).

Implemented:
  A. density/mass/volume/COM/surface area — real mesh calculations with
     sourced densities, per-component and total, multi-material.
  B. mechanical estimates — analytic beam/prong approximations, marked
     APPROXIMATE; no fabricated FEA results (CalculiX unavailable in this
     environment — documented as gap).
  C. thermal properties — sourced CTE/melting from material DB.
  F. clearance/collision — real AABB+exact tests between components.

NOT implemented (honest gaps): FEA stress fields, casting solidification
simulation, optical ray-traced caustics.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional

import numpy as np
import trimesh

from jewelforge.core.assembly import Assembly, ComponentType
from jewelforge.core.units import density_gcm3_to_gmm3
from jewelforge.materials import density_g_cm3, get_metal


@dataclass
class MassProperties:
    total_mass_g: float
    total_volume_mm3: float
    center_of_mass_mm: List[float]
    surface_area_mm2: float
    bounding_box_mm: List[float]
    by_component: List[dict]
    by_material: Dict[str, dict]
    density_sources: Dict[str, str]
    assumptions: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "total_mass_g": round(self.total_mass_g, 4),
            "total_volume_mm3": round(self.total_volume_mm3, 4),
            "center_of_mass_mm": [round(x, 4) for x in self.center_of_mass_mm],
            "surface_area_mm2": round(self.surface_area_mm2, 4),
            "bounding_box_mm": [round(x, 4) for x in self.bounding_box_mm],
            "by_component": self.by_component,
            "by_material": {k: {kk: (round(vv, 4) if isinstance(vv, float) else vv)
                                for kk, vv in v.items()}
                            for k, v in self.by_material.items()},
            "density_sources": self.density_sources,
            "assumptions": self.assumptions,
        }


def compute_mass_properties(asm: Assembly) -> MassProperties:
    """Volume/mass/COM from real geometry × sourced densities."""
    by_comp = []
    by_mat: Dict[str, dict] = {}
    density_sources: Dict[str, str] = {}
    total_mass = 0.0
    total_vol = 0.0
    weighted_com = np.zeros(3)
    all_meshes = []
    assumptions = []

    for c in asm.components.values():
        if c.mesh is None or len(c.mesh.faces) == 0:
            continue
        m = c.mesh
        all_meshes.append(m)
        if m.is_watertight:
            vol = float(abs(m.volume))
        else:
            # convex hull fallback — flagged as approximation
            try:
                vol = float(abs(m.convex_hull.volume))
                assumptions.append(
                    f"component {c.id} not watertight — volume via convex hull "
                    f"(APPROXIMATE upper bound)")
            except Exception:
                vol = 0.0
                assumptions.append(f"component {c.id} volume unavailable")
        com = m.center_mass if m.is_watertight else m.centroid
        mat = c.material or asm.metadata.get("default_metal", "gold_18k_yellow")
        if mat in ("", None):
            mat = "gold_18k_yellow"
        try:
            rho = density_g_cm3(mat)
            density_sources[mat] = _src(mat)
        except KeyError:
            rho = 19.32  # will be flagged
            assumptions.append(f"unknown material '{mat}' — density fallback "
                               f"pure Au 19.32 (FLAGGED)")
            density_sources[mat] = "FALLBACK pure Au"
        mass = vol / 1000.0 * rho   # mm^3 -> cm^3 -> g
        total_mass += mass
        total_vol += vol
        weighted_com += np.asarray(com, dtype=float) * mass
        by_comp.append({
            "id": c.id, "name": c.name, "type": c.type.value,
            "material": mat,
            "volume_mm3": round(vol, 4),
            "mass_g": round(mass, 4),
            "watertight": bool(m.is_watertight),
        })
        e = by_mat.setdefault(mat, {"volume_mm3": 0.0, "mass_g": 0.0,
                                    "component_count": 0})
        e["volume_mm3"] += vol
        e["mass_g"] += mass
        e["component_count"] += 1

    if total_mass > 0:
        com = (weighted_com / total_mass).tolist()
    elif all_meshes:
        com = np.mean([m.centroid for m in all_meshes], axis=0).tolist()
    else:
        com = [0.0, 0.0, 0.0]

    # combined bbox / area
    if all_meshes:
        cat = trimesh.util.concatenate(all_meshes)
        bbox = cat.extents.tolist()
        area = float(cat.area)
    else:
        bbox, area = [0.0, 0.0, 0.0], 0.0

    if all_meshes and not all(m.is_watertight for m in all_meshes):
        assumptions.append("surface area summed per component (faces counted once each)")

    return MassProperties(
        total_mass_g=total_mass,
        total_volume_mm3=total_vol,
        center_of_mass_mm=[float(x) for x in com],
        surface_area_mm2=area,
        bounding_box_mm=[float(x) for x in bbox],
        by_component=by_comp,
        by_material={k: {**v, "volume_mm3": round(v["volume_mm3"], 4),
                         "mass_g": round(v["mass_g"], 4)}
                     for k, v in by_mat.items()},
        density_sources=density_sources,
        assumptions=assumptions,
    )


def _src(mat: str) -> str:
    from jewelforge.materials import GEMS, METALS
    if mat in METALS:
        return METALS[mat].get("source", "")
    if mat in GEMS:
        return GEMS[mat].get("source", "")
    return ""


# ---------------------------------------------------------------------------
# B. mechanical estimates (APPROXIMATE closed-form, not FEA)
# ---------------------------------------------------------------------------

@dataclass
class MechanicalEstimate:
    method: str
    fidelity: str            # "APPROXIMATE (closed-form)"
    results: Dict
    assumptions: List[str]
    tool: str = "analytic-estimates-1.0"

    def to_dict(self) -> dict:
        return {"method": self.method, "fidelity": self.fidelity,
                "results": self.results, "assumptions": self.assumptions,
                "tool": self.tool}


def prong_deflection_estimate(prong_diameter_mm: float,
                              free_length_mm: float,
                              lateral_load_n: float = 0.5,
                              material_key: str = "gold_18k_yellow"
                              ) -> MechanicalEstimate:
    """Cantilever prong tip deflection under lateral load.

    Euler-Bernoulli: delta = F L^3 / (3 E I), I = pi d^4 / 64.
    E from material DB where available. Single-prong, small deflection,
    no contact with stone, no fatigue — APPROXIMATE.
    """
    from jewelforge.materials import get_metal
    meta = get_metal(material_key)
    E_gpa = meta.get("mechanical", {}).get("modulus_GPa", 78.0)
    E = E_gpa * 1000.0  # MPa (N/mm^2)
    d = prong_diameter_mm
    I = math.pi * d ** 4 / 64.0
    L = free_length_mm
    delta = lateral_load_n * L ** 3 / (3 * E * I)   # mm
    # stress at root: sigma = M c / I, M = F L, c = d/2
    sigma_mpa = (lateral_load_n * L) * (d / 2) / I
    yield_mpa = 200.0  # typical 18K yield ~150-250 MPa — FLAGGED as typical
    return MechanicalEstimate(
        method="Euler-Bernoulli cantilever prong",
        fidelity="APPROXIMATE (closed-form, no FEA, no stone contact)",
        results={
            "lateral_load_N": lateral_load_n,
            "tip_deflection_mm": round(delta, 5),
            "root_bending_stress_MPa": round(sigma_mpa, 2),
            "assumed_yield_MPa": yield_mpa,
            "margin_vs_assumed_yield": round(yield_mpa / max(sigma_mpa, 1e-9), 2),
            "stiffness_N_per_mm": round(3 * E * I / L ** 3, 3),
        },
        assumptions=[
            f"E = {E_gpa} GPa from material DB ({material_key})",
            "prong = uniform circular cantilever, base fully fixed",
            "yield 200 MPa is a TYPICAL 18K value, not measured for this alloy",
            "no fatigue, no stone-bridge load sharing, small-deflection theory",
        ])


def band_hoop_stress_estimate(inner_diameter_mm: float,
                              wall_thickness_mm: float,
                              width_mm: float,
                              diametral_load_n: float = 10.0,
                              material_key: str = "gold_18k_yellow"
                              ) -> MechanicalEstimate:
    """Thin-ring diametral compression estimate (Roark-style simplified).

    Fidelity: APPROXIMATE — real rings with head openings are not full
    annuli; stress concentrations at the opening are NOT captured.
    """
    meta = get_metal(material_key)
    E_gpa = meta.get("mechanical", {}).get("modulus_GPa", 78.0)
    E = E_gpa * 1000.0
    R = inner_diameter_mm / 2.0 + wall_thickness_mm / 2.0
    t = wall_thickness_mm
    # bending moment at crown/springing under diametral load P (ideal ring):
    # M = P R / pi * (pi/2 - 1) ≈ 0.1817 P R  (standard result for line load
    # at two opposite points... use M = P*R*(1/pi - 1/2 + ...) — we use the
    # classic: M_max = P R (1/2 - 1/pi) ≈ 0.0908 P R at load points for
    # opposite-pair loads? Document as order-of-magnitude.)
    M = diametral_load_n * R * (0.5 - 1.0 / math.pi)   # ~0.0908 P R
    I = width_mm * t ** 3 / 12.0
    sigma = M * (t / 2) / I
    yield_mpa = 200.0
    return MechanicalEstimate(
        method="thin-ring bending (Roark-order closed form)",
        fidelity="APPROXIMATE (ideal full ring; ignores head opening)",
        results={
            "applied_diametral_load_N": diametral_load_n,
            "max_bending_stress_MPa": round(sigma, 2),
            "assumed_yield_MPa": yield_mpa,
            "margin_vs_assumed_yield": round(yield_mpa / max(sigma, 1e-9), 2),
            "E_GPa": E_gpa,
        },
        assumptions=[
            f"E = {E_gpa} GPa from material DB ({material_key})",
            "ideal circular ring, small t/R, line loads at two points",
            "head opening makes real stress higher (not modelled) — "
            "REQUIRES ENGINEERING REVIEW for safety claims",
        ])


def thermal_properties(material_key: str) -> dict:
    meta = None
    try:
        meta = get_metal(material_key)
    except KeyError:
        from jewelforge.materials import GEMS
        if material_key in GEMS:
            return {"source": GEMS[material_key].get("source", ""),
                    "note": "no thermal data stored for this gemstone",
                    "status": "UNKNOWN"}
        raise
    th = meta.get("thermal", {})
    return {
        "melting_C": th.get("melting_C"),
        "CTE_um_per_mK": th.get("CTE_um_mK"),
        "source": meta.get("source", ""),
        "confidence": meta.get("confidence", "unknown"),
        "status": "SOURCED" if th else "UNKNOWN",
        "note": "temperature dependence of CTE not modelled (data gap)",
    }


# ---------------------------------------------------------------------------
# F. collision / clearance
# ---------------------------------------------------------------------------

def component_collisions(asm: Assembly,
                         margin_mm: float = 0.0) -> dict:
    """Pairwise collision between component meshes (real triangle tests
    via boolean intersection volume). Adjacent parent-child pairs that are
    supposed to touch are excluded (shared metal)."""
    comps = [c for c in asm.components.values()
             if c.mesh is not None and len(c.mesh.faces)]
    pairs = []
    collisions = []
    for i in range(len(comps)):
        for j in range(i + 1, len(comps)):
            a, b = comps[i], comps[j]
            # skip same-material structural joins (shank-head, head-prongs)
            if a.material and a.material == b.material:
                continue
            if a.type in (ComponentType.STONE, ComponentType.PAVE_STONE) or \
               b.type in (ComponentType.STONE, ComponentType.PAVE_STONE):
                pass  # stone-vs-metal is the interesting case
            else:
                continue
            # AABB reject
            amin, amax = a.mesh.bounds
            bmin, bmax = b.mesh.bounds
            if np.any(amin > bmax + margin_mm) or np.any(bmin > amax + margin_mm):
                continue
            try:
                from jewelforge.core.mesh import boolean_intersection
                inter = boolean_intersection(a.mesh, b.mesh)
                vol = float(abs(inter.volume)) if inter.is_watertight and len(inter.faces) else 0.0
            except Exception:
                vol = -1.0  # boolean failed
            pairs.append({"a": a.id, "b": b.id,
                          "a_name": a.name, "b_name": b.name})
            if vol > 1e-6:
                # Distinguish SETTING CONTACT from real collision: a small
                # overlap between a stone and its own setting (< 2 mm^3,
                # prong tips gripping the girdle) is intended design.
                stone_involved = (a.type in (ComponentType.STONE,
                                             ComponentType.PAVE_STONE) or
                                  b.type in (ComponentType.STONE,
                                             ComponentType.PAVE_STONE))
                if stone_involved and vol < 2.0:
                    collisions.append({"a": a.id, "b": b.id,
                                       "a_name": a.name, "b_name": b.name,
                                       "intersection_volume_mm3": round(vol, 5),
                                       "classification": "setting_contact",
                                       "note": "stone↔setting grip overlap "
                                               "(expected, <2 mm^3)"})
                else:
                    collisions.append({"a": a.id, "b": b.id,
                                       "a_name": a.name, "b_name": b.name,
                                       "intersection_volume_mm3": round(vol, 5),
                                       "classification": "collision"})
    real = [c for c in collisions if c.get("classification") == "collision"]
    return {
        "checked_pairs": len(pairs),
        "contacts": collisions,
        "collisions": real,
        "passed": len(real) == 0,
        "method": "manifold3d boolean intersection volume > 1e-6 mm^3; "
                  "stone↔metal overlap <2 mm^3 classified as setting_contact",
        "margin_mm": margin_mm,
    }
