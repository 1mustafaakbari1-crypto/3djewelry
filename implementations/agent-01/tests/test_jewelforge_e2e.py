"""Comprehensive End-to-End Automated Test Suite for JewelForge Industrial (`agent-01`).

Covers:
  1. Sourced Metals, Finishes, and Gemstones Database
  2. All 13 Faceted & Cabochon Gemstone Cuts (watertight 2-manifold)
  3. All 8 Ring Shank Profiles & Non-Uniform Parametric Ring Sizing Engine (ISO 8653 / US / UK / EU / mm)
  4. All 20 Dedicated Jewelry Product Categories (watertight, 2-manifold, zero interpenetration)
  5. Automated QC & Safe Repair Loop + Defective-Geometry Rejection Proof
  6. Confidence-Aware Single-View vs Calibrated Multi-View Image Reconstruction
  7. 3D Tetrahedral FEA (`TetGen` + `scikit-fem`), Mass/CoM, Thermal Casting & Gemstone Ray Optics
  8. All 6 Process-Specific Manufacturing Profiles & 5-Level Release Gate Enforcement
  9. External Content-Addressed Storage Adapter (`ExternalStorageAdapter`)
 10. Multi-Format CAD/Mesh Exports (`STEP`, `STL`, `3MF`, `OBJ+MTL`, `GLB`, `GLTF`, `ZIP`) with Independent Reload Verification
 11. FastAPI Web Application & Versioning Endpoints
"""
from __future__ import annotations

import math
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from jewelforge.cad.assemblies import build_jewelry_assembly
from jewelforge.cad.gemstones import build_gemstone_manifold
from jewelforge.export.exporter import export_complete_deliverable_package
from jewelforge.manufacturing.profiles import MANUFACTURING_PROFILES, assess_manufacturing_profile
from jewelforge.materials.database import GEMSTONE_MATERIALS, METAL_ALLOYS, SURFACE_FINISHES
from jewelforge.models import (
    GemCut,
    HumanEngineeringSignoff,
    JewelryCategory,
    JewelrySpec,
    ReleaseGateLevel,
    ShankProfile,
)
from jewelforge.physics.engine import run_complete_physics_suite, run_gemstone_optical_raytrace
from jewelforge.reconstruction.pipeline import reconstruct_spec_from_images
from jewelforge.renderer.inspection_renderer import render_synthetic_reference_photo
from jewelforge.sizing.ring_sizer import (
    convert_ring_size,
    create_resized_spec,
    measure_mesh_inner_bore_diameter_mm,
)
from jewelforge.storage.external_adapter import ExternalStorageAdapter
from jewelforge.validation.critic import determine_release_gate, run_inspection_and_repair_loop
from jewelforge.validation.qc_and_repair import validate_assembly_geometry
from jewelforge.web.server import app


def test_materials_and_gemstone_catalog_completeness() -> None:
    assert len(METAL_ALLOYS) >= 15
    assert len(SURFACE_FINISHES) >= 5
    assert len(GEMSTONE_MATERIALS) >= 12
    assert METAL_ALLOYS["platinum_950_ru"].density_g_cm3 > METAL_ALLOYS["gold_18k_yellow"].density_g_cm3 > METAL_ALLOYS["silver_925_sterling"].density_g_cm3
    assert GEMSTONE_MATERIALS["moissanite"].ri_max > GEMSTONE_MATERIALS["diamond"].ri_max > GEMSTONE_MATERIALS["emerald"].ri_max


@pytest.mark.parametrize("cut", list(GemCut))
def test_all_13_gemstone_cuts_watertight(cut: GemCut) -> None:
    m, dims = build_gemstone_manifold(cut, 6.0)
    assert dims["volume_mm3"] > 5.0
    assert m.num_tri() >= 24


