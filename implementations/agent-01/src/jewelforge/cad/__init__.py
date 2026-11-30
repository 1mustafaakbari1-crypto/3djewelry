"""Parametric jewelry CAD engine (Manifold3D kernel + independent Trimesh QC bridge)."""

from .generators import (
    Assembly,
    ComponentGeometry,
    create_default_spec,
    generate_jewelry_assembly,
)
from .repair import repair_assembly, repair_mesh

__all__ = [
    "Assembly",
    "ComponentGeometry",
    "create_default_spec",
    "generate_jewelry_assembly",
    "repair_assembly",
    "repair_mesh",
]
