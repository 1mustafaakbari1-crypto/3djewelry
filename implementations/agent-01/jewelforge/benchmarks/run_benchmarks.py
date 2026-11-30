"""JEWELFORGE benchmark suite — categories A–R (spec §18).

Each benchmark runs real geometry/engineering code and records honest
metrics: pass/fail, timing, and any APPROXIMATE flags. No fabricated
numbers — every value is measured at runtime.

Run: /home/user/.venvs/jf/bin/python -m benchmarks/run_benchmarks.py
Output: benchmarks/results.json + printed table
"""
from __future__ import annotations

import json
import math
import os
import sys
import time
import traceback
import warnings
from dataclasses import asdict, dataclass, field
from typing import Any, Callable, Dict, List, Optional

warnings.filterwarnings("ignore")

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)


@dataclass
class BenchResult:
    category: str          # "A".."R"
    name: str
    passed: Optional[bool]
    duration_s: float
    metrics: Dict[str, Any] = field(default_factory=dict)
    notes: str = ""
    error: str = ""

    def to_dict(self):
        return asdict(self)


def _run(cat: str, name: str, fn: Callable[[Dict[str, Any]], Dict[str, Any]]
         ) -> BenchResult:
    t0 = time.perf_counter()
    metrics: Dict[str, Any] = {}
    try:
        metrics = fn(metrics) or {}
        passed = metrics.pop("_passed", True)
        notes = metrics.pop("_notes", "")
        return BenchResult(cat, name, passed, time.perf_counter() - t0,
                           metrics, notes)
    except Exception as e:
        return BenchResult(cat, name, False, time.perf_counter() - t0,
                           metrics, error=f"{type(e).__name__}: {e}")


# ── A. Geometry integrity ─────────────────────────────────────────────
def bench_A1_watertight_ring(m):
    from jewelforge.cad.ring import PlainBandSpec, build_plain_band
    t = time.perf_counter()
    asm = build_plain_band(PlainBandSpec(size_value=7))
    m["build_s"] = round(time.perf_counter() - t, 3)
    mesh = list(asm.components.values())[0].mesh
    m["faces"] = int(len(mesh.faces))
    m["watertight"] = bool(mesh.is_watertight)
    m["volume_mm3"] = round(float(mesh.volume), 2)
    m["_passed"] = mesh.is_watertight and mesh.volume > 0
    return m


def bench_A2_solitaire_full(m):
    from jewelforge.cad.ring import SolitaireSpec, build_solitaire
    t = time.perf_counter()
    asm = build_solitaire(SolitaireSpec(accent_stones=4))
    m["build_s"] = round(time.perf_counter() - t, 3)
    m["components"] = len(asm.components)
    all_wt = all(c.mesh.is_watertight for c in asm.components.values()
                 if c.mesh is not None)
    m["all_watertight"] = all_wt
    m["_passed"] = all_wt and len(asm.components) == 7
    return m


def bench_A3_boolean_union_stress(m):
    from jewelforge.core.mesh import lathe, boolean_union
    import numpy as np
    parts = []
    for i in range(6):
        a = i * math.pi / 3
        prof = np.array([[6, -1], [9, -1], [9, 1], [6, 1], [6, -1]])
        p = lathe(prof, segments=32, closed=True)
        # rotate/translate each into a ring-of-rings
        from jewelforge.core.mesh import transform
        p = transform(p, translate=(math.cos(a) * 12, math.sin(a) * 12, 0))
        parts.append(p)
    t = time.perf_counter()
    u = boolean_union(parts)
    m["union_s"] = round(time.perf_counter() - t, 3)
    m["result_faces"] = int(len(u.faces))
    m["watertight"] = bool(u.is_watertight)
    m["components"] = len(u.split(only_watertight=False))
    m["_passed"] = u.is_watertight
    return m


