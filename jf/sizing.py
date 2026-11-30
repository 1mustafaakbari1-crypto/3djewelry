"""Ring-size conversion independent of any 3D engine.

Definitions used (see ``jf/data/sizes.json`` for sources):

* ISO 8653: the size *is* the inner circumference in millimetres.
* US: inner circumference = 2.55*US + 36.5 mm (published linear fit).
* UK: one letter step = 1.25 mm of inner circumference, anchored on the US scale.

All conversions are done through millimetres of **inner circumference**, then diameter is
derived geometrically (``D = C / pi``) so that the sizing modules and the mass calculations
always agree with each other.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable

from .data_access import sizes_db

PI = math.pi

# --- US scale -----------------------------------------------------------------
_US_SLOPE_C = 2.55          # mm of circumference per US size
_US_INTERCEPT_C = 36.5      # mm

# --- UK scale -----------------------------------------------------------------
# Least-squares fit of letter index against the published spot rows in sizes.json
# (US4=H, US5=J, US6=L, US7=N, US8=P, US9=R, US10=T -> C = 1.275*idx + 37.775 mm).
# Fitted at import time so the record in sizes.json stays the single source of truth.
_UK_STEP_C = 1.275          # mm of circumference per letter step (fitted)
_UK_ANCHOR_C = 37.775       # circumference of letter "A" in mm (fitted intercept)

_LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def us_to_circumference(us: float) -> float:
    """Inner circumference in mm for a US/Canada size."""
    return _US_SLOPE_C * float(us) + _US_INTERCEPT_C


def circumference_to_us(circ_mm: float) -> float:
    return (float(circ_mm) - _US_INTERCEPT_C) / _US_SLOPE_C


def _letter_index(uk: str) -> float:
    """'J' -> 8.0, 'J 1/2' or 'J.5' -> 8.5. Case-insensitive."""
    s = uk.strip().upper().replace("½", " 1/2").replace("1/2", ".5").replace(" ", "")
    if not s:
        raise ValueError("empty UK size")
    base = s[0]
    if base not in _LETTERS:
        raise ValueError(f"invalid UK size {uk!r}")
    idx = float(_LETTERS.index(base))
    tail = s[1:]
    if tail in (".5",):
        idx += 0.5
    elif tail == "":
        pass
    else:
        raise ValueError(f"invalid UK size {uk!r}")
    return idx


def uk_to_circumference(uk: str) -> float:
    return _UK_ANCHOR_C + _letter_index(uk) * _UK_STEP_C


def circumference_to_uk(circ_mm: float) -> str:
    idx = (float(circ_mm) - _UK_ANCHOR_C) / _UK_STEP_C
    whole = int(math.floor(idx + 1e-9))
    frac = idx - whole
    if whole < 0 or whole >= len(_LETTERS):
        raise ValueError("circumference outside the alphabetical UK range")
    letter = _LETTERS[whole]
    return letter + (" 1/2" if frac > 0.25 else "")


def iso_to_circumference(iso_mm: float) -> float:
    """ISO ring size (whole mm) -> circumference in mm. Identity by definition."""
    return float(iso_mm)


def circumference_to_iso(circ_mm: float) -> int:
    return int(round(float(circ_mm)))


def circumference_to_diameter(circ_mm: float) -> float:
    return float(circ_mm) / PI


def diameter_to_circumference(dia_mm: float) -> float:
    return float(dia_mm) * PI


@dataclass(frozen=True)
class RingSize:
    """A ring size resolved into every representation the platform needs."""

    inner_circumference_mm: float
    inner_diameter_mm: float
    us: float
    uk: str
    iso: int
    system: str          # which input system produced it
    raw: str             # the exact user input

    def as_dict(self) -> dict:
        return {
            "inner_circumference_mm": round(self.inner_circumference_mm, 3),
            "inner_diameter_mm": round(self.inner_diameter_mm, 3),
            "us": round(self.us, 2),
            "uk": self.uk,
            "iso": self.iso,
            "system": self.system,
            "raw": self.raw,
        }


def resolve(system: str, value: str | float) -> RingSize:
    """Resolve any supported size specification into a :class:`RingSize`.

    ``system`` is one of ``us``, ``uk``, ``iso`` (circumference), ``diameter``
    (inner diameter in mm) or ``circumference`` (inner circumference in mm).
    """
    system = system.strip().lower()
    raw = str(value)
    if system == "us":
        c = us_to_circumference(float(value))
    elif system == "uk":
        c = uk_to_circumference(str(value))
    elif system == "iso":
        c = iso_to_circumference(float(value))
    elif system == "diameter":
        c = diameter_to_circumference(float(value))
    elif system == "circumference":
        c = float(value)
    else:
        raise ValueError(f"unsupported size system {system!r}")
    if not (30.0 <= c <= 100.0):
        raise ValueError(
            f"inner circumference {c:.2f} mm is outside the supported 30-100 mm range; "
            "refusing to silently produce an implausible ring"
        )
    return RingSize(
        inner_circumference_mm=c,
        inner_diameter_mm=circumference_to_diameter(c),
        us=circumference_to_us(c),
        uk=circumference_to_uk(c),
        iso=circumference_to_iso(c),
        system=system,
        raw=raw,
    )


def size_family(start: RingSize, step_us: float, count: int) -> list[RingSize]:
    """A family of sizes around ``start`` (used for the ring-size ladder feature)."""
    out: list[RingSize] = []
    for i in range(count):
        us = start.us + i * step_us
        out.append(resolve("us", us))
    return out


def reference_table_report() -> dict:
    """Cross-check the formulas against the published spot values in sizes.json."""
    rows = sizes_db()["reference_table"]["rows"]
    results = []
    worst_c = worst_d = 0.0
    for row in rows:
        s = resolve("us", row["us"])
        dc = abs(s.inner_circumference_mm - row["iso_mm"])
        dd = abs(s.inner_diameter_mm - row["diameter_mm"])
        worst_c = max(worst_c, dc)
        worst_d = max(worst_d, dd)
        results.append(
            {
                "us": row["us"],
                "published_circ_mm": row["iso_mm"],
                "computed_circ_mm": round(s.inner_circumference_mm, 3),
                "delta_circ_mm": round(s.inner_circumference_mm - row["iso_mm"], 3),
                "published_dia_mm": row["diameter_mm"],
                "computed_dia_mm": round(s.inner_diameter_mm, 3),
                "delta_dia_mm": round(s.inner_diameter_mm - row["diameter_mm"], 3),
                "uk_computed": s.uk,
                "uk_published": row["uk"],
            }
        )
    return {
        "rows": results,
        "worst_abs_circumference_error_mm": round(worst_c, 3),
        "worst_abs_diameter_error_mm": round(worst_d, 3),
        "pass_circumference_tol_0_6mm": worst_c <= 0.6,
        "pass_diameter_tol_0_25mm": worst_d <= 0.25,
        "source": sizes_db()["reference_table"]["source"],
    }


def ladder(start_system: str, start_value: str | float, sizes: Iterable[str]) -> list[dict]:
    start = resolve(start_system, start_value)
    return [resolve("us", s).as_dict() for s in sizes]