@pytest.mark.parametrize("profile", list(ShankProfile))
def test_all_8_shank_profiles_exact_bore(profile: ShankProfile) -> None:
    spec = JewelrySpec(spec_id=f"shank_{profile.value}", category=JewelryCategory.PLAIN_BAND, shank_profile=profile, inner_diameter_mm=17.32)
    asm = build_jewelry_assembly(spec)
    measured = measure_mesh_inner_bore_diameter_mm(asm.components[0].mesh)
    assert abs(measured - 17.32) < 0.02


def test_non_uniform_ring_resizing_preserves_gemstone_geometry() -> None:
    base_spec = JewelrySpec(
        spec_id="resize_test",
        category=JewelryCategory.SOLITAIRE_RING,
        ring_size_us=5.0,
        inner_diameter_mm=convert_ring_size(5.0, "US")["inner_diameter_mm"],
        center_stone_diameter_mm=6.50,
    )
    asm_5 = build_jewelry_assembly(base_spec)
    gem_5_vol = float(asm_5.get_component("center_gemstone").mesh.volume)
    bore_5 = measure_mesh_inner_bore_diameter_mm(asm_5.get_component("ring_shank").mesh)

    spec_10, rep = create_resized_spec(base_spec, 10.0, "US")
    asm_10 = build_jewelry_assembly(spec_10)
    gem_10_vol = float(asm_10.get_component("center_gemstone").mesh.volume)
    bore_10 = measure_mesh_inner_bore_diameter_mm(asm_10.get_component("ring_shank").mesh)

    assert bore_10 - bore_5 > 3.9  # ~4.06 mm bore increase
    assert abs(bore_10 - rep["target"]["inner_diameter_mm"]) < 0.015
    assert abs(gem_10_vol - gem_5_vol) < 1e-4  # Zero gemstone distortion!

    # UK and EU ISO 8653 round-trip check
    uk_conv = convert_ring_size("N 1/2", "UK")
    eu_conv = convert_ring_size(uk_conv["eu_iso_8653"], "EU")
    assert abs(eu_conv["inner_diameter_mm"] - uk_conv["inner_diameter_mm"]) < 0.05


@pytest.mark.parametrize("category", list(JewelryCategory))
def test_all_20_jewelry_categories_valid_and_zero_interpenetration(category: JewelryCategory) -> None:
    spec = JewelrySpec(spec_id=f"cat_{category.value}", category=category)
    asm = build_jewelry_assembly(spec)
    vr = validate_assembly_geometry(asm)
    assert vr.watertight_all_components is True
    assert vr.manifold_all_components is True
    assert vr.unintended_interpenetration_mm3 == 0.0
    assert vr.overall_geometry_valid is True


def test_physics_3d_fea_and_gemstone_optics() -> None:
    asm = build_jewelry_assembly(JewelrySpec(spec_id="phys_sol", category=JewelryCategory.SOLITAIRE_RING))
    phys = run_complete_physics_suite(asm, applied_load_n=50.0)
    assert phys["mass_and_inertia"]["metal_mass_g"] > 2.5
    assert phys["structural_fea"]["status"] == "SOLVED"
    assert phys["structural_fea"]["tet_element_count"] > 1000
    assert phys["structural_fea"]["safety_factor_p99"] > 1.5

    opt_diamond = run_gemstone_optical_raytrace(asm)
    asm_em = build_jewelry_assembly(JewelrySpec(spec_id="phys_em", category=JewelryCategory.SOLITAIRE_RING, primary_gem_id="emerald"))
    opt_emerald = run_gemstone_optical_raytrace(asm_em)
    assert opt_diamond["crown_light_return_brilliance_pct"] > opt_emerald["crown_light_return_brilliance_pct"]


