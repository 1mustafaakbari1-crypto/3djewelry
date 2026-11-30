"""Parametric ring resizing.

The specification is explicit: **do not uniformly scale the whole ring.** Uniform scaling
would change the gemstone, prong count, prong positions and decorative detail, all of which
must survive a resize.

How this module resizes
-----------------------
The shank is a revolved band, so changing the finger size means changing the radius of the
revolved centreline while keeping the *section* (and therefore the wall thickness in
absolute millimetres) unchanged:

    new_inner_radius = new_inner_diameter / 2
    section is swept at that radius -> thickness stays the same number of mm

The head is rebuilt at the new radius but with its stone, seat, prongs and gallery
dimensions unchanged, and the head is re-mounted on the new band. Details that live on the
band (pavé, engraving) keep their angular positions.

The resize is a *rebuild*, not a transform, so the resulting geometry is a genuine CAD
solid and every part is re-measured afterwards.

What the engine guarantees, and what it reports
-----------------------------------------------
* Flat/tapered/knife/cathedral sections: radial thickness is exactly preserved.
* Comfort-fit/rounded sections: the profile is re-swept, so the measured *minimum* wall
  thickness is re-measured and reported (a convex section re-swept on a different radius
  changes its tangential resolution, and this is reported rather than hidden).
* Relative stone size is preserved (the stone is never scaled).
* The change in prong-to-band geometry is measured (contact volume) after the resize.
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import trimesh

from ..sizing import RingSize, resolve
from . import rings as ring_mod
from .meshkit import signed_volume


@dataclass
class ResizeReport:
    original: RingSize
    target: RingSize
    profile_id: str
    preserve_everything_else: bool = True
    wall_thickness_before_mm: float | None = None
    wall_thickness_after_mm: float | None = None
    stone_diameter_before_mm: float | None = None
    stone_diameter_after_mm: float | None = None
    checks: dict = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "original": self.original.as_dict(),
            "target": self.target.as_dict(),
            "delta_inner_diameter_mm": round(
                self.target.inner_diameter_mm - self.original.inner_diameter_mm, 4),
            "delta_circumference_mm": round(
                self.target.inner_circumference_mm - self.original.inner_circumference_mm, 4),
            "profile": self.profile_id,
            "method": "parametric re-sweep of the shank section at the new radius; "
                      "head, stone, seat and detail re-built, never scaled",
            "uniform_scale_used": False,
            "wall_thickness_before_mm": self.wall_thickness_before_mm,
            "wall_thickness_after_mm": self.wall_thickness_after_mm,
            "stone_diameter_before_mm": self.stone_diameter_before_mm,
            "stone_diameter_after_mm": self.stone_diameter_after_mm,
            "checks": self.checks,
            "notes": self.notes,
        }


def measure_wall_thickness(mesh: trimesh.Trimesh, inner_radius: float) -> float | None:
    """Radial wall thickness measured on the real mesh in the z=0 plane.

    Casts along the +X axis at z=0 and measures the distance between the inner and outer
    surface crossings inside the band's width. Returns the minimum over the sampled rays
    that hit the band (the y positions avoid the head so the head is not measured as wall).
    """
    hit_points: list[float] = []
    for y in (0.0, 0.35, -0.35):
        origin = np.array([0.0, y, 0.0])
        direction = np.array([1.0, 0.0, 0.0])
        hits = mesh.ray.intersects_location(ray_origins=[origin], ray_directions=[direction])[0]
        if hits is None or len(hits) < 2:
            continue
        xs = sorted(float(h[0]) for h in hits)
        inner_hit = min(xs, key=lambda x: abs(x - inner_radius))
        outer_hit = max(xs)
        if outer_hit > inner_hit:
            hit_points.append(outer_hit - inner_hit)
    if not hit_points:
        return None
    return float(min(hit_points))


def resize_ring(design: ring_mod.RingDesign, system: str, value: str | float,
                build_before: dict | None = None) -> dict[str, Any]:
    """Rebuild ``design`` at a new size and return the new build plus a resize report."""
    original_size = design.resolved_size()
    target = resolve(system, value)

    before = build_before or ring_mod.build_ring(design)
    new_design = design.with_size("diameter", target.inner_diameter_mm)
    after = ring_mod.build_ring(new_design)

    report = ResizeReport(
        original=original_size,
        target=target,
        profile_id=design.profile,
    )

    before_inner_r = before["inner_r"]
    after_inner_r = after["inner_r"]
    wb = measure_wall_thickness(before["metal"], before_inner_r)
    wa = measure_wall_thickness(after["metal"], after_inner_r)
    report.wall_thickness_before_mm = None if wb is None else round(wb, 4)
    report.wall_thickness_after_mm = None if wa is None else round(wa, 4)

    stone_before = [p for p in before["parts"] if p.name == "Centre stone"]
    stone_after = [p for p in after["parts"] if p.name == "Centre stone"]
    if stone_before and stone_after:
        bb = stone_before[0].mesh.bounds
        ab = stone_after[0].mesh.bounds
        report.stone_diameter_before_mm = round(float(bb[1][0] - bb[0][0]), 4)
        report.stone_diameter_after_mm = round(float(ab[1][0] - ab[0][0]), 4)

    # ---- checks -----------------------------------------------------------
    checks: dict[str, Any] = {}
    checks["stone_unchanged"] = (
        None if report.stone_diameter_before_mm is None
        else abs(report.stone_diameter_after_mm - report.stone_diameter_before_mm) < 1e-6
    )
    prong_before = [p for p in before["parts"] if p.role == "prong"]
    prong_after = [p for p in after["parts"] if p.role == "prong"]
    checks["prong_count_preserved"] = len(prong_before) == len(prong_after)
    if report.wall_thickness_after_mm is not None:
        checks["wall_thickness_preserved_within_0_05mm"] = abs(
            report.wall_thickness_after_mm - (report.wall_thickness_before_mm or 0)) < 0.05
    contacts = [c["contact_mm3"] for c in after["build"].get("prong_stone_contact", [])]
    checks["prong_contact_after_resize"] = (None if not contacts else min(contacts))
    checks["stone_seat_clear"] = all(v > 0 for v in contacts) if contacts else None
    checks["geometry_watertight_after"] = bool(after["metal"].is_watertight)
    checks["geometry_components_after"] = len(after["metal"].split(only_watertight=False))
    checks["inner_diameter_target_mm"] = round(target.inner_diameter_mm, 4)
    checks["inner_diameter_measured_mm"] = _measure_inner_diameter(after, target)
    if checks["inner_diameter_measured_mm"] is not None:
        checks["inner_diameter_error_mm"] = round(
            checks["inner_diameter_measured_mm"] - target.inner_diameter_mm, 4)
    report.checks = checks

    if design.profile in ("comfort_fit", "rounded"):
        report.notes.append(
            "Convex profile: the section is re-swept on the new radius. Radial thickness is "
            "preserved by construction but the tangential chord changes; the measured wall "
            "thickness above is taken from the rebuilt mesh, not assumed."
        )
    if abs(target.inner_diameter_mm - original_size.inner_diameter_mm) > 2.0:
        report.notes.append(
            "Size change is larger than 2 mm of inner diameter. Real bench practice would "
            "normally cut and re-shank rather than re-sweep; the rebuilt geometry is valid, "
            "but the design's proportions (head-to-band ratio) change visibly. REQUIRES "
            "ENGINEERING REVIEW before production."
        )
    report.notes.append(
        "This engine rebuilds one design at a new size. It does not claim that every ring "
        "style can be resized this way: engraved patterns, channel settings and hinge "
        "components need their own regeneration rules and are not implemented (INCOMPLETE)."
    )

    return {"build": after, "report": report.as_dict(), "design": new_design}


def _measure_inner_diameter(build: dict, target: RingSize) -> float | None:
    """Measure the inner diameter of the rebuilt band by casting rays at z=0.

    Uses the minimum distance from the axis to the inner wall, which is what a ring
    mandrel measures.
    """
    mesh = build["metal"]
    r0 = target.inner_diameter_mm / 2.0
    best = None
    # Cast outward FROM THE AXIS: the first surface crossed is the inner wall. Casting
    # inward from outside (the first version) picked up the far side of the ring and
    # over-reported the diameter by exactly one wall thickness.
    for ang in np.linspace(0, 2 * math.pi, 16, endpoint=False):
        origin = np.array([0.0, 0.0, 0.0])
        direction = np.array([math.cos(ang), math.sin(ang), 0.0])
        hits = mesh.ray.intersects_location(ray_origins=[origin], ray_directions=[direction])[0]
        if hits is None or len(hits) == 0:
            continue
        r = float(min(np.linalg.norm(h[:2]) for h in hits))
        best = r if best is None else min(best, r)
    return None if best is None else round(2 * best, 4)


def size_family(design: ring_mod.RingDesign, systems_sizes: list[tuple[str, str | float]]) -> dict:
    """Build one design at several sizes and report per-size measurements."""
    out = []
    for system, value in systems_sizes:
        res = resize_ring(design, system, value)
        b = res["build"]
        out.append({
            "size": res["report"]["target"],
            "metal_volume_mm3": b["build"]["csg"]["metal_volume_mm3"],
            "components": res["report"]["checks"]["geometry_components_after"],
            "watertight": res["report"]["checks"]["geometry_watertight_after"],
            "inner_diameter_measured_mm": res["report"]["checks"]["inner_diameter_measured_mm"],
            "wall_mm": res["report"]["wall_thickness_after_mm"],
            "stone_diameter_mm": res["report"]["stone_diameter_after_mm"],
        })
    return {"family": out, "count": len(out)}
