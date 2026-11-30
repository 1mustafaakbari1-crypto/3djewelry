import pytest
from jf.recon.analyse import (analyse, classify_category, estimate_metal_tone,
                              load_image, segment_foreground, analyse_silhouette,
                              detect_stones, ImageError)
from jf.recon.reconstruct import from_image, diameter_to_carat, carat_to_diameter, from_images


def test_ring_is_classified_from_geometry(ring_image):
    a = analyse(str(ring_image), known_length_mm=20.0)
    assert a["category"]["category"] == "ring"
    assert a["category"]["confidence"] == "high"
    assert a["silhouette"]["largest_hole_area_fraction"] > 0.4


def test_metal_tone_yellow(ring_image):
    a = analyse(str(ring_image), known_length_mm=20.0)
    assert a["metal_tone"]["tone"] == "yellow gold tone"


def test_metal_tone_rose(rose_image):
    a = analyse(str(rose_image), known_length_mm=20.0)
    assert "rose" in a["metal_tone"]["tone"]


def test_calibration_is_metric(ring_image):
    a = analyse(str(ring_image), known_length_mm=20.0)
    # bore is 320 px in the fixture and 20 mm is declared, so ~16 px/mm
    assert abs(a["calibration"]["px_per_mm"] - 16.0) < 0.5
    assert a["calibration"]["evidence"] == "MEASURED"


def test_stone_detection_finds_the_known_stone(ring_image):
    a = analyse(str(ring_image), known_length_mm=20.0)
    best = a["stones"]["candidates"][0]
    assert a["stones"]["count"] > 0
    # ground truth: centre (350, 155), radius 26 px
    assert abs(best["centre_px"][0] - 350) < 6
    assert abs(best["centre_px"][1] - 155) < 6
    assert abs(best["radius_px"] - 26) < 4
    assert best["confidence"] == "high"


def test_no_scale_means_unknown_measurements(rose_image):
    a = analyse(str(rose_image))
    assert a["measurements"]["outer_diameter_mm"]["value"] is None
    assert a["measurements"]["outer_diameter_mm"]["evidence"] == "UNKNOWN"


def test_unsupported_file_type_rejected(tmp_path):
    p = tmp_path / "x.xyz"
    p.write_text("nope")
    with pytest.raises(ImageError):
        load_image(p)


def test_reconstruction_tags_evidence(ring_image):
    r = from_image(str(ring_image), known_inner_diameter_mm=20.0)
    p = r.as_dict()["parameters"]
    assert p["inner_diameter_mm"]["evidence"] == "USER_SUPPLIED"
    assert p["band_thickness_mm"]["evidence"] == "INFERRED"
    assert r.design.head == "prong4"


def test_reconstruction_without_scale_warns(rose_image):
    r = from_image(str(rose_image))
    assert r.params["inner_diameter_mm"].evidence.value == "UNKNOWN"
    assert any("No scale reference" in w for w in r.warnings)


def test_multiview_fusion(ring_image, rose_image):
    r = from_images([str(ring_image), str(rose_image)], known_inner_diameter_mm=20.0)
    assert r.fusion["views"] == 2
    assert r.fusion["band_width_mm"]["n"] == 2
    assert any("does NOT" in w or "does not" in w for w in r.warnings)


def test_carat_curve_is_monotonic_and_anchored():
    assert abs(diameter_to_carat(6.5) - 1.0) < 0.12
    assert abs(carat_to_diameter(1.0) - 6.5) < 0.4
    assert diameter_to_carat(8.0) > diameter_to_carat(6.0)
