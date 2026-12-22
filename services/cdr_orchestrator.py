"""GOMZI BOB PRO V6 — CDR Discovery, Conversion Orchestrator & Honest Capability Classifier."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from typing import Any, Dict, List, Optional, Tuple

from lxml import etree

from services.gomzi_cdr_engine import _parse_len_mm, find_inkscape_binary
from services.hybrid_vector_asset_service import externalize_svg_raster_assets


def stream_sha256(file_path: str, chunk_size: int = 1024 * 1024) -> str:
    """Compute SHA-256 by streaming in chunks so large CDR files never spike RAM."""
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def discover_cdr_files(cdr_root: str = "cdr") -> Dict[str, Any]:
    """
    Recursively discover all `.cdr` files (case-insensitive, Unicode-safe)
    and group duplicate contents by SHA-256 while preserving filename aliases.
    """
    discovered: List[Dict[str, Any]] = []
    by_hash: Dict[str, Dict[str, Any]] = {}

    if not os.path.isdir(cdr_root):
        return {"total_files": 0, "unique_count": 0, "files": [], "unique_by_hash": {}}

    for root, _, files in os.walk(cdr_root):
        for fname in sorted(files):
            if not fname.lower().endswith(".cdr"):
                continue
            fpath = os.path.join(root, fname)
            rel_path = os.path.relpath(fpath, cdr_root).replace("\\", "/")
            fsize = os.path.getsize(fpath)
            fhash = stream_sha256(fpath)
            entry = {
                "filename": fname,
                "path": fpath,
                "rel_path": rel_path,
                "size_bytes": fsize,
                "sha256": fhash,
            }
            discovered.append(entry)
            if fhash not in by_hash:
                by_hash[fhash] = {
                    "primary": entry,
                    "aliases": [],
                }
            else:
                by_hash[fhash]["aliases"].append(entry)

    return {
        "total_files": len(discovered),
        "unique_count": len(by_hash),
        "files": discovered,
        "unique_by_hash": by_hash,
    }


def inspect_svg_capabilities(svg_path: str) -> Dict[str, Any]:
    """
    Parse an SVG with lxml (`huge_tree=True`, `resolve_entities=False`, `no_network=True`)
    and compute honest vector/text/bitmap counts and physical mm dimensions.
    """
    if not svg_path or not os.path.isfile(svg_path):
        return {"ok": False, "error": "SVG file missing", "editability_status": "needs_review"}

    parser = etree.XMLParser(
        resolve_entities=False,
        no_network=True,
        huge_tree=True,
        recover=True,
    )
    try:
        tree = etree.parse(svg_path, parser=parser)
        root = tree.getroot()
    except Exception as exc:
        return {"ok": False, "error": str(exc), "editability_status": "needs_review"}

    if root is None:
        return {"ok": False, "error": "Empty SVG root", "editability_status": "needs_review"}

    tags = [el.tag.split("}")[-1] for el in root.iter() if isinstance(el.tag, str)]
    vector_paths = sum(1 for t in tags if t in ("path", "rect", "circle", "ellipse", "polygon", "polyline", "line"))
    live_texts = sum(1 for t in tags if t in ("text", "tspan"))
    images = sum(1 for t in tags if t == "image")
    gradients = sum(1 for t in tags if t in ("linearGradient", "radialGradient"))
    groups = sum(1 for t in tags if t == "g")

    w_mm = _parse_len_mm(root.attrib.get("width"))
    h_mm = _parse_len_mm(root.attrib.get("height"))
    vb = root.attrib.get("viewBox") or ""
    if (not w_mm or not h_mm) and vb:
        parts = re.split(r"[\s,]+", vb.strip())
        if len(parts) == 4:
            try:
                w_mm = w_mm or round(float(parts[2]) * 25.4 / 96.0, 2)
                h_mm = h_mm or round(float(parts[3]) * 25.4 / 96.0, 2)
            except Exception:
                pass

    bitmap_only = vector_paths <= 3 and images >= 1 and live_texts == 0
    if live_texts > 0 and vector_paths > 3:
        edit_status = "native_editable"
    elif vector_paths > 3:
        edit_status = "vector_editable"
    elif bitmap_only or images >= 1:
        edit_status = "preview_only"
    else:
        edit_status = "needs_review"

    return {
        "ok": True,
        "vector_paths": vector_paths,
        "live_texts": live_texts,
        "images": images,
        "gradients": gradients,
        "groups": groups,
        "bitmap_only": bitmap_only,
        "width_mm": round(float(w_mm), 2) if w_mm else None,
        "height_mm": round(float(h_mm), 2) if h_mm else None,
        "viewBox": vb,
        "editability_status": edit_status,
    }


def convert_cdr_with_inkscape(
    cdr_path: str,
    out_svg_path: str,
    out_png_path: Optional[str] = None,
    timeout_s: int = 120,
) -> Dict[str, Any]:
    """Convert a `.cdr` file to SVG (and optional PNG) using isolated Inkscape CLI."""
    ink_bin = find_inkscape_binary()
    if not ink_bin:
        return {"ok": False, "error": "Inkscape binary not found"}
    if not os.path.isfile(cdr_path):
        return {"ok": False, "error": f"Source CDR not found: {cdr_path}"}

    os.makedirs(os.path.dirname(out_svg_path), exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="gomzi_cdr_") as tmp_dir:
        tmp_cdr = os.path.join(tmp_dir, "input.cdr")
        shutil.copy2(cdr_path, tmp_cdr)

        cmd_svg = [
            ink_bin,
            tmp_cdr,
            "--export-type=svg",
            f"--export-filename={out_svg_path}",
        ]
        try:
            proc = subprocess.run(cmd_svg, capture_output=True, text=True, timeout=timeout_s)
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": f"Inkscape timed out after {timeout_s}s"}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

        if proc.returncode != 0 or not os.path.isfile(out_svg_path) or os.path.getsize(out_svg_path) < 64:
            return {
                "ok": False,
                "error": f"Inkscape SVG export failed (rc={proc.returncode}): {(proc.stderr or '')[:240]}",
            }

        if out_png_path:
            os.makedirs(os.path.dirname(out_png_path), exist_ok=True)
            cmd_png = [
                ink_bin,
                out_svg_path,
                "--export-type=png",
                "--export-dpi=150",
                f"--export-filename={out_png_path}",
            ]
            try:
                subprocess.run(cmd_png, capture_output=True, text=True, timeout=timeout_s)
            except Exception:
                pass

    return {"ok": True, "engine": "inkscape", "svg_path": out_svg_path}


def ensure_studio_svg_and_classify(tpl_id: int, svg_path: str) -> Dict[str, Any]:
    """Externalize oversized base64 images into `artwork_studio.svg` and classify capabilities."""
    ext_res = externalize_svg_raster_assets(svg_path, tpl_id=tpl_id, force=False)
    studio_svg = ext_res.get("studio_svg_path") if ext_res.get("ok") else svg_path
    target_svg = studio_svg if (studio_svg and os.path.isfile(studio_svg)) else svg_path
    caps = inspect_svg_capabilities(target_svg)
    caps["studio_svg_path"] = target_svg
    caps["externalized"] = bool(ext_res.get("ok"))
    return caps
