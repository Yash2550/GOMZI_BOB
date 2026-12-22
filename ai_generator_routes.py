"""
Independent AI Packaging Design Generator Studio Backend Blueprint.

Provides:
  - GET  /ai-design-generator           (Independent AI Generator Workspace)
  - GET  /design-studio                 (Dedicated Design Studio route alias)
  - GET  /api/ai-generator/bootstrap    (Providers, packaging catalogue, styles, brand kit, history)
  - POST /api/ai-generator/enhance-prompt
  - POST /api/ai-generator/generate     (Flat-label-first multi-concept generation)
  - POST /api/ai-generator/edit         (Conversational AI editing with revision history)
  - POST /api/ai-generator/save-to-designs
  - POST /api/ai-generator/open-in-studio
"""
from __future__ import annotations

import base64
import json
import math
import os
import sqlite3
import urllib.parse
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

import requests
from flask import Blueprint, current_app, jsonify, make_response, render_template, request, send_file
from flask_login import current_user, login_required
from PIL import Image

import ai_provider_service
from models import BrandKitProfile, DesignVersion, JobHistory, SavedProject, UploadedImage, db
from services.packaging_catalogue_service import (
    build_custom_packaging_profile,
    compute_label_dimensions,
    get_enriched_packaging_manifest,
)
from services.document_registry_service import register_or_update_document, validate_image_asset
from services.results_sync_service import (
    RESULTS_DIR,
    ensure_results_table,
    save_generated_image_to_results,
    sync_results_folder,
)

ai_gen_bp = Blueprint("ai_gen", __name__)

STYLE_PRESETS: List[Dict[str, str]] = [
    {"id": "ultra_minimal", "label": "Ultra Minimal", "prompt_hint": "ultra-minimal clean Swiss typography, generous negative space, crisp grid alignment, subtle lime or monochrome accents"},
    {"id": "sports_nutrition", "label": "Sports Nutrition", "prompt_hint": "high-impact athletic supplement packaging, bold condensed display typography, energetic geometric accents, high-contrast panel hierarchy"},
    {"id": "premium_luxury", "label": "Premium Luxury", "prompt_hint": "luxury matte-finish aesthetic, refined serif & sans pairing, subtle metallic foil accents, balanced editorial margins"},
    {"id": "clinical_pharma", "label": "Clinical & Pharma", "prompt_hint": "clean clinical laboratory packaging, precise data tables, trustworthy medical-grade layout, structured regulatory zones"},
    {"id": "natural_organic", "label": "Natural & Organic", "prompt_hint": "botanical earthy palette, organic natural textures, warm serif typography, clean eco-friendly visual hierarchy"},
    {"id": "dark_premium", "label": "Dark Premium", "prompt_hint": "deep matte obsidian charcoal background, sharp luminous highlight typography, sleek modern contrast"},
    {"id": "modern_fmcg", "label": "Modern FMCG", "prompt_hint": "vibrant retail-ready shelf appeal, clear front-of-pack product hierarchy, appetizing flavour cues, crisp badge callouts"},
    {"id": "indian_retail", "label": "Indian Retail", "prompt_hint": "high-visibility Indian retail supplement & FMCG packaging, clear veg symbol zone, bold bilingual-friendly hierarchy"},
]

CATEGORY_DEFAULTS: Dict[str, Dict[str, Any]] = {
    "product_label": {"label": "Product Label", "aspect_ratio": "3:1", "width_mm": 245.0, "height_mm": 95.0, "packaging_cat": "whey", "capacity": "1kg"},
    "pouch_design": {"label": "Pouch Design", "aspect_ratio": "2:3", "width_mm": 160.0, "height_mm": 240.0, "packaging_cat": "pouch", "capacity": "500g"},
    "sachet_design": {"label": "Sachet Design", "aspect_ratio": "2:3", "width_mm": 75.0, "height_mm": 115.0, "packaging_cat": "sachet", "capacity": "30g"},
    "bottle_label": {"label": "Bottle Label", "aspect_ratio": "3:1", "width_mm": 185.0, "height_mm": 72.0, "packaging_cat": "bottle", "capacity": "60caps"},
    "box_packaging": {"label": "Box Packaging", "aspect_ratio": "16:9", "width_mm": 210.0, "height_mm": 120.0, "packaging_cat": "box", "capacity": "standard"},
    "custom_design": {"label": "Custom Design", "aspect_ratio": "3:1", "width_mm": 220.0, "height_mm": 80.0, "packaging_cat": "whey", "capacity": "1kg"},
}

ASPECT_DIMENSIONS_PX: Dict[str, tuple[int, int]] = {
    "1:1": (1024, 1024),
    "2:1": (1440, 720),
    "2.5:1": (1500, 600),
    "3:1": (1536, 512),
    "3.74:1": (1536, 410),
    "4:1": (1536, 384),
    "4.16:1": (1536, 369),
    "4.5:1": (1536, 341),
    "5:1": (1536, 307),
    "6:1": (1536, 256),
    "8:1": (1536, 192),
    "10:1": (1536, 154),
    "12:1": (1536, 128),
    "16:9": (1536, 864),
    "4:3": (1280, 960),
    "3:2": (1350, 900),
    "2:3": (1024, 1536),
    "3:4": (960, 1280),
    "4:5": (1024, 1280),
    "5:7": (1000, 1400),
    "9:16": (864, 1536),
    "1:2": (720, 1440),
    "1:3": (512, 1536),
}

ASPECT_RATIO_PRESETS: List[Dict[str, str]] = [
    {"id": "1:1", "label": "1:1", "group": "square"},
    {"id": "2:1", "label": "2:1", "group": "wrap"},
    {"id": "2.5:1", "label": "2.5:1", "group": "wrap"},
    {"id": "3:1", "label": "3:1", "group": "wrap"},
    {"id": "3.74:1", "label": "3.74:1", "group": "wrap"},
    {"id": "4:1", "label": "4:1", "group": "wrap"},
    {"id": "4.16:1", "label": "4.16:1", "group": "wrap"},
    {"id": "4.5:1", "label": "4.5:1", "group": "wrap"},
    {"id": "5:1", "label": "5:1", "group": "wrap"},
    {"id": "6:1", "label": "6:1", "group": "wrap"},
    {"id": "8:1", "label": "8:1", "group": "wrap"},
    {"id": "10:1", "label": "10:1", "group": "wrap"},
    {"id": "12:1", "label": "12:1", "group": "wrap"},
    {"id": "16:9", "label": "16:9", "group": "landscape"},
    {"id": "4:3", "label": "4:3", "group": "landscape"},
    {"id": "3:2", "label": "3:2", "group": "landscape"},
    {"id": "2:3", "label": "2:3", "group": "portrait"},
    {"id": "3:4", "label": "3:4", "group": "portrait"},
    {"id": "4:5", "label": "4:5", "group": "portrait"},
    {"id": "5:7", "label": "5:7", "group": "portrait"},
    {"id": "9:16", "label": "9:16", "group": "portrait"},
    {"id": "1:2", "label": "1:2", "group": "portrait"},
    {"id": "1:3", "label": "1:3", "group": "portrait"},
    {"id": "custom", "label": "Custom", "group": "custom"},
]

PHYSICAL_SIZE_PRESETS: List[Dict[str, Any]] = [
    {"id": "sachet_70x110", "label": "70 × 110 mm (Sachet)", "width_mm": 70.0, "height_mm": 110.0, "ratio": "0.64:1"},
    {"id": "bottle_185x72", "label": "185 × 72 mm (Bottle)", "width_mm": 185.0, "height_mm": 72.0, "ratio": "2.57:1"},
    {"id": "jar500_245x95", "label": "245 × 95 mm (500g Jar)", "width_mm": 245.0, "height_mm": 95.0, "ratio": "2.58:1"},
    {"id": "jar1kg_315x110", "label": "315 × 110 mm (1kg Jar)", "width_mm": 315.0, "height_mm": 110.0, "ratio": "2.86:1"},
    {"id": "jar2kg_465x155", "label": "465 × 155 mm (2kg Jar)", "width_mm": 465.0, "height_mm": 155.0, "ratio": "3:1"},
    {"id": "pouch_160x240", "label": "160 × 240 mm (Pouch)", "width_mm": 160.0, "height_mm": 240.0, "ratio": "2:3"},
    {"id": "banner_600x200", "label": "600 × 200 mm (Wide Wrap)", "width_mm": 600.0, "height_mm": 200.0, "ratio": "3:1"},
]


def _jar_cap_spec(cap: str, dia: float, h: float, shoulder: float, neck: float, cap_dia: float, cap_h: float, style: str, spec: str = "verified") -> Dict[str, Any]:
    lbl = compute_label_dimensions(packaging_type="jar", dia_mm=dia, h_mm=h, shoulder_h_mm=shoulder, cap_h_mm=cap_h)
    return {
        "capacity": cap, "packaging_type": "jar", "style": style,
        "dia_mm": dia, "h_mm": h, "w_mm": dia, "depth_mm": dia,
        "shoulder_h_mm": shoulder, "neck_dia_mm": neck, "cap_dia_mm": cap_dia, "cap_h_mm": cap_h,
        "label_w_mm": lbl["label_w"], "label_h_mm": lbl["label_h"],
        "aspect_ratio": lbl["ratio"], "spec_status": spec,
    }


