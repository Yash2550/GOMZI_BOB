"""Playwright verification for Soft Lime Premium Button Styling."""

import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
VENV_PYTHON = ROOT / "venv" / "Scripts" / "python.exe"
SHOT_PATH = ROOT / "docs" / "screenshots" / "soft_lime_buttons.png"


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
    SHOT_PATH.parent.mkdir(parents=True, exist_ok=True)
    port = 5083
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
    total = 5
    try:
        wait_for_server(f"http://127.0.0.1:{port}/")

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1366, "height": 768})
            page_errors = []
            page.on("pageerror", lambda err: page_errors.append(str(err)))

            page.goto(f"http://127.0.0.1:{port}/", wait_until="domcontentloaded", timeout=30000)
            page.wait_for_selector("#canvaExportMenuBtn", timeout=15000)

            # 1. Verify Export button default & hover colors
            exp = page.locator("#canvaExportMenuBtn")
            def_styles = exp.evaluate("el => { const s = getComputedStyle(el); return { bg: s.backgroundColor, color: s.color, border: s.borderTopColor }; }")
            assert def_styles["bg"] == "rgb(227, 237, 198)", f"Export default bg mismatch: {def_styles}"
            assert def_styles["color"] == "rgb(52, 69, 28)", f"Export text color mismatch: {def_styles}"
            assert def_styles["border"] == "rgb(208, 223, 168)", f"Export border mismatch: {def_styles}"
            exp.hover()
            page.wait_for_timeout(200)
            hov_bg = exp.evaluate("el => getComputedStyle(el).backgroundColor")
            assert hov_bg == "rgb(213, 228, 172)", f"Export hover bg mismatch: {hov_bg}"
            passed += 1
            print(f"[PASS 1/5] Export button Soft Lime default & hover verified: {def_styles} -> {hov_bg}")

            # 2. Verify Export dropdown opens on click
            exp.click()
            page.wait_for_timeout(100)
            assert page.locator("#canvaExportDropdown").is_visible()
            exp.click()
            passed += 1
            print("[PASS 2/5] Export dropdown opens cleanly")

            # 3. Switch to Import drawer & verify Upload Full Label button
            page.locator('#studioToolRail .rail-btn[data-drawer="import"]').click()
            page.wait_for_timeout(150)
            up = page.locator("#btnUploadFullLabel")
            assert up.is_visible()
            up_styles = up.evaluate("el => { const s = getComputedStyle(el); return { bg: s.backgroundColor, color: s.color }; }")
            assert up_styles["bg"] == "rgb(227, 237, 198)" and up_styles["color"] == "rgb(52, 69, 28)", f"Upload button styles mismatch: {up_styles}"
            sub_col = page.locator("#btnUploadFullLabel .btn-soft-lime-sub").evaluate("el => getComputedStyle(el).color")
            assert sub_col == "rgb(100, 115, 75)", f"Secondary text mismatch: {sub_col}"
            page.screenshot(path=str(SHOT_PATH))
            passed += 1
            print(f"[PASS 3/5] Upload Full Label Soft Lime & secondary text (#64734B) verified")

            # 4. Verify disabled state colors (#EFF1E9 / #8C9581)
            up.evaluate("el => { el.disabled = true; }")
            page.wait_for_timeout(200)
            dis_styles = up.evaluate("el => { const s = getComputedStyle(el); const r = { bg: s.backgroundColor, color: s.color }; el.disabled = false; return r; }")
            assert dis_styles["bg"] == "rgb(239, 241, 233)" and dis_styles["color"] == "rgb(140, 149, 129)", f"Disabled styles mismatch: {dis_styles}"
            passed += 1
            print(f"[PASS 4/5] Disabled state colors verified: {dis_styles}")

            # 5. Zero uncaught JS errors
            assert len(page_errors) == 0, f"Page errors: {page_errors}"
            passed += 1
            print("[PASS 5/5] Zero uncaught JS page errors")

            browser.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()

    print(f"\nSUMMARY: {passed}/{total} Soft Lime Button checks PASSED")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
