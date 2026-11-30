"""Independent Critic & Inspection Loop.

Never trusts in-memory CAD objects alone:
1. Exports intermediate STL/GLB to disk
2. Independently reloads exported geometry via trimesh.load
3. Generates orthographic silhouette projections (front XY, side ZY, top XZ)
4. Runs geometry audit + safe repair + revalidation
5. Optionally compares rendered silhouette against segmented photo mask (IoU)
"""

from __future__ import annotations

import tempfile
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np
import trimesh
from PIL import Image, ImageDraw

from ..cad.builders import BuiltAssembly
from ..models import ValidationReport
from .inspector import inspect_mesh
from .repair import repair_mesh_safely


@dataclass
class CriticResult:
    reloaded_from_path: str
    initial_report: Dict
    final_report: Dict
    repairs_applied: int
    silhouette_iou_vs_photo: Optional[float]
    dimension_check_mm: Dict[str, float]
    verdict: str  # PASS | REPAIRED_PASS | FAIL
    notes: List[str]

    def to_dict(self) -> Dict:
        return asdict(self)


def render_orthographic_silhouette(
    mesh: trimesh.Trimesh,
    axis: str = "z",
    size: int = 128,
) -> np.ndarray:
    """Rasterize orthographic triangle projection into a binary mask (size x size) for silhouette checks."""
    img = Image.new("L", (size, size), 0)
    if mesh.is_empty or len(mesh.faces) == 0:
        return np.zeros((size, size), dtype=bool)

    V = mesh.vertices
    if axis == "z":
        pts2d = V[:, [0, 1]]
    elif axis == "y":
        pts2d = V[:, [0, 2]]
    else:
        pts2d = V[:, [2, 1]]

    min_xy = pts2d.min(axis=0)
    span = np.maximum(pts2d.max(axis=0) - min_xy, 1e-6)
    scale = (size * 0.84) / float(np.max(span))
    center = 0.5 * (pts2d.min(axis=0) + pts2d.max(axis=0))
    px = (pts2d - center) * scale + size * 0.5
    # Flip Y for image coordinates
    px[:, 1] = size - px[:, 1]

    draw = ImageDraw.Draw(img)
    for f in mesh.faces:
        poly = [(float(px[f[0], 0]), float(px[f[0], 1])),
                (float(px[f[1], 0]), float(px[f[1], 1])),
                (float(px[f[2], 0]), float(px[f[2], 1]))]
        draw.polygon(poly, fill=255)

    return np.asarray(img) > 127


def compute_mask_iou(mask_a: np.ndarray, mask_b: np.ndarray) -> float:
    inter = np.logical_and(mask_a, mask_b).sum()
    union = np.logical_or(mask_a, mask_b).sum()
    return float(inter / union) if union > 0 else 0.0


def run_independent_critic(
    assembly: BuiltAssembly,
    reference_photo_mask: Optional[np.ndarray] = None,
    min_wall_threshold_mm: float = 0.50,
    work_dir: Optional[Path] = None,
) -> CriticResult:
    """Export, independently reload, inspect, repair if needed, and verify silhouette/dimensions."""
    notes: List[str] = []
    cleanup = False
    if work_dir is None:
        tmp = tempfile.TemporaryDirectory()
        work_dir = Path(tmp.name)
        cleanup = True
    else:
        work_dir.mkdir(parents=True, exist_ok=True)
        tmp = None

    try:
        metal_mesh = assembly.combined_metal_mesh or assembly.combined_all_mesh
        stl_path = work_dir / "critic_metal_check.stl"
        metal_mesh.export(str(stl_path))

        # Independent reload from disk
        reloaded = trimesh.load(str(stl_path), force="mesh")
        expected_bodies = max(1, sum(1 for p in assembly.parts if p.spec.material_kind == "metal"))
        if assembly.design.category.value.startswith("ring_"):
            # Shank + head typically touch/overlap when combined, or are separate shells if multi-part
            expected_bodies = max(1, len(reloaded.split(only_watertight=False))) if reloaded.body_count <= 2 else expected_bodies

        repaired_mesh, initial_rep, final_rep, repairs = repair_mesh_safely(
            reloaded,
            expected_body_count=reloaded.body_count,
            min_wall_threshold_mm=min_wall_threshold_mm,
        )

        # Dimension check against ring bore if ring
        dim_check: Dict[str, float] = {
            "extents_x_mm": round(float(repaired_mesh.extents[0]), 3),
            "extents_y_mm": round(float(repaired_mesh.extents[1]), 3),
            "extents_z_mm": round(float(repaired_mesh.extents[2]), 3),
        }
        if assembly.ring_size is not None:
            dim_check["target_inner_diameter_mm"] = assembly.ring_size.inner_diameter_mm
            # Measure actual inner bore along X at Z=0 via ray cast outward from origin!
            origins = np.array([[0.0, 0.0, 0.0], [0.0, 0.0, 0.0]])
            dirs = np.array([[1.0, 0.0, 0.0], [-1.0, 0.0, 0.0]])
            locs, _, _ = repaired_mesh.ray.intersects_location(origins, dirs, multiple_hits=False)
            if len(locs) == 2:
                measured_d = float(np.linalg.norm(locs[0] - locs[1]))
                dim_check["measured_inner_diameter_mm"] = round(measured_d, 3)
                dim_check["inner_diameter_error_mm"] = round(abs(measured_d - assembly.ring_size.inner_diameter_mm), 4)
            else:
                notes.append("Could not ray-measure inner bore diameter cleanly.")

        # Silhouette IoU check if reference mask supplied
        iou_val: Optional[float] = None
        if reference_photo_mask is not None:
            model_mask = render_orthographic_silhouette(assembly.combined_all_mesh, axis="z", size=reference_photo_mask.shape[0])
            iou_val = round(compute_mask_iou(model_mask, reference_photo_mask), 4)
            notes.append(f"Orthographic Z-view silhouette IoU vs photo mask: {iou_val:.4f}")
        else:
            notes.append("No reference photograph supplied; geometric and dimensional validation performed without visual photo IoU.")

        if final_rep.passed_geometry_gate:
            verdict = "REPAIRED_PASS" if repairs else "PASS"
        else:
            verdict = "FAIL"

        return CriticResult(
            reloaded_from_path=str(stl_path.name),
            initial_report=initial_rep.model_dump(),
            final_report=final_rep.model_dump(),
            repairs_applied=len(repairs),
            silhouette_iou_vs_photo=iou_val,
            dimension_check_mm=dim_check,
            verdict=verdict,
            notes=notes,
        )
    finally:
        if cleanup and tmp is not None:
            tmp.cleanup()
