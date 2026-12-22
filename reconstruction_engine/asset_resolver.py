"""Centralized AssetResolver for embedded data URIs, /static/cdr_assets/, and template raster pyramids."""
from __future__ import annotations

import base64
import mimetypes
import os
import re
from typing import Optional, Tuple

_ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_STATIC_DIR = os.path.abspath(os.path.join(_ROOT_DIR, "static"))
_STORAGE_DIR = os.path.abspath(os.path.join(_ROOT_DIR, "storage"))

_TEMPLATE_RASTER_RE = re.compile(
    r"^/api/templates/assets/(\d+)/raster/([^/?#]+)(?:\?.*)?$",
    re.IGNORECASE,
)


def resolve_image_asset(src: str) -> Optional[Tuple[bytes, str, str]]:
    """
    Resolve an image source string into `(raw_bytes, mime_type, data_uri)`.
    Supports:
      - `data:image/<fmt>;base64,<payload>`
      - `/static/...` (e.g. `/static/cdr_assets/...` from svg_asset_optimizer)
      - `/api/templates/assets/<tpl_id>/raster/<filename>`
      - safe local paths inside `static/` or `storage/`
    Returns None if the asset cannot be resolved safely.
    """
    if not src or not isinstance(src, str):
        return None
    s = src.strip()

    if s.startswith("data:image/") and "," in s:
        try:
            header, b64 = s.split(",", 1)
            mime = header.split(":", 1)[1].split(";", 1)[0] or "image/png"
            raw = base64.b64decode(b64)
            return raw, mime, s
        except Exception:
            return None

    abs_path: Optional[str] = None
    m_tpl = _TEMPLATE_RASTER_RE.match(s)
    if m_tpl:
        tpl_id, fname = m_tpl.group(1), os.path.basename(m_tpl.group(2))
        cand_orig = os.path.join(_STORAGE_DIR, "templates", tpl_id, "vector", "assets", fname)
        if os.path.isfile(cand_orig):
            abs_path = cand_orig
    elif s.startswith("/static/"):
        rel = s[len("/static/"):].split("?", 1)[0].lstrip("/\\")
        cand = os.path.abspath(os.path.join(_STATIC_DIR, rel))
        if cand.startswith(_STATIC_DIR + os.sep) and os.path.isfile(cand):
            abs_path = cand
    elif s.startswith("/storage/"):
        rel = s[len("/storage/"):].split("?", 1)[0].lstrip("/\\")
        cand = os.path.abspath(os.path.join(_STORAGE_DIR, rel))
        if cand.startswith(_STORAGE_DIR + os.sep) and os.path.isfile(cand):
            abs_path = cand
    else:
        cand = os.path.abspath(os.path.join(_ROOT_DIR, s.split("?", 1)[0]))
        if (cand.startswith(_STATIC_DIR + os.sep) or cand.startswith(_STORAGE_DIR + os.sep)) and os.path.isfile(cand):
            abs_path = cand

    if not abs_path:
        return None

    try:
        with open(abs_path, "rb") as f:
            raw = f.read()
        mime, _ = mimetypes.guess_type(abs_path)
        mime = mime or "image/png"
        data_uri = f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}"
        return raw, mime, data_uri
    except Exception:
        return None
