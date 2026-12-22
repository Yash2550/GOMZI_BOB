# GOMZI BOB PRO V18.0 — New Code Register & Installed Libraries

## New Production Source Code Added
1. `services/v18_pipeline_service.py` (Pydantic 2.14.4 validated)
   - `run_print_preflight()` — Commercial Print Preflight (`150/300/600/1200 DPI`, bleed, trim, raw RGBA buffer MiB, effective DPI, aspect-ratio mismatch, ICC & font checks, honest `print_ready` flag)
   - `calculate_packaging_capacity()` — Real bulk-density capacity engine (`net_mass_g / bulk_density_g_ml` + scoop displacement + headspace) matched against Berlin Packaging sports nutrition reference SKUs (`237 ml`–`8000 ml`)
   - `compile_packaging_prompt()` — Structured commercial packaging prompt compiler enforcing flat-label exclusions (`no physical jar`, `straight bottom panels`, etc.) and blank logo reservation
2. `app.py` (API integration + RBAC allowlist)
   - `POST /api/v18/print/preflight`
   - `POST /api/v18/packaging/capacity`
   - `POST /api/v18/ai/prompt-compile`
   - Added `"/api/v18/"` to `shared_customer_paths` (default-deny RBAC blocks unauthenticated & pending users)
3. `static/js/v18_pipeline_client.js` (`window.GomziV18` — CSRF-aware frontend client with AbortController timeout for `runPrintPreflight`, `calculateCapacity`, and `compilePrompt`), wired into `templates/ai_generator.html?v=18.0`
4. `tests/test_v18_pipelines.py` — Unit + Flask API integration tests (CSRF, auth, RBAC, Pydantic 400 validation, Pillow image-bytes preflight)

## Prior New Production Modules Added (V12–V16)
- `static/js/parametric_bottle_engine.js` (`GomziParametricBottles`: capsule/tablet, liquid, dropper bottles)
- `static/js/parametric_carton_engine.js` (`GomziParametricCartons`: 6-panel carton UV + fold creases)
- `static/js/gomzi_3d_core.js` (`v16.0`: `Box3` camera fitting, `createFittedLabelTexture`, `createStudioEnvironment`, `Set`-deduplicated `disposeObject3D` + `ImageBitmap.close()`, `getRuntimeErrors`)
- `tests/test_v13_unified_3d_engine.py` (all 8 packaging categories, `gold_foil` PBR, 100-switch stress test)

## Installed Key Libraries in `venv` (No Unnecessary Installs)
- `flask 3.0.3`, `sqlalchemy 2.0.51`, `pydantic 2.14.4`, `httpx 0.28.1`, `openai 3.73.0`
- `pillow 12.3.0`, `numpy 2.4.6`, `opencv-python-headless 5.0.0.93`, `scikit-image 0.26.0`
- `pymupdf 2.2`, `reportlab 5.1.0`, `fonttools 4.69.1`
- `rembg 2.0.86`, `onnxruntime 1.31.1`
- `argon2-cffi 25.1.0`, `flask-wtf 1.3.0`, `flask-limiter 4.1.1`
- `playwright 1.65.2`, `pytest 9.2.0`
