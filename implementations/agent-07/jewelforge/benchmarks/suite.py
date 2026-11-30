"""Benchmark protocol (shared categories A-R from the project specification).

Everything measured here is computed from real geometry; there is no scoring
formula that could flatter the implementation. Categories that are not implemented
are reported as NOT_IMPLEMENTED rather than skipped silently.

Outputs:
    artifacts/benchmarks/results.json   machine-readable, one row per benchmark
    artifacts/benchmarks/results.md     human-readable table
    artifacts/benchmarks/renders/       inspection renders for the hero cases
"""
from __future__ import annotations

import json
import math
import platform
import sys
import time
import tracemalloc
from pathlib import Path

import numpy as np

from ..cad import categories, ring as ring_mod, sizing
from ..cad.gemstone import estimate_width_for_carat
from ..config import ARTIFACT_ROOT, VERSION, capability_report
from ..manufacturing.assess import assess
from ..validate.checks import check_assembly, thickness_samples

OUT = ARTIFACT_ROOT / "benchmarks"
OUT.mkdir(parents=True, exist_ok=True)


def _timed(fn, *a, **k):
    tracemalloc.start()
    t0 = time.time()
    out = fn(*a, **k)
    dt = time.time() - t0
    cur, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return out, dt, peak / 1e6


def _ring_benchmark(name, spec_kwargs, notes=""):
    spec = ring_mod.RingSpec(**spec_kwargs)
    build, build_s, peak_mb = _timed(ring_mod.build_ring, spec)
    metal = build.metal_mesh(0.03)
    qc, qc_s, _ = _timed(check_assembly, build, min_wall_mm=0.4, do_thickness=True)
    th = next((r for r in qc["checks"]["metal"] if r["id"] == "wall_thickness"), {})
    man = {}
    for pid in ("castable_resin_lost_wax", "dmls_metal"):
        try:
            man[pid] = assess(pid, build).get("verdict")
        except Exception as exc:
            man[pid] = f"error: {exc}"
    mass = build.mass_report()
    return {
        "benchmark": name, "status": "MEASURED",
        "category": "ring", "spec": spec.to_dict(),
        "build_seconds": round(build_s, 2), "peak_memory_mb": round(peak_mb, 1),
        "components": len(build.components),
        "editable": True,
        "metal_volume_mm3": round(abs(metal.volume()), 3),
        "mass_g": mass["total_mass_g"],
        "total_carat": round(sum(g.get("carat", 0) for g in
                                 [{"carat": c.params.get("carat", 0)} for c in build.gems]), 4),
        "metal_watertight": metal.is_watertight(),
        "metal_faces": len(metal.faces),
        "fuse_ok": build.fuse_report.get("ok"),
        "qc_verdict": qc["verdict"],
        "qc_pass": qc["summary"]["pass"], "qc_total": qc["summary"]["total"],
        "qc_blocking": qc["summary"]["blocking_failures"],
        "wall_p05_mm": (th.get("evidence") or {}).get("p05_mm"),
        "wall_p01_mm": (th.get("evidence") or {}).get("p01_mm"),
        "wall_median_mm": (th.get("evidence") or {}).get("median_mm"),
        "wall_min_mm": (th.get("evidence") or {}).get("min_mm"),
        "blocking": qc["blocking_issues"],
        "manufacturing": man,
        "qc_seconds": round(qc_s, 2),
        "notes": notes,
        "warnings": build.warnings,
    }


def _category_benchmark(name, builder_name, notes=""):
    fn = categories.CATEGORY_BUILDERS[builder_name]
    try:
        asm, build_s, peak = _timed(fn)
    except Exception as exc:
        return {"benchmark": name, "status": "FAILED", "error": f"{type(exc).__name__}: {exc}"}
    metal = asm.metal_mesh(0.03)
    qc = check_assembly(asm, min_wall_mm=0.4, do_thickness=False)
    return {
        "benchmark": name, "status": "MEASURED", "category": asm.category,
        "build_seconds": round(build_s, 2), "peak_memory_mb": round(peak, 1),
        "components": len(asm.components), "editable": True,
        "metal_volume_mm3": round(abs(metal.volume()), 3),
        "mass_g": asm.mass_report()["total_mass_g"],
        "metal_watertight": metal.is_watertight(),
        "metal_faces": len(metal.faces),
        "fuse_ok": asm.fuse_report.get("ok"),
        "qc_verdict": qc["verdict"], "qc_pass": qc["summary"]["pass"],
        "qc_total": qc["summary"]["total"], "qc_blocking": qc["summary"]["blocking_failures"],
        "notes": notes, "warnings": asm.warnings,
    }


