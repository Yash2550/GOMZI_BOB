# GOMZI BOB PRO V20.0 — Confirmed Source Defects Checkpoint

## Verified Against Local Working Tree
| ID | File | Local Status | Action Taken |
|---|---|---|---|
| PDF-07 | `reconstruction_engine/smart_importer.py` | CONFIRMED | Replaced silent `except Exception: pass` with `img_extract_errors` tracking, surfaced in `warnings` & `stats.image_extraction_errors` |
| PDF-08 | `reconstruction_engine/smart_importer.py` | CONFIRMED | Changed `is_flattened_raster_pdf = (txt_count == 0 and vec_count <= 2)` to `(img_count > 0 and txt_count == 0 and vec_count == 0)` |
| PDF-09 | `reconstruction_engine/smart_importer.py` | CONFIRMED | Replaced `fill_opacity or stroke_opacity or 1.0` with explicit `None` check preserving legitimate `0.0` opacity |
| CDR-01 | `coreldraw_bridge/bridge_server.py` | CONFIRMED | Implemented `SetLayerVisibility` handler searching `target_page.Layers` |
| CDR-02 | `coreldraw_bridge/bridge_server.py` | CONFIRMED | Changed `FindShape` lookup to iterate all `doc.Pages(1..Count)` instead of only `doc.ActivePage` |
| CDR-05 | `coreldraw_bridge/bridge_server.py` | CONFIRMED | Wrapped `doc.Close()` in `try ... finally` so exceptions never leak open CorelDRAW documents |
| OCR-04 | `reconstruction_engine/ocr_router.py` | ALREADY FIXED LOCALLY | Verified lines 432–445 use sequential `if not primary_items and caps["paddleocr"]:` fallback with `engine_errors` logging |
| SVG-06 | `reconstruction_engine/smart_importer.py` | ALREADY FIXED LOCALLY | Verified lines 439–448 join inline `<tspan>` text with `"".join(inline_parts)` |

## Verified Test Evidence
- `task-7041`: `tests/test_v20_confirmed_defects.py` + `tests/test_v19_editable_import.py` — **8 passed in 5.31s**.

## Notes / Limitations
- Live CorelDRAW COM execution requires Windows with licensed CorelDRAW installed; `bridge_server.py` was verified via AST parsing and handler checks.
- Native CDR binary writing without CorelDRAW remains unsupported (use editable SVG / vector PDF / original CDR download).
