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
    """Authenticated asset serving for thumbnails, previews, and SVGs."""
    tpl = db.session.get(TemplateItem, tpl_id)
    if not tpl:
        return jsonify({"error": "Template not found."}), 404
    if current_user.role == "CUSTOMER" and (tpl.publication_status != "published" or not tpl.is_active):
        return jsonify({"error": "Forbidden"}), 403
    path_map = {
        "thumbnail": tpl.thumbnail_path or tpl.preview_path,
        "preview": tpl.preview_path or tpl.thumbnail_path,
        "svg": tpl.svg_path,
    }
    fpath = path_map.get(kind)
    if not fpath or not os.path.exists(fpath):
        return jsonify({"error": "Asset not found."}), 404
    resp = make_response(send_file(fpath))
    resp.headers["Cache-Control"] = "private, max-age=86400"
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