def bench_size_family():
    """Q: one design, several sizes - must not scale the stone."""
    spec = ring_mod.RingSpec(size_system="us", size_value=7, head="solitaire", carat=1.0)
    rows, t0 = [], time.time()
    base = ring_mod.build_ring(spec)
    base_stone = base.get("center_stone")
    stone_w = float(base_stone.params["width_mm"])
    for us in (4, 5, 6, 7, 8, 9, 10, 11):
        s = ring_mod.RingSpec(**{**spec.to_dict(), "size_system": "us", "size_value": us})
        a = ring_mod.build_ring(s)
        target = sizing.from_us(us)
        inner = float(a.get("shank").params["inner_diameter_mm"])
        stone = a.get("center_stone")
        rows.append({
            "us": us,
            "target_inner_mm": round(target.inner_diameter_mm, 4),
            "built_inner_mm": round(inner, 4),
            "inner_error_mm": round(inner - target.inner_diameter_mm, 5),
            "stone_width_mm": round(float(stone.params["width_mm"]), 4),
            "stone_unchanged": abs(float(stone.params["width_mm"]) - stone_w) < 1e-6,
            "prongs": len(a.by_kind("prong")),
            "mass_g": a.mass_report()["total_mass_g"],
            "facet_count": stone.params["facets"],
        })
    max_err = max(abs(r["inner_error_mm"]) for r in rows)
    return {
        "benchmark": "Q. size family from one design", "status": "MEASURED",
        "category": "ring", "rows": rows,
        "max_inner_diameter_error_mm": round(max_err, 5),
        "stone_size_preserved_all_sizes": all(r["stone_unchanged"] for r in rows),
        "prong_count_preserved": len({r["prongs"] for r in rows}) == 1,
        "seconds": round(time.time() - t0, 1),
        "method": "parametric rebuild (not a uniform scale); stone and prong count untouched",
        "pass": max_err < 0.02 and all(r["stone_unchanged"] for r in rows),
    }


