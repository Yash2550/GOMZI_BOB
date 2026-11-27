"""End-to-end Playwright verification for Direct Inline OCR Text Editing."""

import base64
import io
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
VENV_PYTHON = ROOT / "venv" / "Scripts" / "python.exe"
SAMPLE_IMG = ROOT / "tests" / "fixtures" / "label_essential_whey.jpg"


def ensure_sample_image() -> Path:
    if SAMPLE_IMG.exists():
        return SAMPLE_IMG
    # Fallback to any png/jpg in static or docs
    for candidate in list((ROOT / "samples").glob("*.*")) + list((ROOT / "docs").glob("*.png")):
        if candidate.suffix.lower() in (".png", ".jpg", ".jpeg"):
            return candidate
    raise FileNotFoundError("No sample label image found")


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
    sample_path = ensure_sample_image()
    port = 5081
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
    total = 8
    try:
        wait_for_server(f"http://127.0.0.1:{port}/")

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page_errors = []
            page.on("dialog", lambda d: d.accept())
            page.on("pageerror", lambda err: page_errors.append(str(err)))

            page.goto(f"http://127.0.0.1:{port}/", wait_until="domcontentloaded", timeout=30000)
            page.wait_for_function("() => typeof canvaCanvas !== 'undefined' && typeof initOcrTextBoxesAndQuickEdit === 'function'", timeout=20000)

            # 1. Upload label -> auto OCR hotspots
            page.set_input_files("#inputUploadFullLabel", str(sample_path))
            page.wait_for_function("() => canvaCanvas.getObjects().some(o => o.assetType === 'full_label_artwork')", timeout=30000)
            page.wait_for_function("() => canvaCanvas.getObjects().some(o => o.isOcrHotspot)", timeout=120000)
            before_url = page.evaluate("() => getCleanCanvasDataURL(1)")
            passed += 1
            print("[PASS 1/8] Auto OCR detected hotspots on uploaded label")

            # 2. Single-click hotspot selects only (does NOT open popover or temp IText)
            hotspot_pt = page.evaluate("""() => {
                const h = canvaCanvas.getObjects().find(o => o.isOcrHotspot);
                const r = canvaCanvas.getElement().getBoundingClientRect();
                const vpt = canvaCanvas.viewportTransform || [1,0,0,1,0,0];
                return {
                    x: r.left + (h.left + h.width * 0.5) * vpt[0] + vpt[4],
                    y: r.top + (h.top + h.height * 0.5) * vpt[3] + vpt[5],
                    origText: h.ocrRegionMeta?.text || ''
                };
            }""")
            page.mouse.click(hotspot_pt["x"], hotspot_pt["y"])
            page.wait_for_timeout(150)
            assert not page.is_visible("#quickEditTextPopover"), "Single click should NOT open popover"
            assert not page.evaluate("() => canvaCanvas.getObjects().some(o => o.isTempInlineEdit)")
            passed += 1
            print("[PASS 2/8] Single-click selects hotspot without opening popup or inline edit")

            # 3. Double-click hotspot -> enters Fabric IText inline editing + opens popover
            page.mouse.dblclick(hotspot_pt["x"], hotspot_pt["y"])
            page.wait_for_timeout(300)
            inline_state = page.evaluate("""() => {
                const t = canvaCanvas.getObjects().find(o => o.isTempInlineEdit);
                const act = canvaCanvas.getActiveObject();
                return { exists: !!t, isEditing: !!t?.isEditing, isActive: act === t, activeType: act?.type, fill: t?.fill };
            }""")
            assert inline_state["exists"] and inline_state["isEditing"], f"Inline IText not editing: {inline_state}"
            assert page.is_visible("#quickEditTextPopover"), "Popover should open on double-click"
            passed += 1
            print(f"[PASS 3/8] Double-click entered inline IText editing + opened popup (color={inline_state['fill']})")

            # 4. Bidirectional sync: type directly on canvas -> updates popup textarea
            page.keyboard.press("End")
            page.keyboard.type(" PRO")
            page.wait_for_timeout(120)
            popup_val = page.input_value("#quickEditTextInput")
            assert "PRO" in popup_val, f"Canvas typing did not sync to popup: '{popup_val}'"
            passed += 1
            print(f"[PASS 4/8] Direct canvas typing synced to popup: '{popup_val}'")

            # 5. Popup HEX color & size change -> immediately updates temp IText on canvas
            page.fill("#quickEditHexInput", "#E63946")
            page.locator("#quickEditHexInput").dispatch_event("change")
            page.wait_for_timeout(100)
            new_fill = page.evaluate("() => canvaCanvas.getObjects().find(o => o.isTempInlineEdit)?.fill")
            assert new_fill.lower() == "#e63946", f"Popup color did not update canvas IText: {new_fill}"
            passed += 1
            print(f"[PASS 5/8] Popup HEX color updated live canvas IText ({new_fill})")

            # 6. Cancel discards temp preview -> 0 changed pixels
            page.click("#quickEditCancelBtn")
            page.wait_for_timeout(150)
            assert not page.is_visible("#quickEditTextPopover")
            assert not page.evaluate("() => canvaCanvas.getObjects().some(o => o.isTempInlineEdit || o.isTempInlineMask)")
            after_cancel_url = page.evaluate("() => getCleanCanvasDataURL(1)")
            assert before_url == after_cancel_url, "Cancel modified canvas pixels!"
            passed += 1
            print("[PASS 6/8] Cancel discarded temporary preview with 0 changed pixels")

            # 7. Double-click -> edit -> Apply -> commits local_repair_patch + editable_text
            page.mouse.dblclick(hotspot_pt["x"], hotspot_pt["y"])
            page.wait_for_timeout(200)
            page.fill("#quickEditTextInput", "GOMZI TEST")
            page.locator("#quickEditTextInput").dispatch_event("input")
            page.click("#quickEditApplyBtn")
            page.wait_for_function(
                "() => canvaCanvas.getObjects().some(o => o.assetType === 'local_repair_patch') && canvaCanvas.getObjects().some(o => o.assetType === 'editable_text')",
                timeout=15000,
            )
            passed += 1
            print("[PASS 7/8] Apply committed local_repair_patch + permanent editable_text")

            # 8. Zero uncaught JS errors
            assert len(page_errors) == 0, f"Page errors: {page_errors}"
            passed += 1
            print("[PASS 8/8] Zero uncaught JS page errors")

            browser.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()

    print(f"\nSUMMARY: {passed}/{total} Direct Inline Text Editing E2E checks PASSED")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
