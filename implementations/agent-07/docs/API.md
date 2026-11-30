# HTTP API (30 routes)

Base URL when served locally: `http://localhost:8000`. The web app is mounted at
`/`, so the API and the UI share an origin (no CORS, no absolute URLs in JS).

## Catalogue and health
| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | version, capabilities, OCCT availability, kernel self-test |
| GET | `/api/materials` | 17 metals, 13 gemstones, 5 finishes with sources |
| GET | `/api/gems/cuts` | 12 cut specifications (angles, proportions, confidence) |
| GET | `/api/sizes/reference` | ISO/US/UK table check with max error |
| GET | `/api/sizes/family?system=us&start=4&count=8` | size table |
| GET | `/api/gem/size-for-carat?carat=1.0&cut=round_brilliant` | inverse solver |
| GET | `/api/manufacturing/profiles` | 5 process profiles with limits + sources |

## Project lifecycle
| Method | Path | Body / notes |
|---|---|---|
| GET/POST | `/api/projects` | create: `{name, description}` |
| GET | `/api/projects/{pid}` | metadata, versions, history |
| POST | `/api/projects/{pid}/images` | multipart image upload (kept private, never published) |
| POST | `/api/projects/{pid}/analyse` | reconstruction from uploaded image(s) + optional scale |
| POST | `/api/projects/{pid}/model` | `{spec: RingSpec}` → new version |
| POST | `/api/projects/{pid}/resize` | `{version, size_system, size_value}` |
| POST | `/api/projects/{pid}/family` | `{version, system, values[]}` |
| POST | `/api/projects/{pid}/validate` | `{version, min_wall_mm}` → QC report |
| POST | `/api/projects/{pid}/repair` | `{version}` → repaired copy + revalidation |
| POST | `/api/projects/{pid}/manufacture` | `{version, profile}` → per-rule verdict |
| POST | `/api/projects/{pid}/physics` | `{version}` → mass/screening/thermal/casting |
| POST | `/api/projects/{pid}/export` | `{version, formats[]}` → manifest + verification |
| GET | `/api/projects/{pid}/report/{version}` | stored reports |
| GET | `/api/projects/{pid}/file/{version}/{name}` | download one artefact |
| GET | `/api/projects/{pid}/package/{version}` | zip of the whole version |
| GET | `/api/projects/{pid}/compare/{a}/{b}` | spec + mass deltas, parameter changes |
| GET | `/api/projects/{pid}/glb/{version}` | GLB for the three.js viewer |
| GET | `/api/benchmarks/run` | run the benchmark suite (slow; dev only) |

## Conventions
- Errors are HTTP 4xx/5xx with `{"detail": ...}`; a build failure returns the
  exception and the last part of the traceback instead of an empty result.
- Every list/measurement carries `measured`, `limit`, `units`, `detail`, and
  manufacturing rows also carry `limit_source`.
- Build payloads accept the documented aliases `gem`→`gem_id`, `metal`→`metal_id`,
  `cut`→`gem_cut`, `size`→`size_value`, `stone_mm`→`gem_width_mm`. Any *other*
  unknown key is a 422 with the list of valid parameters — a misspelt parameter
  must never silently build a default ring (that bug was found by the API test).
  The `{"ring_spec": {...}}` shape returned by `/analyse` is accepted directly.
- `provenance` values: `MEASURED`, `OBSERVED`, `USER_SUPPLIED`, `INFERRED`,
  `UNKNOWN`; physics additionally uses `APPROXIMATE` / `NOT_IMPLEMENTED`.


## `POST /api/projects/{pid}/openwork`

Builds the pierced openwork veil family and stores it as a new version
(`kind: "openwork"`), fused into one printable solid.

```json
{
  "from_photo": true,
  "size_system": "us", "size_value": 7,
  "params": { "hole_columns": 20, "hole_bands": 7, "rib_width_mm": 0.55,
              "bell_wall_mm": 0.55, "mesh_quality": "standard" }
}
```

* `from_photo: true` reruns the measurement on the project's uploaded image and
  derives the bell height from the measured aspect ratio; the response carries a
  `derivation` block that separates `from_photograph` / `from_declared_assumption`
  / `computed` / `not_inferred`. With `from_photo: false` the `params` are used
  verbatim (validated by `OpenworkSpec`, unknown keys are a 422).
* `mesh_quality` is `draft` (120×54 cells), `standard` (168×76) or `fine` (210×96).
  Cell resolution no longer limits the opening edges — openings are cut by prisms —
  so quality affects only the barrel's curvature.
* Unknown/invalid parameters return **422**, never a silent default build.

Measured on this machine (US 7, 20 × 7 lattice, rib 0.55 mm, wall 0.55 mm,
`standard`): 63 502 faces, 12.234 g, 167 s, QC PASS (wall p05 0.5494 mm),
castable resin PASS, DMLS/traditional casting REQUIRES ENGINEERING REVIEW, and
STEP refused with a stated reason (see `docs/LIMITATIONS.md`).

`POST /api/projects/{pid}/resize` now returns **422** for versions that have no
`ring_spec` (an openwork version cannot be resized by the ring-sizing engine —
that would be a false claim of parametric resize).
