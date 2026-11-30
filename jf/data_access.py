"""Sourced data access: material properties and ring-size standards.

Both modules load versioned JSON records that carry ``source``, ``confidence`` and
``data_version`` fields. The API never invents a value that is missing from the record: a
missing property raises or returns ``None`` so callers must handle "not known".
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parent / "data"


@lru_cache(maxsize=4)
def _load(name: str) -> dict[str, Any]:
    with open(DATA_DIR / name, "r", encoding="utf-8") as fh:
        return json.load(fh)


def materials_db() -> dict[str, Any]:
    return _load("materials.json")


def sizes_db() -> dict[str, Any]:
    return _load("sizes.json")


def _index(records: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {r["id"]: r for r in records}


def metal(material_id: str) -> dict[str, Any]:
    idx = _index(materials_db()["metals"])
    if material_id not in idx:
        raise KeyError(f"unknown metal id {material_id!r}; available: {sorted(idx)}")
    return idx[material_id]


def gemstone(stone_id: str) -> dict[str, Any]:
    idx = _index(materials_db()["gemstones"])
    if stone_id not in idx:
        raise KeyError(f"unknown gemstone id {stone_id!r}; available: {sorted(idx)}")
    return idx[stone_id]


def list_metals() -> list[dict[str, Any]]:
    return [
        {
            "id": m["id"],
            "name": m["name"],
            "grade": m.get("grade"),
            "density_g_cm3": m["density_g_cm3"],
            "density_flag": m.get("density_flag"),
            "optical": m["optical"],
            "confidence": m.get("confidence"),
            "composition_known": m.get("composition_known"),
        }
        for m in materials_db()["metals"]
    ]


def list_gemstones() -> list[dict[str, Any]]:
    return [
        {
            "id": g["id"],
            "name": g["name"],
            "refractive_index": g["refractive_index"],
            "density_g_cm3": g["density_g_cm3"],
            "hardness_mohs": g.get("hardness_mohs"),
            "optical": g["optical"],
            "confidence": g.get("confidence"),
        }
        for g in materials_db()["gemstones"]
    ]


def data_provenance() -> dict[str, Any]:
    mats = materials_db()
    sizes = sizes_db()
    return {
        "materials": {"schema": mats["schema"], "version": mats["version"], "notes": mats["notes"]},
        "sizes": {"schema": sizes["schema"], "version": sizes["version"], "standards": sizes["standards"]},
    }