def _bottle_cap_spec(cap: str, dia: float, h: float, shoulder: float, neck: float, cap_dia: float, cap_h: float, style: str = "packer_bottle", spec: str = "estimated") -> Dict[str, Any]:
    lbl = compute_label_dimensions(packaging_type="bottle", dia_mm=dia, h_mm=h, shoulder_h_mm=shoulder, cap_h_mm=cap_h)
    return {
        "capacity": cap, "packaging_type": "bottle", "style": style,
        "dia_mm": dia, "h_mm": h, "w_mm": dia, "depth_mm": dia,
        "shoulder_h_mm": shoulder, "neck_dia_mm": neck, "cap_dia_mm": cap_dia, "cap_h_mm": cap_h,
        "label_w_mm": lbl["label_w"], "label_h_mm": lbl["label_h"],
        "aspect_ratio": lbl["ratio"], "spec_status": spec,
    }


def _flat_cap_spec(cap: str, pkg_type: str, w: float, h: float, depth: float, style: str, spec: str = "estimated") -> Dict[str, Any]:
    lbl = compute_label_dimensions(packaging_type=pkg_type, w_mm=w, h_mm=h)
    return {
        "capacity": cap, "packaging_type": pkg_type, "style": style,
        "dia_mm": w, "h_mm": h, "w_mm": w, "depth_mm": depth,
        "shoulder_h_mm": 0.0, "neck_dia_mm": 0.0, "cap_dia_mm": 0.0, "cap_h_mm": 0.0,
        "label_w_mm": lbl["label_w"], "label_h_mm": lbl["label_h"],
        "aspect_ratio": lbl["ratio"], "spec_status": spec,
    }


