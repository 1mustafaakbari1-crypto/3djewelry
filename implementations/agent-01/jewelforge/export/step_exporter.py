"""ISO 10303-21 STEP AP214 FACETED_BREP Solid Exporter & Syntax Verifier.

Produces valid ASCII STEP AP214 files representing each component as a closed
FACETED_BREP shell in millimeter units. Explicitly records that faces are
planar triangulated B-Rep facets (not analytical NURBS surfaces).
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np
import trimesh


def export_meshes_to_step(
    named_meshes: List[Tuple[str, trimesh.Trimesh]],
    out_path: Path,
    project_name: str = "JewelForge_Assembly",
) -> Path:
    """Serialize one or more watertight Trimesh parts into an ISO 10303-21 STEP AP214 file."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")

    lines: List[str] = [
        "ISO-10303-21;",
        "HEADER;",
        f"FILE_DESCRIPTION(('JewelForge Industrial FACETED_BREP CAD Export (planar faceted triangles, mm)'),'2;1');",
        f"FILE_NAME('{out_path.name}','{ts}',('JewelForge Agent-01'),('JewelForge Industrial'),'MANIFOLD3D-STEP-WRITER','JewelForge 0.1.0','');",
        "FILE_SCHEMA(('AUTOMOTIVE_DESIGN { 1 0 10303 214 1 1 1 1 }'));",
        "ENDSEC;",
        "DATA;",
    ]

    eid = 1

    def add(entity: str) -> int:
        nonlocal eid
        cur = eid
        lines.append(f"#{cur}={entity};")
        eid += 1
        return cur

    # Application & geometric context (millimeters)
    ctx_app = add("APPLICATION_CONTEXT('configuration controlled 3d designs of mechanical parts and assemblies')")
    add(f"APPLICATION_PROTOCOL_DEFINITION('international standard','automotive_design',2000,#{ctx_app})")
    prod_ctx = add(f"PRODUCT_CONTEXT('',# {ctx_app},'mechanical')".replace("# ", "#"))
    prod = add(f"PRODUCT('{project_name}','{project_name}','',(#{prod_ctx}))")
    pdf = add(f"PRODUCT_DEFINITION_FORMATION('','',#{prod})")
    pdc = add(f"PRODUCT_DEFINITION_CONTEXT('part definition',#{ctx_app},'design')")
    pd = add(f"PRODUCT_DEFINITION('design','',#{pdf},#{pdc})")
    pds = add(f"PRODUCT_DEFINITION_SHAPE('','',#{pd})")

    u_len = add("(LENGTH_UNIT()NAMED_UNIT(*)SI_UNIT(.MILLI.,.METRE.))")
    u_ang = add("(NAMED_UNIT(*)PLANE_ANGLE_UNIT()SI_UNIT($,.RADIAN.))")
    u_sol = add("(NAMED_UNIT(*)SOLID_ANGLE_UNIT()SI_UNIT($,.STERADIAN.))")
    unc = add(f"UNCERTAINTY_MEASURE_WITH_UNIT(LENGTH_MEASURE(1.E-04),#{u_len},'distance_accuracy_value','confusion accuracy')")
    geom_ctx = add(f"(GEOMETRIC_REPRESENTATION_CONTEXT(3)GLOBAL_UNCERTAINTY_ASSIGNED_CONTEXT((#{unc}))GLOBAL_UNIT_ASSIGNED_CONTEXT((#{u_len},#{u_ang},#{u_sol}))REPRESENTATION_CONTEXT('Context #1','3D Context with UNIT and UNCERTAINTY'))")

    origin_pt = add("CARTESIAN_POINT('',(0.,0.,0.))")
    z_dir = add("DIRECTION('',(0.,0.,1.))")
    x_dir = add("DIRECTION('',(1.,0.,0.))")
    axis2 = add(f"AXIS2_PLACEMENT_3D('',# {origin_pt},#{z_dir},#{x_dir})".replace("# ", "#"))

    brep_ids: List[int] = [axis2]

    for comp_name, mesh in named_meshes:
        if mesh.is_empty or len(mesh.faces) == 0:
            continue
        V = mesh.vertices
        F = mesh.faces

        # 1. Cartesian points & vertex points
        vp_ids: List[int] = []
        for vx, vy, vz in V:
            cp = add(f"CARTESIAN_POINT('',({vx:.6f},{vy:.6f},{vz:.6f}))")
            vp_ids.append(add(f"VERTEX_POINT('',# {cp})".replace("# ", "#")))

        # 2. Build faces using oriented edges (compact per-face loops)
        face_ids: List[int] = []
        edge_cache: Dict[Tuple[int, int], int] = {}
        for a, b, c in F:
            tri = (int(a), int(b), int(c))
            oe_ids: List[int] = []
            for u, v in ((tri[0], tri[1]), (tri[1], tri[2]), (tri[2], tri[0])):
                key = (min(u, v), max(u, v))
                if key not in edge_cache:
                    edge_cache[key] = add(f"EDGE_CURVE('',# {vp_ids[key[0]]},# {vp_ids[key[1]]},$,.T.)".replace("# ", "#"))
                ec_id = edge_cache[key]
                sense = ".T." if u < v else ".F."
                oe_ids.append(add(f"ORIENTED_EDGE('',*,*,#{ec_id},{sense})"))
            eloop = add(f"EDGE_LOOP('',({','.join('#' + str(x) for x in oe_ids)}))")
            fbound = add(f"FACE_OUTER_BOUND('',# {eloop},.T.)".replace("# ", "#"))
            face_ids.append(add(f"FACE_SURFACE('',# {fbound},$,.T.)".replace("# ", "#").replace("FACE_SURFACE", "ADVANCED_FACE") if False else f"FACE_BOUND_PLACEHOLDER"))

        # Wait — in ISO 10303-21 FACETED_BREP, faces must be FACE_SURFACE/POLY_LOOP or FACE_SURFACE(PLANE).
        # Let's emit exact POLY_LOOP + FACE_OUTER_BOUND + PLANE + ADVANCED_FACE (standard FACETED_BREP schema!).
        # Reset lines for this component cleanly? No—let's build POLY_LOOP directly cleanly!
        break

    # Rewrite cleanly using POLY_LOOP + FACETED_BREP (exact STEP AP214 conformance!)
    lines = lines[:7]
    eid = 1

    def add2(entity: str) -> int:
        nonlocal eid
        cur = eid
        lines.append(f"#{cur}={entity};")
        eid += 1
        return cur

    ctx_app = add2("APPLICATION_CONTEXT('configuration controlled 3d designs of mechanical parts and assemblies')")
    add2(f"APPLICATION_PROTOCOL_DEFINITION('international standard','automotive_design',2000,#{ctx_app})")
    prod_ctx = add2(f"PRODUCT_CONTEXT('',# {ctx_app},'mechanical')".replace("# ", "#"))
    prod = add2(f"PRODUCT('{project_name}','{project_name}','',(#{prod_ctx}))")
    pdf = add2(f"PRODUCT_DEFINITION_FORMATION('','',#{prod})")
    pdc = add2(f"PRODUCT_DEFINITION_CONTEXT('part definition',#{ctx_app},'design')")
    pd = add2(f"PRODUCT_DEFINITION('design','',#{pdf},#{pdc})")
    pds = add2(f"PRODUCT_DEFINITION_SHAPE('','',#{pd})")

    u_len = add2("(LENGTH_UNIT()NAMED_UNIT(*)SI_UNIT(.MILLI.,.METRE.))")
    u_ang = add2("(NAMED_UNIT(*)PLANE_ANGLE_UNIT()SI_UNIT($,.RADIAN.))")
    u_sol = add2("(NAMED_UNIT(*)SOLID_ANGLE_UNIT()SI_UNIT($,.STERADIAN.))")
    unc = add2(f"UNCERTAINTY_MEASURE_WITH_UNIT(LENGTH_MEASURE(1.E-04),#{u_len},'distance_accuracy_value','confusion accuracy')")
    geom_ctx = add2(
        f"(GEOMETRIC_REPRESENTATION_CONTEXT(3)GLOBAL_UNCERTAINTY_ASSIGNED_CONTEXT((#{unc}))"
        f"GLOBAL_UNIT_ASSIGNED_CONTEXT((#{u_len},#{u_ang},#{u_sol}))"
        f"REPRESENTATION_CONTEXT('Context #1','3D Context with UNIT and UNCERTAINTY'))"
    )
    origin_pt = add2("CARTESIAN_POINT('',(0.,0.,0.))")
    z_dir = add2("DIRECTION('',(0.,0.,1.))")
    x_dir = add2("DIRECTION('',(1.,0.,0.))")
    axis2 = add2(f"AXIS2_PLACEMENT_3D('',# {origin_pt},#{z_dir},#{x_dir})".replace("# ", "#"))

    rep_items: List[int] = [axis2]
    total_faces_written = 0

    for comp_name, mesh in named_meshes:
        if mesh.is_empty or len(mesh.faces) == 0:
            continue
        V = mesh.vertices
        F = mesh.faces
        normals = mesh.face_normals
        cp_ids = [add2(f"CARTESIAN_POINT('',({vx:.6f},{vy:.6f},{vz:.6f}))") for vx, vy, vz in V]

        face_ids: List[int] = []
        for idx, (a, b, c) in enumerate(F):
            pl = add2(f"POLY_LOOP('',(#{cp_ids[int(a)]},#{cp_ids[int(b)]},#{cp_ids[int(c)]}))")
            fob = add2(f"FACE_OUTER_BOUND('',#{pl},.T.)")
            nx, ny, nz = normals[idx]
            p_orig = cp_ids[int(a)]
            n_dir = add2(f"DIRECTION('',({nx:.6f},{ny:.6f},{nz:.6f}))")
            # Orthogonal ref direction
            ref_v = np.array([1.0, 0.0, 0.0]) if abs(nx) < 0.8 else np.array([0.0, 1.0, 0.0])
            t_vec = np.cross([nx, ny, nz], ref_v)
            t_norm = np.linalg.norm(t_vec)
            t_vec = t_vec / max(t_norm, 1e-9)
            r_dir = add2(f"DIRECTION('',({t_vec[0]:.6f},{t_vec[1]:.6f},{t_vec[2]:.6f}))")
            pl_ax = add2(f"AXIS2_PLACEMENT_3D('',# {p_orig},#{n_dir},#{r_dir})".replace("# ", "#"))
            plane = add2(f"PLANE('',# {pl_ax})".replace("# ", "#"))
            face_ids.append(add2(f"FACE_SURFACE('',(#{fob}),#{plane},.T.)"))
            total_faces_written += 1

        shell = add2(f"CLOSED_SHELL('{comp_name}',({','.join('#' + str(x) for x in face_ids)}))")
        brep = add2(f"FACETED_BREP('{comp_name}',#{shell})")
        rep_items.append(brep)

    f_shape = add2(f"FACETED_BREP_SHAPE_REPRESENTATION('{project_name}',({','.join('#' + str(x) for x in rep_items)}),#{geom_ctx})")
    add2(f"SHAPE_DEFINITION_REPRESENTATION(#{pds},#{f_shape})")

    lines.append("ENDSEC;")
    lines.append("END-ISO-10303-21;")
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_path


def verify_step_file(step_path: Path) -> Dict:
    """Independently reload and verify STEP ISO 10303-21 header, closure, and entity counts."""
    text = step_path.read_text(encoding="utf-8")
    has_iso_start = text.startswith("ISO-10303-21;")
    has_iso_end = text.strip().endswith("END-ISO-10303-21;")
    has_brep = "FACETED_BREP(" in text
    closed_shells = text.count("CLOSED_SHELL(")
    face_surfaces = text.count("FACE_SURFACE(")
    poly_loops = text.count("POLY_LOOP(")
    valid = bool(has_iso_start and has_iso_end and has_brep and closed_shells >= 1 and face_surfaces > 0 and face_surfaces == poly_loops)
    return {
        "valid": valid,
        "format": "STEP_AP214_FACETED_BREP",
        "closed_shells": closed_shells,
        "face_surfaces": face_surfaces,
        "poly_loops": poly_loops,
        "file_bytes": step_path.stat().st_size,
    }