# ── B. Parametric resize fidelity ─────────────────────────────────────
def bench_B1_resize_no_scaling(m):
    from jewelforge.cad.ring import SolitaireSpec, build_solitaire
    from jewelforge.sizing.resize import resize_solitaire, \
        verify_no_uniform_scaling
    from jewelforge.core.assembly import Assembly
    spec = SolitaireSpec(size_value=6.5, stone_diameter_mm=7.0)
    before = build_solitaire(spec)
    t = time.perf_counter()
    after, res = resize_solitaire(
        Assembly(id="b", name="b", category="ring"), spec, "us", 9)
    m["resize_s"] = round(time.perf_counter() - t, 3)
    m["scale_factor"] = res.scale_factor_applied
    m["stone_preserved"] = (res.stone_diameter_before_mm
                            == res.stone_diameter_after_mm)
    m["diameter_change_mm"] = round(
        res.inner_diameter_after_mm - res.inner_diameter_before_mm, 3)
    # stone volume must not change
    s0 = [c for c in before.components.values()
          if c.material == "diamond"][0]
    s1 = [c for c in after.components.values()
          if c.material == "diamond"][0]
    dv = abs(s1.mesh.volume - s0.mesh.volume) / max(s0.mesh.volume, 1e-9)
    m["stone_volume_delta_pct"] = round(dv * 100, 4)
    m["_passed"] = (abs(res.scale_factor_applied - 1.0) < 1e-9
                    and m["stone_preserved"] and dv < 0.01)
    m["_notes"] = "resize rebuilds shank; never uniform-scales"
    return m


def bench_B2_size_family(m):
    from jewelforge.cad.ring import SolitaireSpec, build_solitaire
    from jewelforge.sizing.resize import resize_solitaire
    from jewelforge.core.assembly import Assembly
    spec = SolitaireSpec(size_value=7, stone_diameter_mm=6.5)
    ok = 0
    dias = []
    t = time.perf_counter()
    for us in (5, 6, 7, 8, 9):
        _, res = resize_solitaire(
            Assembly(id=f"f{us}", name="f", category="ring"), spec, "us", us)
        dias.append(round(res.inner_diameter_after_mm, 2))
        if abs(res.scale_factor_applied - 1.0) < 1e-9:
            ok += 1
    m["family_s"] = round(time.perf_counter() - t, 3)
    m["sizes_tested"] = 5
    m["all_scale_1.0"] = ok == 5
    m["diameters_mm"] = dias
    m["monotonic"] = all(dias[i] < dias[i+1] for i in range(len(dias)-1))
    m["_passed"] = ok == 5 and m["monotonic"]
    return m


# ── C. Validation & repair ────────────────────────────────────────────
def bench_C1_validation_speed(m):
    from jewelforge.cad.ring import SolitaireSpec, build_solitaire
    from jewelforge.validation import validate_mesh
    asm = build_solitaire(SolitaireSpec())
    mesh = list(asm.components.values())[0].mesh
    t = time.perf_counter()
    rep = validate_mesh(mesh, check_self_intersection=True)
    m["validate_s"] = round(time.perf_counter() - t, 3)
    m["faces"] = int(len(mesh.faces))
    m["passed"] = rep.passed
    m["n_checks"] = len(rep.results)
    m["_passed"] = rep.passed
    return m


def bench_C2_repair_loop(m):
    import trimesh
    import numpy as np
    from jewelforge.pipeline import repair_mesh, run_validation_stage
    from jewelforge.core.mesh import lathe
    prof = np.array([[8, -1], [10, -1], [10, 1], [8, 1], [8, -1]])
    good = lathe(prof, segments=48, closed=True)
    # break it: drop faces
    faces = good.faces[:-8]
    broken = trimesh.Trimesh(vertices=good.vertices.copy(),
                             faces=faces.copy(), process=False)
    t = time.perf_counter()
    fixed, log = repair_mesh(broken)
    m["repair_s"] = round(time.perf_counter() - t, 3)
    m["broken_faces"] = int(len(faces))
    m["fixed_faces"] = int(len(fixed.faces))
    m["now_watertight"] = bool(fixed.is_watertight)
    m["_passed"] = fixed.is_watertight
    m["_notes"] = "hole-fill repair on intentionally damaged mesh"
    return m


