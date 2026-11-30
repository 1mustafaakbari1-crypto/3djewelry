"""Units and small numeric helpers.

Internal convention (spec §12 "Record all physical assumptions and units"):
  * length  → millimetres (mm)
  * mass    → grams (g)
  * density → g/cm^3 in the material DB, converted to g/mm^3 on use
  * angle   → degrees in parameters, radians internally where needed
  * temperature → degrees Celsius
"""

from __future__ import annotations

import math

MM_PER_INCH = 25.4
CM3_TO_MM3 = 1000.0


def inch_to_mm(v: float) -> float:
    return v * MM_PER_INCH


def mm_to_inch(v: float) -> float:
    return v / MM_PER_INCH


def circ_to_diameter(c: float) -> float:
    """Inner circumference (mm) → inner diameter (mm)."""
    return c / math.pi


def diameter_to_circ(d: float) -> float:
    """Inner diameter (mm) → inner circumference (mm)."""
    return d * math.pi


def density_gcm3_to_gmm3(rho: float) -> float:
    """g/cm^3 → g/mm^3."""
    return rho / CM3_TO_MM3


def clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def approx_eq(a: float, b: float, tol: float = 1e-6) -> bool:
    return abs(a - b) <= tol
