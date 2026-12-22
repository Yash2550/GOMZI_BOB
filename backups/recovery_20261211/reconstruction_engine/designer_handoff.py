"""
CorelDRAW Designer Handoff Package Builder & Font Inventory Extractor.

Produces a complete, source-preserving Designer Handoff ZIP without requiring
CorelDRAW on the editing laptop:
  01_Original.cdr
  02_Editable_Artwork.svg
  03_Editable_Vector.pdf
  04_Outlined_Artwork.svg
  05_High_Resolution_Preview.png
  06_Editable_Project.json
  07_Edit_Manifest.json
  08_Font_Report.json
  09_Layer_Report.json
  10_Compatibility_Report.json
  11_Designer_Instructions.txt
  12_Designer_Companion_Apply.py
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
import zipfile
from typing import Any, Dict, List, Optional

from .vector_exporter import build_coreldraw_svg, build_vector_pdf_from_fabric


def _installed_win_fonts() -> set[str]:
    fdir = r"C:\Windows\Fonts"
    if not os.path.isdir(fdir):
        return set()
    return {os.path.splitext(fn)[0].lower() for fn in os.listdir(fdir) if fn.lower().endswith((".ttf", ".otf", ".ttc"))}


def build_font_report(fabric_json: Dict[str, Any], cdr_bytes: Optional[bytes] = None) -> Dict[str, Any]:
    """Extracts used & CDR-referenced fonts and compares against installed Windows fonts."""
    used_fonts: List[str] = []
    for obj in fabric_json.get("objects") or []:
        fam = str(obj.get("fontFamily") or "").strip()
        if fam and fam not in used_fonts:
            used_fonts.append(fam)

    cdr_fonts: List[str] = []
    if cdr_bytes and cdr_bytes[:4] == b"PK\x03\x04":
        try:
            with zipfile.ZipFile(io.BytesIO(cdr_bytes)) as z:
                if "META-INF/textinfo.xml" in z.namelist():
                    txt_xml = z.read("META-INF/textinfo.xml").decode("utf-8", errors="ignore")
                    for m in re.findall(r'fontName\s*=\s*["\']([^"\']+)["\']|<font[^>]*>([^<]+)</font>', txt_xml, flags=re.I):
                        name = (m[0] or m[1] or "").strip()
                        if name and name not in cdr_fonts:
                            cdr_fonts.append(name)
        except Exception:
            pass

    installed = _installed_win_fonts()
    all_refs = list(dict.fromkeys(cdr_fonts + used_fonts))
    missing = [f for f in all_refs if not any(f.lower().replace(" ", "") in ins.replace(" ", "") for ins in installed)]
    return {
        "cdr_referenced_fonts": cdr_fonts,
        "canvas_fonts": used_fonts,
        "missing_fonts": missing,
        "note": "No commercial fonts are bundled; missing fonts retain their original references for the designer.",
    }


def _designer_companion_script() -> str:
    return '''"""
