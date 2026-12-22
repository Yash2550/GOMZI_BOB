# GOMZI BOB PRO — OCR & Non-Destructive Editing Engine Rebuild Report

## 1. Executive Summary
Completed a root-cause audit, architectural fix, and automated pixel-comparison + Playwright regression verification for the OCR detection, font matching, color extraction, transaction lifecycle, and local background reconstruction pipeline referenced against `20261214-0629-56.9220467.mp4`.

Python remains the central application orchestrator (`python app.py` on port `5050`), with original uploaded artwork and templates preserved without modification.

---

## 2. Root-Cause Audit & Implemented Fixes

| Video Time | Observed Failure | Root Cause Found | Implemented Correction | File & Location |
|---|---|---|---|---|
| `00:04`, `00:16`, `00:40` | Double-clicking text immediately altered artwork, hid original text, and rendered fallback fonts/patches before typing | `_syncPopover(obj, { enterInline: true })` immediately called `/api/canva/repair-text-region`, inserted `tempRepairImg`, hid `obj`, and rendered visible `tempInlineText` on double-click | Enforced **Zero-Modification Text Selection**: `enterInline: true` opens `EDITOR_OPEN` with hidden `tempInlineText` (`visible: false, opacity: 0`) and zero repair calls; `_triggerDraftRepairPreview()` only executes on `DRAFT_CHANGED` (actual text/style edit) | [studio_core.js](file:///d:/New%20folder/NEWWWW%20-%20Copy%20-%20Copy/static/js/studio_core.js) (`_triggerDraftRepairPreview`, `_applyStyleToPreview`, `_syncPopover`) |
| `00:04` | Black `PRE-WORKOUT` on red banner misread as white/gray | `_sampleGlyphColorAndBg()` treated center-origin `hotObj.left` / `hotObj.top` as top-left, sampling off-center border/background pixels | Converted center `(originX === 'center')` coordinates to top-left `(left - width/2, top - height/2)` before canvas pixel sampling | [studio_core.js](file:///d:/New%20folder/NEWWWW%20-%20Copy%20-%20Copy/static/js/studio_core.js) (`_sampleGlyphColorAndBg`) |
| `00:12` | Selecting another region left old region's editing popup (`WORKOUT`) open | `selection:updated` only called `_hidePop()` if the newly selected object was *not* an OCR hotspot or editable text | Added `activeTarget && sel !== activeTarget && sel !== tempInlineText` check in `selection:updated` to close/cancel the stale transaction immediately on target switch | [studio_core.js](file:///d:/New%20folder/NEWWWW%20-%20Copy%20-%20Copy/static/js/studio_core.js) (`selection:updated`) |
| `00:16`, `00:20`, `00:36` | Oversized / overlapping paragraph & rotated overlay boxes | (1) `_structure_paragraphs_and_nutrition_tables()` merged wide+narrow lines across disparate widths/areas; (2) rotated fallback overlay used `strokeRect(0, 0, w, h)` on center-origin hotspots | (1) Added width-ratio (`0.52..1.75`) and union-area (`<= 1.45x` sum of line areas) guards; (2) Fixed center-origin offset (`ox = -w * 0.5, oy = -h * 0.5`) in overlay renderer | [hybrid_ocr_layout.py](file:///d:/New%20folder/NEWWWW%20-%20Copy%20-%20Copy/reconstruction_engine/hybrid_ocr_layout.py) (`_structure_paragraphs_and_nutrition_tables`), [studio_core.js](file:///d:/New%20folder/NEWWWW%20-%20Copy%20-%20Copy/static/js/studio_core.js) |
| `00:24` | `GOMZI` brand wordmark overwritten by generic text editing | `isProtectedBrandLogo` flag was set on hotspot creation, but `_syncPopover` and `applyLocalTextRegionEdit` did not enforce it | Enforced protection in both `_syncPopover` and `applyLocalTextRegionEdit`: protected logos cannot be overwritten unless explicitly unlocked (`_logoUnlocked` / `_allowLogoReplace`) | [studio_core.js](file:///d:/New%20folder/NEWWWW%20-%20Copy%20-%20Copy/static/js/studio_core.js) (`_syncPopover`, `applyLocalTextRegionEdit`) |
| `00:28`, `00:32` | Nutrition table cell text escaped cell bounds | `applyLocalTextRegionEdit` shrank `fontSize` down to `7px`, which could still exceed cell width/height for longer strings | Added `meta.isTableCell` horizontal `scaleX` clamp (`Math.max(0.55, origBoxW / scaledWidth)`) when `curFs === 7` still exceeds `origBoxW * 1.04` | [studio_core.js](file:///d:/New%20folder/NEWWWW%20-%20Copy%20-%20Copy/static/js/studio_core.js) (`applyLocalTextRegionEdit`) |
| `00:40`, `00:44` | Unrelated `Playfair Display` / serif font selected on sans-serif/display headlines | `_match_glyph_candidates()` scored serif fonts against sans-serif crops with zero serif-mismatch penalty, allowing `Playfair Display` (`>= 0.45`) to override `is_serif=False` | Added `-0.22` serif-mismatch penalty in `_match_glyph_candidates()` and required `bool(top["is_serif"]) == bool(is_serif)` (unless `score >= 0.78`) in `match_font_for_region()` | [font_matcher.py](file:///d:/New%20folder/NEWWWW%20-%20Copy%20-%20Copy/reconstruction_engine/font_matcher.py) (`_match_glyph_candidates`, `match_font_for_region`) |

---

## 3. Modified & Newly Created Files
- **Modified**:
  - [static/js/studio_core.js](file:///d:/New%20folder/NEWWWW%20-%20Copy%20-%20Copy/static/js/studio_core.js)
  - [reconstruction_engine/font_matcher.py](file:///d:/New%20folder/NEWWWW%20-%20Copy%20-%20Copy/reconstruction_engine/font_matcher.py)
  - [reconstruction_engine/hybrid_ocr_layout.py](file:///d:/New%20folder/NEWWWW%20-%20Copy%20-%20Copy/reconstruction_engine/hybrid_ocr_layout.py)
- **Newly Created**:
  - [tests/test_ocr_engine_rebuild_gate.py](file:///d:/New%20folder/NEWWWW%20-%20Copy%20-%20Copy/tests/test_ocr_engine_rebuild_gate.py)
  - [GOMZI_OCR_ENGINE_REBUILD_REPORT.md](file:///d:/New%20folder/NEWWWW - Copy - Copy/GOMZI_OCR_ENGINE_REBUILD_REPORT.md)

---

## 4. Verification Results & Pixel-Preservation Measurements
1. **OCR Engine Rebuild Gate (`tests/test_ocr_engine_rebuild_gate.py`, `task-4341`)**: **`3/3 passed` in `15.78s`**:
   - `test_black_on_red_ink_and_non_serif_font_matching`: Passed (`PRE-WORKOUT` black ink extracted, `BLACK SERIES` `isSerif == False` and not matched to `Playfair Display`/`Lora`).
   - `test_paragraph_grouping_rejects_oversized_area_expansion`: Passed (wide+narrow lines not merged into oversized box).
   - `test_playwright_zero_mod_dblclick_stale_popup_logo_and_cell_bounds`: Passed in live headless Chrome against `http://127.0.0.1:5050`:
     - Double-click without editing: **`diff_px == 0`** (`0` altered pixels, `tempVisible == False`, `tempMaskCount == 0`).
     - Target switch while popover open: `popDisplayAfterOpen == "block"` -> `popDisplayAfterSwitch == "none"`.
     - Protected `GOMZI` logo: `logoProtected == True` (`0` overwrite patches created).
     - Nutrition table cell long-text commit: `cellScaledW <= origCellW * 1.08`.
2. **Existing OCR & Video Gate Suites (`task-4331`)**:
   - `tests/test_ocr_p0_reconstruction.py`: **`2/2 passed`**
   - `tests/test_ocr_v2_comprehensive.py`: **`8/8 passed`**
   - `tests/test_video_workflow_p0_gate.py`: **`2/2 passed`**

---

## 5. Known Remaining Limitations & Startup Command
- **Installed OCR Engines**: `easyocr` (`1.7.2`) and `rapidocr_onnxruntime` are installed; `paddleocr` and `pytesseract` are not installed in this Python 3.14 environment.
- **Brush/Script Fonts**: If a proprietary commercial brush font is not installed on the host OS or in the local font registry, the matcher falls back to the closest verified sans/display face and preserves original artwork until edited.
- **Startup Command**:
  ```powershell
  .\venv\Scripts\python.exe -u app.py
  ```
