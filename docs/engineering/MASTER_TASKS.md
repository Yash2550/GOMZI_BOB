# GOMZI BOB PRO V30 — Master Task Queue

| ID | Description | Severity | Module | Affected Files | Status | Test Result | Last Updated |
|---|---|---|---|---|---|---|---|
| T-001 | Fix `.github/workflows/ci.yml` missing Python deps (`requests`, `argon2-cffi`, `Flask-Limiter`, `Authlib`, `email-validator`, `gunicorn`) | P0 | CI | `.github/workflows/ci.yml` | VERIFIED | `import app OK`, `py_compile OK` | 2026-12-23 |
| T-002 | Verify 5-file CI regression suite (incl. F1 PDF gradient/image, F2 fidelity evaluator, F3 OpenAI provider status) | P0 | Backend/QA | `tests/test_v10_*`, `test_v8_*`, `test_v7_*`, `test_openai_*`, `test_system_health_*` | VERIFIED | 18/18 PASSED (12.11s) | 2026-12-23 |
| T-003 | Integrate PR #1 (`cc794bc` + `1b24ab5`): polygon-constrained glyph repair + local two-axis bounds gate | P0 | Label Editor | `reconstruction_engine/local_text_repair.py`, `static/js/studio_core.js` | VERIFIED | 38/38 V21–V29 suite PASSED | 2026-12-23 |
| T-004 | Apply V29 resolution policy & native-resolution OCR (`GOMZI_MIN_LABEL_LONG_SIDE=1920`, `ocr_work_scale`) | P1 | OCR/Upload | `reconstruction_engine/resolution_policy.py`, `hybrid_ocr_layout.py`, `app.py`, `static/js/studio_core.js` | VERIFIED | 13/13 PASSED (3.24s) | 2026-12-23 |
| T-005 | Audit `/ai-design-generator` UI against approved reference screenshot | P2 | AI Studio | `templates/ai_generator.html` | VERIFIED | Visual/DOM audit clean, no AI typos | 2026-12-23 |
| T-006 | Fail-closed CLIPSeg mask (`MASK_REQUIRED` error instead of center 40%×40% fallback box) | P0 | Background Repair | `app.py` | VERIFIED | `test_v28_fail_closed_mask.py` PASSED | 2026-12-23 |
| T-007 | Oriented 4-corner OCR polygon transform & outside-mask pixel-lock | P0 | CDR/OCR | `cdr_import_engine.py`, `services/documents/coordinate_engine.py` | VERIFIED | `test_v27_*`, `test_v26_*` PASSED | 2026-12-23 |
| T-008 | Real 4K EasyOCR accuracy & CPU latency benchmark | P1 | OCR | `reconstruction_engine/hybrid_ocr_layout.py` | NOT_TESTED | Pending real 4K fixture benchmark | 2026-12-23 |
| T-009 | Gujarati & Hindi OCR support (`Tesseract guj/hin` or `PaddleOCR`) | P2 | OCR | `reconstruction_engine/ocr_router.py` | BLOCKED | Not installed locally | 2026-12-23 |
| T-010 | Native CorelDRAW COM write integration | P2 | CDR | `coreldraw_bridge/bridge_server.py` | BLOCKED | No licensed CorelDRAW runtime on host | 2026-12-23 |
| T-011 | Add SRI integrity hashes to CDN scripts (Fabric.js 5.3.1, Three.js r128) | P2 | Security | `templates/index.html` | DISCOVERED | Pending | 2026-12-23 |
| T-012 | PyMuPDF AGPL-3.0 licensing ADR / owner sign-off | P1 | Compliance | `requirements.txt` | DISCOVERED | Pending owner decision | 2026-12-23 |
