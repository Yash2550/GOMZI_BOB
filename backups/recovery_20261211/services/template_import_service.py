"""
services/template_import_service.py — Scalable Bulk CDR / SVG / PDF / ZIP Template Import Engine
==================================================================================================
Handles single/multi-file uploads, safe ZIP extraction, server-side folder import,
SHA-256 duplicate detection, multi-strategy conversion (CorelDRAW Bridge -> Inkscape ->
PyMuPDF / SVG / CDR Package Preview / Raster), quality verification, and background jobs.
"""

import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import requests
from PIL import Image

from cdr_import_engine import detect_file_type, extract_cdr_package, sanitize_svg
from database import db
from models import TemplateImportItem, TemplateImportJob, TemplateItem

try:
    import fitz  # PyMuPDF
    HAS_PYMUPDF = True
except ImportError:
    HAS_PYMUPDF = False

STORAGE_ROOT = os.path.join("storage", "templates")
STAGING_ROOT = os.path.join("storage", "import_staging")
CDR_FOLDER_ROOT = "cdr"
MASTER_TEMPLATES_ROOT = "master_templates"
os.makedirs(STORAGE_ROOT, exist_ok=True)
os.makedirs(STAGING_ROOT, exist_ok=True)
os.makedirs(CDR_FOLDER_ROOT, exist_ok=True)
os.makedirs(MASTER_TEMPLATES_ROOT, exist_ok=True)

ALLOWED_TEMPLATE_EXTS = {".cdr", ".svg", ".pdf", ".png", ".jpg", ".jpeg", ".webp", ".ai", ".eps"}
MAX_ZIP_FILES = 300
MAX_ZIP_UNCOMPRESSED_BYTES = 500 * 1024 * 1024  # 500 MB archive-bomb guard

_executor = ThreadPoolExecutor(max_workers=2)


def get_available_converters() -> dict:
    bridge_url = (os.getenv("CORELDRAW_BRIDGE_URL") or "http://127.0.0.1:5055").rstrip("/")
    bridge_ok = False
    try:
        r = requests.get(f"{bridge_url}/health", timeout=1.2)
        bridge_ok = r.status_code == 200
    except Exception:
        bridge_ok = False
    return {
        "coreldraw_bridge": bridge_ok,
        "coreldraw_bridge_url": bridge_url,
        "inkscape": bool(shutil.which("inkscape")),
        "libreoffice": bool(shutil.which("soffice")),
        "pymupdf": HAS_PYMUPDF,
        "cdr_package_extractor": True,
    }


def _suggest_metadata_from_filename(filename: str) -> dict:
    base = os.path.splitext(os.path.basename(filename))[0]
    clean_title = re.sub(r"[_\-]+", " ", base).strip() or "Packaging Template"
    low = clean_title.lower()

    cat = "Other Products"
    cat_rules = [
        ("whey", "Whey Protein"),
        ("mass gainer", "Mass Gainer"),
        ("gainer", "Mass Gainer"),
        ("creatine", "Creatine"),
        ("pre workout", "Pre-Workout"),
        ("pre-workout", "Pre-Workout"),
        ("bcaa", "BCAA"),
        ("eaa", "EAA"),
        ("glutathione", "Glutathione"),
        ("multivitamin", "Multivitamin"),
        ("calcium", "Calcium"),
        ("biotin", "Biotin"),
        ("omega", "Omega 3"),
        ("vitamin c", "Vitamin C"),
        ("vitamin d", "Vitamin D3"),
        ("sachet", "Single Serving Sachets"),
    ]
    for kw, label in cat_rules:
        if kw in low:
            cat = label
            break

    pkg = "Protein Jar"
    if "sachet" in low or "stick" in low:
        pkg = "Sachet"
    elif "pouch" in low or "doypack" in low:
        pkg = "Stand-Up Pouch"
    elif "bottle" in low or "cap" in low or "tab" in low or "softgel" in low:
        pkg = "Supplement Bottle"
    elif "box" in low or "carton" in low:
        pkg = "Carton Box"

    cap_match = re.search(r"(\d+(?:\.\d+)?\s*(?:kg|g|gm|ml|capsules|caps|tabs|tablets))", low)
    capacity = cap_match.group(1).upper().replace("GM", "G") if cap_match else ("Single Serving" if pkg == "Sachet" else "1 kg")

    flavour = ""
    for fl in ("chocolate", "vanilla", "strawberry", "mango", "watermelon", "fruit punch", "blue raspberry", "coffee", "lemon", "orange", "unflavoured"):
        if fl in low:
            flavour = fl.title()
            break

    return {
        "title": clean_title[:180],
        "category": cat,
        "packaging_type": pkg,
        "capacity": capacity,
        "flavour": flavour,
    }


