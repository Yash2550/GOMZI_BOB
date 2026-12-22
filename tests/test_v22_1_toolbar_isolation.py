"""
GOMZI BOB PRO V22.1 — Global Layout & CorelDRAW Toolbar Isolation Regression Test.
"""

import urllib.request
import pytest


def test_v22_1_toolbar_isolation_across_30_cycles():
    from playwright.sync_api import sync_playwright

    try:
        urllib.request.urlopen("http://127.0.0.1:5050/login", timeout=2)
    except Exception:
        pytest.skip("Live Flask server on port 5050 is not reachable")

    studio_only_ids = [
        "proMenuBar",
        "proStdToolbar",
        "proPropBar",
        "canvaDocTitleInput",
        "topSaveStatusPill",
        "studio3dToggleBtn",
        "topShareBtn",
        "canvaApplyBtn",
        "canvaExportMenuBtn",
    ]

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()

        page.goto("http://127.0.0.1:5050/login", wait_until="domcontentloaded")
        page.fill("input[name='identifier'], #loginIdentifier, input[type='text']", "admin@123")
        page.fill("input[name='password'], #loginPassword, input[type='password']", "admin123")
        page.click("button[type='submit']")
        page.wait_for_timeout(1200)
        page.goto("http://127.0.0.1:5050/", wait_until="domcontentloaded")
        page.wait_for_function("() => typeof switchMainView === 'function'", timeout=15000)

        # 30 rapid navigation cycles between Dashboard and Design Studio
        for _ in range(30):
            page.evaluate("() => switchMainView('dashboard')")
            page.evaluate("() => switchMainView('studio')")

        # Check Dashboard: ALL CorelDRAW / doc controls must be hidden & inert
        page.evaluate("() => switchMainView('dashboard')")
        page.wait_for_timeout(150)
        assert page.evaluate("() => document.body.getAttribute('data-studio-active')") == "false"
        for el_id in studio_only_ids:
            is_vis = page.locator(f"#{el_id}").is_visible()
            assert is_vis is False, f"Leaked #{el_id} on Dashboard!"

        # Check Design Studio: ALL CorelDRAW / doc controls must be visible & single DOM instance
        page.evaluate("() => switchMainView('studio')")
        page.wait_for_timeout(150)
        assert page.evaluate("() => document.body.getAttribute('data-studio-active')") == "true"
        for el_id in studio_only_ids:
            loc = page.locator(f"#{el_id}")
            assert loc.count() == 1, f"Duplicate #{el_id} ({loc.count()})!"
            assert loc.is_visible() is True, f"#{el_id} missing on Design Studio!"

        browser.close()
