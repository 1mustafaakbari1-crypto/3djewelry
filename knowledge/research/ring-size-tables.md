# Ring size tables (documented sources)

Compiled from multiple published size charts (antoanetta.com,
myringsizer.app, myringsizecalculator.com, joalys-paris.com) during
Round-1 research. These are the tables `jewelforge.sizing.standards`
implements.

| US  | UK   | EU  | Ø mm | Circ mm |
|-----|------|-----|------|---------|
| 3   | F    | 44  | 14.05| 44.1    |
| 4   | H    | 47  | 14.86| 46.7    |
| 5   | J½   | 49  | 15.70| 49.3    |
| 6   | L½   | 52  | 16.51| 51.9    |
| 6.5 | M    | 53  | 16.92| 53.1    |
| 7   | N½   | 54  | 17.35| 54.4    |
| 8   | P½   | 57  | 18.19| 57.0    |
| 9   | R½   | 60  | 18.95| 59.5    |
| 10  | T½   | 62  | 19.76| 62.1    |
+ 11  | V½   | 65  | 20.68| 64.6    |
| 12  | X    | 67  | 21.49| 67.2    |
| 13  | Z½   | 70  | 22.20| 69.7    |

Notes:
- Library `standards.py` minor deltas vs this doc (US9 Ø18.89 vs 18.95,
  US9.5 EU60.8, US10 Ø19.84) — tables disagree slightly between
  publishers; the library marks provenance MEASURED vs INFERRED per row.
- Conversion identity: circ = π · Ø (used by `size_from_circumference`).
- Resize guard: target must resolve to Ø 8–40 mm and, when provenance is
  INFERRED, US 1–20 — otherwise `resize_solitaire` raises ValueError.

Source references fetched in-session:
- https://antoanetta.com/blogs/ring-size (full US/UK/EU chart)
- https://myringsizer.app (conversion tables)
- https://joalys-paris.com (EU/US/UK mapping)
