# ADR-003 — What "image → 3D" means here, and what it does not

**Status: decided. This is the most important honesty boundary in the project.**

## The temptation

The brief asks for image → 3D reconstruction. A convincing demo is easy to fake:
take a photo, show a pre-made model, call it a reconstruction. That would violate
the project's first rule. So the boundary was drawn explicitly and is stated in
the API response, the UI and the report.

## Decision

The pipeline produces a **measured prior + a parametric model**, and labels every
field by provenance:

| output | provenance |
|---|---|
| silhouette bounding box, area, fill ratio, hole fraction, symmetry, principal axis | **MEASURED** on the segmented pixels |
| category (ring / pendant / chain / …) | **INFERRED** by a heuristic classifier with a stated confidence |
| stone candidates (bright low-saturation blobs) | **INFERRED**, explicitly *candidates* — a polished-metal highlight looks identical |
| absolute dimensions in mm | **UNKNOWN** unless the user supplies a scale reference or a ring size; then the ring size provides the diameter and the reference provides mm/px |
| anything facing away from the camera | **UNKNOWN** — filled by the parametric template, tagged INFERRED |

The model itself is built by `RingSpec`/`FiligreeSpec` from those numbers plus
documented defaults. The UI shows both the photo and the segmentation overlay, so
the user can see exactly what was detected.

## What was explicitly NOT built

* No learned depth model, no multi-view stereo, no neural segmentation. Those need
  model weights, and downloading weights was out of scope for a < 80 MB repo.
* No claim of "reconstruction" in the UI. The button says *Analyse image*, the
  result panel is titled *measured prior*, and the limitations are printed in the
  panel, not buried in a README.

## Evidence that it works on real input

The reference photograph (`/tmp/arena-coding-uploads/image-1.png`, a shop photo of
a Mughal-style ring on a purple/white background) is analysed in
`evidence/image_analysis_reference.json`:

* the object is segmented from a **two-colour background** (white card + purple
  mat) using CIELab distance to the border colour;
* the segmentation covers 34 % of the frame with 1 component kept;
* 44 bright stone-like regions are detected — correctly reported as candidates,
  because that gold is covered in specular highlights that look exactly like small
  stones in a single 2D image;
* the classifier says `necklace_or_chain` at 35 % confidence, which is **wrong**
  (it is a ring seen at an angle). That wrong answer is kept in the evidence file
  rather than hidden, and it is why the UI's category is a user-overridable field.

## Honest conclusion

On an oblique photograph of a busy, highly reflective object, this pipeline gives
a usable **bounding silhouette and a scale**, and nothing more. Calling it 3D
reconstruction would be false. It is a measurement front-end for a parametric
builder, and the report says exactly that.
