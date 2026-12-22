# GOMZI BOB PRO V28.0 — Forensic Edit-Text Safety Checkpoint

## Confirmed Local Defect (`app.py`)
- `generate_mask_with_clipseg()` (lines 506–563) previously fell back to `_generate_fallback_mask()` (lines 566–588), which returns a **center 40%×40% white rectangle mask** (`[0.3w, 0.3h, 0.7w, 0.7h]`) when CLIPSeg fails, allowing destructive edits to hit unrelated label regions.

## Minimal Proven Fix Applied
- Added `fail_closed: bool = True` to `generate_mask_with_clipseg()` in `app.py` (line 506 & lines 559–567).
- When CLIPSeg fails and `fail_closed=True` (default), it now raises `RuntimeError("MASK_REQUIRED: Precise text mask unavailable; destructive edit was not applied.")` instead of silently modifying the center 40% of the artwork.
- Existing `_generate_fallback_mask()` helper retained for backward compatibility if explicitly requested with `fail_closed=False`.

## Tests
- `tests/test_v28_fail_closed_mask.py` (`task-7393`) running / pending completion.
