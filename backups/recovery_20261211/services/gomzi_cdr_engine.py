"""
GOMZI Independent CorelDRAW-Compatible Graphics Engine (GomziCDREngine).
Operates without CorelDRAW Desktop installed by orchestrating:
  Provider A: Inkscape 1.4+ CLI (libcdr) -> Normalized Vector SVG, Vector PDF, High-Res PNG
  Provider B: Embedded CDR Package Extractor (RIFF/ZIP preview & physical dimensions)
  SVG Normalization: lxml secure parser (no entities/scripts), mm/viewBox normalization
  Canonical Format: GOMZI Universal Document (editable.json)
"""
from __future__ import annotations

import io
import json
import os
import re
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Tuple

from lxml import etree
from PIL import Image

from cdr_import_engine import detect_file_type, extract_cdr_package


def find_inkscape_binary() -> Optional[str]:
    """Locates Inkscape console binary (.com preferred on Windows) without failing on PATH."""
    env_bin = (os.environ.get("INKSCAPE_BIN") or "").strip()
    candidates = [
        env_bin,
        r"C:\Program Files\Inkscape\bin\inkscape.com",
        r"C:\Program Files\Inkscape\bin\inkscape.exe",
        shutil.which("inkscape") or "",
        "/usr/bin/inkscape",
        "/usr/local/bin/inkscape",
    ]
    for c in candidates:
        if c and os.path.isfile(c):
            return c
    return None


def _parse_len_mm(val: Optional[str]) -> Optional[float]:
    if not val:
        return None
    m = re.match(r"^\s*([0-9]+(?:\.[0-9]+)?)\s*(mm|cm|in|pt|px)?\s*$", val.strip(), re.I)
    if not m:
        return None
    num = float(m.group(1))
    unit = (m.group(2) or "px").lower()
    if unit == "mm":
        return num
    if unit == "cm":
        return num * 10.0
    if unit == "in":
        return num * 25.4
    if unit == "pt":
        return num * 25.4 / 72.0
    return num * 25.4 / 96.0


def normalize_svg_with_lxml(svg_bytes: bytes, title: str = "GOMZI Artwork") -> Tuple[bytes, Dict[str, Any]]:
    """
    Securely parses, sanitizes, and normalizes an SVG using lxml.
    - Disables XML entities & network resolution.
    - Strips <script>, <foreignObject>, on* attributes, and javascript: URIs.
    - Preserves defs, gradients, clipPaths, groups, paths, texts, and embedded images.
    - Extracts physical mm dimensions & object statistics.
    """
    parser = etree.XMLParser(
        resolve_entities=False,
        no_network=True,
        huge_tree=True,
        recover=True,
    )
    root = etree.fromstring(svg_bytes, parser=parser)
    if root is None:
        raise ValueError("Empty or invalid SVG XML.")

    # Remove unsafe tags
    for bad_tag in ("script", "foreignObject"):
        for el in root.xpath(f".//*[local-name()='{bad_tag}']"):
            parent = el.getparent()
            if parent is not None:
                parent.remove(el)

    # Strip unsafe event/script attributes
    for el in root.iter():
        for attr in list(el.attrib.keys()):
            low_attr = attr.lower()
            val = el.attrib.get(attr, "")
            if low_attr.startswith("on") or "javascript:" in val.lower() or "data:text/html" in val.lower():
                del el.attrib[attr]

    # Compute dimensions in mm
    w_mm = _parse_len_mm(root.attrib.get("width"))
    h_mm = _parse_len_mm(root.attrib.get("height"))
    vb = root.attrib.get("viewBox")
    if not vb and w_mm and h_mm:
        root.attrib["viewBox"] = f"0 0 {w_mm:.3f} {h_mm:.3f}"
    elif vb and (not w_mm or not h_mm):
        parts = re.split(r"[\s,]+", vb.strip())
        if len(parts) == 4:
            try:
                w_mm = w_mm or round(float(parts[2]) * 25.4 / 96.0, 2)
                h_mm = h_mm or round(float(parts[3]) * 25.4 / 96.0, 2)
            except Exception:
                pass

    w_mm = round(float(w_mm or 245.0), 2)
    h_mm = round(float(h_mm or 95.0), 2)

    # Stats
    path_count = len(root.xpath(".//*[local-name()='path']"))
    text_count = len(root.xpath(".//*[local-name()='text']"))
    image_count = len(root.xpath(".//*[local-name()='image']"))
    group_count = len(root.xpath(".//*[local-name()='g']"))
    gradient_count = len(root.xpath(".//*[local-name()='linearGradient' or local-name()='radialGradient']"))

    out_bytes = etree.tostring(root, encoding="utf-8", xml_declaration=True)
    return out_bytes, {
        "width_mm": w_mm,
        "height_mm": h_mm,
        "path_count": path_count,
        "text_count": text_count,
        "image_count": image_count,
        "group_count": group_count,
        "gradient_count": gradient_count,
        "svg_bytes": len(out_bytes),
    }


