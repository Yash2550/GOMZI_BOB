# GOMZI BOB PRO V26.0 — Universal Architecture Checkpoint

## New / Upgraded Production Modules
- `services/documents/coordinate_engine.py` — `Transform2D` affine matrix engine (`translate`, `scale`, `rotate_deg`, `skew_deg`, `reflect_x`, `compose`, `inverse`, `forward`, `map_points`, singular-matrix guard) + exact physical unit conversions (`mm_to_px`, `px_to_mm`, `mm_to_pt`, `pt_to_mm`).
- `services/editing/text_edit_router.py` — Added strict V26 post-process invariant (`out[~mask] = image_rgb[~mask]` + `np.array_equal` verification) ensuring byte-exact preservation outside the approved edit mask.

## Verified Evidence
- `tests/test_v26_coordinate_and_pixel_lock.py` + `tests/test_v25_universal_engines.py` — **7 passed in 4.31s**.
- Prior verified baseline: V18–V22 (`24/24` passed in `task-7275`), V22.1 & V23 Playwright (`task-7239`, `task-7259`), V24 WAL-safe SQLite backup (`instance/app.db` -> `backups/v24_pre_upgrade/app_backup_20261221_040011.db`, `PRAGMA integrity_check: ok`).

## Honest Security / Licensing / External Notes
- **Tracked `app.db`:** GitHub repository root tracks `app.db`; recommend explicit user audit/decision before any untrack or history rewrite (no destructive Git action performed).
- **PyMuPDF Licensing:** PyMuPDF/MuPDF uses AGPL/commercial dual licensing; obtain legal/license review before proprietary commercial distribution.
- **Not Installed Locally:** licensed CorelDRAW COM runtime (`native_cdr_write: false`), `pikepdf`, `QPDF`, `pypdfium2`, `Tesseract` (`guj`/`hin`), `PaddleOCR`, `HarfBuzz`, `LibreOffice`, and `node` CLI.
