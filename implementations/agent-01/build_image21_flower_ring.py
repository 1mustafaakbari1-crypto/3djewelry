"""Procedural reconstruction of the user-provided image-21 floral statement ring.

Single-photo concept model only. Scale, alloy, underside, stone content and exact topology
are unknown from the source photograph; see the generated recipe.json for assumptions.
"""
from __future__ import annotations

import json
import math
import shutil
from pathlib import Path

import numpy as np
import trimesh
from PIL import Image
from trimesh.visual.material import PBRMaterial
from trimesh.visual import TextureVisuals

from jewelforge.cad.primitives import csg_union, build_curved_tube, build_torus_ring, sweep_ring_shank
from jewelforge.validation import validate_mesh
from jewelforge.studio_renders_3side import render_three_side_studio_views

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "data" / "showcase" / "ring_39_image21_flower_statement"
SOURCE = OUT / "source_image.png"


def leaf_petal(length: float, width: float, thickness: float, center, angle: float,
               start_radius: float = 0.65, arch: float = 0.34,
               n_len: int = 26, n_ring: int = 14) -> trimesh.Trimesh:
    """Closed, smooth leaf-like solid with a domed cross-section and pointed ends."""
    cx, cy, cz = center
    direction = np.array([math.cos(angle), 0.0, math.sin(angle)])
    lateral = np.array([-math.sin(angle), 0.0, math.cos(angle)])
    # Avoid zero-radius end rings; cap them to single vertices for clean topology.
    ss = np.linspace(0.025, 0.975, n_len)
    phis = np.linspace(0.0, 2 * math.pi, n_ring, endpoint=False)
    verts = []
    for s in ss:
        taper = max(0.015, math.sin(math.pi * s) ** 0.78)
        half_w = 0.5 * width * taper
        half_t = 0.5 * thickness * taper
        base = np.array([cx, cy, cz]) + direction * (start_radius + length * s)
        centerline_y = arch * math.sin(math.pi * s)
        for phi in phis:
            # Rounded loft section; upper half forms a soft raised petal surface.
            p = base + lateral * (half_w * math.cos(phi))
            p[1] += centerline_y + half_t * math.sin(phi)
            verts.append(p)

    faces = []
    for i in range(n_len - 1):
        for j in range(n_ring):
            jn = (j + 1) % n_ring
            a = i * n_ring + j
            b = i * n_ring + jn
            c = (i + 1) * n_ring + jn
            d = (i + 1) * n_ring + j
            faces.extend(((a, b, c), (a, c, d)))
    # End caps to center points; these close the tapered loft without open boundaries.
    start_id = len(verts)
    verts.append(np.array([cx, cy, cz]) + direction * (start_radius + length * 0.025)
                 + np.array([0.0, arch * math.sin(math.pi * 0.025), 0.0]))
    end_id = len(verts)
    verts.append(np.array([cx, cy, cz]) + direction * (start_radius + length * 0.975)
                 + np.array([0.0, arch * math.sin(math.pi * 0.975), 0.0]))
    for j in range(n_ring):
        jn = (j + 1) % n_ring
        faces.append((start_id, jn, j))
        a = (n_len - 1) * n_ring + j
        b = (n_len - 1) * n_ring + jn
        faces.append((end_id, a, b))
    mesh = trimesh.Trimesh(vertices=np.asarray(verts), faces=np.asarray(faces), process=True)
    trimesh.repair.fix_normals(mesh)
    if mesh.volume < 0:
        mesh.invert()
    return mesh


def flower(center_x: float, base_y: float, petal_count: int, radius: float,
           scale: float = 1.0, layer: str = "outer"):
    """Build one layered open-center flower, returning petals and fine center details."""
    petals = []
    veins = []
    cx, cz = center_x, 0.0
    length = radius * (0.82 if layer == "outer" else 0.68)
    width = radius * (0.34 if layer == "outer" else 0.25)
    start = radius * (0.18 if layer == "outer" else 0.13)
    y = base_y + (0.10 if layer == "outer" else 0.34)
    thick = 0.58 if layer == "outer" else 0.56
    for k in range(petal_count):
        angle = 2 * math.pi * (k + (0.5 if layer == "inner" else 0.0)) / petal_count
        petal = leaf_petal(length * scale, width * scale, thick, (cx, y, cz), angle,
                           start_radius=start, arch=0.30 if layer == "outer" else 0.24)
        petals.append(petal)
    return petals, veins


