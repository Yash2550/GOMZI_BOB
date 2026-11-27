"""
Enterprise Production Export Service for GOMZI BOB PRO.
Handles exact millimeter-to-pixel resolution calculation, Ultra HD PNG/JPG,
sanitized Editable/Outlined SVG, Print Production PDF, Font & Quality Reports,
and CorelDRAW Production ZIP Packages without ever faking native .cdr files.
"""
from __future__ import annotations

import base64
import io
import json
import os
import re
import zipfile
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image
from reportlab.lib.units import mm as RL_MM
from reportlab.pdfgen import canvas as rl_canvas
from werkzeug.utils import secure_filename

from reconstruction_engine.coreldraw_bridge_client import (
    bridge_export_native_cdr,
    get_coreldraw_bridge_status,
)
from reconstruction_engine.print_exporter import render_print_export
from reconstruction_engine.vector_exporter import (
    build_coreldraw_svg,
    build_vector_pdf_from_fabric,
)

MAX_EXPORT_MEGAPIXELS = 80.0
ALLOWED_DPIS = (150, 300, 600, 1200)


def compute_pixel_dimensions(
    width_mm: float,
    height_mm: float,
    dpi: int,
    bleed_mm: float = 0.0,
    max_megapixels: float = MAX_EXPORT_MEGAPIXELS,
) -> Dict[str, Any]:
    """Computes exact print pixel dimensions from physical mm and DPI with safety cap."""
    w_mm = max(5.0, float(width_mm or 160.0))
    h_mm = max(5.0, float(height_mm or 65.0))
    bleed = max(0.0, min(25.0, float(bleed_mm or 0.0)))
    dpi_val = max(72, min(1200, int(dpi or 300)))

    total_w_mm = w_mm + 2.0 * bleed
    total_h_mm = h_mm + 2.0 * bleed

    trim_w_px = max(16, round(w_mm * dpi_val / 25.4))
    trim_h_px = max(16, round(h_mm * dpi_val / 25.4))
    total_w_px = max(16, round(total_w_mm * dpi_val / 25.4))
    total_h_px = max(16, round(total_h_mm * dpi_val / 25.4))

    mp = (total_w_px * total_h_px) / 1_000_000.0
    capped = False
    effective_dpi = dpi_val
    if mp > max_megapixels:
        scale = (max_megapixels / mp) ** 0.5
        total_w_px = max(16, round(total_w_px * scale))
        total_h_px = max(16, round(total_h_px * scale))
        trim_w_px = max(16, round(trim_w_px * scale))
        trim_h_px = max(16, round(trim_h_px * scale))
        effective_dpi = max(72, round(dpi_val * scale))
        mp = (total_w_px * total_h_px) / 1_000_000.0
        capped = True

    return {
        "width_mm": round(w_mm, 2),
        "height_mm": round(h_mm, 2),
        "bleed_mm": round(bleed, 2),
        "requested_dpi": dpi_val,
        "effective_dpi": effective_dpi,
        "trim_width_px": trim_w_px,
        "trim_height_px": trim_h_px,
        "total_width_px": total_w_px,
        "total_height_px": total_h_px,
        "megapixels": round(mp, 2),
        "capped_for_memory": capped,
    }


def extract_fonts_manifest(fabric_json: Dict[str, Any]) -> Dict[str, Any]:
    """Extracts all fonts and text objects from Fabric.js scene JSON."""
    objects = (fabric_json or {}).get("objects") or []
    fonts_map: Dict[str, Dict[str, Any]] = {}
    text_items: List[Dict[str, Any]] = []

    def _walk(objs: List[Dict[str, Any]]) -> None:
        for obj in objs:
            if not isinstance(obj, dict):
                continue
            otype = (obj.get("type") or "").lower()
            if otype in ("text", "i-text", "textbox"):
                fam = (obj.get("fontFamily") or "Arial").strip()
                weight = str(obj.get("fontWeight") or "normal")
                style = str(obj.get("fontStyle") or "normal")
                key = f"{fam}|{weight}|{style}"
                if key not in fonts_map:
                    fonts_map[key] = {
                        "fontFamily": fam,
                        "fontWeight": weight,
                        "fontStyle": style,
                        "usageCount": 0,
                    }
                fonts_map[key]["usageCount"] += 1
                text_items.append({
                    "text": str(obj.get("text") or "")[:120],
                    "fontFamily": fam,
                    "fontSize": obj.get("fontSize"),
                    "fontWeight": weight,
                    "fill": obj.get("fill"),
                })
            if isinstance(obj.get("objects"), list):
                _walk(obj["objects"])

    _walk(objects)
    return {
        "total_text_objects": len(text_items),
        "unique_fonts": list(fonts_map.values()),
        "text_elements": text_items,
    }


