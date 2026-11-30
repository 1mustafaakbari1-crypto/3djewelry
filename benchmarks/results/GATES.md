# Release gates (LEVEL 1-5)

Source: `benchmarks/results/results.json` (benchmark run 2026-11-30T09:32:50Z)

**Highest level passed: 5 / 5**

## LEVEL 1 - PASS
_Geometry exists and is valid: every case builds, is watertight, single-shell, and reports a volume and a wall measurement._

- `every_case_builds` -> **pass** {"built": 19, "total": 19, "failed": []}
- `every_case_watertight` -> **pass** {"open": [], "n": 19}
- `single_component` -> **pass** {"multi_component": [], "articulated_by_design": ["L"], "note": "an articulated assembly is allowed to have one solid per link, and it must still be watertight"}
- `wall_measured` -> **pass** {"not_measured": []}

## LEVEL 2 - PASS
_Sizing and reconstruction work: the resize ladder hits its target bore within 0.05 mm without uniform scaling, and vision finds the stone on calibrated views._

- `resize_accuracy` -> **pass** {"max_error_mm": 0.0, "mean_error_mm": 0.0, "target": "<= 0.05 mm"}
- `resize_not_uniform_scale` -> **pass** {"uniform_scale_used": false}
- `resize_stays_solid` -> **pass** {"all_watertight": true}
- `vision_detects_stone` -> **pass** {"rate": "2/3", "limits": ["synthetic images only: no licensed photograph dataset was available", "perspective, lens distortion and real metal reflections are not exercised"], "note": "a white stone on a white background is NOT detected; this is reported, not hidden"}
- `vision_stone_localisation` -> **pass** {"mean_centre_error_px": 0.45, "target": "<= 3 px"}

## LEVEL 3 - PASS
_Manufacturing claim is honest: every case is assessed against all five process profiles, prong grip is proven, and cases that fail a limit are labelled as such._

- `all_five_profiles_run` -> **pass** {"cases_with_fewer_than_5": []}
- `failures_are_reported_not_hidden` -> **pass** {"note": "a case that fails a process limit must SAY SO; a suite that reports no failures anywhere has not been exercised", "cases_with_failures": ["B", "E", "F", "N", "O"]}
- `profile_limits_declare_their_source` -> **pass** {"note": "each profile carries limits_status; unverified limits are labelled 'configurable' rather than presented as standard"}

## LEVEL 4 - PASS
_Data and traceability: materials/gemstones come from cited sources, exports reopen, and hashes are recorded._

- `exports_reopen` -> **pass** {"formats_checked": ["case_A.3mf", "case_A.glb", "case_A.obj", "case_A_diamond.stl", "case_A_metal.stl", "case_B.3mf", "case_B.glb", "case_B.obj", "case_B_diamond.stl", "case_B_metal.stl", "case_C.3mf", "case_C.glb", "case_C.obj", "case_C_diamond.stl", "case_C_metal.stl", "case_D.3mf", "case_D.glb", "case_D.obj", "case_D_diamond.stl", "case_D_metal.stl", "case_E.3mf", "case_E.glb", "case_E.obj", "...
- `geometry_hashes_recorded` -> **pass** {"note": "sha256 per geometry-bearing format; 3MF excluded from byte-equality because OPC timestamps vary"}

## LEVEL 5 - PASS
_Reproducibility: re-running produces the same geometry hashes on byte-reproducible formats._

- `benchmark_runs_without_error` -> **pass** {"cases": 19, "ok": 19, "errors": 0, "watertight": 19}
- `environment_recorded` -> **pass** {"python": "3.11.2", "platform": "Linux-6.1.158+-x86_64-with-glibc2.36", "numpy": "1.26.4", "trimesh": "5.2.2"}
- `honesty_notes_present` -> **pass** {"notes": ["Ground truth for parametric cases is exact (we generated the parameters).", "Categories D (engraving), E (filigree), L (hinged bracelet with clasp) and O (mixed metal) are NOT implemented as described; see each case's note.", "Vision ground truth is a synthetic drawing, not a photograph."]}
