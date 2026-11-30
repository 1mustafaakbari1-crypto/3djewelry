# Shared Knowledge: ISO 8653:2016 Ring Sizing Standards

- **Sources:** ISO 8653:2016 (*Jewellery — Ring-sizes — Definition, measurement and designation*); AdornTrade / CalculateRingSize / Ringsizely reference matrices.
- **EU / ISO 8653 Size:** Equal to inner circumference in millimeters ($C = \pi \cdot D$), standard mandrel range 41–76, tolerance $\pm 0.02\text{ mm}$.
  - Example: ISO 52 $\rightarrow$ $D = 16.55\text{ mm}$ ($C = 52.0\text{ mm}$); ISO 54 $\rightarrow$ $D = 17.19\text{ mm}$ ($C = 54.0\text{ mm}$).
- **US & Canada Size ($S_{US}$):** Linear progression of $+0.8128\text{ mm}$ ($0.032\text{ in}$) inner diameter per full US size:
  $$D_{\text{mm}}(S_{US}) = 11.63 + 0.8128 \cdot S_{US}$$
  - Check US 6: $11.63 + 0.8128 \times 6 = 16.5068\text{ mm} \approx 16.51\text{ mm}$ ($C = 51.87\text{ mm}$). Matches ISO 8653 reference table (`16.51 mm`)!
  - Check US 7: $11.63 + 0.8128 \times 7 = 17.3196\text{ mm} \approx 17.32\text{ mm}$ ($C = 54.41\text{ mm}$). Matches reference table (`17.32 mm`)!
- **UK & Australia Size:** Alphabetic progression (`A` to `Z+6`), where `L 1/2` $\approx$ US 6 (`16.51 mm`), `N 1/2` $\approx$ US 7 (`17.32 mm`), ~0.40 mm diameter step per half-letter step.
- **Engineering Rule:** Never uniformly scale a ring assembly to resize it. Only the ring shank and shoulder transitions adapt to the target inner diameter $D_{\text{target}}$, while gemstone dimensions, prong diameters, stone seat bores, and gallery heights remain invariant.
