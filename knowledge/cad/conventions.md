# CAD conventions (shared knowledge)

## Units and axes
- Millimetres, grams, degrees. No unit conversion inside geometry code.
- Ring axis = `+Z`. Band occupies the XY plane, stone projects toward `+Y`.
- Profile of a revolved solid is given as `(r, z)` points with **r ≥ 0**, revolved
  about `+Z`. OCCT silently returns an invalid or zero-volume solid if the axis is
  not normal to the profile plane — assert the volume after every revolve.
- STL/3MF/STEP are written in the **display orientation**. A presentation rotation
  to a camera-friendly pose is applied by the viewer, never baked into
  manufacturing files.

## Metal-only exports
Stones are set after casting/printing. Physical deliverables contain metal only.
A separate `*_full_with_stones` file exists for visualisation and is labelled.

## Tessellation
- Linear deflection 0.03 mm for QC and export of curved surfaces, 0.08 mm for
  viewer previews. Record the deflection with the artefact.
- Compare B-rep volume and tessellation volume; a >0.5 % gap means the mesh is
  too coarse for a volume-based judgement (mass, castability).

## Booleans
- Fuse the cutters, then subtract once. Sequential cuts on 8+ tools are slow and
  can leave sliver faces.
- Cap repetitive detail (e.g. milgrain beads) and state the cap in metadata.
- Validate after every boolean (`BRepCheck_Analyzer`) and record the removed
  volume: a cut that removes 0 mm³ means the tool missed the body.

## Resizing
- Parametric resize rebuilds the ring with a new inner radius. Never scale the
  solid: prongs, stones and wall thicknesses must stay in their engineering range.
- Ring size → inner circumference is the standard quantity (ISO 8653).
- Report which parameters changed and which were preserved (stone width, prong
  count, band profile).
