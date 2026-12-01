"""Test runner for Jewelforge.

Usage:
    python tests/run_tests.py            # everything
    python tests/run_tests.py fast       # skip the slow CAD/geometry suites
    python tests/run_tests.py <module>   # one module, e.g. test_ring

Writes a machine-readable JSON result log next to the reports (see --json).
"""
from __future__ import annotations

import json
import os
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

FAST = ["test_standards", "test_stones", "test_physics", "test_spec_validation",
        "test_api_routes"]
SLOW = ["test_cad_kernel", "test_validate", "test_ring", "test_export", "test_manufacturing",
        "test_resize_family", "test_benchmarks"]
ALL = FAST + SLOW


def main(argv: list[str]) -> int:
    mode = argv[1] if len(argv) > 1 else "all"
    if mode == "fast":
        names = FAST
    elif mode == "all":
        names = [n for n in ALL if os.path.exists(os.path.join(HERE, n + ".py"))]
    else:
        names = [mode if mode.startswith("test_") else "test_" + mode]
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()
    for n in names:
        try:
            suite.addTests(loader.loadTestsFromName(f"tests.{n}"))
        except Exception as exc:
            print(f"!! could not load {n}: {exc}", file=sys.stderr)
            return 2
    t0 = time.time()
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    dt = time.time() - t0
    summary = {
        "modules": names, "tests": result.testsRun, "failures": len(result.failures),
        "errors": len(result.errors), "skipped": len(result.skipped),
        "duration_s": round(dt, 2), "ok": result.wasSuccessful(),
        "failed_tests": [t.id() for t, _ in result.failures + result.errors],
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    out = os.path.join(os.path.dirname(HERE), "tests", "last_run.json")
    with open(out, "w") as fh:
        json.dump(summary, fh, indent=2)
    print("\n" + json.dumps(summary, indent=2))
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
