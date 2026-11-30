"""Tests for parametric CAD builders, faceted gemstones, micro-detail, inspection & safe repair."""

import numpy as np
import trimesh

from jewelforge.cad import build_jewelry_assembly, generate_gemstone, manifold_to_trimesh
from jewelforge.models import GemstoneCut, JewelryCategory, JewelryDesignSpec
from jewelforge.validation import inspect_mesh, repair_mesh_safely, run_independent_critic


def test_all_faceted_gemstone_cuts_watertight():
    for cut in GemstoneCut:
        mf, dims = generate_gemstone(cut.value, diameter_mm=6.0, aspect_ratio=1.35)
        tm = manifold_to_trimesh(mf)
        assert tm.is_watertight, f"{cut.value} not watertight"
        assert tm.volume > 10.0, f"{cut.value} volume too small"
        assert dims["width_mm"] == 6.0


def test_all_19_jewelry_categories_build_watertight():
    for cat in JewelryCategory:
        spec = JewelryDesignSpec(
            category=cat,
            enable_milgrain=(cat == JewelryCategory.RING_ENGRAVED),
            enable_engraving=(cat == JewelryCategory.RING_ENGRAVED),
        )
        asm = build_jewelry_assembly(spec)
        assert len(asm.parts) >= 1
        for p in asm.parts:
            assert p.mesh.is_watertight, f"{cat.value}/{p.spec.component_id} not watertight"
            assert p.spec.volume_mm3 > 0, f"{cat.value}/{p.spec.component_id} zero volume"


def test_independent_critic_ring_bore_accuracy():
    spec = JewelryDesignSpec(
        category=JewelryCategory.RING_SOLITAIRE,
        ring_size_system="US",
        ring_size_value="7",
        enable_milgrain=True,
        enable_engraving=True,
    )
    asm = build_jewelry_assembly(spec)
    critic = run_independent_critic(asm)
    assert critic.verdict in ("PASS", "REPAIRED_PASS")
    assert critic.final_report["passed_geometry_gate"] is True
    # With 0.45 mm milgrain beads + 0.35 mm engraving, p5 local feature thickness reflects micro-beads (~0.30-0.55 mm)
    assert critic.final_report["p5_wall_thickness_mm"] > 0.25
    # Verify ray-measured inner bore matches ISO 8653 US 7 (17.32 mm) within 0.05 mm
    err = critic.dimension_check_mm.get("inner_diameter_error_mm")
    assert err is not None and err < 0.05

    # Without micro-milgrain, solitaire shank/head p5 wall thickness exceeds 0.55 mm
    plain_sol = build_jewelry_assembly(JewelryDesignSpec(category=JewelryCategory.RING_SOLITAIRE))
    critic_plain = run_independent_critic(plain_sol)
    assert critic_plain.final_report["p5_wall_thickness_mm"] > 0.55


def test_defect_injection_detection_and_safe_repair():
    # Create clean box mesh, inject inverted winding + open hole (drop 1 triangle)
    box = trimesh.creation.box(extents=[4.0, 4.0, 4.0])
    broken = box.copy()
    broken.invert()
    broken.update_faces(np.arange(len(broken.faces) - 1))  # remove 1 face -> open boundary!

    rep_bad = inspect_mesh(broken, check_thickness=False)
    assert rep_bad.is_watertight is False
    assert rep_bad.open_boundary_edges >= 3
    assert rep_bad.passed_geometry_gate is False

    repaired, before, after, repairs = repair_mesh_safely(broken)
    assert before.is_watertight is False
    assert after.is_watertight is True
    assert after.signed_volume_mm3 > 60.0  # 4x4x4 = 64 mm3
    assert after.passed_geometry_gate is True
    assert len(repairs) >= 1
