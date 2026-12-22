"""
Central Authoritative Document Engine (gomzi.doc.v1) for GOMZI BOB PRO.
Normalizes, validates, and preserves canonical editable document payloads
shared across Design Studio, 3D Mockups, Save/Reopen, and Production Export.
"""
from __future__ import annotations

import json
import uuid
from typing import Any, Dict, List


SCHEMA_VERSION = "gomzi.doc.v1"


def normalize_canonical_document(
    raw_doc: Any,
    *,
    width_mm: float = 160.0,
    height_mm: float = 65.0,
) -> Dict[str, Any]:
    """Ensures every saved/loaded canvas_json conforms to the canonical document contract."""
    if isinstance(raw_doc, str):
        try:
            doc = json.loads(raw_doc)
        except Exception:
            doc = {}
    elif isinstance(raw_doc, dict):
        doc = dict(raw_doc)
    else:
        doc = {}

    doc.setdefault("version", "5.3.1")
    doc["schema"] = SCHEMA_VERSION
    doc["physicalWidthMm"] = float(doc.get("physicalWidthMm") or width_mm or 160.0)
    doc["physicalHeightMm"] = float(doc.get("physicalHeightMm") or height_mm or 65.0)
    doc["width"] = int(doc.get("width") or 1536)
    doc["height"] = int(doc.get("height") or 512)

    objs: List[Dict[str, Any]] = doc.get("objects") if isinstance(doc.get("objects"), list) else []
    for obj in objs:
        if isinstance(obj, dict) and not obj.get("gomziObjectId"):
            obj["gomziObjectId"] = f"obj_{uuid.uuid4().hex[:10]}"
    doc["objects"] = objs
    return doc
