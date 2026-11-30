"""Non-Uniform Parametric Ring Resizing Engine.

Explicitly avoids uniform global scaling. Preserves gemstone dimensions,
prong count, prong diameter, stone seat proportions, and gallery height while
regenerating the ring shank and shoulder transition to match target ISO 8653 size.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import TYPE_CHECKING, Dict, List

from ..models import JewelryDesignSpec
from .ring_sizing import RingSizeMetrics, resolve_ring_size

if TYPE_CHECKING:
    from ..cad.builders import BuiltAssembly


@dataclass
class ResizeComparison:
    original_size: RingSizeMetrics
    target_size: RingSizeMetrics
    inner_diameter_delta_mm: float
    inner_circumference_delta_mm: float
    metal_volume_before_mm3: float
    metal_volume_after_mm3: float
    metal_volume_delta_pct: float
    stone_diameter_preserved_mm: float
    prong_diameter_preserved_mm: float
    prong_count_preserved: int
    gallery_height_preserved_mm: float
    shank_thickness_preserved_mm: float
    non_uniform_mode: bool = True

    def to_dict(self) -> Dict:
        d = asdict(self)
        d["original_size"] = self.original_size.to_dict()
        d["target_size"] = self.target_size.to_dict()
        return d


def resize_ring_design(
    design: JewelryDesignSpec,
    target_system: str,
    target_value: str,
) -> tuple[JewelryDesignSpec, "BuiltAssembly", ResizeComparison]:
    from ..cad.builders import build_jewelry_assembly

    if not design.category.value.startswith("ring_"):
        raise ValueError(f"Ring resizing only applies to ring categories, got '{design.category.value}'")

    orig_size = resolve_ring_size(design.ring_size_system, design.ring_size_value)
    tgt_size = resolve_ring_size(target_system, target_value)

    orig_asm = build_jewelry_assembly(design)
    orig_metal_vol = sum(p.spec.volume_mm3 for p in orig_asm.parts if p.spec.material_kind == "metal")

    new_design = design.model_copy(deep=True)
    new_design.ring_size_system = tgt_size.input_system
    new_design.ring_size_value = tgt_size.input_value
    # Preserve stone_diameter_mm, prong_diameter_mm, prong_count, gallery_height_mm, band_thickness_mm, band_width_mm

    new_asm = build_jewelry_assembly(new_design)
    new_metal_vol = sum(p.spec.volume_mm3 for p in new_asm.parts if p.spec.material_kind == "metal")

    vol_delta_pct = ((new_metal_vol - orig_metal_vol) / max(orig_metal_vol, 1e-6)) * 100.0
    comp = ResizeComparison(
        original_size=orig_size,
        target_size=tgt_size,
        inner_diameter_delta_mm=round(tgt_size.inner_diameter_mm - orig_size.inner_diameter_mm, 3),
        inner_circumference_delta_mm=round(tgt_size.inner_circumference_mm - orig_size.inner_circumference_mm, 3),
        metal_volume_before_mm3=round(orig_metal_vol, 3),
        metal_volume_after_mm3=round(new_metal_vol, 3),
        metal_volume_delta_pct=round(vol_delta_pct, 2),
        stone_diameter_preserved_mm=new_design.stone_diameter_mm,
        prong_diameter_preserved_mm=new_design.prong_diameter_mm,
        prong_count_preserved=new_design.prong_count,
        gallery_height_preserved_mm=new_design.gallery_height_mm,
        shank_thickness_preserved_mm=new_design.band_thickness_mm,
    )
    return new_design, new_asm, comp


def generate_ring_size_family(
    design: JewelryDesignSpec,
    target_system: str,
    target_values: List[str],
) -> List[Dict]:
    results = []
    for val in target_values:
        new_d, new_asm, comp = resize_ring_design(design, target_system, val)
        results.append({
            "size_label": f"{target_system} {val}",
            "comparison": comp.to_dict(),
            "extents_mm": new_asm.combined_all_mesh.extents.round(3).tolist(),
            "all_watertight": all(p.mesh.is_watertight for p in new_asm.parts),
        })
    return results
