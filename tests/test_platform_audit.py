import json
import os
import sys
import uuid

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import app
from models import Company, SavedProject, TemplateItem, User, UserRole, db
from scripts.import_templates import import_directory
from services.auth_security import hash_password


@pytest.fixture()
def client():
    app.config["TESTING"] = True
    app.config["WTF_CSRF_ENABLED"] = False
    with app.test_client() as c:
        yield c


def _login(client, identifier, password):
    return client.post("/api/auth/login", json={"identifier": identifier, "password": password})


def test_customer_routing_and_admin_isolation(client):
    r = _login(client, "customer@gomzi.local", "customer123")
    assert r.status_code == 200

    for path in (
        "/customer/home",
        "/customer/dashboard",
        "/customer/create-design",
        "/customer/studio",
        "/customer/templates",
        "/customer/designs",
        "/customer/mockups",
        "/customer/brand-kit",
        "/customer/approvals",
        "/customer/downloads",
        "/customer/settings",
    ):
        resp = client.get(path)
        assert resp.status_code == 200, f"{path} returned {resp.status_code}"

    # /customer/projects must redirect to /customer/designs
    r_redir = client.get("/customer/projects")
    assert r_redir.status_code == 302
    assert "/customer/designs" in (r_redir.headers.get("Location") or "")

    # My Projects must not appear in Customer Portal or Customer Studio sidebars
    portal_html = client.get("/customer/dashboard").data.decode("utf-8")
    assert 'data-cview="projects"' not in portal_html

    # Unified My Designs API returns saved designs + CDR templates
    r_md = client.get("/api/customer/my-designs")
    assert r_md.status_code == 200
    md = r_md.get_json()
    assert len(md.get("cdr_templates", [])) >= 65
    assert "counts" in md

    # Customer Studio must render Customer sidebar links, NOT Admin sidebar links
    studio_html = client.get("/customer/studio").data.decode("utf-8")
    assert "Customer Studio" in studio_html
    assert 'href="/customer/home"' in studio_html
    assert 'href="/customer/templates"' in studio_html
    assert 'href="/customer/projects"' not in studio_html
    assert "openProjectById(window.INITIAL_PROJECT_ID)" in studio_html
    assert 'id="sidebarNavApiMgmt"' not in studio_html

    # Admin APIs must be denied for Customer
    assert client.get("/api/admin/customers").status_code == 403
    assert client.get("/api/admin/approvals").status_code == 403


def test_cdr_templates_published_with_previews_and_idempotent_sync(client):
    # Idempotent re-scan of cdr/ must not create duplicates
    res = import_directory("cdr")
    assert res["discovered"] == 67
    assert res["imported"] == 0
    assert res["skipped_unchanged"] == 67

    _login(client, "customer@gomzi.local", "customer123")
    r_tpl = client.get("/api/customer/templates")
    assert r_tpl.status_code == 200
    tpls = r_tpl.get_json().get("templates", [])
    assert len(tpls) >= 65

    cdr_tpls = [t for t in tpls if t.get("thumbnail_url")]
    assert len(cdr_tpls) >= 65

    sample = cdr_tpls[0]
    r_thumb = client.get(sample["thumbnail_url"])
    assert r_thumb.status_code == 200
    assert r_thumb.mimetype == "image/webp"

    r_prev = client.get(sample["preview_url"])
    assert r_prev.status_code == 200
    assert r_prev.mimetype == "image/webp"


def test_use_template_edit_save_and_cross_tenant_isolation(client):
    _login(client, "customer@gomzi.local", "customer123")
    tpls = client.get("/api/customer/templates").get_json()["templates"]
    cdr_tpl = next(t for t in tpls if t.get("thumbnail_url"))

    r_use = client.post(f"/api/customer/templates/{cdr_tpl['id']}/use")
    assert r_use.status_code == 201
    proj = r_use.get_json()["project"]
    proj_id = proj["id"]
    assert proj["thumbnail"] == cdr_tpl["preview_url"]

    # Update project from studio
    r_upd = client.put(
        f"/api/customer/projects/{proj_id}",
        json={"title": "Edited Whey Copy", "create_version": True, "canvas_json": {"version": "5.3.1", "objects": [{"type": "rect"}]}},
    )
    assert r_upd.status_code == 200
    assert r_upd.get_json()["project"]["version_count"] == 2

    # Create a second isolated tenant customer and confirm they cannot access proj_id
    with app.app_context():
        comp2 = Company(name=f"Other Co {uuid.uuid4().hex[:6]}")
        db.session.add(comp2)
        db.session.flush()
        email2 = f"iso_{uuid.uuid4().hex[:8]}@example.com"
        u2 = User(
            full_name="Other User",
            email=email2,
            password_hash=hash_password("Pass12345!"),
            role="CUSTOMER",
            status="active",
            email_verified=True,
            company_id=comp2.id,
        )
        db.session.add(u2)
        db.session.commit()
        u2_id = u2.id
        comp2_id = comp2.id

    _login(client, email2, "Pass12345!")
    assert client.get(f"/api/customer/projects/{proj_id}").status_code in (403, 404)

    with app.app_context():
        SavedProject.query.filter_by(id=proj_id).delete()
        UserRole.query.filter_by(user_id=u2_id).delete()
        User.query.filter_by(id=u2_id).delete()
        Company.query.filter_by(id=comp2_id).delete()
        db.session.commit()
