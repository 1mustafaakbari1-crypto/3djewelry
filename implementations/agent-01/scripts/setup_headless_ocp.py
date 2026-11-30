#!/usr/bin/env python3
"""Self-healing bootstrap for OpenCascade (cadquery-ocp-novtk) on headless Linux containers.

Diagnosis:
    `cadquery-ocp-novtk` bundles `libTKOpenGl-*.so`, which links `libGL.so.1` via DT_NEEDED
    even when B-Rep / NURBS / STEP workflows never invoke OpenGL contexts. On minimal
    headless containers without X11/Mesa `libGL.so.1`, importing `OCP` or `build123d`
    raises `ImportError: libGL.so.1: cannot open shared object file`.

Resolution:
    Inspects undefined `gl*`/`glX*`/`egl*` symbols in `libTKOpenGl` and compiles a minimal
    shared object `libGL.so.1` directly into `cadquery_ocp_novtk.libs/` (which is already on
    `OCP`'s ELF `$ORIGIN` RPATH), requiring zero root privileges.
"""
from __future__ import annotations

import glob
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def ensure_headless_ocp() -> dict[str, str | bool]:
    try:
        import OCP  # noqa: F401
        return {"status": "already_working", "patched": False}
    except ImportError as exc:
        if "libGL.so.1" not in str(exc):
            raise

    site_dirs = [Path(p) for p in sys.path if "site-packages" in p and Path(p).is_dir()]
    libs_dir = None
    for sd in site_dirs:
        cand = sd / "cadquery_ocp_novtk.libs"
        if cand.is_dir():
            libs_dir = cand
            break
    if libs_dir is None:
        return {"status": "cadquery_ocp_novtk_not_found", "patched": False}

    tk_opengl = glob.glob(str(libs_dir / "libTKOpenGl*.so*"))
    if not tk_opengl:
        return {"status": "libTKOpenGl_not_found", "patched": False}

    nm_out = subprocess.check_output(
        ["nm", "-D", "--undefined-only", tk_opengl[0]], text=True
    )
    syms: set[str] = set()
    for line in nm_out.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0] == "U" and parts[1].startswith(("gl", "glX", "egl")):
            syms.add(parts[1])

    target_so = libs_dir / "libGL.so.1"
    with tempfile.NamedTemporaryFile("w", suffix=".c", delete=False) as tmp_c:
        for s in sorted(syms):
            tmp_c.write(f"void* {s}(void) {{ return 0; }}\n")
        c_path = tmp_c.name

    try:
        subprocess.check_call(
            [
                "gcc",
                "-shared",
                "-fPIC",
                c_path,
                "-Wl,-soname,libGL.so.1",
                "-o",
                str(target_so),
            ]
        )
    finally:
        if os.path.exists(c_path):
            os.remove(c_path)

    import OCP  # noqa: F401
    return {
        "status": "patched_and_verified",
        "patched": True,
        "symbol_count": str(len(syms)),
        "target": str(target_so),
    }


if __name__ == "__main__":
    print(ensure_headless_ocp())
