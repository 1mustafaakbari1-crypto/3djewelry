# Precious Metal Alloys, Finishes & Gemstone Database (`knowledge/materials/precious_metals_and_gemstones.md`)

**Database Version**: `2026.11-v1` | **Implementation**: `implementations/agent-01/src/jewelforge/materials/database.py`

## 1. Separation of Bulk Alloy Composition from Optical Surface Finish
In accordance with CIBJO guidelines and Section 10 of the JewelForge specification:
- **Appearance != Chemical Composition**: A white metallic appearance in a photograph can represent `Pt950` (`20.10 g/cm³`), `Pd950` (`11.95 g/cm³`), `Ag925` (`10.36 g/cm³`), unplated `18K Pd-White Gold` (`15.30 g/cm³`), or `14K Yellow Gold` electroplated with `0.75 µm` bright rhodium (`13.07 g/cm³`).
- JewelForge stores `material_id` (bulk alloy governing density, Young's modulus $E$, yield stress $\sigma_y$, CTE, and casting liquidus/shrinkage) independently of `finish_id` (`mirror_polished`, `satin_brushed`, `fine_matte`, `rhodium_plated`, `blackened_ruthenium`).

## 2. Key Sourced Alloy Constants Used in Physics & FEA
| Alloy ID | Hallmark | Density ($\text{g/cm}^3$) | $E$ ($\text{GPa}$) | $\sigma_y$ ($\text{MPa}$) | Liquidus ($^\circ\text{C}$) | Shrinkage (%) |
|---|---|---:|---:|---:|---:|---:|
| `gold_24k_fine` | Au999 | 19.32 | 79.0 | 55 | 1064 | 1.65 |
| `gold_22k_yellow` | Au916 | 17.75 | 80.0 | 135 | 990 | 1.60 |
| `gold_18k_yellow` | Au750 (3N) | 15.50 | 78.0 | 200 | 920 | 1.55 |
| `gold_18k_rose` | Au750 (5N) | 15.15 | 82.0 | 250 | 910 | 1.60 |
| `gold_18k_white_pd` | Au750-Pd | 15.30 | 88.0 | 260 | 1075 | 1.65 |
| `gold_14k_yellow` | Au585 | 13.07 | 81.0 | 320 | 875 | 1.65 |
| `gold_10k_yellow` | Au417 | 11.55 | 85.0 | 350 | 865 | 1.70 |
| `platinum_950_ru` | Pt950-Ru | 20.10 | 172.0 | 185 | 1795 | 2.10 |
| `palladium_950` | Pd950 | 11.95 | 121.0 | 210 | 1555 | 1.90 |
| `silver_925_sterling` | Ag925 | 10.36 | 76.0 | 120 | 893 | 1.65 |

## 3. Key Sourced Gemstone Optical & Specific Gravity Constants
| Gem ID | Mineral | RI ($n$) | Dispersion ($B-G$) | SG | Mohs | Critical TIR Angle $\theta_c$ |
|---|---|---:|---:|---:|---:|---:|
| `diamond` | Carbon | 2.417 | 0.044 | 3.52 | 10.0 | $24.44^\circ$ |
| `moissanite` | 4H-SiC | 2.670 | 0.104 | 3.22 | 9.25 | $22.00^\circ$ |
| `cubic_zirconia` | $\text{ZrO}_2$ | 2.165 | 0.060 | 5.80 | 8.25 | $27.51^\circ$ |
| `ruby` | Corundum | 1.766 | 0.018 | 4.00 | 9.0 | $34.49^\circ$ |
| `blue_sapphire` | Corundum | 1.766 | 0.018 | 3.99 | 9.0 | $34.49^\circ$ |
| `emerald` | Beryl | 1.583 | 0.014 | 2.72 | 7.75 | $39.17^\circ$ |
| `aquamarine` | Beryl | 1.578 | 0.014 | 2.71 | 7.75 | $39.33^\circ$ |
| `amethyst` | Quartz | 1.549 | 0.013 | 2.65 | 7.0 | $40.21^\circ$ |
| `imperial_topaz` | Topaz | 1.623 | 0.014 | 3.53 | 8.0 | $38.04^\circ$ |
| `tanzanite` | Zoisite | 1.695 | 0.030 | 3.35 | 6.5 | $36.16^\circ$ |
