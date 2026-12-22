"""
customer_routes.py — Customer Portal Pages & Tenant-Isolated APIs
"""

import json
import os
import uuid
from datetime import datetime
from functools import wraps

from flask import Blueprint, jsonify, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required

from database import db
from models import (
    ApprovalRequest,
    BrandKitProfile,
    Company,
    DesignVersion,
    ExportFile,
    ProjectMessage,
    SavedProject,
    TemplateItem,
    User,
    UserNotification,
)
from services.auth_security import record_audit_log

customer_bp = Blueprint("customer", __name__)


def customer_portal_required(fn):
    @wraps(fn)
    @login_required
    def wrapper(*args, **kwargs):
        if current_user.status != "active":
            if request.path.startswith("/api/") or request.is_json:
                return jsonify({"error": "Account is pending approval or inactive."}), 403
            return redirect(url_for("auth.pending_approval_page"))
        if current_user.role not in ("CUSTOMER", "SUPER_ADMIN", "ADMIN"):
            if request.path.startswith("/api/") or request.is_json:
                return jsonify({"error": "Customer portal access required."}), 403
            return redirect("/")
        return fn(*args, **kwargs)
    return wrapper


def _ensure_customer_company(user: User) -> int:
    if user.company_id:
        return user.company_id
    co = Company(
        name=user.company_name or f"{user.full_name or 'Customer'} Workspace",
        contact_person=user.full_name or "",
        email=user.email or "",
        phone=user.phone or "",
        status="active" if user.status == "active" else "pending_approval",
    )
    db.session.add(co)
    db.session.flush()
    user.company_id = co.id
    db.session.commit()
    return co.id


def _get_owned_project(proj_id: str):
    cid = _ensure_customer_company(current_user)
    proj = SavedProject.query.filter_by(id=proj_id).first()
    if not proj:
        return None, (jsonify({"error": "Project not found."}), 404)
    if proj.company_id != cid:
        return None, (jsonify({"error": "Forbidden: you do not have access to this project."}), 403)
    return proj, None


# ---------------------------------------------------------------------------
# Customer Portal Page Routes
# ---------------------------------------------------------------------------

@customer_bp.route("/customer/studio")
@customer_portal_required
def customer_corel_studio():
    """Render the shared CorelDRAW-style Design Studio in tenant-isolated Customer Mode."""
    _ensure_customer_company(current_user)
    proj_id = (request.args.get("project_id") or "").strip()
    return render_template(
        "index.html",
        workspace_mode="customer",
        initial_project_id=proj_id,
    )


@customer_bp.route("/customer/dashboard")
@customer_bp.route("/customer/home")
@customer_bp.route("/customer/<section>")
@customer_portal_required
def customer_portal(section="dashboard"):
    if request.path == "/customer/projects" or section == "projects":
        return redirect("/customer/designs", code=302)
    if request.path == "/customer/home" or section == "home":
        section = "dashboard"
    valid_sections = {
        "dashboard", "home", "create-design", "studio", "templates", "designs",
        "mockups", "brand-kit", "support", "approvals",
        "downloads", "settings",
    }
    view = section if section in valid_sections else "dashboard"
    cid = _ensure_customer_company(current_user)
    company = db.session.get(Company, cid)
    return render_template(
        "customer/portal.html",
        initial_view=view,
        user=current_user,
        company=company,
    )


# ---------------------------------------------------------------------------
# Customer Dashboard & Notifications
# ---------------------------------------------------------------------------

