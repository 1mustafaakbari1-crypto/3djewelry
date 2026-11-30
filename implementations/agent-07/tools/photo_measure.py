#!/usr/bin/env python3
"""CLI wrapper around jewelforge.reconstruction.bell.measure (kept for scripts)."""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from jewelforge.reconstruction.bell import measure, gold_mask, largest  # noqa: F401

if __name__ == "__main__":
    src = sys.argv[1] if len(sys.argv) > 1 else "/tmp/arena-coding-uploads/image-1.png"
    print(json.dumps(measure(src), indent=2))
