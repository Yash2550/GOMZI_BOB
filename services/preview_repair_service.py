"""
Preview Repair Service for SavedProject records in GOMZI BOB PRO.
Safely regenerates missing or broken project thumbnails without overwriting edited artwork.
"""
from __future__ import annotations

import base64
import io
import json
import os
from typing import Any, Dict

from PIL import Image, ImageDraw

from models import DesignVersion, SavedProject, TemplateItem, db


def _is_valid_thumb(thumb: str) -> bool:
    if not thumb or not thumb.strip():
        return False
    t = thumb.strip()
    if t.startswith("data:image/"):
        return len(t) > 64
    if t.startswith("/api/") or t.startswith("http://") or t.startswith("https://"):
        return True
    if t.startswith("/static/"):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        return os.path.isfile(os.path.join(root, t.lstrip("/")))
    return os.path.isfile(t)


def _render_canvas_fallback_b64(proj: SavedProject, cj: Dict[str, Any]) -> str:
    """Renders a clean lightweight PNG data-URL preview from saved canvas_json or project metadata."""
    w, h = 640, 260
    bg_hex = (cj.get("background") or proj.container_color or "#F4F8EC")
    if not isinstance(bg_hex, str) or not bg_hex.startswith("#"):
        bg_hex = "#F4F8EC"
    try:
        im = Image.new("RGB", (w, h), bg_hex)
    except Exception:
        im = Image.new("RGB", (w, h), "#F4F8EC")

    draw = ImageDraw.Draw(im)
    # Subtle accent bar
    draw.rectangle([0, 0, w, 14], fill="#84C400")
    draw.rectangle([16, 28, w - 16, h - 18], outline="#D8EBAE", width=2)

    # Render simple rect/text previews from canvas objects if present
    objs = cj.get("objects") or []
    cw = float(cj.get("width") or 1536) or 1536.0
    ch = float(cj.get("height") or 512) or 512.0
    sx, sy = w / cw, h / ch
    for o in objs[:25]:
        if not isinstance(o, dict):
            continue
        otype = (o.get("type") or "").lower()
        left = float(o.get("left") or 0) * sx
        top = float(o.get("top") or 0) * sy
        fill = o.get("fill") if isinstance(o.get("fill"), str) and o.get("fill").startswith("#") else "#233020"
        if otype == "rect":
            rw = float(o.get("width") or 80) * float(o.get("scaleX") or 1) * sx
            rh = float(o.get("height") or 40) * float(o.get("scaleY") or 1) * sy
            try:
                draw.rectangle([left, top, left + rw, top + rh], fill=fill)
            except Exception:
                pass
        elif otype in ("text", "i-text", "textbox"):
            txt = str(o.get("text") or "")[:40]
            try:
                draw.text((max(24, left), max(36, top)), txt, fill=fill)
            except Exception:
                pass

    # Ensure title/brand label is visible when canvas had no drawable objects
    if not objs:
        fg = "#FFFFFF" if bg_hex.lower() in ("#18181b", "#181a1c", "#202820", "#11151b") else "#233020"
        draw.text((32, 85), (proj.brand_name or "GOMZI NUTRITION")[:36], fill="#84C400")
        draw.text((32, 115), (proj.title or "Packaging Design")[:44], fill=fg)
        draw.text((32, 150), (proj.packaging_type or proj.container or "Supplement Label")[:48], fill="#667361")

    buf = io.BytesIO()
    im.save(buf, format="PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def repair_missing_project_previews() -> Dict[str, Any]:
    """Repairs missing/broken SavedProject thumbnails in priority order without altering artwork."""
    projects = SavedProject.query.all()
    checked = len(projects)
    repaired = 0
    already_ok = 0
    details = []

    for proj in projects:
        if _is_valid_thumb(proj.thumbnail or ""):
            already_ok += 1
            continue

        cj: Dict[str, Any] = {}
        try:
            cj = json.loads(proj.canvas_json or "{}")
            if not isinstance(cj, dict):
                cj = {}
        except Exception:
            cj = {}

        new_thumb = ""
        source = ""

        # Priority 1: Latest DesignVersion thumbnail
        latest_v = (
            DesignVersion.query.filter_by(project_id=proj.id)
            .order_by(DesignVersion.version_number.desc())
            .first()
        )
        if latest_v and _is_valid_thumb(latest_v.thumbnail or ""):
            new_thumb = latest_v.thumbnail
            source = "design_version"

        # Priority 2: backgroundImageUrl or svgUrl in canvas_json
        if not new_thumb:
            bg_url = cj.get("backgroundImageUrl") or ""
            if _is_valid_thumb(bg_url):
                new_thumb = bg_url
                source = "canvas_background_url"

        # Priority 3: Matching published TemplateItem preview
        if not new_thumb and proj.title:
            tpl = TemplateItem.query.filter(
                TemplateItem.is_active == True,  # noqa: E712
                TemplateItem.publication_status == "published",
                TemplateItem.title.ilike(f"%{proj.title.strip()}%"),
                TemplateItem.preview_path != "",
            ).first()
            if tpl:
                new_thumb = f"/api/templates/assets/{tpl.id}/preview"
                source = f"template_fallback:{tpl.id}"

        # Priority 4: Render clean preview from canvas_json / project metadata
        if not new_thumb:
            new_thumb = _render_canvas_fallback_b64(proj, cj)
            source = "rendered_fallback"

        proj.thumbnail = new_thumb
        repaired += 1
        details.append({"id": proj.id, "title": proj.title, "source": source})

    if repaired:
        db.session.commit()

    return {
        "checked": checked,
        "already_ok": already_ok,
        "repaired": repaired,
        "details": details,
    }
