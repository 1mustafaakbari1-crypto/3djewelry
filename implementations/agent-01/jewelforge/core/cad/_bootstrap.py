"""Headless bootstrap for the OpenCascade (OCP) Python bindings.

CONTEXT / WHY THIS FILE EXISTS
------------------------------
The `cadquery-ocp` wheel links `libTKOpenGl` against `libGL.so.1`. In this
container there is no libGL and no GPU/X11, so `import OCP` fails with
`ImportError: libGL.so.1: cannot open shared object file`.

We never use OpenCascade's *rendering* (AIS/V3d/OpenGl) code path: all
visualisation is done in the browser via three.js from tessellated meshes.
Only modelling/kernel modules (BRep*, GC*, TKBool, TKSTEP, TKMesh...) are used.

Therefore we provide a tiny shim shared object that exports the ~119 `gl*`
symbols that `libTKOpenGl` requires at load time (as empty stubs). Preloading it
with RTLD_GLOBAL satisfies the dynamic linker so the kernel imports cleanly.

This shim is NOT an OpenGL implementation. If any code actually tried to *call*
through it, rendering would silently produce nothing - which is why the viewer
is decoupled and the API never touches AIS/V3d.

The shim is built at first use from the symbol list in `deployment/shim/`
(see build_gl_shim.sh) and is cached. If the shim cannot be produced, the CAD
backend degrades to "unavailable" and the API reports that honestly instead of
pretending solids exist.
"""
from __future__ import annotations

import ctypes
import os
import subprocess
import sys
from pathlib import Path

_SHIM_CACHE: dict[str, object] = {}
_REPO_ROOT = Path(__file__).resolve().parents[4]
_SHIM_DIR = _REPO_ROOT / "deployment" / "shim"
_SHIM_SO = _SHIM_DIR / "libGL.so.1"


def _ensure_shim() -> Path | None:
    """Return path to libGL shim, building it if a compiler is available."""
    if _SHIM_SO.exists():
        return _SHIM_SO
    builder = _SHIM_DIR / "build_gl_shim.sh"
    if not builder.exists():
        return None
    try:
        subprocess.run(["bash", str(builder)], check=True, timeout=120,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        return None
    return _SHIM_SO if _SHIM_SO.exists() else None


def load_ocp():
    """Import and return the OCP top-level module, or raise RuntimeError."""
    if "ocp" in _SHIM_CACHE:
        got = _SHIM_CACHE["ocp"]
        if isinstance(got, Exception):
            raise got
        return got
    import importlib

    try:
        try:
            import OCP  # noqa: F401  (already importable, nothing to do)
        except ImportError as first_err:
            shim = _ensure_shim()
            if shim is None:
                raise RuntimeError(
                    "OpenCascade (OCP) is not importable and the headless GL "
                    f"shim is unavailable: {first_err}"
                ) from first_err
            # ctypes.CDLL uses dlopen, which does NOT resolve the wheel's
            # DT_NEEDED entries (libTKOpenGl -> libGL.so.1) via DT_RPATH.
            # Prepending the shim directory to LD_LIBRARY_PATH *before* the
            # first OCP import makes the loader find it. This must happen
            # before OCP is imported for the very first time.
            shim_dir = str(shim.parent)
            ld_path = os.environ.get("LD_LIBRARY_PATH", "")
            parts = [p for p in ld_path.split(":") if p]
            if shim_dir not in parts:
                os.environ["LD_LIBRARY_PATH"] = ":".join([shim_dir] + parts)
            # Make the shim globally available for already-loaded objects too.
            ctypes.CDLL(str(shim), mode=ctypes.RTLD_GLOBAL)
            if "OCP" in sys.modules:  # failed partial import: purge and retry
                for name in [m for m in sys.modules if m == "OCP" or m.startswith("OCP.")]:
                    del sys.modules[name]
            importlib.invalidate_caches()
            import OCP  # noqa: F401
        import OCP as _ocp
        _SHIM_CACHE["ocp"] = _ocp
        return _ocp
    except Exception as exc:  # pragma: no cover - environment dependent
        _SHIM_CACHE["ocp"] = exc
        raise RuntimeError(f"OpenCascade unavailable: {exc}") from exc


def ocp_available() -> bool:
    try:
        load_ocp()
        return True
    except Exception:
        return False


if __name__ == "__main__":  # manual probe: python -m jewelforge.core.cad._bootstrap
    load_ocp()
    print("OCP import OK; python", sys.version.split()[0], "prefix", os.path.dirname(sys.executable))
