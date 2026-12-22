"""
GOMZI BOB PRO — Smart Product Filling & Internal Cavity Calculation Service.
Python-authoritative product profiles, bulk densities, flavour presets,
internal container cavity math, scoop sizing, and overflow validation.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional

from services.packaging_catalogue_service import SUPPLIER_JAR_PROFILES


FLAVOUR_COLOR_PRESETS: Dict[str, Dict[str, str]] = {
    "unflavoured": {"name": "Unflavoured", "color": "#ECE8DF"},
    "rich_chocolate": {"name": "Rich Chocolate", "color": "#5C3A28"},
    "vanilla": {"name": "Vanilla", "color": "#F3E6C8"},
    "coffee": {"name": "Coffee", "color": "#8C6245"},
    "mango": {"name": "Mango", "color": "#F4C552"},
    "strawberry": {"name": "Strawberry", "color": "#E68A9B"},
    "cookies_cream": {"name": "Cookies & Cream", "color": "#D7CFC2"},
    "kesar_pista": {"name": "Kesar Pista", "color": "#C9D68B"},
    "kulfi": {"name": "Kulfi", "color": "#EFE0BD"},
    "banana": {"name": "Banana", "color": "#F2DF8A"},
    "fruit_punch": {"name": "Fruit Punch", "color": "#DC4D5D"},
    "blue_raspberry": {"name": "Blue Raspberry", "color": "#5AB5E8"},
    "watermelon": {"name": "Watermelon", "color": "#EE7586"},
    "orange": {"name": "Orange", "color": "#F18F3B"},
    "lemon": {"name": "Lemon", "color": "#EAE16C"},
    "green_apple": {"name": "Green Apple", "color": "#8ED16B"},
    "cola": {"name": "Cola", "color": "#6E4735"},
    "super_greens": {"name": "Super Greens", "color": "#4F7D43"},
}

PRODUCT_FILL_PROFILES: Dict[str, Dict[str, Any]] = {
    "creatine_monohydrate": {
        "id": "creatine_monohydrate",
        "name": "Creatine Monohydrate",
        "form": "powder",
        "bulk_density_g_per_ml": 0.68,
        "density_status": "measured",
        "serving_size_g": 3.0,
        "scoop_g": 3.0,
        "texture_type": "crystalline",
        "surface_shape": "natural_mound",
        "default_flavour": "unflavoured",
        "default_color": "#EAE6DC",
        "roughness": 0.91,
        "recommended_headspace_pct": 20,
        "flavours": ["unflavoured", "blue_raspberry", "fruit_punch", "watermelon", "orange", "lemon"],
    },
    "micronized_creatine": {
        "id": "micronized_creatine",
        "name": "Micronized Creatine",
        "form": "powder",
        "bulk_density_g_per_ml": 0.72,
        "density_status": "measured",
        "serving_size_g": 5.0,
        "scoop_g": 5.0,
        "texture_type": "crystalline",
        "surface_shape": "flat_settled",
        "default_flavour": "unflavoured",
        "default_color": "#F8F7F3",
        "roughness": 0.86,
        "recommended_headspace_pct": 18,
        "flavours": ["unflavoured", "fruit_punch", "watermelon", "green_apple"],
    },
    "preworkout": {
        "id": "preworkout",
        "name": "Pre-Workout",
        "form": "powder",
        "bulk_density_g_per_ml": 0.58,
        "density_status": "measured",
        "serving_size_g": 10.0,
        "scoop_g": 10.0,
        "texture_type": "granular",
        "surface_shape": "scoop_depression",
        "default_flavour": "fruit_punch",
        "default_color": "#DC4D5D",
        "roughness": 0.90,
        "recommended_headspace_pct": 22,
        "flavours": ["fruit_punch", "blue_raspberry", "watermelon", "orange", "lemon", "green_apple", "mango", "cola", "unflavoured"],
    },
    "bcaa": {
        "id": "bcaa",
        "name": "BCAA",
        "form": "powder",
        "bulk_density_g_per_ml": 0.48,
        "density_status": "measured",
        "serving_size_g": 8.0,
        "scoop_g": 8.0,
        "texture_type": "fine_powder",
        "surface_shape": "natural_mound",
        "default_flavour": "watermelon",
        "default_color": "#EE7586",
        "roughness": 0.92,
        "recommended_headspace_pct": 22,
        "flavours": ["watermelon", "blue_raspberry", "orange", "green_apple", "lemon", "mango", "fruit_punch", "unflavoured"],
    },
    "eaa": {
        "id": "eaa",
        "name": "EAA",
        "form": "powder",
        "bulk_density_g_per_ml": 0.48,
        "density_status": "estimated",
        "serving_size_g": 10.0,
        "scoop_g": 10.0,
        "texture_type": "fine_powder",
        "surface_shape": "natural_mound",
        "default_flavour": "green_apple",
        "default_color": "#8ED16B",
        "roughness": 0.92,
        "recommended_headspace_pct": 22,
        "flavours": ["green_apple", "blue_raspberry", "watermelon", "mango", "orange", "fruit_punch"],
    },
    "whey_concentrate": {
        "id": "whey_concentrate",
        "name": "Whey Protein Concentrate",
        "form": "powder",
        "bulk_density_g_per_ml": 0.42,
        "density_status": "measured",
        "serving_size_g": 30.0,
        "scoop_g": 30.0,
        "texture_type": "protein_fluffy",
        "surface_shape": "natural_mound",
        "default_flavour": "rich_chocolate",
        "default_color": "#5C3A28",
        "roughness": 0.94,
        "recommended_headspace_pct": 24,
        "flavours": ["rich_chocolate", "vanilla", "coffee", "mango", "strawberry", "cookies_cream", "kesar_pista", "kulfi", "banana", "unflavoured"],
    },
    "whey_isolate": {
        "id": "whey_isolate",
        "name": "Whey Protein Isolate",
        "form": "powder",
        "bulk_density_g_per_ml": 0.40,
        "density_status": "measured",
        "serving_size_g": 30.0,
        "scoop_g": 30.0,
        "texture_type": "protein_fluffy",
        "surface_shape": "natural_mound",
        "default_flavour": "vanilla",
        "default_color": "#F3E6C8",
        "roughness": 0.93,
        "recommended_headspace_pct": 25,
        "flavours": ["vanilla", "rich_chocolate", "coffee", "strawberry", "cookies_cream", "mango", "unflavoured"],
    },
    "hydrolyzed_whey": {
        "id": "hydrolyzed_whey",
        "name": "Hydrolyzed Whey",
        "form": "powder",
        "bulk_density_g_per_ml": 0.39,
        "density_status": "estimated",
        "serving_size_g": 30.0,
        "scoop_g": 30.0,
        "texture_type": "protein_fluffy",
        "surface_shape": "natural_mound",
        "default_flavour": "rich_chocolate",
        "default_color": "#64412E",
        "roughness": 0.94,
        "recommended_headspace_pct": 25,
        "flavours": ["rich_chocolate", "vanilla", "coffee", "unflavoured"],
    },
    "plant_protein": {
        "id": "plant_protein",
        "name": "Plant Protein",
        "form": "powder",
        "bulk_density_g_per_ml": 0.45,
        "density_status": "estimated",
        "serving_size_g": 32.0,
        "scoop_g": 32.0,
        "texture_type": "granular",
        "surface_shape": "flat_settled",
        "default_flavour": "coffee",
        "default_color": "#8C6245",
        "roughness": 0.95,
        "recommended_headspace_pct": 22,
        "flavours": ["coffee", "rich_chocolate", "vanilla", "banana", "unflavoured"],
    },
    "mass_gainer": {
        "id": "mass_gainer",
        "name": "Mass Gainer",
        "form": "powder",
        "bulk_density_g_per_ml": 0.52,
        "density_status": "measured",
        "serving_size_g": 75.0,
        "scoop_g": 75.0,
        "texture_type": "protein_fluffy",
        "surface_shape": "natural_mound",
        "default_flavour": "rich_chocolate",
        "default_color": "#684430",
        "roughness": 0.94,
        "recommended_headspace_pct": 22,
        "flavours": ["rich_chocolate", "vanilla", "banana", "cookies_cream", "kulfi", "mango"],
    },
    "weight_gainer": {
        "id": "weight_gainer",
        "name": "Weight Gainer",
        "form": "powder",
        "bulk_density_g_per_ml": 0.54,
        "density_status": "estimated",
        "serving_size_g": 100.0,
        "scoop_g": 100.0,
        "texture_type": "protein_fluffy",
        "surface_shape": "natural_mound",
        "default_flavour": "vanilla",
        "default_color": "#EFE0BD",
        "roughness": 0.94,
        "recommended_headspace_pct": 20,
        "flavours": ["vanilla", "rich_chocolate", "banana", "mango"],
    },
    "collagen": {
        "id": "collagen",
        "name": "Collagen Peptides",
        "form": "powder",
        "bulk_density_g_per_ml": 0.44,
        "density_status": "estimated",
        "serving_size_g": 10.0,
        "scoop_g": 10.0,
        "texture_type": "fine_powder",
        "surface_shape": "flat_settled",
        "default_flavour": "unflavoured",
        "default_color": "#F7F2E7",
        "roughness": 0.91,
        "recommended_headspace_pct": 22,
        "flavours": ["unflavoured", "strawberry", "lemon", "orange", "mango"],
    },
    "glutamine": {
        "id": "glutamine",
        "name": "L-Glutamine",
        "form": "powder",
        "bulk_density_g_per_ml": 0.62,
        "density_status": "estimated",
        "serving_size_g": 5.0,
        "scoop_g": 5.0,
        "texture_type": "crystalline",
        "surface_shape": "flat_settled",
        "default_flavour": "unflavoured",
        "default_color": "#F6F5F0",
        "roughness": 0.89,
        "recommended_headspace_pct": 20,
        "flavours": ["unflavoured", "lemon", "orange"],
    },
    "electrolytes": {
        "id": "electrolytes",
        "name": "Electrolytes",
        "form": "powder",
        "bulk_density_g_per_ml": 0.65,
        "density_status": "estimated",
        "serving_size_g": 8.0,
        "scoop_g": 8.0,
        "texture_type": "crystalline",
        "surface_shape": "natural_mound",
        "default_flavour": "orange",
        "default_color": "#F18F3B",
        "roughness": 0.88,
        "recommended_headspace_pct": 20,
        "flavours": ["orange", "lemon", "watermelon", "blue_raspberry", "green_apple"],
    },
    "super_greens": {
        "id": "super_greens",
        "name": "Super Greens",
        "form": "powder",
        "bulk_density_g_per_ml": 0.46,
        "density_status": "estimated",
        "serving_size_g": 10.0,
        "scoop_g": 10.0,
        "texture_type": "fine_powder",
        "surface_shape": "natural_mound",
        "default_flavour": "super_greens",
        "default_color": "#4F7D43",
        "roughness": 0.95,
        "recommended_headspace_pct": 22,
        "flavours": ["super_greens", "green_apple", "lemon", "mango"],
    },
    "capsules": {
        "id": "capsules",
        "name": "Two-Piece Capsules",
        "form": "capsules",
        "bulk_density_g_per_ml": 0.55,
        "density_status": "estimated",
        "serving_size_g": 2.0,
        "scoop_g": 0.0,
        "unit_count": 60,
        "unit_volume_ml": 0.95,
        "texture_type": "capsule",
        "surface_shape": "flat_settled",
        "default_flavour": "unflavoured",
        "default_color": "#EAE6DD",
        "secondary_color": "#7BA83D",
        "roughness": 0.25,
        "recommended_headspace_pct": 25,
        "flavours": ["unflavoured"],
    },
    "tablets": {
        "id": "tablets",
        "name": "Coated Tablets",
        "form": "tablets",
        "bulk_density_g_per_ml": 0.72,
        "density_status": "estimated",
        "serving_size_g": 2.0,
        "scoop_g": 0.0,
        "unit_count": 60,
        "unit_volume_ml": 0.75,
        "texture_type": "tablet",
        "surface_shape": "flat_settled",
        "default_flavour": "unflavoured",
        "default_color": "#F2EFE9",
        "roughness": 0.35,
        "recommended_headspace_pct": 25,
        "flavours": ["unflavoured"],
    },
    "gummies": {
        "id": "gummies",
        "name": "Supplement Gummies",
        "form": "gummies",
        "bulk_density_g_per_ml": 0.68,
        "density_status": "estimated",
        "serving_size_g": 6.0,
        "scoop_g": 0.0,
        "unit_count": 60,
        "unit_volume_ml": 2.4,
        "texture_type": "gummy",
        "surface_shape": "flat_settled",
        "default_flavour": "strawberry",
        "default_color": "#E0485A",
        "roughness": 0.42,
        "recommended_headspace_pct": 22,
        "flavours": ["strawberry", "orange", "lemon", "green_apple", "blue_raspberry"],
    },
    "liquid": {
        "id": "liquid",
        "name": "Liquid Supplement",
        "form": "liquid",
        "bulk_density_g_per_ml": 1.04,
        "density_status": "estimated",
        "serving_size_g": 15.0,
        "scoop_g": 0.0,
        "texture_type": "liquid",
        "surface_shape": "meniscus",
        "default_flavour": "orange",
        "default_color": "#EE8A2E",
        "roughness": 0.08,
        "recommended_headspace_pct": 12,
        "flavours": ["orange", "fruit_punch", "lemon", "blue_raspberry", "mango"],
    },
}

# Map short product aliases (from packaging_catalogue_service) to full filling profile IDs
PRODUCT_ALIAS_MAP: Dict[str, str] = {
    "creatine": "creatine_monohydrate",
    "whey": "whey_concentrate",
    "preworkout": "preworkout",
    "bcaa": "bcaa",
    "eaa": "eaa",
    "whey_isolate": "whey_isolate",
    "hydrolyzed_whey": "hydrolyzed_whey",
    "plant_protein": "plant_protein",
    "mass_gainer": "mass_gainer",
    "collagen": "collagen",
    "glutamine": "glutamine",
    "electrolytes": "electrolytes",
    "super_greens": "super_greens",
}


def get_fill_profiles_catalogue() -> Dict[str, Any]:
    """Returns all product filling profiles and flavour swatches."""
    return {
        "profiles": list(PRODUCT_FILL_PROFILES.values()),
        "flavours": FLAVOUR_COLOR_PRESETS,
        "scoop_presets_g": [3, 5, 8, 10, 15, 20, 25, 30, 50, 75, 100],
    }


def calculate_smart_fill(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Computes internal cavity volume, product fill volume, fill percentage,
    headspace, scoop geometry, and overflow warnings without silently compressing powder.
    """
    raw_type = str(payload.get("product_type") or "creatine_monohydrate").strip().lower()
    profile_id = PRODUCT_ALIAS_MAP.get(raw_type, raw_type)
    profile = PRODUCT_FILL_PROFILES.get(profile_id, PRODUCT_FILL_PROFILES["creatine_monohydrate"])

    dia_mm = max(35.0, float(payload.get("dia") or 94.0))
    h_mm = max(45.0, float(payload.get("h") or 87.0))
    cap_h_mm = max(8.0, float(payload.get("cap_h") or round(h_mm * 0.16, 1)))
    shoulder_h_mm = max(5.0, float(payload.get("shoulder_h") or round(h_mm * 0.11, 1)))
    wall_mm = max(1.5, min(5.0, float(payload.get("wall_mm") or (2.2 if dia_mm < 110 else 2.8))))
    heel_mm = max(2.0, h_mm * 0.045)

    # Internal cavity geometry (mm)
    internal_dia_mm = max(25.0, dia_mm - 2.0 * wall_mm)
    internal_r_cm = (internal_dia_mm * 0.5) / 10.0
    body_top_mm = max(cap_h_mm * 1.4, h_mm - cap_h_mm)
    usable_wall_h_mm = max(16.0, body_top_mm - heel_mm - shoulder_h_mm * 0.45)
    usable_internal_ml = math.pi * (internal_r_cm ** 2) * (usable_wall_h_mm / 10.0)
    # Allow explicit overflow_ml from supplier catalogue when provided and plausible
    supplier_overflow_ml = float(payload.get("overflow_ml") or 0.0)
    container_internal_ml = supplier_overflow_ml if supplier_overflow_ml > 30.0 else round(usable_internal_ml * 1.08, 1)
    effective_usable_ml = min(container_internal_ml * 0.92, usable_internal_ml)

    density = max(0.15, float(payload.get("bulk_density_g_per_ml") or profile["bulk_density_g_per_ml"]))
    net_grams = max(1.0, float(payload.get("net_grams") or 250.0))

    form = profile["form"]
    if form in ("capsules", "tablets", "gummies"):
        unit_count = max(1, int(payload.get("unit_count") or profile.get("unit_count", 60)))
        unit_vol_ml = float(profile.get("unit_volume_ml", 0.95))
        packing_efficiency = 0.62  # Realistic random packing density for solid dosage forms
        product_vol_ml = (unit_count * unit_vol_ml) / packing_efficiency
        estimated_mass_g = round(product_vol_ml * density, 1)
    else:
        product_vol_ml = net_grams / density
        estimated_mass_g = round(net_grams, 1)

    manual_fill_pct = payload.get("manual_fill_pct")
    auto_fill = bool(payload.get("auto_fill", True))
    if not auto_fill and manual_fill_pct is not None:
        fill_fraction = max(0.0, min(1.0, float(manual_fill_pct) / 100.0))
        sim_vol_ml = fill_fraction * effective_usable_ml
        estimated_mass_g = round(sim_vol_ml * density, 1)
    else:
        sim_vol_ml = product_vol_ml
        fill_fraction = sim_vol_ml / max(1.0, effective_usable_ml)

    overflow_warning = fill_fraction > 0.95
    clamped_fill_fraction = max(0.0, min(0.98, fill_fraction))
    headspace_ml = max(0.0, round(container_internal_ml - sim_vol_ml, 1))

    # Scoop geometry sized from serving_g / density, clamped to fit inside internal_dia_mm
    scoop_g = float(payload.get("scoop_g") if payload.get("scoop_g") is not None else profile.get("scoop_g", 5.0))
    scoop_vol_ml = max(0.0, scoop_g / density) if (form == "powder" and scoop_g > 0) else 0.0
    if scoop_vol_ml > 0:
        # Bowl radius ~ (V / (pi * 1.15))^(1/3) in cm -> mm
        bowl_r_mm = max(9.0, min(internal_dia_mm * 0.28, ((scoop_vol_ml / (math.pi * 1.15)) ** (1.0 / 3.0)) * 10.0))
        bowl_h_mm = max(12.0, min(usable_wall_h_mm * 0.55, bowl_r_mm * 1.25))
        handle_len_mm = max(18.0, min(internal_dia_mm * 0.48, bowl_r_mm * 2.1))
    else:
        bowl_r_mm, bowl_h_mm, handle_len_mm = 0.0, 0.0, 0.0

    # Recommend larger container if overflow_warning is True
    recommended_container: Optional[Dict[str, Any]] = None
    if overflow_warning:
        req_ml = sim_vol_ml / 0.80
        candidates = sorted(SUPPLIER_JAR_PROFILES, key=lambda x: x["overflow_ml"])
        recommended_container = next((c for c in candidates if c["overflow_ml"] >= req_ml), candidates[-1])

    flavour_key = str(payload.get("flavour") or profile["default_flavour"]).strip().lower()
    flavour_info = FLAVOUR_COLOR_PRESETS.get(flavour_key, {"name": flavour_key.replace("_", " ").title(), "color": profile["default_color"]})
    powder_color = str(payload.get("powder_color") or flavour_info["color"])

    return {
        "profile": profile,
        "form": form,
        "net_grams": round(net_grams, 1),
        "estimated_fill_mass_g": estimated_mass_g,
        "bulk_density_g_per_ml": round(density, 3),
        "density_status": profile["density_status"],
        "density_classification": "USER_DEFINED" if payload.get("bulk_density_g_per_ml") else ("MEASURED" if profile["density_status"] == "measured" else "ESTIMATED"),
        "color_classification": "USER_DEFINED" if payload.get("powder_color") else "VISUAL_PRESET",
        "container_internal_ml": round(container_internal_ml, 1),
        "usable_internal_ml": round(effective_usable_ml, 1),
        "product_volume_ml": round(sim_vol_ml, 1),
        "headspace_ml": headspace_ml,
        "fill_pct": round(clamped_fill_fraction * 100.0, 1),
        "raw_fill_pct": round(fill_fraction * 100.0, 1),
        "solved_fill_height_mm": solve_fill_height_mm(
            sim_vol_ml,
            internal_dia_mm=internal_dia_mm,
            usable_wall_h_mm=usable_wall_h_mm,
            shoulder_h_mm=shoulder_h_mm,
            neck_dia_mm=max(20.0, float(payload.get("neck_dia") or internal_dia_mm * 0.85)),
        ),
        "overflow_warning": overflow_warning,
        "recommended_container": recommended_container,
        "cavity": {
            "internal_dia_mm": round(internal_dia_mm, 1),
            "wall_mm": round(wall_mm, 1),
            "heel_mm": round(heel_mm, 1),
            "usable_wall_h_mm": round(usable_wall_h_mm, 1),
        },
        "scoop": {
            "enabled": scoop_vol_ml > 0,
            "scoop_g": round(scoop_g, 1),
            "scoop_ml": round(scoop_vol_ml, 1),
            "bowl_r_mm": round(bowl_r_mm, 1),
            "bowl_h_mm": round(bowl_h_mm, 1),
            "handle_len_mm": round(handle_len_mm, 1),
        },
        "visual": {
            "flavour": flavour_key,
            "powder_color": powder_color,
            "secondary_color": profile.get("secondary_color", "#7BA83D"),
            "texture_type": str(payload.get("texture_type") or profile["texture_type"]),
            "surface_shape": str(payload.get("surface_shape") or profile["surface_shape"]),
            "roughness": float(profile["roughness"]),
        },
    }


