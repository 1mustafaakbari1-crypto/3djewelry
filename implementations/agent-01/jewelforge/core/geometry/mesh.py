"""Mesh + part data model shared by every subsystem.

Design rules enforced here:
  * Every geometric part carries PROVENANCE (observed / measured / user-supplied /
    inferred / unknown). Nothing is silently promoted to "measured".
  * Every part carries UNITS (always millimetres internally).
  * An assembly is a tree of parts plus a boolean/composition recipe, so the
    parametric hierarchy survives tessellation and export.
"""
from __future__ import annotations

import enum
import math
import uuid
from dataclasses import dataclass, field
from typing import Any

import numpy as np


class Provenance(str, enum.Enum):
    """Where a number came from. This is the honesty backbone of the system."""

    OBSERVED = "observed"          # directly visible in a photograph (pixels)
    MEASURED = "measured"          # comes with a physical/user measurement
    USER_SUPPLIED = "user_supplied"
    INFERRED = "inferred"          # derived by an algorithm/assumption
    UNKNOWN = "unknown"            # not determinable from the inputs

    @property
    def trust(self) -> float:
        return {
            "measured": 1.00,
            "user_supplied": 0.95,
            "observed": 0.75,
            "inferred": 0.40,
            "unknown": 0.00,
        }[self.value]


@dataclass
class MeshData:
    """A triangle mesh, millimetre units, right-handed, +Z = up."""

    vertices: np.ndarray            # (n, 3) float64 mm
    faces: np.ndarray               # (m, 3) int32
    part_id: str = ""
    name: str = "mesh"
    material_id: str | None = None

    def __post_init__(self) -> None:
        self.vertices = np.asarray(self.vertices, dtype=np.float64).reshape(-1, 3)
        if self.faces is None or len(self.faces) == 0:
            self.faces = np.zeros((0, 3), dtype=np.int32)
        self.faces = np.asarray(self.faces, dtype=np.int32).reshape(-1, 3)

    @property
    def tri_count(self) -> int:
        return int(len(self.faces))

    @property
    def vert_count(self) -> int:
        return int(len(self.vertices))

    def bounds(self) -> tuple[np.ndarray, np.ndarray]:
        if not len(self.vertices):
            return np.zeros(3), np.zeros(3)
        return self.vertices.min(axis=0), self.vertices.max(axis=0)

    def dimensions(self) -> np.ndarray:
        lo, hi = self.bounds()
        return hi - lo

    def volume_signed_mm3(self) -> float:
        """Signed volume via the divergence theorem (positive if outward normals)."""
        if not len(self.faces):
            return 0.0
        v = self.vertices
        f = self.faces
        a, b, c = v[f[:, 0]], v[f[:, 1]], v[f[:, 2]]
        return float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6.0)

    def volume_mm3(self) -> float:
        return abs(self.volume_signed_mm3())

    def surface_area_mm2(self) -> float:
        if not len(self.faces):
            return 0.0
        v = self.vertices
        f = self.faces
        a, b, c = v[f[:, 0]], v[f[:, 1]], v[f[:, 2]]
        return float((0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1)).sum())

    def translated(self, offset) -> "MeshData":
        out = MeshData(self.vertices + np.asarray(offset, dtype=float), self.faces.copy(),
                       self.part_id, self.name, self.material_id)
        return out

    def transformed(self, matrix4: np.ndarray) -> "MeshData":
        m = np.asarray(matrix4, dtype=float)
        v = np.c_[self.vertices, np.ones(len(self.vertices))] @ m.T
        return MeshData(v[:, :3] / v[:, 3:4], self.faces.copy(), self.part_id, self.name,
                        self.material_id)


