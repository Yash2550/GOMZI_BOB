"""GOMZI BOB PRO V6 — CDR Template Discovery, Recovery, Isolation & Routing Tests."""
from __future__ import annotations

import json
import os
import re
import sys
import uuid

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from services.cdr_orchestrator import discover_cdr_files, inspect_svg_capabilities


def test_cdr_discovery_and_unique_hashes():
    disc = discover_cdr_files(os.path.join(ROOT_DIR, "cdr"))
    assert disc["total_files"] == 67
    assert disc["unique_count"] == 65


def test_all_65_cdr_templates_verified_and_preworkout_dimensions():
    from app import app
    from models import TemplateItem

    with app.app_context():
        rows = TemplateItem.query.filter(
            TemplateItem.source_format == "cdr",
            (TemplateItem.original_filename != "") | (TemplateItem.original_path != ""),
        ).all()
        assert len(rows) == 65
        preworkout_row = None
        for r in rows:
            studio_svg = os.path.join(os.path.dirname(r.svg_path), "artwork_studio.svg") if r.svg_path else ""
            check_path = studio_svg if (studio_svg and os.path.isfile(studio_svg)) else r.svg_path
            caps = inspect_svg_capabilities(check_path)
            assert caps["ok"] is True, f"Template #{r.id} ({r.title}) broken: {caps.get('error')}"
            if r.original_filename and "PRE-WORKOUT Fruit Punch02" in r.original_filename:
                preworkout_row = r
        assert preworkout_row is not None
        assert abs((preworkout_row.width_mm or 0) - 315.0) < 2.0
        assert abs((preworkout_row.height_mm or 0) - 110.0) < 2.0


def test_no_hardcoded_whey_fallback_in_load_templates_page():
    with open(os.path.join(ROOT_DIR, "static", "js", "studio_modules.js"), "r", encoding="utf-8") as f:
        src = f.read()
    m = re.search(r"async function loadTemplatesPage\(\)\s*\{(.*?)\n\}\s*\n", src, re.S)
    assert m is not None
    fn_body = m.group(1)
    assert "/api/products" not in fn_body
    assert "loadGomziWheyTemplate" not in fn_body
    assert "/api/customer/templates" in fn_body


def test_customer_template_use_isolation_and_lightweight_svg_serving():
    from app import app, db
    from models import Company, TemplateItem, User
    from services.auth_security import hash_password

    with app.app_context():
        uid = f"v6c_{uuid.uuid4().hex[:6]}"
        comp = Company(name=f"V6 Co {uid}")
        db.session.add(comp)
        db.session.flush()
        user = User(
            username=uid,
            email=f"{uid}@example.com",
            role="CUSTOMER",
            status="active",
            company_id=comp.id,
            password_hash=hash_password("Pass1234!"),
        )
        db.session.add(user)
        db.session.commit()

        tpl = TemplateItem.query.filter(
            TemplateItem.id == 16,
            TemplateItem.is_active.is_(True),
            TemplateItem.publication_status == "published",
        ).first()
        if not tpl:
            tpl = TemplateItem.query.filter(
                TemplateItem.source_format == "cdr",
                TemplateItem.is_active.is_(True),
                TemplateItem.publication_status == "published",
                TemplateItem.original_filename != "",
            ).first()
        assert tpl is not None
        tpl_id = tpl.id

    client = app.test_client()
    login_html = client.get("/login").get_data(as_text=True)
    m = re.search(r'name=["\']csrf-token["\'][^>]*content=["\']([^"\']+)["\']|name=["\']csrf_token["\'][^>]*value=["\']([^"\']+)["\']', login_html)
    tok = (m.group(1) or m.group(2)) if m else ""
    r_login = client.post(
        "/api/auth/login",
        json={"identifier": uid, "password": "Pass1234!"},
        headers={"X-CSRFToken": tok} if tok else {},
    )
    assert r_login.status_code == 200

    csrf_tok = client.get("/api/auth/csrf-token").get_json()["csrf_token"]
    r_use = client.post(f"/api/customer/templates/{tpl_id}/use", headers={"X-CSRFToken": csrf_tok})
    assert r_use.status_code == 201, r_use.get_json()
    proj = r_use.get_json()["project"]
    assert proj["canvas_json"]["sourceTemplateId"] == tpl_id

    # Serving SVG must deliver lightweight artwork_studio.svg (< 5 MB), not raw 47 MB artwork.svg
    r_svg = client.get(f"/api/templates/assets/{tpl_id}/svg")
    assert r_svg.status_code == 200
    assert len(r_svg.data) < 5 * 1024 * 1024
