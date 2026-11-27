# GOMZI BOB — Automatic Multi-Engine OCR & Smart Editable Label Reconstruction Report

## 1. Root Cause Analysis
1. **Single Flattened Image on Upload:** Previously, `#inputUploadFullLabel` and `aiResultOpenEditorBtn` called `openImageAsFullLabel()` directly without invoking the async reconstruction pipeline, leaving uploaded and AI-generated labels as a single raster image unless the user manually ran **Grab Text** or **Import CDR/SVG/PDF/AI**.
2. **Environment Package Mismatch & HTML Error Leakage:** The active `venv` (`D:\NEWWWW - Copy - Copy\venv\Scripts\python.exe`) was missing `fontTools`, `pymupdf` (`fitz`), and `rapidocr-onnxruntime`, causing Flask/Werkzeug to return HTML 500 pages (`<!doctype html>...`) to `fetch().json()`.
3. **XML/SVG Parsing & Fallback Fragility:** Leading UTF-8/UTF-16 BOMs, XML-invalid control characters, and unsafe regex fallback parsing allowed malformed SVG inputs to trigger `syntax error: line 1, column 0` / `not well-formed (invalid token)`.
4. **Hidden Reference Visibility Bug:** `getCleanCanvasDataURL()` temporarily hid `excludeFromExport` objects and unconditionally restored `o.visible = true`, accidentally making hidden `original_reference` layers visible during 3D/fidelity exports.

---

