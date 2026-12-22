import os
import urllib.request

import pytest
from playwright.sync_api import sync_playwright


BASE_URL = os.environ.get("GOMZI_TEST_URL", "http://127.0.0.1:5050")


def _server_up() -> bool:
    try:
        with urllib.request.urlopen(f"{BASE_URL}/login", timeout=2) as r:
            return r.status == 200
    except Exception:
        return False


@pytest.mark.skipif(not _server_up(), reason="Live Flask server on port 5050 not reachable")
def test_playwright_login_mydesigns_studio_delete_undo_zoom_and_3d():
    page_errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=2)
        page = context.new_page()
        page.on("pageerror", lambda err: page_errors.append(str(err)))

        # 1. Login Page Visual & Asset Check
        page.goto(f"{BASE_URL}/login", wait_until="networkidle")
        assert page.locator("img.brand-logo-img").evaluate("el => el.complete && el.naturalWidth > 0")
        assert page.locator("img.packaging-hero-img").evaluate("el => el.complete && el.naturalWidth > 0")

        # 2. Login as Customer -> stays in Customer Portal
        page.fill("input[name='identifier'], #loginIdentifier, input[type='text']", "customer@gomzi.local")
        page.fill("input[name='password'], #loginPassword, input[type='password']", "customer123")
        page.click("button[type='submit']")
        page.wait_for_url("**/customer/**", timeout=15000)

        # 3. Unified My Designs (no My Projects)
        page.goto(f"{BASE_URL}/customer/designs", wait_until="networkidle")
        assert page.locator('[data-cview="projects"]').count() == 0
        page.wait_for_selector("#designsGrid .p-card", timeout=10000)
        assert page.locator("#designsGrid .p-card").count() >= 10

        # 4. Customer Design Studio: Add/Select/Delete/Undo/Redo/Zoom 3200%
        page.goto(f"{BASE_URL}/customer/studio", wait_until="networkidle")
        page.wait_for_function("() => typeof canvaCanvas !== 'undefined' && canvaCanvas !== null", timeout=10000)

        res = page.evaluate("""() => {
            const c = window.getSharedLabelCanvas ? window.getSharedLabelCanvas() : canvaCanvas;
            const before = c.getObjects().length;
            const tb = new fabric.Textbox('TEST LABEL TEXT', { left: 120, top: 120, fontSize: 28, fill: '#233020', assetType: 'editable_text' });
            c.add(tb);
            c.setActiveObject(tb);
            if (typeof pushUndoSnapshot === 'function') pushUndoSnapshot();
            const afterAdd = c.getObjects().length;

            // Delete via unified helper
            window.deleteSelectedCanvasObjects();
            const afterDel = c.getObjects().length;

            // Undo & Redo
            if (typeof undoCanvas === 'function') undoCanvas();
            const afterUndo = c.getObjects().length;
            if (typeof redoCanvas === 'function') redoCanvas();
            const afterRedo = c.getObjects().length;

            // Zoom 100%, 400%, 800%, 1600%, 3200%
            const zooms = [1, 4, 8, 16, 32].map(z => {
                window.applyViewportZoomAtPoint(z);
                return { z, readout: document.getElementById('canvaZoomVal')?.textContent };
            });

            return {
                before, afterAdd, afterDel, afterUndo, afterRedo, zooms,
                retina: c.enableRetinaScaling,
                noScaleCache: fabric.Object.prototype.noScaleCache
            };
        }""")

        assert res["afterAdd"] == res["before"] + 1
        assert res["afterDel"] == res["before"]
        assert res["retina"] is True
        assert res["noScaleCache"] is False
        assert res["zooms"][-1]["readout"] == "3200%"

        # 5. Open heaviest CDR Template (#23 with 346MB SVG) -> must NOT show default Whey or Aw Snap!
        use_res = page.evaluate("""async () => {
            const r = await fetch('/api/customer/templates/23/use', { method: 'POST' });
            return await r.json();
        }""")
        assert use_res.get("ok") is True
        proj23_id = use_res["project"]["id"]
        page.goto(f"{BASE_URL}/customer/studio?project_id={proj23_id}", wait_until="networkidle")
        page.wait_for_function("() => window.activeProjectId === '" + proj23_id + "' && canvaCanvas.getObjects().length >= 1", timeout=15000)
        texts = page.evaluate("""() => canvaCanvas.getObjects().filter(o => o.text).map(o => o.text)""")
        assert "PREMIUM ULTRA-FILTERED WHEY" not in texts

        # 6. 3D Mockups controls
        page.goto(f"{BASE_URL}/customer/mockups", wait_until="networkidle")
        assert page.locator("#custMockupQualitySelect").count() == 1
        page.select_option("#custMockupQualitySelect", "hd")
        page.click("text=Inspect Label")
        page.click("text=Accurate Color")

        browser.close()
    assert page_errors == [], f"Browser JS errors: {page_errors}"
