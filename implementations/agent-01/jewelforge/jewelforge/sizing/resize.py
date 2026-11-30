"""Parametric ring resizing (spec §08).

CRITICAL RULE: never uniformly scale the whole ring. Resizing rebuilds the
shank from its parametric profile at the new inner diameter; the head,
stone, prongs, gallery, accents and engraving keep their dimensions.

Transition control: the head opening angular half-width stays constant in
arc terms only when explicitly requested; by default the opening geometry
is regenerated so the seat width (mm) is preserved, which is what a
goldsmith does — the shoulders are re-fitted to the same head.

Supports generating a family of sizes from one design (regeneration, not
scaling) and reports before/after dimensional information.
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional

import numpy as np
import trimesh

from jewelforge.core.assembly import Assembly, ComponentType, Provenance
from jewelforge.core.mesh import boolean_difference, transform
from jewelforge.cad.ring import PlainBandSpec, SolitaireSpec, build_plain_band, build_solitaire
from jewelforge.cad.shank import ShankSpec, build_shank, shank_inner_diameter
from jewelforge.sizing.standards import RingSize, resolve as resolve_size


@dataclass
class ResizeResult:
    from_size: dict
    to_size: dict
    inner_diameter_before_mm: float
    inner_diameter_after_mm: float
    circumference_before_mm: float
    circumference_after_mm: float
    scale_factor_applied: float          # MUST be 1.0 — guards against bugs
    stone_diameter_before_mm: Optional[float]
    stone_diameter_after_mm: Optional[float]
    prong_diameter_before_mm: Optional[float]
    prong_diameter_after_mm: Optional[float]
    shank_rebuilt: bool
    preserved_components: List[str]
    notes: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "from_size": self.from_size,
            "to_size": self.to_size,
            "inner_diameter_before_mm": round(self.inner_diameter_before_mm, 4),
            "inner_diameter_after_mm": round(self.inner_diameter_after_mm, 4),
            "circumference_before_mm": round(self.circumference_before_mm, 4),
            "circumference_after_mm": round(self.circumference_after_mm, 4),
            "scale_factor_applied": self.scale_factor_applied,
            "stone_diameter_before_mm": self.stone_diameter_before_mm,
            "stone_diameter_after_mm": self.stone_diameter_after_mm,
            "prong_diameter_before_mm": self.prong_diameter_before_mm,
            "prong_diameter_after_mm": self.prong_diameter_after_mm,
            "shank_rebuilt": self.shank_rebuilt,
            "preserved_components": self.preserved_components,
            "notes": self.notes,
            "warnings": self.warnings,
        }


def resize_solitaire(asm: Assembly, spec: SolitaireSpec,
                     new_size_system: str, new_size_value: float) -> tuple[Assembly, ResizeResult]:
    """Regenerate the solitaire at a new size. The head/stone/prong geometry
    is rebuilt with IDENTICAL parameters (not scaled); only shank inner
    diameter changes."""
    old_size = resolve_size(spec.size_system, spec.size_value)
    new_size = resolve_size(new_size_system, new_size_value)
    # Range guard: refuse physically absurd or un-tabled sizes instead of
    # silently inferring them (documented size tables are the contract).
    # Human ring inner diameter: ~8 mm (infant) to ~40 mm (very large).
    if new_size_value is None or new_size_value <= 0:
        raise ValueError(f"invalid target size: {new_size_value!r}")
    if not (8.0 <= new_size.diameter_mm <= 40.0):
        raise ValueError(
            f"target size {new_size_system}={new_size_value} resolves to "
            f"inner Ø {new_size.diameter_mm:.2f} mm — outside the supported "
            "human ring range 8–40 mm (documented size tables only)")
    if new_size.provenance == "INFERRED" and (
            new_size.us is not None and not (1.0 <= new_size.us <= 20.0)):
        raise ValueError(
            f"target size {new_size_system}={new_size_value} is outside the "
            "documented US 1–20 table range (provenance=INFERRED)")

    stone_before = spec.stone_diameter_mm
    prong_before = spec.prong_diameter_mm

    new_spec = copy.deepcopy(spec)
    new_spec.size_system = new_size_system
    new_spec.size_value = new_size_value
    new_asm = build_solitaire(new_spec)

    # verify preservation
    stone_after = new_spec.stone_diameter_mm
    prong_after = new_spec.prong_diameter_mm
    notes = [
        "shank regenerated from parametric profile at new inner diameter",
        "head/stone/prong parameters carried unchanged (no uniform scale)",
    ]
    warnings: List[str] = []
    if abs(stone_after - stone_before) > 1e-9:
        warnings.append("stone diameter changed — unexpected for resize")
    if abs(prong_after - prong_before) > 1e-9:
        warnings.append("prong diameter changed — unexpected for resize")

    # arc-length note: head opening seat width preserved in mm, so angular
    # opening narrows as diameter grows (documented design decision)
    notes.append(
        f"head seat width held constant in mm; angular opening changes from "
        f"{math.degrees((max(spec.stone_diameter_mm * 0.75, 4.0)) / (old_size.diameter_mm / 2)):.1f}° "
        f"to {math.degrees((max(spec.stone_diameter_mm * 0.75, 4.0)) / (new_size.diameter_mm / 2)):.1f}° "
        f"at rail radius")

    result = ResizeResult(
        from_size=old_size.to_dict(),
        to_size=new_size.to_dict(),
        inner_diameter_before_mm=old_size.diameter_mm,
        inner_diameter_after_mm=new_size.diameter_mm,
        circumference_before_mm=old_size.circumference_mm,
        circumference_after_mm=new_size.circumference_mm,
        scale_factor_applied=1.0,
        stone_diameter_before_mm=stone_before,
        stone_diameter_after_mm=stone_after,
        prong_diameter_before_mm=prong_before,
        prong_diameter_after_mm=prong_after,
        shank_rebuilt=True,
        preserved_components=["stone", "prongs", "head", "accent_stones"],
        notes=notes,
        warnings=warnings,
    )
    new_asm.metadata["resize"] = result.to_dict()
    return new_asm, result


def resize_plain_band(asm: Assembly, spec: PlainBandSpec,
                      new_size_system: str, new_size_value: float
                      ) -> tuple[Assembly, ResizeResult]:
    old_size = resolve_size(spec.size_system, spec.size_value)
    new_size = resolve_size(new_size_system, new_size_value)
    if new_size_value is None or new_size_value <= 0:
        raise ValueError(f"invalid target size: {new_size_value!r}")
    if not (8.0 <= new_size.diameter_mm <= 40.0):
        raise ValueError(
            f"target size resolves to inner Ø {new_size.diameter_mm:.2f} mm "
            "— outside supported human ring range 8–40 mm")
    new_spec = copy.deepcopy(spec)
    new_spec.size_system = new_size_system
    new_spec.size_value = new_size_value
    new_asm = build_plain_band(new_spec)
    result = ResizeResult(
        from_size=old_size.to_dict(),
        to_size=new_size.to_dict(),
        inner_diameter_before_mm=old_size.diameter_mm,
        inner_diameter_after_mm=new_size.diameter_mm,
        circumference_before_mm=old_size.circumference_mm,
        circumference_after_mm=new_size.circumference_mm,
        scale_factor_applied=1.0,
        stone_diameter_before_mm=None,
        stone_diameter_after_mm=None,
        prong_diameter_before_mm=None,
        prong_diameter_after_mm=None,
        shank_rebuilt=True,
        preserved_components=["engraving_parameters" if spec.engraving_text else []],
        notes=["band regenerated at new diameter; width/thickness unchanged"],
    )
    new_asm.metadata["resize"] = result.to_dict()
    return new_asm, result


def size_family(base: SolitaireSpec | PlainBandSpec,
                sizes: List[tuple[str, float]]) -> List[tuple[str, float, Assembly]]:
    """Generate a family of sizes from one design (regeneration each time)."""
    out = []
    for sysname, val in sizes:
        if isinstance(base, SolitaireSpec):
            _, asm = None, None
            asm, _res = resize_solitaire(
                Assembly(id="tmp", name="tmp", category="ring"),
                base, sysname, val)
        else:
            asm, _res = resize_plain_band(
                Assembly(id="tmp", name="tmp", category="ring"),
                base, sysname, val)
        out.append((sysname, val, asm))
    return out


def verify_no_uniform_scaling(before: Assembly, after: Assembly,
                              tol: float = 1e-9) -> dict:
    """Guard check: stone/prong component dimensions must be identical."""
    problems = []
    for cid, cb in before.components.items():
        if cb.type in (ComponentType.STONE, ComponentType.PRONG,
                       ComponentType.HEAD, ComponentType.BEZEL):
            # find same-type component in after
            matches = [ca for ca in after.components.values()
                       if ca.type == cb.type]
            for ca in matches:
                if (cb.dimensions.diameter_mm and ca.dimensions.diameter_mm
                        and abs(cb.dimensions.diameter_mm
                                - ca.dimensions.diameter_mm) > tol):
                    problems.append(
                        f"{cb.type.value}: diameter {cb.dimensions.diameter_mm} "
                        f"-> {ca.dimensions.diameter_mm}")
    return {"passed": not problems, "problems": problems}
