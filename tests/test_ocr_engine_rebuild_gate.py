"""
Regression Gate for GOMZI BOB PRO OCR & Non-Destructive Editing Engine Rebuild.
Covers the 10 failure modes from 20261214-0629-56.9220467.mp4:
- 00:04: Black PRE-WORKOUT on red banner stays black; red banner undamaged on double-click.
- 00:12: Selecting another region closes/updates stale editing popup immediately.
- 00:16/00:20/00:36: Tight paragraph/region boxes without oversized overlap or neighbor loss.
- 00:24: GOMZI brand logo is protected from accidental text-replacement overwrite.
- 00:28/00:32: Nutrition table cell text stays within cell boundaries.
- 00:40/00:44: Sans-serif/brush headlines never silently become Playfair Display.
"""

import base64
import io
import os
import sys
import numpy as np
import cv2
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def _make_video_regression_label(path: str) -> None:
    """Create a realistic 1200x420 supplement label fixture with black-on-red title, GOMZI logo, paragraph, and nutrition table."""
    img = Image.new("RGB", (1200, 420), (18, 22, 28))
    draw = ImageDraw.Draw(img)

    # Red banner with black PRE-WORKOUT title (00:04)
    draw.rectangle([30, 30, 420, 125], fill=(205, 28, 32))
    try:
        f_title = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", 44)
        f_sub = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", 28)
        f_body = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 18)
        f_cell = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 16)
    except Exception:
        f_title = f_sub = f_body = f_cell = ImageFont.load_default()

    draw.text((48, 52), "PRE-WORKOUT", fill=(12, 12, 14), font=f_title)
    draw.text((48, 145), "BLACK SERIES", fill=(245, 245, 245), font=f_sub)
    draw.text((48, 195), "GOMZI", fill=(155, 192, 40), font=f_title)
    draw.text((48, 265), "Recommended Use: Mix 1 scoop", fill=(225, 230, 235), font=f_body)
    draw.text((48, 290), "with 250ml cold water daily.", fill=(225, 230, 235), font=f_body)

    # Nutrition Facts table (00:28, 00:32)
    draw.rectangle([760, 40, 1140, 340], fill=(248, 250, 246), outline=(40, 48, 40), width=2)
    draw.text((780, 54), "Supplement Facts", fill=(20, 24, 20), font=f_sub)
    draw.line([(760, 95), (1140, 95)], fill=(40, 48, 40), width=2)
    draw.text((780, 110), "Protein", fill=(20, 24, 20), font=f_cell)
    draw.text((1040, 110), "24g", fill=(20, 24, 20), font=f_cell)
    draw.line([(760, 140), (1140, 140)], fill=(180, 185, 180), width=1)
    draw.text((780, 155), "Sodium", fill=(20, 24, 20), font=f_cell)
    draw.text((1040, 155), "120mg", fill=(20, 24, 20), font=f_cell)

    img.save(path, format="PNG")


def test_black_on_red_ink_and_non_serif_font_matching(tmp_path):
    from reconstruction_engine.hybrid_ocr_layout import _sample_text_ink_color
    from reconstruction_engine.font_matcher import match_font_for_region

    lbl_path = str(tmp_path / "video_reg_label.png")
    _make_video_regression_label(lbl_path)
    bgr = cv2.imread(lbl_path)

    # 1. Black text on red banner must extract dark ink, never white (#FFFFFF)
    hex_col = _sample_text_ink_color(bgr, 44, 48, 340, 56)
    r, g, b = int(hex_col[1:3], 16), int(hex_col[3:5], 16), int(hex_col[5:7], 16)
    assert max(r, g, b) < 85, f"Black PRE-WORKOUT on red banner misread as {hex_col}"

    # 2. Sans-serif BLACK SERIES must NOT be matched to Playfair Display or Lora
    fm = match_font_for_region(bgr, 44, 140, 230, 38, "BLACK SERIES", role="product_subtitle")
    assert fm["isSerif"] is False, f"BLACK SERIES misclassified as serif: {fm}"
    assert fm["fontFamily"] not in ("Playfair Display", "Lora", "EB Garamond", "Cormorant Garamond"), (
        f"Sans-serif BLACK SERIES matched unrelated serif {fm['fontFamily']}"
    )


def test_paragraph_grouping_rejects_oversized_area_expansion():
    from reconstruction_engine.hybrid_ocr_layout import _structure_paragraphs_and_nutrition_tables

    blocks = [
        {"text": "ULTRA CONCENTRATED FORMULA", "left": 50, "top": 100, "width": 380, "height": 18, "angle": 0, "color": "#FFFFFF"},
        {"text": "24g", "left": 210, "top": 124, "width": 45, "height": 18, "angle": 0, "color": "#FFFFFF"},
    ]
    merged, _ = _structure_paragraphs_and_nutrition_tables(blocks, 1200, 420)
    assert len(merged) == 2, f"Unrelated wide+narrow lines merged into oversized box: {merged}"


