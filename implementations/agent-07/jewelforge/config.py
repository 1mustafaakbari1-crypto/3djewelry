"""JEWELFORGE INDUSTRIAL - runtime configuration and capability detection.

All geometry work happens in millimetres and grams. Every module must use these
units; conversion happens only at UI/API boundaries (see units.py).
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

VERSION = "1.0.0-round1"
AGENT_ID = os.environ.get("JEWELFORGE_AGENT_ID", "agent-07")
UNITS = "mm"

PKG_ROOT = Path(__file__).resolve().parent
IMPL_ROOT = PKG_ROOT.parent                      # implementations/agent-07
REPO_ROOT = IMPL_ROOT.parent.parent              # repository root
WEB_ROOT = IMPL_ROOT / "web"
RUNTIME_ROOT = Path(os.environ.get("JEWELFORGE_RUNTIME", IMPL_ROOT / ".runtime"))
PROJECTS_ROOT = Path(os.environ.get("JEWELFORGE_PROJECTS", RUNTIME_ROOT / "projects"))
ARTIFACT_ROOT = IMPL_ROOT / "artifacts"
GL_STUB_DIR = RUNTIME_ROOT / "glstub"

for _p in (RUNTIME_ROOT, PROJECTS_ROOT, ARTIFACT_ROOT):
    _p.mkdir(parents=True, exist_ok=True)


# --------------------------------------------------------------------------
# Headless OCCT support
# --------------------------------------------------------------------------
# The OCCT Python wheel ships OpenGL-linked toolkits even when only the
# non-visual toolkit (TKTopAlgo/TKPrim/BRep) is used. In a container without
# libGL the import fails with "libGL.so.1: cannot open shared object file".
# We link the link-time requirement to an inert stub library so the *solid
# modelling* toolkits load. No rendering call is ever made through it.
def _ocp_lib_dirs() -> list[Path]:
    """Locate the OCCT shared-library directories shipped with the OCP wheel."""
    dirs: list[Path] = []
    for entry in sys.path:
        base = Path(entry)
        if not base.is_dir():
            continue
        dirs.extend(sorted(base.glob("cadquery_ocp*.libs")))
        for cand in base.glob("OCP"):
            if cand.is_dir():
                dirs.append(cand)
    return dirs


def _needed_gl_symbols() -> list[str]:
    """Collect the GL entry points OCCT references at load time (via nm)."""
    nm = shutil.which("nm")
    if nm is None:
        return []
    libs: list[Path] = []
    for d in _ocp_lib_dirs():
        libs.extend(sorted(d.glob("*.so*")))
    if not libs:
        return []
    syms: set[str] = set()
    try:
        proc = subprocess.run([nm, "-D", "--undefined-only", *[str(x) for x in libs[:400]]],
                              capture_output=True, text=True, timeout=180)
        for line in proc.stdout.splitlines():
            parts = line.split()
            sym = parts[-1] if parts else ""
            if sym.startswith(("gl", "wgl", "glX", "egl", "GL")):
                syms.add(sym)
    except Exception:
        return []
    return sorted(syms)


_STUB_HEADER = """/* JEWELFORGE headless libGL stub - no rendering is ever performed.
   OCCT 8 links its visualisation toolkits against libGL even when only the
   solid-modelling toolkits are used, and GL symbols are resolved at load time.
   This inert library satisfies those references so B-rep modelling works in a
   headless container without X11/GLX. */
#include <stddef.h>
"""


def ensure_headless_gl_stub(force: bool = False) -> Path | None:
    """Build (once) the inert libGL.so.1 stub exporting the symbols OCCT wants."""
    stub = GL_STUB_DIR / "libGL.so.1"
    marker = GL_STUB_DIR / "symbols.txt"
    gcc = shutil.which("gcc") or shutil.which("cc")
    if gcc is None:
        return None
    if stub.exists() and marker.exists() and not force:
        return GL_STUB_DIR
    GL_STUB_DIR.mkdir(parents=True, exist_ok=True)
    syms = _needed_gl_symbols()
    body = [_STUB_HEADER] + [f"void {s}(void) {{}}" for s in syms]
    src = GL_STUB_DIR / "glstub.c"
    src.write_text("\n".join(body) + "\n")
    marker.write_text("\n".join(syms))
    try:
        subprocess.run([gcc, "-shared", "-fPIC", "-Wl,-soname,libGL.so.1", "-o", str(stub), str(src)],
                       check=True, capture_output=True)
    except Exception:
        return None
    return GL_STUB_DIR


def _try_import_ocp() -> tuple[bool, str]:
    """Attempt to import OCCT; build + probe with the headless GL stub if needed."""
    try:
        import OCP  # noqa: F401
        return True, f"OCP {OCP.__version__} importable"
    except Exception as exc:  # pragma: no cover - environment dependent
        first_error = str(exc)
    stub_dir = ensure_headless_gl_stub()
    if stub_dir is None:
        return False, first_error
    probe = subprocess.run(
        [sys.executable, "-c", "import OCP; print(OCP.__version__)"],
        env={**os.environ, "LD_LIBRARY_PATH": f"{stub_dir}:{os.environ.get('LD_LIBRARY_PATH','')}"},
        capture_output=True, text=True,
    )
    if probe.returncode == 0:
        return True, (f"OCP {probe.stdout.strip()} importable with headless GL stub "
                      f"({stub_dir}) - launch via bin/jewelforge so the stub is on the loader path")
    tail = probe.stderr.strip().splitlines()[-1] if probe.stderr else first_error
    return False, f"{first_error} | stub probe: {tail}"


OCP_AVAILABLE, OCP_STATUS = _try_import_ocp()

CAPABILITIES = {
    "agent_id": AGENT_ID,
    "version": VERSION,
    "units": UNITS,
    "occt_brep": OCP_AVAILABLE,
    "occt_status": OCP_STATUS,
    "mesh_kernel": "numpy analytic builders (always available)",
    "mesh_boolean": None,
}

try:  # manifold3d gives robust mesh CSG + a second opinion on manifoldness
    import manifold3d  # noqa: F401

    CAPABILITIES["mesh_boolean"] = "manifold3d"
except Exception:
    pass

try:
    import trimesh  # noqa: F401

    CAPABILITIES["trimesh"] = True
except Exception:
    CAPABILITIES["trimesh"] = False


def capability_report() -> dict:
    return dict(CAPABILITIES)
