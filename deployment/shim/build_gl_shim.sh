#!/usr/bin/env bash
# Build the headless link shims required to import cadquery-ocp (OCP) + VTK in
# containers that have no libGL / libXrender / GPU / X11.
#
# WHY: cadquery-ocp links libTKOpenGl -> libGL.so.1, and its VTK dependency links
# libXrender.so.1. Both wheels ship with DT_RUNPATH entries pointing at their own
# bundled lib dirs, so the loader looks there FIRST. We therefore (a) generate
# stub libraries that export the exact undefined symbols, and (b) copy them into
#  cadquery_ocp.libs/ and vtk.libs/ next to the real libraries.
#
# IMPORTANT: these stubs are NOT OpenGL/XRender implementations. Jewelforge never
# uses the OCCT AIS/V3d rendering stack or VTK rendering: all visualisation is
# three.js in the browser from tessellated triangle meshes. If any code path
# actually *called* into these stubs nothing would be drawn - by design.
#
# Usage: bash deployment/shim/build_gl_shim.sh
set -eu
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
SP="$REPO/.venv/lib/python3.11/site-packages"

python3 - "$HERE" "$SP" <<'PY'
import glob, os, re, subprocess, sys
here, sp = sys.argv[1], sys.argv[2]
libdirs = [d for d in (f"{sp}/vtk.libs", f"{sp}/vtkmodules", f"{sp}/cadquery_ocp.libs")
           if os.path.isdir(d)]
if not libdirs:
    print("error: no OCP/VTK library directories found (is the venv installed?)", file=sys.stderr)
    sys.exit(1)
undef = set()
for d in libdirs:
    for lib in glob.glob(d + "/*.so*"):
        out = subprocess.run(["nm", "-D", "--undefined-only", lib],
                             capture_output=True, text=True).stdout
        for line in out.splitlines():
            parts = line.split()
            if len(parts) == 2:
                undef.add(parts[1])

groups = {
    "libGL.so.1": lambda s: re.match(r"^(gl[A-Z]|glX|glx)", s),
    "libXrender.so.1": lambda s: s.startswith(("XRender", "Xft", "Xaw")),
    "libGLX.so.0": lambda s: re.match(r"^(glX|glx)", s),
}
targets = [f"{sp}/cadquery_ocp.libs"]
if os.path.isdir(f"{sp}/vtk.libs"):
    targets.append(f"{sp}/vtk.libs")
if os.path.isdir(f"{sp}/vtkmodules"):
    targets.append(f"{sp}/vtkmodules")

for soname, pred in groups.items():
    syms = sorted(s for s in undef if pred(s))
    if not syms:
        continue
    src = os.path.join(here, "_" + soname.replace(".", "_") + ".c")
    with open(src, "w") as f:
        f.write("/* AUTO-GENERATED empty link stubs. NOT a rendering implementation.\n"
                " * Exists only so that headless dynamic loading of OCCT/VTK succeeds. */\n"
                "#include <stddef.h>\n")
        for s in syms:
            f.write(f"void* {s}(void){{return NULL;}}\n")
    out = os.path.join(here, soname)
    subprocess.run(["gcc", "-shared", "-fPIC", "-O0", f"-Wl,-soname,{soname}",
                    "-o", out, src], check=True)
    for t in targets:
        subprocess.run(["cp", out, os.path.join(t, soname)], check=True)
    print(f"built {soname} ({len(syms)} stubs) -> {', '.join(os.path.basename(t) for t in targets)}")
PY
