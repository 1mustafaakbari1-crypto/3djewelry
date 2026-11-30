# Round brilliant cut — facet inventory & proportions

Sources: diamantwerp.be/diamonds/brilliant/, beyond4cs.com
(shapes/round/ideal-proportions), vrai.com journal (Tolkowsky).

## Facet inventory (standard 57/58)
- Crown (33): table (1) + 8 bezels + 16 star facets + 8 upper girdle
- Pavilion (24): 16 lower girdle + 8 pavilion mains
- Culet: 1 (point or tiny facet) → 58 total when culet is a facet
- `jewelforge.cad.gemstone.round_brilliant` builds the 57-facet hull
  (culet as point).

## Tolkowsky ideal proportions
- Table: **53%** of diameter
- Crown angle: **34.5°**
- Pavilion angle: **40.75°**
- Total depth: **~61.6%** of diameter
- Girdle: ~3% thin–medium

## GIA Excellent range (round)
- Table: **54–58%**
- Depth: **59–62.5%**
- Crown angle: 34–35°
- Pavilion angle: 40.6–41.8°

Defaults used by GemSpec: depth_pct=61.0, table_pct=56.0,
crown_angle_deg=34.5, pavilion_angle_deg=40.75 — inside both
Tolkowsky and GIA-Excellent bands.

## Verification (test_round_brilliant_watertight_and_proportions)
- Watertight, ≥50 faces, bbox depth/diameter within 0.08 of 0.616.
