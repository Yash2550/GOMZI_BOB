"""
Parametric 3D Packaging Catalogue & Physical Dimension Calculator for GOMZI BOB PRO.
Combines verified supplier container dimensions with density-aware volume/headspace
calculations across Whey Protein, Creatine, Pre-Workout, BCAA/EAA, Mass Gainer,
Capsules/Tablets, Liquid Bottles, Pouches, Sachets, and Custom Dimensions.
"""
from __future__ import annotations

import json
import math
import os
from typing import Any, Dict, List, Optional


PRODUCT_BULK_DENSITY_G_PER_ML = {
    "whey": 0.42,
    "whey_isolate": 0.40,
    "hydrolyzed_whey": 0.39,
    "plant_protein": 0.45,
    "creatine": 0.68,
    "preworkout": 0.58,
    "bcaa": 0.48,
    "eaa": 0.48,
    "mass_gainer": 0.52,
    "collagen": 0.44,
    "electrolytes": 0.65,
    "glutamine": 0.62,
    "super_greens": 0.46,
}

# Published commercial container candidates (used to validate 250g fill vs headspace)
MANUFACTURER_250G_CANDIDATES: List[Dict[str, Any]] = [
    {"id": "cand_280ml_85x65", "overflow_ml": 280, "dia": 85, "h": 65, "neck_dia": 76, "cap_dia": 81, "cap_h": 13, "shoulder_h": 7, "style": "short_wide_jar", "variant": "Short Wide Jar", "source": "KeDa 280ml PET Wide-Mouth (height excl. ~13mm closure)", "suitable_for_250g": ["tapped_creatine_sample"]},
    {"id": "cand_350ml_85x80", "overflow_ml": 350, "dia": 85, "h": 80, "neck_dia": 76, "cap_dia": 81, "cap_h": 14, "shoulder_h": 8, "style": "compact_preworkout", "variant": "Compact Wide-Mouth Jar", "source": "KeDa 350ml PET Wide-Mouth (85mm opening)", "suitable_for_250g": ["tapped_creatine"]},
    {"id": "cand_360ml_94x76", "overflow_ml": 360, "dia": 94, "h": 76, "neck_dia": 84, "cap_dia": 89, "cap_h": 14, "shoulder_h": 8, "style": "short_wide_jar", "variant": "Short Wide Jar", "source": "KeDa 360ml Short Wide Tub (MuscleBlaze 250g Creatine class)", "suitable_for_250g": ["creatine"]},
    {"id": "cand_500ml_94x87", "overflow_ml": 500, "dia": 94, "h": 87, "neck_dia": 82, "cap_dia": 87, "cap_h": 15, "shoulder_h": 9, "style": "compact_preworkout", "variant": "Compact Wide-Mouth Jar", "source": "KeDa 500ml Compact Pre-Workout Tub (Ignitor 250g Pre-Workout class)", "suitable_for_250g": ["preworkout", "creatine"]},
    {"id": "cand_500ml_105x107", "overflow_ml": 500, "dia": 105, "h": 107, "neck_dia": 92, "cap_dia": 98, "cap_h": 17, "shoulder_h": 11, "style": "original_gomzi_tub", "variant": "Original GOMZI Jar", "source": "KeDa 500ml PET Tub (105mm opening, GOMZI 250g Wide Tub)", "suitable_for_250g": ["preworkout", "bcaa", "eaa"]},
    {"id": "cand_550ml_85x120", "overflow_ml": 550, "dia": 85, "h": 120, "neck_dia": 73, "cap_dia": 78, "cap_h": 17, "shoulder_h": 13, "style": "medium_tall_jar", "variant": "Medium Tall Jar", "source": "KeDa/Sangam 550ml Medium Tall Jar", "suitable_for_250g": ["collagen", "whey"]},
]

