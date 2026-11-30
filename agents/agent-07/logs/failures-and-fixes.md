# Failures found by running the system (agent-07)

Each entry is a defect that the tooling caught, the evidence, and the fix. This
file exists because a system that reports no failures during development is
almost certainly not measuring anything.

## 1. CadQuery unusable (ABI mismatch)
`ImportError: cannot import name 'TColgp_HArray1OfPnt' from 'OCP.TColgp'`.
CadQuery 2.5 needs OCP 7.7/7.8; only the 8.0.1 wheel installs here.
**Fix:** talk to OCP directly through `jewelforge/occt_kernel.py`.

## 2. OCCT produces a "valid" zero-volume solid
Revolving a closed (r,z) profile about an axis that is not normal to the profile
plane returned a shape that `BRepCheck_Analyzer` called valid but whose volume was
0.0 mm³. Surface area was also inconsistent.
**Fix:** profile convention (r, z) with a +Z revolution axis; asserted by the
kernel self-test (volume must equal π(R²−r²)h within 1e-9 relative).

## 3. Gemstone meshes were open shells
The first facet generator omitted the girdle band: the crown cap and pavilion
cone were separate, both closed, giving `components=2`, `watertight=False`, and a
volume 5× too small (11.1 mm³ instead of ~57 mm³ for a 6.5 mm stone).
**Fix:** stitch the girdle band between the two girdle rings, orient all caps
consistently (lower ring → upper ring ordering), and assert `euler_number == 2`
and `components == 1` in the benchmark.

## 4. Azimuth-ordered stitching broke on pear/marquise/heart
Winding rings by polar angle assumes a star-shaped outline; a marquise is not
star-shaped, producing hundreds of self-intersections (euler 512).
**Fix:** all rings are generated from the same outline, so indices correspond:
index-based quad stitching. All 12 cuts are now watertight with euler 2.

## 5. Seat cuts were computed and then thrown away
`build_ring` applied the seat/engraving cuts and then called `fuse_metal()` again,
replacing the cut solid with a fresh uncut union. The report showed
`seat_cuts: None` and `removed_mm3` was absent — the giveaway was that a cone seat
removed exactly 0 mm³.
**Fix:** fuse first, cut second. Now a pavé ring removes 7.25 mm³ and a groove
removes 10.45 mm³.

## 6. A QC limit that rejected valid geometry
`model_scale` required the largest bounding dimension ≥ 1 mm. A 1.0 mm pavé stone
is valid geometry, so eight correct components were reported as blocking failures.
**Fix:** band is now 0.25–300 mm, with the purpose of the check documented (catch
unit errors, not small parts). Found by the F2 repair-loop benchmark.

## 7. Domed and D-shape profiles were geometrically wrong
Three independent methods disagreed: Pappus 78.0 mm³, OCCT 78.0 mm³, mesh 78.0 mm³
for "domed" — all three *agreed* but the profile area (1.222 mm²) was obviously
too small for a 2.2 × 1.7 mm section. The profile loop was self-intersecting.
**Fix:** rebuild both profiles as proper arcs; area 3.268 mm², all three methods
still agree (193.15 / 193.15 / 193.13 mm³). Lesson: agreement between methods does
not prove correctness; the analytic sanity bound does.

## 8. Real design failure surfaced by QC (kept in the results)
A pavé ring with 8 spherical seats on a 1.7 mm band fails the 0.4 mm wall floor
(p05 0.31 mm, minimum 0.02 mm). The corrected design (2.4 mm band, 1.0 mm stones)
passes at p05 0.58 mm. Both states are recorded in benchmark F2 — the failure is
part of the deliverable.

## 9. Wrong payload silently built a default ring
`POST /api/projects/{pid}/model` with `{"spec": {"ring_spec": {...}}}` (the exact
shape `/analyse` returns) returned **HTTP 200** and a 3.3918 g, 1.0 ct solitaire —
the defaults — although the request described the 0.5 ct analysed design.
Cause: `RingSpec.from_dict()` dropped unknown keys, so a wrongly-shaped payload
became a valid request for a default ring.

**Fix:** `from_dict(..., strict=True)` now raises a 422 listing the unknown keys
and the valid parameters, accepts the documented aliases (`gem`, `metal`, `cut`,
`size`, `stone_mm`) and unwraps a `{"ring_spec": ...}` payload. Two API tests pin
both behaviours. Lesson: a defaults-dropping parser is a silent-failure generator;
"200 OK" is only evidence if the response is compared with the request.
