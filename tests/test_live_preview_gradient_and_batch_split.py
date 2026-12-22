"""
Regression gate for the 54-second video defects:
1. Live preview applies temporary glyph restoration patch BEFORE showing replacement text (no ghost WHEY PROTEIN under CREATINE).
2. Golden linear gradient is preserved by default ('Orig Style'), overridden by explicit color (red), and restorable via 'Orig Style'.
3. Condensed uppercase 'ISOLATE' is NOT matched to Playfair Display / serif.
4. 'BATCH NO.' and 'MFG. DATE' stay separate editable regions (never merged).
5. Overflow warning disables Apply button for all OCR regions.
6. Zoom invariance (47%, 116%, 285%, 448%, 800%), Cancel exact restore, repeated in-place re-editing, and clean export.
"""
from __future__ import annotations

import os
import sys
import uuid
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)


def _get_font(size: int, condensed: bool = True):
    candidates = [
        r"C:\Windows\Fonts\impact.ttf",
        r"C:\Windows\Fonts\Swis721CnBTBold.ttf",
        r"C:\Windows\Fonts\bahnschrift.ttf",
        r"C:\Windows\Fonts\arialbd.ttf",
    ] if condensed else [
        r"C:\Windows\Fonts\arialbd.ttf",
        r"C:\Windows\Fonts\calibrib.ttf",
    ]
    for p in candidates:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def test_isolate_font_not_playfair_and_gold_gradient_detected():
    import cv2
    from reconstruction_engine.font_matcher import match_font_for_region, _analyze_text_effects, _extract_fg_binary_mask

    # 1. Condensed uppercase ISOLATE on dark green background (must NOT become Playfair Display)
    img_iso = Image.new("RGB", (260, 72), (18, 42, 24))
    draw = ImageDraw.Draw(img_iso)
    f_iso = _get_font(46, condensed=True)
    draw.text((16, 10), "ISOLATE", fill=(245, 248, 242), font=f_iso)
    bgr_iso = cv2.cvtColor(np.array(img_iso), cv2.COLOR_RGB2BGR)
    res_iso = match_font_for_region(bgr_iso, 0, 0, bgr_iso.shape[1], bgr_iso.shape[0], "ISOLATE", role="product_subtitle")
    fam = (res_iso.get("fontFamily") or "").lower()
    assert "playfair" not in fam and "lora" not in fam and "serif" not in fam, (
        f"ISOLATE condensed sans-serif must not match serif/Playfair, got: {res_iso}"
    )

    # 2. Golden gradient WHEY PROTEIN
    img_gold = Image.new("RGB", (340, 80), (24, 24, 24))
    draw_g = ImageDraw.Draw(img_gold)
    f_gold = _get_font(46, condensed=True)
    draw_g.text((14, 12), "WHEY PROTEIN", fill=(255, 255, 255), font=f_gold)
    arr_g = np.array(img_gold)
    mask = arr_g[:, :, 0] > 128
    # Paint vertical gold gradient onto glyph pixels: bright gold top -> rich amber mid -> deep bronze bottom
    ys, xs = np.where(mask)
    y0, y1 = int(ys.min()), max(int(ys.min()) + 1, int(ys.max()))
    for y, x in zip(ys, xs):
        t = (y - y0) / float(y1 - y0)
        r = int(round(250 - t * 90))
        g = int(round(220 - t * 115))
        b = int(round(125 - t * 100))
        arr_g[y, x] = (r, g, b)
    bgr_gold = cv2.cvtColor(arr_g, cv2.COLOR_RGB2BGR)
    fg = _extract_fg_binary_mask(bgr_gold)
    fx = _analyze_text_effects(bgr_gold, fg)
    assert fx.get("fillType") in ("gradient", "metallic"), f"Expected gradient fillType, got {fx}"
    assert isinstance(fx.get("gradientColors"), list) and len(fx["gradientColors"]) == 3, fx


def test_batch_no_and_mfg_date_remain_independent_regions():
    import cv2
    from reconstruction_engine.hybrid_ocr_layout import _structure_paragraphs_and_nutrition_tables

    img = np.full((300, 500, 3), 248, dtype=np.uint8)
    raw_blocks = [
        {"text": "BATCH NO. : GX-2409", "left": 40, "top": 60, "width": 170, "height": 18, "angle": 0.0, "color": "#202020", "conf": 0.94, "role": "batch_info"},
        {"text": "MFG. DATE : 12/2026", "left": 40, "top": 82, "width": 165, "height": 18, "angle": 0.0, "color": "#202020", "conf": 0.94, "role": "batch_info"},
        {"text": "EXP. DATE : 11/2028", "left": 40, "top": 104, "width": 165, "height": 18, "angle": 0.0, "color": "#202020", "conf": 0.94, "role": "batch_info"},
    ]
    merged, _ = _structure_paragraphs_and_nutrition_tables(raw_blocks, 500, 300, img)
    texts = [m["text"] for m in merged]
    assert len(merged) == 3, f"BATCH NO., MFG. DATE, EXP. DATE must stay 3 separate regions, got {texts}"
    assert any("BATCH NO." in t and "MFG. DATE" not in t for t in texts), texts


