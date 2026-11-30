#!/usr/bin/env python3
"""Convert one photograph into a built, validated, exported openwork ring.

Pipeline: measure -> derive -> build -> QC -> manufacture -> export -> render.

Everything the photograph cannot supply is declared in the report as an
assumption; nothing is silently defaulted. Usage:

    ./bin/jewelforge-python tools/convert_photo.py PHOTO [--size us:7]
"""
from __future__ import annotations
import argparse, json, sys, time
from pathlib import Path

IMPL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(IMPL))
sys.path.insert(0, str(IMPL.parents[0] / "implementations"))

from tools.photo_measure import measure                     # noqa: E402
from jewelforge.cad.openwork import (OpenworkSpec, build_openwork,  # noqa: E402
                                     spec_from_measurement)
from jewelforge.validate.checks import check_assembly       # noqa: E402
from jewelforge.manufacturing import assess as A            # noqa: E402
from jewelforge.export import (write_stl, write_obj, write_glb,  # noqa: E402
                               write_3mf, write_step, read_stl, read_glb, read_3mf)
from jewelforge.export.presentation import display_items    # noqa: E402
from jewelforge.render.raster import render_views           # noqa: E402
from PIL import Image                                        # noqa: E402
import numpy as np                                           # noqa: E402


def openness_of_png(path) -> float | None:
    from tools.photo_measure import gold_mask, largest
    rgb = np.asarray(Image.open(path).convert("RGB"), dtype=float) / 255.0
    g = gold_mask(rgb)
    if g.sum() < 500:
        return None
    filled = largest(g)
    return round(float(1.0 - g.sum() / max(filled.sum(), 1)), 4)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("photo")
    ap.add_argument("--size", default="us:7", help="declared ring size, e.g. us:7 or mm_diameter:17.4")
    ap.add_argument("--out", default=None)
    ap.add_argument("--columns", type=int, default=20)
    ap.add_argument("--bands", type=int, default=7)
    ap.add_argument("--rib", type=float, default=0.55)
    ap.add_argument("--quality", default="standard", choices=["draft", "standard", "fine"])
    ap.add_argument("--wall", type=float, default=0.55)
    ap.add_argument("--height-cap", type=float, default=26.0)
    args = ap.parse_args(argv)

    t_start = time.time()
    system, _, value = args.size.partition(":")
    try:
        value_num = float(value)
    except ValueError:
        value_num = value

    photo = Path(args.photo)
    out_dir = Path(args.out) if args.out else IMPL / "artifacts" / "converted" / photo.stem
    out_dir.mkdir(parents=True, exist_ok=True)

    meas = measure(str(photo))
    print(f"[1/6] measured {photo.name}: aspect {meas['bell_aspect']}, "
          f"openness {meas['openness']}, axis {meas['principal_angle_deg']} deg")

    spec, derivation = spec_from_measurement(
        meas, size_system=system, size_value=value_num, rib_width_mm=args.rib,
        hole_columns=args.columns, hole_bands=args.bands, bell_wall_mm=args.wall,
        height_cap_mm=args.height_cap, mesh_quality=args.quality)
    print(f"[2/6] derived spec: bell {spec.bell_height_mm} mm tall, "
          f"max Ø {2*spec.max_radius:.1f} mm, wall {spec.bell_wall_mm}, rib {spec.rib_width_mm}")

    asm = build_openwork(spec)
    mass = asm.mass_report()
    print(f"[3/6] built in {time.time()-t_start:.1f}s: {mass['total_mass_g']:.3f} g, "
          f"{asm.fuse_report['faces']} faces, fused={asm.fuse_report['ok']}")

    qc = check_assembly(asm, min_wall_mm=0.4)
    print(f"[4/6] QC {qc['verdict']}: {qc['summary']['pass']} pass / "
          f"{qc['summary']['fail']} fail / {qc['summary']['warn']} warn")
    wall = next(c for c in qc["checks"]["metal"] if c["id"] == "wall_thickness")["evidence"]
    profiles = {}
    for pid in ("castable_resin_lost_wax", "dmls_metal", "cnc_machined_wax_or_metal",
                "traditional_casting", "wax_milling"):
        r = A.assess(pid, asm, thickness=wall)
        profiles[pid] = {"verdict": r["verdict"], "cap": r["release_level_cap"],
                         "fails": [c["check"] for c in r["checks"] if c["status"] == "FAIL"]}
    print("[5/6] manufacturing: " + ", ".join(f"{k.split('_')[0]}={v['verdict']}"
                                              for k, v in profiles.items()))

    exports = {}
    metal = asm.metal_mesh()
    p = out_dir / "openwork_metal.stl"
    write_stl(metal, p, header="JEWELFORGE openwork metal (no stones)")
    exports["stl"] = {"path": str(p), "verification": read_stl(p)}
    p = out_dir / "openwork.obj"
    write_obj(metal, p)
    exports["obj"] = {"path": str(p), "mtl": str(p.with_suffix(".mtl"))}
    p = out_dir / "openwork.glb"
    write_glb(asm, p)
    exports["glb"] = {"path": str(p), "verification": read_glb(p)}
    p = out_dir / "openwork.3mf"
    write_3mf(asm, p)
    exports["3mf"] = {"path": str(p), "verification": read_3mf(p)}
    try:
        p = out_dir / "openwork.step"
        info = write_step(asm, p)
        exports["step"] = {"path": str(p), "verification": info.get("verification"),
                           "brep_volume_mm3": info.get("volume_mm3")}
    except Exception as exc:
        exports["step"] = {"error": str(exc)}

    renders = render_views(display_items(asm, 0.06), out_dir / "renders", "openwork",
                           views=[("hero", 38, 20), ("front", 90, 6), ("side", 0, 6),
                                  ("top", 20, 78), ("mouth", 150, -25), ("detail", 55, 12)],
                           width=820, height=680, distance_mm=98, target=(0, 0, 13))
    model_openness = openness_of_png(renders[1]["path"])   # front view
    print(f"[6/6] exported {list(exports)} and {len(renders)} renders; "
          f"rendered openness {model_openness} vs photograph {meas['openness']}")

    report = {
        "source_photo": str(photo),
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "measurement": meas,
        "derivation": derivation,
        "spec": spec.to_dict(),
        "build": {"seconds": round(time.time() - t_start, 2), "mass_g": mass["total_mass_g"],
                  "by_material": mass.get("by_material"),
                  "volume_mm3": asm.fuse_report.get("volume_mm3"),
                  "faces": asm.fuse_report.get("faces"),
                  "bbox_mm": [round(float(x), 3) for x in metal.dimensions()],
                  "fused": asm.fuse_report.get("ok"), "fuse_note": asm.fuse_report.get("note")},
        "qc": {"verdict": qc["verdict"], "summary": qc["summary"],
               "checks": qc["checks"]["metal"], "blocking": qc["blocking_issues"]},
        "wall_thickness": wall,
        "manufacturing": profiles,
        "exports": exports,
        "renders": renders,
        "openness_comparison": {
            "photograph": meas["openness"],
            "model_render_front": model_openness,
            "verdict": "not matched by design",
            "why": ("Openness here is the fraction of the silhouette through which no "
                    "metal is visible, measured the same way on both images. The "
                    "photograph is an oblique view of a partly self-occluded, shaded "
                    "piece; the model render is a front view in which many openings "
                    "line up with the far wall's openings, so background shows through "
                    "twice. The model's lattice is synthetic (superellipse, rib 0.55 mm, "
                    "wall 0.55 mm - sized for castability) and was never fitted to this "
                    "number. The two values are reported side by side, not tuned until "
                    "they agree."),
            "metric_caveat": ("A 2D openness figure cannot be compared across viewing "
                              "angles. It is recorded as a measurement, not as a target."),
        },
        "honesty": {
            "from_photo": ["bell aspect ratio", "silhouette extents", "principal axis",
                           "openness (projected, lower bound: shadowed gold may be missed)"],
            "declared": ["ring size", "band width", "band thickness", "wall thickness",
                         "rib width", "hole pattern", "boss size and position"],
            "not_claimed": ["that this is the photographed ring", "that the lattice "
                            "reproduces the photograph's pattern", "manufacturability "
                            "certification", "hidden geometry of the original"],
        },
    }
    (out_dir / "conversion_report.json").write_text(json.dumps(report, indent=2))
    print(f"wrote {out_dir/'conversion_report.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
