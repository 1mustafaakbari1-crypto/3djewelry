"""Build 50 separate Afghan-jewelry concept models from candidate references.

Models are intentionally concept-level: they use parametric jewelry archetypes
plus source-page/category cues, not photogrammetric or manufacturing reconstruction.
Hidden geometry, exact scale, alloy and construction remain unknown unless a
reference page states them.
"""
from __future__ import annotations
import json
import shutil
from pathlib import Path
from typing import Any

import trimesh
from trimesh.visual.material import PBRMaterial
from trimesh.visual import TextureVisuals

from jewelforge.cad.assemblies import build_jewelry_assembly
from jewelforge.materials import is_gemstone
from jewelforge.cad.gemstones import create_gemstone_mesh
from jewelforge.cad.primitives import orient_gemstone_y_up

ROOT = Path(__file__).resolve().parent
SHOWCASE = ROOT / "data" / "showcase"
OUT = SHOWCASE / "afghan_current_50"

# Candidate item pages from ISHKAR catalogue/search leads. The crown/headpiece uses
# a separately checked Etsy gallery; most other candidate URLs and exact matches
# remain unverified.
RAW = [
("bawar_beaded_necklace","Bawar Beaded Necklace","bawar-beaded-necklace","necklace","lapis_lazuli","silver_925_polished","bead"),
("atash_beaded_necklace","Atash Beaded Necklace","atash-beaded-necklace","necklace","agate","gold_18k_yellow_polished","bead"),
("tilism_beaded_necklace","Tilism Necklace","tilism-beaded-necklace","necklace","lapis_lazuli","gold_18k_yellow_polished","pendant"),
("kochni_beaded_necklace","Kochni Necklace","kochni-beaded-necklace","necklace","lapis_lazuli","silver_925_polished","bead"),
("wassel_handmade_chain","Wassel Handmade Chain Necklace","wassel-handmade-chain-necklace","necklace","lapis_lazuli","gold_18k_yellow_polished","chain"),
("carnelia_earrings","Carnelia Earrings","carnelia-earrings","earrings","carnelian","gold_18k_yellow_polished","drop"),
("chasma_crescent_hoops","Chasma Crescent Hoop Earrings","chasma-crescent-hoop-earrings","earrings","lapis_lazuli","gold_18k_yellow_polished","hoop"),
("friya_drop_earrings","Friya Drop Earrings","friya-drop-earrings","earrings","lapis_lazuli","gold_18k_yellow_polished","drop"),
("friya_ring","Friya Ring","friya-ring","ring","lapis_lazuli","gold_18k_yellow_polished","signet"),
("lalai_ring","Lalai Ring","lalai-ring","ring","lapis_lazuli","silver_925_polished","cluster"),
("carnelia_ring","Carnelia Ring","carnelia-ring","ring","carnelian","gold_18k_yellow_polished","solitaire"),
("naan_scalloped_earrings","Scalloped Naan Earrings","naan-post-earrings","earrings","lapis_lazuli","silver_925_polished","scallop"),
("naan_shell_earrings","Shell Naan Earrings","naan-drop-earrings-2","earrings","lapis_lazuli","silver_925_polished","shell"),
("naan_long_earrings","Long Naan Earrings","naan-drop-earrings-1","earrings","lapis_lazuli","silver_925_polished","long_drop"),
("naan_swirl_earrings","Swirl Naan Earrings","swirl-naan-post-earrings","earrings","lapis_lazuli","gold_18k_yellow_polished","swirl"),
("naan_long_pendant","Long Naan Pendant","naan-pendant-necklace","necklace","lapis_lazuli","silver_925_polished","long_drop"),
("naan_scalloped_pendant","Scalloped Naan Pendant","naan-scalloped-pendant-necklace","necklace","lapis_lazuli","silver_925_polished","scallop"),
("mahtab_lapis_pendant","Mahtāb Lapis Pendant","the-cosmos-collection-mahtab-lapis-pendant","necklace","lapis_lazuli","gold_18k_yellow_polished","disc"),
("charkh_hoops","Charkh Hoop Earrings","the-cosmos-collection-earrings-charkh-hoops","earrings","lapis_lazuli","silver_925_polished","hoop"),
("malian_twist_earrings","Malian Twist Earrings","large-malian-earrings","earrings","silver_925_polished","gold_18k_yellow_polished","twist"),
("lapis_hoops","Hoops with Lapis","hoops-with-lapis","earrings","lapis_lazuli","gold_18k_yellow_polished","hoop"),
("stack_ring","ISHKAR Stack Ring","ishkar-stack-ring","ring","lapis_lazuli","gold_18k_yellow_polished","stack"),
("mini_hoops","Mini Hoops","mini-hoops","earrings","silver_925_polished","gold_18k_yellow_polished","hoop"),
("four_rivers_ring","Four Rivers Ring","four-rivers-ring","ring","lapis_lazuli","gold_18k_yellow_polished","inlay"),
("gold_band_lapis","Gold Plated Band Lapis","gold-plated-band-lapis","ring","lapis_lazuli","gold_18k_yellow_polished","band"),
("ishkar_pendant","ISHKAR Pendant","ishkar-pendant","necklace","chrysocolla","gold_18k_yellow_polished","disc"),
("hewn_turquoise_pendant","Hewn Turquoise Pendant","hewn-bamiyan-turquoise-pendant","necklace","chrysocolla","gold_18k_yellow_polished","cabochon"),
("hewn_lapis_pendant","Hewn Lapis Pendant","hewn-lapis-pendant","necklace","lapis_lazuli","gold_18k_yellow_polished","cabochon"),
("asman_studs","Small Asman Studs","small-hoop-studs-with-lapis-lazuli","earrings","lapis_lazuli","gold_18k_yellow_polished","stud"),
("chasma_pendant","Chasma Drop Pendant","lapis-lazuli-chasma-pendant","necklace","lapis_lazuli","gold_18k_yellow_polished","pear"),
("lapis_tops","ISHKAR Lapis Tops","ishkar-lapis-tops","earrings","lapis_lazuli","gold_18k_yellow_polished","stud"),
("silver_band_lapis","Silver Band Lapis","silver-band-lapis","ring","lapis_lazuli","silver_925_polished","band"),
("bamiyan_tops","Bamiyan Turquoise Tops","bamiyan-turquoise-tops","earrings","chrysocolla","gold_18k_yellow_polished","stud"),
("rabia_necklace","Rabia Necklace","rabia-necklace","necklace","lapis_lazuli","gold_18k_yellow_polished","asymmetric"),
("four_forests_ring","Four Forests Ring","four-forests-ring","ring","chrysocolla","gold_18k_yellow_polished","inlay"),
("gold_plated_bangle","Gold Plated Bangle","gold-plated-bangle","bracelet","lapis_lazuli","gold_18k_yellow_polished","bangle"),
("link_earring_lapis","Link Earring with Lapis","lapis-lazuli-link-earring","earrings","lapis_lazuli","gold_18k_yellow_polished","link"),
("nazo_earrings","Nazo Earrings","nazo-earrings","earrings","lapis_lazuli","silver_925_polished","drop"),
("zamen_studs","Small Zamen Studs","small-hoop-studs-with-bamiyan-turquoise","earrings","chrysocolla","gold_18k_yellow_polished","stud"),
("lapis_cradle_studs","Lapis Cradle Studs","lapis-cradle-studs","earrings","lapis_lazuli","gold_18k_yellow_polished","stud"),
("handmade_chain","Handmade Chain","handmade-chain","necklace","silver_925_polished","silver_925_polished","chain"),
("bamiyan_cradle_studs","Bamiyan Cradle Studs","bamiyan-turquoise-cradle-studs","earrings","chrysocolla","silver_925_polished","stud"),
("lapis_singles_cufflinks","Polished Lapis Singles Cufflinks","polished-lapis-cufflinks-singles","cufflinks","lapis_lazuli","silver_925_polished","cufflink"),
("silver_bangle","Silver Bangle","sterling-silver-bangle","bracelet","lapis_lazuli","silver_925_polished","bangle"),
("lapis_love_drops","Lapis Love Drop Earrings","lapis-love-drop-earrings","earrings","lapis_lazuli","gold_18k_yellow_polished","heart"),
("malalai_earrings","Malalai Earrings","malalai-earrings","earrings","lapis_lazuli","gold_18k_yellow_polished","drop"),
("lapis_double_cufflinks","Lapis Doubles Cufflinks","lapis-cufflinks-doubles","cufflinks","lapis_lazuli","silver_925_polished","cufflink"),
("foladi_studs","Foladi Stud Earrings - Lapis","lapis-lazuli-foladi-earrings","earrings","lapis_lazuli","gold_18k_yellow_polished","stud"),
("snow_leopard_silver","Snow Leopard Talisman Silver","sterling-silver-snow-leopard-talisman","necklace","emerald","silver_925_polished","relief_medallion"),
("taj_bridal_headpiece","Afghan Bridal Taj Headpiece — Reference Concept","afghan-taj-headpiece","crown","chrysocolla","gold_18k_yellow_polished","openwork_taj"),
]

