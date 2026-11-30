"""Component assembly model shared by every jewellery category.

A design is an ordered tree of components. Each component keeps:
  * its own geometry (B-rep where exact, triangulated mesh otherwise),
  * its material binding,
  * a provenance label (OBSERVED / MEASURED / USER_SUPPLIED / INFERRED / UNKNOWN)
    and a confidence in [0,1],
  * free-form assumptions, so a later reader can see what was invented.

Nothing in this module silently merges components: the fused solid is only ever
a derived artefact for export and validation.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

import numpy as np

from ..geometry.mesh import Mesh
from ..materials import gem as gem_lookup, metal as metal_lookup

PROVENANCE = ("OBSERVED", "MEASURED", "USER_SUPPLIED", "INFERRED", "UNKNOWN")


@dataclass
class Component:
    id: str
    kind: str                      # shank | head | gallery | prong | seat | gem | halo ...
    material_id: str
    material_type: str             # "metal" | "gem" | "finish"
    brep: object | None = None     # occt_kernel.Shape
    mesh: Mesh | None = None
    parent: str | None = None
    provenance: str = "INFERRED"
    confidence: float = 0.5
    assumptions: list = field(default_factory=list)
    params: dict = field(default_factory=dict)

    def to_mesh(self, deflection: float = 0.035) -> Mesh:
        if self.mesh is None and self.brep is not None:
            md = self.brep.to_mesh(deflection, 0.3)
            self.mesh = Mesh(md.vertices, md.faces, name=self.id)
        if self.mesh is None:
            raise ValueError(f"component {self.id} has no geometry")
        return self.mesh

    def volume_mm3(self) -> float:
        if self.brep is not None:
            try:
                return abs(self.brep.volume())
            except Exception:
                pass
        return abs(self.to_mesh().volume())

    def summarise(self) -> dict:
        out = {
            "id": self.id, "kind": self.kind,
            "material_id": self.material_id, "material_type": self.material_type,
            "provenance": self.provenance, "confidence": self.confidence,
            "parent": self.parent, "assumptions": self.assumptions,
            "params": self.params,
        }
        try:
            out["volume_mm3"] = round(self.volume_mm3(), 4)
        except Exception as exc:
            out["volume_mm3"] = None
            out["volume_error"] = str(exc)
        if self.brep is not None:
            out["brep"] = {"faces": self.brep.count("face"), "valid": self.brep.is_valid()}
        if self.mesh is not None:
            out["mesh"] = self.mesh.summary()
        return out


@dataclass
class Assembly:
    id: str
    category: str
    components: list[Component]
    params: dict = field(default_factory=dict)
    notes: list = field(default_factory=list)
    fused_metal_brep: object | None = None
    fuse_report: dict = field(default_factory=dict)
    warnings: list = field(default_factory=list)

    # -------------------------------------------------------------- accessors
    def by_kind(self, kind: str) -> list[Component]:
        return [c for c in self.components if c.kind == kind]

    def get(self, cid: str) -> Component:
        for c in self.components:
            if c.id == cid:
                return c
        raise KeyError(cid)

    @property
    def metals(self) -> list[Component]:
        return [c for c in self.components if c.material_type == "metal"]

    @property
    def gems(self) -> list[Component]:
        return [c for c in self.components if c.material_type == "gem"]

    # -------------------------------------------------------------- measure
    def material_volumes(self) -> dict:
        out: dict = {}
        for c in self.components:
            try:
                v = c.volume_mm3()
            except Exception as exc:
                self.warnings.append(f"volume unavailable for {c.id}: {exc}")
                continue
            key = (c.material_type, c.material_id)
            out[key] = out.get(key, 0.0) + v
        return out

    def mass_report(self) -> dict:
        items = []
        total = 0.0
        unknown = []
        for (mtype, mid), vol in self.material_volumes().items():
            if mtype == "gem":
                density = gem_lookup(mid).density_g_cm3
            else:
                density = metal_lookup(mid).density_g_cm3
            if density is None:
                unknown.append({"material_id": mid, "reason": "no verified density"})
                mass = None
            else:
                mass = vol * density / 1000.0
                total += mass
            items.append({
                "material_type": mtype, "material_id": mid,
                "volume_mm3": round(vol, 4),
                "density_g_cm3": density,
                "mass_g": None if mass is None else round(mass, 4),
            })
        return {"items": items, "total_mass_g": round(total, 4),
                "unknown_density": unknown,
                "method": "volume x published density, summed per material",
                "note": "Surface-only finishes (plating) contribute no mass."}

    def bounds(self) -> dict:
        lo = np.array([1e9, 1e9, 1e9])
        hi = -lo
        for c in self.components:
            m = c.to_mesh()
            a, b = m.bounds()
            lo = np.minimum(lo, a)
            hi = np.maximum(hi, b)
        return {"min": [round(float(x), 4) for x in lo], "max": [round(float(x), 4) for x in hi],
                "size_mm": [round(float(x), 4) for x in (hi - lo)]}

    def merged_mesh(self, deflection: float = 0.035) -> Mesh:
        """Merge all components into one mesh, remembering face groups."""
        meshes = {}
        for c in self.components:
            meshes[c.id] = c.to_mesh(deflection)
        names = list(meshes)
        out = meshes[names[0]].merged([meshes[n] for n in names[1:]], name=f"{self.id}_assembly")
        groups, off = {}, 0
        for n in names:
            groups[n] = list(range(off, off + len(meshes[n].faces)))
            off += len(meshes[n].faces)
        out.metadata["face_groups"] = groups
        out.metadata["component_materials"] = {c.id: {"material_id": c.material_id,
                                                      "material_type": c.material_type}
                                               for c in self.components}
        return out

    def metal_mesh(self, deflection: float = 0.035) -> Mesh:
        """The printable metal body.

        If a fused metal mesh or B-rep exists it is returned, because that is what
        is printed and cast. Measuring the un-unioned shells instead reports
        near-zero thickness at every overlap seam (measured: 0.004 mm) - a false
        alarm caused by rays slipping between two overlapping shells. The merged
        component view stays available through ``_subset_mesh``/``merged_mesh``.
        """
        fused = getattr(self, "fused_metal_mesh", None)
        if fused is not None and len(fused.faces):
            return fused
        if getattr(self, "fused_metal_brep", None) is not None:
            try:
                md = self.fused_metal_brep.to_mesh(deflection, 0.3)
                return Mesh(md.vertices, md.faces, name="metal_fused")
            except Exception:
                pass
        return self._subset_mesh(lambda c: c.material_type == "metal", deflection, "metal")

    def gem_mesh(self, deflection: float = 0.035) -> Mesh:
        return self._subset_mesh(lambda c: c.material_type == "gem", deflection, "gems")

    def _subset_mesh(self, pred, deflection: float, name: str) -> Mesh:
        comps = [c for c in self.components if pred(c)]
        if not comps:
            return Mesh(np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int64), name)
        meshes = [c.to_mesh(deflection) for c in comps]
        out = meshes[0].merged(meshes[1:], name=name)
        groups, off = {}, 0
        for c, m in zip(comps, meshes):
            groups[c.id] = list(range(off, off + len(m.faces)))
            off += len(m.faces)
        out.metadata["face_groups"] = groups
        out.metadata["component_materials"] = {c.id: {"material_id": c.material_id,
                                                      "material_type": c.material_type}
                                               for c in comps}
        return out

    # -------------------------------------------------------------- fuse
    def fuse_metal(self) -> dict:
        """Boolean-union all metal B-reps. Returns an honest report either way."""
        from ..occt_kernel import OCP_AVAILABLE
        metal_breps = [c for c in self.metals if c.brep is not None]
        report = {"requested": len(self.metals), "with_brep": len(metal_breps),
                  "attempted": False, "ok": False, "method": None, "error": None}
        if not OCP_AVAILABLE:
            report["error"] = "OCCT unavailable"
            self.fuse_report = report
            return report
        if not metal_breps:
            report["error"] = "no metal B-reps"
            self.fuse_report = report
            return report
        report["attempted"] = True
        try:
            acc = metal_breps[0].brep
            for c in metal_breps[1:]:
                acc = acc.boolean(c.brep, "fuse")
            self.fused_metal_brep = acc
            report.update(ok=True, method="sequential OCCT fuse",
                          result_valid=acc.is_valid(), result_volume_mm3=round(acc.volume(), 4),
                          result_faces=acc.count("face"))
        except Exception as exc:
            report["error"] = str(exc)
            self.warnings.append(
                "Metal fuse failed: components are exported as a compound instead of a "
                "single solid. Each part is still individually valid, but the assembly is "
                "not one printable body - flagged for engineering review.")
        self.fuse_report = report
        return report

    # -------------------------------------------------------------- reporting
    def digest(self) -> str:
        h = hashlib.sha256()
        for c in self.components:
            h.update(c.id.encode())
            h.update(c.material_id.encode())
            try:
                h.update(np.round(c.to_mesh().vertices.sum(axis=0), 6).tobytes())
            except Exception:
                pass
        return h.hexdigest()

    def summary(self) -> dict:
        return {
            "id": self.id, "category": self.category, "params": self.params,
            "components": [c.summarise() for c in self.components],
            "mass": self.mass_report(), "bounds": self.bounds(),
            "fuse": self.fuse_report, "warnings": self.warnings,
            "notes": self.notes, "design_digest": self.digest(),
        }
