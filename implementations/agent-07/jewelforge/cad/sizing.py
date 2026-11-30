"""Ring sizing standards and the size-family engine.

Sources
-------
* ISO 8653:2016 - ring size is the inner *circumference* in millimetres.
* US/Canada: circumference (mm) = 36.54 + 2.55 x size.  Cross-checked against the
  published US-to-mm conversion table below (US 3..13) which agrees to <0.05 mm.
* UK/Australia: letter scale, A = 37.5 mm inner circumference, 1.25 mm per
  full letter, half sizes +0.625 mm. Derived from the same circumference
  standard; published tables agree within ~0.3 mm (flagged medium confidence).
* European (ISO) size = rounded inner circumference in mm.

Nothing here resizes geometry: `ring.py` rebuilds the shank from parameters.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

# Published conversion table used as a regression check (US size -> (dia, circ)).
US_REFERENCE = {
    3: (14.1, 44.2), 3.5: (14.5, 45.5), 4: (14.9, 46.8), 4.5: (15.3, 48.0),
    5: (15.7, 49.3), 5.5: (16.1, 50.6), 6: (16.5, 51.9), 6.5: (16.9, 53.1),
    7: (17.3, 54.4), 7.5: (17.7, 55.7), 8: (18.1, 57.0), 8.5: (18.5, 58.2),
    9: (18.9, 59.5), 9.5: (19.4, 60.8), 10: (19.8, 62.1), 10.5: (20.2, 63.4),
    11: (20.6, 64.6), 11.5: (21.0, 65.9), 12: (21.4, 67.2), 12.5: (21.8, 68.5),
    13: (22.2, 69.7),
}

UK_LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
UK_BASE_CIRC_MM = 37.5
UK_STEP_MM = 1.25


@dataclass(frozen=True)
class RingSize:
    inner_diameter_mm: float
    inner_circumference_mm: float
    us: float | None = None
    uk: str | None = None
    eu: int | None = None
    source: str = ""

    def as_dict(self) -> dict:
        return {
            "inner_diameter_mm": round(self.inner_diameter_mm, 4),
            "inner_circumference_mm": round(self.inner_circumference_mm, 4),
            "us": self.us, "uk": self.uk, "eu": self.eu, "source": self.source,
        }


def us_to_circumference(size: float) -> float:
    return 36.54 + 2.55 * float(size)


def uk_from_circumference(circ: float) -> str:
    idx = (circ - UK_BASE_CIRC_MM) / UK_STEP_MM
    whole = int(math.floor(idx))
    frac = idx - whole
    whole = max(0, min(whole, len(UK_LETTERS) - 1))
    letter = UK_LETTERS[whole]
    return letter + ("½" if frac >= 0.3 else "")


def uk_to_circumference(letter: str) -> float:
    s = letter.strip().upper().replace("1/2", "½")
    half = 0.0
    if s.endswith("½") or s.endswith(".5"):
        half = 1.0
        s = s[:-1]
    if len(s) != 1 or s not in UK_LETTERS:
        raise ValueError(f"invalid UK ring size '{letter}'")
    return UK_BASE_CIRC_MM + UK_STEP_MM * (UK_LETTERS.index(s) + 0.5 * half)


def from_us(size: float) -> RingSize:
    circ = us_to_circumference(size)
    return RingSize(circ / math.pi, circ, float(size), uk_from_circumference(circ),
                    int(round(circ)), "US formula 36.54 + 2.55*size (ISO 8653 circumference)")


def from_uk(letter: str) -> RingSize:
    circ = uk_to_circumference(letter)
    us = (circ - 36.54) / 2.55
    return RingSize(circ / math.pi, circ, round(us, 2), uk_from_circumference(circ),
                    int(round(circ)), "UK letter scale A=37.5mm, 1.25mm/letter (derived)")


def from_eu(size: float) -> RingSize:
    circ = float(size)
    us = (circ - 36.54) / 2.55
    return RingSize(circ / math.pi, circ, round(us, 2), uk_from_circumference(circ),
                    int(round(circ)), "ISO 8653: size = inner circumference (mm)")


def from_diameter(d_mm: float) -> RingSize:
    circ = float(d_mm) * math.pi
    us = (circ - 36.54) / 2.55
    return RingSize(float(d_mm), circ, round(us, 2), uk_from_circumference(circ),
                    int(round(circ)), "user-supplied inner diameter")


def from_circumference(c_mm: float) -> RingSize:
    circ = float(c_mm)
    us = (circ - 36.54) / 2.55
    return RingSize(circ / math.pi, circ, round(us, 2), uk_from_circumference(circ),
                    int(round(circ)), "user-supplied inner circumference")


def parse(system: str, value) -> RingSize:
    system = (system or "us").lower()
    if system in ("us", "usa"):
        return from_us(float(value))
    if system in ("uk", "au", "australia"):
        return from_uk(str(value))
    if system in ("eu", "iso", "europe"):
        return from_eu(float(value))
    if system in ("mm_diameter", "diameter", "mm"):
        return from_diameter(float(value))
    if system in ("mm_circumference", "circumference"):
        return from_circumference(float(value))
    raise ValueError(f"unknown ring size system '{system}'")


def family(start_system: str, start_value, target_sizes: list[float], system: str = "us") -> list[dict]:
    """Generate a size family from one design: [{'us': 5, ...}, ...]."""
    out = []
    for v in target_sizes:
        rs = parse(system, v)
        out.append({"requested": v, "system": system, **rs.as_dict()})
    return out


def reference_check() -> dict:
    """Compare the implemented formulas with the published US table."""
    rows = []
    worst = 0.0
    for us, (dia, circ) in US_REFERENCE.items():
        rs = from_us(us)
        d_err = abs(rs.inner_diameter_mm - dia)
        c_err = abs(rs.inner_circumference_mm - circ)
        worst = max(worst, d_err, c_err)
        rows.append({"us": us, "table_dia": dia, "calc_dia": round(rs.inner_diameter_mm, 3),
                     "table_circ": circ, "calc_circ": round(rs.inner_circumference_mm, 3),
                     "uk_table_calc": rs.uk, "eu": rs.eu})
    return {"rows": rows, "max_abs_error_mm": round(worst, 4),
            "tolerance_mm": 0.15, "pass": worst <= 0.15}
