# GOMZI BOB PRO V30 — Bug Register

| Bug ID | Summary | Status | Resolution / Note |
|---|---|---|---|
| BUG-CI-001 | `.github/workflows/ci.yml` missing runtime deps (`requests`, `argon2-cffi`, etc.) | VERIFIED | Added missing packages to CI workflow |
| BUG-PR1-001 | Glyph repair could affect outside polygon / accept empty masks | VERIFIED | Fixed in `cc794bc` (`reconstruction_engine/local_text_repair.py`) |
| BUG-PR1-002 | OCR preview/commit could proceed without valid repair or bounds | VERIFIED | Fixed in `1b24ab5` (`static/js/studio_core.js`) |
| BUG-V28-001 | CLIPSeg failure fell back to center 40%×40% white rectangle mask | VERIFIED | Fixed with `fail_closed=True` (`RuntimeError("MASK_REQUIRED: ...")`) |
| BUG-V27-001 | Rotated OCR text lost oriented angle/height during CDR import | VERIFIED | Derived oriented `edge_w`, `edge_h`, `angle_deg`, `fontSize` from 4-corner polygon |
| BUG-V29-001 | No single source of truth for Full HD upload minimum & OCR work scale | VERIFIED | Added `reconstruction_engine/resolution_policy.py` + backend 422 gate + frontend guard |
| BUG-TEST-001 | Legacy tests may mutate tracked `storage/templates/*` files | DISCOVERED | Check `git status` before committing; isolate test fixtures in follow-up |
| BUG-OCR-001 | EasyOCR reader is `['en']` only (no Gujarati/Hindi) | BLOCKED | Needs `PaddleOCR` or `Tesseract` (`guj`/`hin`) + benchmark |