@customer_bp.route("/api/customer/dashboard", methods=["GET"])
@customer_portal_required
def api_customer_dashboard():
    cid = _ensure_customer_company(current_user)
    projects = (
        SavedProject.query.filter_by(company_id=cid)
        .filter(SavedProject.status != "Archived")
        .order_by(SavedProject.updated_at.desc())
        .all()
    )
    pending_approvals = ApprovalRequest.query.filter_by(company_id=cid, status="pending").count()
    completed_count = sum(1 for p in projects if p.status in ("Approved", "Completed"))
    active_count = sum(1 for p in projects if p.status in ("Draft", "In Design", "Pending Approval", "Revision Requested"))
    notifs = (
        UserNotification.query.filter_by(user_id=current_user.id)
        .order_by(UserNotification.created_at.desc())
        .limit(8)
        .all()
    )
    unread_msgs = ProjectMessage.query.filter_by(company_id=cid, is_read=False).filter(
        ProjectMessage.sender_user_id != current_user.id
    ).count()

    return jsonify({
        "metrics": {
            "active_projects": active_count,
            "total_designs": len(projects),
            "pending_approvals": pending_approvals,
            "completed_designs": completed_count,
            "unread_messages": unread_msgs,
        },
        "recent_projects": [p.to_dict(include_canvas=False) for p in projects[:6]],
        "notifications": [
            {
                "id": n.id,
                "title": n.title,
                "message": n.message,
                "type": n.notif_type,
                "is_read": n.is_read,
                "created_at": n.created_at.strftime("%Y-%m-%d %H:%M") if n.created_at else "",
            }
            for n in notifs
        ],
    }), 200


# ---------------------------------------------------------------------------
# Customer Projects & Design Versions (Tenant-Isolated)
# ---------------------------------------------------------------------------

@customer_bp.route("/api/customer/my-designs", methods=["GET"])
@customer_portal_required
def api_customer_my_designs():
    """Unified My Designs payload: tenant saved designs + published CDR library templates."""
    cid = _ensure_customer_company(current_user)
    projs = (
        SavedProject.query.filter_by(company_id=cid)
        .order_by(SavedProject.updated_at.desc())
        .all()
    )
    tpls = (
        TemplateItem.query.filter_by(is_active=True, publication_status="published")
        .order_by(TemplateItem.id.desc())
        .all()
    )
    saved_list = [p.to_dict(include_canvas=False) for p in projs]
    tpl_list = [t.to_dict(include_canvas=False) for t in tpls]
    non_archived = [p for p in saved_list if p.get("status") != "Archived"]
    counts = {
        "all": len(non_archived) + len(tpl_list),
        "saved": len(non_archived),
        "cdr_library": len(tpl_list),
        "ai_generated": sum(1 for p in non_archived if (p.get("source_type") or "") == "ai_generated"),
        "drafts": sum(1 for p in non_archived if p.get("status") in ("Draft", "In Design")),
        "approved": sum(1 for p in non_archived if p.get("status") in ("Approved", "Completed")),
        "archived": sum(1 for p in saved_list if p.get("status") == "Archived"),
    }
    return jsonify({"saved_designs": saved_list, "cdr_templates": tpl_list, "counts": counts}), 200


@customer_bp.route("/api/customer/projects", methods=["GET"])
@customer_portal_required
def api_customer_list_projects():
    cid = _ensure_customer_company(current_user)
    status_filter = (request.args.get("status") or "").strip()
    q = SavedProject.query.filter_by(company_id=cid)
    if status_filter:
        q = q.filter_by(status=status_filter)
    else:
        q = q.filter(SavedProject.status != "Archived")
    projects = q.order_by(SavedProject.updated_at.desc()).all()
    return jsonify({"projects": [p.to_dict(include_canvas=False) for p in projects]}), 200


