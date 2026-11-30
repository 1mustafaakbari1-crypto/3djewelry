"""Material database loader and mass/optics helpers.

Data lives in library.json next to this module, is versioned, and carries a
source + confidence field per record. Nothing here invents properties: unknown
values are `None` and every consumer must handle them explicitly.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

_DATA_PATH = Path(__file__).with_name("library.json")


@dataclass(frozen=True)
class Metal:
    id: str
    name: str
    density_g_cm3: float | None
    colour_linear_rgb: tuple
    roughness: float
    record: dict

    @property
    def density_g_mm3(self) -> float | None:
        return None if self.density_g_cm3 is None else self.density_g_cm3 / 1000.0


@dataclass(frozen=True)
class Gem:
    id: str
    name: str
    density_g_cm3: float
    refractive_index: float
    dispersion: float | None
    colour_linear_rgb: tuple
    record: dict

    @property
    def density_g_mm3(self) -> float:
        return self.density_g_cm3 / 1000.0

    @property
    def critical_angle_deg(self) -> float:
        import math
        return math.degrees(math.asin(1.0 / self.refractive_index))


@lru_cache(maxsize=1)
def _data() -> dict:
    return json.loads(_DATA_PATH.read_text())


def dataset_version() -> str:
    return _data()["dataset_version"]


def _finish_roughness(finish: str) -> float:
    for f in _data()["finishes"]:
        if f["id"] == finish:
            return float(f["roughness"])
    return 0.05


def metals() -> list[Metal]:
    out = []
    for m in _data()["metals"]:
        finish = (m.get("finish") or ["polished"])[0]
        out.append(Metal(
            id=m["id"], name=m["name"], density_g_cm3=m.get("density_g_cm3"),
            colour_linear_rgb=tuple(m.get("colour_linear_rgb") or (0.8, 0.8, 0.8)),
            roughness=_finish_roughness(finish), record=m,
        ))
    return out


def gems() -> list[Gem]:
    out = []
    for g in _data()["gemstones"]:
        out.append(Gem(
            id=g["id"], name=g["name"], density_g_cm3=float(g["density_g_cm3"]),
            refractive_index=float(g["refractive_index"]),
            dispersion=g.get("dispersion_abbe"),
            colour_linear_rgb=tuple(g.get("colour_linear_rgb") or (0.9, 0.9, 0.9)),
            record=g,
        ))
    return out


def metal(metal_id: str) -> Metal:
    for m in metals():
        if m.id == metal_id:
            return m
    raise KeyError(f"unknown metal '{metal_id}' (see /api/materials)")


def gem(gem_id: str) -> Gem:
    for g in gems():
        if g.id == gem_id:
            return g
    raise KeyError(f"unknown gemstone '{gem_id}' (see /api/materials)")


def finishes() -> list[dict]:
    return _data()["finishes"]


def mass_of_volume(volume_mm3: float, density_g_cm3: float | None) -> float | None:
    """Mass in grams; None when the material has no verified density."""
    if density_g_cm3 is None:
        return None
    return volume_mm3 * density_g_cm3 / 1000.0


def catalogue() -> dict:
    """Public material catalogue. Records are plain dicts in the JSON dataset."""
    metals_out = []
    for m in _data()["metals"]:
        metals_out.append({k: m.get(k) for k in
                           ("id", "name", "family", "karat", "composition_pct",
                            "density_g_cm3", "colour_linear_rgb", "finish",
                            "confidence", "source", "appearance_note")})
    return {
        "dataset_version": dataset_version(),
        "metals": metals_out,
        "gemstones": _data()["gemstones"],
        "finishes": _data()["finishes"],
        "statement": _data().get("statement") or _data().get("notes"),
    }


# Render-oriented PBR parameters used by the viewer and the CPU renderer.
def pbr_metal(metal_id: str, finish: str | None = None) -> dict:
    m = metal(metal_id)
    rough = _finish_roughness(finish) if finish else m.roughness
    return {
        "id": m.id,
        "type": "metal",
        "base_color": list(m.colour_linear_rgb),
        "metallic": 1.0,
        "roughness": rough,
        # metals have no transmission; kept explicit so the viewer cannot drift
        "transmission": 0.0,
        "ior": None,
        "density_g_cm3": m.density_g_cm3,
    }


def pbr_gem(gem_id: str) -> dict:
    g = gem(gem_id)
    return {
        "id": g.id,
        "type": "gem",
        "base_color": list(g.colour_linear_rgb),
        "metallic": 0.0,
        "roughness": 0.02,
        "transmission": 1.0,
        "ior": g.refractive_index,
        "dispersion": g.dispersion,
        "thickness_mm": 4.0,
        "density_g_cm3": g.density_g_cm3,
        "render_note": "Real-time transmission is a preview approximation: no internal "
                       "ray path, total internal reflection or caustics are solved in the browser.",
    }
