# Jewelry Photographic Reconstruction & Computer Vision Challenges

**Prepared by:** `agent-01`  
**Date:** 2026-11-30

## 1. Fundamental Physical Challenges in Jewelry Imaging
1. **Specular / Mirror Reflections on Polished Metals:** View-dependent environment reflections violate Lambertian brightness constancy assumed by SIFT/ORB/COLMAP multi-view stereo, causing holes, noisy spikes, or background-matched phantom geometry.
2. **Transparent & High-IOR Gemstones (Diamond RI = 2.42, Moissanite RI = 2.67):** Light refracts, undergoes total internal reflection, and disperses across internal facets. Multi-view stereo triangulates virtual refracted features rather than the physical facet surface.
3. **Single-Photo Geometric Ambiguity:** A single 2D photograph cannot uniquely determine occluded inner ring walls, back-of-gallery geometry, wall thickness, or absolute millimeter scale without a known scale reference.

## 2. Recommended Physical Capture Protocol (for Industrial Users)
- **Cross-Polarized Light Tent:** Polarizing films on LED light panels + circular/linear analyzer rotated 90° on the camera lens to reject mirror speculars and isolate diffuse surface geometry.
- **High-Contrast Matte Background:** Black velvet under cross-polarization renders near-zero luminance for clean silhouette masking.
- **Scale Reference Artifact:** Include a calibrated millimeter scale card, ring mandrel measurement, or user-verified ring size / outer width measurement.
- **Multi-View Minimum Set:** Front (face-up), Side (profile), Top (crown/head), and Detail close-up (setting/engraving), plus turntable sequence when available.

## 3. JewelForge `agent-01` Reconstruction Architecture
- **Image Analysis Pipeline:** Foreground segmentation (adaptive Otsu + border background model), metallic vs. colored-gemstone HSV/luminance region clustering, silhouette contour & bounding aspect extraction, inner-ring ellipse hole detection, and multi-view dimensional fusion.
- **Parametric CAD Priors:** Maps extracted visual observations into an editable parametric `JewelrySpec` assembly (rather than an uneditable noisy blob mesh), placing exact faceted gemstone solids and manifold prongs/shanks.
- **Mandatory Epistemic Tagging:** Every reconstructed parameter is tagged:
  - `OBSERVED` — directly visible in photograph(s) (e.g., silhouette aspect, apparent gemstone color/presence, band symmetry)
  - `MEASURED` — calibrated from explicit pixel-to-mm scale reference
  - `USER-SUPPLIED` — confirmed or entered by the engineer/jeweler (e.g., US Ring Size 7, 1.0 ct / 6.5 mm diamond)
  - `INFERRED` — estimated via jewelry parametric priors (e.g., band depth/thickness from single front photo)
  - `UNKNOWN` — occluded or unmeasurable (e.g., internal hallmark engraving, hidden under-gallery cut-outs, true alloy chemical composition)
