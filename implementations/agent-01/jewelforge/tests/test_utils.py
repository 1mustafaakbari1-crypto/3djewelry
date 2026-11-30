"""Shared test helpers - plain unittest, no external runner required."""
from __future__ import annotations

import numpy as np


def assert_close(a, b, rel=1e-6, abs_=1e-9, msg=""):
    if abs(a - b) <= abs_ + rel * max(abs(a), abs(b)):
        return
    raise AssertionError(f"{msg}: {a} != {b} (rel {rel}, abs {abs_})")


def is_close(a, b, rel=1e-6, abs_=1e-9) -> bool:
    return abs(a - b) <= abs_ + rel * max(abs(a), abs(b))


def scaled_triangle_mesh():
    """A closed unit tetrahedron doubled - a trivially verifiable test solid."""
    v = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]], float) * 10
    f = np.array([[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]], np.int32)
    from core.geometry.mesh import MeshData
    return MeshData(v, f, name="tetra")
