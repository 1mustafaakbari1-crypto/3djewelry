"""Comprehensive Engineering Verification & Integration Test Suite for JEWELFORGE INDUSTRIAL (Agent-01)."""

from __future__ import annotations

import math
from pathlib import Path
import numpy as np
import pytest
import trimesh
from fastapi.testclient import TestClient

from jewelforge.materials import METALS, GEMSTONES, SUPPORTED_CUTS, get_material, list_materials
from jewelforge.sizing import parse_ring_size, get_conversion_table, RING_PROFILES
from jewelforge.cad.gemstones import create_gemstone_mesh, estimate_carat_weight
from jewelforge.cad.assemblies import (
    BUILDERS,
    RING_TYPES,
    build_jewelry_assembly,
    resize_ring_assembly,
    generate_ring_size_family,
)
from jewelforge.validation import validate_mesh, validate_assembly, repair_mesh_safely, evaluate_release_gate
from jewelforge.physics import run_full_physics_suite
from jewelforge.manufacturing import assess_manufacturing, MANUFACTURING_PROFILES
from jewelforge.exporters import export_all_deliverables
from jewelforge.reconstruction import reconstruct_from_images
from jewelforge.critic import render_clean_silhouette_photo, run_independent_critic_loop


# ---------------------------------------------------------------------------
# 1. Materials & Optical Physics Constants
# ---------------------------------------------------------------------------
def test_material_database_and_optics():
    mat_list = list_materials()
    assert len(mat_list["metals"]) >= 16
    assert len(mat_list["gemstones"]) >= 12

    pt = METALS["platinum_950_polished"]
    g18y = METALS["gold_18k_yellow_polished"]
    ag = METALS["silver_925_polished"]
    assert pt.density_g_cm3 > g18y.density_g_cm3 > ag.density_g_cm3

    dia = GEMSTONES["diamond"]
    assert 2.41 <= dia.ior <= 2.42
    # Diamond exact normal Fresnel R0 = ((2.418-1)/(2.418+1))^2 ~= 0.172
    assert abs(dia.fresnel_r0 - 0.172) < 0.003
    # Diamond exact TIR critical angle = arcsin(1/2.418) ~= 24.43 deg
    assert abs(dia.critical_angle_deg - 24.43) < 0.1


# ---------------------------------------------------------------------------
# 2. ISO 8653 / US / UK Ring Sizing Accuracy
# ---------------------------------------------------------------------------
def test_ring_size_standards():
    us7 = parse_ring_size("us", 7.0)
    assert abs(us7.inner_diameter_mm - 17.3196) < 0.01
    assert abs(us7.inner_circumference_mm - 54.411) < 0.05
    assert us7.uk_size == "N 1/2"

    eu54 = parse_ring_size("eu", 54.0)
    assert abs(eu54.inner_circumference_mm - 54.0) < 1e-4
    assert abs(eu54.inner_diameter_mm - 54.0 / math.pi) < 0.002

    uk_l_half = parse_ring_size("uk", "L 1/2")
    assert abs(uk_l_half.us_size - 6.0) < 0.15

    tbl = get_conversion_table()
    assert len(tbl) == 21  # US 3.0 to 13.0 in 0.5 steps


# ---------------------------------------------------------------------------
# 3. All 12 Gemstone Cuts Watertight & Manifold
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("cut", SUPPORTED_CUTS)
def test_all_gemstone_cuts_watertight(cut: str):
    mesh = create_gemstone_mesh(cut=cut, diameter_mm=6.5)
    assert mesh.is_watertight, f"Gemstone cut {cut} is not watertight!"
    assert mesh.is_volume, f"Gemstone cut {cut} has invalid winding/volume!"
    assert mesh.volume > 20.0
    # 6.5 mm round brilliant diamond should be ~1.0 ct (0.90–1.15 ct depending on girdle)
    if cut == "round_brilliant":
        ct = estimate_carat_weight(mesh, GEMSTONES["diamond"].density_g_cm3)
        assert 0.85 <= ct <= 1.15, f"Unexpected 6.5mm round brilliant carat weight: {ct}"