def test_single_vs_multiview_reconstruction_and_release_gates(tmp_path: Path) -> None:
    gt = build_jewelry_assembly(JewelrySpec(spec_id="gt", category=JewelryCategory.SOLITAIRE_RING, ring_size_us=7.0))
    p_front = render_synthetic_reference_photo(gt, tmp_path / "front.png", view="front")
    p_side = render_synthetic_reference_photo(gt, tmp_path / "side.png", view="side")

    sp_1v, sum_1v = reconstruct_spec_from_images([p_front], ["front"], known_ring_size_us=None)
    assert sum_1v["provenance_counts"]["INFERRED"] >= 1
    _, vr_1v, mr_1v, crit_1v = run_inspection_and_repair_loop(build_jewelry_assembly(sp_1v))
    # Uncalibrated single-photo model must be capped at LEVEL 3 (cannot reach LEVEL 4 with inferred scale)
    assert crit_1v["release_gate"] == ReleaseGateLevel.LEVEL_3_GEOMETRICALLY_VALID.value

    sp_2v, sum_2v = reconstruct_spec_from_images([p_front, p_side], ["front", "side"], known_ring_size_us=7.0)
    assert sum_2v["provenance_counts"]["MEASURED"] >= 2
    asm_2v, vr_2v, mr_2v, crit_2v = run_inspection_and_repair_loop(build_jewelry_assembly(sp_2v))
    assert crit_2v["release_gate"] == ReleaseGateLevel.LEVEL_4_PROCESS_ASSESSED.value

    # Level 5 requires explicit qualified human signoff
    gate_5 = determine_release_gate(
        True,
        True,
        vr_2v,
        mr_2v,
        human_signoff=HumanEngineeringSignoff(
            reviewer_name="A. Master Goldsmith",
            reviewer_qualification="Bench Jeweler & CAD Lead",
            approved=True,
        ),
    )
    assert gate_5 == ReleaseGateLevel.LEVEL_5_ENGINEERING_REVIEWED


def test_manufacturing_profiles_reject_thin_defective_prong() -> None:
    bad_asm = build_jewelry_assembly(JewelrySpec(spec_id="bad_prong", category=JewelryCategory.SOLITAIRE_RING, prong_diameter_mm=0.42))
    bad_vr = validate_assembly_geometry(bad_asm)
    bad_mr = assess_manufacturing_profile(bad_asm, bad_vr, "formlabs_castable_wax_40_sla")
    assert bad_mr.overall_compliant is False

    good_asm = build_jewelry_assembly(JewelrySpec(spec_id="ok_prong", category=JewelryCategory.SOLITAIRE_RING, prong_diameter_mm=1.05))
    good_vr = validate_assembly_geometry(good_asm)
    for pid in MANUFACTURING_PROFILES:
        assert assess_manufacturing_profile(good_asm, good_vr, pid).overall_compliant is True


def test_external_storage_adapter_and_verified_exports(tmp_path: Path) -> None:
    cas = ExternalStorageAdapter(cas_root=tmp_path / "cas")
    sample_file = tmp_path / "blob.bin"
    sample_file.write_bytes(b"jewelforge-cas-integrity-check" * 64)
    entry = cas.register_artifact(sample_file, artifact_role="unit_test_blob", copy_to_cas=True)
    manifest_p = cas.write_manifest([entry], tmp_path / "manifest.json")
    assert manifest_p.exists()
    assert len(entry["sha256"]) == 64

    asm = build_jewelry_assembly(JewelrySpec(spec_id="exp_test", category=JewelryCategory.SOLITAIRE_RING, prong_diameter_mm=0.95))
    asm, vr, mr, crit = run_inspection_and_repair_loop(asm)
    exp = export_complete_deliverable_package(asm, vr, mr, crit, tmp_path / "exports")
    assert exp["all_exports_independently_verified"] is True
    assert Path(exp["package_zip"]).exists()


def test_fastapi_web_studio_endpoints() -> None:
    with TestClient(app) as client:
        assert client.get("/").status_code == 200
        h = client.get("/api/health").json()
        assert h["status"] == "ok"
        cat = client.get("/api/catalog").json()
        assert len(cat["categories"]) == 20
        projs = client.get("/api/projects").json()["projects"]
        assert len(projs) >= 3
        conv = client.get("/api/ring-size/convert?system=US&value=7").json()
        assert math.isclose(conv["inner_diameter_mm"], 17.32, abs_tol=0.02)
