#!/usr/bin/env python3
"""Auto-generated reproducible JewelForge Parametric CAD build script."""
from jewelforge.models import JewelrySpec
from jewelforge.cad import build_jewelry_assembly

SPEC_JSON = r'''{
  "spec_id": "solitaire_18k_diamond",
  "category": "solitaire_ring",
  "title": "18K Yellow Gold 6-Prong Cathedral Solitaire (1.05 ct Diamond)",
  "primary_metal_id": "gold_18k_yellow",
  "secondary_metal_id": "platinum_950_ru",
  "finish_id": "mirror_polished",
  "primary_gem_id": "diamond",
  "accent_gem_id": "diamond",
  "gem_cut": "round_brilliant",
  "ring_size_us": 7.0,
  "inner_diameter_mm": 17.32,
  "shank_profile": "cathedral",
  "band_width_mm": 2.3,
  "band_thickness_mm": 1.8,
  "center_stone_diameter_mm": 6.5,
  "center_stone_aspect": 1.0,
  "prong_count": 6,
  "prong_diameter_mm": 0.85,
  "gallery_height_mm": 1.6,
  "side_stone_count": 0,
  "side_stone_diameter_mm": 1.8,
  "milgrain_enabled": false,
  "milgrain_bead_radius_mm": 0.2,
  "filigree_enabled": false,
  "filigree_wire_diameter_mm": 0.45,
  "engraving_text": "",
  "engraving_depth_mm": 0.28,
  "chain_link_count": 12,
  "chain_style": "cable",
  "chain_wire_diameter_mm": 1.2,
  "chain_link_length_mm": 6.2,
  "bracelet_inner_width_mm": 58.0,
  "bracelet_inner_height_mm": 48.0,
  "hoop_diameter_mm": 22.0,
  "pendant_width_mm": 14.0,
  "pendant_height_mm": 18.0,
  "provenance_map": {},
  "components": [],
  "reconstruction_notes": [],
  "known_limitations": []
}'''

if __name__ == '__main__':
    spec = JewelrySpec.model_validate_json(SPEC_JSON)
    assembly = build_jewelry_assembly(spec)
    print(f'Rebuilt {spec.title}: {len(assembly.components)} components, volume={assembly.combined_trimesh().volume:.3f} mm^3')