# ---------------------------------------------------------------------------
# 4. All 16 Jewelry Categories Build Watertight Manifold Geometry
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("jtype", sorted(BUILDERS.keys()))
def test_all_jewelry_builders_valid(jtype: str):
    asm = build_jewelry_assembly(jtype)
    val = validate_assembly(asm)
    assert val["overall_passed"], f"{jtype} failed validation: {val}"
    assert val["castable_metal_report"]["is_watertight"]
    assert val["castable_metal_report"]["manifold3d_status"] == "VALID"
    assert val["castable_metal_report"]["wall_thickness_mm"]["median_mm"] > 0.4


# ---------------------------------------------------------------------------
# 5. Non-Uniform Parametric Ring Resizing & Size Family
# ---------------------------------------------------------------------------
def test_non_uniform_ring_resizing_preserves_gemstone():
    resized, rep = resize_ring_assembly(
        "solitaire_ring",
        {"size_system": "us", "size_value": 5.5, "stone_diameter_mm": 6.5, "prong_diameter_mm": 0.95},
        target_system="us",
        target_value=9.5,
    )
    assert rep["global_uniform_scaling_used"] is False
    assert rep["gemstone_preserved_exact"] is True
    assert rep["verified_gemstone_invariance_max_delta_mm"] < 1e-4
    assert rep["diameter_delta_error_mm"] < 0.02
    assert validate_assembly(resized)["overall_passed"]

    fam = generate_ring_size_family("solitaire_ring", {"stone_diameter_mm": 6.5}, "us", [5.0, 7.0, 9.0])
    assert len(fam) == 3
    assert all(f["gemstone_preserved_exact"] for f in fam)
    # Larger size must have strictly more metal volume
    assert fam[0]["metal_volume_mm3"] < fam[1]["metal_volume_mm3"] < fam[2]["metal_volume_mm3"]


# ---------------------------------------------------------------------------
# 6. Intentional Defect Injection & Safe Mesh Repair Loop
# ---------------------------------------------------------------------------
def test_defect_detection_and_safe_repair():
    asm = build_jewelry_assembly("plain_band", {"size_value": 7.0})
    good_mesh = asm.components[0].mesh

    # Inject real defects: inverted winding + duplicate faces + open triangle hole!
    bad = good_mesh.copy()
    bad.invert()  # Defect 1: negative signed volume / inverted normals
    # Defect 2: duplicate first 5 faces
    dup_faces = np.vstack([bad.faces, bad.faces[:5]])
    bad_dup = trimesh.Trimesh(vertices=bad.vertices.copy(), faces=dup_faces, process=False)

    pre = validate_mesh(bad_dup, name="corrupted_ring", measure_thickness=False)
    assert not pre["passed"]
    codes = {d["code"] for d in pre["defects"]}
    assert "DUPLICATE_FACES" in codes
    assert "INVERTED_OR_INVALID_NORMALS" in codes

    fixed, rlog = repair_mesh_safely(bad_dup)
    assert rlog["repair_needed"] is True
    assert rlog["after_passed"] is True
    assert rlog["micro_detail_preserved"] is True
    assert fixed.is_watertight and fixed.volume > 0

    # Also test open hole repair
    hole_faces = np.delete(good_mesh.faces, [10], axis=0)
    holed = trimesh.Trimesh(vertices=good_mesh.vertices.copy(), faces=hole_faces, process=False)
    pre_h = validate_mesh(holed, name="holed_ring", measure_thickness=False)
    assert pre_h["open_boundary_edges"] == 3
    assert not pre_h["passed"]
    fixed_h, rlog_h = repair_mesh_safely(holed)
    assert rlog_h["after_passed"] is True
    assert fixed_h.is_watertight