PACKAGING_MODEL_LIBRARY: List[Dict[str, Any]] = [
    {
        "id": "protein_jar", "name": "Protein Jar", "group": "Jars", "category_key": "product_label",
        "packaging_cat": "whey", "thumbnail": "/static/models/packaging/thumbnails/jar.png",
        "default_capacity": "1kg",
        "capacities": [
            _jar_cap_spec("250g", 75, 128, 16, 64, 68, 20, "tall_cylindrical", "verified"),
            _jar_cap_spec("500g", 108, 162, 22, 88, 94, 25, "broad_shoulder", "verified"),
            _jar_cap_spec("750g", 130, 152, 22, 108, 114, 26, "short_wide_tub", "verified"),
            _jar_cap_spec("1kg", 150, 248, 28, 118, 124, 30, "broad_shoulder", "verified"),
            _jar_cap_spec("1.5kg", 162, 260, 30, 120, 126, 32, "broad_shoulder", "estimated"),
            _jar_cap_spec("2kg", 198, 287, 34, 124, 132, 34, "broad_shoulder", "verified"),
            _jar_cap_spec("2.5kg", 198, 305, 34, 124, 132, 34, "tall_cylindrical", "estimated"),
            _jar_cap_spec("3kg", 204, 275, 34, 126, 134, 34, "short_wide_tub", "estimated"),
            _jar_cap_spec("4kg", 206, 260, 32, 128, 136, 35, "handle_jar", "verified"),
            _jar_cap_spec("5kg", 226, 310, 36, 132, 140, 36, "handle_jar", "estimated"),
        ],
    },
    {
        "id": "mass_gainer_jar", "name": "Mass Gainer Jar", "group": "Jars", "category_key": "product_label",
        "packaging_cat": "mass_gainer", "thumbnail": "/static/models/packaging/thumbnails/jar.png",
        "default_capacity": "3kg",
        "capacities": [
            _jar_cap_spec("500g", 108, 162, 22, 88, 94, 25, "broad_shoulder", "verified"),
            _jar_cap_spec("1kg", 150, 248, 28, 118, 124, 30, "broad_shoulder", "verified"),
            _jar_cap_spec("2kg", 198, 287, 34, 124, 132, 34, "broad_shoulder", "verified"),
            _jar_cap_spec("3kg", 204, 275, 34, 126, 134, 34, "short_wide_tub", "estimated"),
            _jar_cap_spec("4kg", 206, 260, 32, 128, 136, 35, "handle_jar", "verified"),
            _jar_cap_spec("5kg", 226, 310, 36, 132, 140, 36, "handle_jar", "estimated"),
            _jar_cap_spec("6kg", 240, 330, 38, 136, 144, 38, "handle_jar", "estimated"),
        ],
    },
    {
        "id": "creatine_jar", "name": "Creatine Jar", "group": "Jars", "category_key": "product_label",
        "packaging_cat": "creatine", "thumbnail": "/static/models/packaging/thumbnails/jar.png",
        "default_capacity": "250g",
        "capacities": [
            _jar_cap_spec("50g", 52, 74, 10, 44, 48, 16, "straight_body", "estimated"),
            _jar_cap_spec("100g", 60, 91, 14, 52, 56, 18, "tall_cylindrical", "verified"),
            _jar_cap_spec("150g", 75, 102, 15, 64, 68, 20, "straight_body", "estimated"),
            _jar_cap_spec("200g", 75, 114, 16, 64, 68, 20, "tall_cylindrical", "estimated"),
            _jar_cap_spec("250g", 75, 128, 16, 64, 68, 20, "tall_cylindrical", "verified"),
            _jar_cap_spec("300g", 83, 155, 18, 70, 75, 22, "broad_shoulder", "verified"),
            _jar_cap_spec("500g", 108, 162, 22, 88, 94, 25, "broad_shoulder", "verified"),
            _jar_cap_spec("1kg", 150, 248, 28, 118, 124, 30, "broad_shoulder", "verified"),
        ],
    },
    {
        "id": "preworkout_jar", "name": "Pre-workout Jar", "group": "Jars", "category_key": "product_label",
        "packaging_cat": "preworkout", "thumbnail": "/static/models/packaging/thumbnails/jar.png",
        "default_capacity": "300g",
        "capacities": [
            _jar_cap_spec("100g", 60, 91, 14, 52, 56, 18, "tall_cylindrical", "verified"),
            _jar_cap_spec("150g", 75, 102, 15, 64, 68, 20, "straight_body", "estimated"),
            _jar_cap_spec("200g", 75, 114, 16, 64, 68, 20, "tall_cylindrical", "estimated"),
            _jar_cap_spec("250g", 75, 128, 16, 64, 68, 20, "tall_cylindrical", "verified"),
            _jar_cap_spec("300g", 83, 155, 18, 70, 75, 22, "broad_shoulder", "verified"),
            _jar_cap_spec("400g", 96, 158, 20, 80, 86, 24, "broad_shoulder", "estimated"),
            _jar_cap_spec("500g", 108, 162, 22, 88, 94, 25, "broad_shoulder", "verified"),
        ],
    },
    {
        "id": "bcaa_eaa_jar", "name": "BCAA / EAA Jar", "group": "Jars", "category_key": "product_label",
        "packaging_cat": "bcaa", "thumbnail": "/static/models/packaging/thumbnails/jar.png",
        "default_capacity": "300g",
        "capacities": [
            _jar_cap_spec("100g", 60, 91, 14, 52, 56, 18, "tall_cylindrical", "verified"),
            _jar_cap_spec("200g", 75, 114, 16, 64, 68, 20, "tall_cylindrical", "estimated"),
            _jar_cap_spec("250g", 75, 128, 16, 64, 68, 20, "tall_cylindrical", "verified"),
            _jar_cap_spec("300g", 83, 155, 18, 70, 75, 22, "broad_shoulder", "verified"),
            _jar_cap_spec("400g", 96, 158, 20, 80, 86, 24, "broad_shoulder", "estimated"),
            _jar_cap_spec("500g", 108, 162, 22, 88, 94, 25, "broad_shoulder", "verified"),
            _jar_cap_spec("1kg", 150, 248, 28, 118, 124, 30, "broad_shoulder", "verified"),
        ],
    },
    {
        "id": "capsule_bottle", "name": "Capsule Bottle", "group": "Bottles", "category_key": "bottle_label",
        "packaging_cat": "bottle", "thumbnail": "/static/models/packaging/thumbnails/bottle.png",
        "default_capacity": "60",
        "capacities": [
            _bottle_cap_spec("30", 46, 84, 14, 34, 38, 16, "packer_bottle"),
            _bottle_cap_spec("60", 54, 102, 16, 38, 42, 18, "packer_bottle"),
            _bottle_cap_spec("90", 60, 112, 18, 42, 46, 19, "packer_bottle"),
            _bottle_cap_spec("120", 66, 124, 19, 46, 50, 20, "packer_bottle"),
            _bottle_cap_spec("180", 74, 140, 21, 52, 56, 22, "packer_bottle"),
            _bottle_cap_spec("240", 80, 154, 22, 56, 60, 23, "packer_bottle"),
            _bottle_cap_spec("300", 86, 168, 24, 58, 62, 24, "packer_bottle"),
        ],
    },
    {
        "id": "tablet_bottle", "name": "Tablet Bottle", "group": "Bottles", "category_key": "bottle_label",
        "packaging_cat": "bottle", "thumbnail": "/static/models/packaging/thumbnails/bottle.png",
        "default_capacity": "60",
        "capacities": [
            _bottle_cap_spec("30", 44, 80, 13, 32, 36, 15, "packer_bottle"),
            _bottle_cap_spec("60", 52, 98, 15, 38, 42, 17, "packer_bottle"),
            _bottle_cap_spec("90", 58, 108, 17, 40, 44, 18, "packer_bottle"),
            _bottle_cap_spec("120", 64, 118, 18, 44, 48, 19, "packer_bottle"),
            _bottle_cap_spec("180", 72, 134, 20, 50, 54, 21, "packer_bottle"),
            _bottle_cap_spec("240", 78, 148, 22, 54, 58, 22, "packer_bottle"),
            _bottle_cap_spec("300", 84, 162, 23, 56, 60, 23, "packer_bottle"),
        ],
    },
    {
        "id": "liquid_bottle", "name": "Liquid Bottle", "group": "Bottles", "category_key": "bottle_label",
        "packaging_cat": "bottle", "thumbnail": "/static/models/packaging/thumbnails/bottle.png",
        "default_capacity": "500ml",
        "capacities": [
            _bottle_cap_spec("30ml", 32, 78, 14, 18, 22, 16, "liquid_bottle"),
            _bottle_cap_spec("60ml", 38, 96, 16, 20, 24, 17, "liquid_bottle"),
            _bottle_cap_spec("100ml", 44, 118, 18, 22, 26, 18, "liquid_bottle"),
            _bottle_cap_spec("200ml", 54, 148, 22, 26, 30, 20, "liquid_bottle"),
            _bottle_cap_spec("250ml", 58, 162, 24, 28, 32, 20, "liquid_bottle"),
            _bottle_cap_spec("500ml", 70, 205, 28, 30, 34, 22, "liquid_bottle"),
            _bottle_cap_spec("1L", 86, 258, 34, 34, 38, 24, "liquid_bottle"),
            _bottle_cap_spec("2L", 108, 310, 40, 38, 42, 26, "liquid_bottle"),
        ],
    },
    {
        "id": "standup_pouch", "name": "Stand-up Pouch", "group": "Pouches", "category_key": "pouch_design",
        "packaging_cat": "pouch", "thumbnail": "/static/models/packaging/thumbnails/pouch.png",
        "default_capacity": "500g",
        "capacities": [
            _flat_cap_spec("50g", "pouch", 100, 150, 45, "standup_pouch"),
            _flat_cap_spec("100g", "pouch", 120, 180, 55, "standup_pouch"),
            _flat_cap_spec("250g", "pouch", 140, 210, 65, "standup_pouch"),
            _flat_cap_spec("500g", "pouch", 160, 240, 75, "standup_pouch"),
            _flat_cap_spec("1kg", "pouch", 200, 290, 90, "standup_pouch"),
            _flat_cap_spec("2kg", "pouch", 240, 340, 110, "standup_pouch"),
            _flat_cap_spec("3kg", "pouch", 270, 380, 120, "standup_pouch"),
            _flat_cap_spec("5kg", "pouch", 320, 440, 140, "standup_pouch"),
            _flat_cap_spec("10kg", "pouch", 380, 520, 160, "standup_pouch"),
        ],
    },
    {
        "id": "flat_bottom_pouch", "name": "Flat-bottom Pouch", "group": "Pouches", "category_key": "pouch_design",
        "packaging_cat": "pouch", "thumbnail": "/static/models/packaging/thumbnails/pouch.png",
        "default_capacity": "1kg",
        "capacities": [
            _flat_cap_spec("250g", "pouch", 130, 200, 70, "flat_bottom_pouch"),
            _flat_cap_spec("500g", "pouch", 155, 235, 85, "flat_bottom_pouch"),
            _flat_cap_spec("1kg", "pouch", 190, 285, 100, "flat_bottom_pouch"),
            _flat_cap_spec("2kg", "pouch", 230, 340, 120, "flat_bottom_pouch"),
            _flat_cap_spec("5kg", "pouch", 300, 430, 150, "flat_bottom_pouch"),
        ],
    },
    {
        "id": "side_gusset_pouch", "name": "Side-gusset Pouch", "group": "Pouches", "category_key": "pouch_design",
        "packaging_cat": "pouch", "thumbnail": "/static/models/packaging/thumbnails/pouch.png",
        "default_capacity": "500g",
        "capacities": [
            _flat_cap_spec("250g", "pouch", 110, 230, 65, "side_gusset_pouch"),
            _flat_cap_spec("500g", "pouch", 135, 270, 80, "side_gusset_pouch"),
            _flat_cap_spec("1kg", "pouch", 165, 320, 95, "side_gusset_pouch"),
            _flat_cap_spec("2kg", "pouch", 205, 380, 115, "side_gusset_pouch"),
            _flat_cap_spec("5kg", "pouch", 265, 470, 140, "side_gusset_pouch"),
        ],
    },
    {
        "id": "sachet", "name": "Sachet", "group": "Sachets", "category_key": "sachet_design",
        "packaging_cat": "sachet", "thumbnail": "/static/models/packaging/thumbnails/sachet.png",
        "default_capacity": "30g",
        "capacities": [
            _flat_cap_spec("2g", "sachet", 50, 75, 4, "sachet"),
            _flat_cap_spec("5g", "sachet", 55, 85, 5, "sachet"),
            _flat_cap_spec("10g", "sachet", 65, 95, 6, "sachet"),
            _flat_cap_spec("15g", "sachet", 70, 105, 8, "sachet"),
            _flat_cap_spec("20g", "sachet", 72, 110, 9, "sachet"),
            _flat_cap_spec("30g", "sachet", 75, 115, 10, "sachet"),
            _flat_cap_spec("35g", "sachet", 80, 125, 12, "sachet"),
            _flat_cap_spec("50g", "sachet", 90, 140, 14, "sachet"),
            _flat_cap_spec("100g", "sachet", 110, 165, 18, "sachet"),
        ],
    },
    {
        "id": "stick_pack", "name": "Stick Pack", "group": "Sachets", "category_key": "sachet_design",
        "packaging_cat": "sachet", "thumbnail": "/static/models/packaging/thumbnails/sachet.png",
        "default_capacity": "10g",
        "capacities": [
            _flat_cap_spec("2g", "sachet", 24, 95, 6, "stick_pack"),
            _flat_cap_spec("5g", "sachet", 28, 110, 8, "stick_pack"),
            _flat_cap_spec("10g", "sachet", 32, 125, 10, "stick_pack"),
            _flat_cap_spec("15g", "sachet", 36, 138, 12, "stick_pack"),
            _flat_cap_spec("20g", "sachet", 40, 150, 14, "stick_pack"),
        ],
    },
    {
        "id": "dropper_bottle", "name": "Dropper Bottle", "group": "Bottles", "category_key": "bottle_label",
        "packaging_cat": "bottle", "thumbnail": "/static/models/packaging/thumbnails/bottle.png",
        "default_capacity": "30ml",
        "capacities": [
            _bottle_cap_spec("10ml", 25, 68, 12, 14, 18, 22, "dropper_bottle"),
            _bottle_cap_spec("15ml", 28, 76, 13, 15, 19, 23, "dropper_bottle"),
            _bottle_cap_spec("30ml", 33, 92, 15, 18, 22, 25, "dropper_bottle"),
            _bottle_cap_spec("50ml", 38, 108, 17, 18, 22, 26, "dropper_bottle"),
            _bottle_cap_spec("100ml", 45, 128, 20, 20, 24, 28, "dropper_bottle"),
        ],
    },
    {
        "id": "cosmetic_jar", "name": "Cosmetic Jar", "group": "Jars", "category_key": "product_label",
        "packaging_cat": "jar", "thumbnail": "/static/models/packaging/thumbnails/jar.png",
        "default_capacity": "50g",
        "capacities": [
            _jar_cap_spec("30g", 54, 44, 6, 48, 52, 14, "short_wide_tub", "estimated"),
            _jar_cap_spec("50g", 62, 52, 7, 56, 60, 15, "short_wide_tub", "estimated"),
            _jar_cap_spec("100g", 74, 64, 8, 68, 72, 17, "short_wide_tub", "estimated"),
            _jar_cap_spec("200g", 90, 78, 10, 82, 86, 19, "short_wide_tub", "estimated"),
        ],
    },
    {
        "id": "carton_box", "name": "Carton Box", "group": "Boxes", "category_key": "box_packaging",
        "packaging_cat": "box", "thumbnail": "/static/models/packaging/thumbnails/box.png",
        "default_capacity": "Medium",
        "capacities": [
            _flat_cap_spec("Small", "box", 75, 120, 50, "carton_box"),
            _flat_cap_spec("Medium", "box", 110, 170, 75, "carton_box"),
            _flat_cap_spec("Large", "box", 150, 230, 105, "carton_box"),
            _flat_cap_spec("Display Box", "box", 240, 140, 160, "display_box"),
            _flat_cap_spec("Custom", "box", 140, 200, 90, "carton_box", "custom"),
        ],
    },
    {
        "id": "custom_packaging", "name": "Custom Packaging", "group": "Custom", "category_key": "custom_design",
        "packaging_cat": "whey", "thumbnail": "/static/models/packaging/thumbnails/jar.png",
        "default_capacity": "Custom",
        "capacities": [
            _jar_cap_spec("Custom", 140, 210, 24, 110, 116, 26, "broad_shoulder", "custom"),
        ],
    },
]


