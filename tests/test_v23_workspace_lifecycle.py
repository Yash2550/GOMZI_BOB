"""
GOMZI BOB PRO V23.0 — 100-Transition Navigation Stress Test & Clean Dashboard Screenshot.
"""

import os
import urllib.request
import pytest

ARTIFACT_DIR = r"C:\Users\yashm\.gemini\antigravity\brain\e529363d-7411-4e87-8c9c-104126767c8b"


def test_v23_100_navigation_transitions_and_clean_dashboard_screenshot():
    from playwright.sync_api import sync_playwright

    try:
        urllib.request.urlopen("http://127.0.0.1:5050/login", timeout=2)
    except Exception:
        pytest.skip("Live Flask server on port 5050 is not reachable")

    all_views = [
        "dashboard", "studio", "ai-generator", "3d-studio",
        "my-designs", "templates", "brand-kit", "asset-library",
        "prompt-library", "nutrition-facts", "api-management",
        "settings", "help",
    ]
    studio_only_ids = [
        "proMenuBar", "proStdToolbar", "proPropBar",
        "canvaDocTitleInput", "topSaveStatusPill",
        "studio3dToggleBtn", "topShareBtn", "canvaApplyBtn",
        "canvaExportMenuBtn",
    ]

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        page_errors = []
        page.on("pageerror", lambda err: page_errors.append(str(err)))

        page.goto("http://127.0.0.1:5050/login", wait_until="domcontentloaded")
        page.fill("input[name='identifier'], #loginIdentifier, input[type='text']", "admin@123")
        page.fill("input[name='password'], #loginPassword, input[type='password']", "admin123")
        page.click("button[type='submit']")
        page.wait_for_timeout(1200)
        page.goto("http://127.0.0.1:5050/", wait_until="domcontentloaded")
        page.wait_for_function("() => typeof switchMainView === 'function'", timeout=15000)

        # 100 mixed navigation transitions across all 13 routes
        for i in range(100):
            target = all_views[i % len(all_views)]
            page.evaluate("(v) => switchMainView(v)", target)

        # Verify clean Dashboard (no CorelDRAW toolbars, single DOM)
        page.evaluate("() => switchMainView('dashboard')")
        page.wait_for_timeout(250)
        assert page.evaluate("() => document.body.getAttribute('data-studio-active')") == "false"
        for el_id in studio_only_ids:
            assert page.locator(f"#{el_id}").is_visible() is False, f"Leaked #{el_id} on Dashboard!"

        os.makedirs(ARTIFACT_DIR, exist_ok=True)
        page.screenshot(path=os.path.join(ARTIFACT_DIR, "v23_clean_dashboard.png"))

        # Verify Design Studio retains full toolbar with zero duplicates
        page.evaluate("() => switchMainView('studio')")
        page.wait_for_timeout(250)
        assert page.evaluate("() => document.body.getAttribute('data-studio-active')") == "true"
        for el_id in studio_only_ids:
            loc = page.locator(f"#{el_id}")
            assert loc.count() == 1, f"Duplicate #{el_id} ({loc.count()})!"
            assert loc.is_visible() is True, f"#{el_id} missing on Design Studio!"

        # Check no uncaught JS errors during 100+ transitions
        assert not page_errors, f"Uncaught page errors: {page_errors}"
        browser.close()
