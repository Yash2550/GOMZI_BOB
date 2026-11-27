"""End-to-end Playwright verification for Collapsible Navigation Sidebar."""

import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
VENV_PYTHON = ROOT / "venv" / "Scripts" / "python.exe"
SHOT_EXPANDED = ROOT / "docs" / "screenshots" / "sidebar_expanded_1366x768.png"
SHOT_HIDDEN = ROOT / "docs" / "screenshots" / "sidebar_hidden_1366x768.png"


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
    SHOT_EXPANDED.parent.mkdir(parents=True, exist_ok=True)
    port = 5080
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
    total = 7
    try:
        wait_for_server(f"http://127.0.0.1:{port}/")

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1366, "height": 768})
            page_errors = []
            page.on("pageerror", lambda err: page_errors.append(str(err)))

            page.goto(f"http://127.0.0.1:{port}/", wait_until="domcontentloaded", timeout=30000)
            page.wait_for_function("() => typeof canvaCanvas !== 'undefined' && typeof threeCamera !== 'undefined'", timeout=20000)

            # 1. Initial expanded state at 1366x768
            btn = page.locator("#topSidebarToggleBtn")
            assert btn.is_visible()
            assert btn.get_attribute("aria-label") == "Hide Sidebar"
            assert btn.get_attribute("aria-expanded") == "true"
            sb_box = page.locator("#mainAppSidebar").bounding_box()
            ws_box = page.locator(".app-workspace-col").bounding_box()
            assert sb_box and sb_box["width"] >= 180, f"Sidebar width unexpected: {sb_box}"
            assert ws_box and ws_box["x"] >= 180
            page.screenshot(path=str(SHOT_EXPANDED))
            passed += 1
            print(f"[PASS 1/7] 1366x768 expanded sidebar verified (sb_w={sb_box['width']})")

            # Create a rectangle + select it to verify state preservation across toggle
            page.evaluate("""() => {
                const r = new fabric.Rect({ left: 100, top: 100, width: 120, height: 80, fill: '#788D43' });
                canvaCanvas.add(r);
                canvaCanvas.setActiveObject(r);
                canvaCanvas.setZoom(0.75);
                canvaCanvas.renderAll();
            }""")

            # 2. Click hamburger -> completely hide sidebar + expand workspace + localStorage saved
            btn.click()
            page.wait_for_timeout(320)
            sb_hidden_box = page.locator("#mainAppSidebar").bounding_box()
            ws_hidden_box = page.locator(".app-workspace-col").bounding_box()
            assert sb_hidden_box["width"] == 0, f"Sidebar left a gap: {sb_hidden_box}"
            assert ws_hidden_box["x"] == 0 and ws_hidden_box["width"] == 1366, f"Workspace did not expand: {ws_hidden_box}"
            assert btn.is_visible()
            assert btn.get_attribute("aria-label") == "Show Sidebar"
            assert btn.get_attribute("aria-expanded") == "false"
            assert page.evaluate("() => localStorage.getItem('gomzi_sidebar_hidden')") == "true"
            overflow = page.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth")
            assert overflow, "Horizontal overflow detected when sidebar hidden"
            page.screenshot(path=str(SHOT_HIDDEN))
            passed += 1
            print(f"[PASS 2/7] 1366x768 hidden sidebar: 0px gap, full 1366px workspace, localStorage='true'")

            # 3. Verify zoom & active selection preserved
            preserved = page.evaluate("() => ({ zoom: canvaCanvas.getZoom(), hasActive: !!canvaCanvas.getActiveObject() })")
            assert abs(preserved["zoom"] - 0.75) < 0.01 and preserved["hasActive"], f"State lost: {preserved}"
            passed += 1
            print(f"[PASS 3/7] Fabric.js zoom & active selection preserved: {preserved}")

            # 4. Reload restores hidden state, then clicking restores sidebar
            page.reload(wait_until="domcontentloaded")
            page.wait_for_function("() => typeof canvaCanvas !== 'undefined'", timeout=15000)
            assert page.locator("#mainAppSidebar").bounding_box()["width"] == 0
            page.locator("#topSidebarToggleBtn").click()
            page.wait_for_timeout(320)
            assert page.locator("#mainAppSidebar").bounding_box()["width"] >= 180
            assert page.evaluate("() => localStorage.getItem('gomzi_sidebar_hidden')") == "false"
            passed += 1
            print("[PASS 4/7] localStorage persistence & restore verified")

            # 5. Test at 1920x1080
            page.set_viewport_size({"width": 1920, "height": 1080})
            page.wait_for_timeout(200)
            page.locator("#topSidebarToggleBtn").click()
            page.wait_for_timeout(320)
            ws_1920 = page.locator(".app-workspace-col").bounding_box()
            assert ws_1920["width"] == 1920, f"1920x1080 workspace width mismatch: {ws_1920}"
            passed += 1
            print("[PASS 5/7] 1920x1080 hidden sidebar expands workspace to 1920px")

            # 6. Small screen overlay drawer + backdrop click-outside-to-close
            page.set_viewport_size({"width": 900, "height": 700})
            page.wait_for_timeout(150)
            page.locator("#topSidebarToggleBtn").click()
            page.wait_for_timeout(320)
            assert page.locator("#sidebarBackdrop").evaluate("el => el.classList.contains('active')")
            page.locator("#sidebarBackdrop").click(position={"x": 600, "y": 300})
            page.wait_for_timeout(320)
            assert page.locator("#mainAppSidebar").bounding_box()["width"] == 0
            passed += 1
            print("[PASS 6/7] Small screen overlay drawer + backdrop click-to-close verified")

            # 7. Zero uncaught JS errors
            assert len(page_errors) == 0, f"Page errors: {page_errors}"
            passed += 1
            print("[PASS 7/7] Zero uncaught JS page errors")

            browser.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()

    print(f"\nSUMMARY: {passed}/{total} Collapsible Sidebar E2E checks PASSED")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