@dataclass
class Part:
    """A named, editable component of a jewellery assembly."""

    name: str
    kind: str                                  # shank | prong | head | pavé | stone | ...
    mesh: MeshData | None = None
    shape: Any = None                          # live TopoDS_Shape (B-rep) if built by OCCT
    material_id: str | None = None
    parameters: dict[str, float] = field(default_factory=dict)
    provenance: dict[str, Provenance] = field(default_factory=dict)
    confidence: float = 1.0
    notes: list[str] = field(default_factory=list)
    part_id: str = field(default_factory=lambda: "P-" + uuid.uuid4().hex[:8])
    parent_id: str | None = None
    operations: list[str] = field(default_factory=list)   # booleans applied to this part

    def add_parameter(self, key: str, value: float, provenance: Provenance) -> None:
        self.parameters[key] = float(value)
        self.provenance[key] = provenance

    def to_metadata(self) -> dict:
        lo, hi = (self.mesh.bounds() if self.mesh is not None
                  else (np.zeros(3), np.zeros(3)))
        return {
            "part_id": self.part_id,
            "name": self.name,
            "kind": self.kind,
            "parent_id": self.parent_id,
            "material_id": self.material_id,
            "triangles": self.mesh.tri_count if self.mesh is not None else None,
            "vertices": self.mesh.vert_count if self.mesh is not None else None,
            "dimensions_mm": [round(float(x), 4) for x in (hi - lo)],
            "bbox_min_mm": [round(float(x), 4) for x in lo],
            "bbox_max_mm": [round(float(x), 4) for x in hi],
            "volume_mm3": round(self.mesh.volume_mm3(), 4) if self.mesh is not None else None,
            "parameters": {k: round(v, 6) for k, v in self.parameters.items()},
            "provenance": {k: v.value for k, v in self.provenance.items()},
            "confidence": round(self.confidence, 4),
            "notes": self.notes,
            "operations": self.operations,
        }


@dataclass
class Assembly:
    """Ordered part tree + a composition description."""

    name: str = "assembly"
    parts: list[Part] = field(default_factory=list)
    units: str = "mm"
    metadata: dict = field(default_factory=dict)

    def add(self, part: Part) -> Part:
        self.parts.append(part)
        return part

    def get(self, name: str) -> Part | None:
        for p in self.parts:
            if p.name == name or p.part_id == name:
                return p
        return None

    def merged_mesh(self) -> MeshData:
        """Concatenate all tessellated parts, offsetting face indices."""
        verts, faces, off = [], [], 0
        for p in self.parts:
            if p.mesh is None or not p.mesh.tri_count:
                continue
            verts.append(p.mesh.vertices)
            faces.append(p.mesh.faces + off)
            off += len(p.mesh.vertices)
        if not verts:
            return MeshData(np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int32), "merged", self.name)
        return MeshData(np.vstack(verts), np.vstack(faces), "merged", self.name)

    def component_index(self) -> list[dict]:
        return [p.to_metadata() for p in self.parts]

    def total_volume_mm3(self) -> float:
        return sum(p.mesh.volume_mm3() for p in self.parts if p.mesh is not None)

    def volume_by_part(self) -> dict[str, float]:
        return {p.name: round(p.mesh.volume_mm3(), 4)
                for p in self.parts if p.mesh is not None}


def rotation_matrix_z(angle_rad: float) -> np.ndarray:
    c, s = math.cos(angle_rad), math.sin(angle_rad)
    m = np.eye(4)
    m[0, 0], m[0, 1], m[1, 0], m[1, 1] = c, -s, s, c
    return m


def rotation_matrix_axis(axis, angle_rad: float) -> np.ndarray:
    axis = np.asarray(axis, dtype=float)
    axis = axis / (np.linalg.norm(axis) or 1.0)
    x, y, z = axis
    c, s = math.cos(angle_rad), math.sin(angle_rad)
    C = 1 - c
    m = np.eye(4)
    m[:3, :3] = np.array([
        [c + x * x * C, x * y * C - z * s, x * z * C + y * s],
        [y * x * C + z * s, c + y * y * C, y * z * C - x * s],
        [z * x * C - y * s, z * y * C + x * s, c + z * z * C],
    ])
    return m


def translation_matrix(offset) -> np.ndarray:
    m = np.eye(4)
    m[:3, 3] = np.asarray(offset, dtype=float)
    return m


def scale_matrix(s) -> np.ndarray:
    s = np.asarray(s, dtype=float)
    if s.ndim == 0:
        s = np.repeat(s, 3)
    m = np.eye(4)
    m[0, 0], m[1, 1], m[2, 2] = s
    return m
