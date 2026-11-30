# Interactive viewer (real geometry, real engine)

The viewer is a FastAPI service plus a three.js page. Every mesh it shows is built by the
CAD engine in the same request; nothing is pre-baked and no button is decorative.

```
.venv/bin/python -m uvicorn jf.web.app:app --host 0.0.0.0 --port 8000
```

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
