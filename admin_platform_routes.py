"""
admin_platform_routes.py — Multi-Tenant Admin Workspace APIs
=============================================================
Provides real database-driven endpoints for Admin Overview, Customers,
Projects, Team & Roles, Approvals, Messages, and Reports.
"""

import uuid
from datetime import datetime

from flask import Blueprint, jsonify, request
from flask_login import current_user

from auth_routes import roles_required
from database import db
from models import (
    ApiUsageLog,
    ApprovalRequest,
    BrandKitProfile,
    Company,
    DesignVersion,
    JobHistory,
    ProjectMessage,
    Role,
    SavedProject,
    User,
    UserNotification,
    UserRole,
)
from services.auth_security import hash_password, record_audit_log
from services.email_service import send_account_approval_email

admin_platform_bp = Blueprint("admin_platform", __name__)


@admin_platform_bp.route("/api/admin/overview", methods=["GET"])
@roles_required("SUPER_ADMIN", "ADMIN", "DESIGNER")
def api_admin_overview():
    total_customers = Company.query.filter_by(is_internal=False).count()
    all_projects = SavedProject.query.order_by(SavedProject.updated_at.desc()).all()
    active_projects = sum(1 for p in all_projects if p.status in ("Draft", "In Design", "Pending Approval", "Revision Requested"))
    pending_approvals = ApprovalRequest.query.filter_by(status="pending").count()
    completed_designs = sum(1 for p in all_projects if p.status in ("Approved", "Completed"))
    ai_generations = JobHistory.query.count() + ApiUsageLog.query.count()
    api_logs = ApiUsageLog.query.all()
    monthly_cost = round(sum(float(l.estimated_usd or 0.0) for l in api_logs), 4)

    status_dist = {}
    for p in all_projects:
        st = p.status or "Draft"
        status_dist[st] = status_dist.get(st, 0) + 1

    recent_customers = Company.query.filter_by(is_internal=False).order_by(Company.created_at.desc()).limit(6).all()

    return jsonify({
        "metrics": {
            "total_customers": total_customers,
            "active_projects": active_projects,
            "pending_approvals": pending_approvals,
            "completed_designs": completed_designs,
            "ai_generations": ai_generations,
            "api_calls": len(api_logs),
            "monthly_api_cost": monthly_cost,
        },
        "status_distribution": status_dist,
        "recent_projects": [p.to_dict(include_canvas=False) for p in all_projects[:8]],
        "recent_customers": [c.to_dict() for c in recent_customers],
    }), 200


@admin_platform_bp.route("/api/admin/customers", methods=["GET", "POST"])
@roles_required("SUPER_ADMIN", "ADMIN")
def api_admin_customers():
    if request.method == "GET":
        search = (request.args.get("q") or "").strip().lower()
        status = (request.args.get("status") or "").strip()
        q = Company.query.filter_by(is_internal=False)
        if status:
            q = q.filter_by(status=status)
        companies = q.order_by(Company.created_at.desc()).all()
        out = []
        for c in companies:
            if search and search not in (c.name or "").lower() and search not in (c.email or "").lower() and search not in (c.contact_person or "").lower():
                continue
            d = c.to_dict()
            d["project_count"] = SavedProject.query.filter_by(company_id=c.id).count()
            designer = db.session.get(User, c.assigned_designer_id) if c.assigned_designer_id else None
            d["assigned_designer_name"] = designer.full_name if designer else ""
            users = User.query.filter_by(company_id=c.id).all()
            d["users"] = [u.to_dict() for u in users]
            out.append(d)
        return jsonify({"customers": out}), 200

    data = request.get_json(silent=True) or {}
    name = (data.get("company_name") or data.get("name") or "").strip()
    contact_person = (data.get("contact_person") or "").strip()
    email = (data.get("email") or "").strip().lower()
    phone = (data.get("phone") or "").strip()
    address = (data.get("address") or "").strip()
    password = data.get("password") or "TempPass123!"

    if not name or not email:
        return jsonify({"error": "Company name and email are required."}), 400
    if User.query.filter_by(email=email).first():
        return jsonify({"error": "A user with this email already exists."}), 409

    co = Company(
        name=name,
        contact_person=contact_person,
        email=email,
        phone=phone,
        address=address,
        status="active",
    )
    db.session.add(co)
    db.session.flush()

    user = User(
        email=email,
        full_name=contact_person or name,
        company_name=name,
        company_id=co.id,
        phone=phone,
        password_hash=hash_password(password),
        role="CUSTOMER",
        status="active",
        email_verified=True,
    )
    db.session.add(user)
    db.session.flush()
    cust_role = Role.query.filter_by(name="CUSTOMER").first()
    if cust_role and not UserRole.query.filter_by(user_id=user.id, role_id=cust_role.id).first():
        db.session.add(UserRole(user_id=user.id, role_id=cust_role.id))
    db.session.commit()
    record_audit_log(current_user.id, "admin.customer_create", "company", str(co.id), name)
    return jsonify({"ok": True, "customer": co.to_dict(), "user": user.to_dict()}), 201


