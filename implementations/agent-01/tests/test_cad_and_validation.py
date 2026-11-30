"""Tests for parametric CAD generation, independent QC, real engraving geometry, and defect repair."""

from __future__ import annotations

import numpy as np
import trimesh

from jewelforge.cad import (
    Assembly,
    ComponentGeometry,
    create_default_spec,
    generate_jewelry_assembly,
    repair_assembly,
)
from jewelforge.schemas import JewelryArchetype
from jewelforge.validation import validate_assembly


def test_all_five_categories_generate_watertight_manifold_geometry():
    sample_archetypes = [
        JewelryArchetype.PLAIN_BAND,
        JewelryArchetype.SOLITAIRE_RING,
        JewelryArchetype.ENGRAVED_RING,
        JewelryArchetype.FILIGREE_RING,
        JewelryArchetype.SIGNET_RING,
        JewelryArchetype.GOLD_PENDANT,
        JewelryArchetype.LINK_CHAIN,
        JewelryArchetype.CLASP_BRACELET,
        JewelryArchetype.HOOP_EARRING,
        JewelryArchetype.COMPLEX_ASSEMBLY,
    ]
    for arch in sample_archetypes:
        spec = create_default_spec(arch)
        asm = generate_jewelry_assembly(spec)
        val = validate_assembly(asm)
        assert val.is_watertight, f"{arch.value} failed watertight check"
        assert val.is_manifold, f"{arch.value} failed 2-manifold check"
        assert val.open_boundary_edges == 0
        assert val.non_manifold_edges == 0
        assert val.total_volume_mm3 > 0


def test_real_3d_engraving_subtracts_physical_volume():
    spec_plain = create_default_spec(JewelryArchetype.ENGRAVED_RING)
    spec_plain.ring.engraving_text = None
    spec_plain.ring.has_milgrain = False
    asm_plain = generate_jewelry_assembly(spec_plain)

    spec_eng = create_default_spec(JewelryArchetype.ENGRAVED_RING)
    spec_eng.ring.engraving_text = "JEWELFORGE"
    spec_eng.ring.has_milgrain = False
    asm_eng = generate_jewelry_assembly(spec_eng)

    v_plain = validate_assembly(asm_plain).total_volume_mm3
    v_eng = validate_assembly(asm_eng).total_volume_mm3
    # Real Boolean geometric engraving physically removes metal volume (not a fake normal map!)
    assert v_eng < v_plain - 1.0


def test_defect_injection_detection_and_safe_automatic_repair():
    """Inject real geometric defects into a solitaire ring, verify QC catches them, repair, and revalidate."""
    spec = create_default_spec(JewelryArchetype.SOLITAIRE_RING)
    asm = generate_jewelry_assembly(spec)

    # Corrupt shank mesh: invert face winding + add duplicate face + add tiny floating noise tetrahedron + punch 1 open hole
    shank_comp = asm.components[0]
    corrupted = shank_comp.mesh.copy()
    orig_vol = abs(float(corrupted.volume))

    # 1. Punch 1-triangle hole (creates 3 open boundary edges)
    faces_with_hole = corrupted.faces[1:].copy()
    # 2. Invert winding on remaining faces
    faces_inverted = faces_with_hole[:, [0, 2, 1]]
    # 3. Append duplicate face
    faces_dup = np.vstack([faces_inverted, faces_inverted[0:1]])
    broken_mesh = trimesh.Trimesh(vertices=corrupted.vertices.copy(), faces=faces_dup, process=False)

    # 4. Concatenate tiny floating debris tetrahedron (volume ~0.001 mm^3)
    debris = trimesh.creation.icosphere(subdivisions=1, radius=0.05)
    debris.apply_translation([25.0, 25.0, 25.0])
    broken_mesh = trimesh.util.concatenate([broken_mesh, debris])

    broken_comps = [
        ComponentGeometry(
            component_id=shank_comp.component_id,
            name=shank_comp.name,
            component_type=shank_comp.component_type,
            material_id=shank_comp.material_id,
            finish=shank_comp.finish,
            parent_id=shank_comp.parent_id,
            mesh=broken_mesh,
            manifold=None,
        ),
        *asm.components[1:],
    ]
    broken_asm = Assembly(spec=spec, components=broken_comps)

    # Pre-repair validation MUST FAIL and report the defects honestly!
    val_before = validate_assembly(broken_asm)
    assert val_before.passed is False
    assert val_before.is_watertight is False
    assert val_before.open_boundary_edges > 0
    assert val_before.floating_fragments >= 1

    # Run safe automatic repair
    repaired_asm, repair_records = repair_assembly(broken_asm)
    assert len(repair_records) >= 2
    assert all(r.micro_details_preserved for r in repair_records)

    # Post-repair validation MUST PASS and preserve shank volume within 1%!
    val_after = validate_assembly(repaired_asm)
    assert val_after.passed is True
    assert val_after.is_watertight is True
    assert val_after.is_manifold is True
    assert val_after.open_boundary_edges == 0
    assert val_after.floating_fragments == 0
    repaired_vol = val_after.component_reports[0]["volume_mm3"]
    assert abs(repaired_vol - orig_vol) / orig_vol < 0.01
