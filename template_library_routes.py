"""
template_library_routes.py — Admin & Customer Template Library + Bulk Import APIs
"""

import os
from flask import Blueprint, current_app, jsonify, make_response, request, send_file
from flask_login import current_user, login_required

from auth_routes import roles_required
from database import db
from models import TemplateImportItem, TemplateImportJob, TemplateItem
from services.auth_security import record_audit_log
from services.template_import_service import (
    ALLOWED_TEMPLATE_EXTS,
    _run_import_job_worker,
    get_available_converters,
    stage_uploaded_files_for_job,
    _executor,
)

template_bp = Blueprint("templates_lib", __name__)


@template_bp.route("/api/admin/templates", methods=["GET"])
@roles_required("SUPER_ADMIN", "ADMIN", "DESIGNER")
def api_admin_list_templates():
    search = (request.args.get("q") or "").strip().lower()
    category = (request.args.get("category") or "").strip()
    pkg = (request.args.get("packaging_type") or "").strip()
    pub = (request.args.get("publication_status") or "").strip()
    editability = (request.args.get("editability_status") or "").strip()
    sort = (request.args.get("sort") or "newest").strip()

    q = TemplateItem.query
    if category:
        q = q.filter_by(category=category)
    if pkg:
        q = q.filter_by(packaging_type=pkg)
    if pub:
        q = q.filter_by(publication_status=pub)
    if editability:
        q = q.filter_by(editability_status=editability)

    if sort == "oldest":
        q = q.order_by(TemplateItem.id.asc())
    elif sort == "alpha":
        q = q.order_by(TemplateItem.title.asc())
    else:
        q = q.order_by(TemplateItem.id.desc())

    items = q.all()
    if search:
        items = [
            t for t in items
            if search in (t.title or "").lower()
            or search in (t.category or "").lower()
            or search in (t.original_filename or "").lower()
        ]

    all_rows = TemplateItem.query.all()
    counts = {
        "total": len(all_rows),
        "published": sum(1 for t in all_rows if t.publication_status == "published" and t.is_active),
        "draft": sum(1 for t in all_rows if t.publication_status == "draft"),
        "processing": sum(1 for t in all_rows if t.conversion_status == "processing"),
        "needs_review": sum(1 for t in all_rows if t.conversion_status == "needs_review"),
    }

    return jsonify({
        "templates": [t.to_dict(include_canvas=False) for t in items],
        "counts": counts,
        "converters": get_available_converters(),
    }), 200


@template_bp.route("/api/admin/templates/bulk-import", methods=["POST"])
@roles_required("SUPER_ADMIN", "ADMIN", "DESIGNER")
def api_admin_bulk_import():
    files = request.files.getlist("files") or request.files.getlist("file")
    if not files:
        return jsonify({"error": "No template files uploaded."}), 400

    entries = []
    for f in files:
        if not f or not f.filename:
            continue
        entries.append((f.filename, f.read()))

    if not entries:
        return jsonify({"error": "No valid template files found."}), 400

    job = stage_uploaded_files_for_job(current_app._get_current_object(), entries, current_user.id)
    record_audit_log(current_user.id, "admin.template_bulk_import", "import_job", job.id, f"Files={job.total_files}")
    return jsonify({"ok": True, "job": job.to_dict()}), 202


@template_bp.route("/api/admin/templates/import-folder", methods=["POST"])
@roles_required("SUPER_ADMIN", "ADMIN")
def api_admin_import_folder():
    data = request.get_json(silent=True) or {}
    folder = (data.get("folder_path") or "").strip()
    if not folder or not os.path.isdir(folder):
        return jsonify({"error": "Valid server-side folder_path is required."}), 400

    entries = []
    for root, _, filenames in os.walk(folder):
        for fn in filenames:
            ext = os.path.splitext(fn)[1].lower()
            if ext in ALLOWED_TEMPLATE_EXTS:
                fpath = os.path.join(root, fn)
                with open(fpath, "rb") as fp:
                    entries.append((fn, fp.read()))

    if not entries:
        return jsonify({"error": "No supported CDR/SVG/PDF/Image files found in that folder."}), 400

    job = stage_uploaded_files_for_job(current_app._get_current_object(), entries, current_user.id)
    record_audit_log(current_user.id, "admin.template_folder_import", "import_job", job.id, f"Files={job.total_files}")
    return jsonify({"ok": True, "job": job.to_dict()}), 202


@template_bp.route("/api/admin/templates/import-jobs/<job_id>", methods=["GET"])
@roles_required("SUPER_ADMIN", "ADMIN", "DESIGNER")
def api_admin_import_job_status(job_id):
    job = db.session.get(TemplateImportJob, job_id)
    if not job:
        return jsonify({"error": "Import job not found."}), 404
    items = TemplateImportItem.query.filter_by(job_id=job_id).order_by(TemplateImportItem.id.asc()).all()
    return jsonify({
        "job": job.to_dict(),
        "items": [i.to_dict() for i in items],
    }), 200


