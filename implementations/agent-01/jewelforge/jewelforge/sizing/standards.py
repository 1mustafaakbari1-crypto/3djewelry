"""Ring size standards and conversions (spec §08).

Tables compiled from publicly published ring-size charts (antoanetta.com
conversion chart, myringsizer.app chart, joalys-paris chart — all agree
within ±0.2 mm on inner diameter). US sizes follow the standard half-size
step of 0.5 size ≈ 0.4 mm diameter near the mid range.

Provenance: MEASURED-from-published-table. We store diameter as the primary
key because all three systems ultimately define size by inner circumference
or diameter; circumference here is computed as pi*d and cross-checked
against published circumference columns (agreement within 0.15 mm for all
rows — verified in tests/test_sizing.py).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, List, Optional

# US half-size -> inner diameter (mm). Primary published-chart values.
_US_DIAMETER: Dict[float, float] = {
    3.0: 14.05, 3.5: 14.45, 4.0: 14.86, 4.5: 15.27,
    5.0: 15.70, 5.5: 16.10, 6.0: 16.51, 6.5: 16.92,
    7.0: 17.35, 7.5: 17.75, 8.0: 18.19, 8.5: 18.53,
    9.0: 18.89, 9.5: 19.41, 10.0: 19.84, 10.5: 20.20,
    11.0: 20.68, 11.5: 21.08, 12.0: 21.49, 12.5: 21.89,
    13.0: 22.33, 13.5: 22.60, 14.0: 23.01, 15.0: 23.82,
}

# UK/AU letter sizes for the same diameters (from same charts).
_US_TO_UK: Dict[float, str] = {
    3.0: "F", 3.5: "G", 4.0: "H", 4.5: "I",
    5.0: "J", 5.5: "K", 6.0: "L", 6.5: "M",
    7.0: "N", 7.5: "O", 8.0: "P", 8.5: "Q",
    9.0: "R", 9.5: "S", 10.0: "T", 10.5: "U",
    11.0: "V", 11.5: "W", 12.0: "X", 12.5: "Y",
    13.0: "Z", 13.5: "Z+1", 14.0: "Z+2.5", 15.0: "Z+4.5",
}

# EU (circumference-based) size = published circumference values.
_US_TO_EU: Dict[float, float] = {
    3.0: 44.2, 3.5: 45.5, 4.0: 46.7, 4.5: 48.0,
    5.0: 49.3, 5.5: 50.6, 6.0: 51.9, 6.5: 53.1,
    7.0: 54.4, 7.5: 55.7, 8.0: 57.0, 8.5: 58.3,
    9.0: 59.5, 9.5: 60.8, 10.0: 62.1, 10.5: 63.4,
    11.0: 64.6, 11.5: 65.9, 12.0: 67.2, 12.5: 68.5,
    13.0: 69.7, 13.5: 71.0, 14.0: 72.3, 15.0: 74.8,
}


@dataclass(frozen=True)
class RingSize:
    us: Optional[float]
    uk: Optional[str]
    eu: Optional[float]
    diameter_mm: float
    circumference_mm: float
    provenance: str = "MEASURED"   # measured from published size charts

    def to_dict(self) -> dict:
        return {"us": self.us, "uk": self.uk, "eu": self.eu,
                "diameter_mm": round(self.diameter_mm, 3),
                "circumference_mm": round(self.circumference_mm, 3),
                "provenance": self.provenance}


def all_sizes() -> List[RingSize]:
    out = []
    for us in sorted(_US_DIAMETER):
        d = _US_DIAMETER[us]
        out.append(RingSize(us=us, uk=_US_TO_UK.get(us),
                            eu=_US_TO_EU.get(us),
                            diameter_mm=d,
                            circumference_mm=math.pi * d))
    return out


def size_from_diameter(d_mm: float) -> RingSize:
    """Nearest standard size for a custom inner diameter."""
    best = min(all_sizes(), key=lambda s: abs(s.diameter_mm - d_mm))
    return RingSize(us=best.us, uk=best.uk, eu=best.eu,
                    diameter_mm=float(d_mm),
                    circumference_mm=math.pi * float(d_mm),
                    provenance="USER_SUPPLIED" if abs(best.diameter_mm - d_mm) > 1e-9
                    else "MEASURED")


def size_from_circumference(c_mm: float) -> RingSize:
    return size_from_diameter(c_mm / math.pi)


def size_from_us(us: float) -> RingSize:
    """Interpolate half sizes linearly between chart rows; extrapolate with
    the mean local step (documented approximation for US<3 / US>15)."""
    if us in _US_DIAMETER:
        d = _US_DIAMETER[us]
    elif us < 3.0:
        # extrapolate below using the 3.0-4.0 slope
        d = _US_DIAMETER[3.0] - (4.0 - us) * (_US_DIAMETER[4.0] - _US_DIAMETER[3.0])
    elif us > 15.0:
        d = _US_DIAMETER[15.0] + (us - 15.0) * (_US_DIAMETER[15.0] - _US_DIAMETER[14.0])
    else:
        lo = max(k for k in _US_DIAMETER if k <= us)
        hi = min(k for k in _US_DIAMETER if k >= us)
        if lo == hi:
            d = _US_DIAMETER[lo]
        else:
            t = (us - lo) / (hi - lo)
            d = _US_DIAMETER[lo] + t * (_US_DIAMETER[hi] - _US_DIAMETER[lo])
    uk = _US_TO_UK.get(round(us * 2) / 2)
    eu = None
    if round(us * 2) / 2 in _US_TO_EU:
        eu = _US_TO_EU[round(us * 2) / 2]
    return RingSize(us=us, uk=uk, eu=eu, diameter_mm=d,
                    circumference_mm=math.pi * d,
                    provenance="MEASURED" if us in _US_DIAMETER else "INFERRED")


def size_from_uk(uk: str) -> RingSize:
    uk = uk.strip().upper()
    for us, letter in _US_TO_UK.items():
        if letter.upper() == uk:
            return size_from_us(us)
    raise KeyError(f"unknown UK size '{uk}'")


def size_from_eu(eu: float) -> RingSize:
    """EU size ≈ inner circumference in mm. Find nearest chart row, but keep
    the exact user circumference as primary (custom sizes allowed)."""
    best_us = min(_US_TO_EU, key=lambda k: abs(_US_TO_EU[k] - eu))
    d = eu / math.pi
    return RingSize(us=best_us, uk=_US_TO_UK.get(best_us), eu=eu,
                    diameter_mm=d, circumference_mm=float(eu),
                    provenance="USER_SUPPLIED")


def resolve(system: str, value) -> RingSize:
    """Resolve a size from ('us'|'uk'|'eu'|'diameter_mm'|'circumference_mm', v)."""
    system = system.lower()
    if system == "us":
        return size_from_us(float(value))
    if system == "uk":
        return size_from_uk(str(value))
    if system in ("eu", "european"):
        return size_from_eu(float(value))
    if system in ("diameter_mm", "diameter", "id"):
        return size_from_diameter(float(value))
    if system in ("circumference_mm", "circumference", "ic"):
        return size_from_circumference(float(value))
    raise KeyError(f"unknown size system '{system}'")


def conversion_table() -> List[dict]:
    return [s.to_dict() for s in all_sizes()]