def _parse_aspect_ratio_value(ratio_str: str) -> float:
    """Parses '3.74:1' or '16:9' into numeric width/height float."""
    raw = (ratio_str or "3:1").strip().lower()
    if ":" in raw:
        parts = raw.split(":", 1)
        try:
            w = float(parts[0])
            h = float(parts[1])
            if w > 0 and h > 0:
                return w / h
        except ValueError:
            pass
    return 3.0


def _adapt_aspect_ratio_for_provider(ratio_str: str, allowed_ratios: Optional[List[str]] = None) -> str:
    """Maps any custom or ultra-wide ratio to the closest supported ratio for the selected model."""
    val = _parse_aspect_ratio_value(ratio_str)
    default_supported = [
        ("1:1", 1.0),
        ("3:1", 3.0),
        ("4:1", 4.0),
        ("16:9", 16.0 / 9.0),
        ("9:16", 9.0 / 16.0),
        ("4:3", 4.0 / 3.0),
        ("3:4", 3.0 / 4.0),
        ("2:3", 2.0 / 3.0),
    ]
    if allowed_ratios and "custom" not in allowed_ratios:
        parsed = []
        for r in allowed_ratios:
            if ":" in r:
                parsed.append((r, _parse_aspect_ratio_value(r)))
        if parsed:
            default_supported = parsed
    best_name, _ = min(default_supported, key=lambda item: abs(math.log(max(0.05, val) / item[1])))
    return best_name


def _query_previous_designs(user: Any, q: str = "", category: str = "", sort: str = "newest", page: int = 1, limit: int = 24) -> Dict[str, Any]:
    """Queries real stored designs from results_gallery_items, ai_gen_sessions, and SavedProject."""
    _ensure_ai_gen_table()
    ensure_results_table()
    uid = getattr(user, "id", 0) or 0
    cid = getattr(user, "company_id", None) or 0
    is_admin = bool(getattr(user, "is_admin_workspace_user", False))
    q_low = (q or "").strip().lower()
    cat_low = (category or "").strip().lower()

    items: List[Dict[str, Any]] = []
    seen_shas: set[str] = set()
    missing_ids: List[str] = []

    # Authoritative single-source query: ONLY validated, available, non-archived results/ items
    with sqlite3.connect(_db_path(), timeout=15) as conn:
        conn.row_factory = sqlite3.Row
        if is_admin:
            r_rows = conn.execute(
                "SELECT * FROM results_gallery_items WHERE availability='available' AND is_archived=0 ORDER BY created_at DESC"
            ).fetchall()
        else:
            r_rows = conn.execute(
                """
                SELECT * FROM results_gallery_items
                WHERE availability='available' AND is_archived=0
                  AND (is_shared_library=1 OR owner_user_id=? OR (? > 0 AND company_id=?))
                ORDER BY created_at DESC
                """,
                (uid, cid, cid),
            ).fetchall()

        for r in r_rows:
            d = dict(r)
            abs_orig = os.path.abspath(os.path.join(RESULTS_DIR, d["relative_path"].replace("/", os.sep)))
            if os.path.commonpath([RESULTS_DIR, abs_orig]) != RESULTS_DIR or not os.path.isfile(abs_orig):
                missing_ids.append(d["design_id"])
                continue
            sha = d.get("sha256") or d["design_id"]
            if sha in seen_shas:
                continue
            seen_shas.add(sha)

            encoded_orig = urllib.parse.quote(d["relative_path"], safe="/")
            img_url = f"/results-assets/{encoded_orig}"
            thumb_rel = (d.get("thumbnail_rel_path") or "").strip()
            thumb_abs = os.path.abspath(os.path.join(RESULTS_DIR, thumb_rel.replace("/", os.sep))) if thumb_rel else ""
            if thumb_rel and os.path.commonpath([RESULTS_DIR, thumb_abs]) == RESULTS_DIR and os.path.isfile(thumb_abs):
                thumb_url = f"/results-assets/{urllib.parse.quote(thumb_rel, safe='/')}"
            else:
                thumb_url = img_url

            items.append({
                "id": d["design_id"],
                "design_id": d["design_id"],
                "asset_id": d["asset_id"],
                "document_id": d.get("document_id") or "",
                "source": d.get("source_type") or "imported_results",
                "title": d.get("title") or d["original_filename"],
                "filename": d["original_filename"],
                "file_format": d.get("file_format") or "PNG",
                "width": int(d.get("width") or 0),
                "height": int(d.get("height") or 0),
                "prompt": d.get("prompt") or "",
                "category": d.get("category") or "imported",
                "style_preset": "sports_nutrition",
                "aspect_ratio": d.get("aspect_ratio") or "1:1",
                "width_mm": 245.0,
                "height_mm": 95.0,
                "image_url": img_url,
                "thumbnail_url": thumb_url,
                "asset_valid": True,
                "is_favourite": bool(d.get("is_favourite")),
                "project_id": d.get("project_id") or "",
                "packaging_config": {"category": "whey", "capacity": "1kg"},
                "created_at": d.get("created_at") or "",
            })

        if missing_ids:
            now_iso = datetime.utcnow().isoformat()
            for mid in missing_ids:
                conn.execute("UPDATE results_gallery_items SET availability='missing', updated_at=? WHERE design_id=?", (now_iso, mid))
            conn.commit()

    # Filter
    if q_low:
        items = [
            it for it in items
            if q_low in (it.get("title") or "").lower()
            or q_low in (it.get("filename") or "").lower()
            or q_low in (it.get("prompt") or "").lower()
            or q_low in (it.get("category") or "").lower()
        ]
    if cat_low == "favourites":
        items = [it for it in items if it.get("is_favourite")]
    elif cat_low and cat_low != "all":
        items = [
            it for it in items
            if cat_low in (it.get("category") or "").lower()
            or cat_low in str((it.get("packaging_config") or {}).get("category", "")).lower()
            or cat_low in (it.get("title") or "").lower()
        ]

    if sort == "oldest":
        items.sort(key=lambda it: it.get("created_at") or "")
    else:
        items.sort(key=lambda it: it.get("created_at") or "", reverse=True)

    total = len(items)
    page = max(1, int(page))
    limit = max(1, min(60, int(limit)))
    start = (page - 1) * limit
    return {
        "items": items[start:start + limit],
        "total": total,
        "page": page,
        "limit": limit,
        "has_more": (start + limit) < total,
    }


def _db_path() -> str:
    root = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(root, "instance", "app.db")


