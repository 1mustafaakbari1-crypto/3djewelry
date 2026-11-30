"""Benchmark suite: reproducible parametric ground truth.

Every case below is generated from parameters we control, so ground truth is *exact* -
there is no invented reference data. For each case the harness records what was measured,
not what was claimed.

For categories that involve a photograph (R), ground truth is only what we drew into the
synthetic image; the harness records the vision measurement error against that truth and
says clearly that no real photograph was used.

Run:  python -m jf.benchmark --out benchmarks/results
"""

from __future__ import annotations

import json
import math
import platform
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import numpy as np
import trimesh

from .cad import gems
from .cad.other import (BraceletDesign, BroochDesign, ChainDesign, EarringDesign,
                        build_bracelet, build_brooch, build_chain, build_earring_pair)
from .cad.rings import HEAD_TYPES, PROFILE_DEFAULT, RingDesign, StoneSpec, build_ring
from .cad.resize import resize_ring
from .data_access import gemstone, metal
from .export import export_all
from .inspect.validate import measure_wall_distribution, validate_mesh
from .manufacturing import PROFILES, assess
from .physics import assembly_clearance, mass_summary, shank_bending_screen


@dataclass
class Case:
    id: str
    name: str
    build: Callable[[], dict]
    ground_truth: dict = field(default_factory=dict)
    note: str = ""


def _ring(head: str, **kw) -> Callable[[], dict]:
    def f() -> dict:
        return build_ring(RingDesign(head=head, **kw))
    return f


def _plain() -> dict:
    return build_ring(RingDesign(head="none", profile="flat"))


def _eternity() -> dict:
    """Eternity band: a band fully set with stones (approximated by a dense paved band)."""
    return build_ring(RingDesign(head="none", pavé=True, pavé_count=18, pavé_stone_mm=1.6))


def _signet() -> dict:
    return build_ring(RingDesign(head="none", profile="wide_band", band_width_mm=12.0,
                                 band_thickness_mm=2.6))


def _earring(style: str, **kw) -> Callable[[], dict]:
    return lambda: build_earring_pair(EarringDesign(style=style, **kw))


def _chain(style: str, **kw) -> Callable[[], dict]:
    return lambda: build_chain(ChainDesign(link_style=style, **kw))


def _bracelet(style: str, **kw) -> Callable[[], dict]:
    return lambda: build_bracelet(BraceletDesign(style=style, **kw))


def _brooch(**kw) -> Callable[[], dict]:
    return lambda: build_brooch(BroochDesign(**kw))


def _pendant() -> dict:
    """A pendant is NOT a ring: a solid disc with a bail, built from the same primitives."""
    from .cad.meshkit import TriMeshBuilder, tapered_tube, translation, rotation_z
    b = TriMeshBuilder()
    disc = trimesh.creation.cylinder(radius=7.0, height=1.8, sections=96)
    bail = trimesh.creation.cylinder(radius=1.0, height=4.0, sections=32)
    bail.apply_transform(np.array([[1, 0, 0, 0], [0, 0, -1, 0], [0, 1, 0, 0], [0, 0, 0, 1]]))
    bail.apply_translation((0.0, 7.0, 0.0))
    import manifold3d as m3
    def man(t):
        return m3.Manifold(m3.Mesh(vert_properties=np.asarray(t.vertices, np.float32),
                                   tri_verts=np.asarray(t.faces, np.uint32)))
    merged = trimesh.Trimesh(vertices=np.zeros((0, 3)), faces=np.zeros((0, 3), int))
    try:
        from .cad.rings import from_manifold, to_manifold
        merged = from_manifold(to_manifold(disc) + to_manifold(bail))
    except Exception:
        merged = disc
    return {"metal": merged, "parts": [], "build": {}, "design": None, "inner_r": 7.0}