def convert_cdr_with_inkscape(
    file_bytes: bytes,
    filename: str,
    timeout_s: int = 60,
) -> Dict[str, Any]:
    """
    Runs Inkscape CLI (libcdr) on a .cdr file in an isolated temporary directory
    to produce normalized SVG, Vector PDF, and high-res PNG reference render.
    """
    ink_bin = find_inkscape_binary()
    if not ink_bin:
        return {"success": False, "error": "Inkscape binary not found on host."}

    fmt = detect_file_type(file_bytes, filename)
    ext = os.path.splitext(filename)[1].lower() or ".cdr"

    with tempfile.TemporaryDirectory(prefix="gomzi_cdr_") as tmpdir:
        in_path = os.path.join(tmpdir, f"input{ext}")
        svg_out = os.path.join(tmpdir, "artwork.svg")
        pdf_out = os.path.join(tmpdir, "artwork.pdf")
        png_out = os.path.join(tmpdir, "preview.png")

        with open(in_path, "wb") as f:
            f.write(file_bytes)

        # 1. Export Vector SVG
        p_svg = subprocess.run(
            [ink_bin, in_path, "--export-type=svg", f"--export-filename={svg_out}"],
            capture_output=True,
            timeout=timeout_s,
        )
        if p_svg.returncode != 0 or not os.path.isfile(svg_out) or os.path.getsize(svg_out) < 100:
            err_msg = (p_svg.stderr or p_svg.stdout or b"").decode("utf-8", errors="replace")[:300]
            return {"success": False, "error": f"Inkscape SVG export failed: {err_msg}"}

        with open(svg_out, "rb") as f:
            raw_svg = f.read()
        norm_svg, stats = normalize_svg_with_lxml(raw_svg, title=filename)

        # 2. Export Vector PDF (best-effort)
        pdf_bytes = b""
        try:
            p_pdf = subprocess.run(
                [ink_bin, svg_out, "--export-type=pdf", f"--export-filename={pdf_out}"],
                capture_output=True,
                timeout=timeout_s,
            )
            if p_pdf.returncode == 0 and os.path.isfile(pdf_out):
                with open(pdf_out, "rb") as f:
                    pdf_bytes = f.read()
        except Exception:
            pdf_bytes = b""

        # 3. Export Reference PNG at 180 DPI (best-effort)
        png_bytes = b""
        try:
            p_png = subprocess.run(
                [ink_bin, svg_out, "--export-type=png", "--export-dpi=180", f"--export-filename={png_out}"],
                capture_output=True,
                timeout=timeout_s,
            )
            if p_png.returncode == 0 and os.path.isfile(png_out):
                with open(png_out, "rb") as f:
                    png_bytes = f.read()
        except Exception:
            png_bytes = b""

        # Fallback preview from embedded CDR package if Inkscape PNG failed
        if not png_bytes:
            pkg = extract_cdr_package(file_bytes)
            if pkg.get("has_preview") and pkg.get("preview_bytes"):
                png_bytes = pkg["preview_bytes"]

        has_vector = (stats["path_count"] > 0) or (stats["text_count"] > 0)
        editability = "vector_editable" if has_vector else "preview_only"

        return {
            "success": True,
            "engine": "inkscape_libcdr",
            "source_format": fmt,
            "svg_bytes": norm_svg,
            "pdf_bytes": pdf_bytes,
            "png_bytes": png_bytes,
            "width_mm": stats["width_mm"],
            "height_mm": stats["height_mm"],
            "stats": stats,
            "editability_status": editability,
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }
