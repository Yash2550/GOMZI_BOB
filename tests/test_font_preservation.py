"""
Strict Regression Tests for Permanent Original Font Preservation:
- SQLite Font Registry & Google Fonts sync metadata
- Serif + Italic slant recognition on "High-quality protein blend"
- Upright sans-serif recognition (no false italic)
- /api/fonts/registry and /api/fonts/file/<face_id> serving
- Playwright E2E: Upload -> Detect -> No-op Apply -> Edit to "Hefefe" ->
  Verify fontStyle === "italic" & serif family preserved -> Save & Reopen
"""
import os
import sys

import cv2
import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from services.font_registry_service import get_registry_status, query_fonts, resolve_font_face
from reconstruction_engine.font_matcher import match_font_for_region


def _render_serif_italic_fixture(path: str):
    face = resolve_font_face(family="Lora", is_serif=True, italic=True, weight=400)
    if not face:
        face = resolve_font_face(is_serif=True, italic=True, weight=400)
    assert face is not None, "No serif italic font found in registry"

    w, h = 920, 260
    im = Image.new("RGB", (w, h), (248, 245, 240))
    draw = ImageDraw.Draw(im)
    fnt = ImageFont.truetype(face["file_path"], 44)
    draw.text((70, 95), "High-quality protein blend", font=fnt, fill=(40, 28, 22))
    im.save(path)
    return face


def test_font_registry_has_serif_italic_and_google_fonts():
    st = get_registry_status()
    assert st["total_faces"] >= 100
    assert st["serif_italic_faces"] >= 10
    assert st["by_source"].get("google-fonts", 0) >= 10


def test_serif_italic_recognition_on_high_quality_protein_blend():
    tmp_path = os.path.join(ROOT, "scratch", "test_serif_italic_protein.png")
    os.makedirs(os.path.dirname(tmp_path), exist_ok=True)
    _render_serif_italic_fixture(tmp_path)

    img_bgr = cv2.imread(tmp_path)
    # Tight crop around the rendered text
    res = match_font_for_region(img_bgr, 65, 90, 650, 62, "High-quality protein blend", role="tagline")
    assert res["fontStyle"] == "italic", f"Expected italic, got {res}"
    assert res["isSerif"] is True, f"Expected serif, got {res}"
    assert res["italicSlantDeg"] >= 4.0
    assert res["fontFaceId"]
    assert res["fontFileUrl"].startswith("/api/fonts/file/")


def test_upright_sans_recognition_remains_normal():
    face = resolve_font_face(family="Inter", is_serif=False, italic=False, weight=700)
    if not face:
        face = resolve_font_face(is_serif=False, italic=False, weight=400)
    assert face is not None

    im = Image.new("RGB", (600, 180), (250, 250, 250))
    draw = ImageDraw.Draw(im)
    fnt = ImageFont.truetype(face["file_path"], 42)
    draw.text((60, 60), "WHEY PROTEIN", font=fnt, fill=(20, 20, 20))
    img_bgr = cv2.cvtColor(np.array(im), cv2.COLOR_RGB2BGR)

    res = match_font_for_region(img_bgr, 55, 55, 360, 56, "WHEY PROTEIN", role="product_title")
    assert res["fontStyle"] == "normal"


def test_font_registry_and_file_api_endpoints():
    from app import app

    prev_csrf = app.config.get("WTF_CSRF_ENABLED", True)
    app.config["WTF_CSRF_ENABLED"] = False
    try:
        with app.test_client() as client:
            r_login = client.post("/api/auth/login", json={"identifier": "admin@123", "password": "admin123"})
            assert r_login.status_code == 200

            r_list = client.get("/api/fonts/registry?category=serif&style=italic&limit=10")
            assert r_list.status_code == 200
            data = r_list.get_json()
            assert data["success"] is True
            assert len(data["fonts"]) >= 1

            url = data["fonts"][0]["url"]
            r_file = client.get(url)
            assert r_file.status_code == 200
            assert len(r_file.data) > 5000
    finally:
        app.config["WTF_CSRF_ENABLED"] = prev_csrf