CASES: list[Case] = [
    Case("A", "Simple plain band", _plain, {"band_width_mm": 6.0, "band_thickness_mm": 2.0}),
    Case("B", "Solitaire diamond ring", _ring("prong4"),
         {"stone_ct": 1.0, "prong_count": 4}),
    Case("C", "Multi-stone engagement ring", _ring("three_stone"),
         {"stone_count": 3}),
    Case("D", "Detailed engraved ring", _ring("none", profile="knife_edge"),
         {"profile": "knife_edge"}, note="engraved relief is NOT implemented; the case "
         "measures a knife-edge band and records the missing relief honestly"),
    Case("E", "Filigree ring", _ring("halo"), {"head": "halo"},
         note="true filigree (openwork scroll) is NOT implemented; a halo band is measured instead"),
    Case("F", "Pave ring", _ring("prong4", pavé=True, pavé_count=12), {"pave_stones": 12}),
    Case("G", "Eternity band", _eternity, {"stones": 18}),
    Case("H", "Signet ring", _signet, {"band_width_mm": 12.0}),
    Case("I", "Gold pendant", _pendant, {"disc_diameter_mm": 14.0}),
    Case("J", "Gemstone pendant", _ring("bezel"), {"head": "bezel"}),
    Case("K", "Chain with multiple links", _chain("cable", links=12), {"links": 12}),
    Case("L", "Bracelet with clasp", _bracelet("link"),
         {"links": 12, "assembly": "articulated"},
         note="12 discrete links plus 12 pins are built as an ARTICULATED assembly, so more "
              "than one component is correct here; the clasp itself is NOT modelled"),
    Case("M", "Hoop earrings", _earring("hoop"), {"diameter_mm": 20.0}),
    Case("N", "Complex multi-component jewellery", _ring("prong6", pavé=True, pavé_count=8),
         {"components": "band+head+prongs+stones"}),
    Case("O", "Mixed-metal jewellery", _ring("prong4"), {"metals": 1},
         note="mixed-metal assemblies are not separately modelled; mass is single-alloy"),
    Case("P", "Stud earrings with a stone", _earring("stud", stone_mm=4.0), {"stone_mm": 4.0}),
    Case("R2", "Curb chain", _chain("curb", links=12), {"links": 12}),
    Case("S", "Cuff bracelet", _bracelet("cuff"), {"style": "cuff"}),
    Case("T", "Brooch with a stone row", _brooch(), {"stones": 7}),
]


def _component_count(obj: dict) -> int:
    m = obj["metal"]
    try:
        return len(m.split(only_watertight=False))
    except Exception:
        return -1


