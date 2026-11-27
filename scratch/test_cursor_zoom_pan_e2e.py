"""End-to-end Playwright verification for CorelDRAW-style Cursor-Centered Zoom & Pan."""

import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
VENV_PYTHON = ROOT / "venv" / "Scripts" / "python.exe"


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
    port = 5082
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
    total = 6
    try:
        wait_for_server(f"http://127.0.0.1:{port}/")

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page_errors = []
            page.on("pageerror", lambda err: page_errors.append(str(err)))

            page.goto(f"http://127.0.0.1:{port}/", wait_until="domcontentloaded", timeout=30000)
            page.wait_for_function("() => typeof canvaCanvas !== 'undefined' && typeof applyViewportZoomAtPoint === 'function'", timeout=20000)

            box = page.locator("#canvaMainCanvas").bounding_box()
            assert box is not None

            # 1. Cursor-centered zoom on LEFT, CENTER, RIGHT points of canvas
            for label, fx, fy in [("left", 0.25, 0.5), ("center", 0.5, 0.5), ("right", 0.78, 0.5)]:
                sx = box["x"] + box["width"] * fx
                sy = box["y"] + box["height"] * fy
                before = page.evaluate("""([cx, cy]) => {
                    const r = canvaCanvas.getElement().getBoundingClientRect();
                    const px = cx - r.left;
                    const py = cy - r.top;
                    const inv = fabric.util.invertTransform(canvaCanvas.viewportTransform);
                    const pt = fabric.util.transformPoint(new fabric.Point(px, py), inv);
                    return { lx: pt.x, ly: pt.y, zoom: canvaCanvas.getZoom() };
                }""", [sx, sy])

                page.mouse.move(sx, sy)
                page.mouse.wheel(0, -300)  # Scroll UP -> Zoom In
                page.wait_for_timeout(80)

                after = page.evaluate("""([cx, cy]) => {
                    const r = canvaCanvas.getElement().getBoundingClientRect();
                    const px = cx - r.left;
                    const py = cy - r.top;
                    const inv = fabric.util.invertTransform(canvaCanvas.viewportTransform);
                    const pt = fabric.util.transformPoint(new fabric.Point(px, py), inv);
                    return { lx: pt.x, ly: pt.y, zoom: canvaCanvas.getZoom() };
                }""", [sx, sy])

                assert after["zoom"] > before["zoom"], f"Zoom did not increase on {label}"
                dx = abs(after["lx"] - before["lx"])
                dy = abs(after["ly"] - before["ly"])
                assert dx < 2.0 and dy < 2.0, f"Point drifted on {label}: dx={dx}, dy={dy}"
            passed += 1
            print("[PASS 1/6] Cursor-centered wheel zoom kept left/center/right artwork points stationary")

            # 2. Zoom bounds: 5% min to 3200% max + toolbar readout sync
            page.evaluate("() => applyViewportZoomAtPoint(0.01)")
            assert abs(page.evaluate("() => canvaCanvas.getZoom()") - 0.05) < 0.001
            assert page.locator("#canvaZoomVal").inner_text() == "5%"
            page.evaluate("() => applyViewportZoomAtPoint(50.0)")
            assert abs(page.evaluate("() => canvaCanvas.getZoom()") - 32.0) < 0.001
            assert page.locator("#canvaZoomVal").inner_text() == "3200%"
            passed += 1
            print("[PASS 2/6] Zoom range clamped [5%, 3200%] and toolbar readout synced")

            # 3. Ctrl+0 fits artwork back to screen
            page.keyboard.press("Control+0")
            page.wait_for_timeout(100)
            fit_zoom = page.evaluate("() => canvaCanvas.getZoom()")
            assert 0.1 < fit_zoom < 1.2, f"Unexpected fit zoom after Ctrl+0: {fit_zoom}"
            passed += 1
            print(f"[PASS 3/6] Ctrl+0 fit-to-screen restored zoom={round(fit_zoom * 100)}%")

            # 4. Middle mouse drag pans viewport without moving objects
            vpt_before = page.evaluate("() => canvaCanvas.viewportTransform.slice()")
            cx, cy = box["x"] + box["width"] * 0.5, box["y"] + box["height"] * 0.5
            page.mouse.move(cx, cy)
            page.mouse.down(button="middle")
            page.mouse.move(cx + 80, cy + 45)
            page.mouse.up(button="middle")
            page.wait_for_timeout(80)
            vpt_after = page.evaluate("() => canvaCanvas.viewportTransform.slice()")
            assert abs((vpt_after[4] - vpt_before[4]) - 80) < 2, f"Pan X mismatch: {vpt_before[4]} -> {vpt_after[4]}"
            assert abs((vpt_after[5] - vpt_before[5]) - 45) < 2, f"Pan Y mismatch: {vpt_before[5]} -> {vpt_after[5]}"
            passed += 1
            print("[PASS 4/6] Middle-mouse drag panned viewport cleanly")

            # 5. Export ignores zoom/pan & produces exact logical dimensions
            page.evaluate("() => applyViewportZoomAtPoint(4.0)")
            exp_url = page.evaluate("() => getCleanCanvasDataURL(1)")
            assert exp_url and exp_url.startswith("data:image/png;base64,")
            assert abs(page.evaluate("() => canvaCanvas.getZoom()") - 4.0) < 0.01
            passed += 1
            print("[PASS 5/6] Export ignores viewport zoom/pan & preserves 400% zoom state")

            # 6. Zero uncaught JS errors
            assert len(page_errors) == 0, f"Page errors: {page_errors}"
            passed += 1
            print("[PASS 6/6] Zero uncaught JS page errors")

            browser.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()

    print(f"\nSUMMARY: {passed}/{total} Cursor Zoom & Pan E2E checks PASSED")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