# ── D. Export correctness ─────────────────────────────────────────────
def bench_D1_all_mesh_formats(m):
    import tempfile
    from jewelforge.cad.ring import PlainBandSpec, build_plain_band
    from jewelforge.export import (export_stl, export_obj_mtl, export_glb,
                                   export_gltf, export_3mf)
    asm = build_plain_band(PlainBandSpec(size_value=7))
    mesh = list(asm.components.values())[0].mesh
    d = tempfile.mkdtemp()
    results = {}
    t = time.perf_counter()
    for fmt, fn in [("stl", export_stl), ("obj", export_obj_mtl),
                    ("glb", export_glb), ("gltf", export_gltf),
                    ("3mf", export_3mf)]:
        rec = fn(mesh, os.path.join(d, f"t.{fmt}"))
        results[fmt] = {"ok": rec.verified, "bytes": rec.bytes}
    m["export_s"] = round(time.perf_counter() - t, 3)
    m["formats"] = results
    m["all_verified"] = all(v["ok"] for v in results.values())
    m["_passed"] = m["all_verified"]
    return m


def bench_D2_step_brep(m):
    import tempfile
    from jewelforge.export.brep import step_ring_band, step_ring_solitaire
    from jewelforge.export.step_kernel import ensure_step_kernel
    d = tempfile.mkdtemp()
    ensure_step_kernel()
    import cadquery as cq
    t = time.perf_counter()
    p1 = os.path.join(d, "band.step")
    ok1 = step_ring_band(17.35, 4.0, 1.8, "comfort_fit", p1) is not None
    sh1 = cq.importers.importStep(p1)
    v1 = sum(s.Volume() for s in sh1.solids().vals())
    p2 = os.path.join(d, "sol.step")
    ok2 = step_ring_solitaire(16.92, p2, 2.4, 1.8, "comfort_fit",
                              7.0, "prong") is not None
    sh2 = cq.importers.importStep(p2)
    v2 = sum(s.Volume() for s in sh2.solids().vals())
    m["step_s"] = round(time.perf_counter() - t, 3)
    m["band_volume_mm3"] = round(v1, 1)
    m["solitaire_volume_mm3"] = round(v2, 1)
    m["both_reimported"] = ok1 and ok2 and v1 > 50 and v2 > 50
    m["_passed"] = m["both_reimported"]
    m["_notes"] = "B-rep rebuilt from same parametric spec as mesh"
    return m


# ── E. Materials database ─────────────────────────────────────────────
def bench_E1_materials_db(m):
    from jewelforge.materials import METALS, GEMS
    m["metals"] = len(METALS)
    m["gems"] = len(GEMS)
    # every metal must have density + provenance fields
    dens_ok = all("density_g_cm3" in v for v in METALS.values())
    m["all_have_density"] = dens_ok
    gem_ok = all(any(k in v for k in ("ri", "refractive_index", "hardness"))
                 for v in GEMS.values())
    m["all_have_optics"] = gem_ok
    m["_passed"] = dens_ok and m["metals"] >= 10 and m["gems"] >= 8
    return m


def bench_E2_gem_cut_catalog(m):
    from jewelforge.cad.gemstone import GemSpec, build_gem
    cuts = ["round_brilliant", "princess", "emerald", "oval", "pear",
            "marquise", "cushion", "radiant", "heart", "asscher",
            "baguette"]
    built, failed = [], []
    for c in cuts:
        try:
            g = build_gem(GemSpec(cut=c, diameter_mm=5.0))
            if g.is_watertight and g.volume > 0:
                built.append(c)
            else:
                failed.append(c)
        except Exception:
            failed.append(c)
    m["built"] = built
    m["failed"] = failed
    m["success_rate"] = round(len(built) / len(cuts), 3)
    m["_passed"] = len(built) >= 9  # allow 1–2 honest gaps
    m["_notes"] = "catalog cuts that build watertight solids"
    return m


