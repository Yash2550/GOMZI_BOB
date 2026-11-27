"""
scripts/import_templates.py — Incremental Pre-Processed Template Library Importer
===============================================================================
Usage:
    python scripts/import_templates.py --source master_templates
"""

import argparse
import hashlib
import json
import os
import sys

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from app import app  # noqa: E402
from database import db  # noqa: E402
from models import TemplateItem  # noqa: E402
from services.template_import_service import (  # noqa: E402
    ALLOWED_TEMPLATE_EXTS,
    STORAGE_ROOT,
    _convert_single_template,
    _suggest_metadata_from_filename,
)


def import_directory(source_dir: str, reprocess_preview: bool = False, limit: int = 0) -> dict:
    if not os.path.isdir(source_dir):
        raise FileNotFoundError(f"Source directory not found: {source_dir}")

    discovered = []
    for root, _, files in os.walk(source_dir):
        for fn in sorted(files):
            if os.path.splitext(fn)[1].lower() in ALLOWED_TEMPLATE_EXTS:
                discovered.append(os.path.join(root, fn))

    summary = {
        "source_dir": source_dir,
        "discovered": len(discovered),
        "imported": 0,
        "skipped_unchanged": 0,
        "ready": 0,
        "needs_review": 0,
        "failed": 0,
    }

    with app.app_context():
        for fpath in discovered:
            if limit and (summary["imported"] + summary.get("upgraded", 0)) >= limit:
                break
            fname = os.path.basename(fpath)
            with open(fpath, "rb") as fp:
                fbytes = fp.read()
            fhash = hashlib.sha256(fbytes).hexdigest()

            existing = TemplateItem.query.filter_by(file_hash=fhash).first()
            if existing:
                if reprocess_preview and existing.conversion_engine == "cdr_preview":
                    tpl = existing
                    is_upgrade = True
                else:
                    summary["skipped_unchanged"] += 1
                    continue
            else:
                is_upgrade = False
                meta = _suggest_metadata_from_filename(fname)
                tpl = TemplateItem(
                    title=meta["title"],
                    original_filename=fname,
                    file_hash=fhash,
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

            try:
                tpl_dir = os.path.join(STORAGE_ROOT, str(tpl.id))
                res = _convert_single_template(fbytes, fname, tpl_dir, tpl.id)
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
                db.session.commit()

                if is_upgrade:
                    summary["upgraded"] = summary.get("upgraded", 0) + 1
                else:
                    summary["imported"] += 1
                if res["conversion_status"] == "ready":
                    summary["ready"] += 1
                elif res["conversion_status"] == "needs_review":
                    summary["needs_review"] += 1
                else:
                    summary["failed"] += 1
            except Exception as exc:
                db.session.rollback()
                summary["failed"] += 1
                print(f"[FAILED] {fname}: {exc}")

    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Incremental Pre-Processed Template Importer")
    parser.add_argument("--source", default="cdr", help="CDR templates directory (default: cdr)")
    parser.add_argument("--reprocess-preview", action="store_true", help="Upgrade existing cdr_preview templates with Inkscape vector SVG/PDF")
    parser.add_argument("--limit", type=int, default=0, help="Max templates to process in this run (0 = all)")
    args = parser.parse_args()
    result = import_directory(args.source, reprocess_preview=args.reprocess_preview, limit=args.limit)
    print(json.dumps(result, indent=2))