def _ensure_ai_gen_table() -> None:
    os.makedirs(os.path.dirname(_db_path()), exist_ok=True)
    with sqlite3.connect(_db_path(), timeout=15) as conn:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS ai_gen_sessions (
                id TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                company_id INTEGER DEFAULT 0,
                project_id TEXT DEFAULT '',
                title TEXT DEFAULT 'AI Packaging Concept',
                mode TEXT DEFAULT 'text_to_packaging',
                category TEXT DEFAULT 'product_label',
                style_preset TEXT DEFAULT 'sports_nutrition',
                prompt TEXT NOT NULL,
                enhanced_prompt TEXT DEFAULT '',
                negative_prompt TEXT DEFAULT '',
                provider TEXT DEFAULT 'auto',
                model TEXT DEFAULT '',
                aspect_ratio TEXT DEFAULT '3:1',
                width_mm REAL DEFAULT 245.0,
                height_mm REAL DEFAULT 95.0,
                product_info_json TEXT DEFAULT '{}',
                concepts_json TEXT DEFAULT '[]',
                selected_concept_id TEXT DEFAULT '',
                revisions_json TEXT DEFAULT '[]',
                packaging_config_json TEXT DEFAULT '{}',
                status TEXT DEFAULT 'completed',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_aigen_user ON ai_gen_sessions(user_id, created_at DESC)")
        conn.commit()


def _save_session_row(row: Dict[str, Any]) -> None:
    _ensure_ai_gen_table()
    with sqlite3.connect(_db_path(), timeout=15) as conn:
        conn.execute(
            """
            INSERT INTO ai_gen_sessions (
                id, user_id, company_id, project_id, title, mode, category, style_preset,
                prompt, enhanced_prompt, negative_prompt, provider, model, aspect_ratio,
                width_mm, height_mm, product_info_json, concepts_json, selected_concept_id,
                revisions_json, packaging_config_json, status, created_at, updated_at
            ) VALUES (
                :id, :user_id, :company_id, :project_id, :title, :mode, :category, :style_preset,
                :prompt, :enhanced_prompt, :negative_prompt, :provider, :model, :aspect_ratio,
                :width_mm, :height_mm, :product_info_json, :concepts_json, :selected_concept_id,
                :revisions_json, :packaging_config_json, :status, :created_at, :updated_at
            )
            ON CONFLICT(id) DO UPDATE SET
                project_id = excluded.project_id,
                concepts_json = excluded.concepts_json,
                selected_concept_id = excluded.selected_concept_id,
                revisions_json = excluded.revisions_json,
                packaging_config_json = excluded.packaging_config_json,
                status = excluded.status,
                updated_at = excluded.updated_at
            """,
            row,
        )
        conn.commit()


def _load_session_row(session_id: str, user_id: int, is_admin: bool = False) -> Dict[str, Any] | None:
    _ensure_ai_gen_table()
    with sqlite3.connect(_db_path(), timeout=15) as conn:
        conn.row_factory = sqlite3.Row
        r = conn.execute("SELECT * FROM ai_gen_sessions WHERE id = ?", (session_id,)).fetchone()
        if not r:
            return None
        if not is_admin and int(r["user_id"]) != int(user_id):
            return {"forbidden": True}
        d = dict(r)
        for k in ("product_info_json", "concepts_json", "revisions_json", "packaging_config_json"):
            try:
                d[k[:-5]] = json.loads(d.get(k) or ("[]" if "concepts" in k or "revisions" in k else "{}"))
            except Exception:
                d[k[:-5]] = [] if ("concepts" in k or "revisions" in k) else {}
        return d


def _list_user_sessions(user_id: int, limit: int = 12) -> List[Dict[str, Any]]:
    _ensure_ai_gen_table()
    with sqlite3.connect(_db_path(), timeout=15) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT * FROM ai_gen_sessions WHERE user_id = ? ORDER BY created_at DESC LIMIT ?",
            (int(user_id), int(limit)),
        ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        try:
            d["concepts"] = json.loads(d.get("concepts_json") or "[]")
        except Exception:
            d["concepts"] = []
        try:
            d["packaging_config"] = json.loads(d.get("packaging_config_json") or "{}")
        except Exception:
            d["packaging_config"] = {}
        try:
            d["product_info"] = json.loads(d.get("product_info_json") or "{}")
        except Exception:
            d["product_info"] = {}
        out.append(d)
    return out


def _compose_flat_packaging_prompt(
    user_prompt: str,
    category: str,
    style_preset: str,
    mode: str,
    product_info: Dict[str, Any],
    aspect_ratio: str,
    brand_lock: bool = False,
    brand_kit: Dict[str, Any] | None = None,
) -> str:
    cat_meta = CATEGORY_DEFAULTS.get(category, CATEGORY_DEFAULTS["product_label"])
    style_meta = next((s for s in STYLE_PRESETS if s["id"] == style_preset), STYLE_PRESETS[1])

    parts = [
        f"FLAT 2D PRINT-READY PACKAGING ARTWORK ({cat_meta['label']}, aspect ratio {aspect_ratio}).",
        "CRITICAL: Generate ONLY a completely flat, orthographic 2D printable label/artwork layout. Do NOT render jars, bottles, pouches, 3D mockups, perspective angles, hands, or studio backgrounds.",
        f"Style direction ({style_meta['label']}): {style_meta['prompt_hint']}.",
        f"Mode: {mode.replace('_', ' ')}.",
        f"User instructions: {user_prompt}",
    ]

    info_lines = []
    for key, label in [
        ("brand_name", "Brand"),
        ("product_name", "Product Name"),
        ("flavour", "Flavour"),
        ("net_weight", "Net Weight"),
        ("serving_size", "Serving Size"),
        ("servings", "Servings Per Container"),
        ("tagline", "Tagline"),
        ("benefits", "Key Benefits"),
        ("directions", "Directions"),
        ("warnings", "Warnings"),
        ("manufacturer", "Manufacturer"),
    ]:
        val = (product_info.get(key) or "").strip()
        if val:
            info_lines.append(f"{label}: {val}")
    if info_lines:
        parts.append("Authoritative product copy (preserve verbatim, do not invent claims): " + " | ".join(info_lines))

    if brand_lock and brand_kit:
        parts.append(
            f"Brand consistency lock: Brand '{brand_kit.get('name', '')}', primary color {brand_kit.get('primary_color', '#9BC028')}, "
            f"secondary color {brand_kit.get('secondary_color', '#202820')}, font '{brand_kit.get('font_family', 'Inter')}'."
        )

    return "\n".join(parts)


def _persist_generated_image(img_url: str, provider: str, model: str, prompt: str) -> Dict[str, Any]:
    raw_bytes = b""
    if img_url.startswith("data:image"):
        b64_data = img_url.split(",", 1)[1]
        raw_bytes = base64.b64decode(b64_data)
    elif img_url.startswith("/static/"):
        src_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), img_url.lstrip("/"))
        if os.path.isfile(src_path):
            with open(src_path, "rb") as sf:
                raw_bytes = sf.read()
    elif img_url.startswith("/results-assets/"):
        rel = img_url[len("/results-assets/"):].lstrip("/")
        src_path = os.path.abspath(os.path.join(RESULTS_DIR, rel.replace("/", os.sep)))
        if os.path.commonpath([RESULTS_DIR, src_path]) == RESULTS_DIR and os.path.isfile(src_path):
            with open(src_path, "rb") as sf:
                raw_bytes = sf.read()
    else:
        r_img = requests.get(img_url, timeout=30)
        if r_img.status_code == 200:
            raw_bytes = r_img.content

    uid = getattr(current_user, "id", 0) or 0
    cid = getattr(current_user, "company_id", None) or 0
    saved = save_generated_image_to_results(
        raw_bytes,
        ext=".png",
        prefix=f"aigen_{provider}",
        title=(prompt[:48] or "AI Packaging Design").strip(),
        prompt=prompt,
        provider=provider,
        model=model,
        owner_user_id=uid,
        company_id=cid,
    )

    try:
        db_img = UploadedImage(
            filename=saved["filename"],
            original_name=f"AI Generator ({provider} / {model})",
            file_path=os.path.join(RESULTS_DIR, saved["relative_path"].replace("/", os.sep)),
            description=prompt[:200],
            width=saved["width"],
            height=saved["height"],
        )
        db.session.add(db_img)
        db.session.flush()
        db.session.add(JobHistory(
            image_id=db_img.id,
            prompt=prompt[:500],
            result_filename=saved["filename"],
            api_provider=provider,
            mode="ai_generator",
        ))
        db.session.commit()
    except Exception:
        db.session.rollback()

    return {
        "concept_id": f"cpt_{uuid.uuid4().hex[:10]}",
        "design_id": saved["design_id"],
        "document_id": saved["document_id"],
        "image_url": saved["image_url"],
        "thumbnail_url": saved["thumbnail_url"],
        "filename": saved["filename"],
        "width": saved["width"],
        "height": saved["height"],
        "provider": provider,
        "model": model,
        "created_at": datetime.utcnow().isoformat(),
    }


@ai_gen_bp.route("/ai-design-generator", methods=["GET"])
@login_required
def ai_design_generator_page():
    """Independent AI Packaging Design Generator Studio workspace."""
    is_customer = getattr(current_user, "role", "CUSTOMER") == "CUSTOMER"
    return render_template(
        "ai_generator.html",
        workspace_mode="customer" if is_customer else "admin",
    )


@ai_gen_bp.route("/design-studio", methods=["GET"])
@login_required
def design_studio_page():
    """Dedicated Design Studio route preserving all existing CorelDRAW-style editor features."""
    is_customer = getattr(current_user, "role", "CUSTOMER") == "CUSTOMER"
    proj_id = (request.args.get("project_id") or "").strip()
    return render_template(
        "index.html",
        workspace_mode="customer" if is_customer else "admin",
        initial_project_id=proj_id,
    )


