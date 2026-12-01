"""Generate benchmarks/BENCHMARKS.md from benchmarks/results/benchmarks.json.

Numbers are NOT hand-written: the table is regenerated from the JSON so the
prose can never drift away from the measurement. Run:

    ../../../.venv/bin/python benchmarks/make_table.py
"""
from __future__ import annotations

import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))

TITLES = {
    "A": "Ring-size law vs trade tables",
    "B": "Band profile families (flat / rounded / comfort / knife / wide)",
    "C": "Gemstone mass model vs the d^2 x 0.0061 trade rule",
    "D": "Metal-vs-stone interference, per setting",
    "E": "Parametric resize (no uniform scaling, stone unchanged)",
    "F": "Export round-trip and tessellation convergence",
    "G": "Mass / inertia vs analytic cube and sphere",
    "H": "Wall-thickness metric vs known slabs",
    "I": "Manufacturing profiles on a prong solitaire",
    "K": "Repair loop (gate-failure recovery)",
    "L": "Reconstruction pipeline on synthetic images",
    "M": "Pierced-shield shells across wall thickness",
    "N": "Invalid specification rejection",
    "O": "Build cost by quality level",
    "P": "Peak memory",
    "Q": "Reproducibility (byte-identical output)",
    "R": "Honest-gap accounting in the report",
}


def rows_for(key: str, data: dict) -> list[str]:
    out = []
    r = data.get("rows")
    if key == "A" and r:
        worst = max(r, key=lambda x: abs(x["error_mm"]))
        out.append(f"| worst error over US 3-13 | **{abs(worst['error_mm']):.4f} mm** "
                   f"(US {worst['us']}) | tolerance {data['tolerance_mm']} mm |")
        out.append(f"| mean error | **{data['mean_law_error_mm']:.4f} mm** | pass: {data['pass']} |")
    elif key == "B" and r:
        for x in r:
            out.append(f"| {x['profile']} | {x['volume_mm3']:.1f} mm3 | {x['solids']} body(s), "
                       f"valid {x['valid']} | {x['seconds']:.1f} s |")
    elif key == "C" and r:
        for x in r:
            out.append(f"| {x['diameter_mm']:.1f} mm {x['cut']} | {x['carat_modelled']:.4f} ct | "
                       f"{x['carat_trade_rule']:.4f} ct | {x['ratio']:.3f} |")
    elif key == "D" and r:
        for x in r:
            out.append(f"| {x['setting']} | {x['worst_interference_mm3']:.4f} mm3 | "
                       f"{'PASS' if x['interference_ok'] else 'FAIL'} | {x['seconds']:.1f} s |")
    elif key == "E" and r:
        for x in r:
            out.append(f"| US {x['from_us']} -> US {x['to_us']} | {x['volume_change_mm3']:.2f} mm3 | "
                       f"{x['law_prediction_mm3']:.2f} mm3 | {x['rel_error'] * 100:.2f} % |")
        out.append(f"| stone geometry unchanged | {'YES' if data['stone_unchanged'] else 'NO'} | | |")
    elif key == "F":
        for x in (r or []):
            out.append(f"| {x['deflection_mm']} | {x['triangles']} | {x['mesh_volume_mm3']:.4f} | "
                       f"{x['rel_error']:.4f} |")
    elif key == "G":
        c, s = data["cube"], data["sphere"]
        out.append(f"| cube Ixx | {c['Ixx_g_mm2']:.5f} | {c['expected']:.5f} | {c['rel_error']:.5f} |")
        out.append(f"| sphere Izz | {s['Izz_g_mm2']:.4f} | {s['expected']:.4f} | {s['rel_error']:.5f} |")
    elif key == "H" and r:
        for x in r:
            out.append(f"| {x['true_thickness_mm']} | {x['measured_p01_mm']} | "
                       f"{x['measured_median_mm']} | {x['rel_error'] * 100:+.1f} % |")
        out.append(f"| **max relative error** | | | **{data['max_abs_rel_error'] * 100:.1f} %** |")
    elif key == "I":
        out.append(f"| design volume | {data['volume_mm3']} mm3 | all profiles require approval: "
                   f"{data['all_require_approval']} |")
        for x in (r or [])[:3]:
            out.append(f"| {x['profile']} ({x['verification']}) | L{x['release_level']} "
                       f"{x['release_status']} | failed: {', '.join(x['failed']) or 'none'} |")
    elif key == "K":
        out.append(f"| initially failed rules | {data['initial_failed'] or 'none'} |")
        out.append(f"| repair attempted / applied | {data['repair_attempted']} / {data['applied']} |")
    elif key == "L" and r:
        for x in r:
            out.append(f"| {x['size_px']} px | {x['category']} | {x['bbox_err_px']} px | "
                       f"{x['hole_measured']:.3f} vs {x['hole_expected_in_bbox']:.3f} | "
                       f"{x['symmetry']:.4f} |")
    elif key == "M" and r:
        for x in r:
            out.append(f"| {x['shell_wall_mm']} | {x['openings_open']}/{x['openings_planned']} | "
                       f"{x['bodies']} | {x['measured_p01_mm']} | {x['measured_median_mm']} | "
                       f"{x['seconds']:.1f} s |")
    elif key == "N" and r:
        for x in r:
            out.append(f"| {x['case']} | {'rejected' if x['raised'] else 'ACCEPTED'} | "
                       f"`{x['error'][:70]}` |")
    elif key == "O" and r:
        for x in r:
            out.append(f"| {x['quality']} | {x['sections']} | {x['total_s']} s | "
                       f"{x['volume_mm3']} mm3 | {x['triangles']} |")
    elif key == "P":
        out.append(f"| peak RSS | {data['peak_rss_mb']} MB | delta {data['delta_mb']} MB |")
    elif key == "Q":
        out.append(f"| STL sha256 identical over 2 runs | **{data['identical']}** | `{data['hashes'][0][:16]}...` |")
        out.append(f"| B-rep volume identical | {data['volume_identical']} | {data['volumes'][0]} mm3 |")
    elif key == "R":
        out.append(f"| rules that do not pass | {data['non_pass_count']} | all explained: "
                   f"{data['non_pass_all_explained']} |")
        out.append(f"| disclaimer present | {data['disclaimer_present']} | |")
    return out


def main():
    path = os.path.join(HERE, "results", "benchmarks.json")
    with open(path) as fh:
        payload = json.load(fh)
    cats = payload["categories"]
    lines = ["# Benchmarks — generated, not written", "",
             f"Generated {payload['generated_utc']} on {payload['platform']}, "
             f"Python {payload['python']}.", "",
             "**This file is generated by `benchmarks/make_table.py` from "
             "`benchmarks/results/benchmarks.json`.** Do not edit it by hand: the "
             "numbers must come from the run, not from a memory of the run.", ""]
    for key in sorted(cats):
        data = cats[key]
        lines.append(f"## {key} — {TITLES.get(key, key)}")
        lines.append("")
        lines.append(f"*status: `{data.get('status')}`, {data.get('seconds', 0):.1f} s*")
        lines.append("")
        rows = rows_for(key, data)
        if rows:
            lines.append("| measurement | value | reference / note |")
            lines.append("|---|---|---|")
            lines.extend(rows)
        else:
            lines.append(f"*no tabular summary for this category; see the JSON.*")
        if data.get("note"):
            lines.append("")
            lines.append(f"> {data['note']}")
        lines.append("")
    out = os.path.join(HERE, "BENCHMARKS.md")
    with open(out, "w") as fh:
        fh.write("\n".join(lines))
    print("wrote", out, f"({len(cats)} categories)")


if __name__ == "__main__":
    main()
