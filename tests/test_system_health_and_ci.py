"""Tests for /health/live, /health/ready, /api/admin/system-health RBAC, and CI workflow."""
from __future__ import annotations

import os
import re
import sys

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)


def test_health_live_and_ready_public_without_secrets():
    from app import app

    client = app.test_client()
    r_live = client.get("/health/live")
    assert r_live.status_code == 200
    d_live = r_live.get_json()
    assert d_live["status"] == "ok"
    assert "OPENAI_API_KEY" not in str(d_live)

    r_ready = client.get("/health/ready")
    assert r_ready.status_code == 200
    assert r_ready.get_json()["status"] == "ready"


def test_admin_system_health_requires_admin_and_returns_real_metrics():
    from app import app

    anon = app.test_client()
    assert anon.get("/api/admin/system-health").status_code in (401, 403)

    admin = app.test_client()
    login_html = admin.get("/login").get_data(as_text=True)
    m = re.search(r'name=["\']csrf-token["\'][^>]*content=["\']([^"\']+)["\']|name=["\']csrf_token["\'][^>]*value=["\']([^"\']+)["\']', login_html)
    tok = (m.group(1) or m.group(2)) if m else ""
    r_login = admin.post(
        "/api/auth/login",
        json={"identifier": "admin@123", "password": "admin123"},
        headers={"X-CSRFToken": tok} if tok else {},
    )
    assert r_login.status_code == 200

    r_h = admin.get("/api/admin/system-health")
    assert r_h.status_code == 200
    data = r_h.get_json()
    assert data["services"]["flask_backend"] == "ok"
    assert data["services"]["database"] == "connected"
    assert isinstance(data["uptime_seconds"], int)
    assert isinstance(data["job_queue"], dict)


def test_github_ci_workflow_exists():
    ci_path = os.path.join(ROOT_DIR, ".github", "workflows", "ci.yml")
    assert os.path.isfile(ci_path)
    txt = open(ci_path, "r", encoding="utf-8").read()
    assert "pytest" in txt and "sk-proj-" not in txt
