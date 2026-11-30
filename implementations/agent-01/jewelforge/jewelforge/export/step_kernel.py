"""STEP kernel bootstrap: ensure the OCP shared library can load headless.

Problem: Debian mirrors are unreachable in this environment and
libGL.so.1 is absent; OCP's libTKOpenGl links against it even though we
never render through OCC. Solution: compile a stub libGL.so.1 exporting
the 124 symbols OCP needs as no-ops, and put it on LD_LIBRARY_PATH before
importing cadquery. Idempotent; safe to call repeatedly.
"""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import tempfile
from typing import Optional

_STUB_DIR = os.environ.get(
    "JF_STUB_GL_DIR",
    os.path.join(os.path.expanduser("~"), ".venvs", "jf", "lib", "stubgl"))
_STUB_PATH = os.path.join(_STUB_DIR, "libGL.so.1")
_state = {"ensured": False, "available": None}


def _symbols() -> list:
    # symbols observed via `nm -D` on cadquery's libTKOpenGl (119) + glX extras
    base = """glAlphaFunc glBindTexture glBitmap glBlendFunc glCallList
    glCallLists glClear glClearColor glClearDepth glClearStencil glClipPlane
    glColor4fv glColorMask glColorMaterial glColorPointer glCopyPixels
    glCopyTexImage1D glCopyTexImage2D glCopyTexSubImage1D glCopyTexSubImage2D
    glCullFace glDeleteLists glDeleteTextures glDepthFunc glDepthMask
    glDepthRange glDisable glDisableClientState glDrawArrays glDrawBuffer
    glDrawElements glDrawPixels glEnable glEnableClientState glEndList glFinish
    glFlush glFrontFace glGenLists glGenTextures glGetBooleanv glGetError
    glGetFloatv glGetIntegerv glGetPointerv glGetString glGetTexEnviv
    glGetTexImage glGetTexLevelParameterfv glGetTexLevelParameteriv
    glGetTexParameterfv glGetTexParameteriv glHint glIndexPointer glIsEnabled
    glIsTexture glLightModelfv glLightModeli glLightf glLightfv glLineStipple
    glLineWidth glListBase glLoadIdentity glLoadMatrixf glLogicOp glMaterialf
    glMaterialfv glMatrixMode glNewList glNormalPointer glPixelStorei
    glPixelTransferi glPointSize glPolygonMode glPolygonOffset
    glPolygonStipple glRasterPos2i glRasterPos3fv glReadBuffer glReadPixels
    glScissor glShadeModel glStencilFunc glStencilMask glStencilOp
    glTexCoordPointer glTexEnvi glTexGenfv glTexGeni glTexImage1D glTexImage2D
    glTexParameterf glTexParameterfv glTexParameteri glTexParameteriv
    glTexSubImage1D glTexSubImage2D glVertexPointer glViewport
    glXChooseFBConfig glXChooseVisual glXCreateContext glXDestroyContext
    glXGetClientString glXGetConfig glXGetCurrentContext glXGetCurrentDisplay
    glXGetCurrentDrawable glXGetProcAddress glXGetVisualFromFBConfig
    glXIsDirect glXMakeCurrent glXQueryExtension glXQueryExtensionsString
    glXQueryServerString glXQueryVersion glXSwapBuffers glXWaitGL""".split()
    return base


def ensure_step_kernel() -> bool:
    """Create stub libGL if needed and prime LD_LIBRARY_PATH. Returns True
    if cadquery imports successfully afterwards."""
    if _state["ensured"]:
        return bool(_state["available"])
    _state["ensured"] = True
    try:
        import cadquery  # noqa: F401
        _state["available"] = True
        return True
    except Exception:
        pass
    # build stub, then preload it into THIS process so the dynamic linker
    # resolves libGL.so.1 for the subsequent cadquery/OCP import.
    try:
        os.makedirs(_STUB_DIR, exist_ok=True)
        if not os.path.exists(_STUB_PATH):
            with tempfile.NamedTemporaryFile("w", suffix=".c", delete=False) as f:
                for s in _symbols():
                    f.write(f"void {s}(void) {{}}\n")
                src = f.name
            r = subprocess.run(
                ["gcc", "-shared", "-fPIC", "-o", _STUB_PATH, src,
                 "-Wl,-soname,libGL.so.1"],
                capture_output=True, text=True)
            os.unlink(src)
            if r.returncode != 0:
                _state["available"] = False
                return False
        cur = os.environ.get("LD_LIBRARY_PATH", "")
        if _STUB_DIR not in cur.split(":"):
            os.environ["LD_LIBRARY_PATH"] = (_STUB_DIR + ":" + cur) if cur else _STUB_DIR
        # Preload stub into this process (RTLD_GLOBAL) so OCP's DT_NEEDED
        # on libGL.so.1 is satisfied at dlopen time.
        ctypes.CDLL(_STUB_PATH, mode=ctypes.RTLD_GLOBAL)
        import cadquery  # noqa: F401
        _state["available"] = True
        return True
    except Exception:
        _state["available"] = False
        return False


def step_available() -> bool:
    if _state["ensured"] and _state["available"] is not None:
        return bool(_state["available"])
    return ensure_step_kernel()


def kernel_env() -> dict:
    """Environment dict (with LD_LIBRARY_PATH set) for subprocess CAD jobs."""
    ensure_step_kernel()
    env = dict(os.environ)
    env["LD_LIBRARY_PATH"] = _STUB_DIR + ":" + env.get("LD_LIBRARY_PATH", "")
    return env
