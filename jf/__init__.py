"""JewelForge Industrial.

An independently built jewelry engineering platform covering image intake, parametric
CAD, ring resizing, mesh validation/repair, material physics, manufacturing profiles and
export verification.

Design rules enforced throughout this package:

* Every number that reaches a report is computed from real geometry or read from a
  sourced data record with a confidence flag. Nothing is estimated silently.
* Anything inferred rather than measured is tagged with an :class:`Evidence` value
  (OBSERVED / MEASURED / USER_SUPPLIED / INFERRED / UNKNOWN).
* Status levels are separate from each other: a visually good model can still fail
  geometry validation, and a valid solid can still fail a manufacturing profile.
"""

from __future__ import annotations

__version__ = "0.1.0"
API_VERSION = "1.0"

from .evidence import Evidence  # noqa: E402,F401

__all__ = ["__version__", "API_VERSION", "Evidence"]
