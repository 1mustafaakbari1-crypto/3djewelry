# Sourced Jewelry Manufacturing Process Profiles

**Prepared by:** `agent-01`  
**Date:** 2026-11-30

> **Manufacturing Honesty Rule:** No universal minimum thickness applies across all jewelry processes. Every constraint below is tied to a specific documented process/supplier profile, or explicitly flagged `CONFIGURABLE / UNVERIFIED` when supplier-dependent.

## Profile 1: Castable Resin SLA + Lost-Wax Investment Casting (Formlabs Castable Wax / Wax 40)
- **Source:** Formlabs *Introduction to Casting for 3D Printed Jewelry Patterns* (2021) & *Jewelry 3D Printing: Basic Design Parameters* (2017); 3dx.info Castable Resin Guide (2026).
- **Minimum structural wall thickness:** `0.50 mm` (recommended `0.75 mm` for straight distortion-free walls; `0.70 mm` for hollow shells).
- **Minimum filigree wire diameter:** `0.30 mm` (self-supporting design required; multi-point spruing recommended).
- **Minimum prong diameter:** `0.50 mm` (micro/small stones) to `0.70–1.00 mm` (center stones; allows post-cast filing/polishing loss).
- **Maximum solid section before hollowing/shelling:** `4.0 mm` (thicker parts risk burnout expansion stress & investment cracking; require `0.70 mm` shell + drain holes for uncured resin flush).
- **Clearance between adjacent vertical walls/prongs:** `>= 0.40 mm` (thin investment fins break during burnout).
- **Print supports vs sprues:** PreForm supports are NOT casting sprues; separate wax spruing matched to adjacent cross-section is required.

## Profile 2: Direct Precious Metal Laser Sintering / DMLS (EOS Precious M080 / CooksonGold)
- **Source:** CooksonGold / EOS Precious M080 specification (3DPrint.com interview with David Fletcher, 2024).
- **Max build envelope:** `75 mm` diameter × `90 mm` height.
- **Minimum wall thickness:** `0.30 mm` (geometry-dependent; `0.50–0.80 mm` recommended for larger pieces).
- **Minimum feature / detail resolution:** `0.25 mm` (200–250 µm dense metal resolution).
- **XY dimensional tolerance:** `±0.10 mm` (±100 µm).
- **Overhangs & powder removal:** Requires support structures for overhangs < 45° and escape holes (`>= 1.5 mm`) for enclosed cavities.
- **Post-processing allowance:** Add `0.15–0.25 mm` polishing stock on cosmetic surfaces.

## Profile 3: Traditional Lost-Wax Casting (i.materialise / Commercial Precious Foundry)
- **Source:** i.materialise *5 Essential 3D Modeling Tips for 3D Printed Jewelry* (2019/2021).
- **Max bounding envelope (bureau):** `88 × 88 × 125 mm`.
- **Minimum wall thickness:** `0.60–0.80 mm` (`1.00 mm` recommended for durability & fragile rods/wires).
- **Minimum embossed/engraved detail:** `0.35 mm` width × `0.40 mm` height/depth.
- **Hollow cavity escape holes:** Minimum 3 holes, `>= 1.50 mm` diameter.
- **Section thickness variation:** Limit abrupt thick-to-thin transitions (max ratio ~4:1) to reduce shrinkage porosity; cast shrinkage compensation typically 1.5–2.5% linear (alloy/investment dependent — `REQUIRES FOUNDRY CALIBRATION`).

## Profile 4: CNC 4/5-Axis Wax or Precious Metal Milling
- **Status:** `CONFIGURABLE / WORKSHOP-DEPENDENT` (dependent on spindle, fixture, and smallest micro-endmill).
- **Default baseline constraints:** Minimum ball-end cutter diameter `0.50 mm` (minimum internal fillet radius `0.25 mm`); sharp deep internal cavities and undercut stone seats/galleries require 5-axis indexing or post-CNC bench work; minimum wall thickness `0.60 mm` to prevent chatter deflection.

## Profile 5: Traditional Bench Fabrication / Hybrid Wax Milling
- **Status:** `CONFIGURABLE / REQUIRES BENCH GOLDSMITH REVIEW`.
- **Default baseline constraints:** Minimum ring shank thickness `1.20 mm` (comfort & wear longevity), minimum band width `1.50 mm`, prong diameter `>= 0.80 mm` for center stones >= 5 mm.