def _decode_image_b64(image_data: str) -> Optional[bytes]:
    if not image_data or not isinstance(image_data, str):
        return None
    raw = image_data.split(",", 1)[1] if "," in image_data else image_data
    try:
        return base64.b64decode(raw)
    except Exception:
        return None


def _render_high_dpi_raster(
    raw_bytes: bytes,
    fmt: str,
    stem: str,
    width_mm: float,
    height_mm: float,
    dpi: int,
    bleed_mm: float = 0.0,
    safe_margin_mm: float = 3.0,
) -> Tuple[bytes, str, str, Dict[str, Any]]:
    """
    Renders PNG/PNG_TRANSPARENT/JPG at 150/300/600/1200 DPI.
    Delegates up to 600 DPI to render_print_export; handles 1200 DPI safely with 80MP cap.
    """
    calc = compute_pixel_dimensions(width_mm, height_mm, dpi, bleed_mm=bleed_mm)
    eff_dpi = calc["effective_dpi"]
    if eff_dpi <= 600:
        return render_print_export(
            raw_bytes,
            fmt=fmt,
            stem=stem,
            width_mm=calc["width_mm"],
            height_mm=calc["height_mm"],
            dpi=eff_dpi,
            bleed_mm=calc["bleed_mm"],
            safe_margin_mm=safe_margin_mm,
        )

    norm_fmt = (fmt or "png").strip().lower()
    if norm_fmt == "jpeg":
        norm_fmt = "jpg"
    with Image.open(io.BytesIO(raw_bytes)) as src:
        if norm_fmt == "png_transparent":
            base = src.convert("RGBA")
        else:
            if src.mode in ("RGBA", "LA", "P"):
                rgba = src.convert("RGBA")
                white = Image.new("RGB", rgba.size, (255, 255, 255))
                white.paste(rgba, mask=rgba.split()[3])
                base = white
            else:
                base = src.convert("RGB")
        resized = base.resize(
            (calc["total_width_px"], calc["total_height_px"]),
            Image.Resampling.LANCZOS,
        )
        out_io = io.BytesIO()
        if norm_fmt in ("png", "png_transparent"):
            resized.save(out_io, format="PNG", dpi=(eff_dpi, eff_dpi), optimize=True)
            mime = "image/png"
            suffix = "_transparent" if norm_fmt == "png_transparent" else ""
            dl_name = f"{stem}_{eff_dpi}dpi{suffix}.png"
        elif norm_fmt == "jpg":
            resized.save(out_io, format="JPEG", dpi=(eff_dpi, eff_dpi), quality=96, subsampling=0)
            mime = "image/jpeg"
            dl_name = f"{stem}_{eff_dpi}dpi.jpg"
        else:
            raise ValueError(f"Unsupported raster format: {fmt}")

        return out_io.getvalue(), mime, dl_name, {
            "color_space": resized.mode,
            "dpi": eff_dpi,
            "width_mm": calc["width_mm"],
            "height_mm": calc["height_mm"],
            "bleed_mm": calc["bleed_mm"],
            "pixel_width": resized.width,
            "pixel_height": resized.height,
        }


