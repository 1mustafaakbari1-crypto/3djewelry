"""Software rasteriser used to produce inspection renders of real geometry.

Why a CPU renderer exists
-------------------------
The browser viewer (three.js) is the interactive surface. For automated
inspection and for the benchmark evidence we need images produced without a
GPU or a browser, from the exact same geometry that is exported. This module
rasterises the exported meshes with a z-buffer and shades them with a
metallic-roughness model lit by a procedural studio environment.

It is a *real-time style* approximation, not a physically based path tracer:
  * one bounce environment reflection, no ray-traced shadows or caustics,
  * gems are shaded with a Fresnel/transmission approximation, not refraction,
  * a soft contact shadow is analytic, not traced.
Those limits are stated in every report that quotes these images.
"""
from __future__ import annotations

import math
import struct
import zlib
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ..geometry.mesh import Mesh


# ---------------------------------------------------------------------------
# minimal PNG writer (no external image library required)
# ---------------------------------------------------------------------------
def write_png(path, rgb: np.ndarray) -> dict:
    """Write an 8-bit RGB PNG using zlib + explicit chunk CRCs."""
    path = Path(path)
    arr = np.clip(rgb, 0, 1)
    arr8 = (arr * 255.0 + 0.5).astype(np.uint8)
    h, w, _ = arr8.shape
    raw = b"".join(b"\x00" + arr8[y].tobytes() for y in range(h))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + tag + data +
                struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) +
           chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))
    path.write_bytes(png)
    return {"path": str(path), "width": w, "height": h, "bytes": len(png)}


# ---------------------------------------------------------------------------
# colour helpers
# ---------------------------------------------------------------------------
def srgb_to_linear(c):
    c = np.asarray(c, dtype=float)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def linear_to_srgb(c):
    c = np.clip(c, 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.power(c, 1 / 2.4) - 0.055)


def aces(x):
    a, b, c, d, e = 2.51, 0.03, 2.43, 0.59, 0.14
    return np.clip((x * (a * x + b)) / (x * (c * x + d) + e), 0, 1)


STUDIO = {
    "key_dir": np.array([0.45, 0.62, 0.65]),
    "fill_dir": np.array([-0.7, 0.25, 0.4]),
    "rim_dir": np.array([-0.2, -0.6, -0.75]),
}


def _normalize(v):
    v = np.asarray(v, dtype=float)
    return v / np.linalg.norm(v)


def environment(direction: np.ndarray) -> np.ndarray:
    """Cheap studio HDR: sky gradient + 2 soft boxes + warm floor bounce."""
    d = direction / np.maximum(np.linalg.norm(direction, axis=-1, keepdims=True), 1e-9)
    up = d[..., 2]
    sky = 0.35 + 0.75 * np.clip(up, 0, 1)[..., None] * np.array([0.62, 0.70, 0.85])
    floor = np.clip(-up, 0, 1)[..., None] * np.array([0.10, 0.085, 0.07])
    env = sky * 0.9 + floor
    for name, intensity, colour, sharp in (
            ("key", 9.0, np.array([1.0, 0.97, 0.92]), 220.0),
            ("fill", 2.2, np.array([0.85, 0.90, 1.0]), 90.0),
            ("rim", 3.0, np.array([1.0, 0.93, 0.85]), 140.0)):
        v = _normalize(STUDIO[f"{name}_dir"])
        cosang = np.clip(d @ v, 0, 1)
        env = env + (cosang ** sharp * intensity)[..., None] * colour
    return env