# ---------------------------------------------------------------------------
# 7. Physics, Manufacturing Profiles & Industrial Release Gates
# ---------------------------------------------------------------------------
def test_physics_manufacturing_and_release_gates():
    sol = build_jewelry_assembly("solitaire_ring")
    phys = run_full_physics_suite(sol)
    assert phys["mass_and_inertia"]["metal_mass_g"] > 2.0
    assert 0.85 <= phys["mass_and_inertia"]["gemstone_total_carats"] <= 1.15
    assert phys["structural_mechanics"]["ring_shank_analysis"]["safety_factor_vs_yield"] > 1.0
    assert phys["structural_mechanics"]["prong_cantilever_analysis"]["safety_factor_vs_yield"] > 0.5
    assert "*MATERIAL" in phys["fea_adapter"]["inp_preview"]

    # Castable Wax 40 assessment
    mfg_wax = assess_manufacturing(sol, "castable_wax_40")
    assert mfg_wax["overall_status"] in ("PASS_WITH_REVIEW", "WARN_REQUIRES_REVIEW")

    # Release gate MUST stop at Level 4 without human approval
    val = validate_assembly(sol)
    gate_auto = evaluate_release_gate(val, mfg_wax, has_parametric_source=True, human_approved=False)
    assert gate_auto["gate_level"] == 4
    assert gate_auto["production_certified"] is False
    assert gate_auto["requires_human_engineering_review"] is True

    # CNC must correctly FAIL on interlocking chain assembly!
    chain = build_jewelry_assembly("chain_assembly")
    mfg_cnc = assess_manufacturing(chain, "cnc_5axis")
    assert mfg_cnc["overall_status"] == "FAIL"


# ---------------------------------------------------------------------------
# 8. Multi-Format Export & Independent Round-Trip Verification
# ---------------------------------------------------------------------------
def test_all_exports_roundtrip_verified(tmp_path: Path):
    asm = build_jewelry_assembly("solitaire_ring")
    val = validate_assembly(asm)
    phys = run_full_physics_suite(asm)
    mfg = assess_manufacturing(asm, "castable_wax_40", validation_report=val)
    gate = evaluate_release_gate(val, mfg)

    res = export_all_deliverables(asm, tmp_path / "exp", val, phys, mfg, gate, include_step=True)
    assert res["all_verified"] is True
    for fmt in ("GLB", "STL", "OBJ+MTL", "3MF", "STEP-AP214-FACETED", "ZIP-PACKAGE"):
        assert fmt in res["exports"]
        assert res["exports"][fmt]["verified"] is True
        assert len(res["exports"][fmt]["sha256"]) == 64


# ---------------------------------------------------------------------------
# 9. Single-View & Multi-View Photographic Reconstruction (Benchmark R)
# ---------------------------------------------------------------------------
def test_multiview_photographic_reconstruction():
    gt = build_jewelry_assembly("solitaire_ring", {
        "size_system": "us", "size_value": 7.0,
        "metal_material": "gold_18k_yellow_polished",
        "gemstone_material": "sapphire",
        "stone_diameter_mm": 6.5,
    })
    front_png = render_clean_silhouette_photo(gt, view="front", size_px=300)
    side_png = render_clean_silhouette_photo(gt, view="side", size_px=300)

    # Single-view mode must explicitly mark occluded depth as INFERRED
    single = reconstruct_from_images([("front", front_png)], user_ring_size_value=7.0)
    assert single["specification"]["reconstruction_mode"] == "SINGLE_VIEW_PARAMETRIC_PRIOR"
    assert single["specification"]["parameters_with_provenance"]["band_width_mm"]["status"] == "INFERRED"
    assert validate_assembly(single["assembly"])["overall_passed"]

    # Multi-view mode upgrades band_width_mm to OBSERVED and detects sapphire!
    multi = reconstruct_from_images([("front", front_png), ("side", side_png)], user_ring_size_value=7.0)
    assert multi["specification"]["reconstruction_mode"] == "MULTI_VIEW_SILHOUETTE_PARAMETRIC_FUSION"
    assert multi["specification"]["parameters_with_provenance"]["band_width_mm"]["status"] == "OBSERVED"
    assert multi["specification"]["jewelry_type"]["value"] == "solitaire_ring"

    critic = run_independent_critic_loop(multi["assembly"], reference_image_bytes=front_png)
    assert critic["final_validation_passed"] is True
    assert critic["visual_comparison"]["front_silhouette_iou"] > 0.50