@customer_bp.route("/api/customer/projects", methods=["POST"])
@customer_portal_required
def api_customer_create_project():
    cid = _ensure_customer_company(current_user)
    data = request.get_json(silent=True) or {}
    proj_id = (data.get("id") or f"proj_{uuid.uuid4().hex[:12]}").strip()
    title = (data.get("title") or "Untitled Packaging Design").strip()
    product = (data.get("product") or "Whey Protein").strip()
    packaging_type = (data.get("packaging_type") or "Protein Jar").strip()
    dimensions = (data.get("dimensions") or "45.2 × 14.2 cm").strip()
    category = (data.get("category") or product).strip()
    brand_name = (data.get("brand_name") or current_user.company_name or "My Brand").strip()
    container_color = (data.get("container_color") or "#18181b").strip()
    canvas_obj = data.get("canvas_json") or {}
    canvas_str = json.dumps(canvas_obj) if isinstance(canvas_obj, dict) else str(canvas_obj or "{}")
    thumbnail = data.get("thumbnail") or ""

    proj = SavedProject(
        id=proj_id,
        title=title,
        product=product,
        container=f"{packaging_type} · {dimensions}",
        brand_name=brand_name,
        container_color=container_color,
        canvas_json=canvas_str,
        thumbnail=thumbnail,
        company_id=cid,
        user_id=current_user.id,
        status="Draft",
        category=category,
        packaging_type=packaging_type,
        dimensions=dimensions,
        version_count=1,
    )
    db.session.add(proj)
    db.session.flush()

    v1 = DesignVersion(
        project_id=proj.id,
        version_number=1,
        created_by_user_id=current_user.id,
        canvas_json=canvas_str,
        thumbnail=thumbnail,
        notes="Initial version",
    )
    db.session.add(v1)
    db.session.commit()
    record_audit_log(current_user.id, "customer.project_create", "project", proj.id, title)
    return jsonify({"ok": True, "project": proj.to_dict(include_canvas=True)}), 201


@customer_bp.route("/api/customer/projects/<proj_id>", methods=["GET"])
@customer_portal_required
def api_customer_get_project(proj_id):
    proj, err = _get_owned_project(proj_id)
    if err:
        return err
    versions = (
        DesignVersion.query.filter_by(project_id=proj.id)
        .order_by(DesignVersion.version_number.desc())
        .all()
    )
    return jsonify({
        "project": proj.to_dict(include_canvas=True),
        "versions": [v.to_dict(include_canvas=False) for v in versions],
    }), 200


@customer_bp.route("/api/customer/projects/<proj_id>", methods=["PUT"])
@customer_portal_required
def api_customer_update_project(proj_id):
    proj, err = _get_owned_project(proj_id)
    if err:
        return err
    data = request.get_json(silent=True) or {}
    if "title" in data and data["title"]:
        proj.title = data["title"].strip()
    if "brand_name" in data:
        proj.brand_name = (data["brand_name"] or "").strip()
    if "container_color" in data:
        proj.container_color = (data["container_color"] or "#18181b").strip()
    if "packaging_type" in data:
        proj.packaging_type = (data["packaging_type"] or proj.packaging_type).strip()
    if "mockup_config" in data and isinstance(data["mockup_config"], dict):
        proj.mockup_config = json.dumps(data["mockup_config"])
    if "thumbnail" in data:
        proj.thumbnail = data["thumbnail"] or ""

    if "canvas_json" in data:
        from services.canonical_document import strip_temporary_overlays

        canvas_obj = data["canvas_json"]
        if isinstance(canvas_obj, str):
            try:
                canvas_obj = json.loads(canvas_obj)
            except Exception:
                canvas_obj = {}
        if isinstance(canvas_obj, dict):
            canvas_obj = strip_temporary_overlays(canvas_obj)
        canvas_str = json.dumps(canvas_obj) if isinstance(canvas_obj, dict) else str(canvas_obj or "{}")

        latest_v = (
            DesignVersion.query.filter_by(project_id=proj.id)
            .order_by(DesignVersion.version_number.desc())
            .first()
        )
        expected_version = data.get("expected_version")
        if expected_version is not None and latest_v is not None:
            try:
                if int(expected_version) != int(latest_v.version_number):
                    return jsonify({
                        "error": "Version conflict: a newer revision was saved elsewhere.",
                        "current_version": latest_v.version_number,
                    }), 409
            except (TypeError, ValueError):
                return jsonify({"error": "Invalid expected_version."}), 400

        proj.canvas_json = canvas_str
        # Preserve approved versions as immutable: create a new version if approved or requested
        if not latest_v or latest_v.is_immutable or latest_v.is_approved or data.get("create_version"):
            next_num = (latest_v.version_number + 1) if latest_v else 1
            proj.version_count = next_num
            if proj.status == "Approved":
                proj.status = "Draft"
            db.session.add(DesignVersion(
                project_id=proj.id,
                version_number=next_num,
                created_by_user_id=current_user.id,
                canvas_json=canvas_str,
                thumbnail=proj.thumbnail or "",
                notes=(data.get("version_notes") or f"Saved v{next_num}").strip(),
            ))
        else:
            latest_v.canvas_json = canvas_str
            latest_v.thumbnail = proj.thumbnail or latest_v.thumbnail

    proj.updated_at = datetime.utcnow()
    db.session.commit()
    return jsonify({"ok": True, "project": proj.to_dict(include_canvas=True)}), 200