def _save_preview_variants(img: Image.Image, preview_dir: str):
    os.makedirs(preview_dir, exist_ok=True)
    orig_path = os.path.join(preview_dir, "original.png")
    thumb_path = os.path.join(preview_dir, "thumbnail.webp")
    hires_path = os.path.join(preview_dir, "preview.webp")

    rgb_img = img.convert("RGBA") if img.mode in ("RGBA", "LA", "P") else img.convert("RGB")
    rgb_img.save(orig_path, format="PNG")

    hires = rgb_img.copy()
    hires.thumbnail((2000, 1400), Image.Resampling.LANCZOS)
    hires.save(hires_path, format="WEBP", quality=90)

    thumb = rgb_img.copy()
    thumb.thumbnail((720, 480), Image.Resampling.LANCZOS)
    thumb.save(thumb_path, format="WEBP", quality=86)
    return hires_path, thumb_path, orig_path


def _convert_single_template(file_bytes: bytes, filename: str, tpl_dir: str, tpl_id: int) -> dict:
    fmt = detect_file_type(file_bytes, filename)
    orig_dir = os.path.join(tpl_dir, "original")
    vec_dir = os.path.join(tpl_dir, "vector")
    prev_dir = os.path.join(tpl_dir, "preview")
    edit_dir = os.path.join(tpl_dir, "editor")
    meta_dir = os.path.join(tpl_dir, "metadata")
    for d in (orig_dir, vec_dir, prev_dir, edit_dir, meta_dir):
        os.makedirs(d, exist_ok=True)

    ext = os.path.splitext(filename)[1].lower() or f".{fmt}"
    orig_file_path = os.path.join(orig_dir, f"source{ext}")
    with open(orig_file_path, "wb") as f:
        f.write(file_bytes)

    width_mm, height_mm = 245.0, 95.0
    svg_path = ""
    pdf_path = ""
    preview_path = ""
    thumb_path = ""
    conversion_engine = "cdr_preview"
    conversion_status = "needs_review"
    editability_status = "preview_only"
    missing_fonts = []
    unsupported_features = []
    scene_obj = {"version": "5.3.1", "objects": []}

    # Strategy 1: Native SVG
    if fmt == "svg":
        svg_text = sanitize_svg(file_bytes.decode("utf-8", errors="replace"))
        svg_path = os.path.join(vec_dir, "artwork.svg")
        with open(svg_path, "w", encoding="utf-8") as f:
            f.write(svg_text)
        try:
            from services.hybrid_vector_asset_service import externalize_svg_raster_assets
            externalize_svg_raster_assets(svg_path, tpl_id, force=True)
        except Exception:
            pass
        conversion_engine = "svg_native"
        conversion_status = "ready"
        editability_status = "native_editable"
        # Extract viewBox dimensions if present
        vb = re.search(r'viewBox\s*=\s*["\'][\d.\-]+\s+[\d.\-]+\s+([\d.]+)\s+([\d.]+)["\']', svg_text)
        if vb:
            width_mm = round(float(vb.group(1)) * 0.264583, 1)
            height_mm = round(float(vb.group(2)) * 0.264583, 1)
        scene_obj = {
            "version": "5.3.1",
            "sourceFormat": "svg",
            "svgUrl": f"/api/templates/assets/{tpl_id}/svg",
            "objects": [],
        }

    # Strategy 2: PDF / PDF-compatible AI via PyMuPDF
    elif fmt in ("pdf", "ai") and HAS_PYMUPDF:
        pdf_path = orig_file_path
        doc = fitz.open(stream=file_bytes, filetype="pdf")
        if len(doc) > 0:
            page = doc[0]
            rect = page.rect
            width_mm = round(rect.width * 25.4 / 72.0, 1)
            height_mm = round(rect.height * 25.4 / 72.0, 1)
            pix = page.get_pixmap(dpi=200)
            img = Image.open(io.BytesIO(pix.tobytes("png")))
            preview_path, thumb_path, _ = _save_preview_variants(img, prev_dir)
            text_blocks = page.get_text("blocks")
            # Extract native vector SVG from PDF page so PDFs stay razor-sharp at 6400% zoom
            try:
                from services.hybrid_vector_asset_service import (
                    extract_pdf_page_as_svg_or_hi_res,
                    externalize_svg_raster_assets,
                )
                pdf_svg_res = extract_pdf_page_as_svg_or_hi_res(file_bytes, 0)
                if pdf_svg_res.get("ok") and pdf_svg_res.get("svg_bytes"):
                    svg_path = os.path.join(vec_dir, "artwork.svg")
                    with open(svg_path, "wb") as f:
                        f.write(pdf_svg_res["svg_bytes"])
                    externalize_svg_raster_assets(svg_path, tpl_id, force=True)
            except Exception:
                pass
            conversion_engine = "pymupdf_vector" if svg_path else "pymupdf"
            conversion_status = "ready"
            editability_status = "vector_editable" if svg_path else ("partially_editable" if text_blocks else "preview_only")
            scene_obj = {
                "version": "5.3.1",
                "sourceFormat": fmt,
                "physicalWidthMm": width_mm,
                "physicalHeightMm": height_mm,
                "svgUrl": f"/api/templates/assets/{tpl_id}/svg" if svg_path else "",
                "backgroundImageUrl": f"/api/templates/assets/{tpl_id}/preview",
                "objects": [],
            }
        doc.close()

    # Strategy 3: CorelDRAW (.CDR) — GomziCDREngine (Inkscape 1.4+ / libcdr) -> CDR Package Extractor
    elif fmt in ("cdr", "cdr_legacy"):
        from services.gomzi_cdr_engine import convert_cdr_with_inkscape
        converted_via_cli = False
        ink_res = convert_cdr_with_inkscape(file_bytes, filename, timeout_s=60)
        if ink_res.get("success"):
            svg_path = os.path.join(vec_dir, "artwork.svg")
            with open(svg_path, "wb") as f:
                f.write(ink_res["svg_bytes"])
            try:
                from services.hybrid_vector_asset_service import externalize_svg_raster_assets
                externalize_svg_raster_assets(svg_path, tpl_id, force=True)
            except Exception:
                pass
            if ink_res.get("pdf_bytes"):
                pdf_path = os.path.join(vec_dir, "artwork.pdf")
                with open(pdf_path, "wb") as f:
                    f.write(ink_res["pdf_bytes"])
            if ink_res.get("png_bytes"):
                img = Image.open(io.BytesIO(ink_res["png_bytes"]))
                preview_path, thumb_path, _ = _save_preview_variants(img, prev_dir)
            width_mm = float(ink_res.get("width_mm") or 245.0)
            height_mm = float(ink_res.get("height_mm") or 95.0)
            conversion_engine = "inkscape_libcdr"
            conversion_status = "ready"
            editability_status = ink_res.get("editability_status") or "vector_editable"
            scene_obj = {
                "version": "5.3.1",
                "schema": "gomzi.doc.v1",
                "sourceFormat": "cdr",
                "physicalWidthMm": width_mm,
                "physicalHeightMm": height_mm,
                "svgUrl": f"/api/templates/assets/{tpl_id}/svg",
                "backgroundImageUrl": f"/api/templates/assets/{tpl_id}/preview",
                "stats": ink_res.get("stats") or {},
                "objects": [],
            }
            converted_via_cli = True
        elif ink_res.get("error"):
            unsupported_features.append(ink_res["error"])

        if not converted_via_cli:
            pkg_info = extract_cdr_package(file_bytes)
            width_mm = float(pkg_info.get("width_mm") or 245.0)
            height_mm = float(pkg_info.get("height_mm") or 95.0)
            unsupported_features.extend(pkg_info.get("warnings") or [])
            if pkg_info.get("has_preview") and pkg_info.get("preview_bytes"):
                img = Image.open(io.BytesIO(pkg_info["preview_bytes"]))
                preview_path, thumb_path, _ = _save_preview_variants(img, prev_dir)
                conversion_engine = "cdr_preview"
                conversion_status = "ready"
                editability_status = "preview_only"
                unsupported_features.append(
                    "Native CorelDRAW COM bridge or Inkscape not active; extracted embedded CDR preview & preserved original .cdr bytes."
                )
                scene_obj = {
                    "version": "5.3.1",
                    "sourceFormat": "cdr",
                    "backgroundImageUrl": f"/api/templates/assets/{tpl_id}/preview",
                    "objects": [],
                }
            else:
                conversion_engine = "cdr_preview"
                conversion_status = "needs_review"
                editability_status = "preview_only"
                unsupported_features.append("Legacy/unpreviewed CDR format; requires Windows CorelDRAW Bridge for full extraction.")

    # Strategy 4: Raster Artwork (PNG / JPG / WEBP)
    elif fmt in ("png", "jpg", "jpeg", "webp"):
        img = Image.open(io.BytesIO(file_bytes))
        width_mm = round(img.width * 25.4 / 300.0, 1)
        height_mm = round(img.height * 25.4 / 300.0, 1)
        preview_path, thumb_path, _ = _save_preview_variants(img, prev_dir)
        conversion_engine = "raster_preserve"
        conversion_status = "ready"
        editability_status = "preview_only"
        scene_obj = {
            "version": "5.3.1",
            "sourceFormat": fmt,
            "backgroundImageUrl": f"/api/templates/assets/{tpl_id}/preview",
            "objects": [],
        }

    else:
        conversion_status = "failed"
        unsupported_features.append(f"Unsupported file format: {fmt}")

    # Persist scene.json, manifest.json & conversion_report.json
    with open(os.path.join(edit_dir, "scene.json"), "w", encoding="utf-8") as f:
        json.dump(scene_obj, f)

    report = {
        "template_id": tpl_id,
        "source_format": fmt,
        "conversion_engine": conversion_engine,
        "conversion_status": conversion_status,
        "editability_status": editability_status,
        "width_mm": width_mm,
        "height_mm": height_mm,
        "missing_fonts": missing_fonts,
        "unsupported_features": unsupported_features,
        "verified_at": datetime.utcnow().isoformat(),
    }
    with open(os.path.join(meta_dir, "conversion_report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    return {
        "fmt": fmt,
        "width_mm": width_mm,
        "height_mm": height_mm,
        "dimensions": f"{round(width_mm / 10.0, 1)} × {round(height_mm / 10.0, 1)} cm",
        "original_path": orig_file_path,
        "svg_path": svg_path,
        "pdf_path": pdf_path,
        "preview_path": preview_path,
        "thumbnail_path": thumb_path,
        "conversion_engine": conversion_engine,
        "conversion_status": conversion_status,
        "editability_status": editability_status,
        "missing_fonts": missing_fonts,
        "unsupported_features": unsupported_features,
        "report": report,
        "scene_obj": scene_obj,
    }


def stage_uploaded_files_for_job(app, file_entries: list, user_id: int) -> TemplateImportJob:
    """
    `file_entries` is a list of (filename, file_bytes). Expands safe .zip archives,
    stages files on disk, creates TemplateImportJob & TemplateImportItem records,
    and dispatches background conversion.
    """
    job_id = f"imp_{uuid.uuid4().hex[:12]}"
    job_stage_dir = os.path.join(STAGING_ROOT, job_id)
    os.makedirs(job_stage_dir, exist_ok=True)

    expanded = []
    for fname, raw_bytes in file_entries:
        lower = (fname or "").lower()
        if lower.endswith(".zip"):
            try:
                with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
                    total_uncomp = 0
                    for idx, info in enumerate(zf.infolist()):
                        if idx >= MAX_ZIP_FILES:
                            break
                        if info.is_dir():
                            continue
                        # Prevent path traversal
                        member_name = os.path.basename(info.filename.replace("\\", "/"))
                        if not member_name or member_name.startswith("."):
                            continue
                        ext = os.path.splitext(member_name)[1].lower()
                        if ext not in ALLOWED_TEMPLATE_EXTS:
                            continue
                        total_uncomp += info.file_size
                        if total_uncomp > MAX_ZIP_UNCOMPRESSED_BYTES:
                            break
                        expanded.append((member_name, zf.read(info.filename)))
            except Exception:
                expanded.append((fname, raw_bytes))
        else:
            ext = os.path.splitext(lower)[1]
            if ext in ALLOWED_TEMPLATE_EXTS:
                expanded.append((os.path.basename(fname), raw_bytes))

    job = TemplateImportJob(
        id=job_id,
        created_by_id=user_id,
        status="queued",
        total_files=len(expanded),
    )
    db.session.add(job)
    db.session.flush()

    for idx, (fname, fbytes) in enumerate(expanded):
        fhash = hashlib.sha256(fbytes).hexdigest()
        staged_path = os.path.join(job_stage_dir, f"{idx:04d}_{re.sub(r'[^a-zA-Z0-9._-]', '_', fname)}")
        with open(staged_path, "wb") as f:
            f.write(fbytes)
        db.session.add(TemplateImportItem(
            job_id=job_id,
            filename=fname,
            file_size=len(fbytes),
            file_hash=fhash,
            staged_path=staged_path,
            stage="queued",
            status="queued",
        ))

    db.session.commit()
    _executor.submit(_run_import_job_worker, app, job_id)
    return job


def _run_import_job_worker(app, job_id: str):
    with app.app_context():
        job = db.session.get(TemplateImportJob, job_id)
        if not job or job.cancelled:
            return
        job.status = "running"
        db.session.commit()

        items = TemplateImportItem.query.filter_by(job_id=job_id).order_by(TemplateImportItem.id.asc()).all()
        for item in items:
            db.session.refresh(job)
            if job.cancelled:
                item.status = "cancelled"
                item.stage = "cancelled"
                db.session.commit()
                continue

            if item.status in ("ready", "duplicate", "needs_review"):
                continue

            try:
                item.stage = "validating"
                item.status = "running"
                db.session.commit()

                # Duplicate detection by SHA-256
                dup = TemplateItem.query.filter_by(file_hash=item.file_hash).first()
                if dup:
                    item.stage = "duplicate"
                    item.status = "duplicate"
                    item.template_id = dup.id
                    job.duplicate_count += 1
                    job.processed_files += 1
                    db.session.commit()
                    continue

                with open(item.staged_path, "rb") as f:
                    fbytes = f.read()

                meta = _suggest_metadata_from_filename(item.filename)
                tpl = TemplateItem(
                    title=meta["title"],
                    original_filename=item.filename,
                    file_hash=item.file_hash,
                    category=meta["category"],
                    packaging_type=meta["packaging_type"],
                    capacity=meta["capacity"],
                    flavour=meta["flavour"],
                    conversion_status="processing",
                    publication_status="draft",
                    is_active=True,
                )
                db.session.add(tpl)
                db.session.flush()

                item.stage = "converting"
                db.session.commit()

                tpl_dir = os.path.join(STORAGE_ROOT, str(tpl.id))
                res = _convert_single_template(fbytes, item.filename, tpl_dir, tpl.id)

                tpl.source_format = res["fmt"]
                tpl.width_mm = res["width_mm"]
                tpl.height_mm = res["height_mm"]
                tpl.dimensions = res["dimensions"]
                tpl.original_path = res["original_path"]
                tpl.svg_path = res["svg_path"]
                tpl.pdf_path = res["pdf_path"]
                tpl.preview_path = res["preview_path"]
                tpl.thumbnail_path = res["thumbnail_path"]
                tpl.conversion_engine = res["conversion_engine"]
                tpl.conversion_status = res["conversion_status"]
                tpl.editability_status = res["editability_status"]
                tpl.missing_fonts = json.dumps(res["missing_fonts"])
                tpl.unsupported_features = json.dumps(res["unsupported_features"])
                tpl.conversion_report = json.dumps(res["report"])
                tpl.canvas_json = json.dumps(res["scene_obj"])
                tpl.publication_status = "published" if res["conversion_status"] == "ready" else "draft"

                item.template_id = tpl.id
                item.conversion_engine = res["conversion_engine"]
                item.editability_status = res["editability_status"]
                item.stage = "completed"
                item.status = res["conversion_status"]
                if res["conversion_status"] == "ready":
                    job.success_count += 1
                elif res["conversion_status"] == "needs_review":
                    job.review_count += 1
                else:
                    job.failed_count += 1
                job.processed_files += 1
                db.session.commit()
            except Exception as exc:
                item.stage = "failed"
                item.status = "failed"
                item.error_message = str(exc)
                job.failed_count += 1
                job.processed_files += 1
                db.session.commit()

        if job.cancelled:
            job.status = "cancelled"
        elif job.failed_count and (job.success_count or job.review_count):
            job.status = "partial"
        elif job.failed_count and not (job.success_count or job.review_count):
            job.status = "failed"
        else:
            job.status = "completed"
        db.session.commit()
