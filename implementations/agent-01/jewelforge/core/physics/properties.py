"""Physical properties of an assembly: volume, mass, density, centre of mass,
moments of inertia, and honest unit bookkeeping.

RULES APPLIED HERE
------------------
* Density comes from the material database record (with its own source and
  confidence); it is never invented.
* Mass is computed per component and summed, so a mixed-material piece
  (e.g. 18K gold band + platinum setting) gets separate contributions.
* For gemstones we report BOTH grams and carats (1 ct = 0.2 g) because the
  trade uses carats for stones and grams for metal.
* Moments of inertia are computed from the tessellated mesh with unit density
  and then scaled by the real density; they are reported in g*mm^2.
* Volume uncertainty: the tessellated volume differs from the exact B-rep volume
  by the tessellation error. When a B-rep exists, we report BOTH and the
  relative difference so the reader can judge the discretisation error.
"""
from __future__ import annotations

import numpy as np

from ..geometry.mesh import Assembly, MeshData


def mesh_inertia(mesh: MeshData, density_g_per_mm3: float) -> dict:
    """Mass, centre of mass and inertia tensor of a closed triangle mesh.

    The volume and centre of mass are computed here by exact signed-tetrahedron
    decomposition. The inertia tensor is delegated to `trimesh`'s
    `moment_inertia` implementation (unit density), which is a mature, tested
    implementation; we scale it by the real density and verify the volume it
    reports against our own value, so a disagreement cannot pass silently.

    DEVELOMENT NOTE: a hand-written tetrahedral inertia integration in this
    module disagreed with the closed-form cube solution by a constant factor and
    was discarded rather than tuned to fit - see
    agents/agent-01/reports/engineering-log.md (failed experiments). The test
    suite checks this function against a cube and a sphere where the analytic
    inertia is known.
    """
    v = np.asarray(mesh.vertices, float)
    f = np.asarray(mesh.faces, np.int64)
    if not len(f):
        return {"mass_g": 0.0, "volume_mm3": 0.0}
    a, b, c = v[f[:, 0]], v[f[:, 1]], v[f[:, 2]]
    tet_vol = np.einsum("ij,ij->i", a, np.cross(b, c)) / 6.0
    total_vol = float(tet_vol.sum())
    tet_c = (a + b + c) / 4.0
    com = ((tet_c * tet_vol[:, None]).sum(axis=0) / total_vol
           if abs(total_vol) > 1e-12 else np.zeros(3))
    mass = density_g_per_mm3 * total_vol

    import trimesh
    tm = trimesh.Trimesh(vertices=v, faces=f, process=False, validate=False)
    inertia_note = None
    try:
        # trimesh returns the inertia tensor per unit density about the centre of mass
        I_unit = np.asarray(tm.moment_inertia, float)
        I = I_unit * density_g_per_mm3
        trimesh_volume = float(abs(tm.volume))
        rel = abs(trimesh_volume - abs(total_vol)) / max(abs(total_vol), 1e-12)
        if rel > 1e-6:
            inertia_note = (f"trimesh volume {trimesh_volume:.6f} mm^3 differs from the "
                            f"signed-tetrahedron volume {abs(total_vol):.6f} mm^3 "
                            f"(relative {rel:.2e})")
    except Exception as exc:
        I = np.zeros((3, 3))
        inertia_note = f"moment_inertia unavailable: {exc}"

    return {
        "volume_mm3": round(float(total_vol), 5),
        "mass_g": round(float(mass), 6),
        "centre_of_mass_mm": [round(float(x), 4) for x in com],
        "inertia_g_mm2": {
            "Ixx": round(float(I[0, 0]), 5), "Iyy": round(float(I[1, 1]), 5),
            "Izz": round(float(I[2, 2]), 5),
            "Ixy": round(float(I[0, 1]), 5), "Ixz": round(float(I[0, 2]), 5),
            "Iyz": round(float(I[1, 2]), 5),
        },
        "inertia_method": "trimesh.moment_inertia (unit density) scaled by density",
        "volume_method": "exact signed-tetrahedron decomposition",
        "inertia_note": inertia_note,
    }