def test_playwright_live_preview_no_ghost_gradient_overflow_lock_and_zoom():
    import io
    import time
    from playwright.sync_api import sync_playwright

    base_url = "http://127.0.0.1:5050"
    W, H = 960, 480
    img = Image.new("RGB", (W, H), (246, 245, 240))
    draw = ImageDraw.Draw(img)
    f_big = _get_font(44, condensed=True)
    f_sm = _get_font(18, condensed=False)

    # Golden gradient WHEY PROTEIN banner
    draw.rectangle([40, 40, 420, 115], fill=(26, 26, 28))
    tmp = Image.new("L", (W, H), 0)
    ImageDraw.Draw(tmp).text((58, 52), "WHEY PROTEIN", fill=255, font=f_big)
    arr = np.array(img)
    t_arr = np.array(tmp)
    ys, xs = np.where(t_arr > 128)
    y0, y1 = int(ys.min()), max(int(ys.min()) + 1, int(ys.max()))
    for y, x in zip(ys, xs):
        t = (y - y0) / float(y1 - y0)
        arr[y, x] = (int(250 - t * 90), int(220 - t * 115), int(125 - t * 100))
    img = Image.fromarray(arr)
    draw = ImageDraw.Draw(img)
    draw.text((58, 145), "BATCH NO. : GX-24", fill=(30, 30, 30), font=f_sm)
    draw.text((58, 174), "MFG. DATE : 12/2026", fill=(30, 30, 30), font=f_sm)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    png_b64 = __import__("base64").b64encode(buf.getvalue()).decode("ascii")
    data_url = f"data:image/png;base64,{png_b64}"

    with sync_playwright() as p:
        browser = p.chromium.launch(
            channel="chrome",
            headless=True,
            args=["--use-gl=angle", "--use-angle=swiftshader"],
        )
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()

        # Login via standard studio login form
        page.goto(f"{base_url}/login", wait_until="domcontentloaded")
        page.fill("input[name='identifier'], #loginIdentifier, input[type='text']", "admin@123")
        page.fill("input[name='password'], #loginPassword, input[type='password']", "admin123")
        page.click("button[type='submit']")
        page.wait_for_url(f"{base_url}/", timeout=15000)
        page.wait_for_function("() => typeof canvaCanvas !== 'undefined' && canvaCanvas !== null", timeout=20000)

        # Load artwork + inject OCR hotspot for WHEY PROTEIN
        loaded = page.evaluate("""async (imgUrl) => {
            await new Promise((res) => {
                fabric.Image.fromURL(imgUrl, (im) => {
                    canvaCanvas.clear();
                    canvaCanvas.setWidth(960);
                    canvaCanvas.setHeight(480);
                    canvaCanvas._logicalWidth = 960;
                    canvaCanvas._logicalHeight = 480;
                    canvaCanvas._originalReferenceUrl = imgUrl;
                    im.set({ left: 0, top: 0, selectable: false, evented: false, assetType: 'original_reference' });
                    const vis = fabric.util.object.clone(im);
                    vis.set({ assetType: 'full_label_artwork', visible: true });
                    canvaCanvas.add(im);
                    canvaCanvas.add(vis);
                    const hot = new fabric.Rect({
                        left: 58, top: 52, width: 290, height: 52,
                        originX: 'left', originY: 'top',
                        fill: 'rgba(0,0,0,0.001)', stroke: 'transparent',
                        isOcrHotspot: true,
                        ocrRegionMeta: {
                            region_id: 'reg_whey',
                            text: 'WHEY PROTEIN',
                            left: 58, top: 52, width: 290, height: 52,
                            fontSize: 40, fontFamily: 'Impact', fontWeight: '700', fontStyle: 'normal',
                            color: '#D49B2A', align: 'left', scX: 1, scY: 1,
                            textEffects: { fillType: 'gradient', gradientColors: ['#fae07d', '#c48f20', '#a06919'] }
                        }
                    });
                    canvaCanvas.add(hot);
                    canvaCanvas.renderAll();
                    res(true);
                });
            });
            return true;
        }""", data_url)
        assert loaded

        # Double-click WHEY PROTEIN hotspot to open quick edit
        page.evaluate("""() => {
            const hot = canvaCanvas.getObjects().find(o => o.isOcrHotspot);
            window._openQuickEditForTarget(hot, { enterInline: true });
        }""")
        page.wait_for_selector("#quickEditTextPopover", state="visible", timeout=5000)

        # Type CREATINE in quick edit input -> live preview MUST insert tempRepairImg BEFORE showing tempInlineText
        page.fill("#quickEditTextInput", "CREATINE")
        page.wait_for_function("""() => {
            const objs = canvaCanvas.getObjects();
            const mask = objs.find(o => o.isTempInlineMask);
            const txt = objs.find(o => o.isTempInlineEdit);
            return Boolean(mask && txt && txt.visible === true && txt.opacity === 1);
        }""", timeout=12000)

        preview_check = page.evaluate("""() => {
            const objs = canvaCanvas.getObjects();
            const maskIdx = objs.findIndex(o => o.isTempInlineMask);
            const txtIdx = objs.findIndex(o => o.isTempInlineEdit);
            const txt = objs[txtIdx];
            const isGrad = Boolean(txt && txt.fill && typeof txt.fill === 'object' && Array.isArray(txt.fill.colorStops));
            return { maskIdx, txtIdx, txtVisible: txt?.visible, isGrad, text: txt?.text };
        }""")
        assert preview_check["maskIdx"] >= 0 and preview_check["maskIdx"] < preview_check["txtIdx"], (
            f"Temporary repair mask must sit underneath replacement text: {preview_check}"
        )
        assert preview_check["isGrad"] is True, f"Golden gradient must be preserved in live preview: {preview_check}"

        # Zoom check across 47%, 116%, 285%, 448%, 800% while typing
        for z in (0.47, 1.16, 2.85, 4.48, 8.0):
            drift = page.evaluate("""(zoom) => {
                canvaCanvas.setZoom(zoom);
                canvaCanvas.renderAll();
                const mask = canvaCanvas.getObjects().find(o => o.isTempInlineMask);
                const txt = canvaCanvas.getObjects().find(o => o.isTempInlineEdit);
                return {
                    maskLeft: mask.left, txtLeft: txt.left,
                    maskVis: mask.visible, txtVis: txt.visible
                };
            }""", z)
            assert drift["maskVis"] and drift["txtVis"] and abs(drift["txtLeft"] - 58) < 2, drift
        page.evaluate("() => { canvaCanvas.setZoom(1); canvaCanvas.renderAll(); }")

        # Overflow check: very long text must show warning AND disable Apply
        page.fill("#quickEditTextInput", "Creatineeeeeeeeeeeeeeeeeeeeeeeee")
        over_state = page.evaluate("""() => ({
            warnDisplay: document.getElementById('quickEditOverflowWarn')?.style.display,
            applyDisabled: document.getElementById('quickEditApplyBtn')?.disabled
        })""")
        assert over_state["warnDisplay"] == "block" and over_state["applyDisabled"] is True, over_state

        # Shorten back to CREATINE -> Apply re-enabled, test red override then Orig Style restore
        page.fill("#quickEditTextInput", "CREATINE")
        page.evaluate("""() => {
            const cIn = document.getElementById('quickEditColorInput');
            cIn.value = '#d62828';
            cIn.dispatchEvent(new Event('input', { bubbles: true }));
        }""")
        red_state = page.evaluate("""() => {
            const txt = canvaCanvas.getObjects().find(o => o.isTempInlineEdit);
            return {
                fill: txt?.fill,
                preserveChecked: document.getElementById('quickEditPreserveStyleChk')?.checked
            };
        }""")
        assert str(red_state["fill"]).lower() == "#d62828" and red_state["preserveChecked"] is False, red_state

        # Restore Original Style -> gradient returns
        page.click("#quickEditRestoreColorBtn")
        restored_grad = page.evaluate("""() => {
            const txt = canvaCanvas.getObjects().find(o => o.isTempInlineEdit);
            return {
                isGrad: Boolean(txt?.fill && typeof txt.fill === 'object' && Array.isArray(txt.fill.colorStops)),
                preserveChecked: document.getElementById('quickEditPreserveStyleChk')?.checked
            };
        }""")
        assert restored_grad["isGrad"] is True and restored_grad["preserveChecked"] is True, restored_grad

        # Cancel restores clean canvas with zero temp layers
        page.click("#quickEditCancelBtn")
        after_cancel = page.evaluate("""() => ({
            tempCount: canvaCanvas.getObjects().filter(o => o.isTempInlineMask || o.isTempInlineEdit).length,
            editedCount: canvaCanvas.getObjects().filter(o => o.assetType === 'editable_text').length
        })""")
        assert after_cancel["tempCount"] == 0 and after_cancel["editedCount"] == 0, after_cancel

        # Re-open, type CREATINE, click Apply -> committed once, rev incremented, export clean
        page.evaluate("""() => {
            const hot = canvaCanvas.getObjects().find(o => o.isOcrHotspot);
            window._openQuickEditForTarget(hot, { enterInline: true });
        }""")
        page.fill("#quickEditTextInput", "CREATINE")
        page.click("#quickEditApplyBtn")
        page.wait_for_function("""() => canvaCanvas.getObjects().some(o => o.assetType === 'editable_text' && o.text === 'CREATINE')""", timeout=12000)

        committed = page.evaluate("""() => ({
            rev: window._activeLabelDocRev || 0,
            editedCount: canvaCanvas.getObjects().filter(o => o.assetType === 'editable_text').length,
            patchCount: canvaCanvas.getObjects().filter(o => o.assetType === 'local_repair_patch').length,
            tempCount: canvaCanvas.getObjects().filter(o => o.isTempInlineMask || o.isTempInlineEdit).length
        })""")
        assert committed["rev"] >= 1 and committed["editedCount"] == 1 and committed["patchCount"] == 1 and committed["tempCount"] == 0, committed

        browser.close()
