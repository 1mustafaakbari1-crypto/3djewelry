"""Offline evidence rendering with Blender/Cycles (CPU).

The browser viewer is the interactive product surface; this module exists so that the
repository can contain *real* renders of the *actual* generated geometry, produced by a
real path tracer. Nothing here is a mock-up: it renders the STL/GLB the CAD engine wrote.

Why Blender: Cycles is a physically based path tracer with real transmission, IOR and
dispersion handling, which is what a gemstone needs to look like a gemstone. EEVEE is
available too but is a rasteriser, so it is not used for evidence renders.

Status: WORKS when the ``bpy`` module is installed (``pip install bpy``). In containers
without X11/GL the library stubs in ``tools/headless/`` are required - see
docs/environment.md.
"""

from __future__ import annotations

import math
import os
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_METALS = {
    # PBR approximations used for the *preview*; the sourced physical data lives in
    # jf/data/materials.json and is what mass/thermal calculations use.
    "gold_18k_yellow": (0.944, 0.776, 0.373),
    "gold_18k_rose": (0.902, 0.596, 0.514),
    "gold_18k_white": (0.905, 0.912, 0.925),
    "platinum": (0.827, 0.827, 0.816),
    "sterling_silver": (0.941, 0.941, 0.929),
    "gold_14k_yellow": (0.933, 0.792, 0.463),
}


@dataclass
class StudioConfig:
    width: int = 900
    height: int = 900
    samples: int = 96
    exposure: float = 0.0
    hdri_strength: float = 1.0
    key_energy: float = 350.0
    fill_energy: float = 120.0
    rim_energy: float = 220.0
    film_transparent: bool = False
    background: tuple[float, float, float] = (0.02, 0.02, 0.025)

    def as_dict(self) -> dict:
        return {
            "resolution": [self.width, self.height], "samples": self.samples,
            "exposure": self.exposure, "key_energy_W": self.key_energy,
            "fill_energy_W": self.fill_energy, "rim_energy_W": self.rim_energy,
            "film_transparent": self.film_transparent,
            "engine": "CYCLES", "device": "CPU",
        }


def _clear(bpy):
    bpy.ops.wm.read_factory_settings(use_empty=True)


def _import_glb(bpy, path: str):
    bpy.ops.import_scene.gltf(filepath=path)
    # Blender's glTF importer creates FLAT-shaded meshes by default, so the NORMAL data in
    # the file is ignored and a polished surface renders as facets. The exported normals are
    # already split at sharp edges (jf/export.py `_split_normals`), which means smooth
    # shading reproduces exactly what the file specifies: smooth across curved surfaces,
    # crisp at the 90 degree edge where a pierced sheet meets the wall of a hole.
    for obj in bpy.context.scene.objects:
        if obj.type != "MESH":
            continue
        for poly in obj.data.polygons:
            poly.use_smooth = True
        try:                        # Blender <4.1 needs auto-smooth for split normals
            obj.data.use_auto_smooth = True
            obj.data.auto_smooth_angle = 0.61
        except AttributeError:
            pass


def _add_light(bpy, name, kind, loc, energy, size=1.0, rot=(0, 0, 0)):
    data = bpy.data.lights.new(name, type=kind)
    data.energy = energy
    if kind == "AREA":
        data.size = size
    ob = bpy.data.objects.new(name, data)
    ob.location = loc
    ob.rotation_euler = rot
    bpy.context.scene.collection.objects.link(ob)
    return ob