@customer_bp.route("/api/customer/projects/<proj_id>/duplicate", methods=["POST"])
@customer_portal_required
def api_customer_duplicate_project(proj_id):
    proj, err = _get_owned_project(proj_id)
    if err:
        return err
    new_id = f"proj_{uuid.uuid4().hex[:12]}"
    copy_proj = SavedProject(
        id=new_id,
        title=f"{proj.title} (Copy)",
        product=proj.product,
        container=proj.container,
        brand_name=proj.brand_name,
        container_color=proj.container_color,
        canvas_json=proj.canvas_json,
        thumbnail=proj.thumbnail,
        company_id=proj.company_id,
        user_id=current_user.id,
        status="Draft",
        category=proj.category,
        packaging_type=proj.packaging_type,
        dimensions=proj.dimensions,
        version_count=1,
    )
    db.session.add(copy_proj)
    db.session.add(DesignVersion(
        project_id=new_id,
        version_number=1,
        created_by_user_id=current_user.id,
        canvas_json=proj.canvas_json,
        thumbnail=proj.thumbnail or "",
        notes=f"Duplicated from {proj.title}",
    ))
    db.session.commit()
    return jsonify({"ok": True, "project": copy_proj.to_dict(include_canvas=False)}), 201


@customer_bp.route("/api/customer/projects/<proj_id>/archive", methods=["POST"])
@customer_portal_required
def api_customer_archive_project(proj_id):
    proj, err = _get_owned_project(proj_id)
    if err:
        return err
    proj.status = "Archived"
    db.session.commit()
    return jsonify({"ok": True}), 200


# ---------------------------------------------------------------------------
# Customer Approvals & Revisions
# ---------------------------------------------------------------------------

@customer_bp.route("/api/customer/approvals", methods=["GET"])
@customer_portal_required
def api_customer_approvals():
    cid = _ensure_customer_company(current_user)
    rows = (
        ApprovalRequest.query.filter_by(company_id=cid)
        .order_by(ApprovalRequest.updated_at.desc())
        .all()
    )
    items = []
    for r in rows:
        proj = db.session.get(SavedProject, r.project_id)
        d = r.to_dict()
        d["project_title"] = proj.title if proj else r.project_id
        d["project_status"] = proj.status if proj else ""
        d["thumbnail"] = proj.thumbnail if proj else ""
        items.append(d)
    return jsonify({"approvals": items}), 200


@customer_bp.route("/api/customer/projects/<proj_id>/submit-review", methods=["POST"])
@customer_portal_required
def api_customer_submit_review(proj_id):
    proj, err = _get_owned_project(proj_id)
    if err:
        return err
    data = request.get_json(silent=True) or {}
    comments = (data.get("comments") or "Submitted for designer review").strip()
    latest_v = (
        DesignVersion.query.filter_by(project_id=proj.id)
        .order_by(DesignVersion.version_number.desc())
        .first()
    )
    req_row = ApprovalRequest(
        project_id=proj.id,
        version_id=latest_v.id if latest_v else None,
        company_id=proj.company_id,
        requested_by_user_id=current_user.id,
        status="pending",
        comments=comments,
    )
    proj.status = "Pending Approval"
    db.session.add(req_row)
    db.session.commit()
    record_audit_log(current_user.id, "customer.submit_review", "project", proj.id, comments)
    return jsonify({"ok": True, "approval": req_row.to_dict()}), 201