@ai_gen_bp.route("/api/ai-generator/bootstrap", methods=["GET"])
@login_required
def api_ai_generator_bootstrap():
    providers = ai_provider_service.get_provider_status()
    manifest_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "models", "packaging", "manifest.json")
    catalogue = get_enriched_packaging_manifest(manifest_path)
    cid = getattr(current_user, "company_id", None) or 0
    kit = BrandKitProfile.query.filter_by(company_id=cid).first() if cid else None
    history = _list_user_sessions(current_user.id, limit=12)
    previous_designs = _query_previous_designs(current_user, page=1, limit=12)
    return jsonify({
        "success": True,
        "providers": providers,
        "categories": CATEGORY_DEFAULTS,
        "styles": STYLE_PRESETS,
        "packaging_catalogue": catalogue,
        "packaging_library": PACKAGING_MODEL_LIBRARY,
        "aspect_ratios": ASPECT_RATIO_PRESETS,
        "size_presets": PHYSICAL_SIZE_PRESETS,
        "brand_kit": kit.to_dict() if kit else None,
        "history": history,
        "previous_designs": previous_designs,
    }), 200


@ai_gen_bp.route("/results-assets/<path:rel_path>", methods=["GET"])
@login_required
def serve_results_asset(rel_path: str):
    """Authenticated, path-traversal-safe serving for managed results/ artwork & thumbnails."""
    clean_rel = (rel_path or "").lstrip("/").replace("/", os.sep)
    target = os.path.abspath(os.path.join(RESULTS_DIR, clean_rel))
    if os.path.commonpath([RESULTS_DIR, target]) != RESULTS_DIR or not os.path.isfile(target):
        return jsonify({"error": "Artwork not found"}), 404
    resp = make_response(send_file(target))
    resp.headers["Cache-Control"] = "private, max-age=86400"
    return resp


@ai_gen_bp.route("/api/ai-generator/results/sync", methods=["POST"])
@login_required
def api_ai_generator_results_sync():
    stats = sync_results_folder(rebuild_thumbnails=False, wait=True)
    return jsonify({"success": True, "stats": stats}), 200


@ai_gen_bp.route("/api/ai-generator/results/<design_id>/favourite", methods=["POST"])
@login_required
def api_ai_generator_results_favourite(design_id: str):
    ensure_results_table()
    with sqlite3.connect(_db_path(), timeout=15) as conn:
        row = conn.execute("SELECT is_favourite FROM results_gallery_items WHERE design_id = ?", (design_id,)).fetchone()
        if not row:
            return jsonify({"success": False, "error": "Design not found"}), 404
        new_val = 0 if row[0] else 1
        conn.execute(
            "UPDATE results_gallery_items SET is_favourite = ?, updated_at = ? WHERE design_id = ?",
            (new_val, datetime.utcnow().isoformat(), design_id),
        )
        conn.commit()
    return jsonify({"success": True, "is_favourite": bool(new_val)}), 200


@ai_gen_bp.route("/api/ai-generator/results/<design_id>/rename", methods=["POST"])
@login_required
def api_ai_generator_results_rename(design_id: str):
    data = request.get_json(silent=True) or {}
    new_title = (data.get("title") or "").strip()[:120]
    if not new_title:
        return jsonify({"success": False, "error": "Title is required"}), 400
    ensure_results_table()
    with sqlite3.connect(_db_path(), timeout=15) as conn:
        cur = conn.execute(
            "UPDATE results_gallery_items SET title = ?, updated_at = ? WHERE design_id = ?",
            (new_title, datetime.utcnow().isoformat(), design_id),
        )
        conn.commit()
        if cur.rowcount == 0:
            return jsonify({"success": False, "error": "Design not found"}), 404
    return jsonify({"success": True, "title": new_title}), 200


@ai_gen_bp.route("/api/ai-generator/results/<design_id>/archive", methods=["POST"])
@login_required
def api_ai_generator_results_archive(design_id: str):
    ensure_results_table()
    with sqlite3.connect(_db_path(), timeout=15) as conn:
        cur = conn.execute(
            "UPDATE results_gallery_items SET is_archived = 1, updated_at = ? WHERE design_id = ?",
            (datetime.utcnow().isoformat(), design_id),
        )
        conn.commit()
        if cur.rowcount == 0:
            return jsonify({"success": False, "error": "Design not found"}), 404
    return jsonify({"success": True}), 200


@ai_gen_bp.route("/api/ai-generator/previous-designs", methods=["GET"])
@login_required
def api_ai_generator_previous_designs():
    if request.args.get("refresh") == "1":
        sync_results_folder(rebuild_thumbnails=False, wait=True)
    q = (request.args.get("q") or "").strip()
    category = (request.args.get("category") or "").strip()
    sort = (request.args.get("sort") or "newest").strip()
    page = int(request.args.get("page") or 1)
    limit = int(request.args.get("limit") or 18)
    data = _query_previous_designs(current_user, q=q, category=category, sort=sort, page=page, limit=limit)
    return jsonify({"success": True, **data}), 200


@ai_gen_bp.route("/api/ai-generator/providers", methods=["GET"])
@login_required
def api_ai_generator_providers():
    """Returns live provider & model availability from the central Python registry (never exposes API keys)."""
    providers = ai_provider_service.get_provider_status()
    return jsonify({"success": True, "providers": providers}), 200


@ai_gen_bp.route("/api/ai-generator/transcribe", methods=["POST"])
@login_required
def api_ai_generator_transcribe():
    """
    Lazy backend speech-to-text fallback for Gujarati, Hindi, English, and mixed-language voice prompts.
    Uses configured Gemini multimodal audio or OpenAI Whisper only when requested (zero startup load).
    """
    audio_file = request.files.get("audio")
    if not audio_file:
        return jsonify({"success": False, "error": "No audio recording received."}), 400

    audio_bytes = audio_file.read()
    if not audio_bytes or len(audio_bytes) < 256:
        return jsonify({"success": False, "error": "Recording is empty or too short. Please speak clearly and try again."}), 422
    if len(audio_bytes) > 10 * 1024 * 1024:
        return jsonify({"success": False, "error": "Audio recording exceeds 10 MB limit."}), 413

    mime_type = (audio_file.mimetype or "audio/webm").split(";")[0].strip().lower()
    allowed_mimes = {"audio/webm", "audio/wav", "audio/x-wav", "audio/ogg", "audio/mp4", "audio/mpeg", "audio/mp3"}
    if mime_type not in allowed_mimes:
        mime_type = "audio/webm"

    lang = (request.form.get("language") or "gu-IN").strip()
    lang_label_map = {
        "gu-IN": "Gujarati (or mixed Gujarati/Hindi/English)",
        "hi-IN": "Hindi (or mixed Hindi/English)",
        "en-IN": "Indian English (preserving brand and supplement terms)",
        "en-US": "English",
        "auto": "Gujarati, Hindi, or English (auto-detect)",
    }
    lang_hint = lang_label_map.get(lang, lang)

    # 1. Try configured Google Gemini multimodal audio (supports gu-IN, hi-IN, en-IN, mixed)
    gemini_key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    last_err = ""
    if gemini_key:
        b64_audio = base64.b64encode(audio_bytes).decode("ascii")
        prompt_txt = (
            f"Transcribe this spoken packaging design instruction accurately in {lang_hint}. "
            "Preserve brand names, product names, weights (e.g. 1kg, 250g, 60 capsules), and flavours. "
            "If the audio contains only silence or background noise with no speech, reply strictly with SILENCE. "
            "Otherwise return ONLY the spoken transcript text with no quotes or commentary."
        )
        for gem_model in ("gemini-3.5-flash-lite", "gemini-3.8-flash"):
            try:
                resp = requests.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{gem_model}:generateContent?key={gemini_key}",
                    json={
                        "contents": [{
                            "parts": [
                                {"text": prompt_txt},
                                {"inline_data": {"mime_type": mime_type, "data": b64_audio}},
                            ]
                        }]
                    },
                    timeout=30,
                )
                if resp.status_code == 200:
                    j = resp.json()
                    cands = j.get("candidates") or []
                    parts = (cands[0].get("content") or {}).get("parts") or [] if cands else []
                    transcript = "".join(p.get("text", "") for p in parts).strip()
                    if transcript.upper() == "SILENCE":
                        return jsonify({"success": False, "error": "No speech detected in recording. Please speak clearly and try again."}), 422
                    if transcript:
                        return jsonify({
                            "success": True,
                            "transcript": transcript,
                            "language": lang,
                            "engine": gem_model,
                        }), 200
                else:
                    err_j = resp.json().get("error", {}) if resp.headers.get("content-type", "").startswith("application/json") else {}
                    last_err = f"{gem_model}: HTTP {resp.status_code} {err_j.get('message', '')[:120]}"
            except Exception as exc:
                last_err = f"{gem_model}: {exc}"

    # 2. Fallback to configured OpenAI Whisper API
    openai_key = (os.environ.get("OPENAI_API_KEY") or "").strip()
    if openai_key:
        try:
            ext = "webm" if "webm" in mime_type else ("wav" if "wav" in mime_type else "mp3")
            iso_lang = lang.split("-")[0].lower() if lang != "auto" else None
            form_data = {"model": "whisper-1"}
            if iso_lang in ("gu", "hi", "en"):
                form_data["language"] = iso_lang
            resp = requests.post(
                "https://api.openai.com/v1/audio/transcriptions",
                headers={"Authorization": f"Bearer {openai_key}"},
                files={"file": (f"voice.{ext}", audio_bytes, mime_type)},
                data=form_data,
                timeout=30,
            )
            if resp.status_code == 200:
                transcript = (resp.json().get("text") or "").strip()
                if transcript:
                    return jsonify({
                        "success": True,
                        "transcript": transcript,
                        "language": lang,
                        "engine": "whisper-1",
                    }), 200
            else:
                err_j = resp.json().get("error", {}) if resp.headers.get("content-type", "").startswith("application/json") else {}
                last_err = f"whisper-1: HTTP {resp.status_code} {err_j.get('message', '')[:120]}"
        except Exception as exc:
            last_err = f"whisper-1: {exc}"

    return jsonify({
        "success": False,
        "error": last_err or "Backend speech transcription engine is unavailable or could not transcribe audio.",
    }), 503


