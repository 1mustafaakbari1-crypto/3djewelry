"""Verified Material & Gemstone Engineering Database (Section 10).

Explicitly separates visual surface finish from metallurgical alloy composition.
All densities, refractive indices, dispersion values, and mechanical properties
carry documented sources, confidence markers, and database version metadata.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Dict, Any, List, Optional
import math

MATERIAL_DB_VERSION = "1.0.0"


@dataclass(frozen=True)
class MetalMaterial:
    id: str
    name: str
    alloy_grade: str
    nominal_composition: str
    density_g_cm3: float
    youngs_modulus_gpa: float
    yield_strength_mpa: float
    poissons_ratio: float
    thermal_expansion_ppm_k: float
    melting_range_c: tuple[float, float]
    casting_shrinkage_linear_pct: float
    finish: str  # polished | brushed | matte | blackened | rhodium_plated
    color_hex: str
    metalness: float
    roughness: float
    clearcoat: float
    source: str
    confidence: str  # VERIFIED_LITERATURE | TYPICAL_ALLOY_RANGE
    composition_note: str

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["category"] = "metal"
        d["db_version"] = MATERIAL_DB_VERSION
        return d


@dataclass(frozen=True)
class GemstoneMaterial:
    id: str
    name: str
    mineral_species: str
    density_g_cm3: float  # Specific gravity
    ior: float  # Refractive index (average / isotropic)
    birefringence: float
    dispersion: float  # B-G Fraunhofer dispersion
    mohs_hardness: float
    color_hex: str
    attenuation_hex: str
    transmission: float
    roughness: float
    opacity: float
    source: str
    confidence: str
    optical_note: str

    @property
    def fresnel_r0(self) -> float:
        """Exact normal-incidence Fresnel reflectance R0 = ((n-1)/(n+1))^2."""
        return ((self.ior - 1.0) / (self.ior + 1.0)) ** 2

    @property
    def critical_angle_deg(self) -> float:
        """Total Internal Reflection (TIR) critical angle in air (n=1.0)."""
        if self.ior <= 1.0:
            return 90.0
        return math.degrees(math.asin(1.0 / self.ior))

    @property
    def brewster_angle_deg(self) -> float:
        """Brewster polarization angle in air."""
        return math.degrees(math.atan(self.ior))

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["category"] = "gemstone"
        d["db_version"] = MATERIAL_DB_VERSION
        d["fresnel_r0"] = round(self.fresnel_r0, 4)
        d["critical_angle_deg"] = round(self.critical_angle_deg, 2)
        d["brewster_angle_deg"] = round(self.brewster_angle_deg, 2)
        return d


METALS: Dict[str, MetalMaterial] = {
    "gold_24k_polished": MetalMaterial(
        id="gold_24k_polished",
        name="24K Pure Gold (Polished)",
        alloy_grade="Au999",
        nominal_composition="99.9% Au",
        density_g_cm3=19.32,
        youngs_modulus_gpa=79.0,
        yield_strength_mpa=40.0,
        poissons_ratio=0.42,
        thermal_expansion_ppm_k=14.2,
        melting_range_c=(1064.0, 1064.0),
        casting_shrinkage_linear_pct=1.7,
        finish="polished",
        color_hex="#FFD55A",
        metalness=1.0,
        roughness=0.10,
        clearcoat=0.15,
        source="ASM Metals Handbook / World Gold Council / Rio Grande density tables",
        confidence="VERIFIED_LITERATURE",
        composition_note="Pure gold is too soft for prong settings; verify alloy before casting.",
    ),
    "gold_22k_yellow_polished": MetalMaterial(
        id="gold_22k_yellow_polished",
        name="22K Yellow Gold (Polished)",
        alloy_grade="Au916",
        nominal_composition="91.6% Au, 5.2% Cu, 3.2% Ag (typical)",
        density_g_cm3=17.75,
        youngs_modulus_gpa=84.0,
        yield_strength_mpa=145.0,
        poissons_ratio=0.41,
        thermal_expansion_ppm_k=14.6,
        melting_range_c=(995.0, 1020.0),
        casting_shrinkage_linear_pct=1.6,
        finish="polished",
        color_hex="#F5C84C",
        metalness=1.0,
        roughness=0.12,
        clearcoat=0.12,
        source="World Gold Council Gold Alloy Data / Hoover & Strong",
        confidence="TYPICAL_ALLOY_RANGE",
        composition_note="Density varies 17.5–17.9 g/cm3 depending on Cu/Ag ratio.",
    ),
    "gold_18k_yellow_polished": MetalMaterial(
        id="gold_18k_yellow_polished",
        name="18K Yellow Gold (Polished)",
        alloy_grade="Au750-Y",
        nominal_composition="75.0% Au, 12.5% Ag, 12.5% Cu (standard yellow)",
        density_g_cm3=15.58,
        youngs_modulus_gpa=92.0,
        yield_strength_mpa=240.0,
        poissons_ratio=0.39,
        thermal_expansion_ppm_k=15.2,
        melting_range_c=(905.0, 950.0),
        casting_shrinkage_linear_pct=1.6,
        finish="polished",
        color_hex="#ECC25B",
        metalness=1.0,
        roughness=0.11,
        clearcoat=0.15,
        source="Rio Grande / Palloys / World Gold Council 18K alloy datasheet",
        confidence="VERIFIED_LITERATURE",
        composition_note="Visual yellow gold appearance does not certify exact alloy assay.",
    ),
    "gold_18k_yellow_brushed": MetalMaterial(
        id="gold_18k_yellow_brushed",
        name="18K Yellow Gold (Satin Brushed)",
        alloy_grade="Au750-Y",
        nominal_composition="75.0% Au, 12.5% Ag, 12.5% Cu",
        density_g_cm3=15.58,
        youngs_modulus_gpa=92.0,
        yield_strength_mpa=240.0,
        poissons_ratio=0.39,
        thermal_expansion_ppm_k=15.2,
        melting_range_c=(905.0, 950.0),
        casting_shrinkage_linear_pct=1.6,
        finish="brushed",
        color_hex="#E2B952",
        metalness=1.0,
        roughness=0.34,
        clearcoat=0.04,
        source="Rio Grande / Palloys 18K alloy datasheet",
        confidence="VERIFIED_LITERATURE",
        composition_note="Same alloy as 18K yellow polished; higher surface roughness.",
    ),
    "gold_18k_rose_polished": MetalMaterial(
        id="gold_18k_rose_polished",
        name="18K Rose Gold (Polished)",
        alloy_grade="Au750-R",
        nominal_composition="75.0% Au, 22.25% Cu, 2.75% Ag (5N Rose)",
        density_g_cm3=15.10,
        youngs_modulus_gpa=98.0,
        yield_strength_mpa=280.0,
        poissons_ratio=0.38,
        thermal_expansion_ppm_k=15.8,
        melting_range_c=(890.0, 925.0),
        casting_shrinkage_linear_pct=1.6,
        finish="polished",
        color_hex="#E5A287",
        metalness=1.0,
        roughness=0.12,
        clearcoat=0.14,
        source="ISO 8654 5N Rose Gold / Hoover & Strong casting alloy data",
        confidence="VERIFIED_LITERATURE",
        composition_note="Higher Cu content increases hardness and reddish warmth.",
    ),
    "gold_18k_white_polished": MetalMaterial(
        id="gold_18k_white_polished",
        name="18K White Gold — Pd Alloy (Polished)",
        alloy_grade="Au750-W-Pd",
        nominal_composition="75.0% Au, 15.0% Pd, 10.0% Ag/Cu (nickel-free Pd white)",
        density_g_cm3=15.90,
        youngs_modulus_gpa=108.0,
        yield_strength_mpa=310.0,
        poissons_ratio=0.38,
        thermal_expansion_ppm_k=13.8,
        melting_range_c=(1050.0, 1140.0),
        casting_shrinkage_linear_pct=1.65,
        finish="polished",
        color_hex="#DDDAD2",
        metalness=1.0,
        roughness=0.11,
        clearcoat=0.16,
        source="World Gold Council Pd-White Gold / Sobling & Palloys tables",
        confidence="TYPICAL_ALLOY_RANGE",
        composition_note="Ni-white 18K has lower density (~14.6-14.8 g/cm3) vs Pd-white (~15.9 g/cm3).",
    ),
    "gold_18k_white_rhodium": MetalMaterial(
        id="gold_18k_white_rhodium",
        name="18K White Gold (Rhodium Plated)",
        alloy_grade="Au750-W+Rh",
        nominal_composition="75.0% Au base + 0.5-1.0 um electroplated Rhodium",
        density_g_cm3=14.80,
        youngs_modulus_gpa=105.0,
        yield_strength_mpa=320.0,
        poissons_ratio=0.38,
        thermal_expansion_ppm_k=14.2,
        melting_range_c=(920.0, 980.0),
        casting_shrinkage_linear_pct=1.6,
        finish="rhodium_plated",
        color_hex="#ECEEF2",
        metalness=1.0,
        roughness=0.07,
        clearcoat=0.22,
        source="Sobling / Struga / Rio Grande 18KW casting density",
        confidence="VERIFIED_LITERATURE",
        composition_note="Rhodium flash improves reflectance; plating mass is negligible (<0.05%).",
    ),
    "gold_18k_green_polished": MetalMaterial(
        id="gold_18k_green_polished",
        name="18K Green Gold (Polished)",
        alloy_grade="Au750-G",
        nominal_composition="75.0% Au, 25.0% Ag (electrum-type green)",
        density_g_cm3=15.90,
        youngs_modulus_gpa=82.0,
        yield_strength_mpa=175.0,
        poissons_ratio=0.40,
        thermal_expansion_ppm_k=15.5,
        melting_range_c=(960.0, 995.0),
        casting_shrinkage_linear_pct=1.6,
        finish="polished",
        color_hex="#D9D77A",
        metalness=1.0,
        roughness=0.13,
        clearcoat=0.12,
        source="World Gold Council Colored Gold Alloys",
        confidence="TYPICAL_ALLOY_RANGE",
        composition_note="Softer than Cu-bearing yellow gold; avoid ultra-thin prongs.",
    ),
    "gold_14k_yellow_polished": MetalMaterial(
        id="gold_14k_yellow_polished",
        name="14K Yellow Gold (Polished)",
        alloy_grade="Au585-Y",
        nominal_composition="58.5% Au, 24.5% Cu, 17.0% Ag/Zn (typical)",
        density_g_cm3=13.07,
        youngs_modulus_gpa=98.0,
        yield_strength_mpa=310.0,
        poissons_ratio=0.37,
        thermal_expansion_ppm_k=15.8,
        melting_range_c=(840.0, 895.0),
        casting_shrinkage_linear_pct=1.55,
        finish="polished",
        color_hex="#E5BE63",
        metalness=1.0,
        roughness=0.12,
        clearcoat=0.14,
        source="Rio Grande / Sobling / Struga 14K casting reference",
        confidence="VERIFIED_LITERATURE",
        composition_note="Common daily-wear alloy; higher yield strength than 18K yellow.",
    ),
    "gold_14k_rose_polished": MetalMaterial(
        id="gold_14k_rose_polished",
        name="14K Rose Gold (Polished)",
        alloy_grade="Au585-R",
        nominal_composition="58.5% Au, 32.5% Cu, 9.0% Ag",
        density_g_cm3=13.10,
        youngs_modulus_gpa=102.0,
        yield_strength_mpa=330.0,
        poissons_ratio=0.36,
        thermal_expansion_ppm_k=16.2,
        melting_range_c=(850.0, 900.0),
        casting_shrinkage_linear_pct=1.55,
        finish="polished",
        color_hex="#E09A82",
        metalness=1.0,
        roughness=0.12,
        clearcoat=0.14,
        source="Sobling / Hoover & Strong 14K Rose casting data",
        confidence="VERIFIED_LITERATURE",
        composition_note="Copper-rich 14K alloy; strong prong retention.",
    ),
    "gold_14k_white_polished": MetalMaterial(
        id="gold_14k_white_polished",
        name="14K White Gold (Polished)",
        alloy_grade="Au585-W",
        nominal_composition="58.5% Au, Ni/Cu/Zn or Pd master alloy",
        density_g_cm3=12.75,
        youngs_modulus_gpa=110.0,
        yield_strength_mpa=350.0,
        poissons_ratio=0.37,
        thermal_expansion_ppm_k=14.5,
        melting_range_c=(890.0, 960.0),
        casting_shrinkage_linear_pct=1.6,
        finish="polished",
        color_hex="#E2E1DC",
        metalness=1.0,
        roughness=0.10,
        clearcoat=0.16,
        source="Sobling 14KW density table / Stuller casting alloys",
        confidence="TYPICAL_ALLOY_RANGE",
        composition_note="Usually rhodium-plated in commercial retail jewelry.",
    ),
    "gold_10k_yellow_polished": MetalMaterial(
        id="gold_10k_yellow_polished",
        name="10K Yellow Gold (Polished)",
        alloy_grade="Au417-Y",
        nominal_composition="41.7% Au, Cu/Ag/Zn balance",
        density_g_cm3=11.57,
        youngs_modulus_gpa=105.0,
        yield_strength_mpa=340.0,
        poissons_ratio=0.36,
        thermal_expansion_ppm_k=16.5,
        melting_range_c=(830.0, 885.0),
        casting_shrinkage_linear_pct=1.5,
        finish="polished",
        color_hex="#DBBA6D",
        metalness=1.0,
        roughness=0.13,
        clearcoat=0.12,
        source="Hoover & Strong 10K yellow gold datasheet",
        confidence="TYPICAL_ALLOY_RANGE",
        composition_note="Higher durability, paler yellow hue than 18K.",
    ),
    "platinum_950_polished": MetalMaterial(
        id="platinum_950_polished",
        name="Platinum 950 (Pt950/Ru Polished)",
        alloy_grade="Pt950-Ru50",
        nominal_composition="95.0% Pt, 5.0% Ru (casting & prong standard)",
        density_g_cm3=20.70,
        youngs_modulus_gpa=172.0,
        yield_strength_mpa=300.0,
        poissons_ratio=0.38,
        thermal_expansion_ppm_k=8.9,
        melting_range_c=(1780.0, 1795.0),
        casting_shrinkage_linear_pct=1.8,
        finish="polished",
        color_hex="#E4E6EB",
        metalness=1.0,
        roughness=0.10,
        clearcoat=0.18,
        source="Platinum Guild International (PGI) / Struga / Johnson Matthey Pt950-Ru",
        confidence="VERIFIED_LITERATURE",
        composition_note="Pt950/Co density is ~20.1 g/cm3; Pt950/Ru is ~20.7 g/cm3. Requires high-temp investment.",
    ),
    "platinum_950_brushed": MetalMaterial(
        id="platinum_950_brushed",
        name="Platinum 950 (Brushed Satin)",
        alloy_grade="Pt950-Ru50",
        nominal_composition="95.0% Pt, 5.0% Ru",
        density_g_cm3=20.70,
        youngs_modulus_gpa=172.0,
        yield_strength_mpa=300.0,
        poissons_ratio=0.38,
        thermal_expansion_ppm_k=8.9,
        melting_range_c=(1780.0, 1795.0),
        casting_shrinkage_linear_pct=1.8,
        finish="brushed",
        color_hex="#D7DAE0",
        metalness=1.0,
        roughness=0.36,
        clearcoat=0.04,
        source="Platinum Guild International (PGI)",
        confidence="VERIFIED_LITERATURE",
        composition_note="Satin finish platinum; same mechanical/mass properties as polished Pt950.",
    ),
    "palladium_950_polished": MetalMaterial(
        id="palladium_950_polished",
        name="Palladium 950 (Polished)",
        alloy_grade="Pd950",
        nominal_composition="95.0% Pd, 5.0% Ru/Ga",
        density_g_cm3=11.95,
        youngs_modulus_gpa=121.0,
        yield_strength_mpa=230.0,
        poissons_ratio=0.39,
        thermal_expansion_ppm_k=11.8,
        melting_range_c=(1500.0, 1555.0),
        casting_shrinkage_linear_pct=1.7,
        finish="polished",
        color_hex="#DCDFE4",
        metalness=1.0,
        roughness=0.12,
        clearcoat=0.14,
        source="Johnson Matthey / Anny's metal conversion chart",
        confidence="VERIFIED_LITERATURE",
        composition_note="Naturally white PGM metal at ~58% the weight of Platinum 950.",
    ),
    "silver_925_polished": MetalMaterial(
        id="silver_925_polished",
        name="Sterling Silver 925 (Polished)",
        alloy_grade="Ag925",
        nominal_composition="92.5% Ag, 7.5% Cu",
        density_g_cm3=10.36,
        youngs_modulus_gpa=78.0,
        yield_strength_mpa=140.0,
        poissons_ratio=0.37,
        thermal_expansion_ppm_k=19.2,
        melting_range_c=(802.0, 893.0),
        casting_shrinkage_linear_pct=1.5,
        finish="polished",
        color_hex="#EEF0F4",
        metalness=1.0,
        roughness=0.09,
        clearcoat=0.16,
        source="Rio Grande / Palloys / Morris & Watson (10.36-10.40 g/cm3)",
        confidence="VERIFIED_LITERATURE",
        composition_note="High thermal conductivity; prone to firescale without de-ox alloy.",
    ),
    "silver_999_polished": MetalMaterial(
        id="silver_999_polished",
        name="Fine Silver 999 (Polished)",
        alloy_grade="Ag999",
        nominal_composition="99.9% Ag",
        density_g_cm3=10.49,
        youngs_modulus_gpa=76.0,
        yield_strength_mpa=55.0,
        poissons_ratio=0.37,
        thermal_expansion_ppm_k=18.9,
        melting_range_c=(961.8, 961.8),
        casting_shrinkage_linear_pct=1.5,
        finish="polished",
        color_hex="#F4F6FA",
        metalness=1.0,
        roughness=0.08,
        clearcoat=0.18,
        source="ASM Metals Handbook Pure Silver",
        confidence="VERIFIED_LITERATURE",
        composition_note="Soft; suitable for bezel rims, not recommended for structural prongs.",
    ),
    "blackened_rhodium_18k": MetalMaterial(
        id="blackened_rhodium_18k",
        name="Blackened Rhodium on 18K Gold",
        alloy_grade="Au750+BlackRh",
        nominal_composition="18K gold substrate with black rhodium plating",
        density_g_cm3=15.10,
        youngs_modulus_gpa=98.0,
        yield_strength_mpa=270.0,
        poissons_ratio=0.38,
        thermal_expansion_ppm_k=15.0,
        melting_range_c=(900.0, 950.0),
        casting_shrinkage_linear_pct=1.6,
        finish="blackened",
        color_hex="#34373D",
        metalness=0.95,
        roughness=0.26,
        clearcoat=0.10,
        source="Electroplating workshop specification + Au750 base",
        confidence="TYPICAL_ALLOY_RANGE",
        composition_note="Surface finish only; base alloy must be specified on casting work order.",
    ),
}


GEMSTONES: Dict[str, GemstoneMaterial] = {
    "diamond": GemstoneMaterial(
        id="diamond",
        name="Diamond (Colorless D–F)",
        mineral_species="Carbon (Cubic, C)",
        density_g_cm3=3.52,
        ior=2.418,
        birefringence=0.0,
        dispersion=0.044,
        mohs_hardness=10.0,
        color_hex="#F7FAFF",
        attenuation_hex="#FFFFFF",
        transmission=0.96,
        roughness=0.015,
        opacity=1.0,
        source="GIA Gemological Reference / Global Gemology RI Chart",
        confidence="VERIFIED_LITERATURE",
        optical_note="Isotropic, high TIR (24.4 deg critical angle). WebGL PBR approximates dispersion.",
    ),
    "moissanite": GemstoneMaterial(
        id="moissanite",
        name="Moissanite (Synthetic SiC)",
        mineral_species="Silicon Carbide (Hexagonal, 6H-SiC)",
        density_g_cm3=3.22,
        ior=2.670,
        birefringence=0.043,
        dispersion=0.104,
        mohs_hardness=9.25,
        color_hex="#F5FBFF",
        attenuation_hex="#FCFEFF",
        transmission=0.95,
        roughness=0.015,
        opacity=1.0,
        source="GIA / Global Gemology RI Chart (2.650-2.690)",
        confidence="VERIFIED_LITERATURE",
        optical_note="Doubly refractive with 2.36x dispersion of diamond.",
    ),
    "ruby": GemstoneMaterial(
        id="ruby",
        name="Ruby (Corundum)",
        mineral_species="Corundum (Al2O3:Cr)",
        density_g_cm3=4.00,
        ior=1.770,
        birefringence=0.008,
        dispersion=0.018,
        mohs_hardness=9.0,
        color_hex="#C8143B",
        attenuation_hex="#9E0B2C",
        transmission=0.82,
        roughness=0.025,
        opacity=1.0,
        source="GIA Corundum Reference (RI 1.762-1.778, SG 3.97-4.05)",
        confidence="VERIFIED_LITERATURE",
        optical_note="Strong red bodycolor with chromium UV fluorescence.",
    ),
    "sapphire": GemstoneMaterial(
        id="sapphire",
        name="Blue Sapphire (Corundum)",
        mineral_species="Corundum (Al2O3:Fe,Ti)",
        density_g_cm3=4.00,
        ior=1.770,
        birefringence=0.008,
        dispersion=0.018,
        mohs_hardness=9.0,
        color_hex="#1342A8",
        attenuation_hex="#0B2A73",
        transmission=0.80,
        roughness=0.025,
        opacity=1.0,
        source="GIA Corundum Reference (RI 1.762-1.778, SG 3.95-4.03)",
        confidence="VERIFIED_LITERATURE",
        optical_note="Pleochroic blue corundum.",
    ),
    "emerald": GemstoneMaterial(
        id="emerald",
        name="Emerald (Beryl)",
        mineral_species="Beryl (Be3Al2Si6O18:Cr,V)",
        density_g_cm3=2.72,
        ior=1.580,
        birefringence=0.006,
        dispersion=0.014,
        mohs_hardness=7.5,
        color_hex="#0E8C54",
        attenuation_hex="#066138",
        transmission=0.76,
        roughness=0.035,
        opacity=1.0,
        source="GIA Beryl Reference (RI 1.56-1.60, SG 2.67-2.78)",
        confidence="VERIFIED_LITERATURE",
        optical_note="Lower toughness; emerald cut with chamfered corners reduces setting fracture risk.",
    ),
    "aquamarine": GemstoneMaterial(
        id="aquamarine",
        name="Aquamarine (Beryl)",
        mineral_species="Beryl (Be3Al2Si6O18:Fe)",
        density_g_cm3=2.70,
        ior=1.577,
        birefringence=0.006,
        dispersion=0.014,
        mohs_hardness=7.5,
        color_hex="#73D4E3",
        attenuation_hex="#4FB8C9",
        transmission=0.88,
        roughness=0.025,
        opacity=1.0,
        source="GIA Beryl Reference",
        confidence="VERIFIED_LITERATURE",
        optical_note="High clarity pale blue-green beryl.",
    ),
    "amethyst": GemstoneMaterial(
        id="amethyst",
        name="Amethyst (Quartz)",
        mineral_species="Quartz (SiO2:Fe)",
        density_g_cm3=2.66,
        ior=1.548,
        birefringence=0.009,
        dispersion=0.013,
        mohs_hardness=7.0,
        color_hex="#7A36B5",
        attenuation_hex="#541F82",
        transmission=0.84,
        roughness=0.03,
        opacity=1.0,
        source="GIA Quartz Reference",
        confidence="VERIFIED_LITERATURE",
        optical_note="Violet macrocrystalline quartz.",
    ),
    "topaz": GemstoneMaterial(
        id="topaz",
        name="Imperial / Blue Topaz",
        mineral_species="Topaz (Al2SiO4(F,OH)2)",
        density_g_cm3=3.53,
        ior=1.620,
        birefringence=0.010,
        dispersion=0.014,
        mohs_hardness=8.0,
        color_hex="#33A3E0",
        attenuation_hex="#1E7FB8",
        transmission=0.88,
        roughness=0.025,
        opacity=1.0,
        source="GIA Topaz Reference (RI 1.609-1.643, SG 3.49-3.57)",
        confidence="VERIFIED_LITERATURE",
        optical_note="Basal cleavage requires careful prong seating pressure.",
    ),
    "tanzanite": GemstoneMaterial(
        id="tanzanite",
        name="Tanzanite (Zoisite)",
        mineral_species="Zoisite (Ca2Al3(SiO4)3(OH):V)",
        density_g_cm3=3.35,
        ior=1.695,
        birefringence=0.009,
        dispersion=0.019,
        mohs_hardness=6.5,
        color_hex="#3E44B8",
        attenuation_hex="#262B8A",
        transmission=0.80,
        roughness=0.03,
        opacity=1.0,
        source="GIA Tanzanite Reference (RI 1.691-1.700, SG 3.35)",
        confidence="VERIFIED_LITERATURE",
        optical_note="Trichroic violet-blue; protect with gallery or bezel for ring wear.",
    ),
    "cubic_zirconia": GemstoneMaterial(
        id="cubic_zirconia",
        name="Cubic Zirconia (CZ)",
        mineral_species="Zirconium Dioxide (ZrO2, cubic)",
        density_g_cm3=5.80,
        ior=2.150,
        birefringence=0.0,
        dispersion=0.060,
        mohs_hardness=8.5,
        color_hex="#F7F9FF",
        attenuation_hex="#FFFFFF",
        transmission=0.94,
        roughness=0.02,
        opacity=1.0,
        source="GIA Synthetic Simulant Reference (RI 2.15, SG 5.6-6.0)",
        confidence="VERIFIED_LITERATURE",
        optical_note="Heavier than diamond (1.65x mass for identical diameter).",
    ),
    "opal": GemstoneMaterial(
        id="opal",
        name="White Opal (Play-of-Color)",
        mineral_species="Hydrated Amorphous Silica (SiO2·nH2O)",
        density_g_cm3=2.10,
        ior=1.450,
        birefringence=0.0,
        dispersion=0.0,
        mohs_hardness=5.5,
        color_hex="#E8F2F7",
        attenuation_hex="#C4E6F0",
        transmission=0.25,
        roughness=0.14,
        opacity=0.96,
        source="GIA Opal Reference (RI 1.44-1.46, SG 1.98-2.20)",
        confidence="VERIFIED_LITERATURE",
        optical_note="Translucent/opaque cabochon; iridescent play-of-color approximated via PBR iridescence.",
    ),
    "pearl": GemstoneMaterial(
        id="pearl",
        name="Akoya Cultured Pearl",
        mineral_species="Biogenic Aragonite (CaCO3) + Conchiolin",
        density_g_cm3=2.72,
        ior=1.530,
        birefringence=0.156,
        dispersion=0.0,
        mohs_hardness=3.0,
        color_hex="#FAF4EC",
        attenuation_hex="#F2E6D8",
        transmission=0.0,
        roughness=0.16,
        opacity=1.0,
        source="GIA Pearl Reference (SG 2.68-2.78)",
        confidence="VERIFIED_LITERATURE",
        optical_note="Opaque nacreous luster; must be peg-set after casting/polishing.",
    ),
}

SUPPORTED_CUTS: List[str] = [
    "round_brilliant",
    "princess",
    "emerald_cut",
    "oval",
    "pear",
    "marquise",
    "cushion",
    "radiant",
    "asscher",
    "heart",
    "baguette",
    "cabochon",
]


def get_material(material_id: str) -> MetalMaterial | GemstoneMaterial:
    if material_id in METALS:
        return METALS[material_id]
    if material_id in GEMSTONES:
        return GEMSTONES[material_id]
    raise KeyError(f"Unknown material_id '{material_id}'.")


def is_gemstone(material_id: str) -> bool:
    return material_id in GEMSTONES


def list_materials() -> Dict[str, Any]:
    return {
        "db_version": MATERIAL_DB_VERSION,
        "metals": [m.to_dict() for m in METALS.values()],
        "gemstones": [g.to_dict() for g in GEMSTONES.values()],
        "supported_cuts": SUPPORTED_CUTS,
        "disclaimer": (
            "Visual color/finish is independent of alloy assay. Densities and mechanical "
            "properties reflect documented nominal compositions and must be verified "
            "against supplier alloy datasheets prior to production casting."
        ),
    }
