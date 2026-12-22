# GOMZI BOB PRO V21.0 — Verified Runtime & CorelDRAW Capabilities

Source: live execution of `reconstruction_engine.capability_probe.probe_system_capabilities(force_refresh=True)` via `.\venv\Scripts\python.exe` (`task-7123`).

| Capability | Status | Details |
|---|---|---|
| `coreldraw_installed` | `false` | CorelDRAW desktop COM runtime not installed on this machine |
| `native_cdr_write` | `false` | Genuine native `.cdr` binary writing requires licensed CorelDRAW |
| `inkscape_installed` | `true` | Available for legacy RIFF CDR / SVG conversion fallback |
| `libreoffice_installed` | `false` | Not installed |
| `svg_native_import` | `true` | Structured `lxml` parser in `v19_editable_import_service.py` |
| `pdf_native_import` | `true` | `pymupdf` (`fitz`) installed |
| `ai_pdf_compatible_import` | `true` | PDF-compatible Illustrator stream supported via `pymupdf` |
| `cdr_modern_zip_preview` | `true` | ZIP-based CDR inspection supported |
| `ocr_engines.rapidocr_onnx` | `true` | Installed & available |
| `ocr_engines.easyocr_tiled` | `true` | Installed & available |
| `ocr_engines.paddleocr` | `false` | Not installed in local `venv` |
| `ocr_engines.tesseract` | `false` | Not installed / binary missing |
| `ocr_engines.ai_vision` | `["gemini", "openai"]` | Configured & enabled |
| `vectorizers.vtracer` | `true` | Installed |
| `vectorizers.opencv_contour_bezier` | `true` | Installed |
| `vectorizers.potrace_cli` | `false` | Not installed |
| `font_tools` | `true` | `276` Windows system fonts detected |
| `barcode_detector` / `qr_detector` | `true` / `true` | OpenCV detectors available |
| `visual_ssim` | `true` | `scikit-image` installed |
| `exports.editable_text_svg` | `true` | Live text SVG supported |
| `exports.outlined_text_svg` | `true` | `fontTools` + 276 system fonts |
| `exports.vector_pdf` | `true` | `reportlab` installed |
| `exports.coreldraw_interchange` | `["svg_editable", "svg_outlined", "vector_pdf"]` | Verified interchange formats |