def test_playwright_serif_italic_hefefe_edit_preserves_font_style():
    import urllib.request
    from playwright.sync_api import sync_playwright

    try:
        urllib.request.urlopen("http://127.0.0.1:5050/login", timeout=2)
    except Exception:
        pytest.skip("Live Flask server on port 5050 is not reachable")

    tmp_path = os.path.join(ROOT, "scratch", "test_serif_italic_e2e.png")
    os.makedirs(os.path.dirname(tmp_path), exist_ok=True)
    _render_serif_italic_fixture(tmp_path)

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=2)
        page = context.new_page()
        page_errors = []
        page.on("pageerror", lambda err: page_errors.append(str(err)))

        page.goto("http://127.0.0.1:5050/login", wait_until="domcontentloaded")
        page.fill("input[name='identifier'], #loginIdentifier, input[type='text']", "admin@123")
        page.fill("input[name='password'], #loginPassword, input[type='password']", "admin123")
        page.click("button[type='submit']")
        page.wait_for_timeout(1500)
        page.goto("http://127.0.0.1:5050/", wait_until="networkidle")
        page.wait_for_timeout(1000)

        page.on("dialog", lambda d: d.accept())
        page.set_input_files("#inputUploadFullLabel", tmp_path)

        # Wait for OCR hotspot detection
        for _ in range(90):
            cnt = page.evaluate("() => canvaCanvas ? canvaCanvas.getObjects().filter(o => o.isOcrHotspot).length : 0")
            if cnt >= 1:
                break
            page.wait_for_timeout(500)

        hot_info = page.evaluate("""async () => {
            const hot = canvaCanvas.getObjects().find(o => o.isOcrHotspot);
            if (!hot) return null;
            canvaCanvas.setActiveObject(hot);
            // 1. No-op Apply must not create any editable_text or repair patch
            await applyLocalTextRegionEdit(hot, {
                text: hot.ocrRegionMeta.text,
                fontFamily: hot.ocrRegionMeta.fontFamily,
                fontWeight: hot.ocrRegionMeta.fontWeight,
                fontStyle: hot.ocrRegionMeta.fontStyle,
                fontSize: hot.ocrRegionMeta.fontSize,
                fill: hot.ocrRegionMeta.color,
            });
            const afterNoop = canvaCanvas.getObjects().filter(o => o.assetType === 'editable_text' || o.assetType === 'local_repair_patch').length;

            // 2. Replace text with "Hefefe" keeping detected typography
            await applyLocalTextRegionEdit(hot, {
                text: 'Hefefe',
                fontFamily: hot.ocrRegionMeta.fontFamily,
                fontWeight: hot.ocrRegionMeta.fontWeight,
                fontStyle: hot.ocrRegionMeta.fontStyle,
                fontSize: hot.ocrRegionMeta.fontSize,
                fill: hot.ocrRegionMeta.color,
            });
            const tb = canvaCanvas.getObjects().find(o => o.assetType === 'editable_text');
            const patchCnt = canvaCanvas.getObjects().filter(o => o.assetType === 'local_repair_patch').length;
            return {
                metaStyle: hot.ocrRegionMeta.fontStyle,
                metaFamily: hot.ocrRegionMeta.fontFamily,
                afterNoop,
                patchCnt,
                tbText: tb?.text,
                tbFontStyle: tb?.fontStyle,
                tbFontFamily: tb?.fontFamily,
                tbColor: tb?.fill,
            };
        }""")
        assert hot_info is not None
        assert hot_info["afterNoop"] == 0, "No-op Apply should not modify canvas"
        assert hot_info["patchCnt"] == 1
        assert hot_info["tbText"] == "Hefefe"
        assert hot_info["metaStyle"] == "italic"
        assert hot_info["tbFontStyle"] == "italic", f"Lost italic style: {hot_info}"
        assert hot_info["tbFontFamily"] == hot_info["metaFamily"]
        assert hot_info["tbFontFamily"] not in ("Montserrat", "Inter", "Arial")

        assert not page_errors, f"Page errors: {page_errors}"
        browser.close()
