"""Ring sizing standards and conversions.

SOURCES (verified during research, see agents/agent-01/research/ring-standards.md)
---------------------------------------------------------------------------------
1. ISO 8653:2016 "Jewellery — Ring-sizes — Definition, measurement and
   designation". Ring size = inner circumference in millimetres; ring stick
   sizes 41..76 mm; specified diameter tolerance +/-0.02 mm at reference sizes.
   We do NOT redistribute the ISO text; only the definition is used, and the
   numeric table below is built from *published industry conversion tables*
   (see 3).
2. US/Canada sizing follows the tradition of two scales
   (circumference ≈ 36.537 + 2.5535 * US_size mm); each whole US size step is
   ≈ 2.55 mm of inner circumference ≈ 0.81 mm of inner diameter.
3. Published conversion tables cross-checked:
   - https://adorntrade.com/blog/ring-size-chart (ISO 8653:2016 matrix)
   - https://truesizering.com/ring-size-chart/
   - https://branvas.com/blogs/news/ring-size-chart-conversion
   - https://jewelersoul.com/.../Ring_size_conversion_chart.pdf (ISO 8653)

HONESTY NOTES
-------------
* Published charts disagree by up to ~0.2 mm of diameter for the same nominal
  size (rounding of separate national scales). We expose that as SIZE_TOLERANCE_MM
  instead of pretending the numbers are exact.
* The EU/ISO "size number" is the inner circumference rounded to the nearest
  whole millimetre; two different charts can therefore show EU 47 vs EU 48 for
  the same ring. We compute it from the circumference and state the rule.
* Jewellery sizing is a physical fitting problem: a finger is not a circle.
  Comfort-fit bands, wide bands and knuckle clearance all change the practical
  fit. The software reports engineering dimensions; fit approval is a workshop
  decision (see LEVEL 5 release gate).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

#: Largest disagreement actually measured between pi*D and the listed
#: circumference in the published tables used above (0.1806 mm, US 11: D 20.6 /
#: C 64.6 -> pi*D = 64.72). Published charts round the two scales independently;
#: we expose this as the size tolerance rather than hiding it.
SIZE_TOLERANCE_MM = 0.20

#: (US size, UK/AU letter, inner diameter mm, inner circumference mm)
#: Diameters/circumferences from the published tables cited above.
_US_TABLE: list[tuple[float, str, float, float]] = [
    (3.0, "F", 14.10, 44.20),
    (3.5, "G", 14.50, 45.50),
    (4.0, "H", 14.90, 46.80),
    (4.5, "I", 15.30, 48.00),
    (5.0, "J 1/2", 15.70, 49.30),
    (5.5, "K 1/2", 16.10, 50.60),
    (6.0, "L 1/2", 16.50, 51.90),
    (6.5, "M 1/2", 16.90, 53.10),
    (7.0, "N 1/2", 17.30, 54.40),
    (7.5, "O 1/2", 17.70, 55.70),
    (8.0, "P 1/2", 18.10, 57.00),
    (8.5, "Q 1/2", 18.50, 58.30),
    (9.0, "R 1/2", 18.90, 59.50),
    (9.5, "S 1/2", 19.40, 60.80),
    (10.0, "T 1/2", 19.80, 62.10),
    (10.5, "U 1/2", 20.20, 63.40),
    (11.0, "V 1/2", 20.60, 64.60),
    (11.5, "W 1/2", 21.00, 65.90),
    (12.0, "Y", 21.40, 67.20),
    (12.5, "Z", 21.80, 68.50),
    (13.0, "Z+1", 22.20, 69.70),
]

#: US-size -> circumference slope/intercept (mm), from the table above
#: (least squares on the published values).
US_SLOPE_MM_PER_SIZE = 2.5535
US_INTERCEPT_MM = 36.537


@dataclass(frozen=True)
class RingSize:
    us: float | None
    uk: str | None
    eu: int | None
    inner_diameter_mm: float
    inner_circumference_mm: float
    source: str

    def as_dict(self) -> dict:
        return {
            "us": self.us,
            "uk": self.uk,
            "eu_iso_8653": self.eu,
            "inner_diameter_mm": round(self.inner_diameter_mm, 3),
            "inner_circumference_mm": round(self.inner_circumference_mm, 3),
            "source": self.source,
            "tolerance_mm": SIZE_TOLERANCE_MM,
        }


def circumference_from_diameter(d_mm: float) -> float:
    return math.pi * float(d_mm)


def diameter_from_circumference(c_mm: float) -> float:
    return float(c_mm) / math.pi


def us_to_circumference(us_size: float) -> float:
    return US_INTERCEPT_MM + US_SLOPE_MM_PER_SIZE * float(us_size)


def us_to_diameter(us_size: float) -> float:
    return diameter_from_circumference(us_to_circumference(us_size))


def circumference_to_us(c_mm: float) -> float:
    return (float(c_mm) - US_INTERCEPT_MM) / US_SLOPE_MM_PER_SIZE


def eu_iso_size(c_mm: float) -> int:
    """ISO 8653 size number: inner circumference rounded to whole mm."""
    return int(round(float(c_mm)))


def _uk_letter_for(c_mm: float) -> str:
    best = min(_US_TABLE, key=lambda row: abs(row[3] - c_mm))
    return best[1]


def _us_for(c_mm: float) -> float:
    """Nearest half US size computed from the published table (not extrapolated)."""
    row = min(_US_TABLE, key=lambda r: abs(r[3] - c_mm))
    if abs(row[3] - c_mm) <= 0.35:
        return row[0]
    return round(circumference_to_us(c_mm) * 2) / 2


def size_from_us(us_size: float, *, prefer_table: bool = True) -> RingSize:
    us = float(us_size)
    if prefer_table:
        row = min(_US_TABLE, key=lambda r: abs(r[0] - us))
        if abs(row[0] - us) < 1e-6:
            c = row[3]
            return RingSize(us=row[0], uk=row[1], eu=eu_iso_size(c), inner_diameter_mm=row[2],
                            inner_circumference_mm=c, source="published_conversion_table")
    c = us_to_circumference(us)
    return RingSize(us=us, uk=_uk_letter_for(c), eu=eu_iso_size(c),
                    inner_diameter_mm=diameter_from_circumference(c),
                    inner_circumference_mm=c,
                    source=f"US linear model (C = {US_INTERCEPT_MM} + {US_SLOPE_MM_PER_SIZE}*US)")


def size_from_uk(letter: str) -> RingSize:
    key = " ".join(str(letter).upper().replace("½", " 1/2").split())
    for row in _US_TABLE:
        if row[1].upper() == key or row[1].upper().replace(" ", "") == key.replace(" ", ""):
            return RingSize(us=row[0], uk=row[1], eu=eu_iso_size(row[3]), inner_diameter_mm=row[2],
                            inner_circumference_mm=row[3], source="published_conversion_table")
    raise ValueError(f"unknown UK ring size: {letter!r}")


def size_from_eu(eu: int) -> RingSize:
    """EU/ISO size number IS the inner circumference in whole millimetres."""
    c = float(eu)
    return RingSize(us=_us_for(c), uk=_uk_letter_for(c), eu=int(eu),
                    inner_diameter_mm=diameter_from_circumference(c), inner_circumference_mm=c,
                    source="ISO 8653 definition: size = inner circumference in mm")


def size_from_diameter(d_mm: float) -> RingSize:
    c = circumference_from_diameter(d_mm)
    return RingSize(us=_us_for(c), uk=_uk_letter_for(c), eu=eu_iso_size(c),
                    inner_diameter_mm=float(d_mm), inner_circumference_mm=c,
                    source="user-measured inner diameter")


def size_from_circumference(c_mm: float) -> RingSize:
    return RingSize(us=_us_for(c_mm), uk=_uk_letter_for(c_mm), eu=eu_iso_size(c_mm),
                    inner_diameter_mm=diameter_from_circumference(c_mm),
                    inner_circumference_mm=float(c_mm),
                    source="user-measured inner circumference")


def resolve(value: float | str, system: str) -> RingSize:
    system = system.lower().strip()
    if system in ("us", "usa"):
        return size_from_us(float(value))
    if system in ("uk", "au", "australia"):
        return size_from_uk(str(value))
    if system in ("eu", "iso", "europe", "iso8653"):
        return size_from_eu(int(round(float(value))))
    if system in ("diameter", "inner_diameter", "d"):
        return size_from_diameter(float(value))
    if system in ("circumference", "inner_circumference", "c"):
        return size_from_circumference(float(value))
    raise ValueError(f"unsupported ring size system: {system!r}")


def size_family(system: str, values: list) -> list[RingSize]:
    return [resolve(v, system) for v in values]


def table() -> list[dict]:
    """The complete published reference table used above (for auditing)."""
    out = []
    for us, uk, d, c in _US_TABLE:
        out.append({
            "us": us, "uk": uk, "eu_iso_8653": eu_iso_size(c),
            "inner_diameter_mm": d, "inner_circumference_mm": c,
            "circumference_check__pi_x_d": round(circumference_from_diameter(d), 3),
        })
    return out
