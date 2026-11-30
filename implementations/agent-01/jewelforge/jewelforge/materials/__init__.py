"""Material library loader (metals + gemstones) with provenance."""

from __future__ import annotations

import json
import os
from typing import Dict, List, Optional

_DIR = os.path.dirname(__file__)


def _load(name: str) -> dict:
    with open(os.path.join(_DIR, name), "r", encoding="utf-8") as f:
        return json.load(f)


_METALS = _load("metals.json")
_GEMS = _load("gems.json")

METALS: Dict[str, dict] = _METALS["metals"]
GEMS: Dict[str, dict] = _GEMS["gemstones"]
CUTS: Dict[str, dict] = _GEMS["cuts"]
DB_VERSION = _METALS["version"]


def list_metals() -> List[dict]:
    return [{"key": k, "display_name": v["display_name"],
             "density_g_cm3": v["density_g_cm3"],
             "color_hex": v.get("color_hex", "#cccccc"),
             "confidence": v.get("confidence", "unknown"),
             "source": v.get("source", "")}
            for k, v in METALS.items()]


def list_gems() -> List[dict]:
    return [{"key": k, "display_name": v["display_name"],
             "density_g_cm3": v["density_g_cm3"],
             "ri": v["optical"].get("ri_avg"),
             "confidence": v.get("confidence", "unknown"),
             "source": v.get("source", "")}
            for k, v in GEMS.items()]


def get_metal(key: str) -> dict:
    if key not in METALS:
        raise KeyError(f"unknown metal '{key}'. Known: {sorted(METALS)}")
    return METALS[key]


def get_gem(key: str) -> dict:
    if key not in GEMS:
        raise KeyError(f"unknown gemstone '{key}'. Known: {sorted(GEMS)}")
    return GEMS[key]


def density_g_cm3(material_key: str) -> float:
    if material_key in METALS:
        return float(METALS[material_key]["density_g_cm3"])
    if material_key in GEMS:
        return float(GEMS[material_key]["density_g_cm3"])
    raise KeyError(f"unknown material '{material_key}'")


def optical(material_key: str) -> dict:
    """Optical params for rendering (f0 / ri / roughness)."""
    if material_key in METALS:
        return dict(METALS[material_key].get("optical", {}))
    if material_key in GEMS:
        opt = dict(GEMS[material_key].get("optical", {}))
        # gem -> derive a plausible F0 from RI (normal-incidence reflectance
        # of dielectric: R = ((n-1)/(n+1))^2), split evenly across channels.
        n = opt.get("ri_avg", 1.7)
        r = ((n - 1.0) / (n + 1.0)) ** 2
        opt["f0_r"] = opt["f0_g"] = opt["f0_b"] = round(r, 4)
        opt.setdefault("roughness_polished", 0.0)
        opt["is_dielectric"] = True
        return opt
    raise KeyError(f"unknown material '{material_key}'")
