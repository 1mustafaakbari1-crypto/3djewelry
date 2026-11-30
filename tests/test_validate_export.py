import numpy as np
import pytest
import trimesh
from jf.cad.rings import RingDesign, build_ring
from jf.inspect.validate import (validate_mesh, repair_mesh,
                                 measure_wall_distribution, measure_min_wall)
from jf.export import export_all, sha256_file, _glb_json
from jf.data_access import metal, gemstone


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    r = build_ring(RingDesign(head="prong4"))
    return r, tmp_path_factory.mktemp("out")


def test_validation_passes_on_built_ring(built):
    r, _ = built
    v = validate_mesh(r["metal"], expected_components=1)
    assert v["status"] in ("pass", "info"), [c for c in v["checks"] if c["status"] == "fail"]


def test_validation_detects_a_hole(built):
    r, _ = built
    broken = trimesh.Trimesh(vertices=r["metal"].vertices,
                             faces=r["metal"].faces[:-40], process=True)
    v = validate_mesh(broken)
    assert v["status"] == "fail"
    ids = {c["id"] for c in v["checks"] if c["status"] == "fail"}
    assert "watertight" in ids or "open_boundaries" in ids


def test_validation_detects_inverted_normals(built):
    r, _ = built
    flipped = trimesh.Trimesh(vertices=r["metal"].vertices,
                              faces=r["metal"].faces[:, ::-1], process=True)
    v = validate_mesh(flipped)
    assert any(c["id"] == "volume_sign" and c["status"] == "fail" for c in v["checks"])


def test_repair_is_non_destructive(built):
    r, _ = built
    m, summary = repair_mesh(r["metal"].copy())
    assert summary["watertight_after"] is True
    assert abs(summary["volume_change_percent"]) < 0.01


def test_wall_measurement_on_known_band():
    # A plain band is a solid torus, not a shell: an inward ray from the outer surface
    # crosses 2.0 mm to the bore, but a ray from the top face crosses the full 6.0 mm
    # band width. The meaningful quantity for manufacturing is therefore the MINIMUM
    # material thickness, which must be the 2.0 mm radial thickness.
    r = build_ring(RingDesign(head="none", band_width_mm=6.0, band_thickness_mm=2.0))
    d = measure_wall_distribution(r["metal"])
    assert d["available"]
    assert abs(d["min_mm"] - 2.0) < 0.05, d
    assert abs(d["median_mm"] - 6.0) < 0.05      # most sample area crosses the width
    assert d["p2_mm"] >= 1.95


def test_wall_measurement_ignores_edges_but_keeps_the_band():
    # Regression: an earlier metric reported 0.077 mm on a 2 mm band because it measured
    # from the wrong point after filtering, and 0.02 mm because it measured sharp edges.
    r = build_ring(RingDesign(head="none"))
    d = measure_wall_distribution(r["metal"])
    assert d["min_mm"] >= 1.9, d
    assert d["edge_clearance_mm"] > 0
    assert d["samples_used"] > 100


def test_export_all_formats_reopen(built, tmp_path):
    r, _ = built
    stones = {"diamond": [p.mesh for p in r["parts"] if p.role == "stone"]}
    mats = {"metal": metal("gold_18k_yellow"), "diamond": gemstone("diamond")}
    res = export_all(r["metal"], stones, mats, tmp_path, "t")
    assert res.verification["all_reopened"] is True
    by_fmt = {c["format"]: c for c in res.verification["checked"]}
    assert by_fmt["glb"]["triangle_count_matches"] is True
    assert by_fmt["stl"]["triangle_count_matches"] is True
    # STL must be per-material: one metal file and one stone file
    stls = [f for f in res.files if f["format"] == "stl"]
    assert len(stls) == 2
    assert any(f["material"] == "metal" for f in stls)


def test_glb_has_real_materials(built, tmp_path):
    r, _ = built
    stones = {"diamond": [p.mesh for p in r["parts"] if p.role == "stone"]}
    mats = {"metal": metal("gold_18k_yellow"), "diamond": gemstone("diamond")}
    export_all(r["metal"], stones, mats, tmp_path, "m")
    js = _glb_json(tmp_path / "m.glb")
    names = {m.get("name") for m in js["materials"]}
    assert {"gold_18k_yellow", "diamond"} <= names
    assert "KHR_materials_transmission" in js.get("extensionsUsed", [])
    ior = [m for m in js["materials"] if m["name"] == "diamond"][0]["extensions"]["KHR_materials_ior"]
    assert abs(ior["ior"] - 2.4175) < 1e-6


def test_export_hashes_are_stable(built, tmp_path):
    r, _ = built
    stones = {"diamond": [p.mesh for p in r["parts"] if p.role == "stone"]}
    mats = {"metal": metal("gold_18k_yellow"), "diamond": gemstone("diamond")}
    a = export_all(r["metal"], stones, mats, tmp_path / "a", "x")
    b = export_all(r["metal"], stones, mats, tmp_path / "b", "x")
    assert a.verification["sha256_geometry_bearing"] == b.verification["sha256_geometry_bearing"], (
        "glb/stl/obj export must be byte-reproducible")
