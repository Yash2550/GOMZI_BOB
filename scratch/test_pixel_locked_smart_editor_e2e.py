"""
E2E Acceptance Tests for Pixel-Locked Smart Text Editor:
  - /api/canva/ocr-detect-only (non-destructive OCR metadata)
  - /api/canva/repair-text-region + lossless PNG pixel integrity diff (0% outside change)
  - Live Browser: Edit This Label, OCR Text Boxes toggle, Edit Text popover,
    Find & Replace, Original Background Protected strip, zero JS errors.
"""
import base64
import io
import os
import socket
import sys
import threading

from PIL import Image
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app import app
from reconstruction_engine import verify_pixel_integrity


def main():
    os.makedirs(os.path.join(ROOT, "docs", "screenshots"), exist_ok=True)
    client = app.test_client()
    results = []

    def record(name: str, passed: bool, detail: str = ""):
        status = "PASS" if passed else "FAIL"
        print(f"[{status}] {name}" + (f" -> {detail}" if detail else ""))
        results.append({"name": name, "passed": passed, "detail": detail})
        assert passed, f"Failed: {name} ({detail})"

    sample_path = os.path.join(ROOT, "tests", "fixtures", "label_essential_whey.jpg")
    with open(sample_path, "rb") as f:
        sample_bytes = f.read()

    # Convert to lossless PNG for strict pixel-integrity baseline
    with Image.open(io.BytesIO(sample_bytes)) as pim:
        orig_png_io = io.BytesIO()
        pim.convert("RGBA").save(orig_png_io, format="PNG")
        orig_png_bytes = orig_png_io.getvalue()

    # 1. /api/canva/ocr-detect-only
    r_ocr = client.post(
        "/api/canva/ocr-detect-only",
        data={"file": (io.BytesIO(sample_bytes), "label_essential_whey.jpg"), "use_vision": "false"},
        content_type="multipart/form-data",
    )
    d_ocr = r_ocr.get_json() or {}
    regions = d_ocr.get("regions") or []
    record(
        "OCR detect-only returns structured regions without modifying image",
        r_ocr.status_code == 200 and d_ocr.get("success") is True and len(regions) >= 5,
        f"regions={len(regions)}, sha={str(d_ocr.get('original_sha256', ''))[:12]}",
    )

    # 2. /api/canva/repair-text-region + lossless pixel integrity verification
    target = regions[0]
    img_b64 = "data:image/png;base64," + base64.b64encode(orig_png_bytes).decode("ascii")
    r_rep = client.post(
        "/api/canva/repair-text-region",
        json={
            "image_data": img_b64,
            "left": target["left"],
            "top": target["top"],
            "width": target["width"],
            "height": target["height"],
            "pad_px": 4,
        },
    )
    d_rep = r_rep.get_json() or {}
    patch_bytes = base64.b64decode(d_rep["patch_data_url"].split(",", 1)[1])

    # Composite patch onto lossless PNG and verify 0 pixels changed outside authorized box
    with Image.open(io.BytesIO(orig_png_bytes)) as base_im, Image.open(io.BytesIO(patch_bytes)) as patch_im:
        comp = base_im.copy()
        comp.paste(patch_im, (d_rep["patch_left"], d_rep["patch_top"]), patch_im)
        comp_io = io.BytesIO()
        comp.save(comp_io, format="PNG")
        comp_bytes = comp_io.getvalue()

    pix_check = verify_pixel_integrity(
        orig_png_bytes,
        comp_bytes,
        authorized_boxes=[(d_rep["patch_left"], d_rep["patch_top"], d_rep["patch_width"], d_rep["patch_height"])],
    )
    record(
        "Local text-region repair preserves 100% of pixels outside authorized box",
        r_rep.status_code == 200 and d_rep.get("success") is True and pix_check["integrity_passed"] is True,
        f"outside_changed={pix_check['outside_changed_pixels']}, method={d_rep.get('method')}",
    )

    # 3. Live Playwright browser test: Edit This Label + Edit Text Popover + Find & Replace + Zero JS errors
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    live_port = sock.getsockname()[1]
    sock.close()
    live_srv = make_server("127.0.0.1", live_port, app, threaded=True)
    threading.Thread(target=live_srv.serve_forever, daemon=True).start()
    page_errors = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.on("dialog", lambda d: d.accept())
            page.on("pageerror", lambda err: page_errors.append(str(err)))
            page.goto(f"http://127.0.0.1:{live_port}/", wait_until="domcontentloaded")
            page.wait_for_function(
                "() => typeof canvaCanvas !== 'undefined' && canvaCanvas && typeof initOcrTextBoxesAndQuickEdit === 'function'",
                timeout=25000,
            )

            page.set_input_files("#inputUploadFullLabel", sample_path)
            page.wait_for_function(
                "() => typeof canvaCanvas !== 'undefined' && canvaCanvas && canvaCanvas.getObjects().some(o => o.assetType === 'full_label_artwork')",
                timeout=30000,
            )
            before_ocr_url = page.evaluate("() => getCleanCanvasDataURL(1)")

            # Wait for non-destructive Detection-Only OCR hotspots
            page.wait_for_function(
                "() => typeof canvaCanvas !== 'undefined' && canvaCanvas && canvaCanvas.getObjects().some(o => o.isOcrHotspot)",
                timeout=90000,
            )
            after_ocr_url = page.evaluate("() => getCleanCanvasDataURL(1)")

            # Verify ZERO changed pixels in decoded PNG buffers before vs after OCR
            import numpy as np
            b1 = base64.b64decode(before_ocr_url.split(",", 1)[1])
            b2 = base64.b64decode(after_ocr_url.split(",", 1)[1])
            with Image.open(io.BytesIO(b1)) as im1, Image.open(io.BytesIO(b2)) as im2:
                arr1 = np.array(im1.convert("RGB"), dtype=np.int16)
                arr2 = np.array(im2.convert("RGB"), dtype=np.int16)
            ocr_changed_px = int(np.sum(np.max(np.abs(arr1 - arr2), axis=2) > 0))
            hotspot_info = page.evaluate("""() => {
                const objs = canvaCanvas.getObjects();
                return {
                    hotspots: objs.filter(o => o.isOcrHotspot).length,
                    editableTexts: objs.filter(o => o.assetType === 'editable_text').length,
                    hasFullArt: objs.some(o => o.assetType === 'full_label_artwork'),
                };
            }""")
            record(
                "Detection-Only OCR leaves 0 changed pixels on uploaded artwork",
                ocr_changed_px == 0 and hotspot_info["hotspots"] >= 10 and hotspot_info["editableTexts"] == 0 and hotspot_info["hasFullArt"],
                f"ocr_changed_px={ocr_changed_px}, info={hotspot_info}",
            )

            # Click Edit This Label -> activates Smart Edit Tools, Right Edit Panel & Bottom Inspection Table
            page.click("#btnEditThisLabel")
            page.wait_for_timeout(300)
            pop_visible = page.is_visible("#quickEditTextPopover")
            strip_visible = page.is_visible("#ocrStatusStrip")
            right_panel_vis = page.is_visible("#rightEditSelectedTextPanel")
            bottom_panel_vis = page.is_visible("#smartBottomInspectionPanel")
            left_drawer_vis = page.is_visible("#drawerSmartEdit")
            strip_txt = page.inner_text("#ocrRegionCountLabel")
            row_count = page.locator("#smartDetectedRegionsTbody tr").count()
            record(
                "Edit This Label activates Smart Edit Tools, Right Edit Panel & Bottom Inspection Table",
                pop_visible and strip_visible and right_panel_vis and bottom_panel_vis and left_drawer_vis and row_count >= 10,
                f"strip='{strip_txt}', table_rows={row_count}",
            )

            shot_path = os.path.join(ROOT, "docs", "screenshots", "smart_text_dashboard.png")
            page.screenshot(path=shot_path)

            # Edit via Right-Side Edit Selected Text Panel -> creates 1 local_repair_patch + 1 editable_text
            orig_r_val = page.input_value("#rightEditTextInput")
            page.fill("#rightEditTextInput", "PRO " + orig_r_val)
            page.click("#rightEditApplyBtn")
            page.wait_for_function(
                "() => canvaCanvas.getObjects().some(o => o.assetType === 'local_repair_patch') && canvaCanvas.getObjects().some(o => o.assetType === 'editable_text')",
                timeout=15000,
            )
            after_edit_counts = page.evaluate("""() => {
                const objs = canvaCanvas.getObjects();
                return {
                    patches: objs.filter(o => o.assetType === 'local_repair_patch').length,
                    editableTexts: objs.filter(o => o.assetType === 'editable_text').length,
                };
            }""")
            page.click("#tabBtnEditHistory")
            page.wait_for_timeout(150)
            hist_txt = page.inner_text("#smartEditHistoryList")
            page.click("#tabBtnOcrLog")
            page.wait_for_timeout(150)
            log_txt = page.inner_text("#smartOcrLogContent")
            record(
                "Confirmed edit creates 1 local repair patch + 1 editable text & updates Edit History / OCR Log",
                after_edit_counts["patches"] == 1 and after_edit_counts["editableTexts"] == 1 and "PRO" in hist_txt and "Regions:" in log_txt,
                f"counts={after_edit_counts}, history='{hist_txt[:50]}'",
            )

            # Test Find & Replace popover
            page.click("#btnSmartFindReplace")
            page.fill("#smartFindInput", "PRO")
            page.click("#smartFindNextBtn")
            page.fill("#smartReplaceInput", "MAX")
            page.click("#smartReplaceSelectedBtn")
            page.wait_for_timeout(200)
            replaced_ok = page.evaluate(
                "() => canvaCanvas.getObjects().some(o => o.assetType === 'editable_text' && (o.text || '').includes('MAX'))"
            )
            record("Find & Replace updates selected occurrence cleanly", replaced_ok)
            record("Zero uncaught page JS errors", len(page_errors) == 0, f"errors={page_errors}")
            browser.close()
    finally:
        live_srv.shutdown()

    print(f"\nSUMMARY: {sum(1 for r in results if r['passed'])}/{len(results)} PASSED")


if __name__ == "__main__":
    main()