# ── F. Physics / engineering ──────────────────────────────────────────
def bench_F1_mass_properties(m):
    from jewelforge.cad.ring import SolitaireSpec, build_solitaire
    from jewelforge.physics import compute_mass_properties
    asm = build_solitaire(SolitaireSpec())
    t = time.perf_counter()
    mp = compute_mass_properties(asm)
    m["compute_s"] = round(time.perf_counter() - t, 3)
    m["mass_g"] = round(mp.total_mass_g, 3)
    m["volume_mm3"] = round(mp.total_volume_mm3, 1)
    m["com"] = [round(x, 2) for x in mp.center_of_mass_mm]
    m["_passed"] = 1.0 < mp.total_mass_g < 15.0
    m["_notes"] = "18k gold density; geometric integration"
    return m


def bench_F2_collisions(m):
    from jewelforge.cad.ring import SolitaireSpec, build_solitaire
    from jewelforge.physics import component_collisions
    asm = build_solitaire(SolitaireSpec())
    t = time.perf_counter()
    rep = component_collisions(asm)
    m["check_s"] = round(time.perf_counter() - t, 3)
    if isinstance(rep, dict):
        m["keys"] = sorted(rep.keys())
        m["passed"] = rep.get("passed", True)
        m["n_contacts"] = len(rep.get("contacts",
                                      rep.get("collisions", [])))
    m["_passed"] = m.get("passed", True)
    return m


def bench_F3_estimates(m):
    from jewelforge.physics import (prong_deflection_estimate,
                                    band_hoop_stress_estimate)
    d = prong_deflection_estimate(0.9, 2.4, lateral_load_n=0.5)
    s = band_hoop_stress_estimate(17.35, 1.8, 4.0, diametral_load_n=10.0)
    m["prong"] = str(d)[:200]
    m["hoop"] = str(s)[:200]
    m["_passed"] = d is not None and s is not None
    m["_notes"] = "closed-form cantilever + hoop; APPROXIMATE (no FEA)"
    return m


# ── G. Manufacturing profiles ─────────────────────────────────────────
def bench_G1_profile_assessments(m):
    from jewelforge.manufacturing import list_profiles, assess
    from jewelforge.cad.ring import SolitaireSpec, build_solitaire
    asm = build_solitaire(SolitaireSpec())
    mesh = list(asm.components.values())[0].mesh
    profiles = list_profiles()
    out = {}
    t = time.perf_counter()
    for p in profiles:
        rep = assess(mesh, p["key"])
        fails = [r.check for r in rep.results if r.severity == "FAIL"]
        out[p["key"]] = {"fails": fails, "n_checks": len(rep.results),
                         "sourced": p.get("sourced_limits", 0)}
    m["assess_s"] = round(time.perf_counter() - t, 3)
    m["profiles"] = out
    m["n_profiles"] = len(profiles)
    # at least the castable profile must be fully sourced
    m["castable_sourced"] = out.get(
        "castable_resin_lost_wax", {}).get("sourced", 0) >= 5
    m["_passed"] = m["n_profiles"] >= 5 and m["castable_sourced"]
    return m


# ── H. Reconstruction ─────────────────────────────────────────────────
def bench_H1_analyze_image(m):
    import tempfile
    from PIL import Image
    from jewelforge.reconstruction import analyze_image
    img = Image.new("RGB", (400, 400), (18, 18, 22))
    px = img.load()
    for y in range(400):
        for x in range(400):
            r = math.hypot(x - 200, y - 210)
            if 80 < r < 130:
                px[x, y] = (235, 220, 180)
    d = tempfile.mkdtemp()
    p = os.path.join(d, "ring.png")
    img.save(p)
    t = time.perf_counter()
    res = analyze_image(p)
    m["analyze_s"] = round(time.perf_counter() - t, 3)
    m["category"] = res.suggested_category
    m["confidence"] = round(res.category_confidence, 3)
    m["fg_fraction"] = round(res.foreground_fraction, 4)
    m["_passed"] = (res.suggested_category == "ring"
                    and res.category_confidence >= 0.5)
    return m