@admin_platform_bp.route("/api/admin/customers/<int:company_id>", methods=["GET"])
@roles_required("SUPER_ADMIN", "ADMIN", "DESIGNER")
def api_admin_customer_detail(company_id):
    co = db.session.get(Company, company_id)
    if not co:
        return jsonify({"error": "Customer company not found."}), 404
    projects = SavedProject.query.filter_by(company_id=co.id).order_by(SavedProject.updated_at.desc()).all()
    brand_kit = BrandKitProfile.query.filter_by(company_id=co.id).first()
    users = User.query.filter_by(company_id=co.id).all()
    messages = ProjectMessage.query.filter_by(company_id=co.id).order_by(ProjectMessage.created_at.desc()).limit(20).all()
    return jsonify({
        "customer": co.to_dict(),
        "users": [u.to_dict() for u in users],
        "projects": [p.to_dict(include_canvas=False) for p in projects],
        "brand_kit": brand_kit.to_dict() if brand_kit else None,
        "messages": [m.to_dict() for m in messages],
    }), 200


@admin_platform_bp.route("/api/admin/customers/<int:company_id>/status", methods=["POST"])
@roles_required("SUPER_ADMIN", "ADMIN")
def api_admin_customer_status(company_id):
    co = db.session.get(Company, company_id)
    if not co:
        return jsonify({"error": "Customer not found."}), 404
    data = request.get_json(silent=True) or {}
    new_status = (data.get("status") or "").strip()
    if new_status not in ("active", "pending_approval", "suspended", "rejected"):
        return jsonify({"error": "Invalid status."}), 400
    co.status = new_status
    users = User.query.filter_by(company_id=co.id, role="CUSTOMER").all()
    for u in users:
        u.status = new_status
        if new_status == "active" and u.email:
            send_account_approval_email(u.email, u.full_name)
    db.session.commit()
    return jsonify({"ok": True, "customer": co.to_dict()}), 200


@admin_platform_bp.route("/api/admin/customers/<int:company_id>/assign-designer", methods=["POST"])
@roles_required("SUPER_ADMIN", "ADMIN")
def api_admin_assign_designer_to_customer(company_id):
    co = db.session.get(Company, company_id)
    if not co:
        return jsonify({"error": "Customer not found."}), 404
    data = request.get_json(silent=True) or {}
    designer_id = data.get("designer_id")
    co.assigned_designer_id = int(designer_id) if designer_id else None
    db.session.commit()
    return jsonify({"ok": True, "customer": co.to_dict()}), 200


