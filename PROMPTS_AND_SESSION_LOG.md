# User Prompts & Session Log (Cleaned Archive)

> **Note:** Per the user's explicit instruction, this document records all user prompts, design goals, and feedback across the session **with all harsh or strong language omitted/cleaned** while accurately preserving every technical requirement and critique.

---

## Chronological Summary of User Prompts & Directions

### Phase 1 — Initial Parametric Jewelry Studio & Existing Ring Collection
- **Goal:** Build a parametric 3D jewelry CAD & interactive web studio capable of recreating intricate fine-jewelry rings (including vintage 1920s Art Deco diamond filigree, sunburst, scalloped, mandala, marquise diamond, and floral diamond designs) with real finger sizing, delicate wearable gold weight, smooth non-boxy edges, and multi-format CAD exports (`OBJ`, `STL`, `3MF`, `STEP`, `GLB`, `ZIP`).
- **Key Feedback & Fixes Requested:**
  - Fix missing/cached reference images and ensure 3-angle reference views display properly alongside the 3D viewer.
  - Eliminate mesh scratches/spikes, soften sharp edges, improve white-gold studio lighting, and add per-part 3D controls, Canva-style top asset shelf, and history/backup snapshots.
  - Fix broken browser downloads inside the preview environment and keep the local workspace strictly under `100 MB` while backing up full CAD bundles to Google Drive.

### Phase 2 — Indian & Arabic Heritage Rings Attempt & User Rejection
- **Goal:** Add 10 traditional Indian and Arabic ring designs (`ring_7`–`ring_16`) sourced from HD reference photos and refine micro-milgrain details.
- **User Feedback (Cleaned):** The 10 procedural Indian and Arabic rings looked like crude geometric approximations that failed to reproduce tiny, organic 3D goldsmith details and lowered the studio's quality.
- **User Direction:** Archive/hide the 9 crude rings from the active showcase and prove **one single complex prototype ring first** (`ring_10_indian_jaali_dome`) with macro close-up verification before scaling to any other rings.

### Phase 3 — Photo-Driven Micro-Relief Prototype & User Rejection
- **Attempt:** Built a photo-driven heightmap 3D micro-relief sculptor (`photo_relief.py`) for `ring_10_indian_jaali_dome`.
- **User Feedback (Cleaned):** Comparing the result side-by-side against the real 22K reference photo, the user rejected the heightmap prototype as worse than before — the surface appeared melted/blobby instead of crisp individual 3D spheres, helical ropes, and pierced air gaps.

### Phase 4 — True Goldsmith 3D Micro-Primitive Prototype (`ring_10`)
- **Attempt:** Replaced the photo heightmap with `true_goldsmith_dome.py`, assembling 36 corrugated sunburst cones, round tip spheres, 3D double-helix twisted gold ropes, B-spline paisley frames packed with honeycomb granulation spheres, twin-rail diagonal bars, curved arches, and a rolled keeper-sleeve shank.

### Phase 5 — Speed & File-Saving Issues Reported
- **User Feedback (Cleaned):** Loading in the studio was far too slow and files were not saving to the user's computer, making the studio feel unusable.
- **Fixes Applied:** Enabled FastAPI `GZipMiddleware`, stripped redundant uncompressed GLB normal buffers (~4× smaller wire payloads), added browser & in-memory GLB caching with `AbortController` and live download progress, and added multi-channel saving (`Blob` + hidden download frame + automatic workspace `exports/` save + 1-click Copy Direct Link + Google Drive links).

### Phase 6 — Slim Tiny Floral Tops, 30 New 3-Side Models, Macro Zoom, Reset Fix, & Non-Gold Separation
- **User Prompt (Cleaned):**
  - Make the ring flower / top part slimmer and tinier, avoiding bold/thick OBJ surfaces and sharp edges.
  - Research professional jewelry makers and AI/CAD workflows deeply to build **30 new floral and shaped ring models** with **3-side views** and carefully adjusted tiny details.
  - Fix **"Reset to Default"** and ensure all studio controls work properly without bugs or errors.
  - Add an improved **zooming experience** for close-up inspection.
  - Export full editable forms usable across external CAD/3D applications, and ensure models distinguish **where is gold vs where is not gold** (pierced open-air negative space and separate gemstone materials).
- **Work Executed:** Built `floral_atelier_30.py` (30 slim low-profile pierced-openwork rings across 6 families), `studio_renders_3side.py` (90 3-side renders + gold/non-gold/air segmentation), upgraded multi-part `OBJ` + `.mtl` exports (`gold_metal` vs `nongold_gemstone`), added `1×–10×` Macro Loupe Zoom dock + double-click focus, and fixed `Reset to Default`.

### Phase 7 — Final Evaluation & Full Transparent Publication
- **User Prompt (Cleaned):**
  - Evaluated all generated models as still resembling synthetic/plastic OBJ meshes rather than professional goldsmith 3D jewelry models with authentic real-world detail, concluding that the project did not achieve its target quality.
  - Requested removing all prior boilerplate code and old README files, and publishing all files used in this session alongside a clean record of the user's prompts (without harsh language), the AI platform disclosure, and every tool, software, language, and library used.
