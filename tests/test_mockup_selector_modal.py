"""Playwright & API tests for the 3D Visual Mockup Selector Modal."""
from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_api_packaging_models_all_glbs_exist():
    import re
    from app import app

    client = app.test_client()
    login_html = client.get("/login").get_data(as_text=True)
    m = re.search(r'name=["\']csrf-token["\'][^>]*content=["\']([^"\']+)["\']|name=["\']csrf_token["\'][^>]*value=["\']([^"\']+)["\']', login_html)
    tok = (m.group(1) or m.group(2)) if m else ""
    r_login = client.post(
        "/api/auth/login",
        json={"identifier": "admin@123", "password": "admin123"},
        headers={"X-CSRFToken": tok} if tok else {},
    )
    assert r_login.status_code == 200

    r = client.get("/api/packaging/models")
    assert r.status_code == 200
    data = r.get_json()
    cats = data.get("categories") or []
    assert len(cats) >= 5
    total_presets = sum(len(c.get("presets") or []) for c in cats)
    assert total_presets >= 33
    for c in cats:
        for p in c.get("presets") or []:
            murl = p.get("model_url") or ""
            if murl.startswith("/static/"):
                disk_p = os.path.join(ROOT_DIR, murl.lstrip("/").replace("/", os.sep))
                assert os.path.isfile(disk_p), f"Missing GLB: {disk_p}"


def test_playwright_mockup_selector_modal_workflow():
    port = _free_port()
    base_url = f"http://127.0.0.1:{port}"
    env = os.environ.copy()
    env["PORT"] = str(port)
    env["FLASK_DEBUG"] = "0"

    proc = subprocess.Popen(
        [sys.executable, "-u", "app.py"],
        cwd=ROOT_DIR,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        ready = False
        for _ in range(45):
            try:
                with urllib.request.urlopen(f"{base_url}/login", timeout=2) as resp:
                    if resp.status == 200:
                        ready = True
                        break
            except Exception:
                time.sleep(0.5)
        assert ready, "Flask test server failed to start"

        with sync_playwright() as p:
            browser = p.chromium.launch(
                channel="chrome",
                headless=True,
                args=["--use-gl=angle", "--use-angle=swiftshader"],
            )
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            js_errors = []
            page.on("pageerror", lambda err: js_errors.append(str(err)))
            page.goto(f"{base_url}/login", wait_until="domcontentloaded")
            page.fill("input[name='identifier'], #loginIdentifier, input[type='text']", "admin@123")
            page.fill("input[name='password'], #loginPassword, input[type='password']", "admin123")
            page.click("button[type='submit']")
            page.wait_for_url(f"{base_url}/", timeout=15000)

            page.wait_for_selector("#openMockupSelectorBtn", timeout=15000)
            # Record current 2D canvas object count before switching mockup
            before_objs = page.evaluate("() => (window.canvaCanvas ? window.canvaCanvas.getObjects().length : 0)")

            page.click("#openMockupSelectorBtn")
            page.wait_for_selector("#mockupSelectorModal", state="visible", timeout=10000)
            try:
                page.wait_for_function("() => document.querySelectorAll('#mockupSelectorGrid .mockup-selector-card').length >= 30", timeout=15000)
            except Exception:
                dbg = page.evaluate("""async () => {
                  const r = await fetch('/api/packaging/models');
                  const txt = await r.text();
                  return {
                    status: r.status,
                    bodyStart: txt.slice(0, 120),
                    hasFn: typeof window.openMockupSelectorModal,
                    html: document.getElementById('mockupSelectorGrid')?.innerHTML?.slice(0, 300),
                    count: document.querySelectorAll('#mockupSelectorGrid .mockup-selector-card').length,
                  };
                }""")
                raise AssertionError(f"Cards not populated: {dbg}, js_errors={js_errors}")

            total_cards = page.locator("#mockupSelectorGrid .mockup-selector-card").count()
            assert total_cards >= 33

            # Search filter
            page.fill("#mockupSearchInput", "250g")
            page.wait_for_timeout(150)
            filtered_cards = page.locator("#mockupSelectorGrid .mockup-selector-card").count()
            assert 1 <= filtered_cards < total_cards

            # Toggle favourite & select first matching card
            page.locator("#mockupSelectorGrid .mockup-fav-btn").first.click()
            target_preset = page.locator("#mockupSelectorGrid .mockup-selector-card").first.get_attribute("data-preset-id")
            page.locator("#mockupSelectorGrid .mockup-use-btn").first.click()

            page.wait_for_selector("#mockupSelectorModal", state="hidden", timeout=5000)
            after_state = page.evaluate(
                "() => ({ preset: document.getElementById('threeSelectPreset')?.value, objs: window.canvaCanvas ? window.canvaCanvas.getObjects().length : 0 })"
            )
            assert after_state["preset"] == target_preset
            assert after_state["objs"] == before_objs
            browser.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