# ---------------------------------------------------------------------------
# 10. End-to-End FastAPI Workflow Integration Test
# ---------------------------------------------------------------------------
def test_fastapi_end_to_end_workflow(tmp_path: Path, monkeypatch):
    from jewelforge import api
    from jewelforge.projects import ProjectStore

    monkeypatch.setattr(api, "store", ProjectStore(tmp_path / "projects"))
    client = TestClient(api.app)

    assert client.get("/api/health").status_code == 200
    assert client.get("/api/catalog").status_code == 200

    p = client.post("/api/projects", json={"name": "API Integration Ring"}).json()
    pid = p["project_id"]

    # v1: Generate solitaire
    v1 = client.post(f"/api/projects/{pid}/generate", json={
        "jewelry_type": "solitaire_ring",
        "parameters": {"size_system": "us", "size_value": 6.5},
        "manufacturing_profile": "castable_wax_40",
        "include_step": True,
        "render_inspection": False,
    })
    assert v1.status_code == 200
    v1_data = v1.json()
    assert v1_data["version"] == 1
    assert v1_data["release_gate"]["gate_level"] == 4
    assert v1_data["exports"]["all_verified"] is True

    # Download actual GLB and STL via API
    glb_name = v1_data["exports"]["exports"]["GLB"]["filename"]
    dl = client.get(f"/api/projects/{pid}/versions/1/files/{glb_name}")
    assert dl.status_code == 200 and len(dl.content) > 5000

    # v2: Resize non-uniformly to US 8.5
    v2 = client.post(f"/api/projects/{pid}/resize", json={
        "target_system": "us", "target_value": 8.5,
    })
    assert v2.status_code == 200
    assert v2.json()["resize_report"]["gemstone_preserved_exact"] is True

    # Compare v1 vs v2
    cmp_res = client.get(f"/api/projects/{pid}/compare?v1=1&v2=2").json()
    assert cmp_res["metal_mass_delta_g"] > 0

    # Record qualified Level 5 approval
    app_res = client.post(f"/api/projects/{pid}/approve", json={
        "version": 2, "reviewer_name": "Chief Goldsmith", "notes": "Approved for wax cast.",
    })
    assert app_res.status_code == 200
    assert app_res.json()["release_gate"]["gate_level"] == 5


