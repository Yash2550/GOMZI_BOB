"""
Centralized Commercial Packaging Digital Twin Registry & GLB 2.0 Validator for GOMZI BOB PRO.

Single authoritative source of truth for commercial packaging assets, verified supplier
specifications, printable label surfaces, UV mapping metadata, legacy model migration,
and binary GLB 2.0 integrity validation.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import struct
from typing import Any, Dict, List, Optional


VERIFICATION_LEVELS = (
    "MANUFACTURER_CAD_VERIFIED",
    "TECHNICAL_DRAWING_VERIFIED",
    "SUPPLIER_SPEC_VERIFIED",
    "PHYSICAL_SAMPLE_VERIFIED",
    "SCAN_VERIFIED",
    "PHOTO_RECONSTRUCTED",
    "PARAMETRIC_ESTIMATE",
    "LEGACY_UNVERIFIED",
)


def _compute_sha256(file_path: str) -> Optional[str]:
    if not file_path or not os.path.isfile(file_path):
        return None
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def validate_glb_file(file_path: str) -> Dict[str, Any]:
    """
    Parses and validates a binary GLB 2.0 file (header, JSON chunk, BIN chunk,
    meshes, POSITION/NORMAL/TEXCOORD_0 attributes, and physical bounding box).
    """
    if not file_path or not os.path.isfile(file_path):
        return {"valid": False, "error": "File not found", "path": file_path}

    size_bytes = os.path.getsize(file_path)
    if size_bytes < 20:
        return {"valid": False, "error": "File too small to be a valid GLB", "size_bytes": size_bytes}

    try:
        with open(file_path, "rb") as f:
            header = f.read(12)
            magic, version, total_length = struct.unpack("<4sII", header)
            if magic != b"glTF" or version != 2:
                return {"valid": False, "error": f"Invalid GLB header magic={magic!r} version={version}"}

            json_chunk = None
            has_bin_chunk = False
            while f.tell() < min(total_length, size_bytes):
                chunk_hdr = f.read(8)
                if len(chunk_hdr) < 8:
                    break
                chunk_len, chunk_type = struct.unpack("<I4s", chunk_hdr)
                if chunk_type == b"JSON":
                    raw_json = f.read(chunk_len)
                    json_chunk = json.loads(raw_json.decode("utf-8").rstrip("\x00 "))
                elif chunk_type == b"BIN\x00":
                    has_bin_chunk = chunk_len > 0
                    f.seek(chunk_len, os.SEEK_CUR)
                else:
                    f.seek(chunk_len, os.SEEK_CUR)

        if not isinstance(json_chunk, dict):
            return {"valid": False, "error": "Missing JSON chunk in GLB"}

        meshes = json_chunk.get("meshes") or []
        accessors = json_chunk.get("accessors") or []
        materials = json_chunk.get("materials") or []

        primitive_count = 0
        has_position = False
        has_normal = False
        has_uv = False
        bounds_min = [float("inf"), float("inf"), float("inf")]
        bounds_max = [float("-inf"), float("-inf"), float("-inf")]

        for mesh in meshes:
            for prim in mesh.get("primitives") or []:
                primitive_count += 1
                attrs = prim.get("attributes") or {}
                if "POSITION" in attrs:
                    has_position = True
                    acc_idx = attrs["POSITION"]
                    if 0 <= acc_idx < len(accessors):
                        acc = accessors[acc_idx]
                        amin = acc.get("min")
                        amax = acc.get("max")
                        if isinstance(amin, list) and len(amin) == 3:
                            for i in range(3):
                                bounds_min[i] = min(bounds_min[i], float(amin[i]))
                        if isinstance(amax, list) and len(amax) == 3:
                            for i in range(3):
                                bounds_max[i] = max(bounds_max[i], float(amax[i]))
                if "NORMAL" in attrs:
                    has_normal = True
                if "TEXCOORD_0" in attrs:
                    has_uv = True

        has_bounds = all(math.isfinite(v) for v in bounds_min + bounds_max)
        extent = [round(bounds_max[i] - bounds_min[i], 4) for i in range(3)] if has_bounds else None
        valid = bool(
            has_bin_chunk
            and len(meshes) > 0
            and primitive_count > 0
            and has_position
            and has_normal
            and has_uv
            and has_bounds
            and all(e > 0 for e in (extent or [0, 0, 0]))
        )

        return {
            "valid": valid,
            "size_bytes": size_bytes,
            "sha256": _compute_sha256(file_path),
            "mesh_count": len(meshes),
            "primitive_count": primitive_count,
            "material_count": len(materials),
            "has_position": has_position,
            "has_normal": has_normal,
            "has_uv": has_uv,
            "bounds_min": [round(v, 4) for v in bounds_min] if has_bounds else None,
            "bounds_max": [round(v, 4) for v in bounds_max] if has_bounds else None,
            "extent_units": extent,
        }
    except Exception as exc:
        return {"valid": False, "error": str(exc), "size_bytes": size_bytes}


# Verified commercial manufacturer reference models from published datasheets & catalogs
COMMERCIAL_DIGITAL_TWINS: List[Dict[str, Any]] = [
    {
        "asset_id": "twin_bluegreen_rpj300",
        "model_version": "1.0.0",
        "manufacturer": "BlueGreen Packaging",
        "supplier_sku": "RPJ300",
        "packaging_family": "jar",
        "display_name": "BlueGreen RPJ300 — 100g Wide-Mouth HDPE Jar (350 ml)",
        "source_url": "https://www.bluegreenpackaging.com/product/100gm-cylindrical-wide-mouth-supplement-jar",
        "source_license": "Public Supplier Datasheet Reference",
        "source_type": "SUPPLIER_DATASHEET",
        "verification_status": "SUPPLIER_SPEC_VERIFIED",
        "geometry_verification": "SUPPLIER_SPEC_VERIFIED",
        "uv_verification": "CALIBRATION_GRID_READY",
        "measurement_date": "2026-12-18",
        "dimensions_mm": {
            "overall_height": 85.0,
            "body_height": 71.0,
            "max_diameter": 77.0,
            "label_panel_diameter": 76.2,
            "neck_outer_diameter": 73.0,
            "shoulder_height": 8.0,
            "lid_diameter": 76.5,
            "lid_height": 14.0,
            "base_diameter": 75.0,
        },
        "neck_finish": "73-410",
        "closure_dimensions": {"type": "ribbed_screw", "diameter_mm": 76.5, "height_mm": 14.0, "rib_count": 72},
        "material": "HDPE",
        "nominal_capacity_ml": 300,
        "overflow_capacity_ml": 350,
        "printable_surfaces": {
            "front_wrap": {"width_mm": 233.0, "height_mm": 54.0, "diameter_mm": 76.2, "seam_gap_mm": 6.0, "bleed_mm": 3.0}
        },
        "uv_mapping": {"type": "cylindrical_label_panel", "seam_angle_deg": 180, "front_angle_deg": 0},
        "front_orientation": [0, 0, 1],
        "web_glb_path": "twins/bluegreen_rpj300.glb",
        "thumbnail_path": "/static/models/packaging/thumbnails/twins/twin_bluegreen_rpj300.png",
        "preset_links": ["jar_100g", "creatine_100g"],
        "notes": "Published specs: 85mm H, 77mm Dia, 73-410 neck, 350ml overflow; shoulder/lid transitions reconstructed parametrically within published envelope.",
    },
    {
        "asset_id": "twin_bluegreen_rpj1000",
        "model_version": "1.0.0",
        "manufacturer": "BlueGreen Packaging",
        "supplier_sku": "RPJ1000",
        "packaging_family": "jar",
        "display_name": "BlueGreen RPJ1000 — 1000cc Wide-Mouth HDPE Jar (1025 ml)",
        "source_url": "https://www.bluegreenpackaging.com/product/1000cc-cylindrical-wide-mouth-supplement-jar",
        "source_license": "Public Supplier Datasheet Reference",
        "source_type": "SUPPLIER_DATASHEET",
        "verification_status": "SUPPLIER_SPEC_VERIFIED",
        "geometry_verification": "SUPPLIER_SPEC_VERIFIED",
        "uv_verification": "CALIBRATION_GRID_READY",
        "measurement_date": "2026-12-18",
        "dimensions_mm": {
            "overall_height": 163.0,
            "body_height": 143.0,
            "max_diameter": 93.0,
            "label_panel_diameter": 92.2,
            "neck_outer_diameter": 89.0,
            "shoulder_height": 14.0,
            "lid_diameter": 92.5,
            "lid_height": 20.0,
            "base_diameter": 90.0,
        },
        "neck_finish": "89mm Wide-Mouth",
        "closure_dimensions": {"type": "ribbed_screw", "diameter_mm": 92.5, "height_mm": 20.0, "rib_count": 84},
        "material": "HDPE",
        "nominal_capacity_ml": 1000,
        "overflow_capacity_ml": 1025,
        "printable_surfaces": {
            "front_wrap": {"width_mm": 284.0, "height_mm": 115.0, "diameter_mm": 92.2, "seam_gap_mm": 6.0, "bleed_mm": 3.0}
        },
        "uv_mapping": {"type": "cylindrical_label_panel", "seam_angle_deg": 180, "front_angle_deg": 0},
        "front_orientation": [0, 0, 1],
        "web_glb_path": "twins/bluegreen_rpj1000.glb",
        "thumbnail_path": "/static/models/packaging/thumbnails/twins/twin_bluegreen_rpj1000.png",
        "preset_links": ["jar_500g"],
        "notes": "Published specs: 163mm H, 93mm Dia, 89mm neck, 1025ml overflow.",
    },
    {
        "asset_id": "twin_pranil_bpj1000",
        "model_version": "1.0.0",
        "manufacturer": "Pranil Polymers",
        "supplier_sku": "BPJ1000",
        "packaging_family": "jar",
        "display_name": "Pranil BPJ1000 — 1 kg Big Round Whey Jar (3850 ml)",
        "source_url": "https://www.pranilpolymers.com/products/1kg-round-whey-protein-jar-big",
        "source_license": "Public Supplier Datasheet Reference",
        "source_type": "SUPPLIER_DATASHEET",
        "verification_status": "SUPPLIER_SPEC_VERIFIED",
        "geometry_verification": "SUPPLIER_SPEC_VERIFIED",
        "uv_verification": "CALIBRATION_GRID_READY",
        "measurement_date": "2026-12-18",
        "dimensions_mm": {
            "overall_height": 248.0,
            "body_height": 220.0,
            "max_diameter": 150.0,
            "label_panel_diameter": 149.0,
            "neck_outer_diameter": 120.0,
            "shoulder_height": 24.0,
            "lid_diameter": 126.0,
            "lid_height": 28.0,
            "base_diameter": 144.0,
        },
        "neck_finish": "120mm",
        "closure_dimensions": {"type": "wide_mouth", "diameter_mm": 126.0, "height_mm": 28.0, "rib_count": 96},
        "material": "HDPE",
        "nominal_capacity_ml": 3500,
        "overflow_capacity_ml": 3850,
        "printable_surfaces": {
            "front_wrap": {"width_mm": 462.0, "height_mm": 172.0, "diameter_mm": 149.0, "seam_gap_mm": 6.0, "bleed_mm": 3.0}
        },
        "uv_mapping": {"type": "cylindrical_label_panel", "seam_angle_deg": 180, "front_angle_deg": 0},
        "front_orientation": [0, 0, 1],
        "web_glb_path": "twins/pranil_bpj1000.glb",
        "thumbnail_path": "/static/models/packaging/thumbnails/twins/twin_pranil_bpj1000.png",
        "preset_links": ["jar_1kg"],
        "notes": "Published specs: 248mm H, 150mm Dia, 120mm neck, 3850ml overflow.",
    },
    {
        "asset_id": "twin_pranil_bpj2000",
        "model_version": "1.0.0",
        "manufacturer": "Pranil Polymers",
        "supplier_sku": "BPJ2000",
        "packaging_family": "jar",
        "display_name": "Pranil BPJ2000 — 2 kg Big Round Whey Jar (7700 ml)",
        "source_url": "https://www.pranilpolymers.com/products/2kg-round-whey-protein-jar-big",
        "source_license": "Public Supplier Datasheet Reference",
        "source_type": "SUPPLIER_DATASHEET",
        "verification_status": "SUPPLIER_SPEC_VERIFIED",
        "geometry_verification": "SUPPLIER_SPEC_VERIFIED",
        "uv_verification": "CALIBRATION_GRID_READY",
        "measurement_date": "2026-12-18",
        "dimensions_mm": {
            "overall_height": 287.0,
            "body_height": 257.0,
            "max_diameter": 198.0,
            "label_panel_diameter": 197.0,
            "neck_outer_diameter": 120.0,
            "shoulder_height": 34.0,
            "lid_diameter": 128.0,
            "lid_height": 30.0,
            "base_diameter": 190.0,
        },
        "neck_finish": "120mm",
        "closure_dimensions": {"type": "wide_mouth", "diameter_mm": 128.0, "height_mm": 30.0, "rib_count": 96},
        "material": "HDPE",
        "nominal_capacity_ml": 7000,
        "overflow_capacity_ml": 7700,
        "printable_surfaces": {
            "front_wrap": {"width_mm": 612.0, "height_mm": 195.0, "diameter_mm": 197.0, "seam_gap_mm": 6.0, "bleed_mm": 3.0}
        },
        "uv_mapping": {"type": "cylindrical_label_panel", "seam_angle_deg": 180, "front_angle_deg": 0},
        "front_orientation": [0, 0, 1],
        "web_glb_path": "twins/pranil_bpj2000.glb",
        "thumbnail_path": "/static/models/packaging/thumbnails/twins/twin_pranil_bpj2000.png",
        "preset_links": ["jar_2kg", "jar_2_5kg"],
        "notes": "Published specs: 287mm H, 198mm Dia, 120mm neck, 7700ml overflow.",
    },
    {
        "asset_id": "twin_alpha_3552pet",
        "model_version": "1.0.0",
        "manufacturer": "Alpha Packaging",
        "supplier_sku": "3552PET",
        "packaging_family": "jar",
        "display_name": "Alpha 3552PET — 16 oz Clear PET Wide-Mouth Jar (552 ml)",
        "source_url": "https://store.illingcompany.com/wp-content/uploads/2021/09/3552PET.pdf",
        "source_license": "Public Engineering Drawing PDF Reference",
        "source_type": "ENGINEERING_DRAWING",
        "verification_status": "TECHNICAL_DRAWING_VERIFIED",
        "geometry_verification": "TECHNICAL_DRAWING_VERIFIED",
        "uv_verification": "CALIBRATION_GRID_READY",
        "measurement_date": "2026-12-18",
        "dimensions_mm": {
            "overall_height": 83.95,
            "body_height": 70.34,
            "max_diameter": 92.0,
            "label_panel_diameter": 91.5,
            "neck_outer_diameter": 89.0,
            "shoulder_height": 6.0,
            "lid_diameter": 91.5,
            "lid_height": 13.61,
            "base_diameter": 88.0,
        },
        "neck_finish": "89-400",
        "closure_dimensions": {"type": "ribbed_screw", "diameter_mm": 91.5, "height_mm": 13.61, "rib_count": 90},
        "material": "PET",
        "nominal_capacity_ml": 473,
        "overflow_capacity_ml": 552,
        "printable_surfaces": {
            "front_wrap": {"width_mm": 281.0, "height_mm": 62.4, "diameter_mm": 91.5, "seam_gap_mm": 6.0, "bleed_mm": 3.0}
        },
        "uv_mapping": {"type": "cylindrical_label_panel", "seam_angle_deg": 180, "front_angle_deg": 0},
        "front_orientation": [0, 0, 1],
        "web_glb_path": "twins/alpha_3552pet.glb",
        "thumbnail_path": "/static/models/packaging/thumbnails/twins/twin_alpha_3552pet.png",
        "preset_links": ["jar_250g"],
        "notes": "Engineering drawing: 83.95mm overall H, 70.34mm body H, 62.4mm max label panel H, 89-400 neck, 552 +- 11 ml overflow.",
    },
    {
        "asset_id": "twin_modern_plaspack_5lb",
        "model_version": "1.0.0",
        "manufacturer": "Modern Plaspack",
        "supplier_sku": "MP-5LB-HDPE",
        "packaging_family": "jar",
        "display_name": "Modern Plaspack — 5 lb Round HDPE Whey Jar (120mm Neck)",
        "source_url": "https://www.modernplaspack.com/whey-powder-packing-jar.html",
        "source_license": "Public Supplier Catalog Reference",
        "source_type": "SUPPLIER_CATALOG_PARTIAL",
        "verification_status": "PARAMETRIC_ESTIMATE",
        "geometry_verification": "PARAMETRIC_ESTIMATE",
        "uv_verification": "CALIBRATION_GRID_READY",
        "measurement_date": "2026-12-18",
        "dimensions_mm": {
            "overall_height": 274.0,
            "body_height": 243.0,
            "max_diameter": 168.0,
            "label_panel_diameter": 167.0,
            "neck_outer_diameter": 120.0,
            "shoulder_height": 30.0,
            "lid_diameter": 128.0,
            "lid_height": 31.0,
            "base_diameter": 162.0,
        },
        "neck_finish": "120mm",
        "closure_dimensions": {"type": "screw_cap", "diameter_mm": 128.0, "height_mm": 31.0, "rib_count": 96},
        "material": "HDPE",
        "nominal_capacity_ml": 5000,
        "overflow_capacity_ml": 5400,
        "printable_surfaces": {
            "front_wrap": {"width_mm": 518.0, "height_mm": 185.0, "diameter_mm": 167.0, "seam_gap_mm": 6.0, "bleed_mm": 3.0}
        },
        "uv_mapping": {"type": "cylindrical_label_panel", "seam_angle_deg": 180, "front_angle_deg": 0},
        "front_orientation": [0, 0, 1],
        "web_glb_path": "twins/modern_plaspack_5lb.glb",
        "thumbnail_path": "/static/models/packaging/thumbnails/twins/twin_modern_plaspack_5lb.png",
        "preset_links": ["jar_2_5kg"],
        "notes": "Published: Round HDPE, 120mm neck, Screw cap. Full height/diameter pending manufacturer drawing confirmation (marked PARAMETRIC_ESTIMATE).",
    },
    {
        "asset_id": "twin_pouch_160x240",
        "model_version": "1.0.0",
        "manufacturer": "GOMZI Flexible Spec (Parametric)",
        "supplier_sku": "GOMZI-DOYPACK-160x240",
        "packaging_family": "pouch",
        "display_name": "Stand-up Zipper Pouch — 160 × 240 mm (Doypack)",
        "source_url": "https://www.swisspac.com/",
        "source_license": "User-Specified Overall Dimensions + Parametric Seal/Gusset",
        "source_type": "PARAMETRIC_FLEXIBLE_TWIN",
        "verification_status": "PARAMETRIC_ESTIMATE",
        "geometry_verification": "PARAMETRIC_ESTIMATE",
        "uv_verification": "CALIBRATION_GRID_READY",
        "measurement_date": "2026-12-18",
        "dimensions_mm": {
            "overall_width": 160.0,
            "overall_height": 240.0,
            "filled_depth": 78.0,
            "film_thickness": 0.12,
            "top_seal_width": 16.0,
            "bottom_seal_width": 8.0,
            "side_seal_width": 7.0,
            "bottom_gusset_depth": 42.0,
            "zipper_position_from_top": 28.0,
            "tear_notch_from_top": 20.0,
            "corner_radius": 6.0,
        },
        "neck_finish": "Resealable Zipper",
        "closure_dimensions": {"type": "press_to_close_zipper", "height_mm": 11.0, "offset_from_top_mm": 28.0},
        "material": "MATTE_LAMINATED_FILM",
        "nominal_capacity_ml": 950,
        "overflow_capacity_ml": 1100,
        "printable_surfaces": {
            "front_panel": {"width_mm": 146.0, "height_mm": 196.0, "bleed_mm": 3.0},
            "back_panel": {"width_mm": 146.0, "height_mm": 196.0, "bleed_mm": 3.0},
            "bottom_gusset": {"width_mm": 140.0, "height_mm": 42.0, "bleed_mm": 2.0},
        },
        "uv_mapping": {"type": "independent_front_back_pouch", "front_material": "front_panel", "back_material": "back_panel"},
        "front_orientation": [0, 0, 1],
        "web_glb_path": "twins/pouch_160x240.glb",
        "thumbnail_path": "/static/models/packaging/thumbnails/twins/twin_pouch_160x240.png",
        "preset_links": ["pouch_500g"],
        "notes": "User-specified 160x240 mm overall dimensions; seal widths, bottom gusset, and filled curvature are PARAMETRIC_ESTIMATE pending supplier dieline.",
    },
    {
        "asset_id": "twin_pouch_flatbottom_500g",
        "model_version": "1.0.0",
        "manufacturer": "GOMZI Flexible Spec (Parametric)",
        "supplier_sku": "GOMZI-FLATBOTTOM-165x245",
        "packaging_family": "pouch",
        "display_name": "Flat-Bottom Box Pouch — 165 × 245 × 85 mm",
        "source_url": "https://www.uflexltd.com/",
        "source_license": "Parametric Flexible Profile",
        "source_type": "PARAMETRIC_FLEXIBLE_TWIN",
        "verification_status": "PARAMETRIC_ESTIMATE",
        "geometry_verification": "PARAMETRIC_ESTIMATE",
        "uv_verification": "CALIBRATION_GRID_READY",
        "measurement_date": "2026-12-18",
        "dimensions_mm": {
            "overall_width": 165.0,
            "overall_height": 245.0,
            "filled_depth": 85.0,
            "film_thickness": 0.14,
            "top_seal_width": 16.0,
            "bottom_seal_width": 8.0,
            "side_seal_width": 7.0,
            "side_gusset_depth": 85.0,
            "zipper_position_from_top": 28.0,
            "tear_notch_from_top": 20.0,
        },
        "neck_finish": "Pocket Zipper",
        "closure_dimensions": {"type": "pocket_zipper", "height_mm": 12.0, "offset_from_top_mm": 28.0},
        "material": "MATTE_LAMINATED_FILM",
        "nominal_capacity_ml": 1250,
        "overflow_capacity_ml": 1400,
        "printable_surfaces": {
            "front_panel": {"width_mm": 151.0, "height_mm": 204.0, "bleed_mm": 3.0},
            "back_panel": {"width_mm": 151.0, "height_mm": 204.0, "bleed_mm": 3.0},
        },
        "uv_mapping": {"type": "independent_front_back_pouch", "front_material": "front_panel", "back_material": "back_panel"},
        "front_orientation": [0, 0, 1],
        "web_glb_path": "twins/pouch_flatbottom_500g.glb",
        "thumbnail_path": "/static/models/packaging/thumbnails/twins/twin_pouch_flatbottom_500g.png",
        "preset_links": ["pouch_750g"],
        "notes": "Parametric flat-bottom box pouch with side gussets and independent front/back printable panels.",
    },
    {
        "asset_id": "twin_sachet_70x110_4seal",
        "model_version": "1.0.0",
        "manufacturer": "GOMZI Flexible Spec (Parametric)",
        "supplier_sku": "GOMZI-SACHET-4SEAL-70x110",
        "packaging_family": "sachet",
        "display_name": "4-Side-Seal Sachet — 70 × 110 mm",
        "source_url": "https://www.huhtamaki.com/",
        "source_license": "User-Specified Overall Dimensions + Parametric Seal",
        "source_type": "PARAMETRIC_FLEXIBLE_TWIN",
        "verification_status": "PARAMETRIC_ESTIMATE",
        "geometry_verification": "PARAMETRIC_ESTIMATE",
        "uv_verification": "CALIBRATION_GRID_READY",
        "measurement_date": "2026-12-18",
        "dimensions_mm": {
            "overall_width": 70.0,
            "overall_height": 110.0,
            "filled_depth": 14.0,
            "film_thickness": 0.09,
            "top_seal_width": 9.0,
            "bottom_seal_width": 9.0,
            "side_seal_width": 7.0,
            "tear_notch_from_top": 15.0,
        },
        "neck_finish": "4-Side Heat Seal + Tear Notch",
        "closure_dimensions": {"type": "heat_seal", "seal_width_mm": 7.0},
        "material": "ALUMINUM_FOIL_LAMINATE",
        "nominal_capacity_ml": 25,
        "overflow_capacity_ml": 32,
        "printable_surfaces": {
            "front_panel": {"width_mm": 56.0, "height_mm": 92.0, "bleed_mm": 2.0},
            "back_panel": {"width_mm": 56.0, "height_mm": 92.0, "bleed_mm": 2.0},
        },
        "uv_mapping": {"type": "independent_front_back_sachet", "front_material": "front_panel", "back_material": "back_panel"},
        "front_orientation": [0, 0, 1],
        "web_glb_path": "twins/sachet_70x110_4seal.glb",
        "thumbnail_path": "/static/models/packaging/thumbnails/twins/twin_sachet_70x110_4seal.png",
        "preset_links": ["sachet_10g", "sachet_30g"],
        "notes": "User-specified 70x110 mm 4-side-seal sachet with filled pillow thickness and independent front/back UVs (PARAMETRIC_ESTIMATE).",
    },
    {
        "asset_id": "twin_sachet_3seal_10g",
        "model_version": "1.0.0",
        "manufacturer": "GOMZI Flexible Spec (Parametric)",
        "supplier_sku": "GOMZI-SACHET-3SEAL-65x95",
        "packaging_family": "sachet",
        "display_name": "3-Side-Seal Sachet — 65 × 95 mm",
        "source_url": "https://www.amcor.com/",
        "source_license": "Parametric Flexible Profile",
        "source_type": "PARAMETRIC_FLEXIBLE_TWIN",
        "verification_status": "PARAMETRIC_ESTIMATE",
        "geometry_verification": "PARAMETRIC_ESTIMATE",
        "uv_verification": "CALIBRATION_GRID_READY",
        "measurement_date": "2026-12-18",
        "dimensions_mm": {
            "overall_width": 65.0,
            "overall_height": 95.0,
            "filled_depth": 12.0,
            "film_thickness": 0.09,
            "top_seal_width": 8.0,
            "bottom_seal_width": 8.0,
            "side_seal_width": 7.0,
            "tear_notch_from_top": 13.0,
        },
        "neck_finish": "3-Side Heat Seal + Folded Edge",
        "closure_dimensions": {"type": "three_side_seal", "seal_width_mm": 7.0},
        "material": "GLOSSY_LAMINATED_FILM",
        "nominal_capacity_ml": 20,
        "overflow_capacity_ml": 25,
        "printable_surfaces": {
            "front_panel": {"width_mm": 58.0, "height_mm": 79.0, "bleed_mm": 2.0},
            "back_panel": {"width_mm": 58.0, "height_mm": 79.0, "bleed_mm": 2.0},
        },
        "uv_mapping": {"type": "independent_front_back_sachet", "front_material": "front_panel", "back_material": "back_panel"},
        "front_orientation": [0, 0, 1],
        "web_glb_path": "twins/sachet_3seal_10g.glb",
        "thumbnail_path": "/static/models/packaging/thumbnails/twins/twin_sachet_3seal_10g.png",
        "preset_links": ["sachet_8g"],
        "notes": "Parametric 3-side-seal sachet with one folded vertical edge and filled pillow thickness.",
    },
    {
        "asset_id": "twin_stickpack_5g",
        "model_version": "1.0.0",
        "manufacturer": "GOMZI Flexible Spec (Parametric)",
        "supplier_sku": "GOMZI-STICK-32x120",
        "packaging_family": "sachet",
        "display_name": "Stick Pack — 32 × 120 mm (5 g)",
        "source_url": "https://www.constantiaflexibles.com/",
        "source_license": "Parametric Flexible Profile",
        "source_type": "PARAMETRIC_FLEXIBLE_TWIN",
        "verification_status": "PARAMETRIC_ESTIMATE",
        "geometry_verification": "PARAMETRIC_ESTIMATE",
        "uv_verification": "CALIBRATION_GRID_READY",
        "measurement_date": "2026-12-18",
        "dimensions_mm": {
            "overall_width": 32.0,
            "overall_height": 120.0,
            "filled_depth": 14.0,
            "film_thickness": 0.08,
            "top_seal_width": 10.0,
            "bottom_seal_width": 10.0,
            "centre_seal_width": 5.0,
            "tear_notch_from_top": 14.0,
        },
        "neck_finish": "Fin Centre Seal + Top/Bottom Crimp",
        "closure_dimensions": {"type": "stick_pack_crimp", "seal_width_mm": 10.0},
        "material": "METALLIZED_PET",
        "nominal_capacity_ml": 12,
        "overflow_capacity_ml": 16,
        "printable_surfaces": {
            "front_panel": {"width_mm": 30.0, "height_mm": 100.0, "bleed_mm": 2.0},
            "back_panel": {"width_mm": 30.0, "height_mm": 100.0, "bleed_mm": 2.0},
        },
        "uv_mapping": {"type": "independent_front_back_stickpack", "front_material": "front_panel", "back_material": "back_panel"},
        "front_orientation": [0, 0, 1],
        "web_glb_path": "twins/stickpack_5g.glb",
        "thumbnail_path": "/static/models/packaging/thumbnails/twins/twin_stickpack_5g.png",
        "preset_links": ["stickpack_5g"],
        "notes": "Parametric tubular stick pack with top/bottom heat crimp and independent front/back panels.",
    },
    {
        "asset_id": "twin_bottle_hdpe_225cc",
        "model_version": "1.0.0",
        "manufacturer": "GOMZI Rigid Spec (Parametric)",
        "supplier_sku": "GOMZI-HDPE-225CC-45400",
        "packaging_family": "bottle",
        "display_name": "225cc HDPE Packer Bottle — 45-400 Ribbed Cap",
        "source_url": "https://www.usplastic.com/",
        "source_license": "Parametric Rigid Bottle Profile",
        "source_type": "PARAMETRIC_RIGID_TWIN",
        "verification_status": "PARAMETRIC_ESTIMATE",
        "geometry_verification": "PARAMETRIC_ESTIMATE",
        "uv_verification": "CALIBRATION_GRID_READY",
        "measurement_date": "2026-12-18",
        "dimensions_mm": {
            "overall_height": 112.0,
            "body_height": 96.0,
            "max_diameter": 60.0,
            "label_panel_diameter": 59.4,
            "neck_outer_diameter": 45.0,
            "shoulder_height": 16.0,
            "lid_diameter": 48.0,
            "lid_height": 16.0,
            "base_diameter": 57.0,
        },
        "neck_finish": "45-400",
        "closure_dimensions": {"type": "ribbed_screw", "diameter_mm": 48.0, "height_mm": 16.0, "rib_count": 64},
        "material": "HDPE",
        "nominal_capacity_ml": 200,
        "overflow_capacity_ml": 225,
        "printable_surfaces": {
            "front_wrap": {"width_mm": 180.0, "height_mm": 64.0, "diameter_mm": 59.4, "seam_gap_mm": 6.0, "bleed_mm": 3.0}
        },
        "uv_mapping": {"type": "cylindrical_label_panel", "seam_angle_deg": 180, "front_angle_deg": 0},
        "front_orientation": [0, 0, 1],
        "web_glb_path": "twins/bottle_hdpe_225cc.glb",
        "thumbnail_path": "/static/models/packaging/thumbnails/twins/twin_bottle_hdpe_225cc.png",
        "preset_links": ["capsule_60"],
        "notes": "Parametric 225cc HDPE packer bottle with tapered shoulder and 45-400 ribbed screw cap.",
    },
    {
        "asset_id": "twin_carton_supplement_box",
        "model_version": "1.0.0",
        "manufacturer": "GOMZI Carton Spec (Parametric)",
        "supplier_sku": "GOMZI-CARTON-85x85x140",
        "packaging_family": "box",
        "display_name": "Folding Carton Box — 85 × 85 × 140 mm (Multi-Panel)",
        "source_url": "https://www.mondigroup.com/",
        "source_license": "Parametric Carton Dieline Profile",
        "source_type": "PARAMETRIC_CARTON_TWIN",
        "verification_status": "PARAMETRIC_ESTIMATE",
        "geometry_verification": "PARAMETRIC_ESTIMATE",
        "uv_verification": "CALIBRATION_GRID_READY",
        "measurement_date": "2026-12-18",
        "dimensions_mm": {
            "overall_width": 85.0,
            "overall_depth": 85.0,
            "overall_height": 140.0,
            "board_thickness": 0.45,
            "tuck_flap_height": 16.0,
        },
        "neck_finish": "Reverse Tuck Folding Carton",
        "closure_dimensions": {"type": "tuck_flap", "flap_height_mm": 16.0},
        "material": "PAPERBOARD",
        "nominal_capacity_ml": 1000,
        "overflow_capacity_ml": 1011,
        "printable_surfaces": {
            "front_panel": {"width_mm": 85.0, "height_mm": 140.0, "bleed_mm": 3.0},
            "back_panel": {"width_mm": 85.0, "height_mm": 140.0, "bleed_mm": 3.0},
            "left_panel": {"width_mm": 85.0, "height_mm": 140.0, "bleed_mm": 3.0},
            "right_panel": {"width_mm": 85.0, "height_mm": 140.0, "bleed_mm": 3.0},
            "top_panel": {"width_mm": 85.0, "height_mm": 85.0, "bleed_mm": 3.0},
            "bottom_panel": {"width_mm": 85.0, "height_mm": 85.0, "bleed_mm": 3.0},
        },
        "uv_mapping": {"type": "multi_panel_carton_dieline", "panels": ["front_panel", "back_panel", "left_panel", "right_panel", "top_panel", "bottom_panel"]},
        "front_orientation": [0, 0, 1],
        "web_glb_path": "twins/carton_supplement_box.glb",
        "thumbnail_path": "/static/models/packaging/thumbnails/twins/twin_carton_supplement_box.png",
        "preset_links": ["carton_box"],
        "notes": "Parametric folding carton with 6 independent panel meshes/UVs (no single-image stretching across faces).",
    },
]

LEGACY_MODEL_MIGRATION_MAP: Dict[str, Dict[str, str]] = {
    "jar_100g": {"asset_id": "twin_bluegreen_rpj300", "model_version": "1.0.0", "note": "Mapped 100g jar to BlueGreen RPJ300 350ml HDPE profile"},
    "creatine_100g": {"asset_id": "twin_bluegreen_rpj300", "model_version": "1.0.0", "note": "Mapped 100g creatine to BlueGreen RPJ300 350ml HDPE profile"},
    "jar_250g": {"asset_id": "twin_alpha_3552pet", "model_version": "1.0.0", "note": "Mapped 250g compact jar to Alpha 3552PET 552ml 89-400 profile"},
    "jar_500g": {"asset_id": "twin_bluegreen_rpj1000", "model_version": "1.0.0", "note": "Mapped 500g jar to BlueGreen RPJ1000 1025ml HDPE profile"},
    "jar_1kg": {"asset_id": "twin_pranil_bpj1000", "model_version": "1.0.0", "note": "Mapped 1kg whey jar to Pranil BPJ1000 3850ml HDPE profile"},
    "jar_2kg": {"asset_id": "twin_pranil_bpj2000", "model_version": "1.0.0", "note": "Mapped 2kg whey jar to Pranil BPJ2000 7700ml HDPE profile"},
    "jar_2_5kg": {"asset_id": "twin_modern_plaspack_5lb", "model_version": "1.0.0", "note": "Mapped 2.5kg / 5lb tub to Modern Plaspack 5 lb HDPE profile"},
    "pouch_500g": {"asset_id": "twin_pouch_160x240", "model_version": "1.0.0", "note": "Mapped 500g stand-up pouch to 160x240mm Doypack Digital Twin"},
    "pouch_750g": {"asset_id": "twin_pouch_flatbottom_500g", "model_version": "1.0.0", "note": "Mapped 750g pouch to Flat-Bottom Box Pouch Digital Twin"},
    "sachet_10g": {"asset_id": "twin_sachet_70x110_4seal", "model_version": "1.0.0", "note": "Mapped 10g sachet to 70x110mm 4-Side-Seal Sachet Digital Twin"},
    "sachet_30g": {"asset_id": "twin_sachet_70x110_4seal", "model_version": "1.0.0", "note": "Mapped 30g sachet to 70x110mm 4-Side-Seal Sachet Digital Twin"},
    "sachet_8g": {"asset_id": "twin_sachet_3seal_10g", "model_version": "1.0.0", "note": "Mapped 8g sachet to 3-Side-Seal Sachet Digital Twin"},
    "stickpack_5g": {"asset_id": "twin_stickpack_5g", "model_version": "1.0.0", "note": "Mapped 5g stick pack to 32x120mm Stick Pack Digital Twin"},
    "capsule_60": {"asset_id": "twin_bottle_hdpe_225cc", "model_version": "1.0.0", "note": "Mapped 60ct capsule bottle to 225cc HDPE Packer Bottle Digital Twin"},
    "carton_box": {"asset_id": "twin_carton_supplement_box", "model_version": "1.0.0", "note": "Mapped carton box to 85x85x140mm Multi-Panel Carton Digital Twin"},
}


def migrate_legacy_asset_id(old_model_id: str) -> Dict[str, Any]:
    """Resolves a legacy preset/model ID to its centralized digital twin asset_id & version."""
    key = str(old_model_id or "").strip()
    if key in LEGACY_MODEL_MIGRATION_MAP:
        return {"legacy_id": key, "migrated": True, **LEGACY_MODEL_MIGRATION_MAP[key]}
    twin = get_digital_twin_asset(key)
    if twin:
        return {
            "legacy_id": key,
            "migrated": False,
            "asset_id": twin["asset_id"],
            "model_version": twin["model_version"],
            "note": "Already using centralized digital twin asset_id",
        }
    return {
        "legacy_id": key,
        "migrated": False,
        "asset_id": key or "twin_pranil_bpj1000",
        "model_version": "1.0.0",
        "note": "Preserved legacy identifier without silent geometry mutation",
    }


def get_digital_twin_registry(static_models_dir: Optional[str] = None) -> Dict[str, Any]:
    """Returns the complete Digital Twin Registry enriched with on-disk GLB validation."""
    base_dir = static_models_dir or os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "static",
        "models",
        "packaging",
    )
    items: List[Dict[str, Any]] = []
    for raw in COMMERCIAL_DIGITAL_TWINS:
        item = dict(raw)
        glb_rel = item.get("web_glb_path") or ""
        glb_abs = os.path.join(base_dir, glb_rel) if glb_rel else ""
        val = validate_glb_file(glb_abs) if glb_abs else {"valid": False, "error": "No GLB path"}
        item["validation_report"] = val
        item["asset_checksum"] = val.get("sha256")
        thumb_rel = (item.get("thumbnail_path") or "").lstrip("/")
        if thumb_rel.startswith("static/"):
            thumb_abs = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(base_dir))), thumb_rel)
            item["thumbnail_exists"] = os.path.isfile(thumb_abs)
        else:
            item["thumbnail_exists"] = False
        items.append(item)

    return {
        "registry_version": "1.0.0",
        "verification_levels": list(VERIFICATION_LEVELS),
        "total_digital_twins": len(items),
        "verified_supplier_count": sum(
            1 for i in items if i["verification_status"] in ("MANUFACTURER_CAD_VERIFIED", "TECHNICAL_DRAWING_VERIFIED", "SUPPLIER_SPEC_VERIFIED")
        ),
        "digital_twins": items,
        "legacy_migration_map": LEGACY_MODEL_MIGRATION_MAP,
    }


def get_digital_twin_asset(asset_id: str, static_models_dir: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Fetches a single digital twin asset by asset_id or linked legacy preset ID."""
    reg = get_digital_twin_registry(static_models_dir)
    for item in reg["digital_twins"]:
        if item["asset_id"] == asset_id or asset_id in (item.get("preset_links") or []):
            return item
    return None


def validate_all_registry_glbs(static_models_dir: Optional[str] = None) -> Dict[str, Any]:
    """Validates every .glb file under static/models/packaging/."""
    base_dir = static_models_dir or os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "static",
        "models",
        "packaging",
    )
    results: List[Dict[str, Any]] = []
    if os.path.isdir(base_dir):
        for root, _, files in os.walk(base_dir):
            for fname in sorted(files):
                if fname.lower().endswith(".glb"):
                    abs_p = os.path.join(root, fname)
                    rel_p = os.path.relpath(abs_p, base_dir).replace("\\", "/")
                    rep = validate_glb_file(abs_p)
                    results.append({"file": rel_p, **rep})
    valid_count = sum(1 for r in results if r.get("valid"))
    return {
        "total_glb_files": len(results),
        "valid_glb_files": valid_count,
        "invalid_glb_files": len(results) - valid_count,
        "files": results,
    }