GOMZI BOB — Designer-Side CorelDRAW Companion Script.
Run on a Windows workstation with licensed CorelDRAW installed to apply
07_Edit_Manifest.json to a working copy of 01_Original.cdr.
"""
import hashlib, json, os, shutil, sys
import win32com.client

def main():
    here = os.path.dirname(os.path.abspath(__file__))
    orig_cdr = os.path.join(here, "01_Original.cdr")
    manifest_path = os.path.join(here, "07_Edit_Manifest.json")
    if not os.path.isfile(orig_cdr) or not os.path.isfile(manifest_path):
        print("Missing 01_Original.cdr or 07_Edit_Manifest.json")
        sys.exit(1)

    with open(manifest_path, "r", encoding="utf-8") as f:
        manifest = json.load(f)

    expected_sha = manifest.get("orig_sha256")
    if expected_sha:
        with open(orig_cdr, "rb") as cf:
            actual_sha = hashlib.sha256(cf.read()).hexdigest()
        if actual_sha != expected_sha:
            raise RuntimeError(f"Original CDR hash mismatch: {actual_sha} != {expected_sha}")

    work_cdr = os.path.join(here, "01_Edited_CorelDRAW_Output.cdr")
    shutil.copy2(orig_cdr, work_cdr)
    app = win32com.client.Dispatch("CorelDRAW.Application")
    app.Visible = True
    doc = app.OpenDocument(work_cdr)
    applied = 0
    for entry in manifest.get("edits", []):
        if entry.get("operation") == "replace_text" and entry.get("new_value") is not None:
            old_v = str(entry.get("previous_value") or "")
            new_v = str(entry.get("new_value"))
            for sh in doc.ActivePage.FindShapes(Type=6):  # cdrTextShape=6
                try:
                    if old_v and old_v in sh.Text.Story.Text:
                        sh.Text.Story.Text = sh.Text.Story.Text.replace(old_v, new_v)
                        applied += 1
                except Exception:
                    pass
    doc.Save()
    print(f"Applied {applied} edit(s) to {work_cdr}")

if __name__ == "__main__":
    main()
'''


def build_designer_handoff_zip(
    fabric_json: Dict[str, Any],
    stem: str = "GOMZI_Designer_Handoff",
    width_mm: float = 160.0,
    height_mm: float = 65.0,
    orig_cdr_bytes: Optional[bytes] = None,
    preview_png_bytes: Optional[bytes] = None,
    edit_manifest: Optional[List[Dict[str, Any]]] = None,
    compatibility_info: Optional[Dict[str, Any]] = None,
) -> bytes:
    """Builds the complete CorelDRAW Designer Handoff ZIP package."""
    svg_edit = build_coreldraw_svg(fabric_json, width_mm=width_mm, height_mm=height_mm, outline_text=False, title=stem)
    svg_out = build_coreldraw_svg(fabric_json, width_mm=width_mm, height_mm=height_mm, outline_text=True, title=stem)
    vec_pdf = build_vector_pdf_from_fabric(fabric_json, width_mm=width_mm, height_mm=height_mm, title=stem)

    orig_sha = hashlib.sha256(orig_cdr_bytes).hexdigest() if orig_cdr_bytes else None
    font_report = build_font_report(fabric_json, cdr_bytes=orig_cdr_bytes)
    objs = fabric_json.get("objects") or []
    layer_report = {
        "total_objects": len(objs),
        "layers": [
            {"index": i, "name": o.get("name") or o.get("type"), "type": o.get("type"), "layerCategory": o.get("layerCategory", "")}
            for i, o in enumerate(objs[:500])
        ],
    }
    manifest_doc = {
        "stem": stem,
        "orig_sha256": orig_sha,
        "physical_dimensions_mm": {"width": width_mm, "height": height_mm},
        "edits": edit_manifest or [],
    }
    compat_doc = compatibility_info or {
        "independent_vector_editing": True,
        "native_cdr_written_on_sender": False,
        "note": "02_Editable_Artwork.svg and 03_Editable_Vector.pdf open directly in CorelDRAW; use 12_Designer_Companion_Apply.py to apply 07_Edit_Manifest.json to 01_Original.cdr.",
    }
    instructions = (
        f"GOMZI BOB — CorelDRAW Designer Handoff Package ({stem})\n"
        f"Physical Dimensions: {width_mm:.2f} x {height_mm:.2f} mm\n\n"
        f"Contents:\n"
        f"  - 01_Original.cdr (if included): Untouched source CorelDRAW file (SHA-256: {orig_sha or 'N/A'})\n"
        f"  - 02_Editable_Artwork.svg: Open/Import in CorelDRAW with editable text & vector paths.\n"
        f"  - 03_Editable_Vector.pdf: Vector PDF print/edit reference.\n"
        f"  - 04_Outlined_Artwork.svg: Outlined curve fallback if fonts are missing.\n"
        f"  - 07_Edit_Manifest.json & 12_Designer_Companion_Apply.py: Apply edits directly to 01_Original.cdr on a licensed CorelDRAW PC.\n"
    )

    out_io = io.BytesIO()
    with zipfile.ZipFile(out_io, "w", zipfile.ZIP_DEFLATED) as z:
        if orig_cdr_bytes:
            z.writestr("01_Original.cdr", orig_cdr_bytes)
        z.writestr("02_Editable_Artwork.svg", svg_edit)
        z.writestr("03_Editable_Vector.pdf", vec_pdf)
        z.writestr("04_Outlined_Artwork.svg", svg_out)
        if preview_png_bytes:
            z.writestr("05_High_Resolution_Preview.png", preview_png_bytes)
        z.writestr("06_Editable_Project.json", json.dumps(fabric_json, indent=2).encode("utf-8"))
        z.writestr("07_Edit_Manifest.json", json.dumps(manifest_doc, indent=2).encode("utf-8"))
        z.writestr("08_Font_Report.json", json.dumps(font_report, indent=2).encode("utf-8"))
        z.writestr("09_Layer_Report.json", json.dumps(layer_report, indent=2).encode("utf-8"))
        z.writestr("10_Compatibility_Report.json", json.dumps(compat_doc, indent=2).encode("utf-8"))
        z.writestr("11_Designer_Instructions.txt", instructions.encode("utf-8"))
        z.writestr("12_Designer_Companion_Apply.py", _designer_companion_script().encode("utf-8"))
    return out_io.getvalue()