CATALOG = [
    {"id": f"afghan50_{i+1:02d}_{row[0]}", "title": row[1], "handle": row[2],
     "category": row[3], "gemstone": row[4], "metal": row[5], "style": row[6],
     "source_url": f"https://www.ishkar.com/products/{row[2]}",
     "source_note": "Candidate product URL only; page/product match and Afghan provenance have not been verified for this entry. Model is a generic archetype, not a reconstruction."}
    for i, row in enumerate(RAW)
]
# Snow Leopard reference is an official 1500px image. The crown/headpiece entry uses
# the 1080px primary image from an Afghan wedding-headpiece Etsy listing; the seller
# listing is a candidate reference, not independently verified provenance.
for item in CATALOG:
    if item["handle"] == "sterling-silver-snow-leopard-talisman":
        item["reference_image_url"] = "https://www.ishkar.com/cdn/shop/files/ISHKAR_Jewellery_Snow_Leopard_Pendant_Silver_Front.png?v=1758898302&width=1500"
    elif item["handle"] == "afghan-taj-headpiece":
        item["source_url"] = "https://www.etsy.com/listing/1169294880/traditional-afghani-headpiece-jewelry"
        item["reference_image_url"] = "https://i.etsystatic.com/34305686/r/il/117b25/3732789441/il_1080xN.3732789441_q4wv.jpg"
        item["source_note"] = (
            "1080px image and listing titled Traditional Afghan Headpiece: Wedding Jewelry. "
            "The page notes a production partner in Islamabad; the actual maker/provenance and "
            "whether it depicts the precise crown silhouette are unverified. Model is a conceptual "
            "interpretation of the supplied crown search reference, not a reconstruction."
        )


