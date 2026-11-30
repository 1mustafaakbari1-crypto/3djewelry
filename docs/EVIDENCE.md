# Evidence index

Images in `docs/evidence/` are produced by this system's own CPU rasteriser from its
own exported geometry. They are **renders, not photographs**, and they are not
proof of validity — the numerical evidence is in
`implementations/agent-07/artifacts/benchmarks/results.json` and
`agents/agent-07/logs/test-run.txt`.

| File | What it is | How it was produced |
|---|---|---|
| `solitaire_hero.png` | 1.0 ct solitaire, US 7, 18k yellow, domed band | `jewelforge render` on the built assembly (z-buffer + GGX studio lighting) |
| `solitaire_front.png` | same ring, front elevation | render view preset; used as reconstruction input |
| `reconstruction_input_front.png` | the "photograph" fed to the reconstruction benchmark | rendered from the model, so the ground truth is genuinely known |

## What these images do and do not show
- They show real geometry from the parametric model, with real facet geometry and
  real material colours from the dataset.
- They do **not** show physically accurate refraction, dispersion or caustics:
  the rasteriser has no ray-traced interior paths, and the browser viewer uses
  `MeshPhysicalMaterial` transmission, which is an approximation.
- A beautiful render is not evidence of manufacturability. That argument is made
  only by the validation, thickness, interference and export round-trip results.

## Reproduce
```bash
cd implementations/agent-07
LD_LIBRARY_PATH=.runtime/glstub PYTHONPATH=. ./bin/jewelforge benchmarks
# renders land in artifacts/benchmarks/renders/ and artifacts/renders/
```