# Representative manufacturer-referenced & density-estimated jar profiles (canonical unit: mm / ml)
SUPPLIER_JAR_PROFILES: List[Dict[str, Any]] = [
    {"id": "p_25g", "capacity": "25 g", "grams": 25, "dia": 48, "h": 58, "overflow_ml": 85, "shoulder_h": 7, "neck_dia": 42, "cap_dia": 45, "cap_h": 12, "style": "short_wide_jar", "cap_style": "short_ribbed", "manufacturer_ref": "Density-estimated mini compact", "spec": "estimated"},
    {"id": "p_50g", "capacity": "50 g", "grams": 50, "dia": 58, "h": 68, "overflow_ml": 145, "shoulder_h": 8, "neck_dia": 50, "cap_dia": 54, "cap_h": 13, "style": "compact_preworkout", "cap_style": "short_ribbed", "manufacturer_ref": "Density-estimated compact", "spec": "estimated"},
    {"id": "p_75g", "capacity": "75 g", "grams": 75, "dia": 64, "h": 74, "overflow_ml": 195, "shoulder_h": 8, "neck_dia": 56, "cap_dia": 60, "cap_h": 13, "style": "compact_preworkout", "cap_style": "short_ribbed", "manufacturer_ref": "KeDa 200ml compact class", "spec": "estimated"},
    {"id": "p_100g", "capacity": "100 g", "grams": 100, "dia": 70, "h": 80, "overflow_ml": 240, "shoulder_h": 9, "neck_dia": 61, "cap_dia": 65, "cap_h": 14, "style": "compact_preworkout", "cap_style": "tamper_evident", "manufacturer_ref": "Parekhplast/KeDa compact jar (Probiotica 100g Creatine class)", "spec": "supplier_catalog"},
    {"id": "p_125g", "capacity": "125 g", "grams": 125, "dia": 74, "h": 84, "overflow_ml": 280, "shoulder_h": 9, "neck_dia": 64, "cap_dia": 69, "cap_h": 14, "style": "compact_preworkout", "cap_style": "ribbed_screw", "manufacturer_ref": "KeDa 280ml HDPE 78x83mm class", "spec": "supplier_catalog"},
    {"id": "p_150g", "capacity": "150 g", "grams": 150, "dia": 78, "h": 88, "overflow_ml": 340, "shoulder_h": 10, "neck_dia": 68, "cap_dia": 73, "cap_h": 15, "style": "compact_preworkout", "cap_style": "ribbed_screw", "manufacturer_ref": "KeDa 350ml compact pre-workout", "spec": "estimated"},
    {"id": "p_175g", "capacity": "175 g", "grams": 175, "dia": 82, "h": 90, "overflow_ml": 370, "shoulder_h": 10, "neck_dia": 72, "cap_dia": 77, "cap_h": 15, "style": "compact_preworkout", "cap_style": "wide_mouth", "manufacturer_ref": "KeDa 350ml wide-mouth class", "spec": "estimated"},
    {"id": "p_195g", "capacity": "195 g", "grams": 195, "dia": 86, "h": 92, "overflow_ml": 420, "shoulder_h": 10, "neck_dia": 75, "cap_dia": 80, "cap_h": 15, "style": "compact_preworkout", "cap_style": "wide_mouth", "manufacturer_ref": "Commercial 195g Pre-Workout Tub", "spec": "supplier_catalog"},
    {"id": "p_200g", "capacity": "200 g", "grams": 200, "dia": 88, "h": 94, "overflow_ml": 450, "shoulder_h": 10, "neck_dia": 77, "cap_dia": 82, "cap_h": 15, "style": "compact_preworkout", "cap_style": "wide_mouth", "manufacturer_ref": "Commercial 200g Pre-Workout Tub", "spec": "supplier_catalog"},
    {"id": "p_205g", "capacity": "205 g", "grams": 205, "dia": 92, "h": 98, "overflow_ml": 500, "shoulder_h": 10, "neck_dia": 81, "cap_dia": 86, "cap_h": 15, "style": "compact_preworkout", "cap_style": "wide_mouth", "manufacturer_ref": "GOMZI/KeDa 500ml Pre-Workout Tub", "spec": "supplier_catalog"},
    {"id": "p_225g", "capacity": "225 g", "grams": 225, "dia": 94, "h": 104, "overflow_ml": 550, "shoulder_h": 11, "neck_dia": 82, "cap_dia": 87, "cap_h": 16, "style": "compact_preworkout", "cap_style": "wide_mouth", "manufacturer_ref": "KeDa 550ml Pre-Workout class", "spec": "estimated"},
    # Product-specific 250g commercial jar profiles (NOT one generic cylinder)
    {"id": "250g", "preset_id": "jar_250g", "name": "250 g Pre-Workout (Compact Wide-Mouth)", "capacity": "250 g", "product_type": "preworkout", "grams": 250, "dia": 94, "h": 87, "overflow_ml": 500, "shoulder_h": 9, "neck_dia": 82, "cap_dia": 87, "cap_h": 15, "style": "compact_preworkout", "cap_style": "wide_mouth", "variant_label": "Compact Wide-Mouth Jar", "manufacturer_ref": "KeDa 500ml 94x87mm / Ignitor 250g Pre-Workout", "spec": "supplier_catalog"},
    {"id": "250g_creatine", "preset_id": "jar_250g_creatine", "name": "250 g Creatine (Short Wide Tub)", "capacity": "250 g (Creatine)", "product_type": "creatine", "grams": 250, "dia": 94, "h": 76, "overflow_ml": 420, "shoulder_h": 8, "neck_dia": 84, "cap_dia": 89, "cap_h": 14, "style": "short_wide_jar", "cap_style": "wide_mouth", "variant_label": "Short Wide Jar", "manufacturer_ref": "KeDa 360ml-420ml 94x76mm / MuscleBlaze 250g Creatine", "spec": "supplier_catalog"},
    {"id": "250g_bcaa", "preset_id": "jar_250g_bcaa", "name": "250 g BCAA (Original GOMZI Tub)", "capacity": "250 g (BCAA)", "product_type": "bcaa", "grams": 250, "dia": 105, "h": 107, "overflow_ml": 620, "shoulder_h": 11, "neck_dia": 92, "cap_dia": 98, "cap_h": 17, "style": "original_gomzi_tub", "cap_style": "wide_mouth", "variant_label": "Original GOMZI Jar", "manufacturer_ref": "KeDa 500ml PET Tub 105x107mm / GOMZI 250g BCAA", "spec": "supplier_catalog"},
    {"id": "250g_eaa", "preset_id": "jar_250g_eaa", "name": "250 g EAA (Original GOMZI Tub)", "capacity": "250 g (EAA)", "product_type": "eaa", "grams": 250, "dia": 105, "h": 107, "overflow_ml": 620, "shoulder_h": 11, "neck_dia": 92, "cap_dia": 98, "cap_h": 17, "style": "original_gomzi_tub", "cap_style": "wide_mouth", "variant_label": "Original GOMZI Jar", "manufacturer_ref": "KeDa 500ml PET Tub 105x107mm / Shared 0.48g/ml density w/ BCAA", "spec": "supplier_catalog"},
    {"id": "250g_mass_gainer", "preset_id": "jar_250g_mass_gainer", "name": "250 g Mass Gainer (Standard Tub)", "capacity": "250 g (Mass Gainer)", "product_type": "mass_gainer", "grams": 250, "dia": 98, "h": 108, "overflow_ml": 620, "shoulder_h": 13, "neck_dia": 82, "cap_dia": 88, "cap_h": 18, "style": "broad_shoulder", "cap_style": "wide_mouth", "variant_label": "Standard Supplement Jar", "manufacturer_ref": "Sangam/CHK 620ml Supplement Jar", "spec": "supplier_catalog"},
    {"id": "250g_collagen", "preset_id": "jar_250g_collagen", "name": "250 g Collagen (Medium Tall Jar)", "capacity": "250 g (Collagen)", "product_type": "collagen", "grams": 250, "dia": 85, "h": 120, "overflow_ml": 580, "shoulder_h": 13, "neck_dia": 73, "cap_dia": 78, "cap_h": 17, "style": "medium_tall_jar", "cap_style": "wide_mouth", "variant_label": "Medium Tall Jar", "manufacturer_ref": "KeDa 550ml 85x120mm / Collagen Jar", "spec": "supplier_catalog"},
    {"id": "250g_whey", "preset_id": "jar_250g_whey", "name": "250 g Whey Protein (Medium Tall)", "capacity": "250 g (Whey Protein)", "product_type": "whey", "grams": 250, "dia": 94, "h": 126, "overflow_ml": 750, "shoulder_h": 15, "neck_dia": 78, "cap_dia": 84, "cap_h": 19, "style": "medium_tall_jar", "cap_style": "wide_mouth", "variant_label": "Medium Tall Jar", "manufacturer_ref": "CHK/Sangam 750ml 250g Whey Protein Jar", "spec": "supplier_catalog"},
    {"id": "250g_whey_isolate", "preset_id": "jar_250g_whey_isolate", "name": "250 g Whey Isolate (Medium Tall)", "capacity": "250 g (Whey Isolate)", "product_type": "whey_isolate", "grams": 250, "dia": 96, "h": 132, "overflow_ml": 800, "shoulder_h": 16, "neck_dia": 80, "cap_dia": 86, "cap_h": 20, "style": "medium_tall_jar", "cap_style": "wide_mouth", "variant_label": "Medium Tall Jar", "manufacturer_ref": "Density-validated 800ml Whey Isolate Jar", "spec": "estimated"},
    {"id": "p_275g", "capacity": "275 g", "grams": 275, "dia": 96, "h": 112, "overflow_ml": 680, "shoulder_h": 12, "neck_dia": 83, "cap_dia": 88, "cap_h": 17, "style": "compact_preworkout", "cap_style": "wide_mouth", "manufacturer_ref": "Sangam/KeDa 680ml Pre-Workout Tub", "spec": "estimated"},
    {"id": "p_300g", "capacity": "300 g", "product_type": "preworkout", "grams": 300, "dia": 98, "h": 124, "overflow_ml": 780, "shoulder_h": 13, "neck_dia": 85, "cap_dia": 90, "cap_h": 18, "style": "short_wide_tub", "cap_style": "wide_mouth", "variant_label": "Pre-Workout Wide Tub", "manufacturer_ref": "Sangam 780ml Pre-Workout Tub (GAT Nitraflex 300g class)", "spec": "supplier_catalog"},
    {"id": "300g_creatine", "preset_id": "jar_300g_creatine", "name": "300 g Creatine (Compact Wide Tub)", "capacity": "300 g (Creatine)", "product_type": "creatine", "grams": 300, "dia": 94, "h": 102, "overflow_ml": 565, "shoulder_h": 10, "neck_dia": 83, "cap_dia": 88, "cap_h": 16, "style": "short_wide_jar", "cap_style": "tamper_evident", "variant_label": "Standard Creatine Jar", "manufacturer_ref": "KeDa 560ml 300g Creatine Wide-Mouth Jar", "spec": "supplier_catalog"},
    {"id": "p_350g", "capacity": "350 g", "grams": 350, "dia": 102, "h": 132, "overflow_ml": 900, "shoulder_h": 14, "neck_dia": 87, "cap_dia": 92, "cap_h": 19, "style": "short_wide_tub", "cap_style": "wide_mouth", "manufacturer_ref": "KeDa 1000ml class", "spec": "estimated"},
    {"id": "p_400g", "capacity": "400 g", "grams": 400, "dia": 104, "h": 140, "overflow_ml": 980, "shoulder_h": 15, "neck_dia": 88, "cap_dia": 94, "cap_h": 20, "style": "broad_shoulder", "cap_style": "wide_mouth", "manufacturer_ref": "Density-estimated 980ml jar", "spec": "estimated"},
    {"id": "p_450g", "capacity": "450 g", "grams": 450, "dia": 106, "h": 146, "overflow_ml": 1060, "shoulder_h": 16, "neck_dia": 90, "cap_dia": 96, "cap_h": 21, "style": "broad_shoulder", "cap_style": "wide_mouth", "manufacturer_ref": "Density-estimated 1060ml jar", "spec": "estimated"},
    {"id": "p_500g", "capacity": "500 g", "product_type": "whey", "grams": 500, "dia": 108, "h": 152, "overflow_ml": 1150, "shoulder_h": 17, "neck_dia": 92, "cap_dia": 98, "cap_h": 22, "style": "broad_shoulder", "cap_style": "wide_mouth", "manufacturer_ref": "Sangam Plastic 500g HDPE Jar", "spec": "supplier_catalog"},
    {"id": "500g_creatine", "preset_id": "jar_500g_creatine", "name": "500 g Creatine (Wide Tub)", "capacity": "500 g (Creatine)", "product_type": "creatine", "grams": 500, "dia": 102, "h": 136, "overflow_ml": 950, "shoulder_h": 13, "neck_dia": 89, "cap_dia": 94, "cap_h": 19, "style": "compact_preworkout", "cap_style": "tamper_evident", "variant_label": "Medium Creatine Jar", "manufacturer_ref": "KeDa 950ml 500g Creatine Wide-Mouth Tub", "spec": "supplier_catalog"},
    {"id": "500g_bcaa", "preset_id": "jar_500g_bcaa", "name": "500 g BCAA (Wide Supplement Tub)", "capacity": "500 g (BCAA)", "product_type": "bcaa", "grams": 500, "dia": 112, "h": 154, "overflow_ml": 1340, "shoulder_h": 16, "neck_dia": 96, "cap_dia": 102, "cap_h": 22, "style": "short_wide_tub", "cap_style": "wide_mouth", "variant_label": "500g BCAA Wide Tub", "manufacturer_ref": "Commercial 500g BCAA Pure Powder Tub (1340ml)", "spec": "supplier_catalog"},
    {"id": "p_600g", "capacity": "600 g", "grams": 600, "dia": 114, "h": 160, "overflow_ml": 1350, "shoulder_h": 18, "neck_dia": 95, "cap_dia": 101, "cap_h": 23, "style": "short_wide_tub", "cap_style": "wide_mouth", "manufacturer_ref": "Density-estimated 1350ml tub", "spec": "estimated"},
    {"id": "p_750g", "capacity": "750 g", "grams": 750, "dia": 122, "h": 166, "overflow_ml": 1525, "shoulder_h": 19, "neck_dia": 102, "cap_dia": 108, "cap_h": 24, "style": "short_wide_tub", "cap_style": "wide_mouth", "manufacturer_ref": "Sangam 1525ml Pot-Type Tub", "spec": "supplier_catalog"},
    {"id": "p_1kg", "capacity": "1 kg", "grams": 1000, "dia": 138, "h": 208, "overflow_ml": 2850, "shoulder_h": 24, "neck_dia": 112, "cap_dia": 119, "cap_h": 27, "style": "broad_shoulder", "cap_style": "wide_mouth", "manufacturer_ref": "Parekhplast/CHK 1kg Whey Tub", "spec": "supplier_catalog"},
    {"id": "p_1_25kg", "capacity": "1.25 kg", "grams": 1250, "dia": 112, "h": 199, "overflow_ml": 1680, "shoulder_h": 22, "neck_dia": 92, "cap_dia": 98, "cap_h": 25, "style": "tall_cylindrical", "cap_style": "ribbed_screw", "manufacturer_ref": "Parekhplast 1680ml Tall Jar", "spec": "supplier_catalog"},
    {"id": "p_1_5kg", "capacity": "1.5 kg", "grams": 1500, "dia": 146, "h": 228, "overflow_ml": 3450, "shoulder_h": 26, "neck_dia": 116, "cap_dia": 123, "cap_h": 28, "style": "broad_shoulder", "cap_style": "wide_mouth", "manufacturer_ref": "Density-estimated 3.45L jar", "spec": "estimated"},
    {"id": "p_2kg", "capacity": "2 kg", "grams": 2000, "dia": 148, "h": 250, "overflow_ml": 3600, "shoulder_h": 28, "neck_dia": 118, "cap_dia": 125, "cap_h": 29, "style": "tall_cylindrical", "cap_style": "wide_mouth", "manufacturer_ref": "Sangam 3600ml 2kg Jar", "spec": "supplier_catalog"},
    {"id": "p_2_5kg", "capacity": "2.5 kg", "grams": 2500, "dia": 168, "h": 274, "overflow_ml": 5100, "shoulder_h": 30, "neck_dia": 122, "cap_dia": 130, "cap_h": 31, "style": "broad_shoulder", "cap_style": "wide_mouth", "manufacturer_ref": "Density-estimated 5.1L tub", "spec": "estimated"},
    {"id": "p_3kg", "capacity": "3 kg", "grams": 3000, "dia": 186, "h": 292, "overflow_ml": 6600, "shoulder_h": 32, "neck_dia": 126, "cap_dia": 134, "cap_h": 32, "style": "broad_shoulder", "cap_style": "wide_mouth", "manufacturer_ref": "Density-estimated 6.6L tub", "spec": "estimated"},
    {"id": "p_4kg", "capacity": "4 kg", "grams": 4000, "dia": 204, "h": 242, "overflow_ml": 6850, "shoulder_h": 30, "neck_dia": 128, "cap_dia": 136, "cap_h": 33, "style": "handle_jar", "cap_style": "wide_mouth", "manufacturer_ref": "Sangam/CHK 4kg Handle Jar", "spec": "supplier_catalog"},
    {"id": "p_5kg", "capacity": "5 kg", "grams": 5000, "dia": 206, "h": 260, "overflow_ml": 7150, "shoulder_h": 32, "neck_dia": 132, "cap_dia": 140, "cap_h": 34, "style": "handle_jar", "cap_style": "wide_mouth", "manufacturer_ref": "Sangam 7150ml 5kg Handle Jar", "spec": "supplier_catalog"},
    {"id": "p_6kg", "capacity": "6 kg", "grams": 6000, "dia": 224, "h": 316, "overflow_ml": 10200, "shoulder_h": 35, "neck_dia": 136, "cap_dia": 144, "cap_h": 35, "style": "handle_jar", "cap_style": "wide_mouth", "manufacturer_ref": "Density-estimated 10.2L bulk handle tub", "spec": "estimated"},
]


