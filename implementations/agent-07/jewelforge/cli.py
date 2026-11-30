"""Command line interface for JEWELFORGE INDUSTRIAL."""
from __future__ import annotations

import argparse
import json
import sys


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="jewelforge", description="JEWELFORGE INDUSTRIAL")
    parser.add_argument("--version", action="store_true", help="print version and capabilities")
    sub = parser.add_subparsers(dest="cmd")
    sub.add_parser("selftest", help="run kernel self-test")
    sub.add_parser("serve", help="run the web application")
    sub.add_parser("benchmarks", help="run the benchmark suite")
    t = sub.add_parser("test", help="run the unit/integration test suite")
    t.add_argument("-p", "--pattern", default="test_*.py", help="test file pattern")
    t.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)
    if args.version or args.cmd is None:
        from .config import VERSION, capability_report
        print(f"JEWELFORGE INDUSTRIAL {VERSION}")
        print(json.dumps(capability_report(), indent=2))
        return 0
    if args.cmd == "selftest":
        from .occt_kernel import kernel_selftest
        print(json.dumps(kernel_selftest(), indent=2))
        return 0
    if args.cmd == "serve":
        from .api.server import run
        return run()
    if args.cmd == "benchmarks":
        from .benchmarks import run_all
        return run_all()
    if args.cmd == "test":
        import unittest
        from pathlib import Path
        here = Path(__file__).resolve().parents[1]
        suite = unittest.defaultTestLoader.discover(str(here / "tests"),
                                                    pattern=args.pattern)
        verbosity = 2 if args.verbose else 1
        result = unittest.TextTestRunner(verbosity=verbosity).run(suite)
        return 0 if result.wasSuccessful() else 1
    return 1