def _material(color: list[int], metal: bool, name: str) -> PBRMaterial:
    return PBRMaterial(name=name, baseColorFactor=color, metallicFactor=0.97 if metal else 0.0,
                       roughnessFactor=0.17 if metal else 0.13)


def _simplify(mesh: trimesh.Trimesh, target: int = 850) -> trimesh.Trimesh:
    if len(mesh.faces) > target:
        try:
            mesh = mesh.simplify_quadric_decimation(face_count=target)
        except Exception:
            pass
    return mesh


def _rod(a: tuple[float, float, float], b: tuple[float, float, float], radius: float, sections: int = 8) -> trimesh.Trimesh:
    """Cylinder strut between two millimetre-space points."""
    import numpy as np
    av, bv = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    direction = bv - av
    length = float(np.linalg.norm(direction))
    if length < 1e-5:
        return trimesh.creation.icosphere(subdivisions=1, radius=radius, transform=trimesh.transformations.translation_matrix(av))
    mesh = trimesh.creation.cylinder(radius=radius, height=length, sections=sections)
    transform = trimesh.geometry.align_vectors([0, 0, 1], direction)
    transform[:3, 3] = (av + bv) * 0.5
    mesh.apply_transform(transform)
    return mesh


def _taj_headpiece() -> tuple[trimesh.Trimesh, trimesh.Trimesh]:
    """Openwork tapered bridal crown with a front fringe; explicitly concept geometry."""
    import math
    import numpy as np
    gold_parts: list[trimesh.Trimesh] = []
    stones: list[trimesh.Trimesh] = []
    rx, rz, segments = 79.0, 62.0, 96

    def pt(theta: float, y: float, scale: float = 1.0) -> tuple[float, float, float]:
        return (rx * scale * math.cos(theta), y, rz * scale * math.sin(theta))

    # Double elliptical lower and upper hoops establish the wearable open ring.
    for y in (1.5, 7.5):
        for i in range(segments):
            t0, t1 = 2 * math.pi * i / segments, 2 * math.pi * (i + 1) / segments
            gold_parts.append(_rod(pt(t0, y, 1.0), pt(t1, y, 1.0), 2.0, 8))
    # Wide, sculpted lower band gives the crown a substantial luxury foundation.
    band_vertices, band_faces = [], []
    for i in range(segments):
        theta = 2 * math.pi * i / segments
        outer_lo, outer_hi = pt(theta, 2.0, 1.0), pt(theta, 12.0, 1.0)
        inner_lo, inner_hi = pt(theta, 2.0, 0.965), pt(theta, 12.0, 0.965)
        band_vertices.extend([outer_lo, outer_hi, inner_hi, inner_lo])
    for i in range(segments):
        j = (i + 1) % segments
        a, b = i * 4, j * 4
        band_faces.extend([[a, a+1, b+1], [a, b+1, b],
                           [a+1, a+2, b+2], [a+1, b+2, b+1],
                           [a+2, a+3, b+3], [a+2, b+3, b+2],
                           [a+3, a, b], [a+3, b, b+3]])
    band = trimesh.Trimesh(vertices=np.asarray(band_vertices), faces=np.asarray(band_faces), process=True)
    gold_parts.append(band)
    # An inset lapis-and-turquoise cabochon row across the front of the band.
    for k, degrees in enumerate(range(38, 143, 13)):
        theta = math.radians(degrees)
        x, _, z = pt(theta, 7.0, 1.035)
        cabochon = trimesh.creation.icosphere(subdivisions=2, radius=3.6 if k == 4 else 2.8)
        cabochon.apply_scale([1.0, 1.05, 0.52])
        cabochon.apply_translation([x, 7.0, z])
        cabochon.visual = TextureVisuals(material=_material(
            [20, 115, 185, 255] if k % 2 else [22, 150, 136, 255], False, f"band_stone_{k}"))
        stones.append(cabochon)
    # Raised top rail: twelve scalloped peaks echo the pointed lattice in the supplied search.
    def crown_y(theta: float) -> float:
        return 11.0 + 38.0 + 23.0 * (0.5 + 0.5 * math.cos(12 * theta))
    for i in range(segments):
        t0, t1 = 2 * math.pi * i / segments, 2 * math.pi * (i + 1) / segments
        gold_parts.append(_rod(pt(t0, crown_y(t0)), pt(t1, crown_y(t1)), 1.7, 8))
    # Repeating peak ribs and diamond openwork around the crown wall.
    for j in range(12):
        center = 2 * math.pi * j / 12
        left, right = center - math.pi / 12, center + math.pi / 12
        peak = pt(center, crown_y(center))
        left_base, right_base = pt(left, 8.0), pt(right, 8.0)
        mid_base = pt(center, 8.0)
        mid_low = pt(center, 20.0)
        valley_top = pt(center + math.pi / 12, crown_y(center + math.pi / 12))
        gold_parts.extend([
            _rod(left_base, peak, 1.6), _rod(right_base, peak, 1.6),
            _rod(left_base, valley_top, 1.15), _rod(right_base, valley_top, 1.15),
            _rod(mid_base, pt(center, crown_y(center) - 8.0), 1.0),
            _rod(pt(left, 25.0), pt(center, 39.0), 1.0),
            _rod(pt(right, 25.0), pt(center, 39.0), 1.0),
            _rod(pt(left, 39.0), pt(center, 25.0), 1.0),
            _rod(pt(right, 39.0), pt(center, 25.0), 1.0),
            _rod(mid_low, pt(center, 39.0), 0.9),
        ])
        # Small gem-like color notes on alternating peak tips, matching traditional
        # multicolor glass/stone accents without asserting the source's exact materials.
        stone_color = [(170, 35, 40, 255), (20, 120, 115, 255), (230, 190, 70, 255)][j % 3]
        gem = trimesh.creation.icosphere(subdivisions=2, radius=3.2 if j % 3 == 0 else 2.45)
        gem.apply_translation(peak)
        gem.visual = TextureVisuals(material=_material(stone_color, False, f"accent_{j}"))
        stones.append(gem)
        # Repoussé-like open flower medallion on the front-facing center panels.
        if math.sin(center) > 0.72:
            flower_y, flower_z = 23.0, rz * math.sin(center) + 1.8
            flower_x = rx * math.cos(center)
            for k in range(6):
                a = 2 * math.pi * k / 6
                b = 2 * math.pi * (k + 1) / 6
                p0 = (flower_x + 5.5 * math.cos(a), flower_y + 5.5 * math.sin(a), flower_z)
                p1 = (flower_x + 5.5 * math.cos(b), flower_y + 5.5 * math.sin(b), flower_z)
                gold_parts.append(_rod(p0, p1, 0.8, 6))
            bead = trimesh.creation.icosphere(subdivisions=1, radius=1.7)
            bead.apply_translation((flower_x, flower_y, flower_z + 1.5))
            bead.visual = TextureVisuals(material=_material([28, 132, 123, 255], False, "turquoise_center"))
            stones.append(bead)

    # Front fringe: alternating chain-drop lengths under the lower rim.
    front_angles = [math.radians(v) for v in range(35, 146, 11)]
    for i, theta in enumerate(front_angles):
        x, _, z = pt(theta, 6.0, 1.01)
        length = 23.0 + (i % 3) * 6.0
        points = [(x, 6.0 - length * k / 5.0, z) for k in range(6)]
        for a, b in zip(points[:-1], points[1:]):
            gold_parts.append(_rod(a, b, 0.62, 8))
        drop = trimesh.creation.icosphere(subdivisions=2, radius=2.7)
        drop.apply_translation(points[-1])
        drop.visual = TextureVisuals(material=_material([30, 145, 139, 255] if i % 2 else [185, 48, 54, 255], False, f"fringe_{i}"))
        stones.append(drop)

    # Three sculpted bridal medallions make the front silhouette feel like a
    # jeweled Afghan couture headpiece rather than a bare wire tiara.
    for mi, x in enumerate((-43.0, 0.0, 43.0)):
        z = rz * math.sqrt(max(0.04, 1.0 - (x / rx) ** 2)) + 6.5
        cy = 31.0
        rim = [(x + 10.0 * math.cos(a), cy + 12.0 * math.sin(a), z)
               for a in np.linspace(0, 2 * math.pi, 33)]
        for a, b in zip(rim[:-1], rim[1:]):
            gold_parts.append(_rod(a, b, 1.45, 8))
        for k in range(8):
            angle = 2 * math.pi * k / 8
            inner = (x + 2.0 * math.cos(angle), cy + 2.0 * math.sin(angle), z + 1.1)
            outer = (x + 7.0 * math.cos(angle), cy + 8.0 * math.sin(angle), z + 1.1)
            gold_parts.append(_rod(inner, outer, 1.05, 8))
            petal = trimesh.creation.icosphere(subdivisions=1, radius=1.65)
            petal.apply_scale([1.0, 1.3, 0.42])
            petal.apply_translation(outer)
            petal.visual = TextureVisuals(material=_material([231, 187, 87, 255], True, f"petal_{mi}_{k}"))
            gold_parts.append(petal)
        cabochon = trimesh.creation.icosphere(subdivisions=2, radius=6.0)
        cabochon.apply_scale([1.0, 0.78, 0.58])
        cabochon.apply_translation((x, cy, z + 2.4))
        cabochon.visual = TextureVisuals(material=_material(
            [25, 139, 137, 255] if mi == 1 else [177, 42, 52, 255], False, f"bridal_cabochon_{mi}"))
        stones.append(cabochon)
        for side in (-1.0, 1.0):
            dx = x + side * 5.2
            gold_parts.append(_rod((dx, cy - 10.0, z), (dx, cy - 16.5, z), 0.72, 8))
            tear = trimesh.creation.icosphere(subdivisions=2, radius=2.15)
            tear.apply_scale([0.82, 1.35, 0.62])
            tear.apply_translation((dx, cy - 18.5, z + 0.4))
            tear.visual = TextureVisuals(material=_material(
                [24, 132, 133, 255] if side > 0 else [181, 49, 55, 255], False, f"medallion_drop_{mi}_{side}"))
            stones.append(tear)

    metal = trimesh.util.concatenate(gold_parts)
    gem_mesh = trimesh.util.concatenate(stones)
    trimesh.repair.fix_normals(metal)
    trimesh.repair.fix_normals(gem_mesh)
    metal.visual = TextureVisuals(material=_material([221, 170, 65, 255], True, "gold_taj_openwork"))
    return metal, gem_mesh


