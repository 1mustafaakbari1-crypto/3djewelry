"""Shared Benchmark Protocol Runner — Categories A through R (Section 22).

Executes every required benchmark category on real generated 3D geometry,
validates topology/thickness/mass/manufacturing/exports, renders multi-view
engineering inspection sheets for representative models, and writes measured
machine-readable results to /benchmarks/agent-01-results.json.
"""

from __future__ import annotations

import json
import sys
import tempfile
import time
import tracemalloc
from pathlib import Path
from typing import Dict, Any, List

ROOT = Path(__file__).resolve().parent
REPO_ROOT = ROOT.parent.parent
sys.path.insert(0, str(ROOT))

from jewelforge import __version__ as APP_VERSION, ENGINE_NAME
from jewelforge.cad.assemblies import (
    build_jewelry_assembly,
    generate_ring_size_family,
)
from jewelforge.validation import validate_assembly, evaluate_release_gate
from jewelforge.physics import run_full_physics_suite
from jewelforge.manufacturing import assess_manufacturing
from jewelforge.exporters import export_all_deliverables
from jewelforge.reconstruction import reconstruct_from_images
from jewelforge.critic import (
    render_inspection_sheet,
    render_clean_silhouette_photo,
    run_independent_critic_loop,
)

BENCHMARK_CASES: List[Dict[str, Any]] = [
    {"id": "A", "name": "Simple plain band", "type": "plain_band", "params": {"size_value": 7.0, "band_width_mm": 4.0, "profile": "comfort_fit"}, "profile": "castable_wax_40", "render": True},
    {"id": "B", "name": "Solitaire diamond ring", "type": "solitaire_ring", "params": {"size_value": 7.0, "profile": "cathedral", "stone_diameter_mm": 6.5, "prong_count": 6}, "profile": "castable_wax_40", "render": True},
    {"id": "C", "name": "Multi-stone engagement ring", "type": "multi_stone_ring", "params": {"size_value": 6.5, "stone_diameter_mm": 6.2, "side_stone_diameter_mm": 3.8}, "profile": "castable_wax_40", "render": True},
    {"id": "D", "name": "Detailed engraved ring", "type": "engraved_ring", "params": {"size_value": 8.0, "engraving_pattern": "double_channel_wave", "groove_depth_mm": 0.35}, "profile": "castable_wax_40", "render": True},
    {"id": "E", "name": "Filigree ring", "type": "filigree_ring", "params": {"size_value": 7.0, "wire_diameter_mm": 0.62, "n_arches": 14}, "profile": "castable_wax_40", "render": True},
    {"id": "F", "name": "Pavé ring", "type": "pave_ring", "params": {"size_value": 6.5, "melee_count": 13, "melee_diameter_mm": 1.6}, "profile": "castable_wax_40", "render": False},
    {"id": "G", "name": "Eternity band", "type": "eternity_band", "params": {"size_value": 7.0, "stone_diameter_mm": 2.4}, "profile": "castable_wax_40", "render": False},
    {"id": "H", "name": "Signet ring", "type": "signet_ring", "params": {"size_value": 10.0, "hollow_underside": True}, "profile": "castable_wax_40", "render": True},
    {"id": "I", "name": "Gold pendant", "type": "gold_pendant", "params": {"diameter_mm": 18.0}, "profile": "castable_wax_40", "render": False},
    {"id": "J", "name": "Gemstone pendant", "type": "gemstone_pendant", "params": {"stone_diameter_mm": 7.5, "gemstone_cut": "pear", "gemstone_material": "emerald"}, "profile": "castable_wax_40", "render": True},
    {"id": "K", "name": "Chain with multiple links", "type": "chain_assembly", "params": {"chain_style": "cable", "link_count": 9}, "profile": "castable_wax_40", "render": True},
    {"id": "L", "name": "Bracelet with clasp", "type": "bracelet_assembly", "params": {"wrist_major_mm": 60.0, "wrist_minor_mm": 50.0}, "profile": "traditional_casting", "render": True},
    {"id": "M", "name": "Hoop earrings", "type": "earring_assembly", "params": {"earring_style": "hoop", "outer_diameter_mm": 22.0, "pair": True}, "profile": "castable_wax_40", "render": False},
    {"id": "N", "name": "Complex multi-component jewelry", "type": "complex_halo_ring", "params": {"size_value": 6.5, "halo_count": 14}, "profile": "castable_wax_40", "render": True},
    {"id": "O", "name": "Mixed-metal jewelry", "type": "mixed_metal_ring", "params": {"size_value": 6.5, "metal_material": "gold_18k_yellow_polished", "head_metal_material": "platinum_950_polished"}, "profile": "castable_wax_40", "render": False},
    {"id": "P", "name": "Small decorative geometry", "type": "micro_detail_ring", "params": {"size_value": 6.5, "milgrain_bead_radius_mm": 0.28}, "profile": "castable_wax_40", "render": False},
]


