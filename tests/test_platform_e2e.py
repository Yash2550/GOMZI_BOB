"""
tests/test_platform_e2e.py — Multi-Tenant Admin & Customer Platform E2E Tests
"""

import os
import re
import sys
from datetime import datetime

import pytest

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

os.environ.setdefault("APP_ENV", "development")

from app import app, db  # noqa: E402
from models import Company, SavedProject, TemplateItem, User  # noqa: E402


@pytest.fixture
def make_client():
    app.config["TESTING"] = True
    app.config["WTF_CSRF_ENABLED"] = False

    def _create():
        return app.test_client()

    return _create


def test_full_multitenant_workflow_and_isolation(make_client, monkeypatch):
    sent_emails = []
    monkeypatch.setattr(
        "services.email_service.send_email",
        lambda to_email, subject, html_body, text_body: (sent_emails.append((to_email, text_body)) or (True, "")),
    )

    ts = int(datetime.utcnow().timestamp() * 1000)
    email_a = f"alpha_{ts}@example.com"
    email_b = f"beta_{ts}@example.com"

    admin_c = make_client()
    cust_a = make_client()
    cust_b = make_client()

    # 1. Customer A signs up and verifies email OTP
    s_res = cust_a.post(
        "/api/auth/signup",
        json={
            "full_name": "Alpha Owner",
            "company_name": "Alpha Nutrition LLP",
            "email": email_a,
            "password": "Password123",
            "confirm_password": "Password123",
            "terms": True,
        },
    )
    assert s_res.status_code == 201
    otp_a = re.search(r"\b(\d{6})\b", sent_emails[-1][1]).group(1)
    v_res = cust_a.post("/api/auth/otp/verify", json={"email": email_a, "purpose": "signup", "code": otp_a})
    assert v_res.status_code == 200
    assert v_res.get_json()["redirect_url"] == "/pending-approval"

    # 2. Admin logs in and approves Customer A + creates Customer B
    assert admin_c.post("/api/auth/login", json={"identifier": "admin@123", "password": "admin123"}).status_code == 200
    with app.app_context():
        user_a = User.query.filter_by(email=email_a).first()
        user_a_id = user_a.id
        co_a_id = user_a.company_id
    assert admin_c.post(f"/api/admin/users/{user_a_id}/approve", json={}).status_code == 200

    b_create = admin_c.post(
        "/api/admin/customers",
        json={
            "company_name": "Beta Labs",
            "contact_person": "Beta Owner",
            "email": email_b,
            "password": "Password123",
        },
    )
    assert b_create.status_code == 201
    co_b_id = b_create.get_json()["customer"]["id"]

    # 3. Customer A logs in -> redirected to /customer/dashboard
    la = cust_a.post("/api/auth/login", json={"identifier": email_a, "password": "Password123"})
    assert la.status_code == 200
    assert la.get_json()["redirect_url"] == "/customer/dashboard"
    assert cust_a.get("/customer/dashboard").status_code == 200
    studio_res = cust_a.get("/customer/studio")
    assert studio_res.status_code == 200
    assert "Customer Studio" in studio_res.get_data(as_text=True)
    assert cust_a.get("/api/customer/dashboard").status_code == 200

    # 4. Customer A clones a template into a private project (original template untouched)
    tpl_res = cust_a.get("/api/customer/templates")
    assert tpl_res.status_code == 200
    tpl_id = tpl_res.get_json()["templates"][0]["id"]
    use_res = cust_a.post(f"/api/customer/templates/{tpl_id}/use", json={})
    assert use_res.status_code == 201
    proj_a_id = use_res.get_json()["project"]["id"]

    # 5. Customer A saves brand kit, submits for review, and messages designer
    assert cust_a.post("/api/customer/brand-kit", json={"name": "Alpha Brand", "primary_color": "#9BC028"}).status_code == 200
    assert cust_a.post(f"/api/customer/projects/{proj_a_id}/submit-review", json={"comments": "Please check margins"}).status_code == 201
    assert cust_a.post("/api/customer/messages", json={"project_id": proj_a_id, "message": "Need glossy finish"}).status_code == 201

    # 6. Admin sees Customer A's project, responds to approval, and replies
    admin_projs = admin_c.get("/api/admin/projects").get_json()["projects"]
    assert any(p["id"] == proj_a_id for p in admin_projs)
    approvals = admin_c.get("/api/admin/approvals").get_json()["approvals"]
    app_row = next(a for a in approvals if a["project_id"] == proj_a_id)
    assert admin_c.post(f"/api/admin/approvals/{app_row['id']}/respond", json={"action": "design_ready", "comments": "Ready for your approval"}).status_code == 200
    assert admin_c.post("/api/admin/messages", json={"project_id": proj_a_id, "message": "Glossy finish noted!"}).status_code == 201

    # 7. Customer A receives notification and approves design (creates immutable version)
    dash_a = cust_a.get("/api/customer/dashboard").get_json()
    assert len(dash_a["notifications"]) >= 1
    assert cust_a.post(f"/api/customer/projects/{proj_a_id}/approve", json={"comments": "Looks great!"}).status_code == 200

    # 8. Customer B logs in -> STRICT TENANT ISOLATION CHECKS
    lb = cust_b.post("/api/auth/login", json={"identifier": email_b, "password": "Password123"})
    assert lb.status_code == 200
    assert lb.get_json()["redirect_url"] == "/customer/dashboard"

    # Customer B cannot access Customer A's project, messages, or Admin APIs
    assert cust_b.get(f"/api/customer/projects/{proj_a_id}").status_code == 403
    assert cust_b.put(f"/api/customer/projects/{proj_a_id}", json={"title": "Hacked"}).status_code == 403
    assert cust_b.post("/api/customer/messages", json={"project_id": proj_a_id, "message": "Snooping"}).status_code == 403
    assert cust_b.get("/api/admin/customers").status_code == 403
    assert cust_b.get("/api/ai/providers").status_code == 403
    assert cust_b.get("/", follow_redirects=False).status_code == 302

    # 9. Logout invalidates session
    assert cust_a.post("/api/auth/logout", json={}).status_code == 200
    assert cust_a.get("/customer/dashboard", follow_redirects=False).status_code == 302
    assert admin_c.post("/api/auth/logout", json={}).status_code == 200
    assert admin_c.get("/", follow_redirects=False).status_code == 302

    # Cleanup test records
    with app.app_context():
        from models import UserRole
        uids = [u.id for u in User.query.filter(User.email.in_([email_a, email_b])).all()]
        if uids:
            UserRole.query.filter(UserRole.user_id.in_(uids)).delete(synchronize_session=False)
        SavedProject.query.filter_by(id=proj_a_id).delete()
        User.query.filter(User.email.in_([email_a, email_b])).delete(synchronize_session=False)
        Company.query.filter(Company.id.in_([co_a_id, co_b_id])).delete(synchronize_session=False)
        db.session.commit()