def bench_reconstruction():
    """R: render photographs of a known design, then reconstruct and compare.

    Ground truth is exact here because the photograph is rendered from a model we
    built, so dimensional error can be stated in millimetres.
    """
    from ..export.presentation import display_items
    from ..reconstruction.spec import analyze
    from ..render.raster import Camera, render_scene, write_png

    truth = ring_mod.RingSpec(size_system="us", size_value=7, head="solitaire", carat=1.0)
    asm = ring_mod.build_ring(truth)
    inner_true = float(asm.get("shank").params["inner_diameter_mm"])
    outer_true = float(asm.get("shank").params["outer_diameter_mm"])
    size_true = sizing.from_us(7)

    photo_dir = OUT / "photos"
    photo_dir.mkdir(parents=True, exist_ok=True)
    items = display_items(asm, 0.05)
    shots = []
    for label, az, el, dist in (("front", 90, 4, 86), ("side", 0, 4, 86)):
        cam = Camera(azimuth_deg=az, elevation_deg=el, distance_mm=dist, target=(0, 0, 2),
                     width=720, height=720, fov_deg=22)
        img = render_scene(items, cam, background_top=(0.94, 0.93, 0.92),
                           background_bottom=(0.90, 0.89, 0.88))
        p = photo_dir / f"truth_{label}.png"
        write_png(p, img)
        shots.append(str(p))

    spec = analyze(shots, ring_size=size_true)
    d = spec.as_dict()
    m = {x["name"]: x for x in d["measurements"]}
    outer_meas = m.get("outer_width", {}).get("value")
    inner_meas = m.get("inner_diameter", {}).get("value")
    height_meas = m.get("outer_height", {}).get("value")
    bounds = asm.bounds()["size_mm"]
    return {
        "benchmark": "R. reconstruction from photographs", "status": "MEASURED",
        "category": "reconstruction",
        "photos": shots,
        "ground_truth": {"inner_diameter_mm": round(inner_true, 3),
                         "outer_diameter_mm": round(outer_true, 3),
                         "silhouette_height_mm": bounds[2] if bounds else None},
        "measured": {"outer_width_mm": outer_meas, "outer_height_mm": height_meas,
                     "inner_diameter_mm": inner_meas,
                     "category": d["category"],
                     "category_confidence": d["category_confidence"],
                     "hole_roundness": d["images"][0]["holes"][0]["aspect"] if d["images"][0]["holes"] else None},
        "outer_error_pct": round(100 * (outer_meas - outer_true) / outer_true, 2) if outer_meas else None,
        "inner_error_pct": round(100 * (inner_meas - inner_true) / inner_true, 2) if inner_meas else None,
        "stone_detected": bool(m.get("stone_diameter")),
        "method": "silhouette segmentation + scale from a supplied ring size + Hough circles",
        "limitations": [
            "the photograph is rendered from our own model, so it is a clean, uncluttered input",
            "hidden geometry is never recovered",
            "stone detection depends on visible circular edges",
        ],
        "pass": bool(outer_meas) and abs(outer_meas - outer_true) / outer_true < 0.05,
    }


def bench_design_repair():
    """Inspect -> diagnose -> correct -> revalidate, on a real failure.

    The pave benchmark fails the 0.4 mm wall floor because 8 spherical stone seats
    cut almost through a 1.7 mm band. This records the defect, the corrective
    design change (thicker band + smaller stones), and the revalidation, so the
    repair loop is evidenced rather than asserted.
    """
    bad_spec = ring_mod.RingSpec(head="pave", carat=0.8, pave_count_per_side=4,
                                 band_thickness_mm=1.7, pave_stone_mm=1.3)
    a1 = ring_mod.build_ring(bad_spec)
    qc1 = check_assembly(a1, min_wall_mm=0.4)
    th1 = next((r["evidence"] for r in qc1["checks"]["metal"]
                if r["id"] == "wall_thickness"), {})
    good_spec = ring_mod.RingSpec(**{**bad_spec.to_dict(), "band_thickness_mm": 2.4,
                                     "pave_stone_mm": 1.0})
    a2 = ring_mod.build_ring(good_spec)
    qc2 = check_assembly(a2, min_wall_mm=0.4)
    th2 = next((r["evidence"] for r in qc2["checks"]["metal"]
                if r["id"] == "wall_thickness"), {})
    return {
        "benchmark": "F2. seat-interference repair loop", "status": "MEASURED",
        "category": "validation",
        "before": {"spec": {"band_thickness_mm": 1.7, "pave_stone_mm": 1.3},
                   "verdict": qc1["verdict"], "wall_p05_mm": th1.get("p05_mm"),
                   "wall_min_mm": th1.get("min_mm"),
                   "blocking": qc1["blocking_issues"]},
        "after": {"spec": {"band_thickness_mm": 2.4, "pave_stone_mm": 1.0},
                  "verdict": qc2["verdict"], "wall_p05_mm": th2.get("p05_mm"),
                  "wall_min_mm": th2.get("min_mm"),
                  "blocking": qc2["blocking_issues"]},
        "change": "band thickness 1.7 -> 2.4 mm, paving 1.3 -> 1.0 mm",
        "method": "geometry-level revalidation of a corrected parametric design "
                  "(the failed version is kept, not overwritten)",
        "pass": qc1["verdict"] == "FAIL" and qc2["verdict"] == "PASS",
    }