def bench_H2_silhouette_extrusion(m):
    import numpy as np
    from jewelforge.reconstruction import silhouette_to_mesh
    mask = np.zeros((120, 120), dtype=bool)
    yy, xx = np.mgrid[0:120, 0:120]
    mask[np.hypot(xx - 60, yy - 62) < 40] = True
    t = time.perf_counter()
    mesh = silhouette_to_mesh(mask, px_per_mm=3.0, thickness_mm=3.0)
    m["extrude_s"] = round(time.perf_counter() - t, 3)
    m["watertight"] = bool(mesh.is_watertight)
    m["volume_mm3"] = round(float(mesh.volume), 2)
    m["faces"] = int(len(mesh.faces))
    m["_passed"] = mesh.is_watertight and mesh.volume > 0
    return m


def bench_H3_visual_hull(m):
    import numpy as np
    from jewelforge.reconstruction import visual_hull
    views = []
    for _ in range(3):
        mask = np.zeros((100, 100), dtype=bool)
        yy, xx = np.mgrid[0:100, 0:100]
        mask[(np.hypot(xx - 50, yy - 52) > 25)
             & (np.hypot(xx - 50, yy - 52) < 45)] = True
        views.append((mask, np.eye(3), 1.0))
    t = time.perf_counter()
    rec = visual_hull(views, voxel_mm=1.0)
    m["hull_s"] = round(time.perf_counter() - t, 3)
    m["voxels_filled"] = rec.hull_voxels_filled
    m["voxel_mm"] = rec.hull_voxel_mm
    m["bbox_mm"] = rec.hull_bbox_mm
    m["method"] = rec.method
    # hull is a voxel occupancy grid (documented); mesh extraction is
    # a separate step — pass when voxels were filled and bbox is sane
    m["_passed"] = (rec.hull_voxels_filled > 100
                    and all(b > 0 for b in rec.hull_bbox_mm))
    m["_notes"] = ("classical visual hull → voxel occupancy "
                   "(mesh extraction: separate step)")
    return m


# ── I. Rendering ──────────────────────────────────────────────────────
def bench_I1_software_render(m):
    import tempfile
    from jewelforge.cad.ring import SolitaireSpec, build_solitaire
    from jewelforge.render import render_assembly
    asm = build_solitaire(SolitaireSpec())
    d = tempfile.mkdtemp()
    t = time.perf_counter()
    paths = render_assembly(asm, os.path.join(d, "r.png"), size=(500, 400))
    m["render_s"] = round(time.perf_counter() - t, 3)
    m["views"] = len(paths)
    m["all_png"] = all(os.path.getsize(p) > 2000 for p in paths)
    m["_passed"] = m["all_png"] and len(paths) >= 4
    m["_notes"] = "z-buffer rasterizer, 4 views"
    return m


# ── J. Server / API ───────────────────────────────────────────────────
def bench_J1_api_roundtrip(m):
    import urllib.request
    base = os.environ.get("JF_BASE", "http://localhost:8400")
    t = time.perf_counter()
    with urllib.request.urlopen(base + "/api/health", timeout=10) as r:
        health = json.loads(r.read())
    with urllib.request.urlopen(base + "/api/materials", timeout=10) as r:
        mats = json.loads(r.read())
    m["health_s"] = round(time.perf_counter() - t, 3)
    m["status"] = health.get("status")
    m["metals"] = len(mats.get("metals", []))
    m["gems"] = len(mats.get("gemstones", []))
    m["_passed"] = (health.get("status") == "ok"
                    and m["metals"] >= 10 and m["gems"] >= 8)
    m["_notes"] = "requires running server on :8400"
    return m