def _premium_finish(entry: dict[str, Any], metal: trimesh.Trimesh,
                    gem: trimesh.Trimesh | None) -> tuple[trimesh.Trimesh, trimesh.Trimesh | None]:
    """Add restrained, high-end chain/halo details to the premium design family."""
    import numpy as np
    cat, style = entry["category"], entry["style"]
    alloy_color = [220, 176, 91, 255] if "gold" in entry["metal"] else [207, 211, 219, 255]
    gold_material = TextureVisuals(material=_material(alloy_color, True, "polished_luxury_alloy"))
    gem_color = {"lapis_lazuli": [24, 51, 164, 255], "chrysocolla": [31, 155, 145, 255],
                 "emerald": [18, 135, 70, 255], "carnelian": [195, 75, 43, 255],
                 "agate": [149, 61, 87, 255]}.get(entry["gemstone"], [24, 51, 164, 255])
    added_metal: list[trimesh.Trimesh] = []
    added_gems: list[trimesh.Trimesh] = []
    front_rotation = trimesh.transformations.rotation_matrix(np.pi / 2.0, [1, 0, 0])

    if cat == "necklace":
        # A fine, continuous chain gives pendant designs a complete presentation.
        lo, hi = metal.bounds
        chain = trimesh.creation.torus(major_radius=25.0, minor_radius=0.72,
                                       major_sections=24, minor_sections=6)
        chain.apply_scale([1.0, 0.70, 1.0])
        chain.apply_translation([0.0, float(hi[1]) + 11.0, float(lo[2]) - 1.3])
        chain.visual = gold_material
        added_metal.append(chain)

        # Diamond-cut halo with eight small faceted accent stones around the focal gem.
        if gem is not None and max(gem.extents) < 28:
            center = gem.bounding_box.centroid
            radius = max(float(gem.extents[0]), float(gem.extents[1])) * 0.53 + 1.35
            halo = trimesh.creation.torus(major_radius=radius, minor_radius=0.42,
                                          major_sections=32, minor_sections=6)
            halo.apply_translation([center[0], center[1], float(gem.bounds[1][2]) + 0.28])
            halo.visual = gold_material
            added_metal.append(halo)
            for i in range(6):
                a = 2.0 * np.pi * i / 6
                accent = orient_gemstone_y_up(create_gemstone_mesh("round_brilliant", 1.65))
                accent.apply_transform(front_rotation)
                accent.apply_translation([center[0] + radius * np.cos(a),
                                          center[1] + radius * np.sin(a),
                                          float(gem.bounds[1][2]) + 0.35])
                accent.visual = TextureVisuals(material=_material(gem_color, False, f"{entry['gemstone']}_halo"))
                added_gems.append(accent)

    elif cat == "earrings" and style not in {"stud", "scallop", "shell", "link", "heart"}:
        # Pavé-like front accents turn plain hoops into finished, stone-set pieces.
        d = 14.0 + (int(entry["id"].split("_")[1]) % 4) * 3.0
        center_sep, ring_r = d * 0.72, d / 2.0 - 1.1
        z_front = float(metal.bounds[1][2]) + 0.18
        accent_angles = ((np.pi * 0.82, np.pi * 1.5, np.pi * 2.18)
                         if style in {"drop", "long_drop", "pear"}
                         else (np.pi * 0.82, np.pi * 2.18))
        for cx in (-center_sep, center_sep):
            for a in accent_angles:
                x, y = cx + ring_r * np.cos(a), ring_r * np.sin(a)
                accent_d = 3.5 if style in {"drop", "long_drop", "pear"} and abs(a - 1.5*np.pi) < 0.2 else 2.6
                accent = orient_gemstone_y_up(create_gemstone_mesh("round_brilliant", accent_d))
                accent.apply_transform(front_rotation)
                accent.apply_translation([x, y, z_front])
                accent.visual = TextureVisuals(material=_material(gem_color, False, f"{entry['gemstone']}_accent"))
                added_gems.append(accent)
                bezel = trimesh.creation.torus(major_radius=accent_d * 0.43, minor_radius=0.28,
                                               major_sections=24, minor_sections=8)
                bezel.apply_translation([x, y, z_front - 0.05])
                bezel.visual = gold_material
                added_metal.append(bezel)

    if added_metal:
        metal = trimesh.util.concatenate([metal, *added_metal])
        metal.visual = TextureVisuals(material=_material(alloy_color, True, "polished_luxury_alloy"))
    if added_gems:
        gem_meshes = ([gem] if gem is not None else []) + added_gems
        gem = trimesh.util.concatenate(gem_meshes)
    return metal, gem


