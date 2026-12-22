"""
Font analysis, studio font matching, system TTF lookup, and FontTools glyph-to-SVG outlining.
Never claims exact proprietary font identification when using closest available matches.
"""

import os
from functools import lru_cache
import cv2
import numpy as np

try:
    from fontTools.ttLib import TTFont
    from fontTools.pens.svgPathPen import SVGPathPen
    from fontTools.pens.transformPen import TransformPen
    _HAS_FONTTOOLS = True
except ImportError:
    TTFont = None  # type: ignore
    SVGPathPen = None  # type: ignore
    TransformPen = None  # type: ignore
    _HAS_FONTTOOLS = False

WIN_FONTS_DIR = r"C:\Windows\Fonts"

# Closest local TTF equivalents on Windows for Studio webfont families
STUDIO_TO_LOCAL_TTF = {
    "Montserrat": {
        "regular": ["montserrat-regular.ttf", "segoeui.ttf", "calibri.ttf", "arial.ttf"],
        "bold": ["montserrat-bold.ttf", "segoeuib.ttf", "calibrib.ttf", "arialbd.ttf"],
        "italic": ["segoeuii.ttf", "calibrii.ttf", "ariali.ttf"],
        "bold_italic": ["segoeuiz.ttf", "calibriz.ttf", "arialbi.ttf"],
    },
    "Inter": {
        "regular": ["inter-regular.ttf", "segoeui.ttf", "calibri.ttf", "arial.ttf"],
        "bold": ["inter-bold.ttf", "segoeuib.ttf", "calibrib.ttf", "arialbd.ttf"],
        "italic": ["segoeuii.ttf", "calibrii.ttf", "ariali.ttf"],
        "bold_italic": ["segoeuiz.ttf", "calibriz.ttf", "arialbi.ttf"],
    },
    "Oswald": {
        "regular": ["bahnschrift.ttf", "arialn.ttf", "arial.ttf"],
        "bold": ["impact.ttf", "bahnschrift.ttf", "arialnb.ttf", "arialbd.ttf"],
        "italic": ["arialni.ttf", "ariali.ttf"],
        "bold_italic": ["arialnbi.ttf", "arialbi.ttf"],
    },
    "Bebas Neue": {
        "regular": ["impact.ttf", "bahnschrift.ttf", "arialbd.ttf"],
        "bold": ["impact.ttf", "bahnschrift.ttf", "arialbd.ttf"],
        "italic": ["arialbi.ttf"],
        "bold_italic": ["arialbi.ttf"],
    },
    "Anton": {
        "regular": ["impact.ttf", "ariblk.ttf", "arialbd.ttf"],
        "bold": ["impact.ttf", "ariblk.ttf", "arialbd.ttf"],
        "italic": ["arialbi.ttf"],
        "bold_italic": ["arialbi.ttf"],
    },
    "Cinzel": {
        "regular": ["georgia.ttf", "times.ttf", "palab.ttf"],
        "bold": ["georgiab.ttf", "timesbd.ttf"],
        "italic": ["georgiai.ttf", "timesi.ttf"],
        "bold_italic": ["georgiaz.ttf", "timesbi.ttf"],
    },
}


@lru_cache(maxsize=1)
def _list_win_fonts_lower() -> dict[str, str]:
    out = {}
    search_dirs = [WIN_FONTS_DIR, "/usr/share/fonts", "/usr/local/share/fonts"]
    root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    search_dirs.extend([
        os.path.join(root_dir, "fonts"),
        os.path.join(root_dir, "static", "fonts"),
    ])
    try:
        import matplotlib  # type: ignore
        search_dirs.append(os.path.join(os.path.dirname(matplotlib.__file__), "mpl-data", "fonts", "ttf"))
    except Exception:
        pass
    for sdir in search_dirs:
        if not sdir or not os.path.isdir(sdir):
            continue
        for r, _, files in os.walk(sdir):
            for fname in files:
                if fname.lower().endswith((".ttf", ".otf")):
                    out.setdefault(fname.lower(), os.path.join(r, fname))
    return out


