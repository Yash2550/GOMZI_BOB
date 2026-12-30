# PSD fidelity correction

Based on feature/photo-studio, in a separate fix branch. The reported PSD was
read independently with psd-tools and imported by the native editor in Chromium.
The input was 2083 × 717 pixels, 8-bit RGB with two raster layers (Studio
background and a rasterized PDF label), no embedded resolution or ICC profile.
The native reconstructed pixel composite matched all 1,493,511 original pixels.
The file is not a Photoshop-native vector/type master, and the original PDF is
not available for verification. Do not invent missing layers or upscale in the
name of source fidelity.

## Changes

- Actual Pixels (100%) maps one source pixel to one physical display pixel,
  including high-DPI screens, with integer device-pixel image origin. Fit
  view follows stage resizing; downsampled fit previews are explicitly distinct
  from 100% inspection. Canvas cache is invalidated on document switches even
  for identical dimensions.
- Compare native PSD layer rendering with the embedded saved composite at
  import. Report exact match or differing pixels; a mismatched saved composite
  can be opened as a separate reference document without overwriting or
  silently flattening imported layers. The comparison is of decoded canvas
  pixels, not raw PSD bytes or color-managed Photoshop output.
- Display unspecified PSD DPI instead of claiming a source resolution. The
  parent waits for the native iframe to acknowledge import; show actual
  dimensions, layer count and comparison status.
- Rerender original PDF vector pages at up to 300 PPI, bounded by the 4096 px
  long-side and 16 MP image budget. Report actual effective PPI. Keep the
  source PDF image preview distinct from reconstructed editable objects.
  The original PDF raster is preserved when importing as image; immediate
  layered PSD export includes measured source resolution when available.
  The resolution property may not survive project serialization/reload.
  The existing 2D source snapshot transfer preserves original pixel dimensions
  up to the existing native image limits.
- This does not turn already-rasterized text into lossless editable type,
  implement all Photoshop effects/CMYK/ICC color management, or certify print
  output. Raster-only PDF sources cannot gain new authentic detail.

## Verification

Run from repository root (requires Python Playwright, numpy, Pillow, psd-tools,
PyMuPDF and existing application dependencies):

```sh
CHROMIUM=/path/to/chromium python tests/psd_import_fidelity_browser.py
# Optional: PSD_SOURCE=/private/path/to/source.psd (not committed)
PYTHONPATH=. python -m pytest -q tests/test_pdf_source_render_quality.py tests/test_v20_confirmed_defects.py
node tests/native_photo_inpaint.cjs
```

The browser test uses synthetic layered PSDs and an optional private source,
tests the actual editor, parent iframe handshake and PSD worker, and verifies
physical screen pixels at DPR 1 and 2. The PDF tests use synthetic vector pages;
the source PDF of the reported label remains required for a real high-resolution
comparison. No changes to main or the original PSD.
