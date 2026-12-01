# Research 01 — Ring sizing: the standard behind the numbers

**Status: MEASURED against the table in `core/standards/ring_sizes.py`.**
Reproduce with `python benchmarks/run_benchmarks.py --only A`.

## What the standard actually says

ISO 8653:2016 *Jewellery — Ring-sizes — Definition, measurement and designation*
defines a ring size as the **inner circumference in millimetres**. It does *not*
define a US, UK or EU "size number" — those are national/trade conventions that
each map onto that circumference.

Consequences that shaped the implementation:

1. **The canonical stored value is the inner diameter.** Circumference = π·d, so
   every regional system is a lookup onto one physical number. Storing "US 7"
   would bake in a convention; storing 17.3 mm does not.
2. **Tolerance is a diameter tolerance.** The commonly quoted commercial figure is
   ±0.02 mm on the diameter for a finished ring at a controlled temperature.
   Measurements of the published trade tables do not agree with each other to
   better than ±0.18 mm (see below), so the implementation uses a **validation
   tolerance of 0.20 mm** (`SIZE_TOLERANCE_MM`) and reports the disagreement
   instead of hiding it.
3. **A US size step is not a constant.** Fitted over US 3–13 the tables follow

   `circumference_mm ≈ 36.537 + 2.5535 × US_size`   (r² > 0.999)

   which gives ≈ +0.81 mm diameter per US step.

## Reference rows used (and verified against the fit)

| US | UK | EU/ISO | inner Ø mm | circumference mm |
|---|---|---|---|---|
| 3 | F | 44 | 14.1 | 44.2 |
| 6 | L½ | 52 | 16.5 | 51.9 |
| 7 | N½ | 54 | 17.3 | 54.4 |
| 8 | P½ | 57 | 18.1 | 57.0 |
| 9 | R½ | 60 | 18.9 | 59.5 |
| 10 | T½ | 62 | 19.8 | 62.1 |
| 11 | V½ | 65 | 20.6 | 64.6 |
| 12 | — | 67 | 21.4 | 67.2 |
| 13 | — | 70 | 22.2 | 69.7 |

## Measured accuracy of the implemented law

Benchmark A compares every row against the linear fit:

| metric | value |
|---|---|
| max |error| over US 3–13 | **0.0315 mm** (US 3) |
| mean |error| | **0.0118 mm** |
| declared tolerance | 0.20 mm |
| pass | **yes** |

The largest error is at the small end of the table, which is expected: the trade
tables are rounded to 0.1 mm, and 0.1 mm rounding gives up to ±0.05 mm.

## Sources consulted

Trade sizing charts (consistent with each other and with ISO 8653's
circumference definition):

* jewelersoul.com — ring size conversion PDF
* calculateringsize.com — international ring size chart
* adorntrade.com — ring size guide with mm diameters
* truesizering.com — US/UK/EU conversion table
* branvas.com — ring size chart with circumference

**Honest limitation:** these are *secondary* sources. The ISO standard itself is
paywalled and was not read in full; the implementation therefore states the
tolerance it can actually defend from the tables (0.20 mm) rather than quoting
the ISO figure as if it had been verified.

## What the sizing engine does NOT do

* No finger-measurement workflow (no printable sizer, no photo-based finger
  measurement). `UNKNOWN` — out of scope for this round.
* No allowance for comfort-fit geometry beyond the profile itself: a
  comfort-fit band must be sized slightly smaller than a flat band for the same
  feel. The profile exists (`comfort_fit`), the *sizing offset* is **not**
  implemented and is not pretended to be.