def resolve_container_for_product(product_type: str, net_grams: float, fill_fraction: float = 0.78) -> Dict[str, Any]:
    """Resolves the smallest jar profile meeting density-aware internal volume requirements."""
    ptype = str(product_type or "whey").strip().lower()
    density = PRODUCT_BULK_DENSITY_G_PER_ML.get(ptype, 0.45)
    product_vol_ml = float(net_grams) / max(0.15, density)
    req_vol_ml = product_vol_ml / max(0.35, min(0.95, float(fill_fraction)))
    # Prefer exact product-specific profile when net weight matches (e.g., 250g Creatine vs 250g Whey)
    exact_prod = next(
        (c for c in SUPPLIER_JAR_PROFILES if int(c.get("grams", 0)) == int(round(float(net_grams))) and c.get("product_type") == ptype),
        None,
    )
    if exact_prod is not None:
        chosen = exact_prod
    else:
        candidates = sorted(SUPPLIER_JAR_PROFILES, key=lambda x: x["overflow_ml"])
        chosen = next((c for c in candidates if c["overflow_ml"] >= req_vol_ml), candidates[-1])
    return {
        "product_type": ptype,
        "net_grams": net_grams,
        "bulk_density_g_per_ml": density,
        "product_volume_ml": round(product_vol_ml, 1),
        "required_container_ml": round(req_vol_ml, 1),
        "recommended_profile": chosen,
    }


