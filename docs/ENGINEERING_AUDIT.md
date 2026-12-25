# GOMZI BOB PRO — Engineering Audit (V29 Checkpoint)

**Branch:** `feature/integrate-pr1-ocr-draft-bounds`  
**HEAD:** `1b24ab5` (PR #1 commits `cc794bc` + `1b24ab5` on top of `main` `a555787`)  
**Date:** 2026-12-23  
**Uncommitted changes:** `.github/workflows/ci.yml`, `app.py`, `reconstruction_engine/hybrid_ocr_layout.py`, `reconstruction_engine/resolution_policy.py`, `static/js/studio_core.js`, `tests/test_resolution_policy_and_ocr_scale.py`, `docs/TEXT_OVERFLOW_FIX.md`

## Status Summary (Honest, Evidence-Based)

| Area | Status | Evidence |
|---|---|---|
| **CI Workflow Dependencies** (P0) | `VERIFIED FIXED` | Added `requests`, `argon2-cffi`, `Flask-Limiter`, `Authlib`, `email-validator`, `gunicorn` to `.github/workflows/ci.yml`. `import app` and `py_compile` pass. |
| **CI 5-File Regression Suite** (P3) | `VERIFIED FIXED` | `18/18 PASSED (12.11s)` locally (incl. F1 PDF gradient/image, F2 fidelity evaluator, F3 OpenAI provider status). |
| **PR #1 OCR Repair & Local Bounds** | `VERIFIED FIXED` | `cc794bc` (polygon-constrained glyph repair, rejects empty masks) + `1b24ab5` (gates preview & commit on repair readiness and local two-axis bounds). |
| **V29 Resolution Policy & Native OCR** | `VERIFIED FIXED` | `reconstruction_engine/resolution_policy.py`, `hybrid_ocr_layout.py`, `/api/canva/upload-image` 422 gate, `studio_core.js` upload/drag-drop guard. `13/13 PASSED (3.24s)`. |
| **V28 Fail-Closed Mask** | `VERIFIED FIXED` | `app.py` `generate_mask_with_clipseg(..., fail_closed=True)` raises `RuntimeError("MASK_REQUIRED: ...")` instead of returning a center 40%×40% fallback box. |
| **V27 CDR Polygon Transform** | `VERIFIED FIXED` | `cdr_import_engine.py` derives oriented `edge_w`, `edge_h`, `angle_deg`, `fontSize` from 4-corner OCR polygon with `cv2.fillPoly` + outside-mask pixel-lock. |
| **V26 Coordinate & Pixel-Lock** | `VERIFIED FIXED` | `services/documents/coordinate_engine.py` (`Transform2D`) + strict outside-mask copy-back invariant. |
| **V25 Universal Engines** | `VERIFIED FIXED` | `services/editing/text_edit_router.py` & `services/templates/template_instantiator.py`. |
| **V21–V22 Canonical Document & Pipeline** | `VERIFIED FIXED` | `document_schema.py`, `source_preservation.py`, `v22_document_pipeline.py`, `object_dependency_graph.py`, `dirty_object_tracker.py`. |
| **V22.1 / V23 Workspace Shell Isolation** | `VERIFIED FIXED` | CorelDRAW menus/toolbars isolated to Design Studio; `workspace-lifecycle.js` (`GomziWorkspaceManager`). |
| **AI Studio UI (`/ai-design-generator`)** | `VERIFIED FIXED` | `templates/ai_generator.html` aligned with approved light-lime reference layout and clean English labels. |
| **Gujarati / Hindi OCR** | `UNSUPPORTED` | EasyOCR reader is currently `['en']` only; `Tesseract` (`guj`/`hin`) and `PaddleOCR` are not installed locally. |
| **Native CorelDRAW COM Write** | `UNSUPPORTED` | No licensed CorelDRAW COM runtime on this host (`native_cdr_write: false`). |
| **EasyOCR Accuracy Benchmark (4K)** | `NOT TESTED` | Model-dependent OCR accuracy and latency benchmark on 4K artwork was not run in this session. |
| **Full 45-Case E2E / Visual Matrix** | `IMPLEMENTED — VALIDATION PENDING` | Automated unit/integration tests pass; multi-viewport Playwright matrix across 5 resolutions × 5 zoom levels is pending. |

## Known Operational Risks & Limitations
1. **License review required**: `PyMuPDF` (`fitz`) is AGPL-3.0 / commercial dual-licensed.
2. **Frontend CDN libraries**: Fabric.js `5.3.1` and Three.js `r128` load from CDN without SRI integrity hashes.
3. **Wide-label resolution gate**: Default `GOMZI_MIN_LABEL_LONG_SIDE=1920` will reject `1600×496` uploads with HTTP `422 RESOLUTION_TOO_LOW`. Override via env var if needed.
4. **Tracked template mutations during tests**: Some older tests can touch `storage/templates/*` files — check `git status` before committing.
