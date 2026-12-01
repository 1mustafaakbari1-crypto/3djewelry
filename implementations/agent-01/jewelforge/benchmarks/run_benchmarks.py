"""Benchmark harness: categories A-R, measured, reproducible.

Every benchmark runs the real code on real geometry and writes a JSON record next
to a markdown table. Nothing is hard-coded: if a number cannot be measured the
record says `"status": "error"` with the exception.

Usage
    python benchmarks/run_benchmarks.py --out benchmarks/results
    python benchmarks/run_benchmarks.py --only A,B,C --out benchmarks/results

Categories
    A  ring-size resolution + sizing law accuracy
    B  shank profile build (5 profiles) - validity/volume/time
    C  stone geometry (cuts) - volume vs published carat factors
    D  prong/setting generation - part inventory + interference
    E  resizing - delta-radius law and stone preservation
    F  tessellation convergence (volume vs deflection)
    G  mass/inertia against closed-form references
    H  wall thickness: voxel method vs known walls (accuracy study)
    I  manufacturing profile assessment across 8 processes
    J  export verification across 5 formats
    K  repair loop on a deliberately thin design
    L  image analysis (segmentation/measurement) on synthetic ground truth
    M  filigree shield: opening integrity + wall law
    N  robustness: invalid / extreme specs must fail loudly
    O  performance: build + QC + export timings at 3 quality levels
    P  peak memory of a full job
    Q  reproducibility: same spec twice -> identical exported STL hash
    R  honest-gap accounting: every not_applicable/requires_review surfaced
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import resource
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import numpy as np


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def timeit(fn, *a, **kw):
    t0 = time.perf_counter()
    v = fn(*a, **kw)
    return v, round(time.perf_counter() - t0, 4)


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for c in iter(lambda: fh.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def ring(**kw):
    from core.cad import ring as R
    base = dict(profile="flat", width_mm=2.2, thickness_mm=1.7, setting="none")
    base.update(kw)
    return R.RingSpec(**base)


def build(spec, sections=24, tess_tol=0.1):
    from core.cad import ring as R
    return R.build_ring(spec, sections=sections, tess_tol=tess_tol)


def prepared(spec, sections=24, tess_tol=0.1):
    from core.manufacturing import prepare as prep
    asm = build(spec, sections, tess_tol)
    pr = prep.build_manufacturing_solid(asm, tess_tol=tess_tol)
    return asm, pr


# ---------------------------------------------------------------------------
# A - ring sizes
# ---------------------------------------------------------------------------
def bench_A():
    from core.standards import ring_sizes as rs
    rows = []
    for us in (3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13):
        s = rs.resolve(us, "us")
        pred_c = 36.537 + 2.5535 * us
        pred_d = pred_c / math.pi
        rows.append({"us": us, "diameter_mm": round(s.inner_diameter_mm, 4),
                     "circumference_mm": round(s.inner_circumference_mm, 4),
                     "law_diameter_mm": round(pred_d, 4),
                     "error_mm": round(s.inner_diameter_mm - pred_d, 4)})
    errs = np.abs([r["error_mm"] for r in rows])
    return {"rows": rows, "max_law_error_mm": round(float(errs.max()), 4),
            "mean_law_error_mm": round(float(errs.mean()), 4),
            "tolerance_mm": rs.SIZE_TOLERANCE_MM,
            "pass": bool(errs.max() <= rs.SIZE_TOLERANCE_MM + 1e-9)}


# ---------------------------------------------------------------------------
# B - shank profiles
# ---------------------------------------------------------------------------
def bench_B():
    from core.cad import occt as K
    rows = []
    for prof in ("flat", "rounded", "comfort_fit", "knife_edge", "wide_band"):
        spec = ring(profile=prof, width_mm=2.4 if prof == "wide_band" else 2.2)
        try:
            asm, dt = timeit(build, spec, 32, 0.1)
            sh = asm.parts[0]
            lo, hi = K.bounding_box(sh.shape)
            rows.append({"profile": prof, "ok": True, "seconds": dt,
                         "volume_mm3": round(K.volume_mm3(sh.shape), 3),
                         "solids": K.solid_count(sh.shape), "valid": K.is_valid(sh.shape),
                         "width_mm": round(float(hi[2] - lo[2]), 3),
                         "outer_diameter_mm": round(float(hi[0] - lo[0]), 3)})
        except Exception as exc:  # noqa: BLE001
            rows.append({"profile": prof, "ok": False, "error": repr(exc)})
    return {"rows": rows, "all_valid": all(r.get("ok") and r.get("valid") for r in rows)}


# ---------------------------------------------------------------------------
# C - stone geometry vs published carat factors
# ---------------------------------------------------------------------------
def bench_C():
    from core.cad import stones, ring as R
    # Published round-brilliant carat factor: weight(ct) ~= diameter(mm)^2 * 0.0061
    # for a well-proportioned round brilliant (widely used trade approximation).
    rows = []
    for cut, d in (("round_brilliant", 6.5), ("round_brilliant", 4.0),
                   ("round_brilliant", 8.0)):
        spec = R.RingSpec(stone_cut=cut, stone_diameter_mm=d, setting="none")
        m = stones.stone_local(spec) if hasattr(stones, "stone_local") else R.stone_local(spec)
        v_mm3 = float(abs(__import__("trimesh").Trimesh(m.vertices, m.faces).volume))
        carat = v_mm3 * 3.515e-3   # diamond 3.515 g/cm3
        trade = d ** 2 * 0.0061
        rows.append({"cut": cut, "diameter_mm": d, "volume_mm3": round(v_mm3, 4),
                     "carat_modelled": round(carat, 4), "carat_trade_rule": round(trade, 4),
                     "ratio": round(carat / trade, 4)})
    return {"rows": rows,
            "note": "the trade rule d^2 x 0.0061 is an industry approximation for a "
                    "well-proportioned brilliant; the model's own proportions "
                    "(table/crown/pavilion from core/cad/stones.py) explain the ratio"}


# ---------------------------------------------------------------------------
# D - prong / setting generation
# ---------------------------------------------------------------------------
def bench_D():
    from core.project.pipeline import interference_report
    rows = []
    for setting in ("four_prong", "six_prong", "bezel"):
        try:
            asm, dt = timeit(build, ring(setting=setting, stone_diameter_mm=6.5), 24, 0.08)
            kinds = {}
            for p in asm.parts:
                kinds[p.kind] = kinds.get(p.kind, 0) + 1
            ir = interference_report(asm)
            rows.append({"setting": setting, "ok": True, "seconds": dt, "parts": kinds,
                         "worst_interference_mm3": ir["worst_mm3"],
                         "interference_ok": ir["ok"]})
        except Exception as exc:  # noqa: BLE001
            rows.append({"setting": setting, "ok": False, "error": repr(exc)})
    return {"rows": rows}


# ---------------------------------------------------------------------------
# E - resizing law
# ---------------------------------------------------------------------------
def bench_E():
    from core.cad import ring as R
    from core.cad import occt as K
    out = []
    for base_us, target_us in ((7, 9), (7, 11), (6, 8)):
        spec = R.RingSpec(size_value=base_us, profile="flat", width_mm=2.2,
                          thickness_mm=1.7, setting="none")
        asm0 = build(spec, 24, 0.1)
        v0 = K.volume_mm3(asm0.parts[0].shape)
        r0 = spec.resolved_inner_diameter() / 2
        spec2 = R.RingSpec(size_value=target_us, profile="flat", width_mm=2.2,
                           thickness_mm=1.7, setting="none")
        asm1 = build(spec2, 24, 0.1)
        v1 = K.volume_mm3(asm1.parts[0].shape)
        dr = spec2.resolved_inner_diameter() / 2 - r0
        pred = 2 * math.pi * dr * (spec.width_mm * spec.thickness_mm)
        out.append({"from_us": base_us, "to_us": target_us, "delta_r_mm": round(dr, 4),
                    "volume_change_mm3": round(v1 - v0, 4),
                    "law_prediction_mm3": round(pred, 4),
                    "rel_error": round(abs((v1 - v0) - pred) / pred, 4)})
    # stone preservation on a solitaire
    s7 = R.RingSpec(size_value=7, setting="four_prong", stone_diameter_mm=6.5,
                    width_mm=2.2, thickness_mm=1.6)
    asm7 = build(s7, 24, 0.1)
    s9 = R.RingSpec(size_value=9, setting="four_prong", stone_diameter_mm=6.5,
                    width_mm=2.2, thickness_mm=1.6)
    asm9 = build(s9, 24, 0.1)
    def stone_bounds(asm):
        from core.cad import occt as K2
        st = [p for p in asm.parts if p.kind == "stone"][0]
        lo, hi = st.mesh.bounds()
        return np.round(hi - lo, 4).tolist()
    return {"rows": out, "stone_dims_us7": stone_bounds(asm7),
            "stone_dims_us9": stone_bounds(asm9),
            "stone_unchanged": bool(np.allclose(stone_bounds(asm7), stone_bounds(asm9),
                                                atol=1e-4))}


# ---------------------------------------------------------------------------
# F - tessellation convergence
# ---------------------------------------------------------------------------
def bench_F():
    from core.cad import occt as K
    from core.geometry import validate as V
    spec = ring(setting="none", thickness_mm=1.7)
    asm = build(spec, 32, 0.1)
    ref = K.volume_mm3(asm.parts[0].shape)
    rows = []
    for tol in (0.2, 0.1, 0.05, 0.02, 0.01):
        m = K.tessellate(asm.parts[0].shape, tol, 0.3)
        tm = V.to_trimesh(m)
        rows.append({"deflection_mm": tol, "triangles": m.tri_count,
                     "mesh_volume_mm3": round(float(abs(tm.volume)), 4),
                     "rel_error": round(abs(abs(tm.volume) - ref) / ref, 6)})
    return {"brep_volume_mm3": round(ref, 4), "rows": rows,
            "monotone_error": all(rows[i]["rel_error"] >= rows[i + 1]["rel_error"] - 1e-6
                                  for i in range(len(rows) - 1))}


# ---------------------------------------------------------------------------
# G - mass / inertia vs closed form
# ---------------------------------------------------------------------------
def bench_G():
    from core.physics import properties as P
    from core.geometry.mesh import MeshData
    from core.cad import occt as K
    import trimesh

    def cube_mesh(a=10.0):
        tm = trimesh.creation.box(extents=(a, a, a))
        return MeshData(np.asarray(tm.vertices, float), np.asarray(tm.faces, np.int64),
                        "unit_density", "cube")

    m = cube_mesh(10.0)
    res = P.mesh_inertia(m, density_g_per_mm3=1e-3)
    Ixx = res["inertia_g_mm2"]["Ixx"]
    # m = 1 g/cm3 * 1000 mm3 = 1 g ; I = m a^2 / 6
    expected = 1.0 * 100.0 / 6.0
    # sphere
    import trimesh as _t
    sph = _t.creation.icosphere(subdivisions=5, radius=8.0)
    ms = MeshData(np.asarray(sph.vertices, float), np.asarray(sph.faces, np.int64),
                  "unit_density", "sphere")
    r2 = P.mesh_inertia(ms, density_g_per_mm3=1e-3)
    m_sphere = r2["mass_g"]
    expected_sphere = 0.4 * m_sphere * 64.0
    return {
        "cube": {"Ixx_g_mm2": round(Ixx, 6), "expected": round(expected, 6),
                 "rel_error": round(abs(Ixx - expected) / expected, 6),
                 "offdiag": [round(res["inertia_g_mm2"][k], 6) for k in ("Ixy", "Ixz", "Iyz")]},
        "sphere": {"Izz_g_mm2": round(r2["inertia_g_mm2"]["Izz"], 4),
                   "expected": round(expected_sphere, 4),
                   "rel_error": round(abs(r2["inertia_g_mm2"]["Izz"] - expected_sphere)
                                      / expected_sphere, 4)},
        "methods": {"volume": res.get("volume_method"), "inertia": res.get("inertia_method")},
    }


# ---------------------------------------------------------------------------
# H - wall-thickness accuracy study
# ---------------------------------------------------------------------------
def bench_H():
    from core.geometry import validate as V
    from core.cad import occt as K
    rows = []
    for t in (0.6, 0.9, 1.3, 1.8, 2.4):
        spec = ring(profile="flat", thickness_mm=t, width_mm=2.4, setting="none")
        asm = build(spec, 24, 0.08)
        pr = __import__("core.manufacturing.prepare", fromlist=["x"]).build_manufacturing_solid(
            asm, tess_tol=0.08)
        th = V.wall_thickness_samples(pr.mesh, pitch_mm=0.12)
        rows.append({"true_thickness_mm": t, "measured_p01_mm": th["p01_mm"],
                     "measured_median_mm": th["median_mm"],
                     "error_mm": round(th["p01_mm"] - t, 4),
                     "rel_error": round((th["p01_mm"] - t) / t, 4),
                     "pitch_mm": th["pitch_mm"]})
    errs = [abs(r["rel_error"]) for r in rows]
    return {"rows": rows, "max_abs_rel_error": round(max(errs), 4),
            "method": "local thickness = 2 x inscribed sphere radius on medial voxels"}


# ---------------------------------------------------------------------------
# I - manufacturing profiles
# ---------------------------------------------------------------------------
def bench_I():
    from core.cad import filigree as F
    from core.manufacturing import prepare as prep
    from core.manufacturing import profiles as mp
    spec = F.FiligreeSpec(shell_height_mm=18.0, wrap_deg=120, opening_rows=5,
                          opening_cols=4, opening_size_mm=1.2, shell_wall_mm=1.0,
                          width_mm=1.8, thickness_mm=1.3, bead_mm=1.2)
    asm = F.build_filigree_shield(spec, sections=20, tess_tol=0.1, shell_mode="loft")
    pr = prep.build_manufacturing_solid(asm, tess_tol=0.1)
    ctx = pr.to_dict(); ctx["mesh"] = pr.mesh
    rows = []
    for pid in mp.load_profiles():
        a = mp.assess(asm, pid, prepared=ctx).to_dict()
        fails = [r["id"] for r in a["rules"] if r["status"] == "fail"]
        rows.append({"profile": pid, "verification": a["verification"],
                     "release_status": a["release_status"],
                     "release_level": a["release_level"],
                     "failed": fails,
                     "not_applicable": [r["id"] for r in a["rules"]
                                        if r["status"] == "not_applicable"]})
    return {"volume_mm3": round(pr.volume_mm3, 2), "rows": rows,
            "all_require_approval": all(r["release_level"] < 5 for r in rows)}


# ---------------------------------------------------------------------------
# J - export verification
# ---------------------------------------------------------------------------
def bench_J(out_dir):
    from core.cad import filigree as F
    from core.manufacturing import prepare as prep
    from core.export import pipeline as ex
    spec = F.FiligreeSpec(shell_height_mm=16.0, wrap_deg=110, opening_rows=4,
                          opening_cols=4, opening_size_mm=1.2, shell_wall_mm=1.0,
                          width_mm=1.8, thickness_mm=1.3, bead_mm=1.0)
    asm = F.build_filigree_shield(spec, sections=16, tess_tol=0.12, shell_mode="loft")
    pr = prep.build_manufacturing_solid(asm, tess_tol=0.12)
    mats = {"gold_18k_yellow": {"kind": "metal", "color_linear_rgb": [1.0, 0.77, 0.34],
                               "metalness": 1.0, "roughness_polished": 0.07}}
    os.makedirs(out_dir, exist_ok=True)
    rows = []
    for fmt, fn in (("stl", lambda p: ex.export_mesh_stl(pr.mesh, p)),
                    ("step", lambda p: ex.export_step(pr.shape, p)),
                    ("glb", lambda p: ex.export_glb(asm, p, materials=mats)),
                    ("3mf", lambda p: ex.export_3mf(asm, p, materials=mats)),
                    ("obj", lambda p: ex.export_obj(asm, p, materials=mats))):
        p = os.path.join(out_dir, f"bench.{fmt}")
        try:
            r, dt = timeit(fn, p)
            d = r.to_dict()
            rows.append({"format": fmt, "verified": d.get("verified"),
                         "seconds": dt, "bytes": os.path.getsize(p),
                         "sha256": sha256(p)[:16],
                         "verification": d.get("verification")})
        except Exception as exc:  # noqa: BLE001
            rows.append({"format": fmt, "verified": False, "error": repr(exc)})
    return {"rows": rows, "all_verified": all(r.get("verified") for r in rows)}


# ---------------------------------------------------------------------------
# K - repair loop
# ---------------------------------------------------------------------------
def bench_K():
    from core.project import pipeline as P
    # a deliberately thin design that must fail the castable profile
    rep = P.run_pipeline({"profile": "flat", "width_mm": 1.6, "thickness_mm": 0.6,
                          "setting": "none", "size_value": 7},
                         profile_id="formlabs_castable_wax_resin_v1",
                         out_dir=os.path.join(HERE, "results", "job_repair"),
                         sections=16, tess_tol=0.1, repair=True, export_formats=("stl",))
    rl = rep["repair"]
    return {"initial_failed": [g for g in rep["summary"]["honest_gaps"] if "fail" in g][:3],
            "repair_attempted": rl["attempted"], "rounds": len(rl["rounds"]),
            "applied": rl["applied"], "resolved": rl.get("resolved", False),
            "final_levels": {k: v["passed"] for k, v in
                             rep["summary"]["release_levels"].items() if k.startswith("LEVEL")}}


# ---------------------------------------------------------------------------
# L - image analysis on synthetic ground truth
# ---------------------------------------------------------------------------
def bench_L():
    import io
    from PIL import Image, ImageDraw
    from core.reconstruction import image_analysis as IA
    results = []
    for size, R_, t_ in ((420, 140, 26), (320, 100, 18), (600, 200, 40)):
        img = Image.new("RGB", (size, size), (238, 238, 240))
        d = ImageDraw.Draw(img)
        c = size // 2
        d.ellipse([c - R_, c - R_, c + R_, c + R_], fill=(212, 175, 55))
        d.ellipse([c - R_ + t_, c - R_ + t_, c + R_ - t_, c + R_ - t_], fill=(238, 238, 240))
        buf = io.BytesIO(); img.save(buf, "PNG")
        r = IA.analyse_image(buf.getvalue(), "synthetic.png", known_ring_size_mm=17.3)
        sil = r["silhouette"]
        true_hole = 1 - ((R_ - t_) / R_) ** 2
        results.append({"size_px": size, "category": r["classification"]["resolved_category"],
                        "bbox_err_px": abs(sil["bbox_px"]["w"] - 2 * R_),
                        "hole_measured": sil["hole_fraction"],
                        "hole_expected_in_bbox": round(true_hole * (2 * R_ / size) ** 2, 4),
                        "symmetry": sil["symmetry_score"]})
    return {"rows": results,
            "note": "synthetic images with known geometry: this measures the PIPELINE, "
                    "not accuracy on real photographs"}


# ---------------------------------------------------------------------------
# M - filigree shield integrity
# ---------------------------------------------------------------------------
def bench_M():
    from core.cad import filigree as F
    from core.manufacturing import prepare as prep
    from core.geometry import validate as V
    rows = []
    for wall in (0.9, 1.0, 1.2):
        spec = F.FiligreeSpec(shell_height_mm=16.0, wrap_deg=110, opening_rows=4,
                              opening_cols=4, opening_size_mm=1.3, shell_wall_mm=wall,
                              min_web_mm=0.95, width_mm=1.8, thickness_mm=1.3, bead_mm=1.0)
        asm, dt = timeit(F.build_filigree_shield, spec, sections=16, tess_tol=0.12,
                         shell_mode="loft")
        pr = prep.build_manufacturing_solid(asm, tess_tol=0.12)
        op = F.verify_openings(asm, spec)
        th = V.wall_thickness_samples(pr.mesh, pitch_mm=0.12)
        rows.append({"shell_wall_mm": wall, "seconds": dt, "bodies": pr.solid_count,
                     "openings_open": op["openings_open"],
                     "openings_planned": op["openings_planned"],
                     "measured_p01_mm": th["p01_mm"], "measured_median_mm": th["median_mm"]})
    return {"rows": rows,
            "all_open": all(r["openings_open"] == r["openings_planned"] for r in rows),
            "all_one_body": all(r["bodies"] == 1 for r in rows)}


# ---------------------------------------------------------------------------
# N - robustness
# ---------------------------------------------------------------------------
def bench_N():
    from core.cad import ring as R
    cases = [
        ("negative width", dict(width_mm=-2)),
        ("zero thickness", dict(thickness_mm=0)),
        ("absurd size", dict(size_value=140)),
        ("unknown profile", dict(profile="not_a_profile")),
        ("stone bigger than ring", dict(stone_diameter_mm=40, setting="four_prong")),
    ]
    rows = []
    for name, kw in cases:
        try:
            spec = R.RingSpec(**kw)
            R.build_ring(spec, sections=8, tess_tol=0.3)
            rows.append({"case": name, "raised": False,
                         "verdict": "SILENTLY ACCEPTED - a validation gap"})
        except Exception as exc:  # noqa: BLE001
            rows.append({"case": name, "raised": True,
                         "error": f"{type(exc).__name__}: {str(exc)[:120]}"})
    return {"rows": rows, "all_reject": all(r["raised"] for r in rows)}


# ---------------------------------------------------------------------------
# O - performance at three quality levels
# ---------------------------------------------------------------------------
def bench_O():
    from core.cad import ring as R
    from core.manufacturing import prepare as prep
    from core.export import pipeline as ex
    from core.geometry import validate as V
    spec = R.RingSpec(profile="flat", width_mm=2.2, thickness_mm=1.7,
                      setting="four_prong", stone_diameter_mm=6.5, size_value=7)
    rows = []
    for name, sections, tess in (("draft", 16, 0.12), ("standard", 32, 0.05),
                                 ("fine", 48, 0.03)):
        t0 = time.perf_counter()
        asm = R.build_ring(spec, sections=sections, tess_tol=tess)
        t_build = time.perf_counter() - t0
        t0 = time.perf_counter()
        pr = prep.build_manufacturing_solid(asm, tess_tol=tess)
        t_prep = time.perf_counter() - t0
        t0 = time.perf_counter()
        V.check_mesh(pr.mesh)
        V.wall_thickness_samples(pr.mesh, pitch_mm=0.15)
        t_qc = time.perf_counter() - t0
        t0 = time.perf_counter()
        ex.export_glb(asm, os.path.join(HERE, "results", "perf.glb"))
        ex.export_mesh_stl(pr.mesh, os.path.join(HERE, "results", "perf.stl"))
        t_exp = time.perf_counter() - t0
        rows.append({"quality": name, "sections": sections, "tess_tol": tess,
                     "build_s": round(t_build, 2), "prepare_s": round(t_prep, 2),
                     "qc_s": round(t_qc, 2), "export_s": round(t_exp, 2),
                     "total_s": round(t_build + t_prep + t_qc + t_exp, 2),
                     "volume_mm3": round(pr.volume_mm3, 2),
                     "triangles": pr.mesh.tri_count})
    return {"rows": rows}


# ---------------------------------------------------------------------------
# P - peak memory
# ---------------------------------------------------------------------------
def bench_P():
    from core.cad import filigree as F
    from core.manufacturing import prepare as prep
    from core.geometry import validate as V
    before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    spec = F.FiligreeSpec(shell_height_mm=18.0, wrap_deg=120, opening_rows=5,
                          opening_cols=4, opening_size_mm=1.2, shell_wall_mm=1.0,
                          width_mm=1.8, thickness_mm=1.3, bead_mm=1.2)
    asm = F.build_filigree_shield(spec, sections=24, tess_tol=0.06, shell_mode="loft")
    pr = prep.build_manufacturing_solid(asm, tess_tol=0.06)
    V.check_mesh(pr.mesh)
    V.wall_thickness_samples(pr.mesh, pitch_mm=0.12)   # the voxel path is the peak
    after = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return {"peak_rss_mb": round(after / 1024.0, 1),
            "delta_mb": round((after - before) / 1024.0, 1),
            "note": "ru_maxrss is the process peak (KB on Linux); the voxel wall-"
                    "thickness pass dominates"}


# ---------------------------------------------------------------------------
# Q - reproducibility
# ---------------------------------------------------------------------------
def bench_Q():
    from core.cad import ring as R
    from core.manufacturing import prepare as prep
    from core.export import pipeline as ex
    spec = R.RingSpec(profile="flat", width_mm=2.2, thickness_mm=1.7,
                      setting="four_prong", stone_diameter_mm=6.5, size_value=7)
    hashes, vols = [], []
    for i in range(2):
        asm = R.build_ring(spec, sections=24, tess_tol=0.1)
        pr = prep.build_manufacturing_solid(asm, tess_tol=0.1)
        p = os.path.join(HERE, "results", f"repro_{i}.stl")
        ex.export_mesh_stl(pr.mesh, p)
        hashes.append(sha256(p))
        vols.append(round(pr.volume_mm3, 6))
    return {"hashes": hashes, "identical": hashes[0] == hashes[1],
            "volumes": vols, "volume_identical": vols[0] == vols[1],
            "note": "byte-identical output is required for traceability: two runs of "
                    "the same spec must produce the same file"}


# ---------------------------------------------------------------------------
# R - honest-gap accounting
# ---------------------------------------------------------------------------
def bench_R():
    from core.cad import filigree as F
    from core.manufacturing import prepare as prep
    from core.manufacturing import profiles as mp
    spec = F.FiligreeSpec(shell_height_mm=16.0, wrap_deg=110, opening_rows=4,
                          opening_cols=4, opening_size_mm=1.2, shell_wall_mm=1.0,
                          width_mm=1.8, thickness_mm=1.3, bead_mm=1.0)
    asm = F.build_filigree_shield(spec, sections=16, tess_tol=0.12, shell_mode="loft")
    pr = prep.build_manufacturing_solid(asm, tess_tol=0.12)
    ctx = pr.to_dict(); ctx["mesh"] = pr.mesh
    a = mp.assess(asm, "cnc_milling_generic", prepared=ctx).to_dict()
    rows = [{"rule": r["id"], "status": r["status"],
             "has_method": bool(r.get("method")),
             "has_details": bool(r.get("details"))} for r in a["rules"]]
    non_pass = [r for r in rows if r["status"] != "pass"]
    return {"rows": rows,
            "non_pass_all_explained": all(r["has_method"] or r["has_details"]
                                          for r in non_pass),
            "non_pass_count": len(non_pass),
            "disclaimer_present": bool(a.get("disclaimer"))}


# ---------------------------------------------------------------------------
# runner
# ---------------------------------------------------------------------------
BENCHES = {"A": bench_A, "B": bench_B, "C": bench_C, "D": bench_D, "E": bench_E,
           "F": bench_F, "G": bench_G, "H": bench_H, "I": bench_I,
           "K": bench_K, "L": bench_L, "M": bench_M, "N": bench_N,
           "O": bench_O, "P": bench_P, "Q": bench_Q, "R": bench_R}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(HERE, "results"))
    ap.add_argument("--only", default=None, help="comma separated category letters")
    args = ap.parse_args(argv)
    os.makedirs(args.out, exist_ok=True)
    wanted = list(BENCHES) if not args.only else [c.strip().upper() for c in
                                                 args.only.split(",") if c.strip()]
    path = os.path.join(args.out, "benchmarks.json")
    # Load any previous results so categories can be run in separate processes.
    # WHY: categories D/E/I/M allocate a lot of voxel memory; running A-R in one
    # process got the run OOM-killed at M and lost EVERY result because the JSON
    # was only written at the end. Each category is now flushed to disk as soon as
    # it finishes, and a re-run merges into what is already there.
    results = {}
    if os.path.exists(path):
        try:
            with open(path) as fh:
                results = json.load(fh).get("categories", {})
        except Exception:
            results = {}

    def _flush():
        payload = {"schema": "jewelforge.benchmarks/1",
                   "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                   "platform": sys.platform, "python": sys.version.split()[0],
                   "categories": results}
        with open(path, "w") as fh:
            json.dump(payload, fh, indent=1, default=str)
        return payload

    for key in wanted:
        fn = BENCHES.get(key)
        if fn is None and key == "J":
            fn = lambda: bench_J(args.out)  # noqa: E731
        if fn is None:
            results[key] = {"status": "not_implemented"}
            continue
        print(f"[{key}] running…", flush=True)
        t0 = time.perf_counter()
        try:
            data = fn()
            data["status"] = "ok"
        except Exception as exc:  # noqa: BLE001
            data = {"status": "error", "error": f"{type(exc).__name__}: {exc}",
                    "traceback": traceback.format_exc(limit=4)}
        data["seconds"] = round(time.perf_counter() - t0, 2)
        results[key] = data
        _flush()
        print(f"[{key}] {data['status']} in {data['seconds']}s", flush=True)
    payload = _flush()
    print("wrote", path)
    return payload


if __name__ == "__main__":
    main()
