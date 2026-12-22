"""
Verification tests for the Hybrid Vector & Multi-Resolution Raster Rendering Engine:
- Externalization of 180MB+ inline base64 raster blobs from CDR/SVG templates
- Multi-resolution raster pyramid serving (`base`, `hd`, `orig`)
- PDF vector extraction via PyMuPDF
- Real-browser Playwright verification on `mass gainer chocolate` at 100%..6400% zoom
"""
import os
import re
import sqlite3
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from services.hybrid_vector_asset_service import (
    externalize_svg_raster_assets,
    extract_pdf_page_as_svg_or_hi_res,
    resolve_raster_pyramid_file,
)


def _get_mass_gainer_63():
    db_path = os.path.join(ROOT, "instance", "app.db")
    if not os.path.isfile(db_path):
        pytest.skip("instance/app.db not present")
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    cur.execute("SELECT id, title, svg_path, pdf_path FROM templates WHERE id = 63")
    row = cur.fetchone()
    conn.close()
    if not row or not row[2] or not os.path.isfile(os.path.join(ROOT, row[2])):
        pytest.skip("Template 63 (mass gainer chocolate) not present")
    return row[0], row[1], os.path.join(ROOT, row[2]), os.path.join(ROOT, row[3]) if row[3] else None


def test_mass_gainer_svg_externalized_and_preserves_vectors():
    tid, title, svg_path, _ = _get_mass_gainer_63()
    res = externalize_svg_raster_assets(svg_path, tid, force=False)
    assert res["ok"] is True
    studio_svg = res["studio_svg_path"]
    assert os.path.isfile(studio_svg)

    orig_sz = os.path.getsize(svg_path)
    studio_sz = os.path.getsize(studio_svg)
    # Original was ~182 MB; studio SVG must be < 5 MB
    assert orig_sz > 50 * 1024 * 1024
    assert studio_sz < 5 * 1024 * 1024

    with open(studio_svg, "r", encoding="utf-8", errors="ignore") as f:
        txt = f.read()
    # Native vector paths & text must be preserved
    assert len(re.findall(r"<path\b", txt)) >= 500
    assert "/api/templates/assets/63/raster/" in txt

    # Verify pyramid resolution for the first externalized raster
    m = re.search(r"/api/templates/assets/63/raster/([^?\"']+)", txt)
    assert m is not None
    fname = m.group(1)
    base_file = resolve_raster_pyramid_file(svg_path, fname, level="base")
    orig_file = resolve_raster_pyramid_file(svg_path, fname, level="orig")
    assert base_file and os.path.isfile(base_file)
    assert orig_file and os.path.isfile(orig_file)


def test_pdf_vector_extraction_preserves_svg_geometry():
    _, _, _, pdf_path = _get_mass_gainer_63()
    if not pdf_path or not os.path.isfile(pdf_path):
        pytest.skip("Template 63 PDF not present")
    with open(pdf_path, "rb") as f:
        pdf_bytes = f.read()
    res = extract_pdf_page_as_svg_or_hi_res(pdf_bytes, 0)
    assert res["ok"] is True
    assert b"<svg" in res["svg_bytes"]
    assert res["width_mm"] > 100


def test_template_svg_and_raster_pyramid_api_routes():
    from app import app

    tid, _, _, _ = _get_mass_gainer_63()
    prev_csrf = app.config.get("WTF_CSRF_ENABLED", True)
    app.config["WTF_CSRF_ENABLED"] = False
    try:
        with app.test_client() as client:
            r_login = client.post(
                "/api/auth/login",
                json={"identifier": "admin@123", "password": "admin123"},
            )
            assert r_login.status_code == 200

            r_svg = client.get(f"/api/templates/assets/{tid}/svg")
            assert r_svg.status_code == 200
            assert len(r_svg.data) < 5 * 1024 * 1024
            svg_txt = r_svg.data.decode("utf-8", errors="ignore")
            m = re.search(rf"/api/templates/assets/{tid}/raster/([^?\"']+)", svg_txt)
            assert m is not None
            fname = m.group(1)

            r_base = client.get(f"/api/templates/assets/{tid}/raster/{fname}?level=base")
            assert r_base.status_code == 200
            assert len(r_base.data) > 1024

            r_orig = client.get(f"/api/templates/assets/{tid}/raster/{fname}?level=orig")
            assert r_orig.status_code == 200
            assert len(r_orig.data) >= len(r_base.data)
    finally:
        app.config["WTF_CSRF_ENABLED"] = prev_csrf


def test_playwright_mass_gainer_vector_load_and_6400_zoom():
    import urllib.request
    from playwright.sync_api import sync_playwright

    try:
        urllib.request.urlopen("http://127.0.0.1:5050/login", timeout=2)
    except Exception:
        pytest.skip("Live Flask server on port 5050 is not reachable")

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=2)
        page = context.new_page()
        page_errors = []
        page.on("pageerror", lambda err: page_errors.append(str(err)))

        page.goto("http://127.0.0.1:5050/login", wait_until="domcontentloaded")
        page.fill("input[name='identifier'], #loginIdentifier, input[type='text']", "customer@gomzi.local")
        page.fill("input[name='password'], #loginPassword, input[type='password']", "customer123")
        page.click("button[type='submit']")
        page.wait_for_url("**/customer/**", timeout=15000)

        # Navigate to Customer Studio and open template 63 (mass gainer chocolate) via real Use Template flow
        page.goto("http://127.0.0.1:5050/customer/studio", wait_until="networkidle")
        page.wait_for_timeout(1200)

        use_res = page.evaluate("""async () => {
            const csrf = document.querySelector('meta[name="csrf-token"]')?.content || '';
            const r = await fetch('/api/customer/templates/63/use', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf }
            });
            const data = await r.json();
            if (data.project && data.project.id && typeof openProjectById === 'function') {
                await openProjectById(data.project.id);
            }
            return { status: r.status, projId: data.project?.id || null };
        }""")
        assert use_res["status"] == 201 and use_res["projId"]

        # Wait for SVG load & ungrouping to finish (up to 20s)
        obj_count = 0
        for _ in range(40):
            obj_count = page.evaluate(
                "() => (typeof canvaCanvas !== 'undefined' && canvaCanvas) ? canvaCanvas.getObjects().length : 0"
            )
            if obj_count > 50:
                break
            page.wait_for_timeout(500)
        assert obj_count > 50, f"Expected multi-object vector artwork, got {obj_count} objects"

        # Test zoom levels 100%, 200%, 400%, 800%, 1600%, 3200%, 6400%
        for z in (1.0, 2.0, 4.0, 8.0, 16.0, 32.0, 64.0):
            actual_z = page.evaluate(f"""() => {{
                applyViewportZoomAtPoint({z});
                return canvaCanvas.getZoom();
            }}""")
            assert abs(actual_z - z) < 0.01, f"Zoom {z} failed, got {actual_z}"
            page.wait_for_timeout(150)

        assert not page_errors, f"Page errors during 6400% zoom: {page_errors}"
        browser.close()