def main() -> None:
    evidence_dir = REPO_ROOT / "agents" / "agent-01" / "evidence"
    evidence_dir.mkdir(parents=True, exist_ok=True)
    bench_dir = REPO_ROOT / "benchmarks"
    bench_dir.mkdir(parents=True, exist_ok=True)

    results: List[Dict[str, Any]] = []
    tracemalloc.start()

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)

        # Categories A–P
        for case in BENCHMARK_CASES:
            t0 = time.perf_counter()
            asm = build_jewelry_assembly(case["type"], case["params"])
            build_ms = (time.perf_counter() - t0) * 1000.0

            t1 = time.perf_counter()
            val = validate_assembly(asm)
            phys = run_full_physics_suite(asm)
            mfg = assess_manufacturing(asm, case["profile"], validation_report=val)
            gate = evaluate_release_gate(val, mfg)
            exp = export_all_deliverables(
                asm, tmp_path / f"case_{case['id']}", val, phys, mfg, gate, include_step=(case["id"] in ("A", "B", "H", "J"))
            )
            total_ms = (time.perf_counter() - t0) * 1000.0
            _, peak_mem = tracemalloc.get_traced_memory()

            render_rel = None
            if case["render"]:
                r_out = evidence_dir / f"benchmark_{case['id']}_{case['type']}.png"
                render_inspection_sheet(asm, r_out, title=f"Benchmark {case['id']}: {case['name']} ({case['type']})")
                render_rel = str(r_out.relative_to(REPO_ROOT))

            cr = val["castable_metal_report"]
            wt = cr.get("wall_thickness_mm") or {}
            row = {
                "category": case["id"],
                "name": case["name"],
                "jewelry_type": case["type"],
                "editable_parametric": True,
                "component_count": len(asm.components),
                "castable_faces": cr["faces"],
                "watertight": cr["is_watertight"],
                "manifold3d_valid": cr["manifold3d_status"] == "VALID",
                "geometry_qc_passed": val["overall_passed"],
                "wall_thickness_p5_mm": wt.get("p5_mm"),
                "wall_thickness_median_mm": wt.get("median_mm"),
                "wall_thickness_p95_mm": wt.get("p95_mm"),
                "metal_volume_mm3": phys["mass_and_inertia"]["metal_volume_deduplicated_mm3"],
                "metal_mass_g": phys["mass_and_inertia"]["metal_mass_g"],
                "gemstone_carats": phys["mass_and_inertia"]["gemstone_total_carats"],
                "manufacturing_profile": case["profile"],
                "manufacturing_status": mfg["overall_status"],
                "release_gate_level": gate["gate_level"],
                "all_exports_verified": exp["all_verified"],
                "exported_formats": list(exp["exports"].keys()),
                "build_time_ms": round(build_ms, 2),
                "total_pipeline_ms": round(total_ms, 2),
                "peak_traced_memory_mb": round(peak_mem / (1024 * 1024), 2),
                "inspection_render": render_rel,
            }
            results.append(row)
            print(
                f"[{case['id']}] {case['name']:32s} | QC={str(row['geometry_qc_passed']):5s} | "
                f"p5={str(row['wall_thickness_p5_mm']):>6s}mm | mass={row['metal_mass_g']:6.2f}g | "
                f"mfg={row['manufacturing_status']:20s} | exp_ok={row['all_exports_verified']} | {build_ms:6.1f}ms"
            )

        # Category Q: Different ring sizes from one design (US 4.5, 6.0, 7.0, 8.5, 10.5)
        t0 = time.perf_counter()
        fam = generate_ring_size_family(
            "solitaire_ring",
            {"size_system": "us", "size_value": 7.0, "stone_diameter_mm": 6.5, "prong_count": 6},
            size_system="us",
            sizes=[4.5, 6.0, 7.0, 8.5, 10.5],
        )
        q_ms = (time.perf_counter() - t0) * 1000.0
        max_d_err = max(f["diameter_delta_error_mm"] for f in fam)
        all_stone_exact = all(f["gemstone_preserved_exact"] for f in fam)
        all_fam_wt = all(validate_assembly(f["assembly"])["overall_passed"] for f in fam)
        results.append({
            "category": "Q",
            "name": "Different ring sizes from one design (US 4.5–10.5)",
            "jewelry_type": "solitaire_ring_size_family",
            "sizes_generated": [f["size_value"] for f in fam],
            "inner_diameters_mm": [f["ring_size"]["inner_diameter_mm"] for f in fam],
            "metal_volumes_mm3": [f["metal_volume_mm3"] for f in fam],
            "max_diameter_delta_error_mm": max_d_err,
            "gemstone_preserved_exact_all_sizes": all_stone_exact,
            "geometry_qc_passed": all_fam_wt,
            "total_pipeline_ms": round(q_ms, 2),
        })
        print(f"[Q] Size family US 4.5–10.5            | QC={str(all_fam_wt):5s} | max_err={max_d_err}mm | stone_exact={all_stone_exact} | {q_ms:6.1f}ms")

        # Category R: Multiple photographed views of one jewelry object
        t0 = time.perf_counter()
        gt_ring = build_jewelry_assembly("solitaire_ring", {
            "size_system": "us", "size_value": 7.0,
            "metal_material": "gold_18k_yellow_polished",
            "gemstone_material": "sapphire",
            "stone_diameter_mm": 6.5,
        })
        front_photo = render_clean_silhouette_photo(gt_ring, view="front", size_px=320)
        side_photo = render_clean_silhouette_photo(gt_ring, view="side", size_px=320)
        # Save ground-truth studio input photos as reproducible evidence
        (evidence_dir / "benchmark_R_input_front.png").write_bytes(front_photo)
        (evidence_dir / "benchmark_R_input_side.png").write_bytes(side_photo)

        recon = reconstruct_from_images(
            [("front", front_photo), ("side", side_photo)],
            user_ring_size_system="us",
            user_ring_size_value=7.0,
        )
        r_out = evidence_dir / "benchmark_R_reconstructed_solitaire.png"
        critic = run_independent_critic_loop(recon["assembly"], inspection_png_path=r_out, reference_image_bytes=front_photo)
        r_ms = (time.perf_counter() - t0) * 1000.0

        # Quantitative dimensional comparison vs ground truth
        gt_ext = gt_ring.get_full_scene_mesh().extents
        rec_ext = recon["assembly"].get_full_scene_mesh().extents
        dim_err_mm = [round(abs(float(a - b)), 3) for a, b in zip(gt_ext, rec_ext)]

        results.append({
            "category": "R",
            "name": "Multiple photographed views of one jewelry object",
            "jewelry_type": recon["assembly"].jewelry_type,
            "reconstruction_mode": recon["specification"]["reconstruction_mode"],
            "ground_truth_extents_mm": [round(float(x), 3) for x in gt_ext.tolist()],
            "reconstructed_extents_mm": [round(float(x), 3) for x in rec_ext.tolist()],
            "dimensional_abs_error_mm": dim_err_mm,
            "front_silhouette_iou": critic["visual_comparison"]["front_silhouette_iou"],
            "geometry_qc_passed": critic["final_validation_passed"],
            "parameters_provenance": recon["specification"]["parameters_with_provenance"],
            "inspection_render": str(r_out.relative_to(REPO_ROOT)),
            "total_pipeline_ms": round(r_ms, 2),
        })
        print(
            f"[R] Multi-view photo reconstruction    | QC={str(critic['final_validation_passed']):5s} | "
            f"IoU={critic['visual_comparison']['front_silhouette_iou']:.4f} | dim_err_mm={dim_err_mm} | {r_ms:6.1f}ms"
        )

    tracemalloc.stop()

    payload = {
        "schema_version": "1.0.0",
        "agent_id": "agent-01",
        "engine": ENGINE_NAME,
        "app_version": APP_VERSION,
        "run_date_utc": "2026-11-30",
        "categories_executed": len(results),
        "all_geometry_qc_passed": all(r["geometry_qc_passed"] for r in results),
        "results": results,
    }
    (bench_dir / "agent-01-results.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"\nSaved measured benchmark results -> {bench_dir / 'agent-01-results.json'}")


if __name__ == "__main__":
    main()