def bench_exports():
    """Export reliability: write every format, then re-read with our own readers."""
    from ..export.mesh_io import (read_3mf, read_glb, read_obj, read_stl, write_3mf,
                                  write_glb, write_obj, write_stl)
    from ..occt_kernel import OCP_AVAILABLE, import_step

    asm = ring_mod.build_ring(ring_mod.RingSpec(head="solitaire"))
    d = OUT / "exports"
    d.mkdir(parents=True, exist_ok=True)
    metal = asm.metal_mesh(0.025)
    rows = []
    t0 = time.time()
    p = d / "metal.stl"
    write_stl(metal, p)
    v = read_stl(p)
    rows.append({"format": "STL", "bytes": p.stat().st_size, "verified": v["ok"],
                 "triangles": v["triangles"], "materials": False})
    p = d / "metal.obj"
    write_obj(metal, p, material={"base_color": [1, 0.766, 0.336], "metallic": 1})
    v = read_obj(p)
    rows.append({"format": "OBJ+MTL", "bytes": p.stat().st_size, "verified": v["ok"],
                 "vertices": v["vertices"], "faces": v["faces"], "mtl_present": v["mtl_present"]})
    p = d / "model.glb"
    write_glb(asm, p)
    v = read_glb(p)
    rows.append({"format": "GLB", "bytes": p.stat().st_size, "verified": v["ok"],
                 "nodes": v["nodes"], "materials": len(v["materials"]),
                 "extensions": v["extensions"]})
    p = d / "metal.3mf"
    write_3mf(asm, p)
    v = read_3mf(p)
    rows.append({"format": "3MF", "bytes": p.stat().st_size, "verified": v["ok"],
                 "objects": v["objects"], "triangles": v["triangles"], "unit": v["unit"]})
    if OCP_AVAILABLE:
        asm.fuse_metal()
        if asm.fused_metal_brep is not None:
            p = d / "metal.step"
            info = asm.fused_metal_brep.export_step(p)
            v = import_step(p)
            rows.append({"format": "STEP", "bytes": p.stat().st_size, "verified": v["ok"],
                         "volume_mm3": round(v["volume"], 3) if v["volume"] else None,
                         "brep_volume_mm3": round(asm.fused_metal_brep.volume(), 3),
                         "valid_after_read": v.get("valid")})
    else:
        rows.append({"format": "STEP", "verified": False, "note": "OCCT unavailable"})
    return {"benchmark": "export reliability", "status": "MEASURED", "category": "export",
            "rows": rows, "seconds": round(time.time() - t0, 2),
            "pass": all(r["verified"] for r in rows)}


def bench_sizing_standards():
    ref = sizing.reference_check()
    return {"benchmark": "ring size standard conformance", "status": "MEASURED",
            "category": "sizing", "max_abs_error_mm": ref["max_abs_error_mm"],
            "tolerance_mm": ref["tolerance_mm"], "pass": ref["pass"],
            "table": ref["rows"]}


def bench_gem_carats():
    rows = []
    for carat in (0.25, 0.5, 1.0, 2.0):
        w = estimate_width_for_carat(carat, "round_brilliant", "diamond")
        from ..cad.gemstone import build_gem
        g = build_gem("round_brilliant", w)
        rows.append({"target_carat": carat, "solved_width_mm": round(w, 3),
                     "achieved_carat": round(g.carat, 4),
                     "depth_mm": round(g.depth_mm, 3),
                     "depth_ratio": round(g.depth_mm / w, 3),
                     "watertight": g.mesh.is_watertight(),
                     "facets": g.facets})
    return {"benchmark": "gemstone carat solver", "status": "MEASURED", "category": "gemstone",
            "rows": rows, "pass": all(abs(r["achieved_carat"] - r["target_carat"]) < 0.02 for r in rows),
            "reference": "a 6.5 mm round brilliant is ~1.00 ct in this system (industry ~6.5 mm)"}