def assembly_properties(assembly: Assembly, library) -> dict:
    """Complete mass-property report for a mixed-material assembly."""
    rows = []
    total_mass = 0.0
    total_vol_metal = 0.0
    total_vol_stone = 0.0
    com_acc = np.zeros(3)
    for part in assembly.parts:
        if part.mesh is None or part.mesh.tri_count == 0:
            continue
        mat_id = part.material_id
        if mat_id is None:
            rows.append({"part": part.name, "kind": part.kind, "status": "no material assigned",
                         "material_id": None})
            continue
        mat = library.find_any(mat_id)
        if mat is None:
            rows.append({"part": part.name, "kind": part.kind, "status": "unknown material",
                         "material_id": mat_id})
            continue
        density = float(mat.density_g_cm3) / 1000.0     # g/mm^3
        props = mesh_inertia(part.mesh, density)
        is_stone = part.kind == "stone"
        entry = {
            "part": part.name, "kind": part.kind, "material_id": mat_id,
            "material_name": getattr(mat, "name", mat_id),
            "volume_mm3": props["volume_mm3"], "mass_g": props["mass_g"],
            "density_g_cm3": round(float(mat.density_g_cm3), 4),
            "density_source": getattr(mat, "source", "gemstone database"),
            "density_confidence": getattr(mat, "confidence", "unknown"),
            "centre_of_mass_mm": props["centre_of_mass_mm"],
        }
        if is_stone:
            entry["mass_ct"] = round(props["mass_g"] / 0.2, 4)
            total_vol_stone += props["volume_mm3"]
            entry["mass_basis"] = ("modelled facet geometry volume x published density; "
                                   "carat weight of a real stone is certified per stone")
        else:
            total_vol_metal += props["volume_mm3"]
            entry["mass_basis"] = "modelled solid volume x published alloy density"
        # B-rep vs tessellation volume comparison (discretisation honesty)
        if part.shape is not None:
            from ..cad import occt as K
            brep_vol = K.volume_mm3(part.shape)
            entry["brep_volume_mm3"] = round(brep_vol, 5)
            if brep_vol > 1e-9:
                entry["tessellation_volume_error_relative"] = round(
                    abs(props["volume_mm3"] - brep_vol) / brep_vol, 6)
        total_mass += props["mass_g"]
        com_acc += np.array(props["centre_of_mass_mm"]) * props["mass_g"]
        rows.append(entry)
    com = com_acc / total_mass if total_mass > 0 else np.zeros(3)
    return {
        "components": rows,
        "totals": {
            "mass_g": round(total_mass, 5),
            "mass_ct_all_gemstones": round(
                sum(r["mass_ct"] for r in rows if r.get("mass_ct")), 5),
            "metal_volume_mm3": round(total_vol_metal, 4),
            "gemstone_volume_mm3": round(total_vol_stone, 4),
            "solid_volume_mm3": round(total_vol_metal + total_vol_stone, 4),
            "centre_of_mass_mm": [round(float(x), 4) for x in com],
        },
        "assumptions": [
            "Densities are the published values in the material database (alloy-specific).",
            "Casting porosity, hollow cavities and plating mass are NOT included.",
            "Gemstone mass is from the modelled facet volume; certified stone weights may differ.",
            "Mixed-metal assemblies are summed per component, not averaged.",
        ],
    }


def density_sensitivity(assembly: Assembly, library, material_ids: list[str]) -> list[dict]:
    """How much the metal mass changes if the same geometry is made in another alloy.

    This is the practically useful 'what-if' for a jeweller quoting a piece.
    It assumes the same geometry - a real alloy change would require re-modelling
    shrinkage and setting tolerances.
    """
    metal_vol = sum(p.mesh.volume_mm3() for p in assembly.parts
                    if p.mesh is not None and p.kind not in ("stone", "pave_seat"))
    out = []
    for mid in material_ids:
        m = library.metal(mid)
        out.append({
            "material_id": mid, "material_name": m.name,
            "density_g_cm3": m.density_g_cm3,
            "mass_g": round(m.mass_g(metal_vol), 4),
            "density_confidence": m.confidence, "source": m.source,
        })
    return out
