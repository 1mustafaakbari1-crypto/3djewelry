# Interactive viewer (real geometry, real engine)

The viewer is a FastAPI service plus a three.js page. Every mesh it shows is built by the
CAD engine in the same request; nothing is pre-baked and no button is decorative.

```
tools/dev_server.sh            # rebuilds .venv if missing, then serves on :8000
```

`.venv` is not kept in Git or in workspace snapshots, so after a sandbox restart the
service is down even though the source is fine. `tools/dev_server.sh` is the one command
that restores it; it installs only what the web service imports.

If the server is up but `/api/design` returns 422 with `ModuleNotFoundError`, a
dependency is missing from `pyproject.toml` - that is how `rtree` was found.

Then open the preview URL for port 8000.

## What the UI does

| control | what it actually does |
| --- | --- |
| Category | switches between ring / earring pair / chain / bracelet / brooch builders |
| size system + size | calls `jf.sizing.resolve`, rebuilds the ring at that bore |
| profile | band cross-section (flat, comfort_fit, knife_edge, domed, wide_band) |
| stone setting | `none`, `prong4`, `prong6`, `bezel`, `halo`, `three_stone` |
| stone cut / material | cut geometry from `jf.cad.gems.CUTS`; material from the sourced DB |
| stone Ø, band width/thickness, pavé | sliders that feed the parametrics |
| metal | alloy/density/PBR from `jf/data/materials.json` |
| Resize & measure | `jf.cad.resize.resize_ring` — re-sweeps the shank at the new bore, **not** a uniform scale; reports target vs measured bore, wall thickness and watertightness |
| Wireframe / edges / stones / spin | three.js material and overlay toggles |
| Exposure / roughness / environment | renderer and material parameters |
| Fit / Front / Top | camera framing from the lens FOV and the measured bounding box |
| Export | downloads the file the exporter wrote and re-opened |

## Endpoints

- `GET /api/health` — engine, profiles, size systems, heads
- `GET /api/schema` — the design schema the validator enforces
- `POST /api/design` — body `{"category": ..., "spec": {...}}`; returns validation, wall
  distribution, mass, all five manufacturing assessments, assembly interference and a
  `glb_url`
- `GET /api/glb?key=…` — the GLB for a cached design
- `POST /api/resize` — `{"design": {...}, "target": {"system": "us", "value": "9"}}`
- `GET /api/export?category=…&fmt=stl|glb|gltf|obj|3mf&spec_json=…`
- `GET /api/sizes`, `GET /api/materials`

## Honest limitations

- **The page was not screenshotted.** No headless browser can be installed in this
  environment (the Chromium download is blocked, and there is no libnss3/libnspr4 for a
  system browser). Verification is therefore: the HTML is served, the vendored three.js
  modules load, the inline module passes `node --check`, every element id the script binds
  exists in the document, and every GLB the server emits is parsed by the **real
  GLTFLoader** (see `tests/test_web.py` and the node check in `tools/check_glb.mjs`).
  A human has to open the page to confirm it looks right.
- three.js renders gems as a transmissive dielectric with an IOR. glTF has no dispersion,
  birefringence or caustics, so this is a preview, not an optical simulation.
- The GLB is generated per request into a temp directory and served from a hash cache; it
  is not persisted, so a restart invalidates old `glb_url` links.

## Live transcript (verified 2026-12-02)

Restored the service after a sandbox restart. `tools/dev_server.sh` is what brought it
back; the venv itself does not survive.

```
GET  /api/health     200  411 B    engine manifold3d + trimesh, 5 profiles
GET  /               200  30 885 B the three.js page
GET  /api/materials  200  6 715 B
GET  /api/sizes      200  802 B
POST /api/design     200  16 533 B  rounded + bezel + 7.0 mm oval sapphire: 5.5936 g,
                                    castable_resin pass, direct_metal warn (overhang),
                                    traditional_casting / cnc / wax_milling pass
GET  /api/glb?key=…  200  361 040 B  the mesh for the solitaire build
```

Two defects were found by exercising it and are now fixed:

1. **Three dependencies were undeclared** in `pyproject.toml` - `rtree`, `networkx`,
   `lxml`. Each failed only at the point of use, so `/api/health` looked healthy while
   `/api/design` returned 422. All three are declared now.
2. **The schema advertised a profile the builder rejected.** `/api/schema` listed
   `domed` (which `jf.cad.profiles` has never provided) and omitted `rounded`,
   `cathedral` and `tapered` (which it does). Both lists now derive from
   `jf.cad.profiles.profile_ids()`, and `test_every_advertised_band_profile_actually_builds`
   builds every advertised id so it cannot drift again.

A 422 with a physical explanation is correct behaviour, not a fault: asking for a 1.8 mm
section on a 2.0 mm band returns "the seat pocket would remove the shank", because it
would.