def _studio(bpy, cfg: StudioConfig):
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = cfg.samples
    sc.cycles.use_denoising = True
    try:
        sc.cycles.max_bounces = 32
        sc.cycles.transmission_bounces = 24
        sc.cycles.glossy_bounces = 16
        sc.cycles.transparent_max_bounces = 24
    except Exception:
        pass
    sc.render.resolution_x = cfg.width
    sc.render.resolution_y = cfg.height
    sc.render.film_transparent = cfg.film_transparent
    sc.view_settings.view_transform = "Filmic"
    sc.view_settings.look = "Medium High Contrast"
    sc.view_settings.exposure = cfg.exposure
    sc.view_settings.exposure = cfg.exposure

    world = bpy.data.worlds.new("jf_world")
    sc.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs[0].default_value = (*cfg.background, 1.0)
    bg.inputs[1].default_value = cfg.hdri_strength

    # A studio needs something for polished metal to reflect. Three area lights alone
    # leave the band black, so we add a large soft gradient environment built from a
    # Sky texture plus two big emissive "softbox" cards. These are real scene objects
    # that appear in reflections - not a background image.
    # Neutral studio gradient rather than a sky: a saturated sky tints polished metal and
    # makes gold read as silver in the evidence renders.
    sky = world.node_tree.nodes.new("ShaderNodeTexGradient")
    ramp = world.node_tree.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.25
    ramp.color_ramp.elements[0].color = (0.045, 0.045, 0.05, 1.0)
    ramp.color_ramp.elements[1].position = 0.95
    ramp.color_ramp.elements[1].color = (0.62, 0.62, 0.64, 1.0)
    mapping = world.node_tree.nodes.new("ShaderNodeMapping")
    texco = world.node_tree.nodes.new("ShaderNodeTexCoord")
    mapping.inputs["Rotation"].default_value = (math.radians(90), 0, 0)
    world.node_tree.links.new(texco.outputs["Generated"], mapping.inputs["Vector"])
    world.node_tree.links.new(mapping.outputs[0], sky.inputs[0])
    world.node_tree.links.new(sky.outputs[0], ramp.inputs[0])
    _unused_sky = None
    for attr, val in (("sun_intensity", 0.55), ("air_density", 1.2), ("dust_density", 0.6),
                      ("altitude", 200.0), ("sun_size", 0.02)):
        if hasattr(sky, attr):
            try:
                setattr(sky, attr, val)
            except Exception:
                pass
    world.node_tree.links.new(ramp.outputs[0], bg.inputs[0])
    bg.inputs[1].default_value = 1.6

    for tag, size, energy, loc, rot in (
        ("softbox_L", 40.0, 900.0, (-42, -26, 28), (math.radians(62), 0, math.radians(-58))),
        ("softbox_R", 40.0, 700.0, (46, -22, 22), (math.radians(70), 0, math.radians(64))),
        ("softbox_T", 26.0, 450.0, (0, 6, 46), (0, 0, 0)),
    ):
        bpy.ops.mesh.primitive_plane_add(size=size, location=loc, rotation=rot)
        card = bpy.context.object
        card.name = tag
        mat = bpy.data.materials.new(tag)
        mat.use_nodes = True
        nt = mat.node_tree
        for n in list(nt.nodes):
            nt.nodes.remove(n)
        outn = nt.nodes.new("ShaderNodeOutputMaterial")
        em = nt.nodes.new("ShaderNodeEmission")
        em.inputs[0].default_value = (1.0, 0.98, 0.95, 1.0)
        em.inputs[1].default_value = energy
        nt.links.new(em.outputs[0], outn.inputs[0])
        card.data.materials.append(mat)
        # the card must not be visible to camera rays, only to reflection/glossy rays
        card.visible_camera = False

    # softboxes: three area lights give the specular highlights that read as polished metal
    _add_light(bpy, "key", "AREA", (18, -26, 24), cfg.key_energy, size=18,
               rot=(math.radians(52), 0, math.radians(38)))
    _add_light(bpy, "fill", "AREA", (-26, -12, 10), cfg.fill_energy, size=24,
               rot=(math.radians(70), 0, math.radians(-62)))
    _add_light(bpy, "rim", "AREA", (0, 30, 18), cfg.rim_energy, size=20,
               rot=(math.radians(115), 0, math.radians(180)))


def _camera(bpy, target, distance, elevation_deg, azimuth_deg, lens=85.0):
    cam_data = bpy.data.cameras.new("cam")
    cam_data.lens = lens
    cam = bpy.data.objects.new("cam", cam_data)
    bpy.context.scene.collection.objects.link(cam)
    bpy.context.scene.camera = cam
    el = math.radians(elevation_deg)
    az = math.radians(azimuth_deg)
    loc = (target[0] + distance * math.cos(el) * math.sin(az),
           target[1] - distance * math.cos(el) * math.cos(az),
           target[2] + distance * math.sin(el))
    cam.location = loc
    bpy.context.view_layer.update()
    direction = (target[0] - loc[0], target[1] - loc[1], target[2] - loc[2])
    import mathutils
    q = mathutils.Vector(direction).to_track_quat("-Z", "Y")
    cam.rotation_euler = q.to_euler()
    return cam


def render_glb(glb_path: str, out_png: str, cfg: StudioConfig | None = None,
               elevation_deg: float = 22.0, azimuth_deg: float = 24.0,
               distance_mul: float = 1.55, lens: float = 85.0) -> dict:
    """Render an existing GLB with the studio setup. Returns the render record."""
    import bpy
    cfg = cfg or StudioConfig()
    _clear(bpy)
    _import_glb(bpy, glb_path)
    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    if not meshes:
        raise RuntimeError("no mesh objects imported from GLB")
    # bounding sphere of all geometry for framing
    import mathutils
    pts = []
    for o in meshes:
        for c in o.bound_box:
            pts.append(o.matrix_world @ mathutils.Vector(c))
    xs = [p.x for p in pts]; ys = [p.y for p in pts]; zs = [p.z for p in pts]
    target = ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, (min(zs) + max(zs)) / 2)
    radius = max(max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs)) / 2
    # frame the model from the real horizontal field of view of the chosen lens
    sensor = 36.0
    fov = 2 * math.atan(sensor / (2 * lens))
    distance = (radius / math.tan(fov / 2)) * distance_mul
    _studio(bpy, cfg)
    _camera(bpy, target, distance, elevation_deg, azimuth_deg, lens)
    sc = bpy.context.scene
    sc.render.filepath = str(out_png)
    sc.render.image_settings.file_format = "PNG"
    bpy.ops.render.render(write_still=True)
    return {"render": str(out_png), "config": cfg.as_dict(),
            "camera": {"elevation_deg": elevation_deg, "azimuth_deg": azimuth_deg,
                       "distance_mul": distance_mul, "lens_mm": lens, "target": list(target)},
            "objects": len(meshes)}
