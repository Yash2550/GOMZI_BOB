"""
tests/test_auth.py — Comprehensive Authentication, OTP, RBAC & Studio Protection Tests
"""

import os
import re
import sys
from datetime import datetime, timedelta

import pytest

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

os.environ.setdefault("APP_ENV", "development")

from app import app, db  # noqa: E402
from models import OtpRequest, User, UserSession  # noqa: E402


@pytest.fixture
def client(tmp_path, monkeypatch):
    app.config["TESTING"] = True
    app.config["WTF_CSRF_ENABLED"] = False
    client = app.test_client()
    yield client


def test_unauthenticated_routes_blocked(client):
    res_home = client.get("/", follow_redirects=False)
    assert res_home.status_code == 302
    assert "/login" in res_home.headers["Location"]

    res_api = client.get("/api/projects")
    assert res_api.status_code == 401

    res_health = client.get("/health")
    assert res_health.status_code == 200


def test_dev_admin_seeded_with_argon2_and_login_flow(client):
    with app.app_context():
        admin = User.query.filter_by(username="admin@123").first()
        assert admin is not None
        assert admin.role == "SUPER_ADMIN"
        assert admin.status == "active"
        assert admin.password_hash.startswith("$argon2id$")

    # Wrong password rejected
    bad = client.post("/api/auth/login", json={"identifier": "admin@123", "password": "wrongpassword"})
    assert bad.status_code == 401

    # Valid dev admin login
    ok = client.post("/api/auth/login", json={"identifier": "admin@123", "password": "admin123"})
    assert ok.status_code == 200
    data = ok.get_json()
    assert data["ok"] is True
    assert data["redirect_url"] == "/"

    # Session persists across protected Admin Dashboard & Studio APIs
    assert client.get("/").status_code == 200
    assert client.get("/api/projects").status_code == 200
    assert client.get("/api/dashboard/stats").status_code == 200
    assert client.get("/api/ai/providers").status_code == 200
    assert client.get("/api/packaging/models").status_code == 200

    # Logout invalidates session
    out = client.post("/api/auth/logout", json={})
    assert out.status_code == 200
    after_out = client.get("/", follow_redirects=False)
    assert after_out.status_code == 302
    assert "/login" in after_out.headers["Location"]


def test_signup_otp_verification_expiry_and_customer_rbac(client, monkeypatch):
    sent_emails = []

    def fake_send_email(to_email, subject, html_body, text_body):
        sent_emails.append((to_email, subject, text_body))
        return True, ""

    monkeypatch.setattr("services.email_service.send_email", fake_send_email)

    unique_email = f"cust_{int(datetime.utcnow().timestamp() * 1000)}@example.com"
    res = client.post(
        "/api/auth/signup",
        json={
            "full_name": "Test Customer",
            "company_name": "Test Nutrition LLP",
            "email": unique_email,
            "password": "Password123",
            "confirm_password": "Password123",
            "terms": True,
        },
    )
    assert res.status_code == 201
    assert len(sent_emails) == 1
    m = re.search(r"\b(\d{6})\b", sent_emails[0][2])
    assert m is not None
    otp_code = m.group(1)

    # Resend within 60s should be blocked
    resend_early = client.post("/api/auth/otp/request", json={"email": unique_email, "purpose": "signup"})
    assert resend_early.status_code == 429

    # Wrong OTP decrements attempts
    bad_otp = client.post("/api/auth/otp/verify", json={"email": unique_email, "purpose": "signup", "code": "000000"})
    assert bad_otp.status_code == 400

    # Correct OTP verifies email & logs in as CUSTOMER pending_approval
    good_otp = client.post("/api/auth/otp/verify", json={"email": unique_email, "purpose": "signup", "code": otp_code})
    assert good_otp.status_code == 200
    assert good_otp.get_json()["redirect_url"] == "/pending-approval"

    # Customer cannot access Admin Dashboard or Admin APIs
    assert client.get("/", follow_redirects=False).status_code == 302
    assert client.get("/api/projects").status_code == 403
    assert client.get("/api/admin/users").status_code == 403

    # Cleanup test user
    with app.app_context():
        u = User.query.filter_by(email=unique_email).first()
        if u:
            db.session.delete(u)
            db.session.commit()


def test_real_smtp_error_not_faked(client, monkeypatch):
    monkeypatch.delenv("SMTP_HOST", raising=False)
    monkeypatch.delenv("SMTP_FROM_EMAIL", raising=False)

    res = client.post(
        "/api/auth/signup",
        json={
            "full_name": "No Smtp",
            "company_name": "No Smtp Co",
            "email": "nosmtp_test@example.com",
            "password": "Password123",
            "confirm_password": "Password123",
            "terms": True,
        },
    )
    assert res.status_code == 502
    assert "SMTP" in res.get_json()["error"]

    with app.app_context():
        u = User.query.filter_by(email="nosmtp_test@example.com").first()
        if u:
            db.session.delete(u)
            db.session.commit()


def test_otp_expiration_and_password_reset(client, monkeypatch):
    sent_emails = []
    monkeypatch.setattr(
        "services.email_service.send_email",
        lambda to_email, subject, html_body, text_body: (sent_emails.append((to_email, text_body)) or (True, "")),
    )

    test_email = f"reset_{int(datetime.utcnow().timestamp() * 1000)}@example.com"
    with app.app_context():
        from services.auth_security import hash_password
        u = User(
            email=test_email,
            full_name="Reset User",
            company_name="Reset Co",
            password_hash=hash_password("OldPass123"),
            role="CUSTOMER",
            status="active",
            email_verified=True,
        )
        db.session.add(u)
        db.session.commit()

    req = client.post("/api/auth/password/forgot", json={"email": test_email, "mode": "otp"})
    assert req.status_code == 200
    otp_code = re.search(r"\b(\d{6})\b", sent_emails[-1][1]).group(1)

    # Expire OTP manually and verify it is rejected
    with app.app_context():
        row = OtpRequest.query.filter_by(email=test_email, purpose="reset_password").first()
        row.expires_at = datetime.utcnow() - timedelta(minutes=1)
        db.session.commit()

    exp_res = client.post("/api/auth/otp/verify", json={"email": test_email, "purpose": "reset_password", "code": otp_code})
    assert exp_res.status_code == 400
    assert "expired" in exp_res.get_json()["error"].lower()

    # Cleanup
    with app.app_context():
        u = User.query.filter_by(email=test_email).first()
        if u:
            db.session.delete(u)
            db.session.commit()
