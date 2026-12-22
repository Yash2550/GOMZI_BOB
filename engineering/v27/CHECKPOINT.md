# GOMZI BOB PRO V27.0 — Rotated OCR Polygon & Pixel-Lock Fix Checkpoint

## Confirmed Root Cause (`cdr_import_engine.py`)
`convert_artwork_to_editable_fabric()` previously computed axis-aligned bounds (`min(x)/max(x)/min(y)/max(y)`), discarded the 4-corner OCR polygon rotation angle, inflated `fontSize` from diagonal `bh`, filled a giant rectangle into `inpaint_mask`, and had no post-process outside-mask pixel-lock copy-back.

## Applied Project-Wide Fix (`cdr_import_engine.py` lines 217–274)
- Derives true oriented `edge_w`, `edge_h`, `angle_deg`, and `(anchor_x, anchor_y)` directly from the 4-corner OCR polygon (`np.hypot`, `np.arctan2`).
- Sets `angle`, `scaleX: 1.0`, `scaleY: 1.0`, and stores `source_polygon` on every Fabric textbox.
- Computes `fontSize` from true `edge_h` (not inflated diagonal `bh`).
- Uses `cv2.fillPoly` instead of giant axis-aligned rectangle masking.
- Enforces outside-mask pixel-lock invariant (`clean_bg_bgr[dilated_mask == 0] = img_bgr[dilated_mask == 0]`).

## Verified Test Evidence
- `tests/test_v27_cdr_polygon_transform.py` — **1 passed in 0.40s** (45° rotated polygon: preserves `angle ≈ 45.0°`, `fontSize` in `24–28 px` instead of inflated `~130 px`, `scaleX == scaleY == 1.0`).