def _build(entry: dict[str, Any]) -> tuple[trimesh.Trimesh, trimesh.Trimesh | None]:
    """Make one deliberately approximate, low-poly CAD concept per product listing."""
    idx = int(entry["id"].split("_")[1])
    cat, style = entry["category"], entry["style"]
    metal = entry["metal"]
    gem = entry["gemstone"]
    p: dict[str, Any] = {"metal_material": metal, "gemstone_material": gem}
    if cat == "crown":
        return _taj_headpiece()
    if cat == "ring":
        # Give each silhouette a real, purpose-built premium architecture instead
        # of cycling every ring through an unrelated generic builder.
        ring_types = {
            "signet": "signet_ring", "cluster": "complex_halo_ring",
            "solitaire": "complex_halo_ring", "stack": "pave_ring",
            "inlay": "mixed_metal_ring", "band": "eternity_band",
        }
        typ = ring_types.get(style, "marquise_filigree_ring")
        p.update({"size_system":"us", "size_value":7.0, "stone_diameter_mm":5.0 + (idx % 4)*0.6,
                  "gemstone_cut":["round_brilliant","oval","emerald","pear"][idx%4],
                  "band_width_mm":2.2 + (idx%3)*0.45, "band_thickness_mm":1.7,
                  "setting_style":"bezel" if style in {"signet","inlay","mosaic"} else "prong",
                  "profile":"cathedral", "halo_count":12+(idx%5),
                  "halo_stone_diameter_mm":1.35+(idx%3)*0.15,
                  "prong_count":6 if idx%2 else 4})
        asm = build_jewelry_assembly(typ, p)
    elif cat == "bracelet":
        p.update({"wrist_major_mm":62.0, "wrist_minor_mm":52.0, "band_width_mm":4.2 + (idx%3)*0.8,
                  "band_thickness_mm":2.0, "accent_count":3+(idx%5), "accent_gemstone":gem})
        asm = build_jewelry_assembly("bracelet_assembly", p)
    elif cat == "earrings":
        style_name = "stud" if style in {"stud","scallop","shell","link","heart"} else ("huggie" if style=="hoop" else "hoop")
        p.update({"earring_style":style_name, "outer_diameter_mm":14.0+(idx%4)*3.0,
                  "tube_width_mm":2.1, "tube_thickness_mm":1.8,
                  "gemstone_material":gem, "pair":True})
        asm = build_jewelry_assembly("earring_assembly", p)
    elif cat == "cufflinks":
        p.update({"earring_style":"stud", "outer_diameter_mm":13.0, "tube_width_mm":3.2,
                  "tube_thickness_mm":2.0, "gemstone_material":gem, "pair":True})
        asm = build_jewelry_assembly("earring_assembly", p)
    else:
        # A pendant-led conceptual necklace. The original chain length is unknown unless
        # the source page states it; the assembly is a displayable central pendant only.
        cut = "pear" if style in {"pear","cabochon","drop"} else "round_brilliant"
        p.update({"stone_diameter_mm":7.0+(idx%3)*0.8, "gemstone_cut":cut,
                  "gemstone_material":gem, "prong_count":4+(idx%3),
                  "prong_diameter_mm":0.8, "metal_material":metal})
        asm = build_jewelry_assembly("gemstone_pendant", p)
    metal_parts = [c.mesh.copy() for c in asm.components if c.castable and c.component_type != "gemstone"]
    # Never treat a silver/gold alloy ID as a gemstone. The old fallback colored
    # entire silver pieces blue because some source rows used the metal in both fields.
    gem_parts = [c.mesh.copy() for c in asm.components
                 if c.component_type == "gemstone" or is_gemstone(c.material_id)]
    if not metal_parts:
        metal_parts = [asm.get_full_scene_mesh()]
        gem_parts = []
    mm = _simplify(trimesh.util.concatenate(metal_parts), 430)
    trimesh.repair.fix_normals(mm)
    mm.visual = TextureVisuals(material=_material([212, 166, 82, 255] if "gold" in metal else [210, 214, 218, 255], True, metal))
    gm = None
    if gem_parts:
        gm = _simplify(trimesh.util.concatenate(gem_parts), 190)
        trimesh.repair.fix_normals(gm)
        colors = {"lapis_lazuli":[27,58,153,255], "chrysocolla":[37,149,137,255],
                  "emerald":[32,137,69,255], "carnelian":[186,80,44,255],
                  "agate":[144,60,80,255]}
        gm.visual = TextureVisuals(material=_material(colors.get(gem,[50,100,170,255]), False, f"gem_{gem}"))
    return _premium_finish(entry, mm, gm)


