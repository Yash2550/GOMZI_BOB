"""
Production Export Blueprint for GOMZI BOB PRO.
Provides /api/export/capabilities, /api/export/calculate, and /api/export/production
with tenant-scoped ExportFile history persistence.
"""
from __future__ import annotations

import io
import os
import time
from flask import Blueprint, jsonify, request, send_file
from flask_login import current_user, login_required
from werkzeug.utils import secure_filename

from models import DesignVersion, ExportFile, SavedProject, db
from reconstruction_engine.coreldraw_bridge_client import get_coreldraw_bridge_status
from services.production_export_service import (
    ALLOWED_DPIS,
    MAX_EXPORT_MEGAPIXELS,
    compute_pixel_dimensions,
    generate_production_export,
)

export_bp = Blueprint("export_bp", __name__)

EXPORTS_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "exports")


def _record_export_file(
    *,
    project_id: str,
    fmt: str,
    dl_name: str,
    out_bytes: bytes,
) -> None:
    if not project_id or not current_user.is_authenticated:
        return
    proj = db.session.get(SavedProject, project_id)
    if not proj:
        return
    is_admin = bool(getattr(current_user, "is_admin_user", False))
    user_cid = getattr(current_user, "company_id", None)
    if not is_admin and (not user_cid or proj.company_id != user_cid):
        return

    folder = os.path.join(EXPORTS_ROOT, f"company_{proj.company_id or 0}")
    os.makedirs(folder, exist_ok=True)
    safe_name = f"{int(time.time())}_{secure_filename(dl_name)}"
    fpath = os.path.join(folder, safe_name)
    with open(fpath, "wb") as f:
        f.write(out_bytes)

    latest_v = (
        DesignVersion.query.filter_by(project_id=proj.id)
        .order_by(DesignVersion.version_number.desc())
        .first()
    )
    is_verified_approved = bool(
        latest_v
        and latest_v.is_approved
        and proj.status in ("Approved", "Completed")
    )
    ef = ExportFile(
        project_id=proj.id,
        version_id=latest_v.id if latest_v else None,
        company_id=proj.company_id,
        file_format=fmt.upper()[:32],
        file_path=fpath,
        file_size=len(out_bytes),
        is_approved_release=is_verified_approved,
    )
    db.session.add(ef)
    db.session.commit()


@export_bp.route("/api/export/capabilities", methods=["GET"])
@login_required
def api_export_capabilities():
    bridge = get_coreldraw_bridge_status()
    return jsonify({
        "success": True,
        "allowed_dpis": list(ALLOWED_DPIS),
        "max_megapixels": MAX_EXPORT_MEGAPIXELS,
        "coreldraw_bridge": bridge,
        "formats": [
            {"id": "coreldraw_zip", "label": "CorelDRAW Production Package", "ext": ".ZIP"},
            {"id": "svg_editable", "label": "Editable Vector", "ext": ".SVG"},
            {"id": "svg_outlined", "label": "Outlined Curves Vector", "ext": ".SVG"},
            {"id": "pdf_print", "label": "Print Production PDF", "ext": ".PDF"},
            {"id": "png", "label": "Ultra HD Print Image", "ext": ".PNG"},
            {"id": "png_transparent", "label": "Ultra HD Transparent Image", "ext": ".PNG"},
            {"id": "jpg", "label": "High Quality Image", "ext": ".JPG"},
            {"id": "project_zip", "label": "Editable Project Archive", "ext": ".ZIP"},
        ],
    }), 200


@export_bp.route("/api/export/calculate", methods=["POST"])
@login_required
def api_export_calculate():
    data = request.get_json(silent=True) or {}
    calc = compute_pixel_dimensions(
        width_mm=float(data.get("width_mm") or 160.0),
        height_mm=float(data.get("height_mm") or 65.0),
        dpi=int(data.get("dpi") or 300),
        bleed_mm=float(data.get("bleed_mm") or 0.0),
    )
    return jsonify({"success": True, "calculation": calc}), 200


@export_bp.route("/api/export/production", methods=["POST"])
@login_required
def api_export_production():
    data = request.get_json(silent=True) or {}
    fmt = (data.get("format") or "png").strip().lower()
    stem = (data.get("filename") or data.get("project_title") or "GOMZI_Label").strip()
    project_id = (data.get("project_id") or "").strip()

    try:
        out_bytes, mime, dl_name, meta = generate_production_export(
            fmt=fmt,
            stem=stem,
            fabric_json=data.get("fabric_json") or {},
            image_data=data.get("image_data") or "",
            width_mm=float(data.get("width_mm") or 160.0),
            height_mm=float(data.get("height_mm") or 65.0),
            dpi=int(data.get("dpi") or 300),
            bleed_mm=float(data.get("bleed_mm") or 0.0),
            safe_margin_mm=float(data.get("safe_margin_mm") or 3.0),
        )
        if project_id:
            _record_export_file(project_id=project_id, fmt=fmt, dl_name=dl_name, out_bytes=out_bytes)

        resp = send_file(
            io.BytesIO(out_bytes),
            mimetype=mime,
            as_attachment=True,
            download_name=dl_name,
        )
        calc = meta.get("calc") or {}
        resp.headers["X-Export-DPI"] = str(calc.get("effective_dpi", data.get("dpi", 300)))
        resp.headers["X-Export-Pixels"] = f"{calc.get('total_width_px', 0)}x{calc.get('total_height_px', 0)}"
        return resp
    except ValueError as ve:
        return jsonify({"success": False, "error": str(ve)}), 400
    except Exception as exc:
        return jsonify({"success": False, "error": f"Production export failed: {exc}"}), 500
