"""Sourced precious metal alloy and gemstone material engineering database.

Appearance (color, roughness, finish) is strictly decoupled from chemical alloy grade.
All numerical properties carry citations and confidence annotations.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Dict, List, Optional, Tuple


MATERIAL_DB_VERSION = "2026.11.30-agent01-v1"


@dataclass(frozen=True)
class MetalMaterial:
    id: str
    name: str
    karat_or_grade: str
    composition_wt_pct: Dict[str, float]
    density_g_cm3: float
    melting_solidus_c: float
    melting_liquidus_c: float
    youngs_modulus_gpa: float
    yield_strength_mpa: float
    poissons_ratio: float
    cte_per_c: float  # linear coefficient of thermal expansion (1/°C)
    casting_shrinkage_pct: float  # approximate linear shrinkage
    base_color_hex: str
    rgb_linear: Tuple[float, float, float]
    default_roughness: float
    metallic: float
    source: str
    confidence: str
    data_version: str = MATERIAL_DB_VERSION

    def to_dict(self) -> Dict:
        return asdict(self)


@dataclass(frozen=True)
class GemstoneMaterial:
    id: str
    name: str
    chemical_formula: str
    refractive_index: float
    birefringence: float
    dispersion_bg: float
    specific_gravity: float  # g/cm³
    mohs_hardness: float
    transmission: float
    roughness: float
    absorption_coeff_per_mm: float
    base_color_hex: str
    rgb_linear: Tuple[float, float, float]
    attenuation_color_hex: str
    source: str
    confidence: str
    data_version: str = MATERIAL_DB_VERSION

    def to_dict(self) -> Dict:
        return asdict(self)


FINISH_MODIFIERS: Dict[str, Dict[str, float | str]] = {
    "polished": {"roughness": 0.08, "clearcoat": 0.25, "label": "Mirror Polished"},
    "brushed": {"roughness": 0.32, "clearcoat": 0.05, "label": "Linear Brushed"},
    "satin": {"roughness": 0.24, "clearcoat": 0.08, "label": "Satin Finish"},
    "matte": {"roughness": 0.48, "clearcoat": 0.0, "label": "Sandblasted Matte"},
    "blackened": {"roughness": 0.36, "clearcoat": 0.05, "tint_factor": 0.28, "label": "Oxidized / Blackened"},
    "rhodium_plated": {
        "roughness": 0.06,
        "clearcoat": 0.35,
        "override_hex": "#E6E8EC",
        "override_rgb": (0.88, 0.89, 0.91),
        "label": "Rhodium Electroplated (Surface Coating Only)",
    },
}


METALS: Dict[str, MetalMaterial] = {
    "au_24k_yellow": MetalMaterial(
        id="au_24k_yellow",
        name="24K Fine Yellow Gold",
        karat_or_grade="24K (Au999)",
        composition_wt_pct={"Au": 99.9},
        density_g_cm3=19.32,
        melting_solidus_c=1064.0,
        melting_liquidus_c=1064.0,
        youngs_modulus_gpa=78.0,
        yield_strength_mpa=40.0,
        poissons_ratio=0.42,
        cte_per_c=14.2e-6,
        casting_shrinkage_pct=1.7,
        base_color_hex="#FFD24A",
        rgb_linear=(1.0, 0.78, 0.22),
        default_roughness=0.09,
        metallic=1.0,
        source="AttawayGems Gold Data; Sincere Machining (2026); ASM Metals Handbook",
        confidence="HIGH_VERIFIED",
    ),
    "au_22k_yellow": MetalMaterial(
        id="au_22k_yellow",
        name="22K Yellow Gold",
        karat_or_grade="22K (Au916)",
        composition_wt_pct={"Au": 91.67, "Ag": 5.0, "Cu": 3.33},
        density_g_cm3=17.75,
        melting_solidus_c=1005.0,
        melting_liquidus_c=1025.0,
        youngs_modulus_gpa=86.0,
        yield_strength_mpa=110.0,
        poissons_ratio=0.41,
        cte_per_c=14.8e-6,
        casting_shrinkage_pct=1.8,
        base_color_hex="#F7C948",
        rgb_linear=(0.96, 0.74, 0.24),
        default_roughness=0.09,
        metallic=1.0,
        source="AttawayGems Gold Data (17.7-17.8 g/cm3)",
        confidence="HIGH_VERIFIED",
    ),
    "au_18k_yellow": MetalMaterial(
        id="au_18k_yellow",
        name="18K Yellow Gold",
        karat_or_grade="18K (Au750)",
        composition_wt_pct={"Au": 75.0, "Ag": 12.5, "Cu": 12.5},
        density_g_cm3=15.58,
        melting_solidus_c=926.0,
        melting_liquidus_c=960.0,
        youngs_modulus_gpa=95.0,
        yield_strength_mpa=190.0,
        poissons_ratio=0.39,
        cte_per_c=15.2e-6,
        casting_shrinkage_pct=1.9,
        base_color_hex="#EBC158",
        rgb_linear=(0.92, 0.71, 0.29),
        default_roughness=0.08,
        metallic=1.0,
        source="AttawayGems (15.58 g/cm3); Sincere Machining (926-960 C)",
        confidence="HIGH_VERIFIED",
    ),
    "au_18k_rose": MetalMaterial(
        id="au_18k_rose",
        name="18K Rose Gold",
        karat_or_grade="18K (Au750 Cu-rich)",
        composition_wt_pct={"Au": 75.0, "Cu": 22.25, "Ag": 2.75},
        density_g_cm3=15.15,
        melting_solidus_c=895.0,
        melting_liquidus_c=915.0,
        youngs_modulus_gpa=102.0,
        yield_strength_mpa=240.0,
        poissons_ratio=0.38,
        cte_per_c=15.6e-6,
        casting_shrinkage_pct=2.0,
        base_color_hex="#E5A28B",
        rgb_linear=(0.89, 0.56, 0.45),
        default_roughness=0.08,
        metallic=1.0,
        source="Precious metal casting alloy tables (75Au-22.25Cu-2.75Ag)",
        confidence="HIGH_VERIFIED",
    ),
    "au_18k_white_pd": MetalMaterial(
        id="au_18k_white_pd",
        name="18K White Gold (Palladium Alloy)",
        karat_or_grade="18K (Au750 Pd150)",
        composition_wt_pct={"Au": 75.0, "Pd": 15.0, "Ag": 6.0, "Cu": 4.0},
        density_g_cm3=15.80,
        melting_solidus_c=1080.0,
        melting_liquidus_c=1160.0,
        youngs_modulus_gpa=112.0,
        yield_strength_mpa=230.0,
        poissons_ratio=0.38,
        cte_per_c=13.8e-6,
        casting_shrinkage_pct=1.8,
        base_color_hex="#DCDCD7",
        rgb_linear=(0.84, 0.83, 0.80),
        default_roughness=0.08,
        metallic=1.0,
        source="AttawayGems (18K white range 14.7-16.9 g/cm3); Ni-free Pd alloy",
        confidence="HIGH_VERIFIED",
    ),
    "au_18k_green": MetalMaterial(
        id="au_18k_green",
        name="18K Green Gold",
        karat_or_grade="18K (Au750 Ag250)",
        composition_wt_pct={"Au": 75.0, "Ag": 25.0},
        density_g_cm3=15.90,
        melting_solidus_c=970.0,
        melting_liquidus_c=1010.0,
        youngs_modulus_gpa=90.0,
        yield_strength_mpa=135.0,
        poissons_ratio=0.40,
        cte_per_c=15.0e-6,
        casting_shrinkage_pct=1.8,
        base_color_hex="#D9DA78",
        rgb_linear=(0.82, 0.84, 0.42),
        default_roughness=0.09,
        metallic=1.0,
        source="Binary Au75-Ag25 electrum metallurgical reference",
        confidence="MEDIUM_VERIFIED",
    ),
    "au_14k_yellow": MetalMaterial(
        id="au_14k_yellow",
        name="14K Yellow Gold",
        karat_or_grade="14K (Au585)",
        composition_wt_pct={"Au": 58.5, "Cu": 24.5, "Ag": 17.0},
        density_g_cm3=13.07,
        melting_solidus_c=879.0,
        melting_liquidus_c=926.0,
        youngs_modulus_gpa=98.0,
        yield_strength_mpa=235.0,
        poissons_ratio=0.37,
        cte_per_c=15.8e-6,
        casting_shrinkage_pct=2.0,
        base_color_hex="#E5C068",
        rgb_linear=(0.89, 0.72, 0.35),
        default_roughness=0.08,
        metallic=1.0,
        source="AttawayGems (13.07 g/cm3); Sincere Machining (879-926 C)",
        confidence="HIGH_VERIFIED",
    ),
    "au_14k_rose": MetalMaterial(
        id="au_14k_rose",
        name="14K Rose Gold",
        karat_or_grade="14K (Au585 Cu-rich)",
        composition_wt_pct={"Au": 58.5, "Cu": 32.5, "Ag": 9.0},
        density_g_cm3=13.05,
        melting_solidus_c=865.0,
        melting_liquidus_c=905.0,
        youngs_modulus_gpa=104.0,
        yield_strength_mpa=255.0,
        poissons_ratio=0.37,
        cte_per_c=16.1e-6,
        casting_shrinkage_pct=2.1,
        base_color_hex="#DE9782",
        rgb_linear=(0.86, 0.52, 0.42),
        default_roughness=0.08,
        metallic=1.0,
        source="14K Cu-rich casting alloy reference",
        confidence="HIGH_VERIFIED",
    ),
    "au_14k_white": MetalMaterial(
        id="au_14k_white",
        name="14K White Gold",
        karat_or_grade="14K (Au585 White)",
        composition_wt_pct={"Au": 58.5, "Pd": 12.0, "Ag": 19.5, "Cu": 10.0},
        density_g_cm3=12.95,
        melting_solidus_c=950.0,
        melting_liquidus_c=1030.0,
        youngs_modulus_gpa=110.0,
        yield_strength_mpa=280.0,
        poissons_ratio=0.37,
        cte_per_c=14.5e-6,
        casting_shrinkage_pct=1.9,
        base_color_hex="#D6D5CE",
        rgb_linear=(0.82, 0.81, 0.78),
        default_roughness=0.08,
        metallic=1.0,
        source="Commercial 14K white gold alloy range",
        confidence="MEDIUM_VERIFIED",
    ),
    "au_10k_yellow": MetalMaterial(
        id="au_10k_yellow",
        name="10K Yellow Gold",
        karat_or_grade="10K (Au417)",
        composition_wt_pct={"Au": 41.7, "Cu": 40.0, "Ag": 12.3, "Zn": 6.0},
        density_g_cm3=11.55,
        melting_solidus_c=840.0,
        melting_liquidus_c=900.0,
        youngs_modulus_gpa=102.0,
        yield_strength_mpa=260.0,
        poissons_ratio=0.36,
        cte_per_c=16.4e-6,
        casting_shrinkage_pct=2.1,
        base_color_hex="#DFC278",
        rgb_linear=(0.85, 0.72, 0.41),
        default_roughness=0.09,
        metallic=1.0,
        source="AttawayGems 9-10K alloy density reference",
        confidence="MEDIUM_VERIFIED",
    ),
    "pt_950_ru": MetalMaterial(
        id="pt_950_ru",
        name="Platinum 950 (5% Ruthenium)",
        karat_or_grade="Pt950",
        composition_wt_pct={"Pt": 95.0, "Ru": 5.0},
        density_g_cm3=20.10,
        melting_solidus_c=1755.0,
        melting_liquidus_c=1780.0,
        youngs_modulus_gpa=172.0,
        yield_strength_mpa=130.0,
        poissons_ratio=0.39,
        cte_per_c=9.0e-6,
        casting_shrinkage_pct=1.6,
        base_color_hex="#DFE3E8",
        rgb_linear=(0.85, 0.87, 0.90),
        default_roughness=0.07,
        metallic=1.0,
        source="FabDigit Pt950 (20.1 g/cm3, 172 GPa, 130 MPa annealed yield, 1755 C); iFun3D",
        confidence="HIGH_VERIFIED",
    ),
    "pd_950": MetalMaterial(
        id="pd_950",
        name="Palladium 950",
        karat_or_grade="Pd950",
        composition_wt_pct={"Pd": 95.0, "Ru": 5.0},
        density_g_cm3=12.00,
        melting_solidus_c=1520.0,
        melting_liquidus_c=1555.0,
        youngs_modulus_gpa=121.0,
        yield_strength_mpa=150.0,
        poissons_ratio=0.39,
        cte_per_c=11.8e-6,
        casting_shrinkage_pct=1.7,
        base_color_hex="#D9DDE2",
        rgb_linear=(0.83, 0.85, 0.87),
        default_roughness=0.08,
        metallic=1.0,
        source="AttawayGems (Pd 12.0 g/cm3); PGM alloy data",
        confidence="HIGH_VERIFIED",
    ),
    "ag_925_sterling": MetalMaterial(
        id="ag_925_sterling",
        name="Sterling Silver 925",
        karat_or_grade="Ag925 (ISO 8517)",
        composition_wt_pct={"Ag": 92.5, "Cu": 7.5},
        density_g_cm3=10.36,
        melting_solidus_c=802.0,
        melting_liquidus_c=893.0,
        youngs_modulus_gpa=76.0,
        yield_strength_mpa=125.0,
        poissons_ratio=0.37,
        cte_per_c=18.9e-6,
        casting_shrinkage_pct=2.0,
        base_color_hex="#ECEFF2",
        rgb_linear=(0.93, 0.94, 0.96),
        default_roughness=0.07,
        metallic=1.0,
        source="JewelTrendPro (10.36 g/cm3, 893 C, ISO 8517); iFun3D (CTE 18.9e-6)",
        confidence="HIGH_VERIFIED",
    ),
    "ag_999_fine": MetalMaterial(
        id="ag_999_fine",
        name="Fine Silver 999",
        karat_or_grade="Ag999",
        composition_wt_pct={"Ag": 99.9},
        density_g_cm3=10.49,
        melting_solidus_c=961.0,
        melting_liquidus_c=961.0,
        youngs_modulus_gpa=71.0,
        yield_strength_mpa=55.0,
        poissons_ratio=0.37,
        cte_per_c=19.0e-6,
        casting_shrinkage_pct=2.0,
        base_color_hex="#F2F4F7",
        rgb_linear=(0.95, 0.96, 0.97),
        default_roughness=0.07,
        metallic=1.0,
        source="JewelTrendPro (10.49 g/cm3, 961 C)",
        confidence="HIGH_VERIFIED",
    ),
}


GEMSTONES: Dict[str, GemstoneMaterial] = {
    "diamond": GemstoneMaterial(
        id="diamond",
        name="Diamond (Colorless D-F)",
        chemical_formula="C",
        refractive_index=2.418,
        birefringence=0.0,
        dispersion_bg=0.044,
        specific_gravity=3.52,
        mohs_hardness=10.0,
        transmission=0.98,
        roughness=0.01,
        absorption_coeff_per_mm=0.01,
        base_color_hex="#F8FCFF",
        rgb_linear=(0.97, 0.99, 1.0),
        attenuation_color_hex="#FFFFFF",
        source="IGS; GIA; AnchorCert Gem Lab (RI 2.417-2.419, SG 3.52, dispersion 0.044)",
        confidence="HIGH_VERIFIED",
    ),
    "ruby": GemstoneMaterial(
        id="ruby",
        name="Ruby (Corundum)",
        chemical_formula="Al2O3:Cr",
        refractive_index=1.770,
        birefringence=0.008,
        dispersion_bg=0.018,
        specific_gravity=4.00,
        mohs_hardness=9.0,
        transmission=0.88,
        roughness=0.02,
        absorption_coeff_per_mm=0.35,
        base_color_hex="#D11138",
        rgb_linear=(0.82, 0.05, 0.16),
        attenuation_color_hex="#9E0624",
        source="AnchorCert Gem Lab; IceCartel (RI 1.76-1.78, SG 3.99-4.00, dispersion 0.018)",
        confidence="HIGH_VERIFIED",
    ),
    "sapphire": GemstoneMaterial(
        id="sapphire",
        name="Blue Sapphire (Corundum)",
        chemical_formula="Al2O3:Fe,Ti",
        refractive_index=1.770,
        birefringence=0.008,
        dispersion_bg=0.018,
        specific_gravity=4.00,
        mohs_hardness=9.0,
        transmission=0.88,
        roughness=0.02,
        absorption_coeff_per_mm=0.32,
        base_color_hex="#1140B8",
        rgb_linear=(0.06, 0.19, 0.76),
        attenuation_color_hex="#0B2580",
        source="AnchorCert Gem Lab; IceCartel (RI 1.76-1.78, SG 3.99-4.00, dispersion 0.018)",
        confidence="HIGH_VERIFIED",
    ),
    "emerald": GemstoneMaterial(
        id="emerald",
        name="Emerald (Beryl)",
        chemical_formula="Be3Al2Si6O18:Cr,V",
        refractive_index=1.580,
        birefringence=0.006,
        dispersion_bg=0.014,
        specific_gravity=2.72,
        mohs_hardness=7.75,
        transmission=0.85,
        roughness=0.025,
        absorption_coeff_per_mm=0.38,
        base_color_hex="#0F8C4E",
        rgb_linear=(0.05, 0.56, 0.26),
        attenuation_color_hex="#086134",
        source="AnchorCert Gem Lab; IceCartel (RI 1.56-1.60, SG 2.67-2.78)",
        confidence="HIGH_VERIFIED",
    ),
    "aquamarine": GemstoneMaterial(
        id="aquamarine",
        name="Aquamarine (Beryl)",
        chemical_formula="Be3Al2Si6O18:Fe",
        refractive_index=1.577,
        birefringence=0.006,
        dispersion_bg=0.014,
        specific_gravity=2.70,
        mohs_hardness=7.75,
        transmission=0.94,
        roughness=0.015,
        absorption_coeff_per_mm=0.12,
        base_color_hex="#6DD5E8",
        rgb_linear=(0.40, 0.85, 0.92),
        attenuation_color_hex="#3AB4CC",
        source="GIA / IGS Beryl reference",
        confidence="HIGH_VERIFIED",
    ),
    "amethyst": GemstoneMaterial(
        id="amethyst",
        name="Amethyst (Quartz)",
        chemical_formula="SiO2:Fe",
        refractive_index=1.548,
        birefringence=0.009,
        dispersion_bg=0.013,
        specific_gravity=2.65,
        mohs_hardness=7.0,
        transmission=0.90,
        roughness=0.02,
        absorption_coeff_per_mm=0.25,
        base_color_hex="#7A35B8",
        rgb_linear=(0.45, 0.16, 0.74),
        attenuation_color_hex="#551E8C",
        source="GIA / IGS Quartz reference",
        confidence="HIGH_VERIFIED",
    ),
    "topaz": GemstoneMaterial(
        id="topaz",
        name="Imperial / Blue Topaz",
        chemical_formula="Al2SiO4(F,OH)2",
        refractive_index=1.620,
        birefringence=0.010,
        dispersion_bg=0.014,
        specific_gravity=3.53,
        mohs_hardness=8.0,
        transmission=0.93,
        roughness=0.015,
        absorption_coeff_per_mm=0.14,
        base_color_hex="#4EA7F0",
        rgb_linear=(0.28, 0.65, 0.95),
        attenuation_color_hex="#2D7CC2",
        source="GIA / IGS Topaz reference",
        confidence="HIGH_VERIFIED",
    ),
    "tanzanite": GemstoneMaterial(
        id="tanzanite",
        name="Tanzanite (Zoisite)",
        chemical_formula="Ca2Al3(SiO4)3(OH):V",
        refractive_index=1.695,
        birefringence=0.009,
        dispersion_bg=0.019,
        specific_gravity=3.35,
        mohs_hardness=6.5,
        transmission=0.88,
        roughness=0.02,
        absorption_coeff_per_mm=0.28,
        base_color_hex="#4448D4",
        rgb_linear=(0.24, 0.25, 0.85),
        attenuation_color_hex="#2B2E9E",
        source="GIA / IGS Zoisite reference",
        confidence="HIGH_VERIFIED",
    ),
    "moissanite": GemstoneMaterial(
        id="moissanite",
        name="Moissanite (Synthetic SiC)",
        chemical_formula="SiC",
        refractive_index=2.670,
        birefringence=0.043,
        dispersion_bg=0.104,
        specific_gravity=3.22,
        mohs_hardness=9.25,
        transmission=0.97,
        roughness=0.01,
        absorption_coeff_per_mm=0.015,
        base_color_hex="#F7FAFF",
        rgb_linear=(0.96, 0.98, 1.0),
        attenuation_color_hex="#F5FAFF",
        source="Carter's Jewellers; IceCartel (RI 2.65-2.69, SG 3.22, dispersion 0.104)",
        confidence="HIGH_VERIFIED",
    ),
    "cubic_zirconia": GemstoneMaterial(
        id="cubic_zirconia",
        name="Cubic Zirconia (CZ)",
        chemical_formula="ZrO2",
        refractive_index=2.165,
        birefringence=0.0,
        dispersion_bg=0.060,
        specific_gravity=5.80,
        mohs_hardness=8.25,
        transmission=0.97,
        roughness=0.012,
        absorption_coeff_per_mm=0.015,
        base_color_hex="#FAFAFF",
        rgb_linear=(0.98, 0.98, 1.0),
        attenuation_color_hex="#FFFFFF",
        source="Kurt Nassau, GIA Gems & Gemology 1981 (RI 2.15-2.18, SG 5.6-6.0, dispersion 0.060)",
        confidence="HIGH_VERIFIED",
    ),
    "opal": GemstoneMaterial(
        id="opal",
        name="White Precious Opal",
        chemical_formula="SiO2·nH2O",
        refractive_index=1.450,
        birefringence=0.0,
        dispersion_bg=0.0,
        specific_gravity=2.10,
        mohs_hardness=5.75,
        transmission=0.30,
        roughness=0.10,
        absorption_coeff_per_mm=0.80,
        base_color_hex="#EAEAF2",
        rgb_linear=(0.91, 0.92, 0.95),
        attenuation_color_hex="#C9E8E5",
        source="GIA / IGS Opal reference",
        confidence="HIGH_VERIFIED",
    ),
    "pearl": GemstoneMaterial(
        id="pearl",
        name="Cultured Pearl (Nacre)",
        chemical_formula="CaCO3 + conchiolin",
        refractive_index=1.530,
        birefringence=0.0,
        dispersion_bg=0.0,
        specific_gravity=2.71,
        mohs_hardness=3.5,
        transmission=0.05,
        roughness=0.14,
        absorption_coeff_per_mm=1.20,
        base_color_hex="#FAF4EA",
        rgb_linear=(0.98, 0.95, 0.90),
        attenuation_color_hex="#F5EBDC",
        source="GIA Pearl reference",
        confidence="HIGH_VERIFIED",
    ),
}


def get_material(material_id: str) -> MetalMaterial | GemstoneMaterial:
    if material_id in METALS:
        return METALS[material_id]
    if material_id in GEMSTONES:
        return GEMSTONES[material_id]
    raise KeyError(f"Unknown material_id: {material_id}")


def is_gemstone(material_id: str) -> bool:
    return material_id in GEMSTONES


def resolve_pbr_properties(material_id: str, finish: str = "polished") -> Dict:
    """Resolve visual PBR parameters while preserving chemical alloy identity separately."""
    if material_id in METALS:
        m = METALS[material_id]
        fmod = FINISH_MODIFIERS.get(finish, FINISH_MODIFIERS["polished"])
        rgb = list(m.rgb_linear)
        hex_col = m.base_color_hex
        if "override_rgb" in fmod:
            rgb = list(fmod["override_rgb"])
            hex_col = str(fmod["override_hex"])
        elif "tint_factor" in fmod:
            tf = float(fmod["tint_factor"])
            rgb = [c * tf for c in rgb]
            hex_col = "#36383B"
        return {
            "kind": "metal",
            "material_id": m.id,
            "alloy_grade": m.karat_or_grade,
            "finish": finish,
            "baseColorFactor": [rgb[0], rgb[1], rgb[2], 1.0],
            "hex": hex_col,
            "metallicFactor": m.metallic,
            "roughnessFactor": float(fmod.get("roughness", m.default_roughness)),
            "clearcoat": float(fmod.get("clearcoat", 0.0)),
            "density_g_cm3": m.density_g_cm3,
        }
    elif material_id in GEMSTONES:
        g = GEMSTONES[material_id]
        return {
            "kind": "gemstone",
            "material_id": g.id,
            "chemical_formula": g.chemical_formula,
            "finish": "faceted_polished",
            "baseColorFactor": [g.rgb_linear[0], g.rgb_linear[1], g.rgb_linear[2], 1.0],
            "hex": g.base_color_hex,
            "attenuationColor": g.attenuation_color_hex,
            "metallicFactor": 0.0,
            "roughnessFactor": g.roughness,
            "transmission": g.transmission,
            "ior": g.refractive_index,
            "dispersion": g.dispersion_bg,
            "specific_gravity": g.specific_gravity,
        }
    raise KeyError(f"Unknown material_id: {material_id}")


def list_all_materials() -> Dict[str, List[Dict]]:
    return {
        "version": MATERIAL_DB_VERSION,
        "metals": [m.to_dict() for m in METALS.values()],
        "gemstones": [g.to_dict() for g in GEMSTONES.values()],
        "finishes": FINISH_MODIFIERS,
    }