@admin_platform_bp.route("/api/admin/projects", methods=["GET", "POST"])
@roles_required("SUPER_ADMIN", "ADMIN", "DESIGNER")
def api_admin_projects():
    if request.method == "GET":
        q = SavedProject.query
        if current_user.role == "DESIGNER":
            q = q.filter(
                (SavedProject.assigned_designer_id == current_user.id)
                | (SavedProject.assigned_designer_id.is_(None))
            )
        status = (request.args.get("status") or "").strip()
        if status:
            q = q.filter_by(status=status)
        projects = q.order_by(SavedProject.updated_at.desc()).all()
        out = []
        for p in projects:
            d = p.to_dict(include_canvas=False)
            co = db.session.get(Company, p.company_id) if p.company_id else None
            des = db.session.get(User, p.assigned_designer_id) if p.assigned_designer_id else None
            d["company_name"] = co.name if co else (p.brand_name or "Internal")
            d["assigned_designer_name"] = des.full_name if des else ""
            out.append(d)
        return jsonify({"projects": out}), 200

    data = request.get_json(silent=True) or {}
    proj_id = f"proj_{uuid.uuid4().hex[:12]}"
    proj = SavedProject(
        id=proj_id,
        title=(data.get("title") or "New Packaging Project").strip(),
        product=(data.get("product") or "Whey Protein").strip(),
        packaging_type=(data.get("packaging_type") or "Protein Jar").strip(),
        dimensions=(data.get("dimensions") or "45.2 × 14.2 cm").strip(),
        company_id=int(data["company_id"]) if data.get("company_id") else current_user.company_id,
        assigned_designer_id=int(data["assigned_designer_id"]) if data.get("assigned_designer_id") else None,
        priority=(data.get("priority") or "Normal").strip(),
        due_date=(data.get("due_date") or "").strip(),
        status="In Design",
    )
    db.session.add(proj)
    db.session.add(DesignVersion(
        project_id=proj_id,
        version_number=1,
        created_by_user_id=current_user.id,
        canvas_json="{}",
        notes="Created by Admin",
    ))
    db.session.commit()
    return jsonify({"ok": True, "project": proj.to_dict(include_canvas=False)}), 201


@admin_platform_bp.route("/api/admin/projects/<proj_id>/assign-designer", methods=["POST"])
@roles_required("SUPER_ADMIN", "ADMIN")
def api_admin_assign_project_designer(proj_id):
    proj = db.session.get(SavedProject, proj_id)
    if not proj:
        return jsonify({"error": "Project not found."}), 404
    data = request.get_json(silent=True) or {}
    proj.assigned_designer_id = int(data["designer_id"]) if data.get("designer_id") else None
    if proj.status == "Draft":
        proj.status = "In Design"
    db.session.commit()
    return jsonify({"ok": True, "project": proj.to_dict(include_canvas=False)}), 200


@admin_platform_bp.route("/api/admin/projects/<proj_id>/status", methods=["POST"])
@roles_required("SUPER_ADMIN", "ADMIN", "DESIGNER")
def api_admin_update_project_status(proj_id):
    proj = db.session.get(SavedProject, proj_id)
    if not proj:
        return jsonify({"error": "Project not found."}), 404
    data = request.get_json(silent=True) or {}
    new_status = (data.get("status") or "").strip()
    if new_status not in ("Draft", "In Design", "Pending Approval", "Revision Requested", "Approved", "Completed", "Archived"):
        return jsonify({"error": "Invalid project status."}), 400
    proj.status = new_status
    db.session.commit()
    return jsonify({"ok": True, "project": proj.to_dict(include_canvas=False)}), 200


@admin_platform_bp.route("/api/admin/team", methods=["GET"])
@roles_required("SUPER_ADMIN", "ADMIN")
def api_admin_team():
    members = User.query.filter(User.role.in_(["SUPER_ADMIN", "ADMIN", "DESIGNER"])).order_by(User.created_at.desc()).all()
    out = []
    for m in members:
        d = m.to_dict()
        d["assigned_projects"] = SavedProject.query.filter_by(assigned_designer_id=m.id).count()
        out.append(d)
    return jsonify({"team": out}), 200


@admin_platform_bp.route("/api/admin/approvals", methods=["GET"])
@roles_required("SUPER_ADMIN", "ADMIN", "DESIGNER")
def api_admin_approvals():
    rows = ApprovalRequest.query.order_by(ApprovalRequest.updated_at.desc()).all()
    out = []
    for r in rows:
        proj = db.session.get(SavedProject, r.project_id)
        co = db.session.get(Company, r.company_id)
        d = r.to_dict()
        d["project_title"] = proj.title if proj else r.project_id
        d["company_name"] = co.name if co else ""
        d["project_status"] = proj.status if proj else ""
        out.append(d)
    return jsonify({"approvals": out}), 200


