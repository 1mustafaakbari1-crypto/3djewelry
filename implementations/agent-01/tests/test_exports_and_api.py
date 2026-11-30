"""End-to-end tests for multi-format exports (GLB/GLTF/STL/3MF/OBJ/STEP/ZIP) & FastAPI endpoints."""

import os
from pathlib import Path

from fastapi.testclient import TestClient

from jewelforge.cad import build_jewelry_assembly
from jewelforge.export import export_assembly_bundle
from jewelforge.models import JewelryCategory, JewelryDesignSpec


def test_multi_format_export_and_roundtrip_verification(tmp_path: Path):
    asm = build_jewelry_assembly(JewelryDesignSpec(category=JewelryCategory.RING_SOLITAIRE))
    bundle = export_assembly_bundle(asm, tmp_path / "out", base_name="test_solitaire")
    assert bundle["all_verified"] is True
    for fmt in ("glb", "gltf", "stl", "3mf", "obj", "step"):
        assert bundle["verifications"][fmt]["valid"] is True
        assert Path(bundle["files"][fmt]).exists()
    assert Path(bundle["files"]["package_zip"]).exists()


def test_full_api_workflow(tmp_path: Path):
    os.environ["JEWELFORGE_DATA_DIR"] = str(tmp_path / "api_data")
    # Reimport app submodule with isolated tmp data dir
    import jewelforge.api.app as api_mod
    from jewelforge.storage import ProjectStore

    api_mod.store = ProjectStore(tmp_path / "api_data")
    client = TestClient(api_mod.app)

    assert client.get("/api/health").status_code == 200
    assert len(client.get("/api/materials").json()["metals"]) >= 14
    assert len(client.get("/api/sizing/table").json()["rows"]) >= 20

    # Create project
    p = client.post("/api/projects", json={"name": "API Benchmark Ring"}).json()
    pid = p["project_id"]

    # Build solitaire ring
    build_res = client.post(
        f"/api/projects/{pid}/build",
        json={"design": JewelryDesignSpec(category=JewelryCategory.RING_SOLITAIRE).model_dump()},
    )
    assert build_res.status_code == 200
    bdata = build_res.json()
    assert bdata["validation"]["passed_geometry_gate"] is True
    assert bdata["exports"]["all_verified"] is True
    assert bdata["manufacturing"]["release_gate_level"] == 4

    # Download GLB & STEP from API
    glb_url = bdata["exports"]["urls"]["glb"]
    step_url = bdata["exports"]["urls"]["step"]
    assert client.get(glb_url).status_code == 200
    step_resp = client.get(step_url)
    assert step_resp.status_code == 200
    assert step_resp.text.startswith("ISO-10303-21;")

    # Non-uniform resize via API
    rsz = client.post(
        f"/api/projects/{pid}/resize",
        json={
            "design": bdata["design"],
            "target_system": "US",
            "target_value": "9",
            "family_values": ["5", "7", "9"],
        },
    )
    assert rsz.status_code == 200
    assert len(rsz.json()["size_family"]) == 3

    # Level 5 Engineering Sign-Off
    rev = client.post(
        f"/api/projects/{pid}/review",
        json={"reviewer_name": "M. Akbari", "reviewer_role": "Lead CAD Engineer", "approved": True, "notes": "Verified"},
    )
    assert rev.status_code == 200
    b2 = client.post(
        f"/api/projects/{pid}/build",
        json={"design": bdata["design"]},
    ).json()
    assert b2["manufacturing"]["release_gate_level"] == 5