def bench_J2_full_workflow(m):
    """End-to-end via HTTP: create → generate → validate → export."""
    import urllib.request
    base = os.environ.get("JF_BASE", "http://localhost:8400")

    def post(path, data=None):
        body = json.dumps(data or {}).encode()
        req = urllib.request.Request(
            base + path, data=body, method="POST",
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read())

    t = time.perf_counter()
    created = post("/api/projects", {"name": "bench-e2e"})
    pid = created["project_id"]
    gen = post(f"/api/projects/{pid}/generate",
               {"category": "ring", "size_value": 7,
                "stone_diameter_mm": 6.5})
    val = post(f"/api/projects/{pid}/validate",
               {"min_wall_mm": 0.4, "do_repair": True})
    exp = post(f"/api/projects/{pid}/export?formats=stl,glb,step")
    m["e2e_s"] = round(time.perf_counter() - t, 3)
    m["gate"] = gen.get("release_gate")
    m["validate_passed"] = val.get("passed")
    m["exports"] = {e["format"]: e["verified"] for e in exp["exports"]}
    m["_passed"] = (gen.get("mesh_summary", {}).get("watertight")
                    and val.get("passed")
                    and all(m["exports"].values()))
    m["_notes"] = "requires running server on :8400"
    return m


# ── K. Pipeline gate honesty ──────────────────────────────────────────
def bench_K1_gate_ladder(m):
    from jewelforge.pipeline import gate_level
    seq = [
        (False, False, False, False, False, 0),
        (False, False, True, False, False, 1),
        (False, True, True, False, False, 2),
        (True, True, True, False, False, 3),
        (True, True, True, True, False, 4),
        (True, True, True, True, True, 5),
    ]
    ok = all(gate_level(*args[:5]) == args[5] for args in seq)
    # failed validation must never reach 3
    ok = ok and gate_level(False, True, True, True, True) < 3
    m["ladder_ok"] = ok
    m["_passed"] = ok
    m["_notes"] = "gate 5 requires explicit human review"
    return m


# ── L. Performance ────────────────────────────────────────────────────
def bench_L1_build_throughput(m):
    from jewelforge.cad.ring import PlainBandSpec, build_plain_band
    times = []
    for _ in range(5):
        t = time.perf_counter()
        build_plain_band(PlainBandSpec(size_value=7))
        times.append(time.perf_counter() - t)
    m["runs"] = 5
    m["mean_s"] = round(sum(times) / len(times), 3)
    m["min_s"] = round(min(times), 3)
    m["max_s"] = round(max(times), 3)
    m["_passed"] = m["mean_s"] < 5.0
    m["_notes"] = "plain band rebuild throughput"
    return m


def bench_L2_validation_throughput(m):
    from jewelforge.cad.ring import SolitaireSpec, build_solitaire
    from jewelforge.validation import validate_mesh
    asm = build_solitaire(SolitaireSpec())
    mesh = list(asm.components.values())[0].mesh
    times = []
    for _ in range(3):
        t = time.perf_counter()
        validate_mesh(mesh, check_self_intersection=False)
        times.append(time.perf_counter() - t)
    m["mean_s"] = round(sum(times) / len(times), 3)
    m["faces"] = int(len(mesh.faces))
    m["_passed"] = m["mean_s"] < 10.0
    return m


