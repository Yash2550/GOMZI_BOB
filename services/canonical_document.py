"""Canonical Unified Label Document Model & Migration Service (GOMZI BOB PRO V5)."""
from __future__ import annotations

import copy
import hashlib
import json
import uuid
from typing import Any, Dict, List, Optional

CANONICAL_SCHEMA_VERSION = "5.0.0"

CANONICAL_FABRIC_PROPS: List[str] = [
    "id",
    "layerId",
    "groupId",
    "name",
    "assetType",
    "isBrandLogo",
    "isProtectedBrandLogo",
    "isLockedArtwork",
    "isOriginalLabelBg",
    "isNativeVectorText",
    "isOcrHotspot",
    "ocrRegionId",
    "ocrRegionMeta",
    "originalText",
    "originalReferenceUrl",
    "fontFileId",
    "fontFileUrl",
    "textRuns",
    "charStyles",
    "lineHeight",
    "charSpacing",
    "baselineOffset",
    "repairPatchId",
    "sourceRegionId",
    "clipPathId",
    "layerCategory",
    "semanticRole",
    "editable",
    "selectable",
    "locked",
    "evented",
    "visible",
    "opacity",
]

_TEMP_OVERLAY_FLAGS = ("isGuideLine", "isTempOcrBox", "excludeFromExport", "isTempSelectionRect")


def strip_temporary_overlays(canvas_json: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Remove temporary editor overlays so they never enter saved production artwork."""
    if not isinstance(canvas_json, dict):
        return {"objects": []}
    out = copy.deepcopy(canvas_json)
    objs = out.get("objects")
    if isinstance(objs, list):
        cleaned = []
        for obj in objs:
            if not isinstance(obj, dict):
                continue
            if any(bool(obj.get(flag)) for flag in _TEMP_OVERLAY_FLAGS):
                continue
            cleaned.append(obj)
        out["objects"] = cleaned
    return out


def compute_document_hash(payload: Dict[str, Any]) -> str:
    """Compute a deterministic SHA-256 hash of canonical document content."""
    normalized = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def build_canonical_document(
    *,
    document_id: Optional[str] = None,
    tenant_id: Optional[int] = None,
    revision_id: Optional[str] = None,
    canvas_json: Optional[Dict[str, Any]] = None,
    original_asset_hash: Optional[str] = None,
    original_asset_id: Optional[str] = None,
    source_format: str = "png",
    physical_dimensions_mm: Optional[Dict[str, float]] = None,
    packaging_configuration: Optional[Dict[str, Any]] = None,
    ocr_regions: Optional[List[Dict[str, Any]]] = None,
    font_manifest: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Build a schema-versioned canonical label document."""
    clean_canvas = strip_temporary_overlays(canvas_json)
    doc_id = document_id or f"doc_{uuid.uuid4().hex[:16]}"
    rev_id = revision_id or f"rev_{uuid.uuid4().hex[:16]}"
    phys = physical_dimensions_mm or {
        "width_mm": float(clean_canvas.get("physicalWidthMm") or 160.0),
        "height_mm": float(clean_canvas.get("physicalHeightMm") or 65.0),
    }
    page_id = clean_canvas.get("activePageId") or "page_1"
    layers = clean_canvas.get("objects") or []
    for idx, layer in enumerate(layers):
        if isinstance(layer, dict) and not layer.get("id"):
            layer["id"] = layer.get("layerId") or f"layer_{idx + 1}"

    doc = {
        "document_id": doc_id,
        "tenant_id": tenant_id,
        "revision_id": rev_id,
        "schema_version": CANONICAL_SCHEMA_VERSION,
        "original_asset_hash": original_asset_hash or clean_canvas.get("assetChecksum") or "",
        "original_asset_id": original_asset_id or clean_canvas.get("artifactId") or "",
        "source_format": source_format,
        "source_coordinate_system": "top-left-px",
        "physical_dimensions_mm": phys,
        "page_ids": clean_canvas.get("pageIds") or [page_id],
        "active_page_id": page_id,
        "layers": layers,
        "assets": clean_canvas.get("assets") or [],
        "OCR_regions": ocr_regions if ocr_regions is not None else (clean_canvas.get("ocrRegions") or []),
        "text_styles": clean_canvas.get("textStyles") or [],
        "font_manifest": font_manifest if font_manifest is not None else (clean_canvas.get("fontManifest") or []),
        "repair_patches": [
            l for l in layers if isinstance(l, dict) and l.get("assetType") == "local_repair_patch"
        ],
        "clipping_paths": clean_canvas.get("clippingPaths") or [],
        "transformation_matrices": clean_canvas.get("transformationMatrices") or [],
        "packaging_configuration": packaging_configuration or clean_canvas.get("packagingConfiguration") or {},
        "dieline_mapping": clean_canvas.get("dielineMapping") or {},
        "version_history": clean_canvas.get("versionHistory") or [],
        "color_profile": clean_canvas.get("colorProfile") or "sRGB",
        "fidelity_report": clean_canvas.get("fidelityReport") or {},
        "canvas_json": clean_canvas,
    }
    doc["content_hash"] = compute_document_hash(clean_canvas)
    return doc


def migrate_legacy_canvas_json(raw_json: Optional[Dict[str, Any]], **kwargs: Any) -> Dict[str, Any]:
    """Migrate legacy Fabric.js JSON into the canonical document envelope without data loss."""
    if isinstance(raw_json, dict) and raw_json.get("schema_version") == CANONICAL_SCHEMA_VERSION:
        out = copy.deepcopy(raw_json)
        out["canvas_json"] = strip_temporary_overlays(out.get("canvas_json"))
        return out
    return build_canonical_document(canvas_json=raw_json, **kwargs)
