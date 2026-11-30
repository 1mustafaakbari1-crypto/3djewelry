"""Tests for multi-format export reload verification and FastAPI end-to-end API routes."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from jewelforge.api.app import app
from jewelforge.cad import create_default_spec, generate_jewelry_assembly
from jewelforge.export import export_complete_package
from jewelforge.manufacturing import assess_manufacturing
from jewelforge.physics import run_full_physics_analysis
from jewelforge.schemas import JewelryArchetype
from jewelforge.validation import validate_assembly


def test_complete_export_package_independent_reload_verification(tmp_path: Path):
    spec = create_default_spec(JewelryArchetype.SOLITAIRE_RING)
    asm = generate_jewelry_assembly(spec)
    val = validate_assembly(asm)
    phys = run_full_physics_analysis(asm)
    mfg = assess_manufacturing(asm, val)

    pkg = export_complete_package(asm, tmp_path, val, phys, mfg, repairs=[], include_step=True)
    assert pkg["all_verified"] is True
    formats = {v["format"] for v in pkg["verifications"]}
    assert {"GLB", "GLTF", "STL_CASTABLE_METAL", "3MF", "OBJ+MTL", "STEP_AP214_FACETED_BREP"}.issubset(formats)
    assert Path(pkg["package_zip_path"]).exists()
    assert pkg["package_zip_bytes"] > 10_000


def test_fastapi_end_to_end_workflow():
    client = TestClient(app)

    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    assert r_health.json()["agent_id"] == "agent-01"

    r_cat = client.get("/api/catalog")
    assert r_cat.status_code == 200
    assert len(r_cat.json()["archetypes"]) >= 18

    # Create project with solitaire ring
    r_create = client.post("/api/projects", json={"name": "API Test Ring", "initial_archetype": "solitaire_ring"})
    assert r_create.status_code == 200
    pid = r_create.json()["project"]["project_id"]

    # Fetch real GLB binary
    r_glb = client.get(f"/api/projects/{pid}/versions/v001/model.glb")
    assert r_glb.status_code == 200
    assert r_glb.content[:4] == b"glTF"

    # Resize non-uniformly to US 9
    r_resize = client.post(f"/api/projects/{pid}/resize", json={"version_id": "v001", "target_standard": "US", "target_value": "9"})
    assert r_resize.status_code == 200
    assert r_resize.json()["resize_report"]["uniform_scaling_used"] is False

    # Compare v001 vs v002
    r_cmp = client.get(f"/api/projects/{pid}/versions/v001/compare/v002")
    assert r_cmp.status_code == 200
    assert r_cmp.json()["mass_g_delta"] > 0

    # Download verified 3MF and STEP
    assert client.get(f"/api/projects/{pid}/versions/v002/download/3mf").status_code == 200
    r_step = client.get(f"/api/projects/{pid}/versions/v002/download/step")
    assert r_step.status_code == 200
    assert b"ISO-10303-21;" in r_step.content[:64]
