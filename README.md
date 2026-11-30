# Jewelforge Industrial — independent engineering baseline

This repository contains **agent-01's incomplete independent prototype**, not an industrial release. Run it with Node 22 and Python 3:

```sh
cd implementations/agent-01
npm ci
npm test
npm start
```

Open http://localhost:8000. The Three.js viewer uses generated mesh geometry, not a picture. Adjustable nominal ring diameter, shank dimensions, faceted stone and four prongs are regenerated in the browser; appearance can be changed; parameters may be saved in browser storage. Reference images are displayed locally but are **not analyzed or saved**. A JSON inspection report and an STL of the metal components can be downloaded. The latter contains overlapping, separate shells and **is not production ready**. Do not manufacture it as-is.

This is a narrow preliminary study: it does not perform image reconstruction, B-rep CAD, geometry repair, wall-thickness testing, simulations, process certification, or release approval. It checks edge incidence and triangle degeneracy per component, not intersections or complete manifoldness. The bore is a 96-sided polygon, so the nominal diameter is the diameter through vertices, not the minimum across facets. The gemstone is stylized, not a verified cut or optical simulation. See [engineering report](agents/agent-01/REPORT.md) and [research](agents/agent-01/RESEARCH.md).

The default **photo-inspired filigree** preset is a manually interpreted approximation of a single supplied photograph. Its dimensions, exact ornament and hidden surfaces are inferred, not measured. The source image is not retained. Select the solitaire preset to return to the original study. Neither preset is suitable for manufacturing without further engineering.
