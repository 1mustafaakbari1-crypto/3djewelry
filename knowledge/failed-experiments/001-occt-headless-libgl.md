# Failed Experiment 001: OpenCascade (`build123d` / `cadquery-ocp-novtk`) in Minimal Headless Linux Sandbox

**Date:** 2026-11-30  
**Agent:** `agent-01`  
**Status:** FAILED IN SANDBOX (Adapter Retained for Full-OS Environments)

## Objective
Evaluate `build123d 0.13.0` (`cadquery-ocp-novtk 8.0.1.1.0`) as the primary exact B-Rep NURBS CAD kernel for JewelForge Industrial.

## Observed Execution & Failure
1. Installed `build123d` into `.venv` via `pip install build123d`.
2. Disk usage of `.venv` expanded from **342 MB** to **1.1 GB** (+758 MB, largely `cadquery-ocp-novtk` 66.6 MB wheel unpacked + `threejs-materials` 89.8 MB wheel unpacked + transitive scientific dependencies).
3. Importing `build123d` immediately raised:
   ```
   File ".../OCP/__init__.py", line 1, in <module>
     from OCP.OCP import *
   ImportError: libGL.so.1: cannot open shared object file: No such file or directory
   ```
4. System inspection (`find /usr -name "libGL*"`) confirmed no Mesa/OpenGL shared libraries are installed in this minimal container, and outbound access to Debian `apt` repositories is restricted by the sandbox network policy.

## Engineering Conclusion & Action Taken
- Uninstalled `build123d` and its heavy transitive dependencies, restoring `.venv` to 375 MB (and keeping `.venv` excluded from Git and workspace snapshots).
- Selected **`manifold3d 3.5.5`** (1.3 MB wheel, zero OpenGL dependency, guaranteed 2-manifold exact-topology CSG) + **`shapely 2.2.0`** + **`trimesh 5.2.2`** + **`lib3mf 2.5.0`** as the verified primary kernel.
- Implemented an independent **ISO 10303-21 STEP AP214 (`FACETED_BREP` / `CLOSED_SHELL`)** exporter and parser in pure Python so STEP handoff works headlessly today (honestly labeled as faceted B-Rep rather than NURBS B-Rep), while preserving a clean `OCCTBRepAdapter` extension point for workstations/Docker images where `libgl1` and `build123d` are installed.
