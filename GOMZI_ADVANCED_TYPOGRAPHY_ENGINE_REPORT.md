# GOMZI BOB PRO — Advanced Display Typography & Artwork Preservation Engine Report

## 1. Confirmed Root Causes (`20261214-0707-21.8379958.mp4` — 1600×800 Blue Raspberry Creatine)
1. **00:02 (`CREATINE` → `Poppins` & lower letter remnants)**:
   - `font_matcher.py` requested `"Bebas Neue"`, `"Oswald"`, and `"Barlow Condensed"`, which were absent from the SQLite Font Registry (`services/font_registry_service.py`), causing `resolve_font_face()` to silently fall back to `Poppins-Bold` / `Poppins-BoldItalic`.
   - `local_text_repair.py` lacked a lower-band local adaptive check, allowing faded/gradient lower portions of large display glyphs to remain behind replacement text.
2. **00:05 (`PURE MONOHYDRATE` → `Playfair Display`)**:
   - Condensed italic sans-serif text fell back through missing `"Oswald"`/`"Barlow Condensed"` lookups and serif-unpenalized glyph matching instead of using installed condensed sans-serif faces (`Swis721 Cn BT`, `Swis721 BlkCn BT`, `Impact`, `Arial` Narrow).
3. **00:08 (Old + new text overlap)**:
   - Resolved by zero-modification double-click (`EDITOR_OPEN` vs `DRAFT_CHANGED` in `studio_core.js`) combined with full-glyph lower-stroke segmentation in `segment_display_glyphs_and_artwork()`.
4. **00:14 (Missing word spacing, e.g. `PUREMONOHYDRATE`)**:
   - Single-line OCR tokens lacking spaces had no inter-glyph projection gap recovery.
5. **00:25 (`TM` mark near `GOMZI` logo)**:
   - `isProtectedBrandLogo` only matched `/^gomzi$/i`, leaving adjacent `TM` / `®` / `©` marks unprotected.

---

## 2. New & Modified Modules
- **New Module**: [reconstruction_engine/display_typography_engine.py](file:///d:/New%20folder/NEWWWW%20-%20Copy%20-%20Copy/reconstruction_engine/display_typography_engine.py)
  - `rectify_rotated_crop()` — single-step affine rectification (`cv2.warpAffine`) into canonical text-local coordinates.
  - `classify_display_typography()` — classifies `brand_logo`, `rotated_display`, `condensed_italic_display`, `condensed_display`, `large_display`, `italic_display`, `standard_body`.
  - `segment_display_glyphs_and_artwork()` — character-level glyph segmentation (color + luminance + lower-band `adaptiveThreshold`) with connected-component separation of distinct intersecting foreground graphics (`protected_mask`).
  - `recover_word_spacing_from_crop()` — vertical ink projection gap analysis to restore missing word spaces (`PUREMONOHYDRATE` → `PURE MONOHYDRATE`).
  - `is_protected_brand_or_tm()` — protects brand wordmarks and adjacent `TM`/`®`/`©` marks.
- **Modified Files**:
  - [reconstruction_engine/font_matcher.py](file:///d:/New%20folder/NEWWWW%20-%20Copy%20-%20Copy/reconstruction_engine/font_matcher.py): Uses verified registry display/condensed families (`Impact`, `Swis721 BlkCn BT`, `Swis721 Cn BT`, `Swis721 Blk BT`, `Swis721 Hv BT`, `Bahnschrift`, `Franklin Gothic Medium`), affine-rectified crops, and calibrated confidence levels (`high`/`medium`/`low`).
  - [reconstruction_engine/local_text_repair.py](file:///d:/New%20folder/NEWWWW%20-%20Copy%20-%20Copy/reconstruction_engine/local_text_repair.py): Integrates `segment_display_glyphs_and_artwork()` for complete glyph removal while protecting intersecting graphics and outside pixels.
  - [reconstruction_engine/hybrid_ocr_layout.py](file:///d:/New%20folder/NEWWWW%20-%20Copy%20-%20Copy/reconstruction_engine/hybrid_ocr_layout.py): Runs `recover_word_spacing_from_crop()`, passes `rot_angle` to `match_font_for_region()`, and sets `isProtectedBrandLogo` via `is_protected_brand_or_tm()`.
  - [static/js/studio_core.js](file:///d:/New%20folder/NEWWWW%20-%20Copy%20-%20Copy/static/js/studio_core.js): Propagates `reg.isProtectedBrandLogo` and `/^(?:gomzi|tm|™|®|©)$/i` protection in hotspot creation.
- **New Regression Suite**: [tests/test_advanced_display_typography.py](file:///d:/New%20folder/NEWWWW%20-%20Copy%20-%20Copy/tests/test_advanced_display_typography.py)

---

## 3. Verification Results (`task-4390`: `10 passed` in `66.66s`)
- `tests/test_advanced_display_typography.py` (`3/3 passed`):
  - `test_display_font_matching_no_poppins_or_playfair_and_spacing`: `CREATINE` and `PURE MONOHYDRATE` avoid `Poppins` and `Playfair Display`; `PUREMONOHYDRATE` recovers spacing; `TM` near `GOMZI` is protected.
  - `test_creatine_local_repair_removes_lower_glyphs_and_protects_outside`: `verify_pixel_integrity(..., tolerance=0)` -> `outside_changed_pixels == 0`; lower 35% of `CREATINE` has `< 25` dark-blue pixels remaining.
  - `test_playwright_1600x800_creatine_dblclick_edit_tm_and_zoom`: Double-click and Cancel on `CREATINE` alter `0` pixels; `GLUTAMINE` edit succeeds; `TM` is protected; Zoom `100% -> 200% -> 400% -> 800% -> 100%` preserves coordinates.
- `tests/test_ocr_engine_rebuild_gate.py` (`3/3 passed`)
- `tests/test_ocr_p0_reconstruction.py` (`2/2 passed`)
- `tests/test_video_workflow_p0_gate.py` (`2/2 passed`)

---

## 4. Known Limitations & Startup Command
- **Flattened Raster Recovery**: Hidden background details or proprietary commercial display fonts not present on the host OS/font registry cannot be perfectly synthesized from flattened PNG/JPG pixels; low-confidence matches (`fontMatchLowConfidence`) are flagged transparently.
- **Startup Command**:
  ```powershell
  .\venv\Scripts\python.exe -u app.py
  ```