def test_playwright_zero_mod_dblclick_stale_popup_logo_and_cell_bounds(tmp_path):
    from playwright.sync_api import sync_playwright

    lbl_path = str(tmp_path / "video_reg_label.png")
    _make_video_regression_label(lbl_path)

    with sync_playwright() as p:
        browser = p.chromium.launch(
            channel="chrome",
            headless=True,
            args=["--use-gl=angle", "--use-angle=swiftshader"],
        )
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.goto("http://127.0.0.1:5050/login", wait_until="domcontentloaded")
        page.fill("input[name='identifier'], #loginIdentifier, input[type='text']", "admin@123")
        page.fill("input[name='password'], #loginPassword, input[type='password']", "admin123")
        page.click("button[type='submit']")
        page.wait_for_url("http://127.0.0.1:5050/", timeout=15000)
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(800)

        page.on("dialog", lambda d: d.accept())
        page.set_input_files("#inputUploadFullLabel", lbl_path)
        for _ in range(90):
            cnt = page.evaluate("() => canvaCanvas ? canvaCanvas.getObjects().filter(o => o.isOcrHotspot).length : 0")
            if cnt >= 3:
                break
            page.wait_for_timeout(400)

        res = page.evaluate("""async () => {
            await new Promise(r => setTimeout(r, 300));
            const hots = canvaCanvas.getObjects().filter(o => o.isOcrHotspot);
            if (hots.length < 3) return { err: 'Too few hotspots: ' + hots.length };

            const preHot = hots.find(h => (h.ocrRegionMeta?.text || '').toUpperCase().includes('PRE')) || hots[0];
            const gomziHot = hots.find(h => /^gomzi$/i.test((h.ocrRegionMeta?.text || '').trim()));
            const otherHot = hots.find(h => h !== preHot && h !== gomziHot) || hots[1];
            const cellHot = hots.find(h => h.ocrRegionMeta?.isTableCell) || otherHot;

            // 1. Canonical baseline before double-click
            canvaCanvas.discardActiveObject();
            canvaCanvas.renderAll();
            const beforeDbl = canvaCanvas.toDataURL({ format: 'png' });

            // 2. Double-click PRE-WORKOUT without editing -> MUST NOT mutate canvas or fire repair
            window._openQuickEditForTarget(preHot, { enterInline: true });
            await new Promise(r => setTimeout(r, 500));
            const afterDbl = canvaCanvas.toDataURL({ format: 'png' });
            const tempVisible = Boolean(canvaCanvas.getObjects().find(o => o.isTempInlineEdit)?.visible);
            const tempMaskCount = canvaCanvas.getObjects().filter(o => o.isTempInlineMask).length;

            const popDisplayAfterOpen = document.getElementById('quickEditTextPopover')?.style.display;

            // 3. Select another region while popup is open -> stale popup MUST close
            canvaCanvas.setActiveObject(otherHot);
            canvaCanvas.fire('selection:updated', { selected: [otherHot] });
            await new Promise(r => setTimeout(r, 150));
            const popDisplayAfterSwitch = document.getElementById('quickEditTextPopover')?.style.display;

            // 4. Protected GOMZI logo must NOT be overwritten on edit attempt
            let logoProtected = true;
            if (gomziHot) {
                const countBeforeLogo = canvaCanvas.getObjects().filter(o => o.assetType === 'editable_text').length;
                await applyLocalTextRegionEdit(gomziHot, { text: 'CHANGED_LOGO', fontFamily: 'Poppins' });
                const countAfterLogo = canvaCanvas.getObjects().filter(o => o.assetType === 'editable_text').length;
                logoProtected = (countAfterLogo === countBeforeLogo) && Boolean(gomziHot.isProtectedBrandLogo);
            }

            // 5. Nutrition cell long-text commit must stay within cell bounds
            const origCellW = (cellHot.ocrRegionMeta.oriented_width || cellHot.ocrRegionMeta.width || 60) * (cellHot.ocrRegionMeta.scX || 1);
            await applyLocalTextRegionEdit(cellHot, {
                text: '24g Ultra Pure Whey Isolate',
                fontFamily: cellHot.ocrRegionMeta.fontFamily,
                fontSize: cellHot.ocrRegionMeta.fontSize,
                fill: cellHot.ocrRegionMeta.color,
            });
            const editedCell = canvaCanvas.getObjects().find(o => o.assetType === 'editable_text' && (o.text || '').includes('Ultra Pure'));
            const cellScaledW = editedCell ? editedCell.getScaledWidth() : 0;

            return {
                beforeDbl,
                afterDbl,
                tempVisible,
                tempMaskCount,
                popDisplayAfterOpen,
                popDisplayAfterSwitch,
                logoProtected,
                origCellW,
                cellScaledW,
                preColor: preHot.ocrRegionMeta?.color || '',
            };
        }""")

        assert "err" not in res, res
        b1 = base64.b64decode(res["beforeDbl"].split(",", 1)[1])
        b2 = base64.b64decode(res["afterDbl"].split(",", 1)[1])
        im1 = np.array(Image.open(io.BytesIO(b1)).convert("RGB"), dtype=np.int16)
        im2 = np.array(Image.open(io.BytesIO(b2)).convert("RGB"), dtype=np.int16)
        diff_px = int(np.sum(np.max(np.abs(im1 - im2), axis=2) > 0))
        assert diff_px == 0, f"Double-click without editing altered {diff_px} pixels!"
        assert res["tempVisible"] is False, "tempInlineText became visible on double-click before user edited!"
        assert res["tempMaskCount"] == 0, "Repair mask created on double-click before user edited!"
        assert res["popDisplayAfterOpen"] == "block", f"Quick-edit popover did not open: {res['popDisplayAfterOpen']}"
        assert res["popDisplayAfterSwitch"] == "none", f"Stale popup remained open after switching selection: {res['popDisplayAfterSwitch']}"
        assert res["logoProtected"] is True, "GOMZI brand logo was NOT protected from accidental overwrite!"
        assert res["cellScaledW"] <= res["origCellW"] * 1.08, (
            f"Nutrition cell overflowed width: {res['cellScaledW']} > {res['origCellW'] * 1.08}"
        )
        browser.close()