@customer_bp.route("/api/customer/projects/<proj_id>/approve", methods=["POST"])
@customer_portal_required
def api_customer_approve_design(proj_id):
    proj, err = _get_owned_project(proj_id)
    if err:
        return err
    data = request.get_json(silent=True) or {}
    comments = (data.get("comments") or "Approved by customer").strip()
    latest_v = (
        DesignVersion.query.filter_by(project_id=proj.id)
        .order_by(DesignVersion.version_number.desc())
        .first()
    )
    req_version_id = data.get("version_id")
    req_version_num = data.get("version_number")
    if req_version_id is not None and latest_v and int(req_version_id) != int(latest_v.id):
        return jsonify({
            "error": "Approval version mismatch: artwork changed since review.",
            "latest_version_id": latest_v.id,
        }), 409
    if req_version_num is not None and latest_v and int(req_version_num) != int(latest_v.version_number):
        return jsonify({
            "error": "Approval version mismatch: artwork changed since review.",
            "latest_version_number": latest_v.version_number,
        }), 409
    if latest_v:
        latest_v.is_approved = True
        latest_v.is_immutable = True

    ApprovalRequest.query.filter_by(project_id=proj.id, status="pending").update({
        "status": "approved",
        "reviewed_by_user_id": current_user.id,
        "comments": comments,
    })
    proj.status = "Approved"
    db.session.commit()
    record_audit_log(current_user.id, "customer.approve_design", "project", proj.id, comments)
    return jsonify({"ok": True, "status": "Approved"}), 200


@customer_bp.route("/api/customer/projects/<proj_id>/request-revision", methods=["POST"])
@customer_portal_required
def api_customer_request_revision(proj_id):
    proj, err = _get_owned_project(proj_id)
    if err:
        return err
    data = request.get_json(silent=True) or {}
    comments = (data.get("comments") or "").strip()
    if not comments:
        return jsonify({"error": "Please provide revision instructions."}), 400

    latest_v = (
        DesignVersion.query.filter_by(project_id=proj.id)
        .order_by(DesignVersion.version_number.desc())
        .first()
    )
    req_row = ApprovalRequest(
        project_id=proj.id,
        version_id=latest_v.id if latest_v else None,
        company_id=proj.company_id,
        requested_by_user_id=current_user.id,
        status="revision_requested",
        comments=comments,
    )
    proj.status = "Revision Requested"
    db.session.add(req_row)
    db.session.commit()
    return jsonify({"ok": True, "approval": req_row.to_dict()}), 201


# ---------------------------------------------------------------------------
# Templates (Read + Clone into Private Project)
# ---------------------------------------------------------------------------

@customer_bp.route("/api/customer/templates", methods=["GET"])
@customer_portal_required
def api_customer_templates():
    search = (request.args.get("q") or "").strip().lower()
    category = (request.args.get("category") or "").strip()
    pkg = (request.args.get("packaging_type") or "").strip()
    cap = (request.args.get("capacity") or "").strip()
    style = (request.args.get("style") or "").strip()
    q = TemplateItem.query.filter_by(is_active=True, publication_status="published")
    if category:
        q = q.filter_by(category=category)
    if pkg:
        q = q.filter_by(packaging_type=pkg)
    if cap:
        q = q.filter_by(capacity=cap)
    if style:
        q = q.filter_by(style=style)
    items = q.order_by(TemplateItem.id.desc()).all()
    if search:
        items = [t for t in items if search in (t.title or "").lower() or search in (t.category or "").lower()]
    return jsonify({"templates": [t.to_dict(include_canvas=False) for t in items]}), 200