@ai_gen_bp.route("/api/ai-generator/enhance-prompt", methods=["POST"])
@login_required
def api_ai_generator_enhance_prompt():
    data = request.get_json(silent=True) or {}
    raw_prompt = (data.get("prompt") or "").strip()
    if not raw_prompt:
        return jsonify({"success": False, "error": "Prompt text is required"}), 400
    aspect_ratio = data.get("aspect_ratio", "3:1")
    lang = data.get("language", "en-US")
    try:
        res = ai_provider_service.enhance_prompt_multilingual(raw_prompt, language=lang, aspect_ratio=aspect_ratio)
        return jsonify({
            "success": True,
            "enhanced_prompt": res.get("enhanced_prompt") or raw_prompt,
            "detected_language": res.get("detected_language", lang),
        }), 200
    except Exception as exc:
        return jsonify({"success": True, "enhanced_prompt": raw_prompt, "note": str(exc)}), 200


@ai_gen_bp.route("/api/ai-generator/generate", methods=["POST"])
@login_required
def api_ai_generator_generate():
    data = request.get_json(silent=True) or {}
    raw_prompt = (data.get("prompt") or "").strip()
    if not raw_prompt:
        return jsonify({"success": False, "error": "Please describe your packaging design first."}), 400

    category = data.get("category", "product_label")
    style_preset = data.get("style_preset", "sports_nutrition")
    mode = data.get("mode", "text_to_packaging")
    provider_id = (data.get("provider") or "auto").strip()
    model_id = (data.get("model") or "").strip() or None
    selected_model_meta: Dict[str, Any] = {}
    if provider_id != "auto":
        providers = ai_provider_service.get_provider_status()
        matched_prov = next((p for p in providers if p.get("id") == provider_id), None)
        if not matched_prov:
            return jsonify({"success": False, "error": f"Unknown AI provider '{provider_id}'."}), 400
        if not matched_prov.get("is_configured"):
            return jsonify({"success": False, "error": f"{matched_prov.get('name', provider_id)} requires an API key in API Management."}), 400
        if not matched_prov.get("is_enabled"):
            return jsonify({"success": False, "error": f"{matched_prov.get('name', provider_id)} is currently disabled in API Management."}), 400
        if model_id:
            selected_model_meta = next((m for m in (matched_prov.get("models") or []) if m.get("id") == model_id), {})
            if not selected_model_meta:
                return jsonify({"success": False, "error": f"Model '{model_id}' is not supported by {matched_prov.get('name', provider_id)}."}), 400
            if selected_model_meta.get("type") == "digitize":
                return jsonify({
                    "success": False,
                    "error": f"{selected_model_meta.get('name', model_id)} supports layout digitization/editing rather than text-to-image generation. Please select an image generation model or Auto Select.",
                }), 400
    aspect_ratio = data.get("aspect_ratio") or CATEGORY_DEFAULTS.get(category, {}).get("aspect_ratio", "3:1")
    provider_aspect_ratio = _adapt_aspect_ratio_for_provider(aspect_ratio, selected_model_meta.get("aspect_ratios"))
    quality = data.get("quality", "High")
    concepts_count = max(1, min(4, int(data.get("concepts_count") or 1)))
    negative_prompt = (data.get("negative_prompt") or "3d jar, bottle mockup, perspective, blurry text, watermark").strip()
    reference_images = data.get("reference_images") or []
    product_info = data.get("product_info") or {}
    brand_lock = bool(data.get("brand_lock", False))
    width_mm = float(data.get("width_mm") or CATEGORY_DEFAULTS.get(category, {}).get("width_mm", 245.0))
    height_mm = float(data.get("height_mm") or CATEGORY_DEFAULTS.get(category, {}).get("height_mm", 95.0))
    incoming_pkg_cfg = data.get("packaging_config") or {}

    cid = getattr(current_user, "company_id", None) or 0
    kit = BrandKitProfile.query.filter_by(company_id=cid).first() if cid else None
    full_prompt = _compose_flat_packaging_prompt(
        raw_prompt, category, style_preset, mode, product_info, aspect_ratio,
        brand_lock=brand_lock, brand_kit=kit.to_dict() if kit else None,
    )

    concepts: List[Dict[str, Any]] = []
    errors: List[str] = []
    for idx in range(concepts_count):
        var_suffix = "" if idx == 0 else f"\nVariation #{idx + 1}: distinct layout composition and accent hierarchy while keeping all product details intact."
        try:
            res = ai_provider_service.generate_packaging_artwork(
                prompt=full_prompt + var_suffix,
                provider_id=provider_id,
                model_id=model_id,
                aspect_ratio=provider_aspect_ratio,
                quality=quality,
                output_count=1,
                negative_prompt=negative_prompt,
                reference_images=reference_images,
            )
            img_url = res.get("image_url") or ""
            if not img_url and res.get("images"):
                img_url = res["images"][0]
            if img_url:
                cpt = _persist_generated_image(
                    img_url,
                    res.get("provider", provider_id),
                    res.get("model", model_id or ""),
                    raw_prompt,
                )
                concepts.append(cpt)
            else:
                errors.append(res.get("error") or f"Concept {idx + 1} returned no image")
        except Exception as exc:
            errors.append(str(exc))

    if not concepts:
        return jsonify({
            "success": False,
            "error": errors[0] if errors else "AI generation failed; no concepts produced.",
            "errors": errors,
        }), 502

    now_iso = datetime.utcnow().isoformat()
    sess_id = f"aigen_{uuid.uuid4().hex[:12]}"
    cat_def = CATEGORY_DEFAULTS.get(category, CATEGORY_DEFAULTS["product_label"])
    pkg_cfg = {
        "model_id": incoming_pkg_cfg.get("model_id") or "protein_jar",
        "category": incoming_pkg_cfg.get("category") or cat_def["packaging_cat"],
        "packaging_type": incoming_pkg_cfg.get("packaging_type") or "jar",
        "capacity": incoming_pkg_cfg.get("capacity") or cat_def["capacity"],
        "dia_mm": incoming_pkg_cfg.get("dia_mm") or 150.0,
        "h_mm": incoming_pkg_cfg.get("h_mm") or 248.0,
        "w_mm": incoming_pkg_cfg.get("w_mm") or 150.0,
        "depth_mm": incoming_pkg_cfg.get("depth_mm") or 150.0,
        "shoulder_h_mm": incoming_pkg_cfg.get("shoulder_h_mm") or 28.0,
        "neck_dia_mm": incoming_pkg_cfg.get("neck_dia_mm") or 118.0,
        "cap_dia_mm": incoming_pkg_cfg.get("cap_dia_mm") or 124.0,
        "cap_h_mm": incoming_pkg_cfg.get("cap_h_mm") or 30.0,
        "style": incoming_pkg_cfg.get("style") or "broad_shoulder",
        "material": incoming_pkg_cfg.get("material") or "matte_plastic",
        "body_color": incoming_pkg_cfg.get("body_color") or "#18181b",
        "cap_color": incoming_pkg_cfg.get("cap_color") or "#111827",
    }
    title = (product_info.get("product_name") or raw_prompt[:42] or "AI Packaging Design").strip()

    row = {
        "id": sess_id,
        "user_id": current_user.id,
        "company_id": cid,
        "project_id": "",
        "title": title,
        "mode": mode,
        "category": category,
        "style_preset": style_preset,
        "prompt": raw_prompt,
        "enhanced_prompt": full_prompt,
        "negative_prompt": negative_prompt,
        "provider": concepts[0]["provider"],
        "model": concepts[0]["model"],
        "aspect_ratio": aspect_ratio,
        "width_mm": width_mm,
        "height_mm": height_mm,
        "product_info_json": json.dumps(product_info),
        "concepts_json": json.dumps(concepts),
        "selected_concept_id": concepts[0]["concept_id"],
        "revisions_json": "[]",
        "packaging_config_json": json.dumps(pkg_cfg),
        "status": "completed",
        "created_at": now_iso,
        "updated_at": now_iso,
    }
    _save_session_row(row)

    return jsonify({
        "success": True,
        "session": {
            "id": sess_id,
            "title": title,
            "category": category,
            "style_preset": style_preset,
            "aspect_ratio": aspect_ratio,
            "width_mm": width_mm,
            "height_mm": height_mm,
            "concepts": concepts,
            "selected_concept_id": concepts[0]["concept_id"],
            "packaging_config": pkg_cfg,
            "product_info": product_info,
            "revisions": [],
        },
        "warnings": errors,
    }), 200