## 2. Modified & Added Files
- [`reconstruction_engine/ocr_router.py`](file:///d:/NEWWWW%20-%20Copy%20-%20Copy/reconstruction_engine/ocr_router.py) — Modular multi-engine OCR adapters (`RapidOCR` ONNX, `EasyOCR`, optional `PaddleOCR`, optional `Tesseract`), EXIF orientation + adaptive OpenCV preprocessing (CLAHE, selective upscaling), normalized OCR schema, IoU + numeric-preserving fusion (`fuse_ocr_results`), and confidence-based router (`route_and_fuse_ocr`).
- [`reconstruction_engine/hybrid_ocr_layout.py`](file:///d:/NEWWWW%20-%20Copy%20-%20Copy/reconstruction_engine/hybrid_ocr_layout.py) — Wired `route_and_fuse_ocr`, exposed `ocr_engines_used` & `ocr_quality`, bounded `_OCR_CACHE` to 32 entries.
- [`reconstruction_engine/capability_probe.py`](file:///d:/NEWWWW%20-%20Copy%20-%20Copy/reconstruction_engine/capability_probe.py) — Honest runtime probing for `rapidocr_onnx`, `easyocr_tiled`, `paddleocr`, `tesseract`, and `ai_vision`.
- [`reconstruction_engine/font_matcher.py`](file:///d:/NEWWWW%20-%20Copy%20-%20Copy/reconstruction_engine/font_matcher.py) — Graceful optional `fontTools` import so missing `fontTools` never breaks OCR/import startup.
- [`reconstruction_engine/security_validator.py`](file:///d:/NEWWWW%20-%20Copy%20-%20Copy/reconstruction_engine/security_validator.py) — Added `bmp` and `tif`/`tiff` signatures, XML control-character & BOM stripping, and strict XML error raising (removed unsafe malformed-XML regex fallback).
- [`reconstruction_engine/smart_importer.py`](file:///d:/NEWWWW%20-%20Copy%20-%20Copy/reconstruction_engine/smart_importer.py) — Added `bmp` and `tiff` magic-byte detection and UTF-8/UTF-16 BOM stripping in `import_native_svg`.
- [`reconstruction_engine/vector_cleanplate_engine.py`](file:///d:/NEWWWW%20-%20Copy%20-%20Copy/reconstruction_engine/vector_cleanplate_engine.py) — Added non-hallucinating `cv2.QRCodeDetector()` QR decoding & `ocr_engines_used` metadata.
- [`app.py`](file:///d:/NEWWWW%20-%20Copy%20-%20Copy/app.py) — Added `bmp`/`tif`/`tiff` import branch and JSON `@app.errorhandler(404)` / `@app.errorhandler(500)` for `/api/*` routes.
- [`templates/index.html`](file:///d:/NEWWWW%20-%20Copy%20-%20Copy/templates/index.html) — Added `#smartReconProgressPill` (real progress + Cancel), `#canvaToolRestoreOriginalBtn`, and `.tif,.tiff,.bmp` accept filters.
- [`static/js/studio_core.js`](file:///d:/NEWWWW%20-%20Copy%20-%20Copy/static/js/studio_core.js) — Added automatic Smart Reconstruction on `#inputUploadFullLabel` and workspace drag-and-drop, monotonic `_smartReconGen` stale-job guard, `_safeJsonResponse()`, hidden locked `original_reference` preservation, `restoreOriginalArtwork()`, and fixed `getCleanCanvasDataURL()` visibility restore.
- [`static/js/studio_ai.js`](file:///d:/NEWWWW%20-%20Copy%20-%20Copy/static/js/studio_ai.js) — Wired automatic Smart Reconstruction for AI-generated artwork opened in Studio and `#canvaToolRestoreOriginalBtn`.

---

## 3. Implemented OCR Engines & Dependency Commands
| Engine / Library | Role | Project `venv` Status | System Python Status |
| --- | --- | --- | --- |
| `rapidocr_onnxruntime` | Lightweight CPU ONNX PaddleOCR | Installed (`1.2.3`) | Not installed |
| `easyocr` | Small-text & tiled OCR | Installed | Installed |
| `paddleocr` | Optional primary OCR | Not installed (auto-detected if added) | Not installed |
| `pytesseract` + Tesseract | Optional verification OCR | Not installed (auto-detected if added) | Not installed |
| `gemini` / `openai` Vision | Optional semantic layout & verification | Configured via API keys | Configured via API keys |

**Dependency Installation Command (inside project `venv`):**
```powershell
& "D:\NEWWWW - Copy - Copy\venv\Scripts\python.exe" -m pip install fonttools pymupdf pywin32 six
& "D:\NEWWWW - Copy - Copy\venv\Scripts\python.exe" -m pip install --no-deps rapidocr-onnxruntime
```

---

## 4. CPU & Memory Benchmark Results
Measured via [`scratch/benchmark_and_ocr_e2e.py`](file:///d:/NEWWWW%20-%20Copy%20-%20Copy/scratch/benchmark_and_ocr_e2e.py) (`use_vision=False`, offline CPU mode) and recorded in [`docs/benchmark_results.json`](file:///d:/NEWWWW%20-%20Copy%20-%20Copy/docs/benchmark_results.json):

| Label Fixture | Elapsed Time | Process RSS | Total Objects | Editable Text Objects | Engines Used |
| --- | --- | --- | --- | --- | --- |
| `label_essential_whey.jpg` | `11.90 s` | `608.2 MB` | `55` | `40` | `easyocr_tiled` |
| `label_gomzi_creatine.jpg` | `10.71 s` | `617.9 MB` | `54` | `38` | `easyocr_tiled` |
| `label_volt_preworkout.jpg` | `12.18 s` | `642.6 MB` | `26` | `23` | `easyocr_tiled` |

---

## 5. Regression Test Results & Artifacts
- [`scratch/benchmark_and_ocr_e2e.py`](file:///d:/NEWWWW%20-%20Copy%20-%20Copy/scratch/benchmark_and_ocr_e2e.py): **9/9 PASSED**
- [`scratch/test_coreldraw_integration_e2e.py`](file:///d:/NEWWWW%20-%20Copy%20-%20Copy/scratch/test_coreldraw_integration_e2e.py): **15/15 PASSED**
- [`scratch/test_advanced_reconstruction_e2e.py`](file:///d:/NEWWWW%20-%20Copy%20-%20Copy/scratch/test_advanced_reconstruction_e2e.py): **20/20 PASSED, 0 FAILED**
- **Screenshot (Automatic OCR + Live Text Edit):** [`docs/screenshots/auto_ocr_editable_canvas.png`](file:///d:/NEWWWW%20-%20Copy%20-%20Copy/docs/screenshots/auto_ocr_editable_canvas.png)
- **Example Editable SVG Export (`40` `<text>` elements):** [`docs/examples/reconstructed_editable_sample.svg`](file:///d:/NEWWWW%20-%20Copy%20-%20Copy/docs/examples/reconstructed_editable_sample.svg)

---

## 6. Acceptance Criteria Matrix
| Criterion | Status | Notes |
| --- | --- | --- |
| Uploading full-label image automatically starts OCR | **PASS** | Verified in Playwright (`#inputUploadFullLabel` -> `34` objects automatically) |
| Reconstructed text is independently editable without clicking Grab Text | **PASS** | Verified live text edit (`RECOMMENDED USE... (EDITED)`) |
| Old text does not remain duplicated beneath reconstructed text | **PASS** | Clean Plate background recovery + verified non-duplicate edits |
| Original artwork preserved as hidden locked reference + Restore Original | **PASS** | `original_reference` hidden/locked + `#canvaToolRestoreOriginalBtn` restores cleanly |
| OCR independent of SVG parsing / malformed SVG rejected safely | **PASS** | `sanitize_svg_strict` rejects malformed XML without regex fallback |
| Editing updates 3D preview & projects save/reopen | **PASS** | Verified in `test_advanced_reconstruction_e2e.py` (`20/20 PASSED`) |
| Editable SVG export contains genuine `<text>` and vectors | **PASS** | Verified `reconstructed_editable_sample.svg` (`40` `<text>` elements) |
| Native `.cdr` binary COM round-trip in CorelDRAW desktop | **BLOCKED** | CorelDRAW desktop software is not installed on this host (`coreldraw_installed: False`) |

---

## 7. Known Limitations
- **Native CorelDRAW Binary Testing:** CorelDRAW desktop is not installed on this machine, so live COM `OpenDocument`/`SaveAs .cdr` round-trips remain unverified against a live CorelDRAW binary.
- **Optional PaddleOCR / Tesseract:** `paddleocr` and `tesseract` are not installed on this host; `ocr_router.py` auto-detects and enables them if installed later.
- **Git Branch:** Active local branch is `fix/smart-reconstruction-svg` (no remote push performed).