@template_bp.route("/api/admin/templates/import-jobs/<job_id>/cancel", methods=["POST"])
@roles_required("SUPER_ADMIN", "ADMIN")
def api_admin_cancel_import_job(job_id):
    job = db.session.get(TemplateImportJob, job_id)
    if not job:
        return jsonify({"error": "Import job not found."}), 404
    job.cancelled = True
    job.status = "cancelled"
    db.session.commit()
    return jsonify({"ok": True, "job": job.to_dict()}), 200


@template_bp.route("/api/admin/templates/import-jobs/<job_id>/retry-failed", methods=["POST"])
@roles_required("SUPER_ADMIN", "ADMIN")
def api_admin_retry_import_job(job_id):
    job = db.session.get(TemplateImportJob, job_id)
    if not job:
        return jsonify({"error": "Import job not found."}), 404
    TemplateImportItem.query.filter_by(job_id=job_id, status="failed").update({"status": "queued", "stage": "queued", "error_message": ""})
    job.cancelled = False
    job.status = "queued"
    job.failed_count = 0
    db.session.commit()
    _executor.submit(_run_import_job_worker, current_app._get_current_object(), job_id)
    return jsonify({"ok": True, "job": job.to_dict()}), 200


@template_bp.route("/api/admin/templates/<int:tpl_id>", methods=["PUT", "DELETE"])
@roles_required("SUPER_ADMIN", "ADMIN", "DESIGNER")
def api_admin_template_detail(tpl_id):
    tpl = db.session.get(TemplateItem, tpl_id)
    if not tpl:
        return jsonify({"error": "Template not found."}), 404

    if request.method == "DELETE":
        tpl.publication_status = "archived"
        tpl.is_active = False
        db.session.commit()
        return jsonify({"ok": True, "archived": True}), 200

    data = request.get_json(silent=True) or {}
    for field in ("title", "category", "packaging_type", "capacity", "flavour", "style", "publication_status"):
        if field in data and data[field] is not None:
            setattr(tpl, field, str(data[field]).strip())
    if "publication_status" in data:
        tpl.is_active = (tpl.publication_status == "published")
    db.session.commit()
    return jsonify({"ok": True, "template": tpl.to_dict()}), 200


@template_bp.route("/api/admin/templates/<int:tpl_id>/publish", methods=["POST"])
@roles_required("SUPER_ADMIN", "ADMIN")
def api_admin_publish_template(tpl_id):
    tpl = db.session.get(TemplateItem, tpl_id)
    if not tpl:
        return jsonify({"error": "Template not found."}), 404
    tpl.publication_status = "published"
    tpl.is_active = True
    db.session.commit()
    return jsonify({"ok": True, "template": tpl.to_dict()}), 200


@template_bp.route("/api/admin/templates/<int:tpl_id>/unpublish", methods=["POST"])
@roles_required("SUPER_ADMIN", "ADMIN")
def api_admin_unpublish_template(tpl_id):
    tpl = db.session.get(TemplateItem, tpl_id)
    if not tpl:
        return jsonify({"error": "Template not found."}), 404
    tpl.publication_status = "draft"
    tpl.is_active = False
    db.session.commit()
    return jsonify({"ok": True, "template": tpl.to_dict()}), 200


@template_bp.route("/api/admin/templates/<int:tpl_id>/download/<kind>", methods=["GET"])
@roles_required("SUPER_ADMIN", "ADMIN", "DESIGNER")
def api_admin_download_template_asset(tpl_id, kind):
    tpl = db.session.get(TemplateItem, tpl_id)
    if not tpl:
        return jsonify({"error": "Template not found."}), 404
    path_map = {
        "original": tpl.original_path,
        "svg": tpl.svg_path,
        "pdf": tpl.pdf_path,
        "preview": tpl.preview_path,
    }
    fpath = path_map.get(kind)
    if not fpath or not os.path.exists(fpath):
        return jsonify({"error": f"Asset '{kind}' not available for this template."}), 404
    return send_file(fpath, as_attachment=True)