@ai_gen_bp.route("/api/ai-generator/edit", methods=["POST"])
@login_required
def api_ai_generator_edit():
    data = request.get_json(silent=True) or {}
    session_id = (data.get("session_id") or "").strip()
    concept_id = (data.get("concept_id") or "").strip()
    instruction = (data.get("instruction") or "").strip()
    provider_id = (data.get("provider") or "auto").strip()
    if not instruction:
        return jsonify({"success": False, "error": "Edit instruction is required."}), 400

    is_admin = bool(getattr(current_user, "is_admin_workspace_user", False))
    sess = _load_session_row(session_id, current_user.id, is_admin=is_admin) if session_id else None
    if sess and sess.get("forbidden"):
        return jsonify({"success": False, "error": "Forbidden"}), 403

    image_url = (data.get("image_url") or "").strip()
    if sess and not image_url:
        cpts = sess.get("concepts") or []
        match = next((c for c in cpts if c["concept_id"] == concept_id), cpts[0] if cpts else None)
        if match:
            image_url = match["image_url"]
    if not image_url:
        return jsonify({"success": False, "error": "Source concept image is required."}), 400

    # Read source image bytes as data URL for provider edit
    root = os.path.dirname(os.path.abspath(__file__))
    img_data_url = image_url
    if image_url.startswith("/static/"):
        fpath = os.path.join(root, image_url.lstrip("/"))
        if os.path.isfile(fpath):
            with open(fpath, "rb") as f:
                img_data_url = "data:image/png;base64," + base64.b64encode(f.read()).decode("ascii")

    try:
        res = ai_provider_service.edit_packaging_artwork(
            image_data_url=img_data_url,
            prompt=f"Apply localized packaging label edit while preserving unselected typography and layout: {instruction}",
            provider_id="nanobanana" if provider_id == "auto" else provider_id,
        )
        edited_url = res.get("edited_image_url") or res.get("image_url") or ""
        if not edited_url:
            return jsonify({"success": False, "error": res.get("error") or "AI edit returned no image"}), 502

        new_cpt = _persist_generated_image(edited_url, res.get("provider", provider_id), res.get("model", ""), instruction)
        rev = {
            "revision_id": f"rev_{uuid.uuid4().hex[:8]}",
            "instruction": instruction,
            "before_url": image_url,
            "after_url": new_cpt["image_url"],
            "concept_id": new_cpt["concept_id"],
            "created_at": datetime.utcnow().isoformat(),
        }
        if sess:
            cpts = sess.get("concepts") or []
            cpts.append(new_cpt)
            revs = sess.get("revisions") or []
            revs.append(rev)
            sess["concepts_json"] = json.dumps(cpts)
            sess["revisions_json"] = json.dumps(revs)
            sess["selected_concept_id"] = new_cpt["concept_id"]
            sess["updated_at"] = datetime.utcnow().isoformat()
            _save_session_row(sess)

        return jsonify({"success": True, "concept": new_cpt, "revision": rev}), 200
    except Exception as exc:
        return jsonify({"success": False, "error": str(exc)}), 502


def _create_or_update_project_from_concept(data: Dict[str, Any]) -> SavedProject:
    title = (data.get("title") or "AI Packaging Design").strip()
    image_url = (data.get("image_url") or "").strip()
    session_id = (data.get("session_id") or "").strip()
    requested_pid = (data.get("project_id") or "").strip()
    width_mm = float(data.get("width_mm") or 245.0)
    height_mm = float(data.get("height_mm") or 95.0)
    category = data.get("category") or "Supplement Label"
    pkg_cfg = data.get("packaging_config") or {}
    product_info = data.get("product_info") or {}
    cid = getattr(current_user, "company_id", None)

    val = validate_image_asset(image_url)
    nat_w = int(val.get("width") or 1536)
    nat_h = int(val.get("height") or 512)
    checksum = val.get("checksum") or ""

    # Resolve existing linked project_id if session_id already has one (prevents duplicate records)
    existing_proj = None
    if requested_pid:
        existing_proj = db.session.get(SavedProject, requested_pid)
    if not existing_proj and session_id:
        with sqlite3.connect(_db_path(), timeout=10) as conn:
            row = conn.execute("SELECT project_id FROM ai_gen_sessions WHERE id = ?", (session_id,)).fetchone()
            if row and row[0]:
                existing_proj = db.session.get(SavedProject, row[0])

    proj_id = existing_proj.id if existing_proj else f"proj_{uuid.uuid4().hex[:12]}"
    doc_rec = register_or_update_document(
        project_id=proj_id,
        session_id=session_id,
        owner_user_id=current_user.id,
        company_id=cid or 0,
        title=title,
        asset_url=image_url,
        thumbnail_url=image_url,
        width_px=nat_w,
        height_px=nat_h,
        width_mm=width_mm,
        height_mm=height_mm,
        aspect_ratio=f"{(width_mm / max(1.0, height_mm)):.2f}:1",
        packaging_profile_id=pkg_cfg.get("model_id") or "protein_jar",
        capacity=pkg_cfg.get("capacity") or "1kg",
        material_config=pkg_cfg,
    )

    canvas_json = json.dumps({
        "version": "5.3.1",
        "schema": "gomzi.doc.v1",
        "documentId": doc_rec["document_id"],
        "assetChecksum": checksum,
        "sourceFormat": "ai_generated",
        "width": nat_w,
        "height": nat_h,
        "physicalWidthMm": width_mm,
        "physicalHeightMm": height_mm,
        "backgroundImageUrl": image_url,
        "originalReferenceUrl": image_url,
        "productInfo": product_info,
        "packagingConfig": pkg_cfg,
        "objects": [],
    })

    if existing_proj:
        existing_proj.title = title
        existing_proj.canvas_json = canvas_json
        existing_proj.thumbnail = image_url
        existing_proj.dimensions = f"{width_mm} × {height_mm} mm"
        existing_proj.version_count = int(existing_proj.version_count or 1) + 1
        proj = existing_proj
    else:
        proj = SavedProject(
            id=proj_id,
            title=title,
            product=product_info.get("product_name") or category,
            container=f"{pkg_cfg.get('category', 'whey')} · {pkg_cfg.get('capacity', '1kg')}",
            brand_name=product_info.get("brand_name") or getattr(current_user, "company_name", None) or "My Brand",
            container_color=pkg_cfg.get("body_color") or "#18181b",
            canvas_json=canvas_json,
            thumbnail=image_url,
            company_id=cid,
            user_id=current_user.id,
            status="Draft",
            category=category,
            packaging_type=pkg_cfg.get("category") or "Jar",
            dimensions=f"{width_mm} × {height_mm} mm",
            version_count=1,
        )
        db.session.add(proj)

    db.session.add(DesignVersion(
        project_id=proj_id,
        version_number=proj.version_count or 1,
        created_by_user_id=current_user.id,
        canvas_json=canvas_json,
        thumbnail=image_url,
        notes="Synchronized from AI Design Generator Studio",
    ))
    db.session.commit()

    if session_id:
        with sqlite3.connect(_db_path(), timeout=10) as conn:
            conn.execute("UPDATE ai_gen_sessions SET project_id = ? WHERE id = ?", (proj_id, session_id))
            conn.execute("UPDATE results_gallery_items SET project_id = ? WHERE design_id = ?", (proj_id, session_id))
            conn.commit()
    return proj


@ai_gen_bp.route("/api/ai-generator/save-to-designs", methods=["POST"])
@login_required
def api_ai_generator_save_to_designs():
    data = request.get_json(silent=True) or {}
    if not (data.get("image_url") or "").strip():
        return jsonify({"success": False, "error": "Generated concept image_url is required."}), 400
    proj = _create_or_update_project_from_concept(data)
    return jsonify({"success": True, "project": proj.to_dict(include_canvas=False)}), 201


@ai_gen_bp.route("/api/ai-generator/open-in-studio", methods=["POST"])
@login_required
def api_ai_generator_open_in_studio():
    data = request.get_json(silent=True) or {}
    if not (data.get("image_url") or "").strip():
        return jsonify({"success": False, "error": "Generated concept image_url is required."}), 400
    proj = _create_or_update_project_from_concept(data)
    return jsonify({
        "success": True,
        "project_id": proj.id,
        "redirect_url": f"/design-studio?project_id={proj.id}",
    }), 201
