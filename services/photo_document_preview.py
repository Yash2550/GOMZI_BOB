"""Bounded, source-derived previews for the native photo workspace.

A preview is not a conversion to editable vector layers. The caller keeps the
original file and may pass it to Design Studio's native reconstruction pipeline.
"""
import io
import math
import zipfile

from PIL import Image

MAX_BYTES = 35 * 1024 * 1024
MAX_PIXELS = 16_000_000
MAX_SIDE = 8192


def render_photo_document(data, filename, dpi=300, *, page_index=0):
    if not data or len(data) > MAX_BYTES:
        raise ValueError("Choose a non-empty document up to 35 MiB.")
    if dpi not in (150, 300, 450, 600):
        raise ValueError("Unsupported preview resolution.")
    ext = filename.rsplit(".", 1)[-1].lower()
    if ext in ("pdf", "ai") and data.startswith(b"%PDF-"):
        import fitz
        with fitz.open(stream=data, filetype="pdf") as doc:
            if doc.needs_pass or not doc.page_count:
                raise ValueError("Encrypted or empty PDF/AI document.")
            if not isinstance(page_index, int) or not 0 <= page_index < doc.page_count:
                raise ValueError("PDF page number is outside the document.")
            page = doc[page_index]
            w, h = page.rect.width, page.rect.height
            if not all(math.isfinite(v) and v > 0 for v in (w, h)):
                raise ValueError("Invalid page dimensions.")
            scale = min(dpi / 72, (MAX_SIDE-2) / max(w,h),
                        math.sqrt((MAX_PIXELS-32000)/(w*h)))
            pix = page.get_pixmap(matrix=fitz.Matrix(scale,scale), alpha=False)
            if pix.width * pix.height > MAX_PIXELS or max(pix.width,pix.height)>MAX_SIDE:
                raise ValueError("Preview exceeds the editor pixel budget.")
            actual = scale*72
            pix.set_dpi(max(1,round(actual)),max(1,round(actual)))
            return pix.tobytes("png"), actual, "pdf-render", doc.page_count
    if ext == "cdr" and data.startswith(b"PK"):
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            for name in ("previews/page1.png","previews/page1.bmp","previews/page1.jpg",
                         "previews/thumbnail.png","previews/thumbnail.bmp"):
                try:
                    item = archive.getinfo(name)
                except KeyError:
                    continue
                if item.file_size > MAX_BYTES:
                    raise ValueError("CDR preview exceeds the size limit.")
                with Image.open(io.BytesIO(archive.read(item))) as im:
                    if im.width*im.height > MAX_PIXELS or max(im.size)>MAX_SIDE:
                        raise ValueError("CDR preview exceeds the pixel budget.")
                    out=io.BytesIO()
                    im.convert("RGBA").save(out,format="PNG")
                    return out.getvalue(), 0, "cdr-preview", 0
        raise ValueError("CDR has no supported embedded preview. Use Design Studio native CDR conversion.")
    raise ValueError("This AI/CDR variant requires the native Design Studio converter or a PDF-compatible export.")
