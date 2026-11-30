"""Component & assembly model (spec §06, §07, §18).

Every generated piece is an Assembly of Components. Each component carries:
  * unique id, type, parameters, dimensions, material key
  * parent-child relationships
  * provenance: OBSERVED | MEASURED | USER_SUPPLIED | INFERRED | UNKNOWN
  * confidence (0..1) and free-text assumptions
  * validation status

Meshes are attached lazily by builders; the component record alone is
enough for traceability and export manifests.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field, asdict
from enum import Enum
from typing import Dict, List, Optional, Any

import numpy as np
import trimesh


class Provenance(str, Enum):
    OBSERVED = "OBSERVED"            # directly visible in reference image(s)
    MEASURED = "MEASURED"            # measured from image with scale reference
    USER_SUPPLIED = "USER_SUPPLIED"  # entered by the user
    INFERRED = "INFERRED"            # estimated (hidden geometry, priors)
    UNKNOWN = "UNKNOWN"


class ComponentType(str, Enum):
    SHANK = "shank"
    SHOULDER = "shoulder"
    HEAD = "head"
    PRONG = "prong"
    BEZEL = "bezel"
    GALLERY = "gallery"
    STONE_SEAT = "stone_seat"
    STONE = "stone"
    PAVE_STONE = "pave_stone"
    CHAIN_LINK = "chain_link"
    CLASP = "clasp"
    HINGE = "hinge"
    BAIL = "bail"
    FILIGREE = "filigree"
    ENGRAVING = "engraving"
    MILGRAIN = "milgrain"
    EARRING_POST = "earring_post"
    BACKING = "backing"
    BANGLE = "bangle"
    CUFF = "cuff"
    OTHER = "other"


@dataclass
class Dimensions:
    """Principal dimensions in mm. Only include what is known."""
    length_mm: Optional[float] = None
    width_mm: Optional[float] = None
    height_mm: Optional[float] = None
    diameter_mm: Optional[float] = None
    thickness_mm: Optional[float] = None
    notes: str = ""

    def to_dict(self) -> dict:
        return {k: (round(v, 4) if isinstance(v, float) else v)
                for k, v in asdict(self).items()}


@dataclass
class Component:
    id: str
    type: ComponentType
    name: str
    parameters: Dict[str, Any] = field(default_factory=dict)
    dimensions: Dimensions = field(default_factory=Dimensions)
    material: str = ""
    parent: Optional[str] = None
    children: List[str] = field(default_factory=list)
    source_regions: List[dict] = field(default_factory=list)  # image crops/boxes
    provenance: Dict[str, Provenance] = field(default_factory=dict)
    confidence: float = 1.0
    assumptions: List[str] = field(default_factory=list)
    validation_status: str = "pending"
    mesh: Optional[trimesh.Trimesh] = field(default=None, repr=False)

    def to_dict(self, include_mesh: bool = False) -> dict:
        d = {
            "id": self.id,
            "type": self.type.value,
            "name": self.name,
            "parameters": _jsonify(self.parameters),
            "dimensions": self.dimensions.to_dict(),
            "material": self.material,
            "parent": self.parent,
            "children": list(self.children),
            "source_regions": self.source_regions,
            "provenance": {k: v.value for k, v in self.provenance.items()},
            "confidence": round(float(self.confidence), 3),
            "assumptions": list(self.assumptions),
            "validation_status": self.validation_status,
        }
        if include_mesh and self.mesh is not None:
            d["mesh_stats"] = {
                "vertices": int(len(self.mesh.vertices)),
                "faces": int(len(self.mesh.faces)),
            }
        return d


def new_id(prefix: str = "cmp") -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


@dataclass
class Assembly:
    id: str
    name: str
    category: str                     # ring | earrings | necklace | bracelet | other
    components: Dict[str, Component] = field(default_factory=dict)
    root_id: Optional[str] = None
    created_at: float = field(default_factory=time.time)
    parameters: Dict[str, Any] = field(default_factory=dict)
    material_assignments: Dict[str, str] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def add(self, comp: Component) -> Component:
        self.components[comp.id] = comp
        if comp.parent and comp.parent in self.components:
            self.components[comp.parent].children.append(comp.id)
        if self.root_id is None:
            self.root_id = comp.id
        return comp

    def get(self, cid: str) -> Component:
        return self.components[cid]

    def by_type(self, t: ComponentType) -> List[Component]:
        return [c for c in self.components.values() if c.type == t]

    def combined_mesh(self) -> trimesh.Trimesh:
        """All component meshes merged vertex-wise (no boolean) for preview."""
        from jewelforge.core.mesh import boolean_union
        meshes = [c.mesh for c in self.components.values()
                  if c.mesh is not None and len(c.mesh.faces)]
        if not meshes:
            raise ValueError("assembly has no meshes")
        return boolean_union(meshes)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "category": self.category,
            "root_id": self.root_id,
            "created_at": self.created_at,
            "parameters": _jsonify(self.parameters),
            "material_assignments": self.material_assignments,
            "metadata": _jsonify(self.metadata),
            "components": [c.to_dict(include_mesh=True)
                           for c in self.components.values()],
        }


def _jsonify(obj):
    if isinstance(obj, dict):
        return {str(k): _jsonify(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonify(v) for v in obj]
    if isinstance(obj, (np.floating,)):
        return float(obj)
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.ndarray,)):
        return obj.tolist()
    if isinstance(obj, Enum):
        return obj.value
    return obj