# Representative flexible packaging profiles (mm) — supplier-referenced & density-estimated
SUPPLIER_POUCH_PROFILES: List[Dict[str, Any]] = [
    # Stand-up Doypack Pouches (50g - 5kg)
    {"id": "pouch_50g", "name": "50 g Stand-up Zipper Pouch", "capacity": "50 g", "grams": 50, "w": 100, "h": 150, "depth": 50, "top_seal_mm": 12, "zipper_mm": 10, "side_seal_mm": 5, "bottom_gusset_mm": 25, "zipper": True, "style": "standup_zipper", "spec": "supplier_catalog"},
    {"id": "pouch_100g", "name": "100 g Stand-up Zipper Pouch", "capacity": "100 g", "grams": 100, "w": 115, "h": 180, "depth": 60, "top_seal_mm": 14, "zipper_mm": 11, "side_seal_mm": 6, "bottom_gusset_mm": 30, "zipper": True, "style": "standup_zipper", "spec": "supplier_catalog"},
    {"id": "pouch_150g", "name": "150 g Stand-up Zipper Pouch", "capacity": "150 g", "grams": 150, "w": 125, "h": 195, "depth": 65, "top_seal_mm": 14, "zipper_mm": 11, "side_seal_mm": 6, "bottom_gusset_mm": 32, "zipper": True, "style": "standup_zipper", "spec": "estimated"},
    {"id": "pouch_250g", "name": "250 g Stand-up Zipper Pouch", "capacity": "250 g", "grams": 250, "w": 140, "h": 210, "depth": 75, "top_seal_mm": 15, "zipper_mm": 12, "side_seal_mm": 7, "bottom_gusset_mm": 38, "zipper": True, "style": "standup_zipper", "spec": "supplier_catalog"},
    {"id": "pouch_500g", "name": "500 g Stand-up Pouch", "capacity": "500 g", "grams": 500, "w": 165, "h": 245, "depth": 85, "top_seal_mm": 16, "zipper_mm": 12, "side_seal_mm": 7, "bottom_gusset_mm": 42, "zipper": True, "style": "standup_zipper", "spec": "supplier_catalog"},
    {"id": "pouch_750g", "name": "750 g Stand-up Pouch", "capacity": "750 g", "grams": 750, "w": 180, "h": 270, "depth": 95, "top_seal_mm": 16, "zipper_mm": 12, "side_seal_mm": 8, "bottom_gusset_mm": 48, "zipper": True, "style": "standup_zipper", "spec": "estimated"},
    {"id": "pouch_1kg", "name": "1 kg Protein Refill Pouch", "capacity": "1 kg", "grams": 1000, "w": 200, "h": 300, "depth": 105, "top_seal_mm": 18, "zipper_mm": 14, "side_seal_mm": 8, "bottom_gusset_mm": 52, "zipper": True, "style": "standup_zipper", "spec": "supplier_catalog"},
    {"id": "pouch_1_5kg", "name": "1.5 kg Stand-up Pouch", "capacity": "1.5 kg", "grams": 1500, "w": 220, "h": 325, "depth": 115, "top_seal_mm": 18, "zipper_mm": 14, "side_seal_mm": 9, "bottom_gusset_mm": 56, "zipper": True, "style": "standup_zipper", "spec": "estimated"},
    {"id": "pouch_2kg", "name": "2 kg Stand-up Pouch", "capacity": "2 kg", "grams": 2000, "w": 245, "h": 350, "depth": 125, "top_seal_mm": 20, "zipper_mm": 14, "side_seal_mm": 10, "bottom_gusset_mm": 62, "zipper": True, "style": "standup_zipper", "spec": "supplier_catalog"},
    {"id": "pouch_2_5kg", "name": "2.5 kg Stand-up Pouch", "capacity": "2.5 kg", "grams": 2500, "w": 265, "h": 370, "depth": 135, "top_seal_mm": 20, "zipper_mm": 14, "side_seal_mm": 10, "bottom_gusset_mm": 66, "zipper": True, "style": "standup_zipper", "spec": "estimated"},
    {"id": "pouch_3kg", "name": "3 kg Stand-up Pouch", "capacity": "3 kg", "grams": 3000, "w": 285, "h": 395, "depth": 145, "top_seal_mm": 22, "zipper_mm": 15, "side_seal_mm": 11, "bottom_gusset_mm": 72, "zipper": True, "style": "standup_zipper", "spec": "estimated"},
    {"id": "pouch_5kg", "name": "5 kg Bulk Stand-up Pouch", "capacity": "5 kg", "grams": 5000, "w": 330, "h": 450, "depth": 170, "top_seal_mm": 24, "zipper_mm": 16, "side_seal_mm": 12, "bottom_gusset_mm": 84, "zipper": True, "style": "standup_zipper", "spec": "estimated"},
    # Flat-Bottom / Box Pouches (250g - 5kg)
    {"id": "fb_250g", "name": "250 g Flat-Bottom Box Pouch", "capacity": "250 g (Flat-Bottom)", "grams": 250, "w": 130, "h": 200, "depth": 75, "top_seal_mm": 14, "zipper_mm": 12, "side_seal_mm": 5, "bottom_gusset_mm": 75, "zipper": True, "style": "flat_bottom", "spec": "supplier_catalog"},
    {"id": "fb_500g", "name": "500 g Flat-Bottom Box Pouch", "capacity": "500 g (Flat-Bottom)", "grams": 500, "w": 155, "h": 240, "depth": 90, "top_seal_mm": 15, "zipper_mm": 12, "side_seal_mm": 6, "bottom_gusset_mm": 90, "zipper": True, "style": "flat_bottom", "spec": "supplier_catalog"},
    {"id": "fb_750g", "name": "750 g Flat-Bottom Box Pouch", "capacity": "750 g (Flat-Bottom)", "grams": 750, "w": 170, "h": 265, "depth": 98, "top_seal_mm": 16, "zipper_mm": 12, "side_seal_mm": 6, "bottom_gusset_mm": 98, "zipper": True, "style": "flat_bottom", "spec": "estimated"},
    {"id": "fb_1kg", "name": "1 kg Flat-Bottom Box Pouch", "capacity": "1 kg (Flat-Bottom)", "grams": 1000, "w": 190, "h": 295, "depth": 110, "top_seal_mm": 18, "zipper_mm": 14, "side_seal_mm": 7, "bottom_gusset_mm": 110, "zipper": True, "style": "flat_bottom", "spec": "supplier_catalog"},
    {"id": "fb_2kg", "name": "2 kg Flat-Bottom Box Pouch", "capacity": "2 kg (Flat-Bottom)", "grams": 2000, "w": 235, "h": 345, "depth": 130, "top_seal_mm": 20, "zipper_mm": 14, "side_seal_mm": 8, "bottom_gusset_mm": 130, "zipper": True, "style": "flat_bottom", "spec": "supplier_catalog"},
    {"id": "fb_3kg", "name": "3 kg Flat-Bottom Box Pouch", "capacity": "3 kg (Flat-Bottom)", "grams": 3000, "w": 270, "h": 390, "depth": 145, "top_seal_mm": 22, "zipper_mm": 15, "side_seal_mm": 9, "bottom_gusset_mm": 145, "zipper": True, "style": "flat_bottom", "spec": "estimated"},
    {"id": "fb_5kg", "name": "5 kg Flat-Bottom Box Pouch", "capacity": "5 kg (Flat-Bottom)", "grams": 5000, "w": 315, "h": 445, "depth": 165, "top_seal_mm": 24, "zipper_mm": 16, "side_seal_mm": 10, "bottom_gusset_mm": 165, "zipper": True, "style": "flat_bottom", "spec": "estimated"},
    # Side-Gusset & Quad-Seal Pouches (250g - 5kg)
    {"id": "sg_250g", "name": "250 g Side-Gusset Pouch", "capacity": "250 g (Side-Gusset)", "grams": 250, "w": 105, "h": 230, "depth": 65, "top_seal_mm": 15, "zipper_mm": 0, "side_seal_mm": 5, "bottom_gusset_mm": 65, "zipper": False, "style": "side_gusset", "spec": "supplier_catalog"},
    {"id": "sg_500g", "name": "500 g Side-Gusset Pouch", "capacity": "500 g (Side-Gusset)", "grams": 500, "w": 125, "h": 275, "depth": 75, "top_seal_mm": 16, "zipper_mm": 0, "side_seal_mm": 6, "bottom_gusset_mm": 75, "zipper": False, "style": "side_gusset", "spec": "supplier_catalog"},
    {"id": "sg_1kg", "name": "1 kg Side-Gusset Pouch", "capacity": "1 kg (Side-Gusset)", "grams": 1000, "w": 150, "h": 330, "depth": 90, "top_seal_mm": 18, "zipper_mm": 0, "side_seal_mm": 7, "bottom_gusset_mm": 90, "zipper": False, "style": "side_gusset", "spec": "supplier_catalog"},
    {"id": "sg_2kg", "name": "2 kg Quad-Seal Pouch", "capacity": "2 kg (Quad-Seal)", "grams": 2000, "w": 185, "h": 395, "depth": 115, "top_seal_mm": 20, "zipper_mm": 0, "side_seal_mm": 8, "bottom_gusset_mm": 115, "zipper": False, "style": "quad_seal", "spec": "supplier_catalog"},
    {"id": "sg_3kg", "name": "3 kg Quad-Seal Pouch", "capacity": "3 kg (Quad-Seal)", "grams": 3000, "w": 215, "h": 430, "depth": 130, "top_seal_mm": 22, "zipper_mm": 0, "side_seal_mm": 9, "bottom_gusset_mm": 130, "zipper": False, "style": "quad_seal", "spec": "estimated"},
    {"id": "sg_5kg", "name": "5 kg Quad-Seal Pouch", "capacity": "5 kg (Quad-Seal)", "grams": 5000, "w": 255, "h": 490, "depth": 150, "top_seal_mm": 24, "zipper_mm": 0, "side_seal_mm": 10, "bottom_gusset_mm": 150, "zipper": False, "style": "quad_seal", "spec": "estimated"},
]

