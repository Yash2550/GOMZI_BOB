"""
CorelDRAW (.cdr) Document Inspector, Multi-Backend Converter & Hybrid Fidelity Router.

Priority order for .cdr files:
  1. Native Windows CorelDRAW COM Bridge (when licensed CorelDRAW + bridge running)
  2. Inkscape CLI (--export-type=svg) when installed
  3. LibreOffice Draw (soffice --convert-to svg) when installed
  4. Embedded SVG inside modern ZIP CDR or SVG-wrapped CDR
  5. Mode C Protected Original Preview (never runs destructive OCR/VTracer automatically)
"""
from __future__ import annotations

import base64
import hashlib
import io
import os
import shutil
import subprocess
import tempfile
import zipfile
from typing import Any, Dict, List, Optional
from xml.etree import ElementTree as ET

from PIL import Image
from .svg_asset_optimizer import optimize_svg_extract_assets

from .coreldraw_bridge_client import bridge_import_native_cdr, get_coreldraw_bridge_status
from .smart_importer import import_native_svg
from .worker_client import analyze_svg_with_worker


def inspect_cdr_document(file_bytes: bytes, filename: str = "design.cdr") -> Dict[str, Any]:
    """
    Non-destructive inspection of .cdr container structure, physical dimensions,
    embedded preview dimensions, and available conversion backends.
    """
    head = file_bytes[:32]
    sha256 = hashlib.sha256(file_bytes).hexdigest()
    container_type = "unknown"
    page_count = 1
    page_names: List[str] = ["Page 1"]
    layer_names: List[str] = []
    width_mm, height_mm = 160.0, 220.0
    preview_dims: Optional[Dict[str, int]] = None
    embedded_svg_name: Optional[str] = None
    embedded_bitmaps: List[str] = []

    if head[:4] == b"PK\x03\x04":
        container_type = "zip_x6_plus"
        try:
            with zipfile.ZipFile(io.BytesIO(file_bytes)) as z:
                names = z.namelist()
                for n in names:
                    nl = n.lower()
                    if nl.endswith(".svg") and not embedded_svg_name:
                        embedded_svg_name = n
                    if nl.startswith("previews/") and nl.endswith((".png", ".jpg", ".jpeg", ".bmp")) and not preview_dims:
                        with Image.open(io.BytesIO(z.read(n))) as pim:
                            preview_dims = {"width": pim.width, "height": pim.height}
                    if nl.startswith("content/bitmaps/") or (nl.endswith((".png", ".jpg", ".bmp", ".tif")) and not nl.startswith("previews/")):
                        embedded_bitmaps.append(n)
                if "content/data/page1.dat" in names:
                    page_dat = [n for n in names if n.lower().startswith("content/data/page") and n.lower().endswith(".dat")]
                    if page_dat:
                        page_count = len(page_dat)
                        page_names = [f"Page {i}" for i in range(1, page_count + 1)]
                for meta_cand in ("META-INF/metadata.xml", "metadata/metadata.xml"):
                    if meta_cand in names:
                        meta_xml = z.read(meta_cand).decode("utf-8", errors="ignore")
                        root = ET.fromstring(meta_xml.encode("utf-8", errors="ignore"))
                        for elem in root.iter():
                            t = elem.tag.lower()
                            if "width" in t and elem.text:
                                try:
                                    width_mm = float(elem.text.lower().replace("mm", "").strip())
                                except ValueError:
                                    pass
                            elif "height" in t and elem.text:
                                try:
                                    height_mm = float(elem.text.lower().replace("mm", "").strip())
                                except ValueError:
                                    pass
                            elif "layer" in t and elem.text:
                                layer_names.append(elem.text.strip())
                        break
        except Exception:
            pass
    elif head[:4] == b"RIFF" and b"CDR" in head[:16]:
        container_type = "riff_legacy"
    elif b"<svg" in file_bytes[:2048].lower():
        container_type = "svg_wrapped"

    bridge_st = get_coreldraw_bridge_status()
    inkscape_bin = (
        (r"C:\Program Files\Inkscape\bin\inkscape.com" if os.path.exists(r"C:\Program Files\Inkscape\bin\inkscape.com") else None)
        or shutil.which("inkscape")
        or (r"C:\Program Files\Inkscape\bin\inkscape.exe" if os.path.exists(r"C:\Program Files\Inkscape\bin\inkscape.exe") else None)
    )
    soffice_bin = shutil.which("soffice") or shutil.which("libreoffice") or (
        r"C:\Program Files\LibreOffice\program\soffice.exe"
        if os.path.exists(r"C:\Program Files\LibreOffice\program\soffice.exe")
        else None
    )

    return {
        "filename": filename,
        "sha256": sha256,
        "byte_size": len(file_bytes),
        "container_type": container_type,
        "page_count": page_count,
        "page_names": page_names,
        "layer_names": layer_names,
        "dimensions_mm": {"width": width_mm, "height": height_mm},
        "preview_dimensions": preview_dims,
        "embedded_svg": embedded_svg_name,
        "embedded_bitmaps": embedded_bitmaps,
        "converters": {
            "coreldraw_bridge": bool(bridge_st.get("native_cdr_available")),
            "inkscape": bool(inkscape_bin),
            "libreoffice": bool(soffice_bin),
            "embedded_svg": bool(embedded_svg_name or container_type == "svg_wrapped"),
        },
    }