def test_showcase_v5_universal_sizing_delicate_weight_and_diamonds(tmp_path):
    """Verify v5 delicate weight (2-10g), universal sizing, small diamonds + editable multi-part CAD exports."""
    import io, zipfile
    from jewelforge.showcase_engine import (
        build_and_export_showcase_ring,
        export_editable_grouped_obj,
        export_editable_cad_bundle_zip,
    )

    out_dir = tmp_path / "ring_2_custom"
    rec = build_and_export_showcase_ring(
        "ring_2_scalloped",
        out_dir,
        overrides={
            "size_system": "us",
            "size_value": 10.0,
            "scale_xy": 0.90,
            "sheet_thickness_mm": 0.50,
            "band_width_mm": 1.70,
            "stone_mode": "center_and_pave",
            "stone_material": "diamond",
            "stone_size_mm": 2.2,
        },
    )
    assert rec["qc_passed"] is True
    assert rec["castable_bodies"] == 1
    assert abs(rec["inner_diameter_mm"] - 19.76) < 0.15
    assert 1.5 <= rec["mass_22k_g"] <= 8.0
    assert rec["stone_count"] >= 9
    assert rec["stone_carats"] > 0.05

    # Editable multi-part grouped OBJ must contain distinct editable groups
    obj_txt = export_editable_grouped_obj(out_dir).decode("utf-8")
    assert "o shank" in obj_txt
    assert "o filigree_crown" in obj_txt
    assert "o prongs_and_seats" in obj_txt
    assert "o gemstones" in obj_txt

    # Editable CAD ZIP bundle must contain all 6 editable CAD formats
    zbytes = export_editable_cad_bundle_zip(out_dir, "ring_2_scalloped")
    with zipfile.ZipFile(io.BytesIO(zbytes), "r") as zf:
        names = set(zf.namelist())
    assert {
        "ring_2_scalloped_editable.obj",
        "ring_2_scalloped_multipart.3mf",
        "ring_2_scalloped_castable_metal.stl",
        "ring_2_scalloped_multinode.glb",
        "ring_2_scalloped_cad.step",
        "ring_2_scalloped_parametric_recipe.json",
    }.issubset(names)


def test_showcase_v5_api_customize_and_reset():
    """Verify live FastAPI /api/showcase/collection, /api/showcase/customize & /api/showcase/reset."""
    from fastapi.testclient import TestClient
    from jewelforge.api import app

    client = TestClient(app)
    r_col = client.get("/api/showcase/collection")
    assert r_col.status_code == 200
    rings = r_col.json()["rings"]
    assert len(rings) == 89  # 38 legacy catalog models, Image 21, and 50 Afghan concepts
    catalog_rings = [r for r in rings if not r.get("concept_only") and r["id"] != "ring_39_image21_flower_statement"]
    assert len(catalog_rings) == 38 and all(r["qc_passed"] for r in catalog_rings)
    concepts = [r for r in rings if r.get("concept_only")]
    assert len(concepts) == 50 and all(not r["qc_passed"] and not r["manufacturing_approved"] for r in concepts)
    crown = next(r for r in concepts if r["category"] == "crown")
    assert crown["preview_url"].endswith("/preview.jpg")
    preview = client.get(crown["preview_url"])
    assert preview.status_code == 200 and preview.headers["content-type"].startswith("image/jpeg")
    assert preview.content[:2] == bytes((255, 216))
    # The Atelier viewer schema must bridge archive catalog field names and
    # must never treat a product-listing webpage as if it were an image.
    concept = next(r for r in concepts if r["id"] == "afghan50_26_ishkar_pendant")
    assert concept["glb_url"] == concept["model_url"]
    assert concept["reference_url"] == concept["preview_url"]
    assert [v["label"] for v in concept["ref_views"]] == [
        "Three-quarter model view", "Front model view", "Side profile model view"
    ]
    for view in concept["ref_views"]:
        image = client.get(view["url"])
        assert image.status_code == 200 and image.headers["content-type"].startswith("image/jpeg")
    model = client.get(concept["glb_url"])
    assert model.status_code == 200 and model.content[:4] == b"glTF"
    image21 = next(r for r in rings if r["id"] == "ring_39_image21_flower_statement")
    assert image21["qc_passed"] is False
    assert image21["castable_bodies"] == 7
    artdeco = rings[0]
    assert artdeco["id"] == "ring_6_artdeco_1920"
    assert len(artdeco["ref_views"]) == 3
    assert len(artdeco["parts_meta"]) == 6

    # Customize individual parts of the 1920s Art Deco ring (bigger bezel + two-tone metal)
    r_part = client.post("/api/showcase/customize", json={
        "ring_id": "ring_6_artdeco_1920",
        "size_system": "us",
        "size_value": 7.0,
        "part_transforms": {
            "outer_cushion_frame": {"scale": 1.2, "material": "gold_22k_yellow_polished"},
            "gemstone_1": {"scale": 1.25, "material": "sapphire"},
        },
    })
    assert r_part.status_code == 200
    assert r_part.json()["qc_passed"] is True
    r_art_rst = client.post("/api/showcase/reset/ring_6_artdeco_1920")
    assert r_art_rst.status_code == 200
    assert r_art_rst.json()["qc_passed"] is True

    # Customize ring_5_floral_diamond to US 8.5, 18K Rose Gold, Ruby gemstones
    r_cust = client.post("/api/showcase/customize", json={
        "ring_id": "ring_5_floral_diamond",
        "size_system": "us",
        "size_value": 8.5,
        "metal_material": "gold_18k_rose_polished",
        "stone_material": "ruby",
    })
    assert r_cust.status_code == 200
    cdata = r_cust.json()
    assert cdata["qc_passed"] is True
    assert abs(cdata["ring_size_us"] - 8.5) < 0.05
    assert cdata["stone_count"] == 9
    assert cdata["stone_material"] == "ruby"

    # Reset cleanly back to 22K Diamond default!
    r_rst = client.post("/api/showcase/reset/ring_5_floral_diamond")
    assert r_rst.status_code == 200
    assert r_rst.json()["stone_material"] == "diamond"
    assert abs(r_rst.json()["ring_size_us"] - 7.0) < 0.05