def solve_fill_height_mm(
    target_vol_ml: float,
    internal_dia_mm: float,
    usable_wall_h_mm: float,
    shoulder_h_mm: float = 10.0,
    neck_dia_mm: float = 75.0,
) -> float:
    """
    Solves internal fill height (mm) from target volume (ml) via numerical integration
    of A(z) = pi * r(z)^2 and binary search across the cylindrical + shoulder cavity.
    """
    if target_vol_ml <= 0.0:
        return 0.0
    body_r = max(5.0, internal_dia_mm * 0.5)
    neck_r = max(5.0, min(body_r, neck_dia_mm * 0.5))
    total_h = max(10.0, usable_wall_h_mm + shoulder_h_mm * 0.5)
    steps = 120
    dz = total_h / steps

    def _radius_at(z_mm: float) -> float:
        if z_mm <= usable_wall_h_mm:
            return body_r
        t = min(1.0, max(0.0, (z_mm - usable_wall_h_mm) / max(1.0, shoulder_h_mm * 0.5)))
        return body_r + (neck_r - body_r) * (0.5 - 0.5 * math.cos(t * math.pi))

    cum_vol = [0.0] * (steps + 1)
    for i in range(1, steps + 1):
        z_mid = (i - 0.5) * dz
        r_mid = _radius_at(z_mid)
        # 1 ml = 1000 mm^3
        cum_vol[i] = cum_vol[i - 1] + (math.pi * r_mid * r_mid * dz) / 1000.0

    if target_vol_ml >= cum_vol[-1]:
        return round(total_h, 2)

    lo, hi = 0, steps
    while lo < hi:
        mid = (lo + hi) // 2
        if cum_vol[mid] < target_vol_ml:
            lo = mid + 1
        else:
            hi = mid
    idx = max(1, lo)
    v0, v1 = cum_vol[idx - 1], cum_vol[idx]
    frac = (target_vol_ml - v0) / max(1e-6, v1 - v0)
    return round(((idx - 1) + frac) * dz, 2)


