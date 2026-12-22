# GOMZI BOB PRO V21.0 — New & Modified Code Register

## New Files Created
| File | Purpose | Status |
|---|---|---|
| `reconstruction_engine/document_schema.py` | Versioned `CanonicalDocument` schema (`21.0.0`) + `ObjectCapability` enum + `AffineMatrix` + `PhysicalBoxMm` | IMPLEMENTED & TESTED |
| `reconstruction_engine/source_preservation.py` | Immutable original asset storage (`preserve_original_bytes`), SHA-256 deduplication, `create_working_copy`, `verify_original_integrity` | IMPLEMENTED & TESTED |
| `tests/test_v21_canonical_document_and_integrity.py` | Unit + Flask RBAC integration tests for schema, integrity, and `GET /api/v21/capabilities` | IMPLEMENTED |
| `engineering/v21/COREL_CAPABILITIES.md` | Live capability probe report (CorelDRAW, Inkscape, OCR, Fonts, Exports) | VERIFIED |
| `engineering/v21/CHECKPOINT.md` | V21.0 checkpoint & test results | VERIFIED |
| `engineering/v21/RELEASE_REPORT.md` | Consolidated V12–V21 module readiness report | VERIFIED |

## Existing Files Modified in V21.0
| File | Change | Status |
|---|---|---|
| `app.py` | Added `"/api/v21/"` to `shared_customer_paths` and added `GET /api/v21/capabilities` | IMPLEMENTED |
| `static/js/studio_core.js` | Fixed `STUDIO-01`/`STUDIO-02`: off-canvas staged hydration before `canvaCanvas.clear()`, skipped null object reporting, `try/finally` history unlock | IMPLEMENTED |
| `templates/index.html` | Bumped `studio_core.js?v=3.0` → `?v=21.0` | IMPLEMENTED |
| `services/vector-worker/src/svg-normalizer.ts` | Fixed `VECTOR-01`/`VECTOR-02`: physical unit parsing + comment/CDATA/script stripping | IMPLEMENTED (`node` CLI unavailable locally) |
| `tests/test_v13_unified_3d_engine.py` | Synced `buildId` check `"v15.0"` → `"v16.0"` | PASSED |
| `tests/test_master_packaging_gate.py` | Replaced fixed login wait with `wait_for_url` + `wait_for_load_state("networkidle")` | IMPLEMENTED |