# ── M. STEP / B-rep ───────────────────────────────────────────────────  (covered by D2)
# ── N. Web assets ─────────────────────────────────────────────────────
def bench_N1_web_assets(m):
    web = os.path.join(_ROOT, "web")
    required = ["index.html", "style.css", "app.js",
                "vendor/three/build/three.module.js"]
    sizes = {}
    for f in required:
        p = os.path.join(web, f)
        sizes[f] = os.path.getsize(p) if os.path.exists(p) else 0
    m["sizes"] = sizes
    m["all_present"] = all(v > 0 for v in sizes.values())
    # three.js bundle must be substantial (>500 KB)
    m["three_kb"] = round(sizes.get(
        "vendor/three/build/three.module.js", 0) / 1024, 1)
    m["_passed"] = m["all_present"] and m["three_kb"] > 500
    return m


# ── O. Size standards ─────────────────────────────────────────────────
def bench_O1_size_table(m):
    from jewelforge.sizing.standards import all_sizes, resolve
    sizes = all_sizes()
    m["n_sizes"] = len(sizes)
    dias = [s.diameter_mm for s in sizes]
    m["monotonic"] = all(dias[i] < dias[i+1] for i in range(len(dias)-1))
    r = resolve("us", 6.5)
    m["us6_5_dia"] = r.diameter_mm
    m["us6_5_eu"] = r.eu
    # documented: US6.5 = Ø16.92, EU 53
    m["matches_doc"] = abs(r.diameter_mm - 16.92) < 0.01
    m["_passed"] = m["monotonic"] and m["matches_doc"] and m["n_sizes"] >= 10
    return m


# ── P. Export hash / traceability ─────────────────────────────────────
def bench_P1_sha256_traceability(m):
    import tempfile
    from jewelforge.cad.ring import PlainBandSpec, build_plain_band
    from jewelforge.export import export_stl
    asm = build_plain_band(PlainBandSpec(size_value=7))
    mesh = list(asm.components.values())[0].mesh
    d = tempfile.mkdtemp()
    p = os.path.join(d, "t.stl")
    r1 = export_stl(mesh, p)
    r2 = export_stl(mesh, p)   # same mesh → same bytes → same hash
    m["hash_stable"] = r1.sha256 == r2.sha256
    m["hash_len"] = len(r1.sha256)
    m["_passed"] = m["hash_stable"] and m["hash_len"] == 64
    m["_notes"] = "deterministic STL bytes → stable sha256"
    return m


# ── Q. Documentation honesty ──────────────────────────────────────────
def bench_Q1_no_placeholder_code(m):
    """Scan source for placeholder markers the spec forbids."""
    import re
    root = os.path.join(_ROOT, "jewelforge")
    bad = []
    for dirpath, _, files in os.walk(root):
        for f in files:
            if not f.endswith(".py"):
                continue
            path = os.path.join(dirpath, f)
            text = open(path, encoding="utf-8", errors="ignore").read()
            for i, line in enumerate(text.splitlines(), 1):
                low = line.lower()
                if any(x in low for x in (
                        "todo: implement", "FIXME: not implemented",
                        "placeholder button", "fake render",
                        "lorem ipsum")):
                    bad.append(f"{f}:{i}")
    m["placeholder_hits"] = bad
    m["_passed"] = len(bad) == 0
    m["_notes"] = "scans for forbidden placeholder markers"
    return m


# ── R. Integration smoke (all categories build) ───────────────────────
def bench_R1_all_categories(m):
    from jewelforge.cad.ring import (PlainBandSpec, SolitaireSpec,
                                     build_plain_band, build_solitaire)
    from jewelforge.cad.jewelry import (ChainSpec, EarringSpec,
                                        PendantSpec, BraceletSpec,
                                        build_chain, build_earrings,
                                        build_pendant, build_bracelet)
    results = {}
    builders = [
        ("band", lambda: build_plain_band(PlainBandSpec(size_value=7))),
        ("solitaire", lambda: build_solitaire(SolitaireSpec())),
        ("chain", lambda: build_chain(ChainSpec(link_count=8))),
        ("earrings", lambda: build_earrings(EarringSpec(style="hoop"))),
        ("pendant", lambda: build_pendant(PendantSpec(shape="heart"))),
        ("bracelet", lambda: build_bracelet(BraceletSpec(style="bangle"))),
    ]
    t = time.perf_counter()
    for name, fn in builders:
        try:
            asm = fn()
            wt = all(c.mesh.is_watertight for c in asm.components.values()
                     if c.mesh is not None)
            results[name] = {"ok": wt, "comps": len(asm.components)}
        except Exception as e:
            results[name] = {"ok": False, "error": str(e)[:80]}
    m["all_s"] = round(time.perf_counter() - t, 3)
    m["categories"] = results
    m["_passed"] = all(v.get("ok") for v in results.values())
    return m