def _convert_with_cli(file_bytes: bytes, filename: str, tool: str, bin_path: str) -> Optional[bytes]:
    with tempfile.TemporaryDirectory(prefix="gomzi_cdr_conv_") as tmpdir:
        in_path = os.path.join(tmpdir, "input.cdr")
        out_svg = os.path.join(tmpdir, "input.svg")
        with open(in_path, "wb") as f:
            f.write(file_bytes)
        if tool == "inkscape":
            cmd = [bin_path, in_path, "--export-type=svg", f"--export-filename={out_svg}"]
        else:
            cmd = [bin_path, "--headless", "--convert-to", "svg", "--outdir", tmpdir, in_path]
        proc = subprocess.run(cmd, capture_output=True, timeout=120, shell=False)
        if proc.returncode == 0 and os.path.isfile(out_svg):
            with open(out_svg, "rb") as sf:
                return sf.read()
    return None


def import_cdr_hybrid(file_bytes: bytes, filename: str = "design.cdr", mode: str = "auto") -> Dict[str, Any]:
    """
    Hybrid CorelDRAW import:
      - mode='vector': Forces Mode B Advanced Vector conversion via Inkscape/libcdr/LibreOffice/SVG
      - mode='protected': Forces Mode C Protected Original Preview
      - mode='auto': Uses Bridge/Inkscape/LibreOffice/SVG if available, else Protected Original
      - Never runs destructive OCR/VTracer automatically on CDR files
    """
    info = inspect_cdr_document(file_bytes, filename=filename)
    warnings: List[str] = []
    svg_bytes: Optional[bytes] = None
    converter_used = "none"

    if mode != "protected":
        if info["converters"]["coreldraw_bridge"]:
            st, payload = bridge_import_native_cdr(file_bytes, filename=filename)
            if st == 200 and payload.get("svg_text"):
                svg_bytes = payload["svg_text"].encode("utf-8")
                converter_used = "coreldraw_com_bridge"

        if svg_bytes is None and info["converters"]["inkscape"]:
            ink = (
                (r"C:\Program Files\Inkscape\bin\inkscape.com" if os.path.exists(r"C:\Program Files\Inkscape\bin\inkscape.com") else None)
                or shutil.which("inkscape")
                or r"C:\Program Files\Inkscape\bin\inkscape.exe"
            )
            svg_bytes = _convert_with_cli(file_bytes, filename, "inkscape", ink)
            if svg_bytes:
                converter_used = "inkscape_libcdr"

        if svg_bytes is None and info["converters"]["libreoffice"]:
            sof = shutil.which("soffice") or shutil.which("libreoffice") or r"C:\Program Files\LibreOffice\program\soffice.exe"
            svg_bytes = _convert_with_cli(file_bytes, filename, "libreoffice", sof)
            if svg_bytes:
                converter_used = "libreoffice_draw"

        if svg_bytes is None and info["container_type"] == "svg_wrapped":
            svg_bytes = file_bytes
            converter_used = "svg_wrapped_cdr"

        if svg_bytes is None and info["embedded_svg"]:
            with zipfile.ZipFile(io.BytesIO(file_bytes)) as z:
                svg_bytes = z.read(info["embedded_svg"])
                converter_used = "embedded_cdr_svg"

    if svg_bytes:
        opt = optimize_svg_extract_assets(svg_bytes, doc_hash=info["sha256"][:16])
        opt_svg_bytes = opt["optimized_svg_bytes"]
        worker_meta = analyze_svg_with_worker(
            opt_svg_bytes.decode("utf-8", errors="ignore"),
            job_id=f"cdr_{info['sha256'][:10]}",
            width_mm=info["dimensions_mm"]["width"],
            height_mm=info["dimensions_mm"]["height"],
        )
        warnings.extend(worker_meta.get("warnings") or [])
        native_scene = import_native_svg(
            opt_svg_bytes,
            filename=f"{filename}.svg",
            asset_dims=opt.get("asset_dims"),
        )
        if native_scene.get("dimensions_mm"):
            info["dimensions_mm"] = native_scene["dimensions_mm"]
        has_unsup = bool((worker_meta.get("stats") or {}).get("hasUnsupportedEffects"))
        rendering_mode = "mode_b_advanced_vector" if mode == "vector" else (
            "mode_b_hybrid_protected" if has_unsup else "mode_a_native_vector"
        )
        stats_out = dict(native_scene.get("stats", {}))
        stats_out["original_svg_bytes"] = opt["original_svg_bytes"]
        stats_out["optimized_svg_bytes"] = opt["optimized_svg_size"]
        stats_out["extracted_assets"] = opt["extracted_assets"]
        stats_out["deduplicated_assets"] = opt["deduplicated_assets"]
        return {
            "success": True,
            "format": "cdr",
            "filename": filename,
            "converter_used": converter_used,
            "worker_runtime": worker_meta.get("runtime"),
            "rendering_mode": rendering_mode,
            "optimized_svg_url": opt["optimized_svg_url"],
            "cdr_inspection": info,
            "fabric_json": {
                "version": "5.3.0",
                "objects": native_scene.get("raw_objects", []),
                "background": native_scene.get("background_color", "#ffffff"),
                "width": native_scene.get("canvas_width", 1536),
                "height": native_scene.get("canvas_height", 512),
                "physicalWidthMm": info["dimensions_mm"]["width"],
                "physicalHeightMm": info["dimensions_mm"]["height"],
            },
            "stats": stats_out,
            "warnings": list(dict.fromkeys(warnings + (native_scene.get("warnings") or []))),
        }

    if mode == "vector":
        return {
            "success": False,
            "format": info["container_type"],
            "converter_used": "none",
            "cdr_inspection": info,
            "error": "No vector CDR converter (Inkscape/libcdr or LibreOffice) succeeded for this .cdr file; try Protected Mode.",
            "warnings": warnings,
        }

    # No vector converter available: try protected preview (Mode C) for ZIP CDR, or honest 422 for RIFF
    preview_bytes = None
    if info["container_type"] == "zip_x6_plus":
        with zipfile.ZipFile(io.BytesIO(file_bytes)) as z:
            for cand in ("previews/page1.png", "previews/thumbnail.png", "previews/page1.jpg", "previews/page1.bmp"):
                if cand in z.namelist():
                    preview_bytes = z.read(cand)
                    break
    if not preview_bytes:
        return {
            "success": False,
            "format": info["container_type"],
            "converter_used": "none",
            "cdr_inspection": info,
            "error": (
                "No native CorelDRAW bridge, Inkscape, or LibreOffice converter is available on this host, "
                "and no embedded vector SVG or preview image was found inside this .cdr file."
            ),
            "warnings": warnings,
        }

    with Image.open(io.BytesIO(preview_bytes)) as pim:
        out_io = io.BytesIO()
        pim.convert("RGBA").save(out_io, format="PNG")
        png_b64 = "data:image/png;base64," + base64.b64encode(out_io.getvalue()).decode("ascii")
        pw, ph = pim.size

    warnings.append(
        f"Native .cdr vector converter unavailable; loaded embedded preview ({pw}x{ph} px) in Mode C Protected Original mode without destructive OCR/tracing."
    )
    target_w = 1536
    target_h = max(120, int(round(target_w * (ph / max(1, pw)))))
    return {
        "success": True,
        "format": "cdr",
        "filename": filename,
        "converter_used": "embedded_preview_protected",
        "rendering_mode": "mode_c_protected_original",
        "cdr_inspection": info,
        "preview_url": png_b64,
        "fabric_json": {
            "version": "5.3.0",
            "objects": [{
                "type": "image",
                "src": png_b64,
                "left": 0,
                "top": 0,
                "width": pw,
                "height": ph,
                "scaleX": target_w / max(1, pw),
                "scaleY": target_h / max(1, ph),
                "selectable": True,
                "assetType": "protected_cdr_preview",
                "layerCategory": "Protected CDR Preview",
                "name": f"Protected CDR Preview: {filename}",
            }],
            "background": "#ffffff",
            "width": target_w,
            "height": target_h,
            "physicalWidthMm": info["dimensions_mm"]["width"],
            "physicalHeightMm": info["dimensions_mm"]["height"],
        },
        "stats": {"total_objects": 1, "text_objects": 0, "vector_objects": 0, "image_objects": 1},
        "warnings": warnings,
    }