# ---------------------------------------------------------------------------
# camera
# ---------------------------------------------------------------------------
@dataclass
class Camera:
    azimuth_deg: float = 40.0
    elevation_deg: float = 22.0
    distance_mm: float = 70.0
    target: tuple = (0.0, 4.0, 0.0)
    fov_deg: float = 32.0
    width: int = 900
    height: int = 700
    orthographic: bool = False

    def basis(self):
        az = math.radians(self.azimuth_deg)
        el = math.radians(self.elevation_deg)
        eye = np.array(self.target) + self.distance_mm * np.array(
            [math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el)])
        forward = _normalize(np.array(self.target) - eye)
        world_up = np.array([0, 0, 1.0])
        right = _normalize(np.cross(forward, world_up))
        up = np.cross(right, forward)
        return eye, forward, right, up

    def project(self, verts: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        eye, forward, right, up = self.basis()
        rel = verts - eye
        x = rel @ right
        y = rel @ up
        z = rel @ forward
        z = np.maximum(z, 1e-6)
        aspect = self.width / self.height
        f = 1.0 / math.tan(math.radians(self.fov_deg) / 2)
        sx = (x * f / aspect / z) * 0.5 + 0.5
        sy = 0.5 - (y * f / z) * 0.5
        return np.column_stack([sx * self.width, sy * self.height]), z


# ---------------------------------------------------------------------------
# rendering
# ---------------------------------------------------------------------------
def render_scene(items: list[dict], camera: Camera, background_top=(0.05, 0.055, 0.065),
                 background_bottom=(0.015, 0.017, 0.02), samples: int = 1,
                 exposure: float = 1.0) -> np.ndarray:
    """items: [{'mesh': Mesh, 'material': {...}, 'label': str}] -> linear RGB image."""
    W, H = camera.width, camera.height
    zbuf = np.full((H, W), np.inf)
    gbuf_pos = np.zeros((H, W, 3))
    gbuf_nrm = np.zeros((H, W, 3))
    gbuf_mat = np.full((H, W), -1, dtype=np.int32)
    gbuf_albedo = np.zeros((H, W, 3))
    gbuf_rough = np.zeros((H, W))
    gbuf_metal = np.zeros((H, W))

    for midx, item in enumerate(items):
        mesh: Mesh = item["mesh"]
        material = item.get("material", {})
        if len(mesh.faces) == 0:
            continue
        verts = mesh.vertices
        normals = mesh.vertex_normals()
        screen, z = camera.project(verts)
        tris = mesh.faces
        sx, sy = screen[:, 0], screen[:, 1]
        tz = z[tris]
        cam_pos = camera.basis()[0]
        for t in range(len(tris)):
            i0, i1, i2 = tris[t]
            if tz[t].min() <= 0:
                continue
            x0, y0 = sx[i0], sy[i0]
            x1, y1 = sx[i1], sy[i1]
            x2, y2 = sx[i2], sy[i2]
            minx = max(int(math.floor(min(x0, x1, x2))), 0)
            maxx = min(int(math.ceil(max(x0, x1, x2))), W - 1)
            miny = max(int(math.floor(min(y0, y1, y2))), 0)
            maxy = min(int(math.ceil(max(y0, y1, y2))), H - 1)
            if minx > maxx or miny > maxy:
                continue
            xs = np.arange(minx, maxx + 1) + 0.5
            ys = np.arange(miny, maxy + 1) + 0.5
            px, py = np.meshgrid(xs, ys)
            denom = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
            if abs(denom) < 1e-12:
                continue
            w0 = ((y1 - y2) * (px - x2) + (x2 - x1) * (py - y2)) / denom
            w1 = ((y2 - y0) * (px - x2) + (x0 - x2) * (py - y2)) / denom
            w2 = 1.0 - w0 - w1
            inside = (w0 >= -1e-6) & (w1 >= -1e-6) & (w2 >= -1e-6)
            if not inside.any():
                continue
            # perspective-correct depth via reciprocal interpolation
            invz = w0 / tz[t][0] + w1 / tz[t][1] + w2 / tz[t][2]
            depth = 1.0 / np.maximum(invz, 1e-9)
            sub_z = zbuf[miny:maxy + 1, minx:maxx + 1]
            mask = inside & (depth < sub_z)
            if not mask.any():
                continue
            nrm = (normals[i0] * w0[..., None] + normals[i1] * w1[..., None]
                   + normals[i2] * w2[..., None])
            nlen = np.linalg.norm(nrm, axis=-1, keepdims=True)
            nrm = nrm / np.maximum(nlen, 1e-9)
            pos = (verts[i0] * w0[..., None] + verts[i1] * w1[..., None]
                   + verts[i2] * w2[..., None])
            sub_z[mask] = depth[mask]
            gbuf_pos[miny:maxy + 1, minx:maxx + 1][mask] = pos[mask]
            gbuf_nrm[miny:maxy + 1, minx:maxx + 1][mask] = nrm[mask]
            gbuf_mat[miny:maxy + 1, minx:maxx + 1][mask] = midx
            gbuf_albedo[miny:maxy + 1, minx:maxx + 1][mask] = material.get(
                "base_color", [0.8, 0.7, 0.4])
            gbuf_rough[miny:maxy + 1, minx:maxx + 1][mask] = material.get("roughness", 0.15)
            gbuf_metal[miny:maxy + 1, minx:maxx + 1][mask] = 1.0 if material.get(
                "metallic", 0.0) > 0.5 else 0.0

    # --- back plate ------------------------------------------------------
    ygrad = np.linspace(0, 1, H)[:, None, None]
    bg = (np.array(background_top)[None, None, :] * (1 - ygrad) +
          np.array(background_bottom)[None, None, :] * ygrad)
    image = np.repeat(bg, W, axis=1).astype(float)

    covered = gbuf_mat >= 0
    if not covered.any():
        return linear_to_srgb(aces(image * exposure))

    eye = camera.basis()[0]
    P = gbuf_pos[covered]
    N = gbuf_nrm[covered]
    V = _normalize(eye[None, :] - P)
    # face the viewer
    flip = (N * V).sum(axis=1) < 0
    N[flip] *= -1
    albedo = gbuf_albedo[covered]
    rough = np.clip(gbuf_rough[covered], 0.02, 1.0)
    metallic = gbuf_metal[covered]
    is_gem = np.array([items[i].get("material", {}).get("type") == "gem"
                       for i in gbuf_mat[covered]])

    NdotV = np.clip((N * V).sum(axis=1), 1e-4, 1.0)
    R = 2 * NdotV[:, None] * N - V
    env_r = environment(R)
    env_d = environment(N)

    # Fresnel (Schlick, F0 from IOR for dielectrics, base colour for metals)
    f0_metal = albedo
    ior = np.array([items[i].get("material", {}).get("ior") or 1.5
                    for i in gbuf_mat[covered]], dtype=float)
    f0_diel = ((ior - 1) / (ior + 1)) ** 2
    F0 = np.where(metallic[:, None] > 0.5, f0_metal, f0_diel[:, None])
    fres = F0 + (1 - F0) * (1 - NdotV[:, None]) ** 5

    # GGX specular for the three lights
    spec = np.zeros_like(P)
    for name, intensity, colour in (("key", 9.0, np.array([1.0, 0.97, 0.92])),
                                    ("fill", 2.2, np.array([0.85, 0.9, 1.0])),
                                    ("rim", 3.0, np.array([1.0, 0.93, 0.85]))):
        L = _normalize(STUDIO[f"{name}_dir"])
        Hh = _normalize(L[None, :] + V)
        NdotL = np.clip(N @ L, 0, 1)
        NdotH = np.clip((N * Hh).sum(axis=1), 0, 1)
        a = rough ** 2
        d = a ** 2 / (math.pi * ((NdotH ** 2 * (a ** 2 - 1) + 1) ** 2) + 1e-9)
        spec += (d * NdotL * intensity)[:, None] * colour[None, :]

    # diffuse / metal response
    metal_col = env_r * fres + spec * 0.12
    diel_diffuse = env_d * albedo * (1 - metallic[:, None]) * 0.9
    diel_spec = env_r * fres + spec * (1 - rough[:, None]) * 0.5
    metal_out = metal_col * albedo
    colour = np.where(metallic[:, None] > 0.5, metal_out, diel_diffuse + diel_spec)

    # gems: transmitted body colour + strong facet highlights
    if is_gem.any():
        # layered approximation of a brilliant's light return: body colour from the
        # facet normal's environment lookup, a broad transmitted term and a very
        # sharp facet highlight so individual facets read as facets.
        gem_env = environment(R) * 0.5
        facet = (np.abs((N * V).sum(axis=1)) ** 24)[:, None]
        gem_body = gem_env * albedo * 1.6 + spec * 0.45 + facet * 0.9
        gem_body += (1 - NdotV[:, None]) * 0.22 * albedo
        colour[is_gem] = gem_body[is_gem]
        # slight chromatic separation to suggest dispersion
        disp = 0.04
        colour[is_gem, 0] *= 1.0 + disp
        colour[is_gem, 2] *= 1.0 - disp

    # analytic contact shadow on the floor (z = min plane)
    floor_z = gbuf_pos[..., 2].min() if covered.any() else 0.0
    image[covered] = colour
    # ground plane darkening by height above floor (cheap ambient occlusion)
    height = np.clip((gbuf_pos[..., 2] - floor_z) / 6.0, 0, 1)
    ao = 0.72 + 0.28 * height
    image = image * np.where(covered[..., None], ao[..., None], 1.0)
    return linear_to_srgb(aces(image * exposure))


def render_views(items: list[dict], out_dir, prefix: str = "view", views=None,
                 width: int = 900, height: int = 700, distance_mm: float = 70.0,
                 target=(0, 4, 0)) -> list[dict]:
    views = views or [("hero", 38, 22), ("front", 90, 8), ("side", 0, 8),
                      ("top", 45, 88), ("bottom", -45, -88), ("detail", 30, 14)]
    out = []
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    for name, az, el in views:
        cam = Camera(azimuth_deg=az, elevation_deg=el, distance_mm=distance_mm,
                     target=target, width=width, height=height)
        img = render_scene(items, cam)
        p = Path(out_dir) / f"{prefix}_{name}.png"
        info = write_png(p, img)
        info.update(view=name, azimuth=az, elevation=el, camera_distance_mm=distance_mm)
        out.append(info)
    return out