@template_bp.route("/api/templates/assets/<int:tpl_id>/<kind>", methods=["GET"])
@login_required
def api_shared_template_asset(tpl_id, kind):
    """Authenticated asset serving for thumbnails, previews, and studio-optimized SVGs."""
    tpl = db.session.get(TemplateItem, tpl_id)
    if not tpl:
        return jsonify({"error": "Template not found."}), 404
    if current_user.role == "CUSTOMER" and (tpl.publication_status != "published" or not tpl.is_active):
        return jsonify({"error": "Forbidden"}), 403
    studio_svg = None
    if tpl.svg_path:
        cand_studio = os.path.join(os.path.dirname(tpl.svg_path), "artwork_studio.svg")
        if os.path.exists(cand_studio):
            studio_svg = cand_studio
    path_map = {
        "thumbnail": tpl.thumbnail_path or tpl.preview_path,
        "preview": tpl.preview_path or tpl.thumbnail_path,
        "svg": studio_svg or tpl.svg_path,
    }
    fpath = path_map.get(kind)
    if not fpath or not os.path.exists(fpath):
        # Fallback to inline data-URL thumbnail stored on TemplateItem (e.g. seeded templates 1..11)
        if kind in ("thumbnail", "preview"):
            if getattr(tpl, "thumbnail", None):
                raw_thumb = str(tpl.thumbnail).strip()
                if raw_thumb.startswith("data:image/") and ";base64," in raw_thumb:
                    import base64 as _b64
                    import io as _io
                    header, b64_data = raw_thumb.split(";base64,", 1)
                    mime = header.split(":", 1)[1] or "image/png"
                    resp = make_response(send_file(_io.BytesIO(_b64.b64decode(b64_data)), mimetype=mime))
                    resp.headers["Cache-Control"] = "private, max-age=86400"
                    return resp
            # Seeded text-only template fallback SVG card (prevents 404 broken image icons)
            import html as _html
            import io as _io
            bg = _html.escape((getattr(tpl, "color_tag", None) or "#18181B").strip())
            title_txt = _html.escape((getattr(tpl, "title", None) or "Packaging Template")[:34])
            sub_txt = _html.escape(f"{getattr(tpl, 'packaging_type', 'Jar')} · {getattr(tpl, 'dimensions', 'Standard')}")
            svg_bytes = (
                f'<svg xmlns="http://www.w3.org/2000/svg" width="600" height="240" viewBox="0 0 600 240">'
                f'<rect width="600" height="240" rx="16" fill="{bg}"/>'
                f'<rect x="14" y="14" width="572" height="212" rx="12" fill="none" stroke="#DDEBC0" stroke-width="2" opacity="0.65"/>'
                f'<text x="300" y="108" text-anchor="middle" fill="#FAFBF7" font-family="Arial,sans-serif" font-size="24" font-weight="700">{title_txt}</text>'
                f'<text x="300" y="142" text-anchor="middle" fill="#DDEBC0" font-family="Arial,sans-serif" font-size="14">{sub_txt}</text>'
                f'</svg>'
            ).encode("utf-8")
            resp = make_response(send_file(_io.BytesIO(svg_bytes), mimetype="image/svg+xml"))
            resp.headers["Cache-Control"] = "private, max-age=3600"
            return resp
        return jsonify({"error": "Asset not found."}), 404

    if kind == "svg" and request.args.get("raw") != "1":
        try:
            from services.hybrid_vector_asset_service import externalize_svg_raster_assets
            ext_res = externalize_svg_raster_assets(fpath, tpl.id)
            if ext_res.get("ok") and ext_res.get("studio_svg_path") and os.path.exists(ext_res["studio_svg_path"]):
                fpath = ext_res["studio_svg_path"]
        except Exception:
            pass

    resp = make_response(send_file(fpath))
    resp.headers["Cache-Control"] = "private, max-age=86400"
    return resp


@template_bp.route("/api/templates/assets/<int:tpl_id>/raster/<filename>", methods=["GET"])
@login_required
def api_shared_template_raster_pyramid(tpl_id, filename):
    """Serve externalized multi-resolution raster assets (`thumb`, `base`, `hd`, `orig`) for hybrid SVGs."""
    tpl = db.session.get(TemplateItem, tpl_id)
    if not tpl:
        return jsonify({"error": "Template not found."}), 404
    if current_user.role == "CUSTOMER" and (tpl.publication_status != "published" or not tpl.is_active):
        return jsonify({"error": "Forbidden"}), 403
    from services.hybrid_vector_asset_service import resolve_raster_pyramid_file

    level = request.args.get("level", "base")
    fpath = resolve_raster_pyramid_file(tpl.svg_path, filename, level=level)
    if not fpath or not os.path.exists(fpath):
        return jsonify({"error": "Raster asset not found."}), 404
    resp = make_response(send_file(fpath))
    resp.headers["Cache-Control"] = "private, max-age=604800"
    return resp


@template_bp.route("/api/admin/templates/sync-master", methods=["POST"])
@roles_required("SUPER_ADMIN", "ADMIN")
def api_admin_sync_master_folder():
    from services.template_import_service import CDR_FOLDER_ROOT, MASTER_TEMPLATES_ROOT
    os.makedirs(CDR_FOLDER_ROOT, exist_ok=True)
    os.makedirs(MASTER_TEMPLATES_ROOT, exist_ok=True)
    entries = []
    for folder_root in (CDR_FOLDER_ROOT, MASTER_TEMPLATES_ROOT):
        for root, _, filenames in os.walk(folder_root):
            for fn in filenames:
                if os.path.splitext(fn)[1].lower() in ALLOWED_TEMPLATE_EXTS:
                    with open(os.path.join(root, fn), "rb") as fp:
                        entries.append((fn, fp.read()))
    if not entries:
        return jsonify({"ok": True, "message": "cdr/ folder is empty. Place .cdr files inside cdr/ and click Sync again.", "job": None}), 200
    job = stage_uploaded_files_for_job(current_app._get_current_object(), entries, current_user.id)
    record_audit_log(current_user.id, "admin.template_sync_master", "import_job", job.id, f"Files={job.total_files}")
    return jsonify({"ok": True, "job": job.to_dict()}), 202
