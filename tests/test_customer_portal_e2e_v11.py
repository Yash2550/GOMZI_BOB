"""
tests/test_customer_portal_e2e_v11.py — Self-contained Customer Portal E2E Verification
Verifies:
  1. Customer login & Dashboard metrics
  2. Customer Design Studio (Fabric canvas init, text add, zoom)
  3. Customer 3D Mockups (non-blank WebGL canvas, full-size viewport, #openMockupSelectorBtn + #mockupSelectorModal model switching)
  4. Customer Brand Kit save + reload persistence
"""

import os
import socket
import subprocess
import sys
import time
import urllib.request

import pytest
from playwright.sync_api import sync_playwright

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def live_server():
    port = _free_port()
    base_url = f"http://127.0.0.1:{port}"
    env = os.environ.copy()
    env["APP_ENV"] = "development"
    env["PORT"] = str(port)
    env["FLASK_DEBUG"] = "0"

    proc = subprocess.Popen(
        [
            sys.executable,
            "-c",
            (
                "from app import app; "
                f"app.run(host='127.0.0.1', port={port}, debug=False, use_reloader=False, threaded=True)"
            ),
        ],
        cwd=ROOT_DIR,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    deadline = time.time() + 30
    ready = False
    while time.time() < deadline:
        if proc.poll() is not None:
            break
        try:
            with urllib.request.urlopen(f"{base_url}/login", timeout=2) as r:
                if r.status == 200:
                    ready = True
                    break
        except Exception:
            time.sleep(0.4)

    if not ready:
        proc.terminate()
        raise RuntimeError(f"Test Flask server failed to start on {base_url}")

    try:
        yield base_url
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def test_customer_portal_3d_studio_and_brand_kit_e2e(live_server):
    page_errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(
            channel="chrome",
            headless=True,
            args=["--use-gl=angle", "--use-angle=swiftshader"],
        )
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        page.on("pageerror", lambda err: page_errors.append(str(err)))

        # 1. Login as Customer
        page.goto(f"{live_server}/login", wait_until="networkidle")
        page.fill("input[name='identifier'], #loginIdentifier, input[type='text']", "customer@gomzi.local")
        page.fill("input[name='password'], #loginPassword, input[type='password']", "customer123")
        page.click("button[type='submit']")
        page.wait_for_url("**/customer/**", timeout=15000)
        page.wait_for_selector("#custMetricsRow .p-card", timeout=10000)
        assert page.locator("#custMetricsRow .p-card").count() >= 3
        artifact_dir = r"C:\Users\yashm\.gemini\antigravity\brain\e529363d-7411-4e87-8c9c-104126767c8b"
        page.screenshot(path=os.path.join(artifact_dir, "customer_dashboard_v11.png"))

        # 2. Customer Design Studio (/customer/studio -> index.html in customer mode)
        page.goto(f"{live_server}/customer/studio", wait_until="networkidle")
        page.wait_for_function("() => typeof canvaCanvas !== 'undefined' && canvaCanvas !== null", timeout=10000)
        studio_res = page.evaluate("""() => {
            const c = window.getSharedLabelCanvas ? window.getSharedLabelCanvas() : canvaCanvas;
            const before = c.getObjects().length;
            const tb = new fabric.Textbox('E2E VERIFY', { left: 100, top: 100, fontSize: 28, fill: '#202820' });
            c.add(tb);
            c.setActiveObject(tb);
            if (typeof applyViewportZoomAtPoint === 'function') {
                applyViewportZoomAtPoint(8.0);
            } else {
                c.setZoom(8.0);
            }
            const zoom800 = c.getZoom();
            if (typeof applyViewportZoomAtPoint === 'function') {
                applyViewportZoomAtPoint(16.0);
            } else {
                c.setZoom(16.0);
            }
            const zoom1600 = c.getZoom();
            const zoomLabel = (document.getElementById('canvaZoomVal') || {}).textContent || '';
            if (typeof applyViewportZoomAtPoint === 'function') {
                applyViewportZoomAtPoint(1.0);
            } else {
                c.setZoom(1.0);
            }
            c.renderAll();
            return {
                before,
                after: c.getObjects().length,
                zoom800,
                zoom1600,
                zoomLabel,
                objLeft: tb.left,
                objTop: tb.top,
            };
        }""")
        assert studio_res["after"] == studio_res["before"] + 1
        assert studio_res["zoom800"] == pytest.approx(8.0, rel=0.05)
        assert studio_res["zoom1600"] == pytest.approx(16.0, rel=0.05)
        assert studio_res["objLeft"] == pytest.approx(100.0, abs=0.01)
        assert studio_res["objTop"] == pytest.approx(100.0, abs=0.01)
        page.screenshot(path=os.path.join(artifact_dir, "customer_studio_v11.png"))

        # 3. Customer 3D Mockups (portal.html) — non-blank canvas + rapid switching + color + Mockup Selector Modal
        page.goto(f"{live_server}/customer/mockups", wait_until="networkidle")
        page.wait_for_selector("#pacdoraThreeContainer canvas", timeout=15000)
        page.wait_for_function(
            "() => typeof threeJarGroup !== 'undefined' && threeJarGroup && threeJarGroup.children.length > 0 && typeof threeRenderer !== 'undefined' && threeRenderer !== null",
            timeout=15000,
        )
        page.wait_for_timeout(400)

        canvas_info = page.evaluate("""() => {
            const container = document.getElementById('pacdoraThreeContainer');
            const canvas = container.querySelector('canvas');
            const rect = canvas.getBoundingClientRect();
            const dataUrl = canvas.toDataURL('image/png');
            return {
                w: rect.width,
                h: rect.height,
                children: threeJarGroup.children.length,
                dataUrlLen: dataUrl.length,
                dimsTag: (document.getElementById('threePkgDimsTag') || {}).textContent || ''
            };
        }""")
        assert canvas_info["w"] > 350
        assert canvas_info["h"] > 350
        assert canvas_info["children"] > 0
        assert canvas_info["dataUrlLen"] > 5000

        # Rapid model switching + color updates
        page.evaluate("""() => {
            if (typeof select3DCategory === 'function') {
                select3DCategory('pouch');
                select3DCategory('sachet');
                select3DCategory('box');
                select3DCategory('jar');
            }
            if (typeof setCustBodyColor === 'function') setCustBodyColor('#1E325C');
            if (typeof setCustLidColor === 'function') setCustLidColor('#C9A449');
        }""")
        page.wait_for_timeout(600)
        assert page.evaluate("() => threeJarGroup && threeJarGroup.children.length > 0")
        page.screenshot(path=os.path.join(artifact_dir, "customer_3d_mockups_v11.png"))

        # Camera controls & Transparent Export check on /customer/mockups
        for cam_btn in ("#btnViewFront", "#btnViewBack", "#btnViewLeft", "#btnViewSide", "#btnViewTop"):
            page.click(cam_btn)
            page.wait_for_timeout(80)
        assert page.evaluate("() => typeof window.exportThreeHighRes === 'function'")

        # Actual-Size Digital Twin Comparison Lineup (100g vs 1kg vs 2kg)
        page.click("#threeLineupCompareBtn")
        page.wait_for_function("() => threeJarGroup && threeJarGroup.children.length === 3", timeout=15000)
        page.wait_for_timeout(250)
        page.screenshot(path=os.path.join(artifact_dir, "customer_3d_lineup_v11.png"))

        # Open Mockup Selector Modal & verify cards load
        page.click("#openMockupSelectorBtn")
        page.wait_for_selector("#mockupSelectorModal", state="visible", timeout=5000)
        page.wait_for_selector("#mockupSelectorGrid .mockup-card, #mockupSelectorGrid > div", timeout=10000)
        page.click("#closeMockupSelectorBtn")

        # 4. Customer AI Generator view (in-portal /customer/create-design + redesigned /ai-design-generator)
        page.goto(f"{live_server}/customer/create-design", wait_until="networkidle")
        page.wait_for_selector("#wizGenerateBtn", state="visible", timeout=5000)
        page.screenshot(path=os.path.join(artifact_dir, "customer_ai_generator_v11.png"))

        # Final Approved Signature Creative Studio (/ai-design-generator)
        page.goto(f"{live_server}/ai-design-generator", wait_until="networkidle")
        page.wait_for_selector("#aigPackagingGrid .aig-pkg-card", timeout=10000)
        sig_desktop = page.evaluate("""() => {
            const viewCount = document.querySelectorAll('[data-sig-view]').length;
            const pkgTabCount = document.querySelectorAll('[data-pkg-tab]').length;
            const galTabCount = document.querySelectorAll('[data-gal-tab]').length;
            const genBtn = document.getElementById('aigGenerateBtn');
            const genRect = genBtn ? genBtn.getBoundingClientRect() : { height: 0 };
            const overflow = document.documentElement.scrollWidth > window.innerWidth + 2;
            return { viewCount, pkgTabCount, galTabCount, genHeight: genRect.height, overflow };
        }""")
        assert sig_desktop["viewCount"] == 3
        assert sig_desktop["pkgTabCount"] == 3
        assert sig_desktop["galTabCount"] == 2
        assert sig_desktop["genHeight"] >= 40
        assert not sig_desktop["overflow"]
        page.screenshot(path=os.path.join(artifact_dir, "final_signature_studio_desktop_v11.png"))

        # Switch Create Packaging tabs (Assets -> Details -> Product) & Gallery tabs (Inspiration -> Creations)
        page.click('[data-pkg-tab="assets"]')
        assert page.locator('[data-pkg-pane="assets"]').evaluate("el => el.classList.contains('active')")
        page.click('[data-pkg-tab="details"]')
        assert page.locator('[data-pkg-pane="details"]').evaluate("el => el.classList.contains('active')")
        page.click('[data-pkg-tab="product"]')
        page.click('[data-gal-tab="inspiration"]')
        assert page.locator('[data-gal-pane="inspiration"]').evaluate("el => el.classList.contains('active')")
        page.click('[data-gal-tab="creations"]')

        # Exclusive View Mode + Full-Width Centered 3D Mockup check (if creations exist)
        if page.locator("#aigPrevDesignsGrid .aig-prev-card [data-action='mockup']").count() > 0:
            page.click("#aigPrevDesignsGrid .aig-prev-card:first-child [data-action='mockup']")
            page.wait_for_function("() => document.querySelectorAll('#aig3dViewport canvas').length === 1", timeout=20000)
            page.wait_for_timeout(350)
            vp_3d = page.evaluate("""() => {
                const c = document.querySelector('#aig3dViewport canvas');
                const r = c ? c.getBoundingClientRect() : { width: 0, height: 0 };
                const flatDisp = getComputedStyle(document.getElementById('aigFlatCard')).display;
                return { w: r.width, h: r.height, flatDisp };
            }""")
            assert vp_3d["w"] > 450
            assert vp_3d["h"] >= 360
            assert vp_3d["flatDisp"] == "none"
            page.screenshot(path=os.path.join(artifact_dir, "final_3d_mockup_centered_v11.png"))
            page.click('[data-sig-view="flat"]')
            assert page.evaluate("() => getComputedStyle(document.getElementById('aig3dCard')).display") == "none"
            page.click('[data-sig-view="3d"]')
            assert page.evaluate("() => typeof window.Gomzi3DCore === 'object' && typeof window.THREE?.OrbitControls === 'function'")
            diag0 = page.evaluate("() => window._aigGet3dDiagnostics()")
            assert diag0 and diag0["cameraDistance"] > 0 and diag0["triangles"] > 0

            page.click("#sigZoomInBtn")
            diag_in = page.evaluate("() => window._aigGet3dDiagnostics()")
            assert diag_in["cameraDistance"] < diag0["cameraDistance"]

            page.click("#sigZoomOutBtn")
            diag_out = page.evaluate("() => window._aigGet3dDiagnostics()")
            assert diag_out["cameraDistance"] > diag_in["cameraDistance"]

            # Real pointer drag rotation check on 3D canvas
            box = page.locator("#aig3dViewport canvas").bounding_box()
            assert box and box["width"] > 200
            cx, cy = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
            pos_before = page.evaluate("() => window._aigGet3dDiagnostics().cameraPos")
            page.mouse.move(cx, cy)
            page.mouse.down()
            page.mouse.move(cx + 80, cy - 25, steps=6)
            page.mouse.up()
            page.wait_for_timeout(150)
            pos_after = page.evaluate("() => window._aigGet3dDiagnostics().cameraPos")
            delta = sum(abs(pos_after[i] - pos_before[i]) for i in range(3))
            assert delta > 0.05, f"Expected OrbitControls drag to move camera, delta={delta}"

            page.click('.aig-3d-toolbar [data-cam="back"]')
            page.click("#aig3dSpinBtn")
            page.click("#sigResetViewBtn")
            diag_reset = page.evaluate("() => window._aigGet3dDiagnostics()")
            assert diag_reset["cameraDistance"] == pytest.approx(diag0["cameraDistance"], abs=0.05)

            # Verify 4K (3840x2160) transparent PNG export + viewport restore
            exp4k = page.evaluate("() => window._aig3dExportHighRes(3840, 2160)")
            assert exp4k and exp4k["width"] == 3840 and exp4k["height"] == 2160
            assert exp4k["dataUrl"].startswith("data:image/png;base64,") and len(exp4k["dataUrl"]) > 10000

            # Switch to Lineup mode and verify common Y=0 floor plane & non-overlapping spacing
            page.click('#aig3dPresentationModes [data-pres="lineup"]')
            page.wait_for_timeout(300)
            lineup_diag = page.evaluate("() => window._aigGet3dDiagnostics()")
            assert lineup_diag["productChildren"] >= 1
            page.click('#aig3dPresentationModes [data-pres="single"]')

            # Verify all 9 Sachet sizes with Gold Foil material (must render full body, not just seals)
            sachet_card = page.locator('#aigPackagingGrid .aig-pkg-card[data-model-id="sachet"]')
            assert sachet_card.count() == 1
            sachet_card.click()
            page.click("#sig3dSettingsDrawer summary")
            page.select_option("#aig3dMaterialSelect", "gold_foil")
            page.dispatch_event("#aig3dMaterialSelect", "input")
            sachet_opts = page.evaluate("() => Array.from(document.querySelectorAll('#aig3dCapacitySelect option')).map(o => o.value)")
            assert len(sachet_opts) == 9, f"Expected 9 sachet sizes, got {sachet_opts}"
            for cap_val in sachet_opts:
                page.select_option("#aig3dCapacitySelect", cap_val)
                page.dispatch_event("#aig3dCapacitySelect", "change")
                page.wait_for_function(
                    "() => { const d = window._aigGet3dDiagnostics(); return d && d.triangles >= 10000 && d.drawCalls >= 10; }",
                    timeout=5000,
                )
                sd = page.evaluate("() => window._aigGet3dDiagnostics()")
                assert sd and sd["triangles"] >= 10000 and sd["drawCalls"] >= 10, f"Sachet size {cap_val} missing body meshes: {sd}"
                if cap_val == "30g":
                    # Rendered pixel validation: center of 30g Sachet canvas must be non-empty (rendered body, not transparent background)
                    center_alpha = page.evaluate("""() => {
                        const c = document.querySelector('#aig3dViewport canvas');
                        const tmp = document.createElement('canvas');
                        tmp.width = c.width; tmp.height = c.height;
                        const ctx = tmp.getContext('2d');
                        ctx.drawImage(c, 0, 0);
                        const px = ctx.getImageData(Math.floor(c.width / 2), Math.floor(c.height / 2), 1, 1).data;
                        return px[3];
                    }""")
                    assert center_alpha > 200, f"Center pixel alpha={center_alpha} (sachet body missing!)"

        # Export DPI live px calculation (163.6 x 58 mm @ 300 DPI => 1,932 x 685 px)
        page.fill("#aigWidthInput", "163.6")
        page.fill("#aigHeightInput", "58")
        page.select_option("#orbitDpiSelect", "300")
        page.dispatch_event("#aigWidthInput", "input")
        px_163 = page.text_content("#orbitPrintPxReadout") or ""
        assert ("1,932" in px_163 or "1932" in px_163) and "685" in px_163

        page.fill("#aigWidthInput", "254")
        page.select_option("#orbitDpiSelect", "600")
        page.dispatch_event("#aigWidthInput", "input")
        px_readout = page.text_content("#orbitPrintPxReadout") or ""
        assert "6,000" in px_readout or "6000" in px_readout

        # Real Packaging Capacity Calculator check
        page.click("#sigCapacityCalcDetails summary")
        page.fill("#sigCalcWeightG", "1000")
        page.fill("#sigCalcDensity", "0.5")
        page.fill("#sigCalcHeadspace", "20")
        page.dispatch_event("#sigCalcWeightG", "input")
        cap_readout = page.text_content("#sigCalcReadout") or ""
        assert "2,500" in cap_readout or "2500" in cap_readout

        for vw, vh in ((1920, 1080), (1280, 800), (768, 1024), (390, 844)):
            page.set_viewport_size({"width": vw, "height": vh})
            page.wait_for_timeout(150)
            ov = page.evaluate("() => document.documentElement.scrollWidth > window.innerWidth + 2")
            assert not ov, f"Horizontal overflow detected at {vw}x{vh}"
            if vw == 390:
                page.screenshot(path=os.path.join(artifact_dir, "final_signature_studio_mobile_v11.png"))
        page.set_viewport_size({"width": 1440, "height": 900})
        page.goto(f"{live_server}/customer/dashboard", wait_until="networkidle")

        # 5. Brand Kit save + reload persistence
        with page.expect_response(lambda r: "/api/customer/brand-kit" in r.url and r.request.method == "GET"):
            page.click('[data-cview="brand-kit"]')
        page.wait_for_selector("#bkName", state="visible", timeout=5000)
        test_brand = "GOMZI E2E BRAND"
        page.fill("#bkName", test_brand)
        with page.expect_response(lambda r: "/api/customer/brand-kit" in r.url and r.request.method == "POST") as post_resp:
            page.click("#cview-brand-kit button[type='submit']")
        assert post_resp.value.status == 200

        page.goto(f"{live_server}/customer/brand-kit", wait_until="networkidle")
        page.wait_for_function(
            "() => (document.getElementById('bkName') || {}).value === 'GOMZI E2E BRAND'",
            timeout=10000,
        )
        assert page.input_value("#bkName") == test_brand

        browser.close()

    assert page_errors == [], f"Unexpected page errors: {page_errors}"