def get_ttf_path_for_studio_font(font_family: str = "Montserrat", bold: bool = False, italic: bool = False) -> str | None:
    """Resolves the closest authorized local TTF file from the SQLite Font Registry or system/project fonts."""
    try:
        from services.font_registry_service import resolve_font_face
        rec = resolve_font_face(
            family=font_family,
            italic=italic,
            weight=700 if bold else 400,
        )
        if rec and rec.get("file_path") and os.path.isfile(rec["file_path"]):
            return rec["file_path"]
    except Exception:
        pass

    fonts = _list_win_fonts_lower()
    if not fonts:
        return None
    # Direct normalized filename match first (e.g. 'DejaVu Sans' -> 'dejavusans.ttf' / 'dejavusans-bold.ttf')
    norm_fam = "".join(ch for ch in (font_family or "").lower() if ch.isalnum())
    if norm_fam:
        want_bold = bool(bold)
        want_ital = bool(italic)
        best_direct = None
        best_score = -1
        for fname_l, fpath in fonts.items():
            base = "".join(ch for ch in os.path.splitext(fname_l)[0] if ch.isalnum())
            if norm_fam in base:
                has_b = "bold" in fname_l or fname_l.endswith("bd.ttf") or fname_l.endswith("b.ttf")
                has_i = "italic" in fname_l or "oblique" in fname_l or fname_l.endswith("i.ttf")
                sc = 10 - abs(int(has_b) - int(want_bold)) * 4 - abs(int(has_i) - int(want_ital)) * 4
                if sc > best_score:
                    best_score = sc
                    best_direct = fpath
        if best_direct:
            return best_direct

    fam = font_family if font_family in STUDIO_TO_LOCAL_TTF else "Inter"
    style_key = "bold_italic" if (bold and italic) else ("bold" if bold else ("italic" if italic else "regular"))
    candidates = STUDIO_TO_LOCAL_TTF.get(fam, STUDIO_TO_LOCAL_TTF["Inter"]).get(style_key, [])
    for c in candidates + ["arialbd.ttf" if bold else "arial.ttf", "calibri.ttf", "segoeui.ttf"]:
        if c.lower() in fonts:
            return fonts[c.lower()]
    return next(iter(fonts.values()), None)


@lru_cache(maxsize=16)
def _load_cached_ttfont(ttf_path: str) -> TTFont:
    return TTFont(ttf_path)