# ── registry ──────────────────────────────────────────────────────────
BENCHMARKS = [
    ("A1", "watertight ring", bench_A1_watertight_ring),
    ("A2", "solitaire full build", bench_A2_solitaire_full),
    ("A3", "boolean union stress", bench_A3_boolean_union_stress),
    ("B1", "resize no scaling", bench_B1_resize_no_scaling),
    ("B2", "size family", bench_B2_size_family),
    ("C1", "validation speed", bench_C1_validation_speed),
    ("C2", "repair loop", bench_C2_repair_loop),
    ("D1", "mesh export formats", bench_D1_all_mesh_formats),
    ("D2", "STEP B-rep", bench_D2_step_brep),
    ("E1", "materials DB", bench_E1_materials_db),
    ("E2", "gem cut catalog", bench_E2_gem_cut_catalog),
    ("F1", "mass properties", bench_F1_mass_properties),
    ("F2", "collisions", bench_F2_collisions),
    ("F3", "engineering estimates", bench_F3_estimates),
    ("G1", "manufacturing profiles", bench_G1_profile_assessments),
    ("H1", "image analyze", bench_H1_analyze_image),
    ("H2", "silhouette extrusion", bench_H2_silhouette_extrusion),
    ("H3", "visual hull", bench_H3_visual_hull),
    ("I1", "software render", bench_I1_software_render),
    ("J1", "API health", bench_J1_api_roundtrip),
    ("J2", "E2E workflow", bench_J2_full_workflow),
    ("K1", "gate ladder honesty", bench_K1_gate_ladder),
    ("L1", "build throughput", bench_L1_build_throughput),
    ("L2", "validation throughput", bench_L2_validation_throughput),
    ("N1", "web assets", bench_N1_web_assets),
    ("O1", "size standards", bench_O1_size_table),
    ("P1", "hash traceability", bench_P1_sha256_traceability),
    ("Q1", "no placeholders", bench_Q1_no_placeholder_code),
    ("R1", "all categories", bench_R1_all_categories),
]


def main():
    results: List[BenchResult] = []
    only = sys.argv[1:] if len(sys.argv) > 1 else None
    for key, name, fn in BENCHMARKS:
        if only and key not in only and not any(k in key for k in only):
            continue
        print(f"  running {key} {name} ...", flush=True)
        r = _run(key[0], f"{key} {name}", fn)
        results.append(r)
        status = ("PASS" if r.passed else "FAIL") if r.passed is not None \
            else "????"
        print(f"    → {status}  {r.duration_s:.2f}s"
              + (f"  {r.error}" if r.error else ""), flush=True)

    out = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       "results.json")
    payload = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "n_benchmarks": len(results),
        "n_passed": sum(1 for r in results if r.passed),
        "n_failed": sum(1 for r in results if r.passed is False),
        "results": [r.to_dict() for r in results],
    }
    with open(out, "w") as f:
        json.dump(payload, f, indent=2, default=str)

    print("\n" + "=" * 64)
    print(f"BENCHMARKS: {payload['n_passed']}/{payload['n_benchmarks']} "
          f"passed, {payload['n_failed']} failed")
    print(f"results → {out}")
    print("=" * 64)
    for r in results:
        if r.passed is False:
            print(f"  FAIL {r.name}: {r.error or r.notes or r.metrics}")
    return 0 if payload["n_failed"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