def make_scene() -> tuple[trimesh.Scene, dict]:
    gold = PBRMaterial(name="22K-yellow-gold-appearance", baseColorFactor=[241, 188, 54, 255],
                       metallicFactor=1.0, roughnessFactor=0.22)
    scene = trimesh.Scene()
    parts: dict[str, list[trimesh.Trimesh]] = {}

    def add_group(key: str, meshes: list[trimesh.Trimesh]):
        parts[key] = meshes
        combined = trimesh.util.concatenate(meshes)
        combined.visual = TextureVisuals(material=gold)
        scene.add_geometry(combined, node_name=key, geom_name=key)

    # Assumed US 7 inner bore: image has no ruler or known size reference.
    shank = sweep_ring_shank(inner_radius_mm=8.66, band_width_mm=1.75,
                              band_thickness_mm=1.05, profile="comfort_fit",
                              n_loop=160, n_prof=24)
    add_group("comfort_shank", [shank])

    crown_y = 9.25
    # Three primary rosettes plus two smaller end blossoms, matching the broad connected
    # floral cluster visible in the image rather than claiming hidden details are observed.
    specs = [(-10.5, 2.1, 9, 2.4), (-5.2, 3.25, 12, 3.55),
             (0.0, 3.45, 12, 3.75), (5.2, 3.25, 12, 3.55), (10.5, 2.1, 9, 2.4)]
    all_petals = []
    all_veins = []
    center_rims = []
    microbeads = []
    for x, scale, count, radius in specs:
        p, v = flower(x, crown_y, count, radius, scale=scale / 3.25, layer="outer")
        p2, v2 = flower(x, crown_y, max(7, count - 3), radius * 0.67,
                         scale=(scale / 3.25) * 0.92, layer="inner")
        all_petals.extend(p + p2)
        all_veins.extend(v + v2)
        # Open central eyelet preserves a real through-hole; no gemstone is inferred.
        center_rims.append(build_torus_ring(major_radius_mm=0.66 * scale / 3.25,
                                            minor_radius_mm=0.16, center=(x, crown_y + 0.58, 0.0),
                                            axis="y", n_major=48, n_minor=12))
        for k in range(10):
            a = 2 * math.pi * k / 10
            bead = trimesh.creation.icosphere(subdivisions=2, radius=0.105)
            bead.apply_translation([x + 0.92 * math.cos(a) * scale / 3.25,
                                    crown_y + 0.52,
                                    0.92 * math.sin(a) * scale / 3.25])
            microbeads.append(bead)

    add_group("layered_sculpted_petals", all_petals)
    if all_veins:
        add_group("petal_center_ridges", all_veins)
    add_group("open_center_collars", center_rims)
    add_group("micro_granulation", microbeads)

    # Fine flowing connectors and restrained shoulder arms; all dimensions are inferred.
    vines = []
    for zsign in (-1.0, 1.0):
        for xoff in (-1.0, 1.0):
            pts = np.array([
                [0.0, 9.05, zsign * 0.3],
                [xoff * 2.3, 9.50, zsign * 0.5],
                [xoff * 4.8, 9.68, zsign * 0.55],
                [xoff * 7.5, 9.56, zsign * 0.42],
            ])
            vines.append(build_curved_tube(pts, np.array([0.29, 0.25, 0.22, 0.19]),
                                           n_radial=12, cap_ends=True))
    # Scrolled end bridges visually tie the small blossoms to the central floral line.
    for side in (-1.0, 1.0):
        pts = np.array([[side * 6.7, 9.38, 0.0], [side * 8.0, 9.64, 0.0],
                        [side * 9.6, 9.54, 0.0], [side * 11.2, 9.34, 0.0]])
        vines.append(build_curved_tube(pts, np.array([0.20, 0.18, 0.17, 0.15]),
                                       n_radial=10, cap_ends=True))
    add_group("flowing_shoulder_vines", vines)

    # The image shows a very broad top; add two narrow underside rails to support the
    # floral span without filling the open spaces seen between the petals.
    rails = []
    for z in (-1.45, 1.45):
        pts = np.array([[-10.8, 9.42, z], [-7.0, 9.52, z], [-3.5, 9.55, z],
                        [0.0, 9.58, z], [3.5, 9.55, z], [7.0, 9.52, z], [10.8, 9.42, z]])
        rails.append(build_curved_tube(pts, 0.17, n_radial=10, cap_ends=True))
    add_group("under_gallery_supports", rails)
    return scene, parts


