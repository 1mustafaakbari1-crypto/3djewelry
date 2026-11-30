"""ISO 8653:2016 Ring Sizing Engine & Non-Uniform Resize Spec Generator.

Documented formulas & conversion standards:
- ISO 8653:2016: European ring size = inner circumference in mm (C = pi * D).
- US & Canada: D_mm = 11.63 + 0.8128 * US_size (0.032 in step per full size).
- UK & Australia: Alphabetic scale ('A'..'Z+6'), where 'F' ≈ 14.07 mm, step ≈ 0.4064 mm per half-letter.
- Japan (JIS): Integer scale ('1'..'30'), where JP 1 ≈ 13.00 mm, step ≈ 1/3 mm (~0.333 mm diameter).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, asdict
from typing import Dict, List


# Verified UK size -> US size equivalent mapping (standard BS / ISO 8653 aligned)
UK_TO_US_MAP: Dict[str, float] = {
    "D": 2.25, "D 1/2": 2.5,
    "E": 2.75, "E 1/2": 2.875,
    "F": 3.0, "F 1/2": 3.25,
    "G": 3.5, "G 1/2": 3.75,
    "H": 4.0, "H 1/2": 4.25,
    "I": 4.5, "I 1/2": 4.75,
    "J": 4.875, "J 1/2": 5.0,
    "K": 5.25, "K 1/2": 5.5,
    "L": 5.75, "L 1/2": 6.0,
    "M": 6.25, "M 1/2": 6.5,
    "N": 6.75, "N 1/2": 7.0,
    "O": 7.25, "O 1/2": 7.5,
    "P": 7.75, "P 1/2": 8.0,
    "Q": 8.25, "Q 1/2": 8.5,
    "R": 8.75, "R 1/2": 9.0,
    "S": 9.25, "S 1/2": 9.5,
    "T": 9.75, "T 1/2": 10.0,
    "U": 10.25, "U 1/2": 10.5,
    "V": 10.75, "V 1/2": 11.0,
    "W": 11.25, "W 1/2": 11.5,
    "X": 11.75, "X 1/2": 12.0,
    "Y": 12.25, "Z": 12.5,
    "Z+1": 13.0, "Z+2": 13.5, "Z+3": 14.0,
}

# Verified JP size -> diameter mm
JP_TO_DIAMETER_MM: Dict[int, float] = {
    1: 13.0, 2: 13.33, 3: 13.67, 4: 14.0, 5: 14.33, 6: 14.67,
    7: 15.0, 8: 15.33, 9: 15.67, 10: 16.0, 11: 16.33, 12: 16.67,
    13: 17.0, 14: 17.33, 15: 17.67, 16: 18.0, 17: 18.33, 18: 18.67,
    19: 19.0, 20: 19.33, 21: 19.67, 22: 20.0, 23: 20.33, 24: 20.67,
    25: 21.0, 26: 21.33, 27: 21.67, 28: 22.0, 29: 22.33, 30: 22.67,
}


@dataclass(frozen=True)
class RingSizeMetrics:
    input_system: str
    input_value: str
    inner_diameter_mm: float
    inner_circumference_mm: float
    inner_radius_mm: float
    us_size: float
    eu_iso_size: float
    uk_size: str
    jp_size: int
    standard_source: str = "ISO 8653:2016 + US 0.8128 mm/size standard"

    def to_dict(self) -> Dict:
        return asdict(self)


def us_to_diameter_mm(us_size: float) -> float:
    return 11.63 + 0.8128 * float(us_size)


def diameter_mm_to_us(diameter_mm: float) -> float:
    return (diameter_mm - 11.63) / 0.8128


def _nearest_uk_size(us_size: float) -> str:
    return min(UK_TO_US_MAP.items(), key=lambda kv: abs(kv[1] - us_size))[0]


def _nearest_jp_size(diameter_mm: float) -> int:
    return min(JP_TO_DIAMETER_MM.items(), key=lambda kv: abs(kv[1] - diameter_mm))[0]


def resolve_ring_size(system: str, value: str) -> RingSizeMetrics:
    sys_norm = system.strip().upper()
    val_norm = str(value).strip().upper().replace("½", " 1/2").replace("  ", " ")

    if sys_norm == "US":
        us_val = float(val_norm)
        if not (1.0 <= us_val <= 16.0):
            raise ValueError(f"US ring size {us_val} out of supported range [1.0, 16.0]")
        d_mm = us_to_diameter_mm(us_val)
        c_mm = math.pi * d_mm
    elif sys_norm in ("EU", "ISO", "ISO8653"):
        c_mm = float(val_norm)
        if not (38.0 <= c_mm <= 80.0):
            raise ValueError(f"EU/ISO 8653 ring size {c_mm} out of supported range [38, 80]")
        d_mm = c_mm / math.pi
        us_val = diameter_mm_to_us(d_mm)
    elif sys_norm == "UK":
        # Normalize forms like "N1/2" -> "N 1/2"
        if "1/2" in val_norm and " 1/2" not in val_norm:
            val_norm = val_norm.replace("1/2", " 1/2")
        if val_norm not in UK_TO_US_MAP:
            raise ValueError(f"Unknown UK size '{value}'. Supported: {sorted(UK_TO_US_MAP.keys())}")
        us_val = UK_TO_US_MAP[val_norm]
        d_mm = us_to_diameter_mm(us_val)
        c_mm = math.pi * d_mm
    elif sys_norm == "JP":
        jp_int = int(float(val_norm))
        if jp_int not in JP_TO_DIAMETER_MM:
            raise ValueError(f"JP size {jp_int} out of supported range [1, 30]")
        d_mm = JP_TO_DIAMETER_MM[jp_int]
        c_mm = math.pi * d_mm
        us_val = diameter_mm_to_us(d_mm)
    elif sys_norm == "DIAMETER_MM":
        d_mm = float(val_norm)
        if not (11.0 <= d_mm <= 26.0):
            raise ValueError(f"Inner diameter {d_mm} mm out of range [11.0, 26.0]")
        c_mm = math.pi * d_mm
        us_val = diameter_mm_to_us(d_mm)
    elif sys_norm == "CIRCUMFERENCE_MM":
        c_mm = float(val_norm)
        if not (36.0 <= c_mm <= 82.0):
            raise ValueError(f"Inner circumference {c_mm} mm out of range [36.0, 82.0]")
        d_mm = c_mm / math.pi
        us_val = diameter_mm_to_us(d_mm)
    else:
        raise ValueError(f"Unsupported ring size system '{system}'")

    return RingSizeMetrics(
        input_system=sys_norm,
        input_value=str(value),
        inner_diameter_mm=round(d_mm, 3),
        inner_circumference_mm=round(c_mm, 3),
        inner_radius_mm=round(d_mm / 2.0, 4),
        us_size=round(us_val, 3),
        eu_iso_size=round(c_mm, 1),
        uk_size=_nearest_uk_size(us_val),
        jp_size=_nearest_jp_size(d_mm),
    )


def get_conversion_table() -> List[Dict]:
    """Return standard ISO 8653:2016 aligned US 3.0..13.0 half-size chart."""
    rows = []
    us = 3.0
    while us <= 13.0 + 1e-6:
        m = resolve_ring_size("US", f"{us:g}")
        rows.append(m.to_dict())
        us += 0.5
    return rows