BENCHMARKS = [
    ("A. plain flat band", dict(head="none", band_profile="flat", band_width_mm=2.0,
                                band_thickness_mm=1.8), ""),
    ("B. solitaire diamond ring", dict(head="solitaire", carat=1.0), ""),
    ("C. multi-stone engagement ring", dict(head="three_stone", carat=1.0, side_carat=0.5), ""),
    ("D. engraved ring", dict(head="none", engraving_groove=True, band_profile="flat"),
     "single circumferential groove only - pattern engraving is NOT implemented"),
    ("F. pave ring", dict(head="pave", carat=0.8, pave_count_per_side=4), ""),
    ("G. eternity band", dict(head="eternity", eternity_count=18, band_width_mm=3.0),
     "stones around the full circumference with sphere seats"),
    ("P. small decorative geometry (milgrain)", dict(head="none", milgrain=True),
     "real fused beads, capped at 90 for boolean stability"),
    ("H. signet ring (approximation)", dict(head="none", band_profile="wide_flat",
                                            band_width_mm=6.0, band_thickness_mm=2.2),
     "wide flat band stands in for a signet; the true flat oval face is INCOMPLETE"),
]

UNIMPLEMENTED = [
    ("E. filigree ring", "filigree wire lattice is not implemented"),
    ("I. gold pendant", "see category benchmark 'I/J. pendant' (implemented separately)"),
    ("O. mixed-metal jewellery", "single metal per assembly; multi-metal assignment not implemented"),
]


def run_all(save: bool = True) -> int:
    t_start = time.time()
    results = {
        "meta": {
            "agent_id": capability_report()["agent_id"],
            "app_version": VERSION,
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "cpu_count": __import__("os").cpu_count(),
            "capabilities": capability_report(),
            "protocol": "shared benchmark categories A-R; only computed metrics are reported",
        },
        "ring_benchmarks": [],
        "category_benchmarks": [],
        "special": [],
        "not_implemented": UNIMPLEMENTED,
    }
    print("== ring benchmarks ==")
    for name, kwargs, note in BENCHMARKS:
        try:
            row = _ring_benchmark(name, kwargs, note)
            print(f"  {name:42s} {row['build_seconds']:6.2f}s mass {row['mass_g']:6.2f} g "
                  f"QC {row['qc_verdict']:4s} wt {row['metal_watertight']}")
        except Exception as exc:
            row = {"benchmark": name, "status": "FAILED", "error": f"{type(exc).__name__}: {exc}"}
            print(f"  {name:42s} FAILED {exc}")
        results["ring_benchmarks"].append(row)

    print("== category benchmarks ==")
    for name, builder, note in [
        ("H. signet ring (real builder)", "signet_ring", "round plaque face approximation"),
        ("I/J. pendant with bail", "pendant", "solid body (not shelled)"),
        ("K. cable chain", "cable_chain", "cable links only"),
        ("L. bangle", "bangle", "open arc, clasp not modelled"),
        ("M. hoop earrings", "hoop_earring", "closed torus + post"),
    ]:
        row = _category_benchmark(name, builder, note)
        print(f"  {name:30s} {row.get('status')} {row.get('mass_g')}")
        results["category_benchmarks"].append(row)

    print("== special benchmarks ==")
    for fn in (bench_sizing_standards, bench_gem_carats, bench_size_family,
               bench_reconstruction, bench_design_repair, bench_exports):
        try:
            row = fn()
            print(f"  {row['benchmark']:44s} pass={row.get('pass')}")
        except Exception as exc:
            row = {"benchmark": fn.__name__, "status": "FAILED",
                   "error": f"{type(exc).__name__}: {exc}"}
            print(f"  {fn.__name__:44s} FAILED {exc}")
        results["special"].append(row)

    results["meta"]["total_seconds"] = round(time.time() - t_start, 1)
    if save:
        (OUT / "results.json").write_text(json.dumps(results, indent=2, default=str))
        (OUT / "results.md").write_text(_markdown(results))
        print(f"\nwritten: {OUT/'results.json'}")
        print(f"written: {OUT/'results.md'}")
    return 0


