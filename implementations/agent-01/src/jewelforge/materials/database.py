"""Verified Precious Metal Alloy, Surface Finish & Gemstone Database (`Section 10`).

Critical Industrial Principle:
  Visual appearance / surface finish (e.g., rhodium plating, satin brush, yellow gold color)
  is strictly separated from bulk chemical alloy composition, density, elastic modulus,
  yield strength, and thermal properties.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

MATERIAL_DB_VERSION = "2026.11-v1"


@dataclass(frozen=True)
class MetalAlloy:
    material_id: str
    name: str
    karat_or_hallmark: str
    nominal_composition_wt_pct: str
    density_g_cm3: float
    youngs_modulus_gpa: float
    poissons_ratio: float
    yield_strength_mpa: float
    tensile_strength_mpa: float
    hardness_hv: float
    solidus_c: float
    liquidus_c: float
    cte_um_m_k: float
    casting_shrinkage_pct: float
    base_color_hex: str  # Linear-calibrated metallic F0 base reflectance sRGB hex
    source_citation: str
    confidence: str = "VERIFIED_LITERATURE_RANGE"


@dataclass(frozen=True)
class SurfaceFinish:
    finish_id: str
    name: str
    roughness: float
    metalness: float
    clearcoat: float
    color_override_hex: str | None
    process_note: str


@dataclass(frozen=True)
class GemstoneMaterial:
    gem_id: str
    name: str
    mineral_species: str
    ri_min: float
    ri_max: float
    dispersion_bg: float
    birefringence: float
    specific_gravity: float  # numerically equal to g/cm^3
    mohs_hardness: float
    transmission: float
    roughness: float
    color_hex: str
    attenuation_color_hex: str
    attenuation_distance_mm: float
    is_opaque_or_translucent: bool
    source_citation: str
    confidence: str = "VERIFIED_GEMOLOGICAL_REFERENCE"


METAL_ALLOYS: dict[str, MetalAlloy] = {
    "gold_24k_fine": MetalAlloy(
        material_id="gold_24k_fine",
        name="24K Fine Gold (999)",
        karat_or_hallmark="24K / Au999",
        nominal_composition_wt_pct="99.99% Au",
        density_g_cm3=19.32,
        youngs_modulus_gpa=79.0,
        poissons_ratio=0.42,
        yield_strength_mpa=55.0,
        tensile_strength_mpa=130.0,
        hardness_hv=30.0,
        solidus_c=1064.0,
        liquidus_c=1064.0,
        cte_um_m_k=14.2,
        casting_shrinkage_pct=1.65,
        base_color_hex="#FFD54F",
        source_citation="ASM Metals Handbook Vol. 2; Peelerie Au Elastic Modulus Ref (79 GPa)",
    ),
    "gold_22k_yellow": MetalAlloy(
        material_id="gold_22k_yellow",
        name="22K Yellow Gold (916)",
        karat_or_hallmark="22K / Au916",
        nominal_composition_wt_pct="91.67% Au, 5.0% Ag, 3.33% Cu",
        density_g_cm3=17.75,
        youngs_modulus_gpa=80.0,
        poissons_ratio=0.41,
        yield_strength_mpa=135.0,
        tensile_strength_mpa=290.0,
        hardness_hv=78.0,
        solidus_c=955.0,
        liquidus_c=990.0,
        cte_um_m_k=14.8,
        casting_shrinkage_pct=1.60,
        base_color_hex="#FFC93C",
        source_citation="World Gold Council Jewellery Alloy Datasheets; CIBJO Precious Metals Book",
    ),
    "gold_18k_yellow": MetalAlloy(
        material_id="gold_18k_yellow",
        name="18K Yellow Gold (3N / Au750)",
        karat_or_hallmark="18K / Au750",
        nominal_composition_wt_pct="75.0% Au, 12.5% Ag, 12.5% Cu",
        density_g_cm3=15.50,
        youngs_modulus_gpa=78.0,
        poissons_ratio=0.40,
        yield_strength_mpa=200.0,
        tensile_strength_mpa=450.0,
        hardness_hv=145.0,
        solidus_c=895.0,
        liquidus_c=920.0,
        cte_um_m_k=16.0,
        casting_shrinkage_pct=1.55,
        base_color_hex="#F4C44E",
        source_citation="FabDigit Gold 18K Alloy Spec (15.5 g/cm3, E=78 GPa, Sy=200 MPa, 895-920 C); ISO 8654 3N",
    ),
    "gold_18k_rose": MetalAlloy(
        material_id="gold_18k_rose",
        name="18K Rose Gold (5N / Au750)",
        karat_or_hallmark="18K / Au750",
        nominal_composition_wt_pct="75.0% Au, 20.5% Cu, 4.5% Ag",
        density_g_cm3=15.15,
        youngs_modulus_gpa=82.0,
        poissons_ratio=0.39,
        yield_strength_mpa=250.0,
        tensile_strength_mpa=500.0,
        hardness_hv=165.0,
        solidus_c=885.0,
        liquidus_c=910.0,
        cte_um_m_k=16.3,
        casting_shrinkage_pct=1.60,
        base_color_hex="#E5A287",
        source_citation="ISO 8654 5N Red/Rose Gold; World Gold Council Technical Manual",
    ),
    "gold_18k_white_pd": MetalAlloy(
        material_id="gold_18k_white_pd",
        name="18K Palladium White Gold (Au750-Pd)",
        karat_or_hallmark="18K / Au750",
        nominal_composition_wt_pct="75.0% Au, 14.0% Pd, 7.0% Ag, 4.0% Cu",
        density_g_cm3=15.30,
        youngs_modulus_gpa=88.0,
        poissons_ratio=0.39,
        yield_strength_mpa=260.0,
        tensile_strength_mpa=490.0,
        hardness_hv=155.0,
        solidus_c=1010.0,
        liquidus_c=1075.0,
        cte_um_m_k=14.5,
        casting_shrinkage_pct=1.65,
        base_color_hex="#D9D9D6",
        source_citation="JewelTrendPro / CIBJO Alloy Guidelines (18K Pd-White 14.8-15.5 g/cm3, Sy=240-290 MPa)",
    ),
    "gold_18k_green": MetalAlloy(
        material_id="gold_18k_green",
        name="18K Green Electrum Gold (Au750-Ag)",
        karat_or_hallmark="18K / Au750",
        nominal_composition_wt_pct="75.0% Au, 25.0% Ag",
        density_g_cm3=15.95,
        youngs_modulus_gpa=77.0,
        poissons_ratio=0.41,
        yield_strength_mpa=140.0,
        tensile_strength_mpa=310.0,
        hardness_hv=95.0,
        solidus_c=1015.0,
        liquidus_c=1035.0,
        cte_um_m_k=15.4,
        casting_shrinkage_pct=1.55,
        base_color_hex="#DCE083",
        source_citation="World Gold Council Au-Ag Binary Phase Handbook",
    ),
    "gold_14k_yellow": MetalAlloy(
        material_id="gold_14k_yellow",
        name="14K Yellow Gold (Au585)",
        karat_or_hallmark="14K / Au585",
        nominal_composition_wt_pct="58.5% Au, 25.0% Cu, 16.5% Ag",
        density_g_cm3=13.07,
        youngs_modulus_gpa=81.0,
        poissons_ratio=0.39,
        yield_strength_mpa=320.0,
        tensile_strength_mpa=510.0,
        hardness_hv=165.0,
        solidus_c=830.0,
        liquidus_c=875.0,
        cte_um_m_k=16.8,
        casting_shrinkage_pct=1.65,
        base_color_hex="#EBC86B",
        source_citation="Peelerie / ASM 14K Gold Mechanical Spec (E=75-85 GPa, Sy=300-550 MPa, 150-180 HV)",
    ),
    "gold_14k_rose": MetalAlloy(
        material_id="gold_14k_rose",
        name="14K Rose Gold (Au585)",
        karat_or_hallmark="14K / Au585",
        nominal_composition_wt_pct="58.5% Au, 33.5% Cu, 8.0% Ag",
        density_g_cm3=13.00,
        youngs_modulus_gpa=84.0,
        poissons_ratio=0.38,
        yield_strength_mpa=340.0,
        tensile_strength_mpa=530.0,
        hardness_hv=172.0,
        solidus_c=840.0,
        liquidus_c=885.0,
        cte_um_m_k=17.0,
        casting_shrinkage_pct=1.70,
        base_color_hex="#E29B84",
        source_citation="Stuller / Hoover & Strong 14K Rose Casting Grain Reference",
    ),
    "gold_14k_white": MetalAlloy(
        material_id="gold_14k_white",
        name="14K Palladium White Gold (Au585-Pd)",
        karat_or_hallmark="14K / Au585",
        nominal_composition_wt_pct="58.5% Au, 15.0% Pd, 18.5% Ag, 8.0% Cu",
        density_g_cm3=13.55,
        youngs_modulus_gpa=86.0,
        poissons_ratio=0.39,
        yield_strength_mpa=310.0,
        tensile_strength_mpa=460.0,
        hardness_hv=150.0,
        solidus_c=950.0,
        liquidus_c=1020.0,
        cte_um_m_k=15.2,
        casting_shrinkage_pct=1.65,
        base_color_hex="#DCDCDC",
        source_citation="CIBJO / JewelTrendPro 14K Pd-White Gold (13.0-14.0 g/cm3, Sy=280-330 MPa)",
    ),
    "gold_10k_yellow": MetalAlloy(
        material_id="gold_10k_yellow",
        name="10K Yellow Gold (Au417)",
        karat_or_hallmark="10K / Au417",
        nominal_composition_wt_pct="41.7% Au, 38.3% Cu, 14.0% Ag, 6.0% Zn",
        density_g_cm3=11.55,
        youngs_modulus_gpa=85.0,
        poissons_ratio=0.38,
        yield_strength_mpa=350.0,
        tensile_strength_mpa=540.0,
        hardness_hv=175.0,
        solidus_c=815.0,
        liquidus_c=865.0,
        cte_um_m_k=17.4,
        casting_shrinkage_pct=1.70,
        base_color_hex="#E4CA82",
        source_citation="Hoover & Strong 10K Casting Alloy Reference",
    ),
    "platinum_950_ru": MetalAlloy(
        material_id="platinum_950_ru",
        name="Platinum 950 Ruthenium (Pt950-Ru)",
        karat_or_hallmark="Pt950",
        nominal_composition_wt_pct="95.0% Pt, 5.0% Ru",
        density_g_cm3=20.10,
        youngs_modulus_gpa=172.0,
        poissons_ratio=0.39,
        yield_strength_mpa=185.0,
        tensile_strength_mpa=360.0,
        hardness_hv=130.0,
        solidus_c=1780.0,
        liquidus_c=1795.0,
        cte_um_m_k=9.0,
        casting_shrinkage_pct=2.10,
        base_color_hex="#E5E7E9",
        source_citation="FabDigit Pt950 Spec (20.1 g/cm3, E=172 GPa, CTE=9 um/mK) & Platinum Guild Int. Pt950-Ru",
    ),
    "platinum_950_ir": MetalAlloy(
        material_id="platinum_950_ir",
        name="Platinum 950 Iridium (Pt950-Ir)",
        karat_or_hallmark="Pt950",
        nominal_composition_wt_pct="95.0% Pt, 5.0% Ir",
        density_g_cm3=21.45,
        youngs_modulus_gpa=168.0,
        poissons_ratio=0.39,
        yield_strength_mpa=130.0,
        tensile_strength_mpa=310.0,
        hardness_hv=85.0,
        solidus_c=1775.0,
        liquidus_c=1785.0,
        cte_um_m_k=8.9,
        casting_shrinkage_pct=2.05,
        base_color_hex="#E3E5E8",
        source_citation="Platinum Guild International Bench Jeweler Alloy Chart (Pt950-Ir soft setting grade)",
    ),
    "palladium_950": MetalAlloy(
        material_id="palladium_950",
        name="Palladium 950 (Pd950-Ru)",
        karat_or_hallmark="Pd950",
        nominal_composition_wt_pct="95.0% Pd, 4.0% Ru, 1.0% Ga",
        density_g_cm3=11.95,
        youngs_modulus_gpa=121.0,
        poissons_ratio=0.39,
        yield_strength_mpa=210.0,
        tensile_strength_mpa=390.0,
        hardness_hv=125.0,
        solidus_c=1520.0,
        liquidus_c=1555.0,
        cte_um_m_k=11.8,
        casting_shrinkage_pct=1.90,
        base_color_hex="#DCDDDF",
        source_citation="Johnson Matthey / Santa Fe Symposium Pd950 Jewelry Casting Data",
    ),
    "silver_925_sterling": MetalAlloy(
        material_id="silver_925_sterling",
        name="Sterling Silver (Ag925)",
        karat_or_hallmark="925 / Sterling",
        nominal_composition_wt_pct="92.5% Ag, 7.5% Cu",
        density_g_cm3=10.36,
        youngs_modulus_gpa=76.0,
        poissons_ratio=0.37,
        yield_strength_mpa=120.0,
        tensile_strength_mpa=250.0,
        hardness_hv=70.0,
        solidus_c=779.0,
        liquidus_c=893.0,
        cte_um_m_k=19.2,
        casting_shrinkage_pct=1.65,
        base_color_hex="#F1F2F4",
        source_citation="FabDigit Silver 925 (10.36 g/cm3, 70 HV) & Peelerie Ag-Cu Elastic Modulus (75-80 GPa)",
    ),
    "silver_935_argentium": MetalAlloy(
        material_id="silver_935_argentium",
        name="Argentium Silver (Ag935-Ge)",
        karat_or_hallmark="935 / Argentium",
        nominal_composition_wt_pct="93.5% Ag, 5.3% Cu, 1.2% Ge",
        density_g_cm3=10.30,
        youngs_modulus_gpa=77.0,
        poissons_ratio=0.37,
        yield_strength_mpa=160.0,
        tensile_strength_mpa=295.0,
        hardness_hv=100.0,
        solidus_c=765.0,
        liquidus_c=885.0,
        cte_um_m_k=19.0,
        casting_shrinkage_pct=1.65,
        base_color_hex="#F3F4F6",
        source_citation="Argentium International / JewelTrendPro (95-105 HV precipitation-hardened)",
    ),
    "silver_999_fine": MetalAlloy(
        material_id="silver_999_fine",
        name="Fine Silver (Ag999)",
        karat_or_hallmark="999 / Fine Silver",
        nominal_composition_wt_pct="99.9% Ag",
        density_g_cm3=10.49,
        youngs_modulus_gpa=72.0,
        poissons_ratio=0.37,
        yield_strength_mpa=45.0,
        tensile_strength_mpa=140.0,
        hardness_hv=26.0,
        solidus_c=961.8,
        liquidus_c=961.8,
        cte_um_m_k=18.9,
        casting_shrinkage_pct=1.70,
        base_color_hex="#F7F8FA",
        source_citation="FabDigit Fine Silver 999 (10.5 g/cm3, 962 C, 25 HV)",
    ),
}


SURFACE_FINISHES: dict[str, SurfaceFinish] = {
    "mirror_polished": SurfaceFinish(
        finish_id="mirror_polished",
        name="Mirror High Polish",
        roughness=0.06,
        metalness=1.0,
        clearcoat=0.15,
        color_override_hex=None,
        process_note="Rouge buffing removes ~0.03-0.06 mm per surface; preserves alloy color.",
    ),
    "satin_brushed": SurfaceFinish(
        finish_id="satin_brushed",
        name="Directional Satin Brushed",
        roughness=0.34,
        metalness=1.0,
        clearcoat=0.0,
        color_override_hex=None,
        process_note="600-grit Scotch-Brite / wheel brush; micro-grooves diffuse specular reflection.",
    ),
    "fine_matte": SurfaceFinish(
        finish_id="fine_matte",
        name="Glass-Bead Micro-Blasted Matte",
        roughness=0.52,
        metalness=0.98,
        clearcoat=0.0,
        color_override_hex=None,
        process_note="50-micron glass bead blast; isotropic diffuse metallic luster.",
    ),
    "rhodium_plated": SurfaceFinish(
        finish_id="rhodium_plated",
        name="Bright Rhodium Electroplate (0.75-1.0 µm)",
        roughness=0.05,
        metalness=1.0,
        clearcoat=0.25,
        color_override_hex="#ECEFF3",
        process_note="Surface optical appearance is bright white rhodium; bulk density & mechanics remain underlying substrate alloy.",
    ),
    "blackened_ruthenium": SurfaceFinish(
        finish_id="blackened_ruthenium",
        name="Black Ruthenium / Oxidized Patina",
        roughness=0.24,
        metalness=0.92,
        clearcoat=0.10,
        color_override_hex="#2D3035",
        process_note="0.5 µm black ruthenium electroplate or liver-of-sulfur patina; high-wear edges require recessed protection.",
    ),
}


GEMSTONE_MATERIALS: dict[str, GemstoneMaterial] = {
    "diamond": GemstoneMaterial(
        gem_id="diamond",
        name="Natural / Lab Diamond (Colorless D-F)",
        mineral_species="Crystalline Carbon (Isometric)",
        ri_min=2.417,
        ri_max=2.417,
        dispersion_bg=0.044,
        birefringence=0.000,
        specific_gravity=3.52,
        mohs_hardness=10.0,
        transmission=0.98,
        roughness=0.008,
        color_hex="#FFFFFF",
        attenuation_color_hex="#F7FBFF",
        attenuation_distance_mm=35.0,
        is_opaque_or_translucent=False,
        source_citation="GIA Gem Reference; GemID-Labs (RI=2.417, Dispersion=0.044, SG=3.52)",
    ),
    "moissanite": GemstoneMaterial(
        gem_id="moissanite",
        name="Silicon Carbide Moissanite (4H-SiC)",
        mineral_species="Moissanite (Hexagonal)",
        ri_min=2.648,
        ri_max=2.691,
        dispersion_bg=0.104,
        birefringence=0.043,
        specific_gravity=3.22,
        mohs_hardness=9.25,
        transmission=0.97,
        roughness=0.010,
        color_hex="#FCFFFD",
        attenuation_color_hex="#F2FFF8",
        attenuation_distance_mm=30.0,
        is_opaque_or_translucent=False,
        source_citation="GemID-Labs Reference (RI=2.648-2.691, DR=0.043, SG=3.22, Dispersion=0.104)",
    ),
    "cubic_zirconia": GemstoneMaterial(
        gem_id="cubic_zirconia",
        name="Cubic Zirconia (Stabilized ZrO2)",
        mineral_species="Cubic Zirconia (Isometric)",
        ri_min=2.150,
        ri_max=2.180,
        dispersion_bg=0.060,
        birefringence=0.000,
        specific_gravity=5.80,
        mohs_hardness=8.25,
        transmission=0.97,
        roughness=0.012,
        color_hex="#FFFFFF",
        attenuation_color_hex="#FAFAFF",
        attenuation_distance_mm=28.0,
        is_opaque_or_translucent=False,
        source_citation="GemID-Labs Reference (RI=2.150-2.180, Dispersion=0.060, SG=5.65-5.95)",
    ),
    "ruby": GemstoneMaterial(
        gem_id="ruby",
        name="Burmese / Mozambique Ruby",
        mineral_species="Corundum Al2O3:Cr (Trigonal)",
        ri_min=1.762,
        ri_max=1.770,
        dispersion_bg=0.018,
        birefringence=0.008,
        specific_gravity=4.00,
        mohs_hardness=9.0,
        transmission=0.90,
        roughness=0.015,
        color_hex="#E0115F",
        attenuation_color_hex="#B80838",
        attenuation_distance_mm=3.8,
        is_opaque_or_translucent=False,
        source_citation="GIA / GemID-Labs Corundum Reference (RI=1.762-1.770, SG=3.97-4.05)",
    ),
    "blue_sapphire": GemstoneMaterial(
        gem_id="blue_sapphire",
        name="Ceylon Royal Blue Sapphire",
        mineral_species="Corundum Al2O3:Fe,Ti (Trigonal)",
        ri_min=1.762,
        ri_max=1.770,
        dispersion_bg=0.018,
        birefringence=0.008,
        specific_gravity=3.99,
        mohs_hardness=9.0,
        transmission=0.90,
        roughness=0.015,
        color_hex="#1847B8",
        attenuation_color_hex="#0C2D8A",
        attenuation_distance_mm=4.2,
        is_opaque_or_translucent=False,
        source_citation="GIA / GemID-Labs Corundum Reference (RI=1.762-1.770, SG=3.95-4.03)",
    ),
    "emerald": GemstoneMaterial(
        gem_id="emerald",
        name="Colombian Emerald",
        mineral_species="Beryl Be3Al2Si6O18:Cr,V (Hexagonal)",
        ri_min=1.565,
        ri_max=1.602,
        dispersion_bg=0.014,
        birefringence=0.007,
        specific_gravity=2.72,
        mohs_hardness=7.75,
        transmission=0.88,
        roughness=0.022,
        color_hex="#0E9F57",
        attenuation_color_hex="#077A3E",
        attenuation_distance_mm=4.5,
        is_opaque_or_translucent=False,
        source_citation="SkyJems / GemID-Labs Beryl Reference (RI=1.565-1.602, SG=2.67-2.78)",
    ),
    "aquamarine": GemstoneMaterial(
        gem_id="aquamarine",
        name="Santa Maria Aquamarine",
        mineral_species="Beryl Be3Al2Si6O18:Fe (Hexagonal)",
        ri_min=1.570,
        ri_max=1.585,
        dispersion_bg=0.014,
        birefringence=0.006,
        specific_gravity=2.71,
        mohs_hardness=7.75,
        transmission=0.95,
        roughness=0.015,
        color_hex="#72D4E8",
        attenuation_color_hex="#46B8D4",
        attenuation_distance_mm=9.5,
        is_opaque_or_translucent=False,
        source_citation="GemID-Labs Aquamarine Reference (RI=1.57-1.58, SG=2.68-2.78)",
    ),
    "amethyst": GemstoneMaterial(
        gem_id="amethyst",
        name="Siberian Deep Purple Amethyst",
        mineral_species="Quartz SiO2:Fe (Trigonal)",
        ri_min=1.544,
        ri_max=1.553,
        dispersion_bg=0.013,
        birefringence=0.009,
        specific_gravity=2.65,
        mohs_hardness=7.0,
        transmission=0.92,
        roughness=0.018,
        color_hex="#8A3AB9",
        attenuation_color_hex="#682199",
        attenuation_distance_mm=5.5,
        is_opaque_or_translucent=False,
        source_citation="GIA Quartz Gemological Datasheet (RI=1.544-1.553, SG=2.65)",
    ),
    "imperial_topaz": GemstoneMaterial(
        gem_id="imperial_topaz",
        name="Imperial Golden-Sherry Topaz",
        mineral_species="Topaz Al2SiO4(F,OH)2 (Orthorhombic)",
        ri_min=1.619,
        ri_max=1.627,
        dispersion_bg=0.014,
        birefringence=0.008,
        specific_gravity=3.53,
        mohs_hardness=8.0,
        transmission=0.94,
        roughness=0.015,
        color_hex="#F09A36",
        attenuation_color_hex="#D67518",
        attenuation_distance_mm=6.8,
        is_opaque_or_translucent=False,
        source_citation="GIA Topaz Gemological Datasheet (RI=1.619-1.627, SG=3.53)",
    ),
    "tanzanite": GemstoneMaterial(
        gem_id="tanzanite",
        name="Violet-Blue Tanzanite",
        mineral_species="Zoisite Ca2Al3(SiO4)3(OH) (Orthorhombic)",
        ri_min=1.691,
        ri_max=1.700,
        dispersion_bg=0.030,
        birefringence=0.009,
        specific_gravity=3.35,
        mohs_hardness=6.5,
        transmission=0.91,
        roughness=0.018,
        color_hex="#3F38B8",
        attenuation_color_hex="#2B2296",
        attenuation_distance_mm=4.8,
        is_opaque_or_translucent=False,
        source_citation="GemID-Labs Zoisite/Tanzanite Reference (RI=1.691-1.700, SG=3.35)",
    ),
    "precious_opal": GemstoneMaterial(
        gem_id="precious_opal",
        name="Australian White Precious Opal",
        mineral_species="Hydrated Amorphous Silica SiO2·nH2O",
        ri_min=1.440,
        ri_max=1.460,
        dispersion_bg=0.020,
        birefringence=0.000,
        specific_gravity=2.10,
        mohs_hardness=6.0,
        transmission=0.35,
        roughness=0.08,
        color_hex="#EAF6F8",
        attenuation_color_hex="#BCEAE4",
        attenuation_distance_mm=2.2,
        is_opaque_or_translucent=True,
        source_citation="GIA Opal Reference (RI=1.450, SG=2.10, Mohs=5.5-6.5)",
    ),
    "akoya_pearl": GemstoneMaterial(
        gem_id="akoya_pearl",
        name="Cultured Akoya Nacre Pearl",
        mineral_species="Aragonite CaCO3 + Conchiolin (Organic)",
        ri_min=1.530,
        ri_max=1.685,
        dispersion_bg=0.000,
        birefringence=0.155,
        specific_gravity=2.73,
        mohs_hardness=3.5,
        transmission=0.05,
        roughness=0.18,
        color_hex="#FBF6EE",
        attenuation_color_hex="#F5E6D3",
        attenuation_distance_mm=0.8,
        is_opaque_or_translucent=True,
        source_citation="GIA Pearl Reference (RI=1.53-1.685, SG=2.70-2.78, Mohs=2.5-4.5)",
    ),
}


def get_metal(material_id: str) -> MetalAlloy:
    if material_id not in METAL_ALLOYS:
        raise KeyError(f"Unknown metal alloy '{material_id}'. Available: {sorted(METAL_ALLOYS)}")
    return METAL_ALLOYS[material_id]


def get_finish(finish_id: str) -> SurfaceFinish:
    if finish_id not in SURFACE_FINISHES:
        return SURFACE_FINISHES["mirror_polished"]
    return SURFACE_FINISHES[finish_id]


def get_gemstone(gem_id: str) -> GemstoneMaterial:
    if gem_id not in GEMSTONE_MATERIALS:
        raise KeyError(f"Unknown gemstone '{gem_id}'. Available: {sorted(GEMSTONE_MATERIALS)}")
    return GEMSTONE_MATERIALS[gem_id]


def resolve_metal_pbr(material_id: str, finish_id: str = "mirror_polished") -> dict[str, Any]:
    alloy = get_metal(material_id)
    finish = get_finish(finish_id)
    visual_hex = finish.color_override_hex or alloy.base_color_hex
    return {
        "material_id": alloy.material_id,
        "alloy_name": alloy.name,
        "hallmark": alloy.karat_or_hallmark,
        "composition": alloy.nominal_composition_wt_pct,
        "finish_id": finish.finish_id,
        "finish_name": finish.name,
        "color_hex": visual_hex,
        "roughness": finish.roughness,
        "metalness": finish.metalness,
        "clearcoat": finish.clearcoat,
        "density_g_cm3": alloy.density_g_cm3,
        "data_version": MATERIAL_DB_VERSION,
        "appearance_vs_composition_note": (
            "Surface color reflects rhodium/ruthenium coating; mass & structural calculations use underlying alloy."
            if finish.color_override_hex
            else "Unplated alloy surface matches bulk composition."
        ),
    }


def resolve_gem_pbr(gem_id: str) -> dict[str, Any]:
    gem = get_gemstone(gem_id)
    ior_mean = round((gem.ri_min + gem.ri_max) / 2.0, 4)
    return {
        "gem_id": gem.gem_id,
        "name": gem.name,
        "mineral_species": gem.mineral_species,
        "ior": ior_mean,
        "dispersion": gem.dispersion_bg,
        "transmission": gem.transmission,
        "roughness": gem.roughness,
        "color_hex": gem.color_hex,
        "attenuation_color_hex": gem.attenuation_color_hex,
        "attenuation_distance_mm": gem.attenuation_distance_mm,
        "specific_gravity": gem.specific_gravity,
        "mohs_hardness": gem.mohs_hardness,
        "is_opaque_or_translucent": gem.is_opaque_or_translucent,
        "data_version": MATERIAL_DB_VERSION,
    }


def export_catalog_dict() -> dict[str, Any]:
    return {
        "version": MATERIAL_DB_VERSION,
        "metals": {k: asdict(v) for k, v in METAL_ALLOYS.items()},
        "finishes": {k: asdict(v) for k, v in SURFACE_FINISHES.items()},
        "gemstones": {k: asdict(v) for k, v in GEMSTONE_MATERIALS.items()},
    }
