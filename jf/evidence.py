"""Evidence classification.

The specification forbids treating inferred geometry as measured data. Every value in the
system that carries engineering meaning is wrapped with an :class:`Evidence` tag so that a
report can always state *how* a number was obtained.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class Evidence(str, Enum):
    """Where a value came from."""

    OBSERVED = "OBSERVED"          # visible in the supplied image(s)
    MEASURED = "MEASURED"          # measured on a real object / real geometry, with units
    USER_SUPPLIED = "USER_SUPPLIED"  # typed by the operator
    INFERRED = "INFERRED"          # derived by a documented assumption
    UNKNOWN = "UNKNOWN"            # not determinable from available input


class Confidence(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


@dataclass
class Quant:
    """A quantity with units, provenance and confidence.

    ``value`` is always in the ``unit`` field's units. Conversions happen at the edges,
    never mid-calculation.
    """

    value: float | None
    unit: str
    evidence: Evidence
    confidence: Confidence = Confidence.LOW
    note: str = field(default="")

    def as_dict(self) -> dict[str, Any]:
        return {
            "value": None if self.value is None else round(float(self.value), 6),
            "unit": self.unit,
            "evidence": self.evidence.value,
            "confidence": self.confidence.value,
            "note": self.note,
        }

    @property
    def known(self) -> bool:
        return self.value is not None and self.evidence is not Evidence.UNKNOWN


def unknown(unit: str, note: str = "") -> Quant:
    return Quant(None, unit, Evidence.UNKNOWN, Confidence.LOW, note)
