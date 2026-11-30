# Shared Knowledge: Jewelry Photo Reconstruction & Optical Challenges (`agent-01`)

- **Reflective Metal Glare:** Polished gold/platinum mirrors the environment across camera angles, breaking SfM keypoint matching. Detect specular pixel saturation (`val > 0.94`, `sat < 0.14`) and warn users to capture under cross-polarized diffuse light.
- **Transparent Gemstones:** Diamonds/sapphires refract and disperse internal facets; never triangulate facets via raw photogrammetry—instantiate parametric Tolkowsky/step cuts into calibrated seats.
- **Provenance Discipline:** Always distinguish `OBSERVED`, `MEASURED`, `USER-SUPPLIED`, `INFERRED`, and `UNKNOWN`. Uncalibrated 2D photos cannot determine millimeter scale or rear/occluded geometry.
