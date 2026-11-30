"""Material database loader + mass/optics helpers.

The JSON database is data, not code: it can be replaced by a supplier-specific
dataset without touching the engine. Every record keeps `source` and
`confidence`, and the API surfaces both, because an 18K yellow *appearance* is
not proof of a specific alloy composition.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

DATA_FILE = Path(__file__).resolve().parents[2] / "data" / "materials.json"


@dataclass(frozen=True)
class Metal:
    """A metal/alloy record. Field names avoid unit suffixes that are not valid
    identifiers (see `extra` for anything additional in the database)."""

    id: str
    name: str
    family: str
    karat: int | None
    composition: dict
    density_g_cm3: float
    density_range: tuple | None
    color: tuple
    metalness: float
    roughness_polished: float
    roughness_brushed: float
    youngs_modulus_gpa: float
    poisson_ratio: float
    yield_strength_mpa: float | None
    tensile_strength_mpa: float | None
    thermal_expansion_per_K: float | None
    melting_range_c: tuple | None
    source: str
    confidence: str
    extra: dict

    def mass_g(self, volume_mm3: float) -> float:
        """mass = density[g/cm^3] * volume[mm^3] / 1000."""
        return float(self.density_g_cm3) * float(volume_mm3) / 1000.0

    def to_public(self) -> dict:
        return {
            "id": self.id, "name": self.name, "family": self.family, "karat": self.karat,
            "composition": self.composition,
            "density_g_cm3": self.density_g_cm3,
            "density_range_g_cm3": list(self.density_range) if self.density_range else None,
            "color_linear_rgb": list(self.color),
            "metalness": self.metalness,
            "roughness_polished": self.roughness_polished,
            "roughness_brushed": self.roughness_brushed,
            "youngs_modulus_gpa": self.youngs_modulus_gpa,
            "poisson_ratio": self.poisson_ratio,
            "yield_strength_mpa": self.yield_strength_mpa,
            "tensile_strength_mpa": self.tensile_strength_mpa,
            "thermal_expansion_per_K": self.thermal_expansion_per_K,
            "melting_range_c": list(self.melting_range_c) if self.melting_range_c else None,
            "source": self.source, "confidence": self.confidence, "notes": self.extra,
        }


@dataclass(frozen=True)
class Gemstone:
    id: str
    name: str
    density_g_cm3: float
    refractive_index: float
    refractive_index_range: tuple | None
    dispersion: float
    hardness_mohs: float
    absorption_color: tuple
    roughness: float
    transmission: float
    sources: list
    confidence: str

    def mass_ct(self, volume_mm3: float) -> float:
        """Carat mass for a gemstone: 1 ct = 0.2 g."""
        grams = float(self.density_g_cm3) * float(volume_mm3) / 1000.0
        return grams / 0.2

    def to_public(self) -> dict:
        return {
            "id": self.id, "name": self.name,
            "density_g_cm3": self.density_g_cm3,
            "refractive_index": self.refractive_index,
            "refractive_index_range": list(self.refractive_index_range)
            if self.refractive_index_range else None,
            "dispersion": self.dispersion,
            "hardness_mohs": self.hardness_mohs,
            "absorption_color": list(self.absorption_color),
            "roughness": self.roughness, "transmission": self.transmission,
            "sources": self.sources, "confidence": self.confidence,
        }


class MaterialLibrary:
    def __init__(self, path: Path | str = DATA_FILE):
        raw = json.loads(Path(path).read_text())
        self.schema_version = raw.get("schema_version", "unknown")
        self.revision = raw.get("revision", "unknown")
        self.metals: dict[str, Metal] = {}
        for m in raw["metals"]:
            known = {"id", "name", "family", "karat", "composition", "density_g_cm3",
                     "density_range_g_cm3", "color", "metalness", "roughness_polished",
                     "roughness_brushed", "youngs_modulus_gpa", "poisson_ratio",
                     "yield_strength_mpa", "tensile_strength_mpa",
                     "thermal_expansion_1e-6_per_K", "melting_range_c", "source", "confidence"}
            extra = {k: v for k, v in m.items() if k not in known}
            self.metals[m["id"]] = Metal(
                id=m["id"], name=m["name"], family=m["family"], karat=m.get("karat"),
                composition=m.get("composition", {}),
                density_g_cm3=float(m["density_g_cm3"]),
                density_range=tuple(m["density_range_g_cm3"]) if m.get("density_range_g_cm3") else None,
                color=tuple(m["color"]), metalness=float(m.get("metalness", 1.0)),
                roughness_polished=float(m.get("roughness_polished", 0.08)),
                roughness_brushed=float(m.get("roughness_brushed", 0.35)),
                youngs_modulus_gpa=float(m.get("youngs_modulus_gpa", 80.0)),
                poisson_ratio=float(m.get("poisson_ratio", 0.33)),
                yield_strength_mpa=m.get("yield_strength_mpa"),
                tensile_strength_mpa=m.get("tensile_strength_mpa"),
                thermal_expansion_per_K=m.get("thermal_expansion_1e-6_per_K"),
                melting_range_c=tuple(m["melting_range_c"]) if m.get("melting_range_c") else None,
                source=m.get("source", ""), confidence=m.get("confidence", "unknown"),
                extra=extra,
            )
        self.gemstones: dict[str, Gemstone] = {}
        for g in raw["gemstones"]:
            self.gemstones[g["id"]] = Gemstone(
                id=g["id"], name=g["name"], density_g_cm3=float(g["density_g_cm3"]),
                refractive_index=float(g["refractive_index"]),
                refractive_index_range=tuple(g["refractive_index_range"])
                if g.get("refractive_index_range") else None,
                dispersion=float(g.get("dispersion", 0.0)),
                hardness_mohs=float(g.get("hardness_mohs", 7.0)),
                absorption_color=tuple(g.get("absorption_color", (1, 1, 1))),
                roughness=float(g.get("roughness", 0.0)),
                transmission=float(g.get("transmission", 0.9)),
                sources=list(g.get("sources", [])),
                confidence=g.get("confidence", "unknown"),
            )
        self.cut_standards = raw.get("stone_cut_standards", {})

    # -- lookups -----------------------------------------------------------
    def metal(self, material_id: str) -> Metal:
        if material_id in self.metals:
            return self.metals[material_id]
        raise KeyError(f"unknown metal material: {material_id!r}")

    def gem(self, gem_id: str) -> Gemstone:
        if gem_id in self.gemstones:
            return self.gemstones[gem_id]
        raise KeyError(f"unknown gemstone: {gem_id!r}")

    def find_any(self, ident: str):
        return self.metals.get(ident) or self.gemstones.get(ident)

    def catalogue(self) -> dict:
        return {
            "schema_version": self.schema_version,
            "revision": self.revision,
            "metals": [m.to_public() for m in self.metals.values()],
            "gemstones": [g.to_public() for g in self.gemstones.values()],
            "cut_standards": self.cut_standards,
            "disclaimer": (
                "Density and mechanical values are published ranges for the named "
                "alloy family. Real supplier alloys vary. Appearance (colour) is a "
                "rendering parameter and is independent of chemical composition. "
                "Verify with the actual supplier certificate before production."
            ),
        }


@lru_cache(maxsize=1)
def library() -> MaterialLibrary:
    return MaterialLibrary()
