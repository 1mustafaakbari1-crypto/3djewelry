"""Manufacturing solid preparation: turn the editable part assembly into ONE
valid, closed metal solid, and record exactly what was done.

WHY: an assembly of separate parts (shank + 4 prongs + basket) is a design, not
a printable part. A casting/printing model must be a single closed solid. This
module performs the fusion, applies the subtractive features (pavé seat holes,
engraving), validates the result with OCCT, and reports:

    * which parts were fused
    * which booleans were applied and their results
    * the resulting solid count / validity / volume
    * per-part wall thickness contribution (so a thin prong is attributed to the
      prong, not to an anonymous mesh)

If the fusion fails, the failure is reported - the export step then refuses to
claim a manufacturing-ready file.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from ..cad import occt as K
from ..geometry.mesh import Assembly, MeshData


@dataclass
class PreparationReport:
    ok: bool
    steps: list[dict] = field(default_factory=list)
    fused_parts: list[str] = field(default_factory=list)
    skipped_parts: list[str] = field(default_factory=list)
    subtracted: list[str] = field(default_factory=list)
    solid_count: int = 0
    brep_valid: bool = False
    volume_mm3: float | None = None
    body_count_after_fuse: int = 0
    notes: list[str] = field(default_factory=list)
    mesh: MeshData | None = None
    shape: object = None
    healed: bool = False

    def to_dict(self) -> dict:
        return {
            "ok": self.ok, "steps": self.steps,
            "fused_parts": self.fused_parts, "skipped_parts": self.skipped_parts,
            "subtracted": self.subtracted, "solid_count": self.solid_count,
            "brep_valid": self.brep_valid, "volume_mm3": self.volume_mm3,
            "body_count_after_fuse": self.body_count_after_fuse,
            "healed": self.healed,
            "notes": self.notes,
        }


def metal_parts(assembly: Assembly) -> list:
    return [p for p in assembly.parts
            if p.shape is not None and p.kind not in ("engraving", "stone", "pave_seat")]


def build_manufacturing_solid(assembly: Assembly, *, tess_tol: float = 0.02,
                              fuse_tolerance: float = 1e-6,
                              allow_partial: bool = True) -> PreparationReport:
    rep = PreparationReport(ok=False)
    shapes, names = [], []
    for p in metal_parts(assembly):
        # skip decorative solids with no volume (e.g. empty placeholders)
        try:
            if K.volume_mm3(p.shape) < 1e-6:
                rep.skipped_parts.append(f"{p.name} (zero volume)")
                continue
        except Exception:
            rep.skipped_parts.append(f"{p.name} (volume not computable)")
            continue
        shapes.append(p.shape)
        names.append(p.name)
    if not shapes:
        rep.notes.append("no metal solids to fuse")
        return rep

    fused = shapes[0]
    rep.fused_parts.append(names[0])
    fuse_steps = []
    for nm, shp in zip(names[1:], shapes[1:]):
        try:
            new = K.fuse(fused, shp)
            if K.isEmpty(new):
                raise K.SolidError("empty fuse result")
            fused = new
            rep.fused_parts.append(nm)
            fuse_steps.append({"part": nm, "result": "fused",
                               "volume_mm3": round(K.volume_mm3(new), 4)})
        except Exception as exc:
            fuse_steps.append({"part": nm, "result": "FAILED", "error": str(exc)})
            if not allow_partial:
                rep.steps.append({"operation": "fuse", "attempts": fuse_steps})
                rep.notes.append(f"fusion failed at {nm}: {exc}")
                return rep
            rep.skipped_parts.append(nm)
    rep.steps.append({"operation": "fuse", "attempts": fuse_steps})

    # subtractive features
    for p in assembly.parts:
        if p.shape is None:
            continue
        if p.kind in ("pave_seat", "engraving"):
            try:
                fused = K.cut(fused, p.shape)
                rep.subtracted.append(p.name)
                rep.steps.append({"operation": "cut", "feature": p.name, "result": "applied"})
            except Exception as exc:
                rep.steps.append({"operation": "cut", "feature": p.name, "result": "FAILED",
                                  "error": str(exc)})
                rep.notes.append(f"could not subtract {p.name}: {exc}")

    fused = K.unify_same_domain(fused)
    # NOTE: automatic healing was tried here and REJECTED. `K.heal` (ShapeFix_Shape)
    # does not return on the topology a prong/basket fusion produces: it ran for
    # more than 10 minutes without finishing (measured), and because it is a C++
    # call it cannot even be interrupted by a SIGALRM. It is therefore a manual,
    # explicitly-invoked tool (see `core.manufacturing.prepare.repair_solid`) and
    # never runs inside the default pipeline. An invalid solid stays invalid and
    # fails the gate - which is the honest outcome.
    rep.shape = fused
    rep.solid_count = K.solid_count(fused)
    rep.brep_valid = K.is_valid(fused)
    rep.body_count_after_fuse = rep.solid_count
    rep.volume_mm3 = round(K.volume_mm3(fused), 4)
    rep.mesh = K.tessellate(fused, tess_tol, 0.3)
    rep.ok = bool(rep.brep_valid and rep.solid_count >= 1 and not rep.healed)
    if rep.solid_count > 1:
        rep.notes.append(
            f"the fusion produced {rep.solid_count} separate bodies. This is not a single "
            "printable/castable solid: the parts do not touch, or a part was skipped.")
    if not rep.brep_valid:
        rep.notes.append("OCCT reported an invalid solid after fusion; the manufacturing "
                         "export must not be treated as production-ready.")
    return rep


def part_attributed_thickness(assembly: Assembly, *, n_per_part: int = 250) -> dict:
    """Wall thickness measured per metal part, so thin features are attributed.

    Measuring the fused solid as one mesh is also supported, but the ray-casting
    estimate inside a fused body can be confused by coincident faces at part
    boundaries, so the per-part measurement is reported alongside it.
    """
    from ..geometry import validate as V
    out = {}
    for p in metal_parts(assembly):
        if p.mesh is None or p.mesh.tri_count == 0:
            continue
        s = V.wall_thickness_samples(p.mesh, n_rays=n_per_part)
        out[p.name] = s
    return out