def detect_product_from_text(text: str) -> Dict[str, Any]:
    """
    Extracts suggested product category, flavour, net weight (g), and serving size
    from OCR / label text without confusing serving size with total package net weight.
    """
    import re
    raw = str(text or "")
    low = raw.lower()

    detected_product = "whey_concentrate"
    if "micronized" in low and "creatine" in low:
        detected_product = "micronized_creatine"
    elif "creatine" in low:
        detected_product = "creatine_monohydrate"
    elif "pre-workout" in low or "preworkout" in low or "pre workout" in low:
        detected_product = "preworkout"
    elif "bcaa" in low:
        detected_product = "bcaa"
    elif "eaa" in low:
        detected_product = "eaa"
    elif "mass gainer" in low:
        detected_product = "mass_gainer"
    elif "weight gainer" in low:
        detected_product = "weight_gainer"
    elif "isolate" in low:
        detected_product = "whey_isolate"
    elif "hydrolyzed" in low:
        detected_product = "hydrolyzed_whey"
    elif "plant" in low and "protein" in low:
        detected_product = "plant_protein"
    elif "collagen" in low:
        detected_product = "collagen"
    elif "glutamine" in low:
        detected_product = "glutamine"
    elif "electrolyte" in low:
        detected_product = "electrolytes"
    elif "greens" in low:
        detected_product = "super_greens"
    elif "capsule" in low:
        detected_product = "capsules"
    elif "tablet" in low:
        detected_product = "tablets"
    elif "gumm" in low:
        detected_product = "gummies"

    detected_flavour = None
    for fk, finfo in FLAVOUR_COLOR_PRESETS.items():
        if finfo["name"].lower() in low or fk.replace("_", " ") in low:
            detected_flavour = fk
            break

    # Prioritize explicit "Net Wt / Net Weight" or largest non-serving weight
    net_grams = None
    net_m = re.search(r"(?:net\s*(?:wt|weight)?\.?\s*[:\-]?\s*)(\d+(?:\.\d+)?)\s*(kg|g|gm|grams|ml|l|oz|lb)\b", low)
    if net_m:
        val, unit = float(net_m.group(1)), net_m.group(2)
        if unit in ("kg", "l"):
            net_grams = val * 1000.0
        elif unit == "lb":
            net_grams = val * 453.592
        elif unit == "oz":
            net_grams = val * 28.3495
        else:
            net_grams = val
    else:
        # Ignore per-serving lines when scanning fallback weights
        cleaned = re.sub(r"serving\s*size[^\n]{0,40}", " ", low)
        cleaned = re.sub(r"per\s*serving[^\n]{0,40}", " ", cleaned)
        matches = re.findall(r"(\d+(?:\.\d+)?)\s*(kg|g|gm|grams)\b", cleaned)
        cands = []
        for v_str, u in matches:
            v = float(v_str)
            cands.append(v * 1000.0 if u == "kg" else v)
        if cands:
            net_grams = max(cands)

    return {
        "suggested_product_type": detected_product,
        "suggested_flavour": detected_flavour,
        "suggested_net_grams": round(net_grams, 1) if net_grams else None,
        "requires_user_confirmation": True,
    }
