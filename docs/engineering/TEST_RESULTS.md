# GOMZI BOB PRO V30 — Test Results

## Run 1: CI 5-File Regression Suite
- **Command:** `pytest tests/test_v10_job_lifecycle_and_security.py tests/test_v8_export_regressions.py tests/test_v7_quality_and_persistence.py tests/test_openai_integration.py tests/test_system_health_and_ci.py -v --tb=short`
- **Result:** **18 passed, 18 warnings in 12.11s**

## Run 2: V29 Resolution Policy & OCR Scale
- **Command:** `pytest tests/test_resolution_policy_and_ocr_scale.py -v --tb=short`
- **Result:** **13 passed, 17 warnings in 3.24s**

## Run 3: Combined V21–V29 Regression Suite
- **Command:** `pytest tests/test_resolution_policy_and_ocr_scale.py tests/test_v28_fail_closed_mask.py tests/test_v27_cdr_polygon_transform.py tests/test_v26_coordinate_and_pixel_lock.py tests/test_v25_universal_engines.py tests/test_v22_source_preserving_engine.py tests/test_v22_document_pipeline.py tests/test_v21_canonical_document_and_integrity.py tests/test_textbox.py tests/test_mass_gainer_text_repair.py -v --tb=short`
- **Result:** **38 passed, 53 warnings in 28.36s**

## Total Verified Tests
- **56/56 PASSED (0 failures)** across Run 1 + Run 3.
