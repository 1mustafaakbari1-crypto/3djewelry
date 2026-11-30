"""Presentation transform.

Models are authored with the ring axis on +Z and the stone on +Y (the convention
that keeps B-rep revolve/sweep construction exact and the print orientation
natural). For display the model is rotated +90 deg about X so the stone points
up, which is how a jeweller photographs a ring.

The rotation is applied ONLY to presentation artefacts (GLB viewer node, renders).
STL/STEP/3MF keep the authored coordinates, and every report states which frame a
file is in - a silently rotated manufacturing file is a real defect source.
"""
from __future__ import annotations

import math

import numpy as np


def presentation_matrix() -> np.ndarray:
    c, s = math.cos(math.radians(90)), math.sin(math.radians(90))
    m = np.eye(4)
    m[1, 1], m[1, 2] = c, -s
    m[2, 1], m[2, 2] = s, c
    return m


def presentation_quaternion() -> list[float]:
    """Quaternion [x, y, z, w] for +90 deg about X."""
    return [math.sin(math.radians(45)), 0.0, 0.0, math.cos(math.radians(45))]


def display_mesh(mesh):
    return mesh.transformed(presentation_matrix(), name=mesh.name)


def display_items(assembly, deflection: float = 0.05):
    """Component meshes + PBR materials, oriented for display."""
    from ..materials import pbr_gem, pbr_metal
    items = []
    for c in assembly.components:
        if c.kind == "tooling":
            continue
        try:
            m = display_mesh(c.to_mesh(deflection))
        except Exception:
            continue
        if c.material_type == "gem":
            mat = pbr_gem(c.material_id)
        else:
            mat = {**pbr_metal(c.material_id), "type": "metal"}
        items.append({"mesh": m, "material": mat, "component": c.id, "kind": c.kind})
    return items