@admin_platform_bp.route("/api/admin/approvals/<int:approval_id>/respond", methods=["POST"])
@roles_required("SUPER_ADMIN", "ADMIN", "DESIGNER")
def api_admin_approval_respond(approval_id):
    req_row = db.session.get(ApprovalRequest, approval_id)
    if not req_row:
        return jsonify({"error": "Approval request not found."}), 404
    data = request.get_json(silent=True) or {}
    action = (data.get("action") or "approved").strip()  # approved | revision_requested | design_ready
    comments = (data.get("comments") or "").strip()
    proj = db.session.get(SavedProject, req_row.project_id)

    req_row.reviewed_by_user_id = current_user.id
    req_row.comments = comments or req_row.comments
    if action == "approved":
        req_row.status = "approved"
        if proj:
            proj.status = "Approved"
    elif action == "design_ready":
        req_row.status = "pending"
        if proj:
            proj.status = "Pending Approval"
    else:
        req_row.status = "revision_requested"
        if proj:
            proj.status = "Revision Requested"

    # Notify customer users in that company
    cust_users = User.query.filter_by(company_id=req_row.company_id, role="CUSTOMER").all()
    for cu in cust_users:
        db.session.add(UserNotification(
            user_id=cu.id,
            title=f"Design Update: {proj.title if proj else req_row.project_id}",
            message=comments or f"Status updated to {proj.status if proj else req_row.status}",
            notif_type="info",
        ))
    db.session.commit()
    return jsonify({"ok": True, "approval": req_row.to_dict()}), 200


@admin_platform_bp.route("/api/admin/messages", methods=["GET", "POST"])
@roles_required("SUPER_ADMIN", "ADMIN", "DESIGNER")
def api_admin_messages():
    if request.method == "GET":
        proj_id = (request.args.get("project_id") or "").strip()
        q = ProjectMessage.query
        if proj_id:
            q = q.filter_by(project_id=proj_id)
        msgs = q.order_by(ProjectMessage.created_at.desc()).limit(50).all()
        return jsonify({"messages": [m.to_dict() for m in msgs]}), 200

    data = request.get_json(silent=True) or {}
    proj_id = (data.get("project_id") or "").strip()
    text = (data.get("message") or "").strip()
    proj = db.session.get(SavedProject, proj_id)
    if not proj or not text:
        return jsonify({"error": "Valid project_id and message required."}), 400
    msg = ProjectMessage(
        project_id=proj.id,
        company_id=proj.company_id or 1,
        sender_user_id=current_user.id,
        message=text,
    )
    db.session.add(msg)
    cust_users = User.query.filter_by(company_id=proj.company_id, role="CUSTOMER").all()
    for cu in cust_users:
        db.session.add(UserNotification(
            user_id=cu.id,
            title=f"New message on {proj.title}",
            message=text[:140],
            notif_type="info",
        ))
    db.session.commit()
    return jsonify({"ok": True, "message": msg.to_dict()}), 201


@admin_platform_bp.route("/api/admin/reports", methods=["GET"])
@roles_required("SUPER_ADMIN", "ADMIN")
def api_admin_reports():
    logs = ApiUsageLog.query.all()
    by_provider = {}
    for l in logs:
        p = l.provider or "unknown"
        if p not in by_provider:
            by_provider[p] = {"calls": 0, "cost_usd": 0.0, "failures": 0}
        by_provider[p]["calls"] += 1
        by_provider[p]["cost_usd"] = round(by_provider[p]["cost_usd"] + float(l.estimated_usd or 0.0), 4)
        if l.status != "success":
            by_provider[p]["failures"] += 1
    return jsonify({
        "provider_usage": by_provider,
        "total_companies": Company.query.filter_by(is_internal=False).count(),
        "total_projects": SavedProject.query.count(),
        "total_versions": DesignVersion.query.count(),
    }), 200