SUPPLIER_SACHET_PROFILES: List[Dict[str, Any]] = [
    # 4-Side Seal & 3-Side Seal & Pillow Sachets (2g - 50g)
    {"id": "sachet_2g", "name": "2 g Four-Side Seal Sachet", "capacity": "2 g", "grams": 2, "w": 50, "h": 70, "depth": 6, "top_seal_mm": 7, "bottom_seal_mm": 7, "side_seal_mm": 6, "zipper": False, "style": "four_side_seal", "spec": "supplier_catalog"},
    {"id": "sachet_3g", "name": "3 g Four-Side Seal Sachet", "capacity": "3 g", "grams": 3, "w": 55, "h": 75, "depth": 7, "top_seal_mm": 7, "bottom_seal_mm": 7, "side_seal_mm": 6, "zipper": False, "style": "four_side_seal", "spec": "supplier_catalog"},
    {"id": "sachet_5g", "name": "5 g Four-Side Seal Sachet", "capacity": "5 g", "grams": 5, "w": 60, "h": 85, "depth": 8, "top_seal_mm": 8, "bottom_seal_mm": 8, "side_seal_mm": 6, "zipper": False, "style": "four_side_seal", "spec": "supplier_catalog"},
    {"id": "sachet_8g", "name": "8 g Four-Side Seal Sachet", "capacity": "8 g", "grams": 8, "w": 65, "h": 95, "depth": 10, "top_seal_mm": 8, "bottom_seal_mm": 8, "side_seal_mm": 7, "zipper": False, "style": "four_side_seal", "spec": "estimated"},
    {"id": "sachet_10g", "name": "10 g Four-Side Seal Sachet", "capacity": "10 g", "grams": 10, "w": 70, "h": 105, "depth": 12, "top_seal_mm": 9, "bottom_seal_mm": 9, "side_seal_mm": 7, "zipper": False, "style": "four_side_seal", "spec": "supplier_catalog"},
    {"id": "sachet_12g", "name": "12 g Four-Side Seal Sachet", "capacity": "12 g", "grams": 12, "w": 72, "h": 110, "depth": 13, "top_seal_mm": 9, "bottom_seal_mm": 9, "side_seal_mm": 7, "zipper": False, "style": "four_side_seal", "spec": "estimated"},
    {"id": "sachet_15g", "name": "15 g Four-Side Seal Sachet", "capacity": "15 g", "grams": 15, "w": 75, "h": 115, "depth": 14, "top_seal_mm": 9, "bottom_seal_mm": 9, "side_seal_mm": 7, "zipper": False, "style": "four_side_seal", "spec": "supplier_catalog"},
    {"id": "sachet_20g", "name": "20 g Three-Side Seal Sachet", "capacity": "20 g", "grams": 20, "w": 80, "h": 125, "depth": 16, "top_seal_mm": 10, "bottom_seal_mm": 10, "side_seal_mm": 8, "zipper": False, "style": "three_side_seal", "spec": "supplier_catalog"},
    {"id": "sachet_25g", "name": "25 g Single-Serve Sachet", "capacity": "25 g", "grams": 25, "w": 85, "h": 130, "depth": 18, "top_seal_mm": 10, "bottom_seal_mm": 10, "side_seal_mm": 8, "zipper": False, "style": "four_side_seal", "spec": "estimated"},
    {"id": "sachet_30g", "name": "30 g Protein Sachet", "capacity": "30 g", "grams": 30, "w": 90, "h": 140, "depth": 20, "top_seal_mm": 10, "bottom_seal_mm": 10, "side_seal_mm": 8, "zipper": False, "style": "four_side_seal", "spec": "supplier_catalog"},
    {"id": "sachet_40g", "name": "40 g Pillow Sachet", "capacity": "40 g", "grams": 40, "w": 95, "h": 150, "depth": 24, "top_seal_mm": 11, "bottom_seal_mm": 11, "side_seal_mm": 0, "zipper": False, "style": "pillow_sachet", "spec": "estimated"},
    {"id": "sachet_50g", "name": "50 g Pillow Sachet", "capacity": "50 g", "grams": 50, "w": 105, "h": 165, "depth": 28, "top_seal_mm": 12, "bottom_seal_mm": 12, "side_seal_mm": 0, "zipper": False, "style": "pillow_sachet", "spec": "supplier_catalog"},
    # Stick Packs (2g - 20g)
    {"id": "stickpack_2g", "name": "2 g Stick Pack", "capacity": "2 g (Stick Pack)", "grams": 2, "w": 24, "h": 105, "depth": 9, "top_seal_mm": 9, "bottom_seal_mm": 9, "side_seal_mm": 0, "zipper": False, "style": "stick_pack", "spec": "supplier_catalog"},
    {"id": "stickpack_3g", "name": "3 g Stick Pack", "capacity": "3 g (Stick Pack)", "grams": 3, "w": 26, "h": 115, "depth": 10, "top_seal_mm": 9, "bottom_seal_mm": 9, "side_seal_mm": 0, "zipper": False, "style": "stick_pack", "spec": "supplier_catalog"},
    {"id": "stickpack_5g", "name": "5 g Stick Pack", "capacity": "5 g (Stick Pack)", "grams": 5, "w": 30, "h": 130, "depth": 12, "top_seal_mm": 10, "bottom_seal_mm": 10, "side_seal_mm": 0, "zipper": False, "style": "stick_pack", "spec": "supplier_catalog"},
    {"id": "stickpack_8g", "name": "8 g Stick Pack", "capacity": "8 g (Stick Pack)", "grams": 8, "w": 34, "h": 140, "depth": 14, "top_seal_mm": 10, "bottom_seal_mm": 10, "side_seal_mm": 0, "zipper": False, "style": "stick_pack", "spec": "estimated"},
    {"id": "stickpack_10g", "name": "10 g Stick Pack", "capacity": "10 g (Stick Pack)", "grams": 10, "w": 36, "h": 150, "depth": 15, "top_seal_mm": 11, "bottom_seal_mm": 11, "side_seal_mm": 0, "zipper": False, "style": "stick_pack", "spec": "supplier_catalog"},
    {"id": "stickpack_15g", "name": "15 g Stick Pack", "capacity": "15 g (Stick Pack)", "grams": 15, "w": 42, "h": 165, "depth": 17, "top_seal_mm": 12, "bottom_seal_mm": 12, "side_seal_mm": 0, "zipper": False, "style": "stick_pack", "spec": "estimated"},
    {"id": "stickpack_20g", "name": "20 g Stick Pack", "capacity": "20 g (Stick Pack)", "grams": 20, "w": 46, "h": 175, "depth": 19, "top_seal_mm": 12, "bottom_seal_mm": 12, "side_seal_mm": 0, "zipper": False, "style": "stick_pack", "spec": "estimated"},
]


