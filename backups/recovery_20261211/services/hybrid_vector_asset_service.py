"""
Hybrid Vector & Multi-Resolution Raster Asset Engine.

Separates oversized inline base64 raster blobs out of Inkscape/CDR/SVG files
into externalized original-resolution assets + multi-resolution image pyramids,
producing a lightweight `artwork_studio.svg` that preserves 100% of native
vector paths, text, gradients, clipping masks, and groups without triggering
browser OOM ("Aw, Snap!") or falling back to a single low-res preview bitmap.
"""
from __future__ import annotations

import base64
import hashlib
import io
import os
import re
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image

# Matches data:image/<fmt>;base64,<payload> inside SVG attributes
_DATA_URI_RE = re.compile(
    r"""(xlink:href|href)\s*=\s*(["'])data:image/([a-zA-Z0-9.+-]+);base64,([A-Za-z0-9+/=\s]+)\2""",
    re.IGNORECASE,
)

PYRAMID_MAX_EDGES = {
    "thumb": 512,
    "base": 1536,
    "hd": 2560,
}

_EXT_MAP = {
    "png": "png",
    "jpeg": "jpg",
    "jpg": "jpg",
    "webp": "webp",
    "gif": "gif",
    "bmp": "png",
    "tiff": "png",
}


def _safe_ext(mime_sub: str) -> str:
    return _EXT_MAP.get((mime_sub or "png").lower().strip(), "png")


def _build_pyramid_variants(raw_bytes: bytes, ext: str, assets_dir: str, stem: str) -> Dict[str, Any]:
    """Save original raster bytes untouched and build downsampled pyramid levels."""
    orig_name = f"{stem}_orig.{ext}"
    orig_path = os.path.join(assets_dir, orig_name)
    with open(orig_path, "wb") as f:
        f.write(raw_bytes)

    width, height = 0, 0
    levels: Dict[str, str] = {"orig": orig_name}
    try:
        with Image.open(io.BytesIO(raw_bytes)) as im:
            width, height = im.size
            long_edge = max(width, height)
            has_alpha = im.mode in ("RGBA", "LA", "PA") or (
                im.mode == "P" and "transparency" in im.info
            )
            work_im = im.convert("RGBA" if has_alpha else "RGB")

            for lvl_name, max_edge in PYRAMID_MAX_EDGES.items():
                if long_edge <= max_edge:
                    levels[lvl_name] = orig_name
                    continue
                scale = max_edge / float(long_edge)
                nw = max(1, int(round(width * scale)))
                nh = max(1, int(round(height * scale)))
                resized = work_im.resize((nw, nh), Image.Resampling.LANCZOS)
                lvl_name_file = f"{stem}_{lvl_name}.webp"
                lvl_path = os.path.join(assets_dir, lvl_name_file)
                resized.save(lvl_path, format="WEBP", quality=92, method=4)
                levels[lvl_name] = lvl_name_file
    except Exception:
        pass

    return {
        "orig_file": orig_name,
        "width": width,
        "height": height,
        "bytes": len(raw_bytes),
        "levels": levels,
    }


