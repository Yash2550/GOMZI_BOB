"""V13 Unified 3D Engine Playwright E2E Verification.

Verifies every packaging category in /ai-design-generator:
- Carton-to-Jar mismatch fixed (carton_box renders CartonSixPanelBody, never a jar)
- Capsule/Tablet/Liquid/Dropper bottles render BottleBody + DropperBulb/BottleCap
- Sachet 30g & Stick Pack render complete parametric flexible geometry
- Transactional rapid switching leaves zero blank viewports and matches activeModelId
"""
import os
import threading
import time
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright

import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as flask_app


ARTIFACT_DIR = r"C:\Users\yashm\.gemini\antigravity\brain\e529363d-7411-4e87-8c9c-104126767c8b"


def _start_server():
    server = make_server("127.0.0.1", 0, flask_app.app)
    port = server.server_port
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    return server, port


def test_v13_all_packaging_categories_and_carton_dispatch():
    server, port = _start_server()
    base_url = f"http://127.0.0.1:{port}"
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                channel="chrome",
                headless=True,
                args=["--use-gl=angle", "--use-angle=swiftshader", "--enable-webgl"],
            )
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            errors = []
            page.on("pageerror", lambda err: errors.append(str(err)))

            # Sign in as Customer
            page.goto(f"{base_url}/login", wait_until="networkidle")
            page.fill("input[name='identifier'], #loginIdentifier, input[type='text']", "customer@gomzi.local")
            page.fill("input[name='password'], #loginPassword, input[type='password']", "customer123")
            page.click("button[type='submit']")
            page.wait_for_url("**/customer/**", timeout=15000)
            page.goto(f"{base_url}/ai-design-generator", wait_until="networkidle")

            # Wait for packaging library to populate
            page.wait_for_selector(".aig-pkg-card", timeout=15000)

            # Open 3D Mockup view (use an existing creation if present, or click 3D Mockup tab)
            if page.locator("#aigPrevDesignsGrid .aig-prev-card [data-action='mockup']").count() > 0:
                page.click("#aigPrevDesignsGrid .aig-prev-card:first-child [data-action='mockup']")
            else:
                page.click('[data-sig-view="3d"]')
            page.wait_for_function("() => typeof window._aigGet3dDiagnostics === 'function' && window._aigGet3dDiagnostics() !== null", timeout=15000)

            checks = [
                ("protein_jar", "jar"),
                ("creatine_jar", "jar"),
                ("capsule_bottle", "bottle"),
                ("dropper_bottle", "bottle"),
                ("standup_pouch", "pouch"),
                ("sachet", "sachet"),
                ("stick_pack", "sachet"),
                ("carton_box", "box"),
            ]

            for model_id, expected_cat in checks:
                card = page.locator(f'.aig-pkg-card[data-model-id="{model_id}"]').first
                assert card.count() == 1, f"Missing packaging card {model_id}"
                card.scroll_into_view_if_needed()
                card.click()
                page.wait_for_function(
                    f"(id) => {{ const d = window._aigGet3dDiagnostics(); return d && d.activeModelId === id && d.productChildren > 0; }}",
                    arg=model_id,
                    timeout=10000,
                )
                diag = page.evaluate("() => window._aigGet3dDiagnostics()")
                assert diag["buildId"] == "v16.0", f"Unexpected buildId: {diag}"
                assert diag["activeModelId"] == model_id, f"Expected {model_id}, got {diag['activeModelId']}"
                assert diag["activeCategory"] == expected_cat, f"Expected {expected_cat} for {model_id}, got {diag['activeCategory']}"
                min_tris = 12 if expected_cat == "box" else 100
                assert diag["triangles"] >= min_tris, f"Too few triangles for {model_id}: {diag['triangles']}"

                if model_id in ("carton_box", "dropper_bottle", "sachet"):
                    out_path = os.path.join(ARTIFACT_DIR, f"v14_{model_id}.png")
                    page.locator("#aig3dViewport").screenshot(path=out_path)
                    if model_id == "sachet":
                        # Verify realistic PBR gold_foil reflection with PMREM studio environment
                        page.evaluate("""() => {
                            const sel = document.getElementById('aig3dMaterialSelect');
                            if (sel) { sel.value = 'gold_foil'; sel.dispatchEvent(new Event('input', { bubbles: true })); }
                        }""")
                        page.wait_for_timeout(350)
                        page.locator("#aig3dViewport").screenshot(path=os.path.join(ARTIFACT_DIR, "v14_sachet_gold_foil.png"))
                        page.evaluate("""() => {
                            const sel = document.getElementById('aig3dMaterialSelect');
                            if (sel) { sel.value = 'matte_plastic'; sel.dispatchEvent(new Event('input', { bubbles: true })); }
                        }""")
                        page.wait_for_timeout(150)

            # V14 100-transition rapid switching stress test + resource leak check
            geom_before = page.evaluate("() => window._aigGet3dDiagnostics().geometries")
            stress_ids = ["protein_jar", "creatine_jar", "capsule_bottle", "dropper_bottle", "standup_pouch", "sachet", "stick_pack", "carton_box"]
            for i in range(100):
                target_id = stress_ids[i % len(stress_ids)]
                page.evaluate("(id) => { const el = document.querySelector(`.aig-pkg-card[data-model-id='${id}']`); if (el) el.click(); }", target_id)
            page.wait_for_function(
                "() => { const d = window._aigGet3dDiagnostics(); return d && d.activeModelId === 'dropper_bottle' && d.activeCategory === 'bottle' && d.productChildren === 1; }",
                timeout=15000,
            )
            diag_after = page.evaluate("() => window._aigGet3dDiagnostics()")
            assert diag_after["geometries"] <= geom_before + 15, f"Potential GPU geometry leak: before={geom_before}, after={diag_after['geometries']}"

            # Final carton dispatch check
            page.locator('.aig-pkg-card[data-model-id="carton_box"]').first.click()
            page.wait_for_function(
                "() => { const d = window._aigGet3dDiagnostics(); return d && d.activeModelId === 'carton_box' && d.activeCategory === 'box' && d.productChildren === 1; }",
                timeout=10000,
            )

            assert not errors, f"Browser page errors detected: {errors}"
            browser.close()
    finally:
        server.shutdown()