def build_print_specifications_pdf(
    stem: str,
    calc: Dict[str, Any],
    fonts_manifest: Dict[str, Any],
    quality_report: Dict[str, Any],
) -> bytes:
    """Generates a structured Print Specifications Sheet PDF using ReportLab."""
    buf = io.BytesIO()
    c = rl_canvas.Canvas(buf, pagesize=(210 * RL_MM, 297 * RL_MM))
    c.setTitle(f"{stem} - Print Specifications")

    y = 275 * RL_MM
    c.setFont("Helvetica-Bold", 16)
    c.drawString(20 * RL_MM, y, "GOMZI BOB PRO — Print Production Specifications")
    y -= 9 * RL_MM
    c.setFont("Helvetica", 10)
    c.drawString(20 * RL_MM, y, f"Project: {stem}    Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}")

    y -= 12 * RL_MM
    c.setFont("Helvetica-Bold", 12)
    c.drawString(20 * RL_MM, y, "1. Physical Dimensions & Resolution")
    y -= 7 * RL_MM
    c.setFont("Helvetica", 10)
    specs = [
        f"Trim Size: {calc['width_mm']} mm x {calc['height_mm']} mm",
        f"Bleed Margin: {calc['bleed_mm']} mm",
        f"Target Print DPI: {calc['effective_dpi']} DPI (Requested: {calc['requested_dpi']} DPI)",
        f"Raster Output Size: {calc['total_width_px']} x {calc['total_height_px']} px ({calc['megapixels']} MP)",
        f"Color Space Notice: sRGB / RGBA master (convert spot/CMYK plates in CorelDRAW pre-press)",
    ]
    for line in specs:
        c.drawString(24 * RL_MM, y, f"- {line}")
        y -= 6 * RL_MM

    y -= 6 * RL_MM
    c.setFont("Helvetica-Bold", 12)
    c.drawString(20 * RL_MM, y, "2. Typography & Fonts Manifest")
    y -= 7 * RL_MM
    c.setFont("Helvetica", 10)
    fonts = fonts_manifest.get("unique_fonts") or []
    if not fonts:
        c.drawString(24 * RL_MM, y, "- No live text objects detected (artwork may be outlined or raster).")
        y -= 6 * RL_MM
    else:
        for f in fonts[:18]:
            c.drawString(24 * RL_MM, y, f"- {f['fontFamily']} ({f['fontWeight']}, {f['fontStyle']}) — {f['usageCount']} object(s)")
            y -= 6 * RL_MM

    y -= 6 * RL_MM
    c.setFont("Helvetica-Bold", 12)
    c.drawString(20 * RL_MM, y, "3. Pre-Flight Quality & CorelDRAW Handoff")
    y -= 7 * RL_MM
    c.setFont("Helvetica", 10)
    notes = [
        f"Native .CDR Bridge Status: {'Online (Native .cdr included)' if quality_report.get('native_cdr_included') else 'Offline (Use Editable.svg or Print.pdf in CorelDRAW)'}",
        f"Vector / Total Objects: {quality_report.get('object_count', 0)}",
        "CorelDRAW Import Steps: File -> Import -> Select Editable.svg -> Verify Fonts -> Save As .CDR.",
    ]
    for line in notes:
        c.drawString(24 * RL_MM, y, f"- {line}")
        y -= 6 * RL_MM

    c.showPage()
    c.save()
    return buf.getvalue()