def _render_preview(metal: trimesh.Trimesh, gem: trimesh.Trimesh | None, path: Path,
                    metal_key: str, gem_key: str) -> None:
    """Render premium-styled, honest CAD views of the concept meshes (never photos)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection

    metal_rgb = np.array([0.96, 0.70, 0.28] if "gold" in metal_key.lower() else [0.78, 0.82, 0.88])
    gem_name = gem_key or "lapis_lazuli"
    stone_rgb = {
        "lapis_lazuli": [0.075, 0.16, 0.58], "chrysocolla": [0.04, 0.56, 0.50],
        "emerald": [0.04, 0.39, 0.18], "carnelian": [0.71, 0.21, 0.10],
        "agate": [0.55, 0.20, 0.31], "accent": [0.08, 0.48, 0.48],
    }
    stone_rgb = np.array(next((color for name, color in stone_rgb.items() if name in gem_name.lower()), [0.12, 0.31, 0.73]))

    # A repeatable warm key + cool fill gives metal highlights and gemstone contrast.
    light = np.array([-0.42, 0.71, 0.57]); light /= np.linalg.norm(light)
    camera = np.array([0.36, 0.62, 0.70]); camera /= np.linalg.norm(camera)
    half_vec = light + camera; half_vec /= np.linalg.norm(half_vec)
    meshes = [(metal, metal_rgb, True)]
    if gem is not None:
        meshes.append((gem, stone_rgb, False))
    all_pts = [mesh.vertices[:, [0, 2, 1]] for mesh, _, _ in meshes]
    points = np.concatenate(all_pts)
    lo, hi = points.min(axis=0), points.max(axis=0)
    center = (lo + hi) / 2
    radius = max(float((hi - lo).max()) * 0.40, 1.0)

    for filename, elev, azim, detail in ((path, 22, -52, "hero"),
                                         (path.with_name("preview_front.jpg"), 5, -90, "detail"),
                                         (path.with_name("preview_side.jpg"), 5, 0, "detail")):
        dpi = 104 if detail == "hero" else 84
        fig_size = 4.6 if detail == "hero" else 2.4
        fig = plt.figure(figsize=(fig_size, fig_size), dpi=dpi, facecolor="#11141b")
        ax = fig.add_subplot(111, projection="3d", facecolor="#151923")
        for mesh, base_rgb, is_metal in meshes:
            # Viewer uses Y-up. Convert to Matplotlib's Z-up without changing geometry.
            verts = mesh.vertices[:, [0, 2, 1]]
            polys = verts[mesh.faces]
            normals = mesh.face_normals[:, [0, 2, 1]]
            diffuse = np.clip(normals @ light, 0.0, 1.0)
            specular = np.clip(normals @ half_vec, 0.0, 1.0) ** (42 if is_metal else 22)
            ambient = 0.22 if is_metal else 0.32
            intensity = ambient + (0.70 if is_metal else 0.61) * diffuse
            highlight = (0.48 if is_metal else 0.24) * specular
            facecolors = np.clip(base_rgb[None, :] * intensity[:, None] + highlight[:, None] + 0.018, 0.0, 1.0)
            collection = Poly3DCollection(polys, facecolors=facecolors, edgecolors="none", linewidths=0.0)
            collection.set_zsort("average")
            ax.add_collection3d(collection)
        ax.set_xlim(center[0] - radius, center[0] + radius)
        ax.set_ylim(center[1] - radius, center[1] + radius)
        ax.set_zlim(center[2] - radius, center[2] + radius)
        ax.set_box_aspect((1, 1, 1))
        ax.view_init(elev=elev, azim=azim)
        ax.set_axis_off()
        fig.subplots_adjust(left=0, right=1, bottom=0, top=1)
        fig.savefig(filename, dpi=dpi, format="jpeg", facecolor=fig.get_facecolor(),
                    pil_kwargs={"quality": 88 if detail == "hero" else 80, "optimize": True},
                    bbox_inches="tight", pad_inches=0.02)
        plt.close(fig)


def build_pack() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    # The crown replaces the unreferenced placeholder strata ring, keeping exactly 50.
    obsolete = OUT / "afghan50_50_strata_ring"
    if obsolete.exists():
        shutil.rmtree(obsolete)
    out_catalog = []
    for entry in CATALOG:
        metal_mesh, gem_mesh = _build(entry)
        summary = {
            **entry,
            "model_status":"UNVERIFIED_REFERENCE_ARCHETYPE_CONCEPT",
            "model_node":entry["id"],
            "model_url":f"/implementations/agent-01/data/showcase/afghan_current_50/{entry['id']}/model.glb",
            "preview_url":f"/implementations/agent-01/data/showcase/afghan_current_50/{entry['id']}/preview.jpg",
            "view_url":entry["source_url"],
            "reference_image_url":entry.get("reference_image_url"),
            "qc_passed":False,
            "manufacturing_approved":False,
            "assumptions":["Visual archetype inferred from product page; not a photo-matched scan.",
                            "Exact scale, hidden geometry, alloy, setting construction and tolerances are unknown unless page-stated.",
                            "Not for manufacturing or stone-setting instructions."],
            "triangles":int(len(metal_mesh.faces)+(len(gem_mesh.faces) if gem_mesh is not None else 0)),
        }
        out_catalog.append(summary)
        item_dir = OUT / entry["id"]
        item_dir.mkdir(parents=True, exist_ok=True)
        stale_preview = item_dir / "preview.png"
        if stale_preview.exists():
            stale_preview.unlink()
        item_scene = trimesh.Scene()
        item_scene.add_geometry(metal_mesh, node_name=f"{entry['id']}__metal", geom_name=f"{entry['id']}__metal")
        if gem_mesh is not None and len(gem_mesh.faces):
            item_scene.add_geometry(gem_mesh, node_name=f"{entry['id']}__gemstone", geom_name=f"{entry['id']}__gemstone")
        (item_dir / "model.glb").write_bytes(item_scene.export(file_type="glb"))
        _render_preview(metal_mesh, gem_mesh, item_dir / "preview.jpg", entry["metal"], entry["gemstone"])
        (item_dir / "recipe.json").write_text(json.dumps(summary, indent=2)+"\n")
    (OUT / "catalog.json").write_text(json.dumps(out_catalog, indent=2)+"\n")

    # Integrate the 50 models as a clearly separated collection family. Every model
    # points to a source product gallery, not a locally copied/copyrighted photograph.
    manifest_path = SHOWCASE / "collection.json"
    manifest = json.loads(manifest_path.read_text())
    manifest = [item for item in manifest if item.get("id") != "afghan50_50_strata_ring"]
    for entry in out_catalog:
        showcase_entry = {
            "id": entry["id"], "title": entry["title"],
            "short": f"AFG Luxe Concept {entry['id'].split('_')[1]} · {entry['category'].title()}",
            "family": "Afghan Heritage Luxe", "verified_date": "Reference verification pending",
            "category": entry["category"], "gemstone": entry["gemstone"],
            "metal": entry["metal"], "style": entry["style"],
            "source_note": entry["source_note"],
            "model_status": entry["model_status"], "source_url": entry["source_url"],
            "model_url": entry["model_url"], "model_node": entry["model_node"],
            "preview_url": entry["preview_url"],
            "recipe_url": f"/implementations/agent-01/data/showcase/afghan_current_50/{entry['id']}/recipe.json",
            "reference_image_url": entry.get("reference_image_url"),
            "ref_views": [
                {"label":"Three-quarter model view", "url":entry["preview_url"]},
                {"label":"Front model view", "url":entry["preview_url"].replace("preview.jpg", "preview_front.jpg")},
                {"label":"Side profile model view", "url":entry["preview_url"].replace("preview.jpg", "preview_side.jpg")},
            ],
            "reference_url": entry["preview_url"],
            "triangles": entry["triangles"], "qc_passed": False,
            "mass_22k_g": None, "stone_count": None,
            "concept_only": True, "manufacturing_approved": False,
            "model_pack_url": entry["model_url"],
        }
        existing_index = next((i for i, old in enumerate(manifest) if old.get("id") == entry["id"]), None)
        if existing_index is None:
            manifest.append(showcase_entry)
        else:
            manifest[existing_index] = showcase_entry
    manifest_path.write_text(json.dumps(manifest, indent=2)+"\n")
    print(f"Built {len(out_catalog)} independent concept models; manifest now has {len(manifest)} entries")

if __name__ == "__main__":
    build_pack()