def externalize_svg_raster_assets(
    svg_path: str,
    tpl_id: int,
    force: bool = False,
) -> Dict[str, Any]:
    """
    Create `artwork_studio.svg` alongside `svg_path` by extracting all inline
    base64 `<image>` blobs into `vector/assets/` with multi-resolution pyramids
    and rewriting references to `/api/templates/assets/<tpl_id>/raster/<file>?level=base`.

    The original `artwork.svg` is never modified.
    """
    if not svg_path or not os.path.isfile(svg_path):
        return {"ok": False, "error": "svg_path missing"}

    vector_dir = os.path.dirname(svg_path)
    studio_svg_path = os.path.join(vector_dir, "artwork_studio.svg")
    assets_dir = os.path.join(vector_dir, "assets")

    if (
        not force
        and os.path.isfile(studio_svg_path)
        and os.path.getsize(studio_svg_path) > 100
        and os.path.getmtime(studio_svg_path) >= os.path.getmtime(svg_path)
    ):
        return {
            "ok": True,
            "studio_svg_path": studio_svg_path,
            "studio_bytes": os.path.getsize(studio_svg_path),
            "original_bytes": os.path.getsize(svg_path),
            "cached": True,
        }

    with open(svg_path, "r", encoding="utf-8", errors="ignore") as f:
        svg_text = f.read()

    orig_size = len(svg_text.encode("utf-8", errors="ignore"))
    matches = list(_DATA_URI_RE.finditer(svg_text))
    if not matches:
        # Pure vector SVG with no embedded base64 images
        with open(studio_svg_path, "w", encoding="utf-8") as f:
            f.write(svg_text)
        return {
            "ok": True,
            "studio_svg_path": studio_svg_path,
            "studio_bytes": os.path.getsize(studio_svg_path),
            "original_bytes": orig_size,
            "extracted_count": 0,
            "cached": False,
        }

    os.makedirs(assets_dir, exist_ok=True)
    seen_hashes: Dict[str, Dict[str, Any]] = {}
    extracted: List[Dict[str, Any]] = []
    out_parts: List[str] = []
    last_idx = 0

    for idx, m in enumerate(matches):
        attr_name = m.group(1)
        quote = m.group(2)
        mime_sub = m.group(3)
        b64_payload = re.sub(r"\s+", "", m.group(4))

        out_parts.append(svg_text[last_idx:m.start()])
        last_idx = m.end()

        try:
            raw_bytes = base64.b64decode(b64_payload, validate=False)
        except Exception:
            out_parts.append(m.group(0))
            continue

        if len(raw_bytes) < 4096:
            # Tiny icon/pattern (<4 KB): keep inline to avoid extra HTTP round-trip
            out_parts.append(m.group(0))
            continue

        digest = hashlib.sha256(raw_bytes).hexdigest()[:16]
        if digest in seen_hashes:
            info = seen_hashes[digest]
        else:
            ext = _safe_ext(mime_sub)
            stem = f"img_{len(seen_hashes)}_{digest[:8]}"
            info = _build_pyramid_variants(raw_bytes, ext, assets_dir, stem)
            info["stem"] = stem
            seen_hashes[digest] = info
            extracted.append(info)

        orig_file = info["orig_file"]
        url = f"/api/templates/assets/{tpl_id}/raster/{orig_file}?level=base"
        out_parts.append(f'{attr_name}={quote}{url}{quote}')

    out_parts.append(svg_text[last_idx:])
    new_svg = "".join(out_parts)

    with open(studio_svg_path, "w", encoding="utf-8") as f:
        f.write(new_svg)

    return {
        "ok": True,
        "studio_svg_path": studio_svg_path,
        "studio_bytes": os.path.getsize(studio_svg_path),
        "original_bytes": orig_size,
        "extracted_count": len(extracted),
        "unique_rasters": len(seen_hashes),
        "cached": False,
    }


def resolve_raster_pyramid_file(
    svg_path: str,
    filename: str,
    level: str = "base",
) -> Optional[str]:
    """
    Resolve a requested raster asset `<stem>_orig.<ext>` inside `vector/assets/`
    to the requested pyramid level (`thumb`, `base`, `hd`, `orig`), falling back
    cleanly to the original file if a pyramid level does not exist.
    """
    if not svg_path or not filename:
        return None
    safe_name = os.path.basename(filename)
    if safe_name != filename or ".." in safe_name:
        return None

    assets_dir = os.path.join(os.path.dirname(svg_path), "assets")
    orig_path = os.path.join(assets_dir, safe_name)
    if not os.path.isfile(orig_path):
        return None

    lvl = (level or "base").lower().strip()
    if lvl in PYRAMID_MAX_EDGES and "_orig." in safe_name:
        stem = safe_name.rsplit("_orig.", 1)[0]
        candidate = os.path.join(assets_dir, f"{stem}_{lvl}.webp")
        if os.path.isfile(candidate):
            return candidate

    return orig_path


def extract_pdf_page_as_svg_or_hi_res(pdf_bytes: bytes, page_index: int = 0) -> Dict[str, Any]:
    """
    Extract native vector SVG from a PDF page via PyMuPDF (`fitz`) when possible,
    preserving vector paths and text instead of rasterizing to a low-res bitmap.
    """
    try:
        import fitz

        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        if doc.page_count == 0:
            return {"ok": False, "error": "Empty PDF"}
        page = doc.load_page(min(max(0, page_index), doc.page_count - 1))
        rect = page.rect
        svg_str = page.get_svg_image(text_as_path=False)
        return {
            "ok": True,
            "svg_bytes": svg_str.encode("utf-8"),
            "width_pt": float(rect.width),
            "height_pt": float(rect.height),
            "width_mm": round(float(rect.width) * 25.4 / 72.0, 2),
            "height_mm": round(float(rect.height) * 25.4 / 72.0, 2),
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