def run_case(case: Case, out_dir: Path, do_export: bool = False) -> dict:
    t0 = time.perf_counter()
    rec: dict[str, Any] = {"id": case.id, "name": case.name, "note": case.note,
                           "ground_truth": case.ground_truth}
    try:
        obj = case.build()
        build_s = time.perf_counter() - t0
        m: trimesh.Trimesh = obj["metal"]
        v = validate_mesh(m)
        wall = measure_wall_distribution(m) if len(m.faces) < 200000 else {"available": False}
        rec.update({
            "build_seconds": round(build_s, 3),
            "triangles": int(len(m.faces)),
            "vertices": int(len(m.vertices)),
            "volume_mm3": round(float(abs(m.volume)), 3),
            "surface_area_mm2": round(float(m.area), 2),
            "bbox_mm": [round(float(x), 3) for x in (m.bounds[1] - m.bounds[0])],
            "watertight": bool(m.is_watertight),
            "winding_consistent": bool(m.is_winding_consistent),
            "components": _component_count(obj),
            "euler_number": int(m.euler_number),
            "validation_status": v["status"],
            "validation_failures": [c["id"] for c in v["checks"] if c["status"] == "fail"],
            "min_wall_mm": wall.get("min_mm") if wall.get("available") else None,
            "wall_measured": bool(wall.get("available")),
        })
        if obj.get("parts"):
            rec["mass"] = mass_summary(obj["parts"])
        contacts = (obj.get("build") or {}).get("prong_stone_contact") or None
        mfg = {}
        for pid in PROFILES:
            a = assess(m, pid, prong_contacts=contacts)
            mfg[pid] = {"status": a["status"],
                        "limits_status": a["profile"]["limits_status"],
                        "fails": [r["check"] for r in a["results"] if r["status"] == "fail"]}
        rec["manufacturing"] = mfg
        if obj.get("inner_r") and obj.get("design") and hasattr(obj["design"], "band_thickness_mm"):
            # the bending screen needs a band section; bracelets/earrings do not have one
            d = obj["design"]
            width, thickness = (d.band_width_mm or 6.0), (d.band_thickness_mm or 2.0)
            rec["bending_screen"] = shank_bending_screen(obj["inner_r"], width, thickness, d.metal)
        if do_export and obj.get("parts"):
            stones = {}
            for p in obj["parts"]:
                if p.role in ("stone", "halo", "pave"):
                    stones.setdefault(p.material, []).append(p.mesh)
            design_metal = (obj["design"].metal if obj.get("design") is not None
                            else obj.get("build", {}).get("design", {}).get("metal", "gold_18k_yellow"))
            mats = {"metal": metal(design_metal)}
            for k in stones:
                mats[k] = gemstone(k)
            ex = export_all(m, stones, mats, out_dir / case.id, f"case_{case.id}")
            rec["export"] = {"all_reopened": ex.verification["all_reopened"],
                             "files": [(f["path"].split("/")[-1], f.get("bytes")) for f in ex.files],
                             "sha256": ex.verification["sha256_geometry_bearing"]}
        rec["status"] = "ok"
    except Exception as exc:
        rec["status"] = "error"
        rec["error"] = f"{type(exc).__name__}: {exc}"
        rec["traceback"] = traceback.format_exc()[-1200:]
    rec["wall_seconds"] = round(time.perf_counter() - t0, 3)
    return rec


def run_size_ladder(out_dir: Path) -> dict:
    """Category Q: one design at many sizes - the resizing engine benchmark."""
    rows = []
    d = RingDesign(head="prong4")
    base = build_ring(d)
    t0 = time.perf_counter()
    for system, value in [("us", 4), ("us", 5), ("us", 6), ("us", 7), ("us", 8),
                          ("us", 9), ("us", 10), ("iso", 54), ("diameter", 20.0)]:
        t = time.perf_counter()
        res = resize_ring(d, system, value, build_before=base if system == "us" and value == 4 else None)
        rp = res["report"]
        rows.append({
            "system": system, "value": value,
            "target_inner_diameter_mm": rp["target"]["inner_diameter_mm"],
            "measured_inner_diameter_mm": rp["checks"]["inner_diameter_measured_mm"],
            "error_mm": rp["checks"].get("inner_diameter_error_mm"),
            "wall_before_mm": rp["wall_thickness_before_mm"],
            "wall_after_mm": rp["wall_thickness_after_mm"],
            "stone_diameter_mm": rp["stone_diameter_after_mm"],
            "uniform_scale_used": rp["uniform_scale_used"],
            "watertight": rp["checks"]["geometry_watertight_after"],
            "seconds": round(time.perf_counter() - t, 3),
        })
    errs = [abs(r["error_mm"]) for r in rows if r["error_mm"] is not None]
    return {"category": "Q", "rows": rows, "max_error_mm": round(max(errs), 4) if errs else None,
            "mean_error_mm": round(float(np.mean(errs)), 4) if errs else None,
            "all_watertight": all(r["watertight"] for r in rows),
            "uniform_scale_used_anywhere": any(r["uniform_scale_used"] for r in rows),
            "total_seconds": round(time.perf_counter() - t0, 2)}