def compute_label_dimensions(
    *,
    packaging_type: str,
    dia_mm: float = 150.0,
    h_mm: float = 248.0,
    shoulder_h_mm: float = 28.0,
    cap_h_mm: float = 30.0,
    w_mm: float = 140.0,
    seam_gap_mm: float = 6.0,
    top_seal_mm: float = 14.0,
    bottom_seal_mm: float = 8.0,
    side_seal_mm: float = 6.0,
    zipper_mm: float = 10.0,
) -> Dict[str, Any]:
    """Calculates printable label width/height from physical container geometry."""
    if packaging_type in ("jar", "bottle"):
        circumference = math.pi * max(20.0, float(dia_mm))
        label_w = round(max(30.0, circumference - seam_gap_mm), 1)
        usable_body_h = max(20.0, float(h_mm) - float(cap_h_mm) - float(shoulder_h_mm) - 10.0)
        label_h = round(usable_body_h, 1)
        return {
            "label_w": label_w,
            "label_h": label_h,
            "circumference_mm": round(circumference, 1),
            "ratio": f"{(label_w / max(1.0, label_h)):.2f}:1",
        }
    if packaging_type in ("pouch", "sachet"):
        label_w = round(max(16.0, float(w_mm) - 2.0 * float(side_seal_mm)), 1)
        label_h = round(max(24.0, float(h_mm) - float(top_seal_mm) - float(zipper_mm) - float(bottom_seal_mm)), 1)
        return {
            "label_w": label_w,
            "label_h": label_h,
            "ratio": f"{(label_w / max(1.0, label_h)):.2f}:1",
        }
    return {
        "label_w": round(max(20.0, float(w_mm) - 10.0), 1),
        "label_h": round(max(20.0, float(h_mm) - 24.0), 1),
        "ratio": f"{(w_mm / max(1.0, h_mm)):.2f}:1",
    }


