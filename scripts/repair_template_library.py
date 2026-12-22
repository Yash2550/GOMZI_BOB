"""
Idempotent CLI for Auditing, Repairing, and Verifying the GOMZI BOB PRO CDR Template Library.

Usage:
    python scripts/repair_template_library.py --audit-only
    python scripts/repair_template_library.py --repair --resume
    python scripts/repair_template_library.py --verify --all
"""
from __future__ import annotations

import argparse
import json
import os
import sys

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from app import app, db
from models import TemplateItem
from services.cdr_orchestrator import (
    convert_cdr_with_inkscape,
    discover_cdr_files,
    ensure_studio_svg_and_classify,
    inspect_svg_capabilities,
)


def run_audit() -> dict:
    disc = discover_cdr_files("cdr")
    with app.app_context():
        rows = TemplateItem.query.all()
        db_by_hash = {r.file_hash: r for r in rows if r.file_hash}
        missing_in_db = [
            h for h in disc["unique_by_hash"] if h not in db_by_hash
        ]
        missing_svg = 0
        unexternalized_big_svg = 0
        bitmap_only_marked_vector = 0
        for r in rows:
            is_real_cdr = bool(r.source_format == "cdr" and (r.original_filename or r.original_path))
            if not is_real_cdr:
                continue
            if not r.svg_path or not os.path.isfile(r.svg_path):
                missing_svg += 1
                continue
            studio_svg = os.path.join(os.path.dirname(r.svg_path), "artwork_studio.svg")
            if os.path.getsize(r.svg_path) > 5 * 1024 * 1024 and not os.path.isfile(studio_svg):
                unexternalized_big_svg += 1
            check_path = studio_svg if os.path.isfile(studio_svg) else r.svg_path
            caps = inspect_svg_capabilities(check_path)
            if caps.get("bitmap_only") and r.editability_status == "vector_editable":
                bitmap_only_marked_vector += 1

        report = {
            "cdr_files_discovered": disc["total_files"],
            "unique_cdr_hashes": disc["unique_count"],
            "duplicate_aliases": disc["total_files"] - disc["unique_count"],
            "db_total_templates": len(rows),
            "missing_in_db": len(missing_in_db),
            "cdr_missing_svg": missing_svg,
            "unexternalized_big_svg": unexternalized_big_svg,
            "bitmap_only_marked_vector": bitmap_only_marked_vector,
        }
        print(json.dumps(report, indent=2))
        return report


def run_repair(resume: bool = True) -> dict:
    disc = discover_cdr_files("cdr")
    repaired = 0
    reclassified = 0
    failed = 0

    with app.app_context():
        rows = TemplateItem.query.filter(
            TemplateItem.source_format == "cdr",
            (TemplateItem.original_filename != "") | (TemplateItem.original_path != ""),
        ).all()
        for r in rows:
            if not r.svg_path or not os.path.isfile(r.svg_path):
                if r.original_path and os.path.isfile(r.original_path):
                    out_svg = os.path.join("storage", "templates", str(r.id), "vector", "artwork.svg")
                    out_png = os.path.join("storage", "templates", str(r.id), "preview.png")
                    conv = convert_cdr_with_inkscape(r.original_path, out_svg, out_png_path=out_png)
                    if conv.get("ok"):
                        r.svg_path = out_svg
                        if os.path.isfile(out_png):
                            r.preview_path = out_png
                        repaired += 1
                    else:
                        r.conversion_status = "failed"
                        failed += 1
                        continue
                else:
                    failed += 1
                    continue

            caps = ensure_studio_svg_and_classify(r.id, r.svg_path)
            if not caps.get("ok"):
                r.conversion_status = "needs_review"
                failed += 1
                continue

            new_edit = caps.get("editability_status") or r.editability_status
            if new_edit != r.editability_status:
                r.editability_status = new_edit
                reclassified += 1

            # Sync honest physical dimensions from SVG when available
            if caps.get("width_mm") and caps.get("height_mm"):
                r.width_mm = caps["width_mm"]
                r.height_mm = caps["height_mm"]
                r.dimensions = f"{int(round(r.width_mm))} x {int(round(r.height_mm))} mm"

            try:
                rep = json.loads(r.conversion_report or "{}")
            except Exception:
                rep = {}
            rep.update({
                "vector_paths": caps.get("vector_paths", 0),
                "live_texts": caps.get("live_texts", 0),
                "images": caps.get("images", 0),
                "gradients": caps.get("gradients", 0),
                "bitmap_only": caps.get("bitmap_only", False),
                "studio_svg_ready": bool(caps.get("externalized")),
                "duplicate_aliases": [
                    a["rel_path"]
                    for a in disc["unique_by_hash"].get(r.file_hash or "", {}).get("aliases", [])
                ],
            })
            r.conversion_report = json.dumps(rep)

            try:
                cj = json.loads(r.canvas_json or "{}")
            except Exception:
                cj = {}
            if isinstance(cj, dict):
                cj["sourceTemplateId"] = r.id
                cj["sourceHash"] = r.file_hash or ""
                cj["svgUrl"] = f"/api/templates/assets/{r.id}/svg"
                cj["physicalWidthMm"] = float(r.width_mm or 160.0)
                cj["physicalHeightMm"] = float(r.height_mm or 65.0)
                cj["editabilityStatus"] = r.editability_status
                r.canvas_json = json.dumps(cj)

        db.session.commit()

    summary = {
        "repaired_svgs": repaired,
        "reclassified_editability": reclassified,
        "failed": failed,
    }
    print(json.dumps(summary, indent=2))
    return summary


def run_verify_all() -> dict:
    with app.app_context():
        rows = TemplateItem.query.filter(
            TemplateItem.source_format == "cdr",
            (TemplateItem.original_filename != "") | (TemplateItem.original_path != ""),
        ).all()
        verified = 0
        broken = []
        counts_by_editability = {}
        for r in rows:
            counts_by_editability[r.editability_status] = counts_by_editability.get(r.editability_status, 0) + 1
            studio_svg = (
                os.path.join(os.path.dirname(r.svg_path), "artwork_studio.svg")
                if r.svg_path else ""
            )
            check_path = studio_svg if (studio_svg and os.path.isfile(studio_svg)) else (r.svg_path or "")
            caps = inspect_svg_capabilities(check_path)
            if not caps.get("ok"):
                broken.append({"id": r.id, "title": r.title, "error": caps.get("error")})
            else:
                verified += 1

        out = {
            "cdr_templates_checked": len(rows),
            "verified_parseable_svgs": verified,
            "broken_count": len(broken),
            "editability_breakdown": counts_by_editability,
            "broken": broken[:10],
        }
        print(json.dumps(out, indent=2))
        return out


def main() -> int:
    parser = argparse.ArgumentParser(description="GOMZI BOB PRO CDR Template Library Repair & Verification")
    parser.add_argument("--audit-only", action="store_true", help="Audit CDR files and DB state without modifying anything")
    parser.add_argument("--repair", action="store_true", help="Repair missing SVGs, externalize oversized rasters, and reclassify capabilities")
    parser.add_argument("--resume", action="store_true", help="Skip already valid conversions when repairing")
    parser.add_argument("--verify", action="store_true", help="Verify all template SVGs and capability metadata")
    parser.add_argument("--all", action="store_true", help="Verify all templates")
    args = parser.parse_args()

    if args.audit_only:
        run_audit()
        return 0
    if args.repair:
        run_repair(resume=bool(args.resume))
    if args.verify or args.all:
        res = run_verify_all()
        return 0 if res["broken_count"] == 0 else 1
    if not (args.audit_only or args.repair or args.verify or args.all):
        parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