@customer_bp.route("/api/customer/templates/<int:tpl_id>/use", methods=["POST"])
@customer_portal_required
def api_customer_use_template(tpl_id):
    tpl = db.session.get(TemplateItem, tpl_id)
    if not tpl or not tpl.is_active or tpl.publication_status != "published":
        return jsonify({"error": "Template not found."}), 404
    cid = _ensure_customer_company(current_user)
    new_id = f"proj_{uuid.uuid4().hex[:12]}"
    thumb_val = f"/api/templates/assets/{tpl.id}/preview" if tpl.preview_path else (tpl.thumbnail or "")
    import json as _json
    try:
        cloned_cj = _json.loads(tpl.canvas_json) if tpl.canvas_json else {}
    except Exception:
        cloned_cj = {}
    if isinstance(cloned_cj, dict):
        cloned_cj["sourceTemplateId"] = tpl.id
        cloned_cj["sourceHash"] = tpl.file_hash or ""
        cloned_cj["editabilityStatus"] = tpl.editability_status or ""
        if tpl.width_mm:
            cloned_cj.setdefault("physicalWidthMm", float(tpl.width_mm))
        if tpl.height_mm:
            cloned_cj.setdefault("physicalHeightMm", float(tpl.height_mm))
    cloned_cj_str = _json.dumps(cloned_cj)

    proj = SavedProject(
        id=new_id,
        title=f"{tpl.title}",
        product=tpl.category,
        container=f"{tpl.packaging_type} · {tpl.dimensions}",
        brand_name=current_user.company_name or "My Brand",
        container_color=tpl.color_tag or "#18181b",
        canvas_json=cloned_cj_str,
        thumbnail=thumb_val,
        company_id=cid,
        user_id=current_user.id,
        status="Draft",
        category=tpl.category,
        packaging_type=tpl.packaging_type,
        dimensions=tpl.dimensions,
        version_count=1,
    )
    db.session.add(proj)
    db.session.add(DesignVersion(
        project_id=new_id,
        version_number=1,
        created_by_user_id=current_user.id,
        canvas_json=cloned_cj_str,
        thumbnail=thumb_val,
        notes=f"Created from template: {tpl.title}",
    ))
    db.session.commit()
    return jsonify({"ok": True, "project": proj.to_dict(include_canvas=True)}), 201


# ---------------------------------------------------------------------------
# Private Customer Brand Kit
# ---------------------------------------------------------------------------

@customer_bp.route("/api/customer/brand-kit", methods=["GET", "POST"])
@customer_portal_required
def api_customer_brand_kit():
    cid = _ensure_customer_company(current_user)
    kit = BrandKitProfile.query.filter_by(company_id=cid).first()
    if request.method == "GET":
        if not kit:
            kit = BrandKitProfile(
                company_id=cid,
                name=current_user.company_name or "My Brand",
                primary_color="#9BC028",
                secondary_color="#202820",
                font_family="Inter",
                logo_url="",
            )
            db.session.add(kit)
            db.session.commit()
        return jsonify({"brand_kit": kit.to_dict()}), 200

    data = request.get_json(silent=True) or {}
    if not kit:
        kit = BrandKitProfile(company_id=cid)
        db.session.add(kit)
    kit.name = (data.get("name") or kit.name or current_user.company_name or "My Brand").strip()
    kit.primary_color = (data.get("primary_color") or kit.primary_color or "#9BC028").strip()
    kit.secondary_color = (data.get("secondary_color") or kit.secondary_color or "#202820").strip()
    kit.font_family = (data.get("font_family") or kit.font_family or "Inter").strip()
    if "logo_url" in data:
        kit.logo_url = (data.get("logo_url") or "").strip()
    if "alt_logo_url" in data:
        kit.alt_logo_url = (data.get("alt_logo_url") or "").strip()
    if "manufacturer_details" in data:
        kit.manufacturer_details = (data.get("manufacturer_details") or "").strip()
    if "contact_details" in data:
        kit.contact_details = (data.get("contact_details") or "").strip()
    if "guidelines" in data:
        kit.guidelines = (data.get("guidelines") or "").strip()
    db.session.commit()
    return jsonify({"ok": True, "brand_kit": kit.to_dict()}), 200


# ---------------------------------------------------------------------------
# Designer Support Messages (Tenant-Isolated)
# ---------------------------------------------------------------------------

