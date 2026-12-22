"""Streaming SVG Bitmap Asset Extractor & Optimizer for Large Inkscape/libcdr SVGs."""

import base64
import hashlib
import io
import os
import re
from typing import Dict, Tuple
from PIL import Image

_DATA_URI_RE = re.compile(
    rb'data:image/([a-zA-Z0-9+.-]+);base64,([A-Za-z0-9+/=\r\n\s]+)'
)

_EXT_MAP = {
    "png": "png",
    "jpeg": "jpg",
    "jpg": "jpg",
    "webp": "webp",
    "gif": "gif",
    "bmp": "bmp",
}


def optimize_svg_extract_assets(
    svg_bytes: bytes,
    doc_hash: str,
    static_root: str = None,
) -> Dict:
    """
    Extracts embedded base64 bitmap images from large Inkscape/libcdr SVGs into
    deduplicated static files under static/cdr_assets/<doc_hash>/ and rewrites
    data URIs to /static/cdr_assets/<doc_hash>/<asset_hash>.<ext>.
    Preserves all paths, gradients, text, transforms, and full-res bitmaps.
    """
    if static_root is None:
        static_root = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "static",
        )

    asset_dir = os.path.join(static_root, "cdr_assets", doc_hash)
    os.makedirs(asset_dir, exist_ok=True)

    seen_hashes: Dict[str, str] = {}
    asset_dims: Dict[str, Tuple[int, int]] = {}
    total_found = 0
    dedup_count = 0

    def _replace_match(m: re.Match) -> bytes:
        nonlocal total_found, dedup_count
        total_found += 1
        raw_subtype = m.group(1).decode("ascii", errors="ignore").lower().split("+")[0]
        ext = _EXT_MAP.get(raw_subtype, "png")
        b64_clean = re.sub(rb"\s+", b"", m.group(2))
        try:
            img_bytes = base64.b64decode(b64_clean)
        except Exception:
            return m.group(0)

        h = hashlib.sha256(img_bytes).hexdigest()[:16]
        if h in seen_hashes:
            dedup_count += 1
            return seen_hashes[h].encode("ascii")

        filename = f"{h}.{ext}"
        out_path = os.path.join(asset_dir, filename)
        if not os.path.exists(out_path):
            with open(out_path, "wb") as f:
                f.write(img_bytes)

        url = f"/static/cdr_assets/{doc_hash}/{filename}"
        seen_hashes[h] = url
        try:
            with Image.open(io.BytesIO(img_bytes)) as pim:
                asset_dims[url] = pim.size
        except Exception:
            pass
        return url.encode("ascii")

    optimized_bytes = _DATA_URI_RE.sub(_replace_match, svg_bytes)

    opt_svg_path = os.path.join(asset_dir, "optimized.svg")
    with open(opt_svg_path, "wb") as sf:
        sf.write(optimized_bytes)

    return {
        "optimized_svg_bytes": optimized_bytes,
        "optimized_svg_url": f"/static/cdr_assets/{doc_hash}/optimized.svg",
        "original_svg_bytes": len(svg_bytes),
        "optimized_svg_size": len(optimized_bytes),
        "extracted_assets": len(seen_hashes),
        "deduplicated_assets": dedup_count,
        "total_embedded_images": total_found,
        "asset_dims": asset_dims,
    }
