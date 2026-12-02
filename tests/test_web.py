"""The web service must serve the REAL engine, so these tests call it directly.

Every endpoint function is exercised the way the browser calls it. A test that passed
against a canned response would be worthless here, so each one asserts a property that can
only hold if real geometry was built: a triangle count, a measured bore, a mass in grams.

The FastAPI TestClient needs ``httpx2``, which is not installed in this environment, so the
route functions are called directly and their Response objects inspected. The ASGI layer
itself is exercised by the live server (see docs/viewer.md for the curl transcript).
"""

from __future__ import annotations

import json

import pytest

import jf.web.app as A


def _post_design(spec: dict) -> dict:
    resp = A.design(spec)
    return json.loads(resp.body)


def _glb_bytes(payload: dict) -> bytes:
    key = payload["glb_url"].split("key=")[1]
    return A.glb(key).body


def test_health_reports_real_capabilities():
    h = A.health()
    assert h["status"] == "ok"
    assert set(["ring", "earring", "chain", "bracelet", "brooch"]).issubset(h["capabilities"])
    assert "castable_resin" in h["profiles"]
    assert h["engine"].startswith("manifold3d")


def test_schema_lists_only_implemented_heads_and_profiles():
    s = A.schema()
    heads = s["design"]["ring"]["fields"]["head"]["values"]
    assert "none" in heads and "prong4" in heads
    assert len(s["profiles"]) == 5


@pytest.mark.parametrize("category,spec,min_triangles", [
    ("ring", {}, 2000),
    ("earring", {"style": "hoop"}, 2000),
    ("chain", {"links": 6}, 4000),
    ("bracelet", {"style": "bangle"}, 1000),
    ("brooch", {}, 1000),
])
def test_every_category_returns_real_geometry(category, spec, min_triangles):
    p = _post_design({"category": category, "spec": spec})
    assert p["status"] == "ok"
    tris = sum(v["triangles"] for v in p["mesh_stats"].values())
    assert tris >= min_triangles, f"{category} returned only {tris} triangles"
    assert p["measure"]["volume_mm3"] > 1.0
    assert p["validation"]["status"] in ("pass", "info", "warn")


def test_ring_payload_has_measured_bore_and_mass():
    p = _post_design({"category": "ring", "spec": {"size_system": "us", "size": "7"}})
    assert abs(p["measure"]["inner_diameter_mm"] - 17.30) < 0.05
    assert p["mass"]["metal_mass_g"] > 5.0
    assert p["mass"]["stone_carat_total"] is not None


def test_all_five_manufacturing_profiles_are_returned():
    p = _post_design({"category": "ring", "spec": {"head": "prong4"}})
    assert set(p["manufacturing"]) == set(A.PROFILES)
    for pid, rec in p["manufacturing"].items():
        assert rec["status"] in ("pass", "warn", "fail", "info")
        assert rec["checks"], f"{pid} returned no checks"


def test_glb_endpoint_serves_a_parseable_glb():
    p = _post_design({"category": "ring", "spec": {"head": "bezel"}})
    data = _glb_bytes(p)
    assert data[:4] == b"glTF", "not a GLB container"
    assert len(data) > 20000
    assert b"gold_18k_yellow" in data          # the real material name is embedded
    assert b"KHR_materials_transmission" in data


def test_glb_endpoint_404s_for_an_unknown_key():
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as exc:
        A.glb("nope")
    assert exc.value.status_code == 404


def test_unknown_category_is_a_404_not_a_canned_mesh():
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as exc:
        A.design({"category": "tiara", "spec": {}})
    assert exc.value.status_code == 404
    assert "unknown category" in str(exc.value.detail)


def test_impossible_design_is_reported_as_an_error():
    from fastapi import HTTPException
    with pytest.raises(HTTPException):
        A.design({"category": "ring", "spec": {"head": "prong4", "band_width_mm": 0.1}})


def test_resize_endpoint_measures_and_refuses_uniform_scale():
    out = json.loads(A.resize({
        "design": {"size_system": "us", "size": "7"},
        "target": {"system": "us", "value": "9"},
    }).body)
    assert out["uniform_scale_used"] is False
    chk = out["checks"]
    assert abs(chk["inner_diameter_error_mm"]) < 0.05
    assert chk["geometry_watertight_after"] is True
    # the stone must NOT change size when the ring is resized
    assert abs(out["stone_diameter_after_mm"] - out["stone_diameter_before_mm"]) < 1e-9
    assert out["glb_url"].startswith("/api/glb")


def test_sizes_endpoint_resolves_every_system():
    s = A.sizes()
    assert s["systems"] == ["us", "uk", "iso", "diameter", "circumference"]
    us7 = s["reference"]["us-7"]
    assert abs(us7["inner_diameter_mm"] - 17.30) < 0.05
    assert abs(s["reference"]["diameter-17.3"]["inner_diameter_mm"] - 17.3) < 0.01


def test_materials_endpoint_exposes_source_provenance():
    m = A.materials()
    assert len(m["metals"]) >= 10
    assert len(m["gemstones"]) >= 10
    gold = [x for x in m["metals"] if x["id"] == "gold_18k_yellow"][0]
    assert gold["density_g_cm3"] > 10
    assert gold.get("confidence") or gold.get("composition_known") is not None
    gem = [x for x in m["gemstones"] if x["id"] == "diamond"][0]
    assert gem["refractive_index"] > 2.3


def test_index_html_references_only_vendored_assets():
    html = A.index().body.decode()
    assert "/vendor/three.module.min.js" in html
    assert "/vendor/OrbitControls.js" in html
    assert "/vendor/GLTFLoader.js" in html
    # no CDN: the preview environment must not depend on the public internet
    assert "unpkg.com" not in html and "cdn.jsdelivr.net" not in html
    # the page never builds a GLB url itself: the server sends `glb_url` and the viewer
    # fetches whatever it was given, so only these endpoints appear literally
    for endpoint in ("/api/design", "/api/resize", "/api/export", "/api/health"):
        assert endpoint in html
    assert "glb_url" in html


def test_every_element_the_viewer_binds_exists_in_the_html():
    # A settings control that silently does nothing is a placeholder button. The JS binds
    # ~58 element ids; each must exist in the document.
    import re
    html = A.index().body.decode()
    ids = set(re.findall(r'id="([^"]+)"', html))
    js = html[html.index('<script type="module">'):]
    refs = set(re.findall(r"\$\('([^']+)'\)", js))
    assert refs, "viewer JS binds no elements"
    missing = sorted(refs - ids)
    assert not missing, f"viewer binds elements that do not exist: {missing}"


def test_every_advertised_band_profile_actually_builds():
    """The schema must not advertise a profile the builder rejects.

    This is the regression that made a live request fail: /api/schema listed ``domed``
    (which jf.cad.profiles has never provided) and omitted ``rounded``, ``cathedral`` and
    ``tapered`` (which it does). A client following the schema got
    ``KeyError: unknown profile 'domed'``. Both lists now derive from the same registry,
    and this test builds EVERY advertised profile so the drift cannot come back silently.
    """
    advertised = A.DESIGN_SCHEMA["ring"]["fields"]["profile"]["values"]
    assert advertised, "the schema advertises no band profiles"
    for pid in advertised:
        payload = _post_design({"size_system": "us", "size": "7", "metal": "gold_18k_yellow",
                                "profile": pid, "head": "none", "band_width_mm": 3.0,
                                "band_thickness_mm": 1.9})
        assert payload.get("status") == "ok", f"profile {pid!r} advertised but failed: " \
                                              f"{payload.get('detail')}"
        assert payload["measure"]["volume_mm3"] > 0
