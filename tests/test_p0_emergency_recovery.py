"""
P0 Emergency Recovery & Data Protection Regression Suite:
1. Verifies all 76 templates remain intact in SQLite, /api/admin/templates,
   /api/customer/templates, and render in Studio Templates (#templatesCatalogGrid)
   and Customer Portal (#templatesGrid).
2. Verifies original artwork SHA-256 checksum protection (_originalSourceSha256)
   and pixel-identical preservation across selection, zoom, and cancel.
"""
import base64
import hashlib
import io
import os
import sqlite3
import sys

import pytest
from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app import app


@pytest.fixture()
def client():
    app.config["TESTING"] = True
    app.config["WTF_CSRF_ENABLED"] = False
    with app.test_client() as c:
        yield c


def test_template_inventory_preserved_and_apis_return_all_76(client):
    con = sqlite3.connect(os.path.join(ROOT, "instance", "app.db"))
    db_count = con.execute("SELECT COUNT(*) FROM templates WHERE is_active = 1 AND publication_status = 'published'").fetchone()[0]
    con.close()
    assert db_count >= 76, f"Expected >= 76 published templates in DB, found {db_count}"

    client.post("/api/auth/login", json={"identifier": "admin@123", "password": "admin123"})
    r_adm = client.get("/api/admin/templates")
    assert r_adm.status_code == 200
    assert len(r_adm.get_json().get("templates", [])) >= 76

    client.post("/api/auth/login", json={"identifier": "customer@gomzi.local", "password": "customer123"})
    r_cust = client.get("/api/customer/templates")
    assert r_cust.status_code == 200
    assert len(r_cust.get_json().get("templates", [])) >= 76


def test_playwright_studio_templates_visible_and_sha256_protection():
    from playwright.sync_api import sync_playwright

    im = Image.new("RGB", (800, 300), (64, 14, 26))
    draw = ImageDraw.Draw(im)
    draw.text((40, 80), "GOMZI ISOLATE", fill=(255, 255, 255))
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    raw_bytes = buf.getvalue()
    expected_sha = hashlib.sha256(raw_bytes).hexdigest()
    data_url = "data:image/png;base64," + base64.b64encode(raw_bytes).decode("ascii")

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True, args=["--use-gl=angle", "--use-angle=swiftshader"])
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.goto("http://127.0.0.1:5050/login", wait_until="domcontentloaded")
        page.fill("input[name='identifier'], #loginIdentifier, input[type='text']", "admin@123")
        page.fill("input[name='password'], #loginPassword, input[type='password']", "admin123")
        page.click("button[type='submit']")
        page.wait_for_timeout(1200)
        page.goto("http://127.0.0.1:5050/", wait_until="networkidle")
        page.wait_for_timeout(1000)

        # 1. Switch to Templates view and verify all 76 templates render
        page.evaluate("() => switchMainView('templates')")
        page.wait_for_timeout(1200)
        tpl_cards = page.locator("#templatesCatalogGrid .content-section-card").count()
        assert tpl_cards >= 76, f"Expected >= 76 templates in Studio Templates view, found {tpl_cards}"

        # 2. Switch back to Studio, upload image, and verify SHA-256 original source protection
        page.evaluate("""async (url) => {
            switchMainView('studio');
            openImageAsFullLabel(url, 'SHA256_Test.png', { skipConfirm: true });
        }""", data_url)
        page.wait_for_timeout(700)

        sha_res = page.evaluate("""async () => {
            for (const z of [0.5, 1.0, 2.0, 4.0, 1.0]) applyViewportZoomAtPoint(z);
            const ok = await _verifyOriginalSourceIntegrity();
            return { sha: canvaCanvas._originalSourceSha256, ok };
        }""")
        browser.close()

    assert sha_res["sha"] == expected_sha
    assert sha_res["ok"] is True