@customer_bp.route("/api/customer/messages", methods=["GET", "POST"])
@customer_portal_required
def api_customer_messages():
    cid = _ensure_customer_company(current_user)
    if request.method == "GET":
        proj_id = (request.args.get("project_id") or "").strip()
        q = ProjectMessage.query.filter_by(company_id=cid)
        if proj_id:
            q = q.filter_by(project_id=proj_id)
        msgs = q.order_by(ProjectMessage.created_at.asc()).all()
        # Mark incoming messages as read
        ProjectMessage.query.filter_by(company_id=cid, is_read=False).filter(
            ProjectMessage.sender_user_id != current_user.id
        ).update({"is_read": True})
        db.session.commit()
        out = []
        for m in msgs:
            sender = db.session.get(User, m.sender_user_id) if m.sender_user_id else None
            d = m.to_dict()
            d["sender_name"] = sender.full_name if sender else "Designer"
            d["sender_role"] = sender.role if sender else "DESIGNER"
            out.append(d)
        return jsonify({"messages": out}), 200

    data = request.get_json(silent=True) or {}
    proj_id = (data.get("project_id") or "").strip()
    text = (data.get("message") or "").strip()
    if not proj_id or not text:
        return jsonify({"error": "Project and message text are required."}), 400
    proj, err = _get_owned_project(proj_id)
    if err:
        return err

    msg = ProjectMessage(
        project_id=proj.id,
        company_id=cid,
        sender_user_id=current_user.id,
        message=text,
        attachment_url=(data.get("attachment_url") or "").strip(),
    )
    db.session.add(msg)
    db.session.commit()
    return jsonify({"ok": True, "message": msg.to_dict()}), 201


# ---------------------------------------------------------------------------
# Customer Downloads (Authorized & Tenant-Isolated)
# ---------------------------------------------------------------------------

@customer_bp.route("/api/customer/downloads", methods=["GET"])
@customer_portal_required
def api_customer_downloads():
    cid = _ensure_customer_company(current_user)
    files = ExportFile.query.filter_by(company_id=cid).order_by(ExportFile.created_at.desc()).all()
    out = []
    for f in files:
        proj = db.session.get(SavedProject, f.project_id)
        d = f.to_dict()
        d["project_title"] = proj.title if proj else f.project_id
        d["project_status"] = proj.status if proj else ""
        out.append(d)
    return jsonify({"files": out}), 200


@customer_bp.route("/api/customer/downloads/record", methods=["POST"])
@customer_portal_required
def api_customer_record_download():
    data = request.get_json(silent=True) or {}
    proj_id = (data.get("project_id") or "").strip()
    proj, err = _get_owned_project(proj_id)
    if err:
        return err
    fmt = (data.get("file_format") or "PNG").strip().upper()
    file_path = (data.get("file_path") or "").strip()
    file_size = int(data.get("file_size") or 0)
    latest_v = (
        DesignVersion.query.filter_by(project_id=proj.id)
        .order_by(DesignVersion.version_number.desc())
        .first()
    )
    req_version_id = data.get("version_id")
    is_verified_approved = bool(
        latest_v
        and latest_v.is_approved
        and proj.status in ("Approved", "Completed")
        and (req_version_id is None or int(req_version_id) == int(latest_v.id))
    )
    ef = ExportFile(
        project_id=proj.id,
        version_id=latest_v.id if latest_v else None,
        company_id=proj.company_id,
        file_format=fmt,
        file_path=file_path,
        file_size=file_size,
        is_approved_release=is_verified_approved,
    )
    db.session.add(ef)
    db.session.commit()
    return jsonify({"ok": True, "file": ef.to_dict()}), 201


@customer_bp.route("/api/customer/downloads/<int:file_id>/file", methods=["GET"])
@customer_portal_required
def api_customer_serve_download(file_id):
    cid = _ensure_customer_company(current_user)
    ef = db.session.get(ExportFile, file_id)
    if not ef:
        return jsonify({"error": "File not found."}), 404
    if ef.company_id != cid:
        return jsonify({"error": "Forbidden: unauthorized download."}), 403
    if not ef.file_path or not os.path.exists(ef.file_path):
        return jsonify({"error": "Exported file is not present on disk."}), 404
    return send_file(ef.file_path, as_attachment=True)