def build():
    if not SOURCE.exists():
        raise FileNotFoundError(f"Put the uploaded image at {SOURCE}")
    OUT.mkdir(parents=True, exist_ok=True)
    scene, parts = make_scene()
    glb = OUT / "model.glb"
    glb.write_bytes(scene.export(file_type="glb"))
    obj = OUT / "model.obj"
    scene.export(file_obj=obj, file_type="obj", mtl_name="model.mtl")
    reloaded = trimesh.load(str(glb), file_type="glb", force="scene")
    obj_reloaded = trimesh.load(str(obj), file_type="obj", force="scene")
    assert len(reloaded.geometry) == len(parts), (len(reloaded.geometry), len(parts))
    assert all(m.is_watertight for group in parts.values() for m in group), "A component has open topology"
    assert sum(len(m.faces) for m in obj_reloaded.geometry.values()) == sum(
        len(m.faces) for m in reloaded.geometry.values()
    ), "OBJ round-trip changed triangle count"
    fused = csg_union(list(reloaded.geometry.values()))
    fused_bodies = len(fused.split(only_watertight=False))
    assert fused.is_watertight, "Boolean union did not yield a closed mesh"
    fused_qc = validate_mesh(fused, name="image21_fused_concept", measure_thickness=True)
    thickness_report = fused_qc.get("wall_thickness_mm") or {}

    # Keep the uploaded source in the viewer's primary reference slot. Side and angle
    # views are model-derived because the user supplied only one oblique photograph.
    render_three_side_studio_views(glb, OUT, "gold_22k_yellow_polished", "diamond", size=640)
    for filename, target in (("reference.jpg", "render_top.jpg"),
                             ("reference_side.jpg", "render_side.jpg"),
                             ("reference_angle.jpg", "render_angle.jpg")):
        (OUT / filename).replace(OUT / target)
    Image.open(SOURCE).convert("RGB").save(OUT / "reference.jpg", quality=94, optimize=True)
    shutil.copyfile(OUT / "render_side.jpg", OUT / "reference_side.jpg")
    shutil.copyfile(OUT / "render_angle.jpg", OUT / "reference_angle.jpg")

    recipe = {
        "id": "ring_39_image21_flower_statement",
        "title": "Image 21 — Layered Five-Flower Gold Statement Ring",
        "model_status": "CONCEPTUAL_SINGLE_PHOTO_RECONSTRUCTION",
        "provenance": {
            "source": "User-provided image-21.png",
            "observed": ["yellow-gold appearance", "broad connected floral cluster", "multiple layered petals", "open-looking flower centers", "curved metal support visible below the crown"],
            "inferred": ["ring category", "five-flower arrangement", "US size 7 / 17.32 mm inner diameter", "22K yellow-gold appearance", "hidden shank and underside construction", "all dimensions and wall thicknesses"],
            "unknown": ["actual alloy/purity", "true scale", "finger size", "underside geometry", "whether any centers contain stones", "manufacturing intent"],
            "source_image_resolution_px": list(Image.open(SOURCE).size),
        },
        "design_parameters": {
            "assumed_size": "US 7 (17.32 mm bore)",
            "assumed_material_appearance": "22K yellow gold (visual only; alloy not established)",
            "ring_inner_radius_mm": 8.66,
            "band_width_mm": 1.75,
            "band_radial_thickness_mm": 1.05,
            "flower_count": 5,
            "construction": "separate editable GLB groups with open flower eyelets and underside support rails",
        },
        "modeling_notes": [
            "Thickness rework thickens petal shells and removes fine relief ridges to reduce fragile, undersized features.",
            "Re-run wall-thickness sampling on every revision; no manufacturing suitability is implied by this geometry adjustment.",
        ],
        "mesh_report": {
            "glb_bytes": glb.stat().st_size,
            "obj_bytes": obj.stat().st_size,
            "glb_geometries_after_reload": len(reloaded.geometry),
            "obj_geometries_after_reload": len(obj_reloaded.geometry),
            "all_component_meshes_watertight": True,
            "boolean_union_watertight": bool(fused.is_watertight),
            "boolean_union_connected_bodies": fused_bodies,
            "boolean_union_faces": int(len(fused.faces)),
            "wall_thickness_method": thickness_report.get("method"),
            "wall_thickness_samples": thickness_report.get("samples"),
            "wall_thickness_p5_mm": thickness_report.get("p5_mm"),
            "manufacturing_release": "NOT APPROVED — local thin details fail production review; qualified jeweler / setter / foundry review required",
        },
        "limitations": [
            "One low-resolution oblique photograph cannot establish exact 3D shape or dimensions.",
            "This is a visual interpretation of the visible floral cluster, not a claim of 1:1 reverse engineering.",
            "The inferred five-blossom arrangement, ring size, alloy appearance and underside need user confirmation.",
            "The Boolean result is watertight but currently contains multiple disconnected bodies; sampled local wall thickness is also too low for production. The model is not print/casting-ready.",
            "No printability, casting or stone-setting certification is claimed.",
        ],
    }
    (OUT / "recipe.json").write_text(json.dumps(recipe, indent=2) + "\n")
    print(json.dumps(recipe["mesh_report"], indent=2))
    print(f"Output: {OUT}")


if __name__ == "__main__":
    build()
