"""Independent geometry QC validator and automated Critic inspection-repair loop."""

from .critic import compute_silhouette_iou, run_inspection_repair_loop
from .inspector import inspect_component, measure_wall_thickness_raycast, validate_assembly

__all__ = [
    "compute_silhouette_iou",
    "inspect_component",
    "measure_wall_thickness_raycast",
    "run_inspection_repair_loop",
    "validate_assembly",
]
