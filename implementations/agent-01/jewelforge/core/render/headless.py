"""Headless raster renderer (numpy only).

WHY: the project must be able to show REAL renders of the real geometry without
a GPU or a browser. This module rasterises the actual tessellated mesh with a
z-buffer, a Lambert + Blinn-Phong shading model and three-area studio lighting,
and writes PNGs. It is a simple rasteriser, not a path tracer: it has no
inter-reflections, no caustics, no refraction (so a diamond does not sparkle like
a real diamond). That limitation is stated wherever the images are used.

It is used for
  * the CI-renderable evidence images in reports/,
  * a quick visual check while building geometry,
  * the thumbnail of a job when WebGL is unavailable.
The interactive viewer (three.js) is the primary presentation.
"""
from __future__ import annotations

import math

import numpy as np
from PIL import Image

from ..geometry.mesh import MeshData


def _normalise(v: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(v)
    return v / n if n > 1e-12 else v


def look_at(eye, target, up=(0.0, 0.0, 1.0)) -> np.ndarray:
    eye = np.asarray(eye, float)
    target = np.asarray(target, float)
    up = np.asarray(up, float)
    f = _normalise(target - eye)
    s = _normalise(np.cross(f, up))
    u = np.cross(s, f)
    m = np.eye(4)
    m[0, :3], m[1, :3], m[2, :3] = s, u, -f
    m[:3, 3] = -m[:3, :3] @ eye
    return m


def _project(verts: np.ndarray, view: np.ndarray, fov_deg: float, width: int,
             height: int) -> np.ndarray:
    cam = verts @ view[:3, :3].T + view[:3, 3]
    z = -cam[:, 2]
    z = np.where(z < 1e-4, 1e-4, z)
    f = 1.0 / math.tan(math.radians(fov_deg) / 2)
    aspect = width / height
    x = (cam[:, 0] * f / aspect) / z
    y = (cam[:, 1] * f) / z
    return np.stack([(x * 0.5 + 0.5) * width, (0.5 - y * 0.5) * height, z], axis=1)


def render(mesh: MeshData | list[MeshData], *, width: int = 900, height: int = 700,
           eye=(40, -70, 45), target=(0, 0, 0), fov_deg: float = 30.0,
           base_colour=(0.86, 0.68, 0.28), background=(0.06, 0.07, 0.09),
           metallic: float = 0.9, roughness: float = 0.25,
           supersample: int = 2, edges: bool = False,
           colours=None, roughnesses=None, metallicities=None):
    """Render one or more meshes into an RGB float array (and optionally a depth).

    Colours are drawn with a simple environment approximation: a key light, a
    fill light and a sky gradient reflection, modulated by roughness. This is
    enough to read form and piercing; it is NOT a physically based glTF render.

    `colours`, `roughnesses` and `metallicities` may each be a sequence parallel to
    `meshes` (or None). Per-mesh colour is REQUIRED to read a multi-material
    design: the Cartier Trinity is three different golds, and B.zero1 is rose gold
    plus black ceramic. Rendering all parts in one colour made those designs
    unreadable (measured - the first Trinity render was three identical brasses).
    """
    meshes = mesh if isinstance(mesh, (list, tuple)) else [mesh]
    W, H = width * supersample, height * supersample
    zbuf = np.full((H, W), np.inf)
    img = np.zeros((H, W, 3), float)
    img[:] = np.array(background, float)
    view = look_at(eye, target)
    light_dir = _normalise(np.array([-0.4, -0.7, 0.6]))
    fill_dir = _normalise(np.array([0.7, -0.2, 0.2]))
    sky = np.array([0.55, 0.62, 0.75])
    ground = np.array([0.10, 0.09, 0.08])
    base = np.array(base_colour, float)

    def _pick(seq, i, default):
        if seq is None:
            return default
        try:
            v = seq[i]
        except (IndexError, TypeError):
            return default
        return default if v is None else v

    for mi, m in enumerate(meshes):
        if m is None or m.tri_count == 0:
            continue
        v = np.asarray(m.vertices, float)
        f = np.asarray(m.faces, np.int64)
        p = _project(v, view, fov_deg, W, H)
        # face normals in world space
        a, b, c = v[f[:, 0]], v[f[:, 1]], v[f[:, 2]]
        fn = np.cross(b - a, c - a)
        fn /= np.maximum(np.linalg.norm(fn, axis=1, keepdims=True), 1e-12)
        # camera-facing check (view direction is -Z in camera space)
        cam_centres = ((a + b + c) / 3.0) @ view[:3, :3].T + view[:3, 3]
        facing = fn @ view[:3, :3].T
        visible = (facing[:, 2] < 0)  # normal points towards the camera
        base = np.array(_pick(colours, mi, base_colour), float)
        rough = float(_pick(roughnesses, mi, roughness))
        metal = float(_pick(metallicities, mi, metallic))
        order = np.argsort(-p[f[:, 0], 2])
        for fi in order:
            if not visible[fi]:
                continue
            tri = p[f[fi]]
            if np.any(tri[:, 2] <= 0.01):
                continue
            x0, y0 = tri[:, 0], tri[:, 1]
            xmin, xmax = int(max(0, math.floor(x0.min()))), int(min(W - 1, math.ceil(x0.max())))
            ymin, ymax = int(max(0, math.floor(y0.min()))), int(min(H - 1, math.ceil(y0.max())))
            if xmin > xmax or ymin > ymax:
                continue
            xs = np.arange(xmin, xmax + 1)
            ys = np.arange(ymin, ymax + 1)
            X, Y = np.meshgrid(xs, ys)
            # barycentric
            d = (y0[1] - y0[2]) * (x0[0] - x0[2]) + (x0[2] - x0[1]) * (y0[0] - y0[2])
            if abs(d) < 1e-12:
                continue
            w0 = ((y0[1] - y0[2]) * (X - x0[2]) + (x0[2] - x0[1]) * (Y - y0[2])) / d
            w1 = ((y0[2] - y0[0]) * (X - x0[2]) + (x0[0] - x0[2]) * (Y - y0[2])) / d
            w2 = 1 - w0 - w1
            inside = (w0 >= 0) & (w1 >= 0) & (w2 >= 0)
            if not inside.any():
                continue
            z = w0 * tri[0, 2] + w1 * tri[1, 2] + w2 * tri[2, 2]
            sub_z = zbuf[ymin:ymax + 1, xmin:xmax + 1]
            upd = inside & (z < sub_z)
            if not upd.any():
                continue
            sub_z[upd] = z[upd]
            n = fn[fi]
            # shading
            ndl = max(0.0, float(n @ light_dir))
            ndf = max(0.0, float(n @ fill_dir)) * 0.35
            vdir = -_normalise(np.asarray(eye, float) - (a[fi] + b[fi] + c[fi]) / 3.0)
            half = _normalise(light_dir + vdir)
            spec = max(0.0, float(n @ half)) ** (2 + 60 * (1 - rough))
            # cheap environment: sky above / ground below, mixed by the normal
            env = sky * max(0.0, n[2] * 0.5 + 0.5) + ground * max(0.0, -n[2] * 0.5 + 0.5)
            col = (base * (0.20 + 0.75 * ndl + ndf) + spec * (0.35 + 0.65 * metal) * 1.1
                   + env * (0.16 + 0.34 * metal) * base)
            img[ymin:ymax + 1, xmin:xmax + 1][upd] = np.clip(col, 0, 1)

    if edges:
        # optional contour: depth discontinuities drawn dark
        dz = np.abs(np.diff(zbuf, axis=0, prepend=zbuf[:1]))
        edge = (dz > np.nanpercentile(dz[np.isfinite(zbuf)], 99.0)) & np.isfinite(zbuf)
        img[edge] *= 0.25

    if supersample > 1:
        img = img.reshape(height, supersample, width, supersample, 3).mean(axis=(1, 3))
    return img


def save_png(img: np.ndarray, path: str) -> str:
    Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8)).save(path)
    return path


def render_views(meshes, path_prefix: str, *, colours=None, width: int = 800,
                 height: int = 640, views=None) -> list[str]:
    """Render a standard turntable set: front, three-quarter, top, side."""
    views = views or [(0, -80, 25), (55, -60, 40), (10, -10, 95), (80, -5, 12)]
    out = []
    for i, eye in enumerate(views):
        img = render(meshes, width=width, height=height, eye=eye)
        out.append(save_png(img, f"{path_prefix}_{i}.png"))
    return out
