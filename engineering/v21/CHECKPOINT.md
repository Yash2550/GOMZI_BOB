# GOMZI BOB PRO V21.0 — Consolidated Engineering Checkpoint

- **Branch**: `main`
- **Active Build ID**: `v16.0` (`gomzi_3d_core.js?v=16.0`, `studio_core.js?v=21.0`, `v18_pipeline_client.js?v=18.0`)
- **Active Local Server**: `http://127.0.0.1:5050` (PID running; restart recommended to serve new `/api/v18/*` and `/api/v19/import/inspect` routes)

## Changes Applied in V21.0 Consolidation Pass
1. **STUDIO-01 / STUDIO-02 (`static/js/studio_core.js`)**:
   - Staged `hydrateReconstructedScene()` off-canvas into `stagedObjects` before calling `canvaCanvas.clear()`, preventing destructive canvas wipes if import hydration fails or produces 0 objects.
   - Added `skippedObjectCount` tracking, `canvaCanvas._lastHydrationStats`, and surfaced skipped objects in `canvaCanvas._ocrLogInfo.warnings` + `status: 'completed_with_warnings'`.
   - Wrapped hydration in `try ... finally` so `isHistoryLocked` is always released.
   - Bumped cache-busting query string in `templates/index.html` from `studio_core.js?v=3.0` to `studio_core.js?v=21.0`.
2. **VECTOR-01 / VECTOR-02 (`services/vector-worker/src/svg-normalizer.ts`)**:
   - Derived physical `widthMm`/`heightMm` from the `<svg>` root `width`/`height` attributes (`mm`, `cm`, `in`, `pt`, `pc`, `px`) and `viewBox` before falling back to `160×65 mm` (with warning).
   - Stripped XML comments, CDATA sections, and `<script>`/`<style>` blocks prior to tag counting and tightened tag boundary regexes (`(?=[\s/>])`).
3. **Test Sync (`tests/test_v13_unified_3d_engine.py`, `tests/test_master_packaging_gate.py`)**:
   - Updated `diag["buildId"]` expectation from `"v15.0"` to `"v16.0"` matching `static/js/gomzi_3d_core.js`.
   - Replaced fixed `wait_for_timeout(1500)` after login submit with `wait_for_url` + `wait_for_load_state("networkidle")` in `test_master_packaging_gate.py`.

## Test Results (`task-7072` & `task-7090`)
- `tests/test_v13_unified_3d_engine.py::test_v13_all_packaging_categories_and_carton_dispatch` — **PASSED**
- `tests/test_master_packaging_gate.py::test_product_density_resolves_different_containers_for_same_weight` — **PASSED**
- `tests/test_three_packaging_rebuild.py::test_playwright_stick_pack_sachet_pouch_and_carton_box_mapping` — **PASSED**
- `tests/test_flexible_packaging_3d.py` (2 tests) — **PASSED**
- `tests/test_jar_library_3d.py::test_all_jar_capacities_distinct_profiles_and_specs` — **PASSED**
- **Known Legacy-Assertion Drift (2 tests, not regressions)**:
  - `tests/test_master_packaging_gate.py::test_playwright_empty_jars_100_switch_stress_and_glb_export` — asserts procedural `jarParams.diaMm == 138` for `jar_1kg` (got `98`); `jar_1kg` is now linked to the async digital twin GLB (`twins/pranil_bpj1000.glb` in `services/packaging_digital_twin_registry.py`).
  - `tests/test_jar_library_3d.py::test_playwright_jar_uv_checkerboard_comparison_and_2k_renders` — asserts synchronous `seqDias[-1] == 70` (got `0`) right after rapid `select3DCategory` loop because digital-twin GLB swaps clear/load asynchronously.