def generate_production_export(
    *,
    fmt: str,
    stem: str,
    fabric_json: Optional[Dict[str, Any]] = None,
    image_data: str = "",
    width_mm: float = 160.0,
    height_mm: float = 65.0,
    dpi: int = 300,
    bleed_mm: float = 0.0,
    safe_margin_mm: float = 3.0,
) -> Tuple[bytes, str, str, Dict[str, Any]]:
    """
    Master production export dispatcher.
    Returns (file_bytes, mimetype, download_filename, metadata_dict).
    """
    clean_stem = secure_filename((stem or "GOMZI_Label").rsplit(".", 1)[0]) or "GOMZI_Label"
    norm_fmt = (fmt or "png").strip().lower()
    scene = fabric_json if isinstance(fabric_json, dict) else {}
    w_mm = float(width_mm or scene.get("physicalWidthMm") or 160.0)
    h_mm = float(height_mm or scene.get("physicalHeightMm") or 65.0)
    dpi_val = int(dpi or 300)
    bleed_val = float(bleed_mm or 0.0)
    safe_val = float(safe_margin_mm or 3.0)

    raw_img = _decode_image_b64(image_data)
    calc = compute_pixel_dimensions(w_mm, h_mm, dpi_val, bleed_mm=bleed_val)
    fonts_manifest = extract_fonts_manifest(scene)

    src_w, src_h = 0, 0
    if raw_img:
        try:
            with Image.open(io.BytesIO(raw_img)) as im:
                src_w, src_h = im.size
        except Exception:
            pass

    warnings: List[str] = []
    if calc["capped_for_memory"]:
        warnings.append(
            f"Requested {dpi_val} DPI exceeded {MAX_EXPORT_MEGAPIXELS} MP cap; scaled safely to {calc['effective_dpi']} DPI."
        )
    if raw_img and src_w > 0 and src_w < calc["trim_width_px"] * 0.5:
        warnings.append(
            f"Canvas raster ({src_w}x{src_h}px) is lower than target {calc['effective_dpi']} DPI ({calc['trim_width_px']}x{calc['trim_height_px']}px); vector formats (SVG/PDF) are recommended for sharp text."
        )

    if norm_fmt in ("png", "png_transparent", "jpg", "jpeg"):
        if not raw_img:
            raise ValueError("Raster export requires canvas image_data.")
        out_bytes, mime, dl_name, meta = _render_high_dpi_raster(
            raw_img,
            fmt=norm_fmt,
            stem=clean_stem,
            width_mm=w_mm,
            height_mm=h_mm,
            dpi=dpi_val,
            bleed_mm=bleed_val,
            safe_margin_mm=safe_val,
        )
        meta["warnings"] = warnings
        meta["calc"] = calc
        return out_bytes, mime, f"GOMZI_{dl_name}", meta

    if norm_fmt == "svg_editable":
        out_bytes = build_coreldraw_svg(scene, width_mm=w_mm, height_mm=h_mm, outline_text=False, title=clean_stem)
        return out_bytes, "image/svg+xml", f"GOMZI_{clean_stem}_Editable.svg", {
            "format": "svg_editable",
            "calc": calc,
            "warnings": warnings,
        }

    if norm_fmt == "svg_outlined":
        out_bytes = build_coreldraw_svg(scene, width_mm=w_mm, height_mm=h_mm, outline_text=True, title=clean_stem)
        return out_bytes, "image/svg+xml", f"GOMZI_{clean_stem}_Outlined.svg", {
            "format": "svg_outlined",
            "calc": calc,
            "warnings": warnings,
        }

    if norm_fmt == "pdf_print":
        out_bytes = build_vector_pdf_from_fabric(scene, width_mm=w_mm, height_mm=h_mm, title=clean_stem)
        return out_bytes, "application/pdf", f"GOMZI_{clean_stem}_Print.pdf", {
            "format": "pdf_print",
            "calc": calc,
            "warnings": warnings,
        }

    if norm_fmt == "project_zip":
        out_io = io.BytesIO()
        with zipfile.ZipFile(out_io, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("Project.json", json.dumps(scene, indent=2).encode("utf-8"))
            z.writestr("Fonts_Manifest.json", json.dumps(fonts_manifest, indent=2).encode("utf-8"))
            if raw_img:
                z.writestr("Preview.png", raw_img)
            z.writestr(
                "README.txt",
                f"GOMZI BOB PRO Editable Project Archive\nProject: {clean_stem}\nSize: {w_mm} x {h_mm} mm\n".encode("utf-8"),
            )
        return out_io.getvalue(), "application/zip", f"GOMZI_{clean_stem}_Project.zip", {
            "format": "project_zip",
            "calc": calc,
            "warnings": warnings,
        }

    if norm_fmt == "coreldraw_zip":
        svg_edit = build_coreldraw_svg(scene, width_mm=w_mm, height_mm=h_mm, outline_text=False, title=clean_stem)
        svg_out = build_coreldraw_svg(scene, width_mm=w_mm, height_mm=h_mm, outline_text=True, title=clean_stem)
        pdf_bytes = build_vector_pdf_from_fabric(scene, width_mm=w_mm, height_mm=h_mm, title=clean_stem)

        png_bytes = b""
        if raw_img:
            png_bytes, _, _, _ = _render_high_dpi_raster(
                raw_img,
                fmt="png",
                stem=clean_stem,
                width_mm=w_mm,
                height_mm=h_mm,
                dpi=max(300, dpi_val),
                bleed_mm=bleed_val,
                safe_margin_mm=safe_val,
            )

        # Native .CDR only if verified CorelDRAW Windows bridge is online
        bridge_status = get_coreldraw_bridge_status()
        native_cdr_bytes: Optional[bytes] = None
        if bridge_status.get("native_cdr_available"):
            code, res = bridge_export_native_cdr(
                svg_edit.decode("utf-8", errors="replace"),
                pdf_bytes=pdf_bytes,
                filename=clean_stem,
            )
            if code == 200 and res.get("cdr_b64"):
                try:
                    native_cdr_bytes = base64.b64decode(res["cdr_b64"])
                except Exception:
                    native_cdr_bytes = None

        quality_report = {
            "project": clean_stem,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "dimensions_mm": {"width": calc["width_mm"], "height": calc["height_mm"], "bleed": calc["bleed_mm"]},
            "raster_dimensions_px": {"width": calc["total_width_px"], "height": calc["total_height_px"], "dpi": calc["effective_dpi"]},
            "source_canvas_px": {"width": src_w, "height": src_h},
            "object_count": len(scene.get("objects") or []),
            "text_object_count": fonts_manifest["total_text_objects"],
            "native_cdr_included": bool(native_cdr_bytes),
            "native_cdr_bridge_status": bridge_status.get("message") or ("Online" if native_cdr_bytes else "Unavailable"),
            "warnings": warnings,
        }

        spec_pdf = build_print_specifications_pdf(clean_stem, calc, fonts_manifest, quality_report)
        readme = (
            f"GOMZI BOB PRO — CorelDRAW Production Package\n"
            f"Project: {clean_stem}\n"
            f"Physical Dimensions: {calc['width_mm']} x {calc['height_mm']} mm (Bleed: {calc['bleed_mm']} mm)\n"
            f"Raster Target: {calc['effective_dpi']} DPI ({calc['total_width_px']} x {calc['total_height_px']} px)\n\n"
            f"Included Files:\n"
            f"  - Editable.svg              : CorelDRAW-ready editable text & vector paths\n"
            f"  - Outlined.svg              : Outlined glyph curves (zero font issues)\n"
            f"  - Print.pdf                 : Vector print PDF\n"
            f"  - UltraHD_{calc['effective_dpi']}DPI.png       : High-resolution lossless raster\n"
            f"  - Fonts_Manifest.json       : List of fonts used in the design\n"
            f"  - Project.json              : Full editable studio scene JSON\n"
            f"  - Print_Specifications.pdf  : Pre-press specification sheet\n"
            f"  - Quality_Report.json       : Pre-flight quality & DPI audit\n"
        )
        if native_cdr_bytes:
            readme += "  - Native_Design.cdr         : Verified native CorelDRAW binary file\n"
        else:
            readme += (
                "\nNative .CDR Note:\n"
                "  Native .CDR binary generation requires the Windows CorelDRAW Desktop Bridge with licensed CorelDRAW.\n"
                "  It is NOT included in this package (and is never faked). Open Editable.svg or Print.pdf in CorelDRAW\n"
                "  via File -> Import and save as .cdr.\n"
            )

        out_io = io.BytesIO()
        with zipfile.ZipFile(out_io, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("Editable.svg", svg_edit)
            z.writestr("Outlined.svg", svg_out)
            z.writestr("Print.pdf", pdf_bytes)
            if png_bytes:
                z.writestr(f"UltraHD_{calc['effective_dpi']}DPI.png", png_bytes)
            z.writestr("Fonts_Manifest.json", json.dumps(fonts_manifest, indent=2).encode("utf-8"))
            z.writestr("Project.json", json.dumps(scene, indent=2).encode("utf-8"))
            z.writestr("Print_Specifications.pdf", spec_pdf)
            z.writestr("Quality_Report.json", json.dumps(quality_report, indent=2).encode("utf-8"))
            z.writestr("README.txt", readme.encode("utf-8"))
            if native_cdr_bytes:
                z.writestr("Native_Design.cdr", native_cdr_bytes)

        return out_io.getvalue(), "application/zip", f"GOMZI_{clean_stem}_Final.zip", {
            "format": "coreldraw_zip",
            "calc": calc,
            "quality_report": quality_report,
            "warnings": warnings,
        }

    raise ValueError(f"Unsupported production export format: {fmt}")
