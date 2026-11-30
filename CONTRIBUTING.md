# Contributing to JewelForge Industrial

1. Every geometry generator must produce verifiable, watertight, outward-wound meshes (or document exact defects honestly).
2. Every physical formula, material property, and manufacturing limit must cite its source or carry an `APPROXIMATE` / `UNVERIFIED` label.
3. All exported files (STL, OBJ, GLB, 3MF, STEP) must pass independent reload validation before being reported as valid.
4. No UI control may simulate success or return hardcoded mock metrics.
5. Keep repository commits free of `node_modules/`, `.venv/`, build artifacts, and large unreferenced binaries.