def _extract_fg_binary_mask(roi_bgr: np.ndarray) -> np.ndarray:
    """Extract binary foreground glyph mask (1 = ink, 0 = background) using border-aware Otsu."""
    gray = cv2.cvtColor(roi_bgr, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape[:2]
    if h >= 4 and w >= 4:
        border = np.concatenate([gray[0, :], gray[-1, :], gray[:, 0], gray[:, -1]])
        bg_luma = float(np.median(border))
    else:
        bg_luma = float(np.median(gray))
    _, th = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    # Foreground is opposite polarity of border background
    if bg_luma >= 128:
        fg = (th == 0).astype(np.uint8)
    else:
        fg = (th == 255).astype(np.uint8)
    return fg


def _detect_italic_slant(fg_mask: np.ndarray) -> tuple[bool, float]:
    """
    Detect italic slant by shearing the tightly-cropped foreground glyph mask across
    [-8..+19] degrees and measuring padding-invariant vertical stem concentration.
    """
    ys, xs = np.where(fg_mask > 0)
    if len(ys) < 25:
        return False, 0.0
    fg = fg_mask[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    h, w = fg.shape[:2]
    if h < 10 or w < 14:
        return False, 0.0

    sc = max(1.0, 48.0 / float(h))
    fg_work = cv2.resize(fg, (max(24, int(round(w * sc))), int(round(h * sc))), interpolation=cv2.INTER_NEAREST)
    wh, ww = fg_work.shape[:2]

    def _stem_score(deg: float) -> float:
        if abs(deg) < 0.1:
            sheared = fg_work
        else:
            k = float(np.tan(np.deg2rad(deg)))
            pad_x = int(abs(k) * wh) + 4
            M = np.float32([[1.0, k, pad_x - k * wh * 0.5], [0.0, 1.0, 0.0]])
            sheared = cv2.warpAffine(fg_work, M, (ww + 2 * pad_x, wh), flags=cv2.INTER_NEAREST)
        proj = np.sum(sheared, axis=0, dtype=np.float32)
        nz = proj[proj > 0]
        if nz.size == 0:
            return 0.0
        return float(np.mean(nz ** 2)) / max(1.0, float(np.mean(nz)))

    s0 = _stem_score(0.0)
    s_neg7 = _stem_score(-7.0)
    best_deg = 0.0
    best_s = s0
    for deg in (4.0, 7.0, 10.0, 13.0, 16.0, 19.0):
        s = _stem_score(deg)
        if s > best_s:
            best_s = s
            best_deg = deg

    s_pos7 = _stem_score(7.0)
    is_italic = best_deg >= 4.0 and best_s > s0 * 1.01 and s_pos7 > s_neg7 * 1.12
    return is_italic, best_deg if is_italic else 0.0


def _detect_serif_presence(fg_mask: np.ndarray, slant_deg: float = 0.0) -> tuple[bool, float]:
    """
    Estimate serif characteristics on tightly-cropped (and de-slanted if italic)
    glyph ink by comparing terminal serif width at baseline/cap-height vs mid-stem.
    """
    ys, xs = np.where(fg_mask > 0)
    if len(ys) < 30:
        return False, 0.0
    fg = fg_mask[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    h, w = fg.shape[:2]
    if h < 12 or w < 20:
        return False, 0.0

    sc = max(1.0, 48.0 / float(h))
    fg = cv2.resize(fg, (max(24, int(round(w * sc))), int(round(h * sc))), interpolation=cv2.INTER_NEAREST)
    if abs(slant_deg) >= 3.0:
        fh, fw = fg.shape[:2]
        k = float(np.tan(np.deg2rad(slant_deg)))
        pad_x = int(abs(k) * fh) + 4
        M = np.float32([[1.0, k, pad_x - k * fh * 0.5], [0.0, 1.0, 0.0]])
        fg = cv2.warpAffine(fg, M, (fw + 2 * pad_x, fh), flags=cv2.INTER_NEAREST)
    fh, fw = fg.shape[:2]

    top_band = fg[0:max(2, int(fh * 0.16)), :]
    mid_band = fg[int(fh * 0.40):int(fh * 0.60), :]
    bot_band = fg[int(fh * 0.80):fh, :]

    def _avg_run_len(band: np.ndarray) -> float:
        if band.size == 0:
            return 0.0
        runs = np.sum(band, axis=1)
        trans = np.sum(np.abs(np.diff(band.astype(np.int8), axis=1)) > 0, axis=1)
        valid = trans > 0
        if not np.any(valid):
            return 0.0
        return float(np.mean(runs[valid] / np.maximum(1.0, trans[valid] * 0.5)))

    mid_run = _avg_run_len(mid_band)
    top_run = _avg_run_len(top_band)
    bot_run = _avg_run_len(bot_band)
    term_run = max(top_run, bot_run)
    min_term_run = min(top_run, bot_run)

    # Wide horizontal crossbars (e.g. sans-serif E, F, L, T, Z, S) produce large
    # top/bottom runs relative to mid_run; true serifs are localized terminal projections
    # rather than full-width bars, and rarely exceed 2.4x mid_run on both bands unless
    # they are sans-serif crossbars. Check terminal-to-height compactness too.
    serif_score = 0.0
    if mid_run > 0.5:
        if 1.24 <= (top_run / mid_run) <= 2.15 and 1.24 <= (bot_run / mid_run) <= 2.15:
            serif_score += 0.70
        elif 1.52 <= (term_run / mid_run) <= 2.35 and 1.05 <= (min_term_run / mid_run) <= 1.95:
            serif_score += 0.60
    return serif_score >= 0.55, round(min(1.0, serif_score), 2)


def _analyze_text_effects(roi_bgr: np.ndarray, fg_mask: np.ndarray) -> dict:
    """
    Estimates metallic/gradient fill, drop shadow, and outline characteristics
    from the original raster glyph pixels so stylized headlines (PRE, WORKOUT)
    retain their visual depth instead of flattening to a single solid color.
    """
    out = {
        "fillType": "solid",
        "gradientColors": None,
        "shadow": None,
        "stroke": None,
        "strokeWidth": 0,
    }
    if roi_bgr is None or roi_bgr.size < 16 or fg_mask is None:
        return out
    ys, xs = np.where(fg_mask > 0)
    if len(ys) < 24:
        return out

    y_min, y_max = int(ys.min()), int(ys.max())
    gh = max(3, y_max - y_min + 1)
    rgb = cv2.cvtColor(roi_bgr, cv2.COLOR_BGR2RGB).astype(np.float32)

    def _band_hex(y0: int, y1: int) -> tuple[str, float, float]:
        mask_b = (fg_mask > 0) & (np.arange(fg_mask.shape[0])[:, None] >= y0) & (np.arange(fg_mask.shape[0])[:, None] <= y1)
        pts = rgb[mask_b]
        if len(pts) < 4:
            pts = rgb[fg_mask > 0]
        med = np.median(pts, axis=0)
        lum = float(0.299 * med[0] + 0.587 * med[1] + 0.114 * med[2])
        sat = float(np.max(med) - np.min(med))
        hx = "#{:02x}{:02x}{:02x}".format(
            int(np.clip(med[0], 0, 255)),
            int(np.clip(med[1], 0, 255)),
            int(np.clip(med[2], 0, 255)),
        )
        return hx, lum, sat

    t_hex, t_lum, t_sat = _band_hex(y_min, y_min + max(1, int(gh * 0.33)))
    m_hex, m_lum, m_sat = _band_hex(y_min + int(gh * 0.34), y_min + max(2, int(gh * 0.66)))
    b_hex, b_lum, b_sat = _band_hex(y_min + int(gh * 0.67), y_max)

    lum_span = max(t_lum, m_lum, b_lum) - min(t_lum, m_lum, b_lum)
    rgb_span = max(
        float(np.linalg.norm(np.array([int(t_hex[1:3], 16), int(t_hex[3:5], 16), int(t_hex[5:7], 16)]) -
                             np.array([int(b_hex[1:3], 16), int(b_hex[3:5], 16), int(b_hex[5:7], 16)]))),
        float(np.linalg.norm(np.array([int(t_hex[1:3], 16), int(t_hex[3:5], 16), int(t_hex[5:7], 16)]) -
                             np.array([int(m_hex[1:3], 16), int(m_hex[3:5], 16), int(m_hex[5:7], 16)]))),
    )
    avg_sat = (t_sat + m_sat + b_sat) / 3.0
    if lum_span >= 16.0 or rgb_span >= 28.0:
        out["fillType"] = "metallic" if (avg_sat < 55.0 and m_lum != t_lum) else "gradient"
        out["gradientColors"] = [t_hex, m_hex, b_hex]

    # Check bottom-right drop shadow around glyph perimeter
    h, w = fg_mask.shape[:2]
    if h >= 10 and w >= 10:
        lum_img = 0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]
        shifted = np.zeros_like(fg_mask)
        shifted[2:, 2:] = fg_mask[:-2, :-2]
        shadow_zone = (shifted > 0) & (fg_mask == 0)
        bg_zone = (cv2.dilate(fg_mask, np.ones((5, 5), np.uint8), iterations=1) == 0)
        if np.sum(shadow_zone) >= 8 and np.sum(bg_zone) >= 12:
            sh_lum = float(np.median(lum_img[shadow_zone]))
            bg_lum = float(np.median(lum_img[bg_zone]))
            if bg_lum - sh_lum >= 26.0:
                out["shadow"] = {"color": "rgba(0,0,0,0.55)", "blur": 6, "offsetX": 2, "offsetY": 3}

    return out


@lru_cache(maxsize=48)
def _load_cached_pil_font(file_path: str, px_size: int):
    from PIL import ImageFont
    return ImageFont.truetype(file_path, px_size)


@lru_cache(maxsize=1)
def _get_shortlist_faces() -> dict[tuple[bool, int], list[dict]]:
    return {}


@lru_cache(maxsize=16)
def _get_shortlist_faces_cached(italic: bool, weight: int) -> tuple[dict, ...]:
    try:
        from services.font_registry_service import resolve_font_face
    except Exception:
        return ()
    seen_ids: set[str] = set()
    cands: list[dict] = []
    for fam in (
        "Barlow Condensed", "Roboto Condensed", "Archivo Narrow", "Oswald", "Bebas Neue", "Teko",
        "Swis721 Cn BT", "Swis721 BlkCn BT", "Humnst777 Cn BT", "Humnst777 BlkCn BT", "Square721 Cn BT",
        "Lora", "Playfair Display", "Noto Serif", "EB Garamond",
        "Cormorant Garamond", "Crimson Pro", "Merriweather",
        "Impact", "Swis721 BlkCn BT", "Swis721 Cn BT", "Swis721 Blk BT", "Swis721 Hv BT",
        "Bahnschrift", "Franklin Gothic Medium",
        "Inter", "Montserrat", "Roboto", "Poppins",
        "Anton", "Archivo Black", "Plus Jakarta Sans", "Raleway", "Open Sans", "Lato",
    ):
        rec = resolve_font_face(family=fam, italic=italic, weight=weight)
        if not rec and weight >= 700:
            rec = resolve_font_face(family=fam, italic=italic, weight=400)
        if rec and rec["face_id"] not in seen_ids and os.path.isfile(rec["file_path"]):
            seen_ids.add(rec["face_id"])
            cands.append(rec)
    # Also include any indexed condensed faces (width_class <= 4) such as Arial Narrow
    try:
        from services.font_registry_service import query_fonts
        for c in query_fonts(style="italic" if italic else "normal", limit=40):
            if int(c.get("width_class", 5)) <= 4 and c["face_id"] not in seen_ids and os.path.isfile(c["file_path"]):
                seen_ids.add(c["face_id"])
                cands.append(c)
    except Exception:
        pass
    return tuple(cands)


def _match_glyph_candidates(
    fg_mask: np.ndarray,
    text_str: str,
    italic: bool,
    weight: int,
    is_condensed: bool = False,
    is_serif: bool = False,
) -> list[dict]:
    """
    Shortlist candidate font faces from the SQLite registry (serif + sans + display),
    render `text_str` with PIL/FreeType, and score cosine glyph similarity + aspect fit.
    """
    clean_txt = (text_str or "").strip()
    if not clean_txt or len(clean_txt) > 64:
        return []
    ys, xs = np.where(fg_mask > 0)
    if len(ys) < 20:
        return []
    fg = fg_mask[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    th, tw = fg.shape
    if th < 14 or tw < 14:
        return []

    try:
        from PIL import Image, ImageDraw
    except Exception:
        return []

    cands = _get_shortlist_faces_cached(italic, weight)
    if not cands:
        return []

    a = fg.astype(np.float32)
    a_norm = float(np.linalg.norm(a))
    if a_norm < 1e-3:
        return []

    scored: list[tuple[float, dict]] = []
    for rec in cands:
        try:
            fnt = _load_cached_pil_font(rec["file_path"], max(14, int(round(th * 1.15))))
            tmp = Image.new("L", (max(tw * 2, 120), max(th * 2, 64)), 0)
            ImageDraw.Draw(tmp).text((10, 10), clean_txt, font=fnt, fill=255)
            arr = np.array(tmp)
            ry, rx = np.where(arr > 96)
            if len(ry) < 10:
                continue
            crop = (arr[ry.min():ry.max() + 1, rx.min():rx.max() + 1] > 96).astype(np.float32)
            aspect_diff = abs((crop.shape[1] / max(1, crop.shape[0])) - (tw / max(1, th)))
            resized = cv2.resize(crop, (tw, th), interpolation=cv2.INTER_AREA)
            sim = float(np.sum(a * resized) / max(1e-5, a_norm * float(np.linalg.norm(resized)))) - 0.14 * aspect_diff
            fam_low = f"{rec.get('family', '')} {rec.get('subfamily', '')}".lower()
            face_condensed = int(rec.get("width_class", 5)) <= 4 or any(k in fam_low for k in ("condensed", "narrow", "cn ", "oswald", "bebas", "teko"))
            if is_condensed:
                sim += 0.08 if face_condensed else -0.06
            elif face_condensed and not is_condensed:
                sim -= 0.04
            face_italic = str(rec.get("style", "")).lower() == "italic" or "italic" in fam_low
            if italic:
                sim += 0.08 if face_italic else -0.10
            elif face_italic:
                sim -= 0.08
            # Prevent unrelated serif substitution (e.g. Playfair Display) on sans-serif/display text
            if bool(rec.get("is_serif")) != bool(is_serif):
                sim -= 0.22
            scored.append((sim, rec))
        except Exception:
            continue

    scored.sort(key=lambda item: item[0], reverse=True)
    out: list[dict] = []
    for sim, rec in scored[:5]:
        out.append({
            "face_id": rec["face_id"],
            "family": rec["family"],
            "subfamily": rec["subfamily"],
            "style": rec["style"],
            "weight": rec["weight"],
            "is_serif": bool(rec["is_serif"]),
            "score": round(max(0.0, min(1.0, sim)), 3),
            "url": f"/api/fonts/file/{rec['face_id']}",
            "license": rec["license"],
        })
    return out


def match_font_for_region(
    img_bgr: np.ndarray,
    bx: int,
    by: int,
    bw: int,
    bh: int,
    text_str: str,
    role: str = "",
    angle: float = 0.0,
) -> dict:
    """
    Analyzes glyph slant (italic vs normal), serif vs sans-serif terminals,
    stroke ink density (weight), and aspect proportions, then queries the
    SQLite Font Registry for the closest verified individual font faces.
    """
    from reconstruction_engine.display_typography_engine import (
        classify_display_typography,
        rectify_rotated_crop,
    )

    h, w = img_bgr.shape[:2]
    x1 = max(0, bx)
    y1 = max(0, by)
    x2 = min(w, bx + max(1, bw))
    y2 = min(h, by + max(1, bh))
    if abs(angle) >= 1.5:
        roi, _ = rectify_rotated_crop(img_bgr, bx, by, bw, bh, angle_deg=angle, pad=4)
    else:
        roi = img_bgr[y1:y2, x1:x2]

    ink_ratio = 0.25
    is_bold = False
    is_italic = False
    slant_deg = 0.0
    is_serif = False
    serif_score = 0.0

    if roi.size >= 16:
        fg = _extract_fg_binary_mask(roi)
        ink_ratio = float(np.sum(fg)) / float(max(1, fg.size))
        is_bold = ink_ratio > 0.32 or role in ("product_title", "strength_badge", "section_heading")
        is_italic, slant_deg = _detect_italic_slant(fg)
        is_serif, serif_score = _detect_serif_presence(fg, slant_deg=slant_deg)

    clean_len = max(1, len(text_str.strip()))
    avg_char_w = bw / float(clean_len)
    char_ratio = avg_char_w / max(1.0, float(bh))
    is_condensed = char_ratio < 0.56

    weight_num = 800 if (role == "product_title" or ink_ratio > 0.36) else (700 if is_bold else 400)
    font_style = "italic" if is_italic else "normal"

    is_upper = text_str.strip().isupper() and len(text_str.strip()) >= 3
    if is_condensed and is_upper and serif_score < 0.85:
        is_serif = False
    if is_serif:
        preferred_family = "Playfair Display" if (bh >= 24 or is_bold) else "Lora"
        conf = 0.80 if is_italic else 0.76
    elif role == "product_title" or (is_upper and bh >= 26):
        if is_condensed:
            preferred_family = "Swis721 Cn BT" if is_italic else "Impact"
        else:
            preferred_family = "Swis721 Blk BT" if is_bold else "Montserrat"
        conf = 0.78
    elif role in ("section_heading", "nutrition_header", "strength_badge") or (is_bold and is_upper):
        preferred_family = "Swis721 Cn BT" if is_condensed else "Montserrat"
        conf = 0.76
    else:
        preferred_family = "Swis721 Cn BT" if is_condensed else "Inter"
        conf = 0.74 if is_condensed else 0.72

    face_id = ""
    font_file_url = ""
    candidates: list[dict] = []
    if roi.size >= 16:
        glyph_cands = _match_glyph_candidates(
            fg, text_str, italic=is_italic, weight=weight_num, is_condensed=is_condensed, is_serif=is_serif
        )
        if glyph_cands and glyph_cands[0]["score"] >= 0.45:
            top = glyph_cands[0]
            if bool(top["is_serif"]) == bool(is_serif) or top["score"] >= 0.78 or (is_italic and top.get("style") == "italic" and top["score"] >= 0.60):
                preferred_family = top["family"]
                face_id = top["face_id"]
                font_file_url = top["url"]
                is_serif = bool(top["is_serif"])
                conf = max(conf, min(0.95, top["score"]))
            candidates = glyph_cands

    try:
        from services.font_registry_service import resolve_font_face, query_fonts
        if not face_id:
            best_face = resolve_font_face(
                family=preferred_family,
                is_serif=is_serif,
                italic=is_italic,
                weight=weight_num,
            )
            if best_face:
                preferred_family = best_face["family"]
                face_id = best_face["face_id"]
                font_file_url = f"/api/fonts/file/{face_id}"
        if not candidates:
            cat = "serif" if is_serif else ("display" if is_condensed else "sans-serif")
            for c in query_fonts(category=cat, style=font_style, limit=4):
                candidates.append({
                    "face_id": c["face_id"],
                    "family": c["family"],
                    "subfamily": c["subfamily"],
                    "style": c["style"],
                    "weight": c["weight"],
                    "url": f"/api/fonts/file/{c['face_id']}",
                    "license": c["license"],
                })
    except Exception:
        pass

    text_effects = _analyze_text_effects(roi, fg) if roi.size >= 16 else {"fillType": "solid"}
    disp_info = classify_display_typography(
        bw=bw, bh=bh, text_str=text_str, angle_deg=angle,
        is_italic=is_italic, is_condensed=is_condensed, role=role,
    )
    conf_rounded = round(conf, 2)
    conf_level = "high" if conf_rounded >= 0.72 else ("medium" if conf_rounded >= 0.50 else "low")

    return {
        "fontFamily": preferred_family,
        "fontWeight": str(weight_num),
        "fontStyle": font_style,
        "fontFaceId": face_id,
        "fontFileUrl": font_file_url,
        "isSerif": bool(is_serif),
        "isCondensed": bool(is_condensed),
        "italicSlantDeg": round(slant_deg, 1),
        "fontCandidates": candidates,
        "textEffects": text_effects,
        "typographyClass": disp_info["typographyClass"],
        "isDisplayTypography": disp_info["isDisplay"],
        "charSpacing": int(round(max(0, (char_ratio - 0.65) * 140))) if char_ratio > 0.78 else 0,
        "fontMatchConfidence": conf_rounded,
        "fontMatchConfidenceLevel": conf_level,
        "fontMatchLowConfidence": conf_rounded < 0.50,
        "fontMatchNote": (
            f"Estimated {'serif' if is_serif else 'sans-serif'} {font_style} "
            f"'{preferred_family}' (slant={slant_deg:.1f}deg, serif={serif_score:.2f}, ink={ink_ratio:.2f})"
        ),
    }


def text_to_svg_path_d(
    text: str,
    font_size: float,
    x: float,
    y_baseline: float,
    font_family: str = "Montserrat",
    bold: bool = False,
    italic: bool = False,
    letter_spacing: float = 0.0,
) -> tuple[str, float]:
    """
    Converts a text string into true cubic/quadratic SVG glyph vector <path d="...">
    using FontTools SVGPathPen and an authorized local TTF file.
    Returns (path_d, total_advance_px).
    """
    if not _HAS_FONTTOOLS:
        return "", 0.0
    ttf_path = get_ttf_path_for_studio_font(font_family, bold=bold, italic=italic)
    if not ttf_path:
        return "", 0.0

    font = _load_cached_ttfont(ttf_path)
    upem = float(font["head"].unitsPerEm or 1000)
    scale = float(font_size) / upem
    cmap = font.getBestCmap() or {}
    hmtx = font["hmtx"]
    glyph_set = font.getGlyphSet()

    parts = []
    cursor_x = float(x)
    for ch in text:
        code = ord(ch)
        gname = cmap.get(code)
        if not gname:
            gname = ".notdef"
        try:
            adv_units, _ = hmtx[gname]
        except Exception:
            adv_units = upem * 0.5

        if gname in glyph_set and not ch.isspace():
            pen = SVGPathPen(glyph_set)
            tpen = TransformPen(pen, (scale, 0, 0, -scale, cursor_x, y_baseline))
            glyph_set[gname].draw(tpen)
            d_str = pen.getCommands()
            if d_str:
                parts.append(d_str)

        cursor_x += adv_units * scale + letter_spacing

    return " ".join(parts), cursor_x - float(x)