def test_direct_downloads_surface_controls_and_history_backup():
    """Verify edge softness controls, universal attachment downloads, Drive 100 MB stats, and History/Backup API."""
    from fastapi.testclient import TestClient
    from jewelforge.api import app
    client = TestClient(app)

    # 1. Edge softness & surface roughness live customization
    r_soft = client.post("/api/showcase/customize", json={
        "ring_id": "ring_2_scalloped",
        "size_system": "US",
        "size_value": "7",
        "edge_softness": 0.90,
        "surface_roughness": 0.22,
        "fast_qc": True,
    })
    assert r_soft.status_code == 200
    assert r_soft.json()["qc_passed"] is True
    assert client.post("/api/showcase/reset/ring_2_scalloped").status_code == 200

    # 2. Direct cross-browser attachment downloads
    for fmt in ("zip", "obj", "stl", "3mf", "glb", "json"):
        r_dl = client.get(f"/api/showcase/download/ring_6_artdeco_1920/{fmt}")
        assert r_dl.status_code == 200
        assert "attachment" in r_dl.headers.get("content-disposition", "")
        assert "application/octet-stream" in r_dl.headers.get("content-type", "")
        assert len(r_dl.content) > 100

    # 3. Export stats & Google Drive 100 MB limit check
    r_stats = client.get("/api/showcase/export-stats/ring_6_artdeco_1920")
    assert r_stats.status_code == 200
    sdata = r_stats.json()
    assert sdata["under_drive_100mb_limit"] is True
    assert sdata["drive_limit_mb"] == 100.0

    # 4. History & Backup CRUD + download
    r_save = client.post("/api/showcase/history", json={
        "action": "Test Snapshot",
        "ring_id": "ring_6_artdeco_1920",
        "ring_name": "1920s Art Deco Filigree",
        "payload": {"edge_softness": 0.62},
    })
    assert r_save.status_code == 200
    snap_id = r_save.json()["entry"]["id"]
    assert client.get("/api/showcase/history").status_code == 200
    r_bk = client.get("/api/showcase/backup/download")
    assert r_bk.status_code == 200
    assert "attachment" in r_bk.headers.get("content-disposition", "")
    assert client.delete(f"/api/showcase/history/{snap_id}").status_code == 200

    # 5. The central portal exposes each app; the atelier retains its workflow UI.
    portal = client.get("/").text
    assert "3D JEWELRY WORKSPACE" in portal
    assert all(name in portal for name in ("Archive", "Atelier Viewer", "CAD Studio", "Image 21 Model"))
    html = client.get("/atelier").text
    for banned in ("part-dot", "imgEnhancerBar", "btnEnhancePhoto", "sync-dot", "· Original"):
        assert banned not in html
    assert "shelfTrack" in html and "planDrawer" in html


