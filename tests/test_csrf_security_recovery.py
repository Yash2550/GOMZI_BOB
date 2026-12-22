"""
Security & Regression Tests for OCR CSRF Token Validation and Automatic Recovery:
- Unauthenticated requests remain blocked (401)
- Missing/invalid CSRF token remains rejected (400) when CSRF is enabled
- Authenticated GET /api/auth/csrf-token issues fresh token with no-store
- Persistent SECRET_KEY across restarts
- Real-browser Playwright E2E: stale/expired CSRF token on OCR upload
  automatically refreshes via /api/auth/csrf-token and retries once -> 200 OK
"""
import io
import os
import sys

import numpy as np
import pytest
from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def _sample_label_bytes() -> bytes:
    im = Image.new("RGB", (520, 180), (245, 245, 245))
    ImageDraw.Draw(im).text((40, 65), "WHEY PROTEIN 25G", fill=(20, 20, 20))
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


def test_secret_key_is_persistent():
    from app import _resolve_persistent_secret_key
    k1 = _resolve_persistent_secret_key()
    k2 = _resolve_persistent_secret_key()
    assert k1 and len(k1) >= 24
    assert k1 == k2


def test_csrf_protection_enforced_and_refresh_requires_auth():
    from app import app

    prev_csrf = app.config.get("WTF_CSRF_ENABLED", True)
    app.config["WTF_CSRF_ENABLED"] = True
    try:
        with app.test_client() as client:
            # 1. Unauthenticated refresh & OCR must return 401
            assert client.get("/api/auth/csrf-token").status_code == 401
            assert client.post("/api/canva/ocr-detect-only").status_code in (400, 401)

            # 2. Log in by fetching CSRF token from /login page HTML
            login_html = client.get("/login").data.decode("utf-8", errors="ignore")
            import re
            m = re.search(r'name="csrf-token"\s+content="([^"]+)"|name="csrf_token"[^>]*value="([^"]+)"', login_html)
            tok = (m.group(1) or m.group(2)) if m else ""
            r_login = client.post(
                "/api/auth/login",
                json={"identifier": "admin@123", "password": "admin123"},
                headers={"X-CSRFToken": tok} if tok else {},
            )
            assert r_login.status_code == 200

            # 3. Invalid CSRF token on OCR MUST be rejected with 400
            r_bad = client.post(
                "/api/canva/ocr-detect-only",
                data={"file": (io.BytesIO(_sample_label_bytes()), "lbl.png"), "use_vision": "false"},
                content_type="multipart/form-data",
                headers={"X-CSRFToken": "invalid-expired-token-123"},
            )
            assert r_bad.status_code == 400
            assert "Security token expired or invalid" in r_bad.get_json()["error"]

            # 4. Authenticated /api/auth/csrf-token issues fresh valid token -> OCR succeeds (200)
            r_ref = client.get("/api/auth/csrf-token")
            assert r_ref.status_code == 200
            assert "no-store" in (r_ref.headers.get("Cache-Control") or "")
            fresh_tok = r_ref.get_json()["csrf_token"]
            assert fresh_tok

            r_ok = client.post(
                "/api/canva/ocr-detect-only",
                data={"file": (io.BytesIO(_sample_label_bytes()), "lbl.png"), "use_vision": "false"},
                content_type="multipart/form-data",
                headers={"X-CSRFToken": fresh_tok},
            )
            assert r_ok.status_code == 200
            assert r_ok.get_json()["success"] is True
    finally:
        app.config["WTF_CSRF_ENABLED"] = prev_csrf


def test_playwright_expired_csrf_auto_recovers_for_ocr():
    import urllib.request
    from playwright.sync_api import sync_playwright

    try:
        urllib.request.urlopen("http://127.0.0.1:5050/login", timeout=2)
    except Exception:
        pytest.skip("Live Flask server on port 5050 is not reachable")

    biotin_path = os.path.join(ROOT, "static", "fixtures", "biotin_sample_label.png")
    if not os.path.isfile(biotin_path):
        pytest.skip("biotin_sample_label.png not found")

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()

        seen_statuses = []
        page.on("response", lambda r: seen_statuses.append((r.url, r.status)) if ("ocr-jobs" in r.url or "ocr-detect-only" in r.url or "csrf-token" in r.url) else None)

        page.goto("http://127.0.0.1:5050/login", wait_until="domcontentloaded")
        page.fill("input[name='identifier'], #loginIdentifier, input[type='text']", "customer@gomzi.local")
        page.fill("input[name='password'], #loginPassword, input[type='password']", "customer123")
        page.click("button[type='submit']")
        page.wait_for_url("**/customer/**", timeout=15000)

        page.goto("http://127.0.0.1:5050/customer/studio", wait_until="networkidle")
        page.wait_for_timeout(1000)

        # Simulate expired/stale CSRF token in DOM & memory
        page.evaluate("""() => {
            window.__gomziCsrfToken = 'stale-expired-token-xyz';
            const meta = document.querySelector('meta[name="csrf-token"]');
            if (meta) meta.setAttribute('content', 'stale-expired-token-xyz');
        }""")

        # Upload label & trigger OCR -> must auto-recover via /api/auth/csrf-token and succeed!
        page.on("dialog", lambda d: d.accept())
        page.set_input_files("#inputUploadFullLabel", biotin_path)

        for _ in range(90):
            cnt = page.evaluate("() => (typeof canvaCanvas !== 'undefined' && canvaCanvas) ? canvaCanvas.getObjects().filter(o => o.isOcrHotspot).length : 0")
            if cnt > 10:
                break
            page.wait_for_timeout(500)

        cnt = page.evaluate("() => canvaCanvas.getObjects().filter(o => o.isOcrHotspot).length")
        assert 15 <= cnt <= 45, f"Expected recovered OCR regions, got {cnt}"

        # Confirm exact recovery sequence: 400 -> csrf-token 200 -> 202/200
        ocr_statuses = [st for (u, st) in seen_statuses if ("ocr-jobs" in u or "ocr-detect-only" in u)]
        ref_statuses = [st for (u, st) in seen_statuses if "csrf-token" in u]
        assert 400 in ocr_statuses and any(s in (200, 202) for s in ocr_statuses), f"Expected 400 then 200/202 retry, got {ocr_statuses}"
        assert 200 in ref_statuses, f"Expected /api/auth/csrf-token 200, got {ref_statuses}"

        # Meta tag must now hold the fresh token
        new_tok = page.evaluate("() => document.querySelector('meta[name=\"csrf-token\"]')?.getAttribute('content') || ''")
        assert new_tok and new_tok != "stale-expired-token-xyz"
        browser.close()
