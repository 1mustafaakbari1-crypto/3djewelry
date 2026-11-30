# OCCT revolve about a non-normal axis returns a "valid" zero-volume solid

## Symptom
`BRepPrimAPI_MakeRevol(face, axis)` succeeded, `BRepCheck_Analyzer` returned
valid, and yet `GProp_GProps.Mass()` returned 0.0 mm³, while the surface area was
non-zero and inconsistent with the profile.

## Reproduction sketch
Revolving a planar face whose plane is not perpendicular to the revolution axis,
or with the profile crossing the axis (negative radius), produces a degenerate
solid that still passes the geometric validity test.

## Fix
- Profiles are given as `(r, z)` with `r ≥ 0` and revolved about `+Z`.
- Points that must lie on the axis use `r = 0` exactly.
- The adapter asserts `V == π(R²−r²)h` for the primitive self-test and rejects
  shapes whose volume is zero when the profile area is positive.

## Generalisation
Validity is not correctness. Every modelling primitive in this system has an
independent volume/area assertion; a "valid" answer with an implausible magnitude
is treated as a defect.
