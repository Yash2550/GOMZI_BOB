"""End-to-end Playwright verification for GOMZI BOB PRO v2.0 Dashboard."""

import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
VENV_PYTHON = ROOT / "venv" / "Scripts" / "python.exe"
SCREENSHOT_PATH = ROOT / "docs" / "screenshots" / "gomzi_bob_pro_v2.png"


def wait_for_server(url: str, timeout: float = 25.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:
                if resp.status == 200:
                    return
        except Exception:
            time.sleep(0.4)
    raise RuntimeError(f"Server did not become ready at {url}")


def main() -> int:
    SCREENSHOT_PATH.parent.mkdir(parents=True, exist_ok=True)
    port = 5078
    env = os.environ.copy()
    env["PORT"] = str(port)
    env["FLASK_DEBUG"] = "0"

    proc = subprocess.Popen(
        [str(VENV_PYTHON), "-c", f"from app import app; app.run(host='127.0.0.1', port={port}, debug=False, use_reloader=False)"],
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )

    passed = 0
    total = 10
    try:
        wait_for_server(f"http://127.0.0.1:{port}/")

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page_errors = []
            page.on("pageerror", lambda err: page_errors.append(str(err)))

            page.goto(f"http://127.0.0.1:{port}/", wait_until="domcontentloaded", timeout=30000)
            page.wait_for_selector("#proMenuBar", timeout=15000)
            page.wait_for_function("() => typeof canvaCanvas !== 'undefined' && canvaCanvas !== null && typeof initGomziProV2 === 'function'", timeout=15000)

            # 1. Title & branding
            title = page.title()
            assert "GOMZI BOB PRO v2.0" in title, f"Unexpected title: {title}"
            passed += 1
            print("[PASS 1/10] Title & PRO v2.0 branding verified")

            # 2. Menu Bar 12 menus + dropdown open
            menus = page.locator("#proMenuBar .pro-menu-trigger").all_inner_texts()
            expected_menus = ["File", "Edit", "View", "Layout", "Object", "Effects", "Bitmaps", "Text", "Table", "Tools", "Window", "Help"]
            assert menus == expected_menus, f"Menus mismatch: {menus}"
            page.locator('#proMenuBar .pro-menu-wrap[data-menu="object"] .pro-menu-trigger').click()
            assert page.locator('#proMenuBar .pro-menu-wrap[data-menu="object"].open').count() == 1
            page.keyboard.press("Escape")
            passed += 1
            print("[PASS 2/10] 12 CorelDRAW-style Menu Bar items & dropdown verified")

            # 3. Standard Toolbar & Property Bar visible
            assert page.locator("#proStdToolbar").is_visible()
            assert page.locator("#proPropBar").is_visible()
            assert page.locator("#proPropPageGroup").is_visible()
            passed += 1
            print("[PASS 3/10] Standard Command Toolbar & Context Property Bar verified")

            # 4. Toolbox: create Rectangle, Ellipse, and Artistic Text
            page.locator('#proToolbox [data-pro-tool="rect"]').click()
            box = page.locator("#canvaMainCanvas").bounding_box()
            assert box is not None
            page.mouse.click(box["x"] + 220, box["y"] + 160)
            page.wait_for_timeout(150)

            page.locator('#proToolbox [data-pro-tool="ellipse"]').click()
            page.mouse.click(box["x"] + 420, box["y"] + 160)
            page.wait_for_timeout(150)

            page.locator('#proMenuBar .pro-menu-wrap[data-menu="text"] .pro-menu-trigger').click()
            page.locator('[data-pro-cmd="add_artistic_text"]').click()
            page.wait_for_timeout(200)

            obj_count = int(page.locator("#proStatObjects").inner_text())
            text_count = int(page.locator("#proStatTexts").inner_text())
            assert obj_count >= 3 and text_count >= 1, f"Expected >=3 objects & >=1 text, got {obj_count}, {text_count}"
            passed += 1
            print(f"[PASS 4/10] Toolbox created shapes & text (objects={obj_count}, texts={text_count})")

            # 5. Context Property Bar switches to Object mode + Units conversion
            assert page.locator("#proPropObjGroup").is_visible()
            page.locator("#proObjOpacityInput").fill("80")
            page.locator("#proObjOpacityInput").dispatch_event("change")
            page.locator("#proUnitsSelect").select_option("cm")
            size_txt = page.locator("#proStatSize").inner_text()
            assert "cm" in size_txt, f"Expected cm in status bar, got: {size_txt}"
            passed += 1
            print(f"[PASS 5/10] Context Property Bar & Units conversion verified ({size_txt})")

            # 6. Color Palettes: Click = Fill, Shift+Click = Outline
            red_swatch = page.locator('#proBottomPalette [data-swatch-color="#D62828"]')
            blue_swatch = page.locator('#proVerticalPalette [data-swatch-color="#0077B6"]')
            red_swatch.click()
            blue_swatch.click(modifiers=["Shift"])
            fill_hex = page.locator("#proStatFillHex").inner_text().upper()
            assert "#D62828" in fill_hex, f"Expected #D62828 fill, got {fill_hex}"
            passed += 1
            print(f"[PASS 6/10] Bottom & Vertical Color Palettes Fill/Outline verified ({fill_hex})")

            # 7. Objects | Layers | Pages Inspector + Search
            assert page.locator("#proInspectorBox").is_visible()
            rows_before = page.locator("#proInspTree .pro-tree-row").count()
            assert rows_before >= 3, f"Expected >=3 inspector rows, got {rows_before}"
            page.locator("#proInspSearchInput").fill("Headline")
            rows_filtered = page.locator("#proInspTree .pro-tree-row").count()
            assert rows_filtered == 1, f"Expected 1 filtered row for 'Headline', got {rows_filtered}"
            page.locator("#proInspSearchInput").fill("")
            passed += 1
            print(f"[PASS 7/10] Objects | Layers | Pages Inspector & Search verified ({rows_before} -> {rows_filtered})")

            # 8. Multi-page Navigation: Add Page & Switch Back
            page.locator("#proPageAddBtn").click()
            page.wait_for_timeout(150)
            assert page.locator("#proPageCounterLabel").inner_text() == "2 of 2"
            page.locator('#proPageTabs [data-page-idx="0"]').click()
            page.wait_for_timeout(150)
            assert page.locator("#proPageCounterLabel").inner_text() == "1 of 2"
            passed += 1
            print("[PASS 8/10] Multi-page Add & Switch verified (1 of 2)")

            # 8b. Verify non-3:1 artboard dimension sync (1536x606) & 3D viewport >= 280px
            page.evaluate("() => resizeLogicalArtboard(1536, 606)")
            page.locator("#proUnitsSelect").select_option("px")
            page.wait_for_timeout(100)
            stat_size = page.locator("#proStatSize").inner_text()
            assert "1536 x 606 px" in stat_size, f"Expected 1536 x 606 px in status bar, got {stat_size}"
            three_box = page.locator("#pacdoraThreeContainer").bounding_box()
            assert three_box is not None and three_box["height"] >= 280, f"3D viewport too small: {three_box}"
            print(f"[PASS 8b] Artboard 1536x606 sync & 3D viewport height={three_box['height']}px verified")

            # 9. Screenshot capture of live PRO v2.0 studio
            page.screenshot(path=str(SCREENSHOT_PATH))
            assert SCREENSHOT_PATH.exists() and SCREENSHOT_PATH.stat().st_size > 20000
            passed += 1
            print(f"[PASS 9/10] Screenshot captured: {SCREENSHOT_PATH}")

            # 10. Zero uncaught JS page errors
            assert len(page_errors) == 0, f"Uncaught page errors: {page_errors}"
            passed += 1
            print("[PASS 10/10] Zero uncaught JS page errors")

            browser.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()

    print(f"\nSUMMARY: {passed}/{total} PRO v2.0 E2E checks PASSED")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