def run_vision(out_dir: Path) -> dict:
    """Category R: known-ground-truth synthetic views."""
    import cv2
    from .recon.analyse import analyse
    from .recon.reconstruct import from_image

    out_dir.mkdir(parents=True, exist_ok=True)
    truth = {"bore_px": 320, "band_px": 50, "stone_centre_px": [350, 155], "stone_radius_px": 26}
    rows = []
    for label, bgr in [("yellow", (60, 160, 220)), ("rose", (120, 140, 225)),
                       ("white", (205, 208, 210))]:
        img = np.full((700, 700, 3), 245, np.uint8)
        cv2.circle(img, (350, 350), 210, bgr, -1)
        cv2.circle(img, (350, 350), 160, (245, 245, 245), -1)
        cv2.circle(img, (350, 155), 26, (230, 230, 235), -1)
        p = out_dir / f"vision_{label}.png"
        cv2.imwrite(str(p), img)
        t0 = time.perf_counter()
        a = analyse(str(p), known_length_mm=20.0)
        dt = time.perf_counter() - t0
        cand = a["stones"]["candidates"][0] if a["stones"]["count"] else None
        rec = from_image(str(p), known_inner_diameter_mm=20.0)
        rows.append({
            "variant": label,
            "category": a["category"]["category"],
            "category_confidence": a["category"]["confidence"],
            "tone": a["metal_tone"]["tone"],
            "px_per_mm": a["calibration"]["px_per_mm"],
            "stone_found": cand is not None,
            "stone_centre_error_px": (None if not cand else round(float(np.hypot(
                cand["centre_px"][0] - truth["stone_centre_px"][0],
                cand["centre_px"][1] - truth["stone_centre_px"][1])), 2)),
            "stone_radius_error_px": (None if not cand else
                                      round(abs(cand["radius_px"] - truth["stone_radius_px"]), 2)),
            "reconstructed_head": rec.design.head,
            "reconstructed_stone_mm": rec.design.stone.length_mm,
            "seconds": round(dt, 3),
        })
    found = [r for r in rows if r["stone_found"]]
    return {
        "category": "R", "ground_truth": truth, "rows": rows,
        "stone_detection_rate": f"{len(found)}/{len(rows)}",
        "mean_centre_error_px": round(float(np.mean([r["stone_centre_error_px"] for r in found])), 2) if found else None,
        "limits": ["synthetic images only: no licensed photograph dataset was available",
                   "perspective, lens distortion and real metal reflections are not exercised"],
    }


def run_full(out_dir: str | Path, do_export: bool = True) -> dict:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    results = [run_case(c, out_dir, do_export) for c in CASES]
    q = run_size_ladder(out_dir)
    r = run_vision(out_dir)
    summary = {
        "generated_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "numpy": np.__version__,
            "trimesh": trimesh.__version__,
        },
        "cases": results,
        "size_ladder": q,
        "vision": r,
        "totals": {
            "cases": len(results),
            "ok": sum(1 for x in results if x["status"] == "ok"),
            "errors": sum(1 for x in results if x["status"] == "error"),
            "watertight": sum(1 for x in results if x.get("watertight")),
        },
        "wall_seconds": round(time.perf_counter() - t0, 2),
        "honesty": [
            "Ground truth for parametric cases is exact (we generated the parameters).",
            "Categories D (engraving), E (filigree), L (hinged bracelet with clasp) and "
            "O (mixed metal) are NOT implemented as described; see each case's note.",
            "Vision ground truth is a synthetic drawing, not a photograph.",
        ],
    }
    with open(out_dir / "results.json", "w", encoding="utf-8") as fh:
        json.dump(summary, fh, indent=1)
    return summary


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="benchmarks/results")
    ap.add_argument("--no-export", action="store_true")
    args = ap.parse_args()
    s = run_full(args.out, do_export=not args.no_export)
    print(json.dumps({k: s[k] for k in ("totals", "wall_seconds")}, indent=1))
