# GOMZI BOB PRO V30 — Changelog

## Unreleased (branch `feature/integrate-pr1-ocr-draft-bounds`)
- **CI:** Added `requests`, `argon2-cffi`, `Flask-Limiter`, `Authlib`, `email-validator`, `gunicorn` to `.github/workflows/ci.yml`.
- **OCR / Upload (V29):** Added `reconstruction_engine/resolution_policy.py` (Full HD 1920 px minimum, env `GOMZI_MIN_LABEL_LONG_SIDE`), native-resolution `ocr_work_scale()`, HTTP `422 RESOLUTION_TOO_LOW` gate on `/api/canva/upload-image`, and frontend upload/drag-drop guard in `static/js/studio_core.js`.
- **Tests:** Added `tests/test_resolution_policy_and_ocr_scale.py` (13 tests).
- **Docs:** Added `docs/ENGINEERING_AUDIT.md` and `docs/engineering/*` V30 checkpoint files.