def _markdown(r: dict) -> str:
    lines = ["# JEWELFORGE benchmark results", "",
             f"agent `{r['meta']['agent_id']}` · app {r['meta']['app_version']} · "
             f"{r['meta']['generated_at']} · python {r['meta']['python']}", "",
             "## Ring benchmarks (categories A-H, P)", "",
             "| benchmark | build s | components | metal mm³ | mass g | watertight | QC | wall p05 mm | casting | DMLS |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for row in r["ring_benchmarks"]:
        if row.get("status") == "FAILED":
            lines.append(f"| {row['benchmark']} | FAILED: {row.get('error')} | | | | | | | | |")
            continue
        man = row.get("manufacturing", {})
        lines.append(
            f"| {row['benchmark']} | {row['build_seconds']} | {row['components']} | "
            f"{row['metal_volume_mm3']} | {row['mass_g']} | {row['metal_watertight']} | "
            f"{row['qc_verdict']} ({row['qc_pass']}/{row['qc_total']}) | {row.get('wall_p05_mm')} | "
            f"{man.get('castable_resin_lost_wax')} | {man.get('dmls_metal')} |")
    lines += ["", "## Category benchmarks", "",
              "| benchmark | status | components | mass g | watertight | QC | note |",
              "|---|---|---|---|---|---|---|"]
    for row in r["category_benchmarks"]:
        lines.append(f"| {row['benchmark']} | {row.get('status')} | {row.get('components')} | "
                     f"{row.get('mass_g')} | {row.get('metal_watertight')} | "
                     f"{row.get('qc_verdict')} | {row.get('notes','')} |")
    lines += ["", "## Special benchmarks", ""]
    for row in r["special"]:
        title = row.get("benchmark", "?")
        if row.get("status") == "FAILED":
            lines.append(f"### {title}\n\nFAILED: `{row.get('error')}`\n")
            continue
        lines.append(f"### {title} — pass: **{row.get('pass')}**\n")
        if "max_abs_error_mm" in row:
            lines.append(f"- max ring-size error vs published table: {row['max_abs_error_mm']} mm "
                         f"(tolerance {row['tolerance_mm']} mm)")
        if "rows" in row and title.startswith("gemstone"):
            lines.append("| target ct | width mm | achieved ct | depth ratio | facets |")
            lines.append("|---|---|---|---|---|")
            for x in row["rows"]:
                lines.append(f"| {x['target_carat']} | {x['solved_width_mm']} | "
                             f"{x['achieved_carat']} | {x['depth_ratio']} | {x['facets']} |")
        if title.startswith("Q."):
            lines.append(f"- max inner-diameter error: {row['max_inner_diameter_error_mm']} mm")
            lines.append(f"- stone size preserved in every size: {row['stone_size_preserved_all_sizes']}")
            lines.append("| US | target Ø | built Ø | error mm | stone mm | prongs | mass g |")
            lines.append("|---|---|---|---|---|---|---|")
            for x in row["rows"]:
                lines.append(f"| {x['us']} | {x['target_inner_mm']} | {x['built_inner_mm']} | "
                             f"{x['inner_error_mm']} | {x['stone_width_mm']} | {x['prongs']} | {x['mass_g']} |")
        if title.startswith("R."):
            lines.append(f"- ground truth: {row['ground_truth']}")
            lines.append(f"- measured: {row['measured']}")
            lines.append(f"- outer diameter error: {row['outer_error_pct']} % · "
                         f"inner: {row['inner_error_pct']} %")
        if title.startswith("F2."):
            lines.append(f"- change: {row['change']}")
            lines.append(f"- before: {row['before']}")
            lines.append(f"- after: {row['after']}")
        if title.startswith("export"):
            lines.append("| format | bytes | verified | details |")
            lines.append("|---|---|---|---|")
            for x in row["rows"]:
                detail = {k: v for k, v in x.items() if k not in ("format", "bytes", "verified")}
                lines.append(f"| {x['format']} | {x['bytes']} | {x['verified']} | `{detail}` |")
        lines.append("")
    lines += ["## Not implemented (reported, not hidden)", ""]
    for name, why in r["not_implemented"]:
        lines.append(f"- **{name}**: {why}")
    lines.append("")
    lines.append(f"Total benchmark runtime: {r['meta']['total_seconds']} s")
    return "\n".join(lines) + "\n"