def build_custom_packaging_profile(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Validates and computes a custom parametric packaging profile from user dimensions."""
    pkg_type = (payload.get("packaging_type") or "jar").strip().lower()
    default_style = "standup_zipper" if pkg_type == "pouch" else ("four_side_seal" if pkg_type == "sachet" else "broad_shoulder")
    style = (payload.get("style") or default_style).strip().lower()
    dia = max(25.0, min(400.0, float(payload.get("dia") or 150.0)))
    h = max(35.0, min(600.0, float(payload.get("h") or 248.0)))
    w = max(20.0, min(400.0, float(payload.get("w") or dia)))
    depth = max(6.0, min(350.0, float(payload.get("depth") or (16.0 if pkg_type == "sachet" else dia * 0.55))))
    shoulder_h = max(4.0, min(h * 0.3, float(payload.get("shoulder_h") or round(h * 0.12, 1))))
    cap_h = max(6.0, min(h * 0.28, float(payload.get("cap_h") or round(h * 0.13, 1))))
    cap_dia = max(18.0, min(dia * 1.05, float(payload.get("cap_dia") or round(dia * 0.82, 1))))
    neck_dia = max(16.0, min(cap_dia - 2.0, float(payload.get("neck_dia") or round(cap_dia * 0.92, 1))))
    top_seal_mm = max(4.0, min(h * 0.2, float(payload.get("top_seal_mm") or (9.0 if pkg_type == "sachet" else 16.0))))
    bottom_seal_mm = max(0.0, min(h * 0.2, float(payload.get("bottom_seal_mm") or (9.0 if pkg_type == "sachet" else 6.0))))
    side_seal_mm = max(0.0, min(w * 0.2, float(payload.get("side_seal_mm") or (0.0 if style in ("stick_pack", "pillow_sachet") else 7.0))))
    has_zipper = bool(payload.get("zipper", pkg_type == "pouch" and style in ("standup_zipper", "wide_standup", "tall_standup", "flat_bottom")))
    zipper_mm = float(payload.get("zipper_mm") or (12.0 if has_zipper else 0.0))
    bottom_gusset_mm = max(0.0, min(depth * 1.2, float(payload.get("bottom_gusset_mm") or (0.0 if pkg_type == "sachet" else depth * 0.55))))
    fill_level = max(0.25, min(1.0, float(payload.get("fill_level") or 0.82)))
    capacity = (payload.get("capacity") or "Custom").strip()

    lbl = compute_label_dimensions(
        packaging_type=pkg_type,
        dia_mm=dia,
        h_mm=h,
        shoulder_h_mm=shoulder_h,
        cap_h_mm=cap_h,
        w_mm=w,
        top_seal_mm=top_seal_mm,
        bottom_seal_mm=bottom_seal_mm,
        side_seal_mm=side_seal_mm,
        zipper_mm=zipper_mm,
    )
    return {
        "id": f"custom_{pkg_type}_{int(w if pkg_type in ('pouch', 'sachet') else dia)}x{int(h)}",
        "name": f"Custom {pkg_type.title()} ({capacity})",
        "capacity": capacity,
        "packaging_type": pkg_type,
        "style": style,
        "dia": round(dia, 1),
        "w": round(w, 1),
        "h": round(h, 1),
        "depth": round(depth, 1),
        "shoulder_h": round(shoulder_h, 1),
        "neck_dia": round(neck_dia, 1),
        "cap_dia": round(cap_dia, 1),
        "cap_h": round(cap_h, 1),
        "top_seal_mm": round(top_seal_mm, 1),
        "bottom_seal_mm": round(bottom_seal_mm, 1),
        "side_seal_mm": round(side_seal_mm, 1),
        "zipper": has_zipper,
        "zipper_mm": round(zipper_mm, 1),
        "bottom_gusset_mm": round(bottom_gusset_mm, 1),
        "fill_level": round(fill_level, 2),
        "label_w": float(payload.get("label_w") or lbl["label_w"]),
        "label_h": float(payload.get("label_h") or lbl["label_h"]),
        "recommended_ratio": lbl["ratio"],
        "parametric": True,
        "spec_status": "custom_user",
    }


def get_enriched_packaging_manifest(manifest_path: str) -> Dict[str, Any]:
    """Loads static/models/packaging/manifest.json and enriches it with parametric capacity specs and Digital Twin Registry."""
    from services.packaging_digital_twin_registry import (
        LEGACY_MODEL_MIGRATION_MAP,
        get_digital_twin_registry,
    )

    with open(manifest_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    models_dir = os.path.dirname(manifest_path)
    twin_reg = get_digital_twin_registry(models_dir)
    twins_by_id = {t["asset_id"]: t for t in twin_reg.get("digital_twins", [])}

    # Enrich jar category with full capacity matrix + parametric dimensions
    for cat in data.get("categories", []):
        if cat.get("id") == "jar":
            existing_by_id = {p.get("id"): p for p in cat.get("presets", []) if p.get("id")}
            existing_by_cap = {}
            for p in cat.get("presets", []):
                existing_by_cap.setdefault(p.get("capacity", "").lower().split("(")[0].strip(), p)
            enriched_presets = []
            for sp in SUPPLIER_JAR_PROFILES:
                key = sp["capacity"].lower()
                preset_id_hint = sp.get("preset_id") or ""
                base = dict(existing_by_id.get(preset_id_hint) or existing_by_cap.get(key, {})) if not sp.get("product_type") or preset_id_hint == "jar_250g" else {}
                lbl = compute_label_dimensions(
                    packaging_type="jar",
                    dia_mm=sp["dia"],
                    h_mm=sp["h"],
                    shoulder_h_mm=sp["shoulder_h"],
                    cap_h_mm=sp["cap_h"],
                )
                preset_id = sp.get("preset_id") or base.get("id") or f"jar_{sp['id']}"
                mig = LEGACY_MODEL_MIGRATION_MAP.get(preset_id)
                twin = twins_by_id.get(mig["asset_id"]) if mig else None
                glb_file = base.get("file") or (
                    "whey/whey_250g.glb" if preset_id == "jar_250g" else (twin["web_glb_path"] if twin else "")
                )
                merged = {
                    "id": preset_id,
                    "asset_id": twin["asset_id"] if twin else preset_id,
                    "model_version": twin["model_version"] if twin else "4.2.0",
                    "verification_status": twin["verification_status"] if twin else (
                        "SUPPLIER_SPEC_VERIFIED" if sp["spec"] == "supplier_catalog" else "PARAMETRIC_ESTIMATE"
                    ),
                    "supplier_sku": twin["supplier_sku"] if twin else "",
                    "thumbnail": twin["thumbnail_path"] if twin else cat.get("thumbnail", ""),
                    "name": sp.get("name") or base.get("name") or f"{sp['capacity']} Jar",
                    "capacity": sp["capacity"] if sp.get("product_type") else (base.get("capacity") or sp["capacity"]),
                    "product_type": sp.get("product_type", ""),
                    "variant_label": sp.get("variant_label", ""),
                    "grams": sp["grams"],
                    "dia": sp["dia"],
                    "h": sp["h"],
                    "overflow_ml": sp["overflow_ml"],
                    "shoulder_h": sp["shoulder_h"],
                    "neck_dia": sp["neck_dia"],
                    "cap_dia": sp["cap_dia"],
                    "cap_h": sp["cap_h"],
                    "style": sp["style"],
                    "cap_style": sp.get("cap_style", "ribbed_screw"),
                    "manufacturer_ref": sp.get("manufacturer_ref", ""),
                    "spec_status": sp["spec"],
                    "label_w": lbl["label_w"],
                    "label_h": lbl["label_h"],
                    "seam_gap_mm": 6.0,
                    "geometry_version": "4.2.0",
                    "uv_version": "4.2.0",
                    "file": glb_file,
                    "parametric": True,
                    "recommended_ratio": lbl["ratio"],
                }
                enriched_presets.append(merged)
            cat["presets"] = enriched_presets
            cat["styles"] = [
                {"id": "auto", "name": "Profile Default"},
                {"id": "short_wide_jar", "name": "Short Wide Jar"},
                {"id": "compact_preworkout", "name": "Compact Wide-Mouth Jar"},
                {"id": "original_gomzi_tub", "name": "Original GOMZI Jar"},
                {"id": "broad_shoulder", "name": "Standard Supplement Jar"},
                {"id": "medium_tall_jar", "name": "Medium Tall Jar"},
                {"id": "short_wide_tub", "name": "Short Wide-Mouth Tub"},
                {"id": "tall_cylindrical", "name": "Tall Cylindrical Jar"},
                {"id": "straight_body", "name": "Straight-Body Jar"},
                {"id": "handle_jar", "name": "Large Handle Jar"},
            ]
        elif cat.get("id") in ("pouch", "sachet"):
            cat_id = cat["id"]
            profiles = SUPPLIER_POUCH_PROFILES if cat_id == "pouch" else SUPPLIER_SACHET_PROFILES
            existing_by_id = {p.get("id"): p for p in cat.get("presets", [])}
            enriched_presets = []
            for sp in profiles:
                base = dict(existing_by_id.get(sp["id"], {}))
                lbl = compute_label_dimensions(
                    packaging_type=cat_id,
                    w_mm=sp["w"],
                    h_mm=sp["h"],
                    top_seal_mm=sp.get("top_seal_mm", 14.0),
                    bottom_seal_mm=sp.get("bottom_seal_mm", 8.0),
                    side_seal_mm=sp.get("side_seal_mm", 6.0),
                    zipper_mm=sp.get("zipper_mm", 0.0),
                )
                mig = LEGACY_MODEL_MIGRATION_MAP.get(sp["id"])
                twin = twins_by_id.get(mig["asset_id"]) if mig else None
                merged = {
                    **sp,
                    "asset_id": twin["asset_id"] if twin else sp["id"],
                    "model_version": twin["model_version"] if twin else "4.2.0",
                    "verification_status": twin["verification_status"] if twin else "PARAMETRIC_ESTIMATE",
                    "supplier_sku": twin["supplier_sku"] if twin else "",
                    "thumbnail": twin["thumbnail_path"] if twin else cat.get("thumbnail", ""),
                    "file": base.get("file") or (twin["web_glb_path"] if twin else ""),
                    "label_w": lbl["label_w"],
                    "label_h": lbl["label_h"],
                    "recommended_ratio": lbl["ratio"],
                    "spec_status": sp["spec"],
                    "parametric": True,
                }
                enriched_presets.append(merged)
            cat["presets"] = enriched_presets
            if cat_id == "pouch":
                cat["styles"] = [
                    {"id": "auto", "name": "Profile Default"},
                    {"id": "standup_zipper", "name": "Stand-Up Zipper Pouch"},
                    {"id": "standup_nozip", "name": "Stand-Up Pouch (No Zipper)"},
                    {"id": "wide_standup", "name": "Wide Stand-Up Pouch"},
                    {"id": "tall_standup", "name": "Tall Stand-Up Pouch"},
                    {"id": "flat_bottom", "name": "Flat-Bottom Box Pouch"},
                    {"id": "side_gusset", "name": "Side-Gusset Pouch"},
                    {"id": "quad_seal", "name": "Quad-Seal Pouch"},
                ]
            else:
                cat["styles"] = [
                    {"id": "auto", "name": "Profile Default"},
                    {"id": "four_side_seal", "name": "Four-Side Seal Sachet"},
                    {"id": "three_side_seal", "name": "Three-Side Seal Sachet"},
                    {"id": "pillow_sachet", "name": "Pillow Sachet"},
                    {"id": "stick_pack", "name": "Stick Pack Sachet"},
                ]
        else:
            for p in cat.get("presets", []):
                pid = p.get("id") or ""
                mig = LEGACY_MODEL_MIGRATION_MAP.get(pid)
                twin = twins_by_id.get(mig["asset_id"]) if mig else None
                p["asset_id"] = twin["asset_id"] if twin else pid
                p["model_version"] = twin["model_version"] if twin else "4.2.0"
                p["verification_status"] = twin["verification_status"] if twin else "PARAMETRIC_ESTIMATE"
                if twin:
                    p["supplier_sku"] = twin["supplier_sku"]
                    p["thumbnail"] = twin["thumbnail_path"]

    data["product_densities_g_per_ml"] = PRODUCT_BULK_DENSITY_G_PER_ML
    data["candidate_250g_containers"] = MANUFACTURER_250G_CANDIDATES
    data["digital_twins"] = twin_reg.get("digital_twins", [])
    data["verification_levels"] = twin_reg.get("verification_levels", [])
    data["legacy_migration_map"] = LEGACY_MODEL_MIGRATION_MAP
    return data


def analyze_artwork_for_packaging(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Analyzes uploaded artwork dimensions, aspect ratio, panel classification
    (front_only, front_and_back, full_wrap, full_dieline), and computes fit metrics
    against the target packaging printable surface without silent cropping or distortion.
    """
    art_w = max(1, int(payload.get("art_w") or 1536))
    art_h = max(1, int(payload.get("art_h") or 512))
    pkg_type = str(payload.get("packaging_type") or "sachet").strip().lower()
    pw_mm = max(10.0, float(payload.get("printable_w_mm") or (58.0 if pkg_type == "sachet" else 146.0)))
    ph_mm = max(10.0, float(payload.get("printable_h_mm") or (92.0 if pkg_type == "sachet" else 198.0)))

    art_aspect = art_w / float(art_h)
    panel_aspect = pw_mm / float(ph_mm)

    if art_aspect >= 3.2:
        classification = "full_dieline" if pkg_type == "box" else "full_wrap"
    elif art_aspect >= 2.0:
        classification = "full_wrap"
    elif art_aspect >= 1.32:
        classification = "front_and_back"
    else:
        classification = "front_only"

    # Effective single-panel aspect ratio after panel split
    effective_art_aspect = (art_aspect / 3.0) if classification == "full_wrap" else (
        (art_aspect / 4.0) if classification == "full_dieline" else (
            (art_aspect / 2.0) if classification == "front_and_back" else art_aspect
        )
    )
    ratio_diff = abs(effective_art_aspect - panel_aspect) / max(0.01, panel_aspect)
    mismatch_warning = None
    if ratio_diff > 0.22:
        mismatch_warning = (
            f"Artwork ratio ({effective_art_aspect:.2f}:1) differs from {pkg_type} printable panel "
            f"({panel_aspect:.2f}:1) by {round(ratio_diff * 100)}%. Using Smart Auto Fit without cropping."
        )

    return {
        "art_w": art_w,
        "art_h": art_h,
        "art_aspect": round(art_aspect, 3),
        "classification": classification,
        "effective_panel_aspect": round(effective_art_aspect, 3),
        "printable_w_mm": round(pw_mm, 1),
        "printable_h_mm": round(ph_mm, 1),
        "printable_aspect": round(panel_aspect, 3),
        "mismatch_pct": round(ratio_diff * 100, 1),
        "mismatch_warning": mismatch_warning,
        "recommended_fit_mode": "smart_auto",
    }