def test_photo_relief_prototype_and_iframe_safe_downloads():
    """Verify the 38-ring CAD catalog, Image 21 prototype and 50 Afghan concepts,
    multi-app OBJ+MTL gold/non-gold exports, working Reset to Default, Macro Zoom, and iframe-safe downloads.
    """
    from fastapi.testclient import TestClient
    from jewelforge.api import app
    from jewelforge.floral_atelier_30 import FLORAL_30_SPECS
    from jewelforge.showcase_engine import RING_CATALOG

    assert len(FLORAL_30_SPECS) == 30
    assert len(RING_CATALOG) == 38
    assert "ring_10_indian_jaali_dome" in RING_CATALOG

    client = TestClient(app)
    coll = client.get("/api/showcase/collection").json()
    assert len(coll["rings"]) == 89
    image21 = next(r for r in coll["rings"] if r["id"] == "ring_39_image21_flower_statement")
    assert image21["qc_passed"] is False
    assert image21["mfg_status"] == "FAIL_DISCONNECTED_DETAILS_AND_THIN_WALLS"

    # Verify all 30 floral rings have all 3 side views + compact GLB + QC pass
    floral_rings = [r for r in coll["rings"] if r["id"].startswith("fl_")]
    assert len(floral_rings) == 30
    for fr in floral_rings:
        assert fr["qc_passed"] is True
        assert fr["castable_bodies"] == 1
        assert len(fr.get("ref_views", [])) == 3

    # Verify 3-side views actually serve HTTP 200 for a floral ring
    for vpath in (
        "/showcase-assets/fl_02_lotus_openwork/reference.jpg",
        "/showcase-assets/fl_02_lotus_openwork/reference_side.jpg",
        "/showcase-assets/fl_02_lotus_openwork/reference_angle.jpg",
    ):
        rv = client.get(vpath)
        assert rv.status_code == 200 and len(rv.content) > 2000

    # Verify OBJ + MTL clearly separate gold_metal vs nongold_gemstone
    r_obj = client.get("/api/showcase/download/fl_02_lotus_openwork/obj")
    assert r_obj.status_code == 200
    obj_txt = r_obj.content.decode("utf-8")
    assert "usemtl gold_metal" in obj_txt and "usemtl nongold_gemstone" in obj_txt
    assert "o shank" in obj_txt and "o floral_crown" in obj_txt and "o gemstones" in obj_txt
    r_mtl = client.get("/api/showcase/download/fl_02_lotus_openwork/mtl")
    assert r_mtl.status_code == 200 and b"newmtl gold_metal" in r_mtl.content and b"newmtl nongold_gemstone" in r_mtl.content

    # Verify Reset to Default works cleanly and returns updated glb_ver
    r_rst = client.post("/api/showcase/reset/fl_03_sakura_five")
    assert r_rst.status_code == 200
    rst_j = r_rst.json()
    assert rst_j["qc_passed"] is True and rst_j.get("glb_ver")

    # Verify Streaming STL, 3MF, iframe-bypass download page & Studio Macro Zoom UI
    r_stl = client.get("/showcase-assets/ring_10_indian_jaali_dome/castable.stl")
    assert r_stl.status_code == 200 and len(r_stl.content) > 50000
    r_3mf = client.get("/showcase-assets/ring_10_indian_jaali_dome/model.3mf")
    assert r_3mf.status_code == 200 and len(r_3mf.content) > 50000
    r_top = client.get("/download/ring_10_indian_jaali_dome/zip")
    assert r_top.status_code == 200
    assert "/api/showcase/download/ring_10_indian_jaali_dome/zip" in r_top.text
    assert "drive.google.com/uc?id=" in r_top.text
    html = client.get("/atelier").text
    assert "zoomSlider" in html and "familyBar" in html and "mMtl" in html



