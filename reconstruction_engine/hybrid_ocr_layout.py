"""
Hybrid Multi-Scale Tiled OCR + AI Vision Document Understanding Engine.

Combines:
1. High-resolution upscaled overlapping tiled EasyOCR + inverted pill pass (works offline).
2. Optional configured Multimodal Vision JSON readout (Gemini 2.5 Flash / GPT-4o-mini)
   strictly grounded against OpenCV ink/edge bounding boxes (zero hallucinated elements).
3. Exact foreground text color sampling, line/column merging, multi-line paragraph preservation,
   font matching, and explicit low-confidence flagging.
"""

import os
import json
import re
import math
import time
import hashlib
import base64
from functools import lru_cache
from dotenv import load_dotenv

import cv2
import numpy as np

load_dotenv(override=False)

from canva_pro_tools import get_easyocr_reader, extract_robust_text_color
from .font_matcher import match_font_for_region
from .ocr_router import route_and_fuse_ocr
from .resolution_policy import ocr_work_scale

_OCR_CACHE: dict[str, dict] = {}
_GEMINI_EXHAUSTED_UNTIL: dict[str, float] = {}
_OPENAI_DISABLED: bool = False
_VISION_DISK_CACHE_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "static", "reconstruction_cache", "vision_cache",
)


def _sample_text_ink_color(img_bgr: np.ndarray, bx: int, by: int, bw: int, bh: int) -> str:
    """Extracts true ink color by picking the Otsu cluster farthest from local border background."""
    h, w = img_bgr.shape[:2]
    x1, y1 = max(0, bx), max(0, by)
    x2, y2 = min(w, bx + max(1, bw)), min(h, by + max(1, bh))
    roi = img_bgr[y1:y2, x1:x2]
    if roi.size < 9:
        return "#1e293b"

    # Outer 2px border estimate (or immediate margin around tight glyph bbox)
    ox1, oy1 = max(0, x1 - 4), max(0, y1 - 4)
    ox2, oy2 = min(w, x2 + 4), min(h, y2 + 4)
    outer = img_bgr[oy1:oy2, ox1:ox2]
    top_strip = outer[:2, :].reshape(-1, 3)
    bot_strip = outer[-2:, :].reshape(-1, 3)
    left_strip = outer[:, :2].reshape(-1, 3)
    right_strip = outer[:, -2:].reshape(-1, 3)
    border_px = np.concatenate([top_strip, bot_strip, left_strip, right_strip], axis=0)
    bg_col = np.median(border_px, axis=0)

    gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
    _, th = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    px_hi = roi[th == 255]
    px_lo = roi[th == 0]
    if len(px_hi) == 0 or len(px_lo) == 0:
        return extract_robust_text_color(img_bgr, bx, by, bw, bh)

    med_hi = np.median(px_hi, axis=0)
    med_lo = np.median(px_lo, axis=0)
    d_hi = float(np.linalg.norm(med_hi - bg_col))
    d_lo = float(np.linalg.norm(med_lo - bg_col))
    fg_med = med_hi if d_hi >= d_lo else med_lo

    # Only prefer lighter cluster when the darker cluster is close to background (true white-on-dark),
    # NEVER override black text on a saturated red/colored banner when `d_lo` is clearly distinct!
    bg_luma = float(0.114 * bg_col[0] + 0.587 * bg_col[1] + 0.299 * bg_col[2])
    if bg_luma < 90 and d_lo < 32 and d_hi > 55:
        fg_med = med_hi
    elif bg_luma >= 180 and min(d_hi, d_lo) < 25 and max(d_hi, d_lo) >= 35:
        fg_med = med_hi if d_hi >= d_lo else med_lo

    b, g, r = [int(max(0, min(255, round(c)))) for c in fg_med]
    return f"#{r:02x}{g:02x}{b:02x}"


def _estimate_visual_line_count(img_bgr: np.ndarray, bx: int, by: int, bw: int, bh: int, explicit_lines: int, txt: str = "") -> int:
    """Counts visual horizontal text rows in crop via ink projection + geometric fallback for tight paragraphs."""
    if explicit_lines > 1:
        return explicit_lines
    h, w = img_bgr.shape[:2]
    x1, y1 = max(0, bx), max(0, by)
    x2, y2 = min(w, bx + max(1, bw)), min(h, by + max(1, bh))
    roi = img_bgr[y1:y2, x1:x2]
    if roi.shape[0] < 10:
        return 1
    up_h = max(roi.shape[0], roi.shape[0] * 4)
    up = cv2.resize(roi, (max(16, roi.shape[1] * 2), up_h), interpolation=cv2.INTER_CUBIC)
    gray = cv2.cvtColor(up, cv2.COLOR_BGR2GRAY)
    _, th = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    row_density = np.mean(th == 0, axis=1)
    if np.mean(th == 255) < np.mean(th == 0):
        row_density = np.mean(th == 255, axis=1)
    active = row_density > max(0.06, float(np.max(row_density)) * 0.28)
    transitions = int(np.sum((active[1:] & (~active[:-1])).astype(np.int32)))
    if active[0]:
        transitions += 1
    clean_len = len((txt or "").strip())
    if clean_len > 36 and bw > 0 and bh > 0:
        # Geometric wrap estimate prevents tiny-leading low-res paragraphs from merging into 1-2 tall lines
        geo_lines = int(round(math.sqrt(clean_len * 0.50 * 1.12 * (float(bh) / float(max(1, bw))))))
        transitions = max(transitions, min(10, max(2, geo_lines)))
    return max(1, min(12, transitions))
def _verify_ink_presence(img_bgr: np.ndarray, bx: int, by: int, bw: int, bh: int) -> tuple[bool, float]:
    h, w = img_bgr.shape[:2]
    x1, y1 = max(0, bx), max(0, by)
    x2, y2 = min(w, bx + max(1, bw)), min(h, by + max(1, bh))
    roi = img_bgr[y1:y2, x1:x2]
    if roi.size < 9:
        return False, 0.0
    gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
    std_val = float(np.std(gray))
    rng_val = float(np.max(gray) - np.min(gray))
    return (std_val >= 8.5 and rng_val >= 28.0), round(std_val, 2)


def _snap_box_to_ink(img_bgr: np.ndarray, bx: int, by: int, bw: int, bh: int, pad: int = 3) -> tuple[int, int, int, int]:
    """Tightens a coarse box cleanly onto local Otsu foreground pixels."""
    h, w = img_bgr.shape[:2]
    x1 = max(0, bx - pad)
    y1 = max(0, by - pad)
    x2 = min(w, bx + bw + pad)
    y2 = min(h, by + bh + pad)
    roi = img_bgr[y1:y2, x1:x2]
    if roi.shape[0] < 4 or roi.shape[1] < 4:
        return bx, by, bw, bh

    border = np.concatenate([roi[:2, :].reshape(-1, 3), roi[-2:, :].reshape(-1, 3)], axis=0)
    bg_med = np.median(border, axis=0)
    diff = np.linalg.norm(roi.astype(np.float32) - bg_med.astype(np.float32), axis=2)
    mask = diff > max(20.0, float(np.percentile(diff, 60)) * 0.85)
    ys, xs = np.where(mask)
    if len(xs) < 6:
        return bx, by, bw, bh
    nx1 = max(0, x1 + int(xs.min()) - 1)
    ny1 = max(0, y1 + int(ys.min()) - 1)
    nx2 = min(w, x1 + int(xs.max()) + 2)
    ny2 = min(h, y1 + int(ys.max()) + 2)
    if (nx2 - nx1) >= 4 and (ny2 - ny1) >= 4:
        return nx1, ny1, nx2 - nx1, ny2 - ny1
    return bx, by, bw, bh


def _run_tiled_easyocr(img_bgr: np.ndarray, fast_mode: bool = False) -> list[dict]:
    """Runs CPU-friendly upscaled EasyOCR (single high-res pass when Vision succeeded, tiled offline)."""
    h, w = img_bgr.shape[:2]
    reader = get_easyocr_reader()

    # Resolution policy (see reconstruction_engine/resolution_policy.py):
    # Professional / ultra OCR reads Full HD and 4K artwork at native resolution.
    # The former fixed ~980 px cap discarded most glyph detail on large inputs.
    # Only explicit 'fast' mode caps the working image, and small artwork is
    # still upscaled exactly as before.
    up_scale = ocr_work_scale(w, h, fast_mode=fast_mode)
    work_w = int(round(w * up_scale))
    work_h = int(round(h * up_scale))
    work_img = cv2.resize(img_bgr, (work_w, work_h), interpolation=cv2.INTER_LANCZOS4) if abs(up_scale - 1.0) > 0.05 else img_bgr

    blur = cv2.GaussianBlur(work_img, (0, 0), 1.0)
    sharp_work = cv2.addWeighted(work_img, 1.30, blur, -0.30, 0)

    raw_detections = []

    def _collect(sub_img, off_x: int, off_y: int, sc: float, is_inverted: bool = False):
        res = reader.readtext(
            sub_img,
            text_threshold=0.45,
            low_text=0.30,
            link_threshold=0.45,
            width_ths=0.25,
        )
        min_conf = 0.48 if is_inverted else 0.30
        for poly, txt, conf in res:
            clean = str(txt).strip()
            if not clean or float(conf) < min_conf:
                continue
            if len(clean) == 1 and not clean.isalnum():
                continue
            if is_inverted and len(clean) < 2:
                continue
            pts = [[(pt[0] + off_x) / sc, (pt[1] + off_y) / sc] for pt in poly]
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            bx = max(0, int(round(min(xs))))
            by = max(0, int(round(min(ys))))
            bw = max(2, min(w - bx, int(round(max(xs) - min(xs)))))
            bh = max(2, min(h - by, int(round(max(ys) - min(ys)))))
            if bw < 3 or bh < 3:
                continue
            # Compute true oriented angle & text-line height from polygon edges
            dx_top = pts[1][0] - pts[0][0]
            dy_top = pts[1][1] - pts[0][1]
            edge_top = float(np.hypot(dx_top, dy_top))
            edge_side = float(np.hypot(pts[2][0] - pts[1][0], pts[2][1] - pts[1][1]))
            rot_deg = float(np.degrees(np.arctan2(dy_top, dx_top)))
            # If vertical text (e.g. PEACH BLISS FLAVOUR), keep true stroke height as oriented_height
            if edge_top < edge_side * 0.65 and bh > bw * 1.4:
                oriented_w = max(edge_side, float(bh))
                oriented_h = max(edge_top, float(bw))
                if abs(rot_deg) < 45.0:
                    rot_deg = -90.0
            else:
                oriented_w = max(2.0, edge_top)
                oriented_h = max(2.0, edge_side)
            raw_detections.append({
                "text": clean,
                "left": bx,
                "top": by,
                "width": bw,
                "height": bh,
                "angle": round(rot_deg, 2),
                "oriented_width": round(oriented_w, 2),
                "oriented_height": round(oriented_h, 2),
                "polygon": [[int(round(p[0])), int(round(p[1]))] for p in pts],
                "conf": float(conf),
                "source": "easyocr",
            })

    # Pass 1: Upscaled Frame
    _collect(sharp_work, 0, 0, up_scale, is_inverted=False)

    if not fast_mode:
        # Pass 2: Overlapping upscaled panel tiles for wide wraparound labels (catches small Ingredients & Nutrition text!)
        if w >= 1100 and (w / max(1.0, float(h))) >= 1.8:
            for x0_f, x1_f in ((0.0, 0.44), (0.28, 0.72), (0.56, 1.0)):
                tx0 = int(round(w * x0_f))
                tx1 = int(round(w * x1_f))
                crop_bgr = img_bgr[:, tx0:tx1]
                # Target ~1600 px per tile: upscale narrow tiles, never over-upscale native 4K tiles.
                tile_sc = max(1.0, min(1.75, 1600.0 / max(1.0, float(crop_bgr.shape[1]))))
                if crop_bgr.shape[1] >= 40:
                    up_tile = cv2.resize(crop_bgr, (int(round(crop_bgr.shape[1] * tile_sc)), int(round(crop_bgr.shape[0] * tile_sc))), interpolation=cv2.INTER_LANCZOS4)
                    _collect(up_tile, int(round(tx0 * tile_sc)), 0, tile_sc, is_inverted=False)

        # Pass 3: Single bounded inverted CLAHE pass for white/light text inside dark/colored pills & bands
        inv_max = 820.0
        inv_sc = min(up_scale, max(1.0, inv_max / float(max(w, h))))
        if abs(inv_sc - up_scale) < 0.05:
            inv_src = sharp_work
        else:
            inv_src = cv2.resize(img_bgr, (int(round(w * inv_sc)), int(round(h * inv_sc))), interpolation=cv2.INTER_AREA)
        inv_gray = 255 - cv2.cvtColor(inv_src, cv2.COLOR_BGR2GRAY)
        clahe = cv2.createCLAHE(clipLimit=2.2, tileGridSize=(8, 8))
        _collect(cv2.cvtColor(clahe.apply(inv_gray), cv2.COLOR_GRAY2BGR), 0, 0, inv_sc, is_inverted=True)

    # Deduplicate overlapping boxes: prefer full multi-char words/phrases over tiny fragments!
    raw_detections.sort(
        key=lambda d: (len(d["text"].strip()) >= 3, round(d["conf"], 2), len(d["text"].strip()), d["width"]),
        reverse=True,
    )
    kept = []
    for cand in raw_detections:
        cx1, cy1 = cand["left"], cand["top"]
        cx2, cy2 = cx1 + cand["width"], cy1 + cand["height"]
        cand_area = max(1, cand["width"] * cand["height"])
        dup = False
        for k in kept:
            if abs(float(cand.get("angle", 0.0)) - float(k.get("angle", 0.0))) > 20.0:
                continue
            kx1, ky1 = k["left"], k["top"]
            kx2, ky2 = kx1 + k["width"], ky1 + k["height"]
            ix = max(0, min(cx2, kx2) - max(cx1, kx1))
            iy = max(0, min(cy2, ky2) - max(cy1, ky1))
            inter = ix * iy
            if inter > 0:
                k_area = max(1, k["width"] * k["height"])
                if (inter / float(cand_area) > 0.45) or (inter / float(max(cand_area, k_area)) > 0.35):
                    dup = True
                    break
        if not dup:
            kept.append(cand)
    return kept


def _run_ai_vision_label_structure(image_bytes: bytes, w: int, h: int) -> dict | None:
    """
    Uses configured Gemini Flash (or OpenAI Vision) strictly for JSON layout & verbatim text audit.
    Persists validated JSON structure by SHA-256 so duplicate uploads/CDR previews don't re-burn quota.
    """
    global _GEMINI_EXHAUSTED_UNTIL, _OPENAI_DISABLED
    img_sha = hashlib.sha256(image_bytes).hexdigest()
    # Compress large PNGs into a fast ~120 KB 1280px JPEG for Vision layout JSON & cache deduplication
    vis_bytes, vis_mime = image_bytes, ("image/png" if image_bytes[:8] == b"\x89PNG\r\n\x1a\n" else "image/jpeg")
    if max(w, h) > 1280 or len(image_bytes) > 300_000:
        try:
            arr_v = np.frombuffer(image_bytes, np.uint8)
            im_v = cv2.imdecode(arr_v, cv2.IMREAD_COLOR)
            if im_v is not None:
                v_sc = min(1.0, 1280.0 / float(max(w, h)))
                if v_sc < 0.99:
                    im_v = cv2.resize(im_v, (int(round(w * v_sc)), int(round(h * v_sc))), interpolation=cv2.INTER_AREA)
                ok_j, j_buf = cv2.imencode(".jpg", im_v, [cv2.IMWRITE_JPEG_QUALITY, 86])
                if ok_j:
                    vis_bytes = j_buf.tobytes()
                    vis_mime = "image/jpeg"
        except Exception:
            pass
    vis_sha = hashlib.sha256(vis_bytes).hexdigest()
    cache_path = os.path.join(_VISION_DISK_CACHE_DIR, f"{img_sha}.json")
    vis_cache_path = os.path.join(_VISION_DISK_CACHE_DIR, f"{vis_sha}.json")
    for cp in (cache_path, vis_cache_path):
        if os.path.isfile(cp):
            try:
                with open(cp, "r", encoding="utf-8") as cf:
                    cached = json.load(cf)
                if isinstance(cached, dict) and len(cached.get("text_blocks") or []) >= 4:
                    return cached
            except Exception:
                pass

    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    if gemini_key:
        try:
            from concurrent.futures import ThreadPoolExecutor as _VisPool
            from google import genai
            from google.genai import types

            client = genai.Client(
                api_key=gemini_key,
                http_options=types.HttpOptions(
                    timeout=14_000,
                    retry_options=types.HttpRetryOptions(attempts=1),
                ),
            )
            prompt = (
                "Analyze this flat product packaging label image and return ONLY strict JSON matching this schema:\n"
                "{\n"
                '  "label_bounds_norm": [ymin, xmin, ymax, xmax],\n'
                '  "regions": {\n'
                '    "nutrition_table": [ymin, xmin, ymax, xmax] or null,\n'
                '    "illustration": [ymin, xmin, ymax, xmax] or null,\n'
                '    "veg_symbol": [ymin, xmin, ymax, xmax] or null,\n'
                '    "benefit_icons": [[ymin, xmin, ymax, xmax], ...]\n'
                "  },\n"
                '  "text_blocks": [\n'
                "    {\n"
                '      "text": "exact verbatim text (multi-line with \\n for paragraphs/address blocks)",\n'
                '      "box_2d": [ymin, xmin, ymax, xmax],\n'
                '      "role": "product_title|product_subtitle|flavour_badge|strength_badge|quantity_badge|tagline|section_heading|nutrition_header|nutrition_cell|product_description|product_form|packaging_type|caution|key_benefit|manufacturer|marketed_by|batch_info|other",\n'
                '      "align": "left|center|right",\n'
                '      "bold": true/false\n'
                "    }\n"
                "  ]\n"
                "}\n"
                "CRITICAL RULES:\n"
                "- Coordinates use normalized 0..1000 scale relative to the full uploaded image.\n"
                "- Transcribe ALL visible text verbatim, including small dosage, nutrition values, description, cautions, benefits, manufacturer, marketed by, batch/mfg/exp/MRP.\n"
                "- Keep separate table cells as separate items (e.g. 'Biotin' separate from '15 mg' inside nutrition table; '15 mg' and '60 CAPSULES' bottom pill separate).\n"
                "- Never invent text, SKU numbers, or values that are not visually printed on the label."
            )
            resp = None
            used_model = None
            now_ts = time.time()
            tried = 0
            for cand_model in ("gemini-3.5-flash-lite", "gemini-flash-latest", "gemini-3-flash-preview", "gemini-3.5-flash"):
                if now_ts < _GEMINI_EXHAUSTED_UNTIL.get(cand_model, 0.0):
                    continue
                if tried >= 2:
                    break
                tried += 1
                try:
                    def _call_vis(m_id=cand_model):
                        return client.models.generate_content(
                            model=m_id,
                            contents=[
                                types.Part.from_bytes(data=vis_bytes, mime_type=vis_mime),
                                prompt,
                            ],
                            config=types.GenerateContentConfig(
                                response_mime_type="application/json",
                                temperature=0.0,
                            ),
                        )
                    with _VisPool(max_workers=1) as vpool:
                        fut = vpool.submit(_call_vis)
                        resp = fut.result(timeout=15)
                    if resp and (resp.text or "").strip():
                        used_model = cand_model
                        break
                except Exception as m_exc:
                    err_s = str(m_exc)
                    print(f"[HybridOCR] Gemini model {cand_model} skipped: {err_s}")
                    if "429" in err_s or "RESOURCE_EXHAUSTED" in err_s or "404" in err_s or "NOT_FOUND" in err_s:
                        _GEMINI_EXHAUSTED_UNTIL[cand_model] = time.time() + 300.0
                    elif "503" in err_s or "UNAVAILABLE" in err_s or "504" in err_s:
                        _GEMINI_EXHAUSTED_UNTIL[cand_model] = time.time() + 90.0
                    continue
            if not resp:
                raise RuntimeError("No active Gemini flash model responded")
            raw_json = (resp.text or "").strip()
            parsed = json.loads(raw_json)
            if isinstance(parsed, dict) and isinstance(parsed.get("text_blocks"), list):
                parsed["_provider"] = used_model or "gemini-flash"
                if len(parsed["text_blocks"]) >= 4:
                    try:
                        os.makedirs(_VISION_DISK_CACHE_DIR, exist_ok=True)
                        with open(cache_path, "w", encoding="utf-8") as cf:
                            json.dump(parsed, cf, ensure_ascii=False)
                    except Exception:
                        pass
                return parsed
        except Exception as exc:
            print(f"[HybridOCR] Gemini Vision skipped cleanly: {exc}")

    openai_key = os.getenv("OPENAI_API_KEY", "").strip()
    if openai_key and not _OPENAI_DISABLED:
        try:
            from openai import OpenAI
            client = OpenAI(api_key=openai_key, timeout=15.0, max_retries=0)
            b64 = base64.b64encode(image_bytes).decode("ascii")
            mime = "image/png" if image_bytes[:8] == b"\x89PNG\r\n\x1a\n" else "image/jpeg"
            resp = client.chat.completions.create(
                model="gpt-4o-mini",
                temperature=0.0,
                response_format={"type": "json_object"},
                messages=[{
                    "role": "user",
                    "content": [
                        {"type": "text", "text": (
                            "Extract every visible text block & region bbox from this packaging label as strict JSON with keys: "
                            "label_bounds_norm [ymin,xmin,ymax,xmax], regions (nutrition_table, illustration, veg_symbol, benefit_icons), "
                            "and text_blocks [{text, box_2d:[ymin,xmin,ymax,xmax], role, align, bold}]. Normalize 0..1000. Transcribe verbatim."
                        )},
                        {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
                    ],
                }],
            )
            parsed = json.loads(resp.choices[0].message.content)
            if isinstance(parsed, dict) and isinstance(parsed.get("text_blocks"), list):
                parsed["_provider"] = "gpt-4o-mini"
                return parsed
        except Exception as exc:
            err_s = str(exc)
            if "insufficient_quota" in err_s or "429" in err_s:
                _OPENAI_DISABLED = True
            print(f"[HybridOCR] OpenAI Vision skipped cleanly: {err_s}")

    return None


def _normalize_box_2d(box) -> list[float] | None:
    """Normalizes flat [ymin,xmin,ymax,xmax] or nested [[ymin,xmin,ymax,xmax], ...] into [ymin,xmin,ymax,xmax]."""
    if not isinstance(box, (list, tuple)) or not box:
        return None
    if len(box) == 4 and all(isinstance(v, (int, float)) for v in box):
        return [float(v) for v in box]
    nested = [b for b in box if isinstance(b, (list, tuple)) and len(b) == 4 and all(isinstance(v, (int, float)) for v in b)]
    if not nested:
        return None
    return [
        min(float(b[0]) for b in nested),
        min(float(b[1]) for b in nested),
        max(float(b[2]) for b in nested),
        max(float(b[3]) for b in nested),
    ]


def analyze_label_text_and_structure(image_bytes: bytes, use_vision: bool = True, ocr_mode: str = "professional") -> dict:
    """
    Main hybrid OCR & document layout analyzer.
    Supports 3 modes ('fast', 'professional', 'ultra_precision') and caches by SHA-256 + mode.
    """
    from reconstruction_engine.ocr_router import normalize_ocr_mode
    eff_mode = normalize_ocr_mode(ocr_mode)
    digest = hashlib.sha256(image_bytes).hexdigest() + f"_v{int(use_vision)}_{eff_mode}_review1"
    if digest in _OCR_CACHE:
        return _OCR_CACHE[digest]

    # EXIF-aware decode so mobile/WhatsApp photos keep exact orientation
    try:
        from PIL import Image, ImageOps
        with Image.open(io.BytesIO(image_bytes)) as pim:
            pim = ImageOps.exif_transpose(pim).convert("RGB")
            img_bgr = cv2.cvtColor(np.array(pim), cv2.COLOR_RGB2BGR)
    except Exception:
        arr = np.frombuffer(image_bytes, np.uint8)
        img_bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img_bgr is None:
        raise ValueError("Could not decode image for label OCR analysis")
    h, w = img_bgr.shape[:2]

    # Overlap lazy EasyOCR model init with remote Vision call so CPU startup doesn't double latency
    from concurrent.futures import ThreadPoolExecutor as _PrepPool
    if use_vision:
        with _PrepPool(max_workers=2) as ppool:
            f_warm = ppool.submit(get_easyocr_reader)
            f_vis = ppool.submit(_run_ai_vision_label_structure, image_bytes, w, h)
            vision_data = f_vis.result()
            try:
                f_warm.result(timeout=30)
            except Exception:
                pass
    else:
        vision_data = None
    has_rich_vision = bool(vision_data and len(vision_data.get("text_blocks") or []) >= 4)
    routed_ocr = route_and_fuse_ocr(
        img_bgr,
        mode="fast" if (has_rich_vision and eff_mode == "fast") else eff_mode,
        easyocr_runner=_run_tiled_easyocr,
    )
    ocr_boxes = routed_ocr["items"]

    final_blocks = []
    warnings = []
    matched_ocr_indices = set()

    if vision_data:
        for vb in vision_data.get("text_blocks", []):
            txt = str(vb.get("text") or "").strip()
            box = _normalize_box_2d(vb.get("box_2d"))
            if not txt or not box:
                continue
            ymin, xmin, ymax, xmax = [float(v) for v in box]
            bx = max(0, int(round((xmin / 1000.0) * w)))
            by = max(0, int(round((ymin / 1000.0) * h)))
            bw = max(4, min(w - bx, int(round(((xmax - xmin) / 1000.0) * w))))
            bh = max(4, min(h - by, int(round(((ymax - ymin) / 1000.0) * h))))

            has_ink, std_val = _verify_ink_presence(img_bgr, bx, by, bw, bh)
            if not has_ink:
                continue

            # Snap coarse Vision box tightly to real OpenCV glyph pixels
            sbx, sby, sbw, sbh = _snap_box_to_ink(img_bgr, bx, by, bw, bh, pad=4)

            # Cross-check with overlapping EasyOCR detections
            overlapping_ocr = []
            for idx, ob in enumerate(ocr_boxes):
                ix = max(0, min(sbx + sbw, ob["left"] + ob["width"]) - max(sbx, ob["left"]))
                iy = max(0, min(sby + sbh, ob["top"] + ob["height"]) - max(sby, ob["top"]))
                inter = ix * iy
                if inter > 0:
                    area_min = min(sbw * sbh, ob["width"] * ob["height"])
                    if inter / float(max(1, area_min)) > 0.30:
                        overlapping_ocr.append((idx, ob))
                        matched_ocr_indices.add(idx)

            conf = 0.88 if overlapping_ocr else 0.78
            source_tag = "hybrid_ocr_vision" if overlapping_ocr else "vision_ink_verified"

            # Verify numeric stability when EasyOCR has high-confidence numbers
            nums_vision = re.findall(r"\d+(?:\.\d+)?", txt)
            for _, ob in overlapping_ocr:
                if ob["conf"] >= 0.85:
                    nums_ocr = re.findall(r"\d+(?:\.\d+)?", ob["text"])
                    if nums_vision and nums_ocr and set(nums_ocr) != set(nums_vision) and len(txt.splitlines()) == 1:
                        conf = min(conf, 0.62)
                        warnings.append(f"Low-confidence numeric verification between OCR ('{ob['text']}') and Vision ('{txt}'); please review.")

            lines = [ln for ln in txt.splitlines() if ln.strip()]
            num_lines = _estimate_visual_line_count(img_bgr, sbx, sby, sbw, sbh, len(lines), txt=txt)
            # Recover rotation & oriented height from overlapping OCR polygon when available
            rot_angle = 0.0
            eff_h = float(sbh)
            eff_w = float(sbw)
            poly_out = None
            cx_val = float(sbx) + float(sbw) / 2.0
            cy_val = float(sby) + float(sbh) / 2.0
            if overlapping_ocr:
                best_ob = max(overlapping_ocr, key=lambda pair: pair[1].get("conf", 0.0))[1]
                rot_angle = float(best_ob.get("angle") or best_ob.get("rotation") or 0.0)
                if abs(rot_angle) >= 1.5:
                    eff_h = float(best_ob.get("oriented_height") or sbh)
                    eff_w = float(best_ob.get("oriented_width") or sbw)
                poly_out = best_ob.get("polygon")
                if poly_out and len(poly_out) >= 4:
                    cx_val = float(sum(p[0] for p in poly_out)) / float(len(poly_out))
                    cy_val = float(sum(p[1] for p in poly_out)) / float(len(poly_out))

            line_h = eff_h / float(num_lines)
            role = str(vb.get("role") or "other")
            cap_fill_factor = 0.80 if role == "product_title" else (0.58 if num_lines >= 2 else 0.68)
            font_px = max(5, int(round(line_h * cap_fill_factor)))
            align = str(vb.get("align") or "left")
            color_hex = _sample_text_ink_color(img_bgr, sbx, sby, sbw, sbh)
            try:
                fmeta = match_font_for_region(img_bgr, sbx, sby, sbw, sbh, lines[0], role=role)
            except Exception:
                fmeta = {"fontFamily": "Inter", "fontWeight": "400", "fontStyle": "normal", "charSpacing": 0, "fontMatchConfidence": 0.5}
            if vb.get("bold") is True:
                fmeta["fontWeight"] = "800" if role == "product_title" else "700"
            elif vb.get("bold") is False or (num_lines >= 2 and role in ("product_description", "caution", "key_benefit", "manufacturer", "marketed_by")):
                fmeta["fontWeight"] = "400"

            final_blocks.append({
                "text": txt,
                "left": int(sbx),
                "top": int(sby),
                "centerX": round(cx_val, 2),
                "centerY": round(cy_val, 2),
                "width": int(round(eff_w)) if abs(rot_angle) >= 1.5 else int(sbw),
                "height": int(round(eff_h)) if abs(rot_angle) >= 1.5 else int(sbh),
                "angle": round(rot_angle, 2),
                "polygon": poly_out,
                "fontSize": font_px,
                "color": color_hex,
                "align": align if align in ("left", "center", "right") else "left",
                "role": role,
                "conf": round(conf, 3),
                "needs_review": conf < 0.65,
                "source": source_tag,
                "lineHeight": 1.07 if num_lines > 1 else 1.05,
                **fmeta,
            })

    # Reject unmatched single/two-char noise that overlaps detected graphic/icon/illustration regions
    graphic_boxes_norm = []
    if vision_data and isinstance(vision_data.get("regions"), dict):
        reg = vision_data["regions"]
        for k in ("illustration", "veg_symbol"):
            b = _normalize_box_2d(reg.get(k))
            if b:
                ymin, xmin, ymax, xmax = b
                graphic_boxes_norm.append((xmin / 1000 * w, ymin / 1000 * h, xmax / 1000 * w, ymax / 1000 * h))
        for raw_b in reg.get("benefit_icons") or []:
            b = _normalize_box_2d(raw_b)
            if b:
                ymin, xmin, ymax, xmax = b
                graphic_boxes_norm.append((xmin / 1000 * w, ymin / 1000 * h, xmax / 1000 * w, ymax / 1000 * h))

    # Add any genuine EasyOCR detections not already covered by Vision (handles offline mode 100%)
    unmatched_ocr = []
    vision_parsed_rich = has_rich_vision and len(final_blocks) >= 10
    for idx, ob in enumerate(ocr_boxes):
        if idx in matched_ocr_indices:
            continue
        # When Vision already parsed >=10 structured blocks, suppress low-confidence OCR garble or overlapping boxes
        if vision_parsed_rich:
            if ob["conf"] < 0.72 or len(ob["text"].strip()) <= 3:
                continue
            ob_area = max(1, ob["width"] * ob["height"])
            overlaps_vision = False
            for fb in final_blocks:
                ix = max(0, min(ob["left"] + ob["width"], fb["left"] + fb["width"]) - max(ob["left"], fb["left"]))
                iy = max(0, min(ob["top"] + ob["height"], fb["top"] + fb["height"]) - max(ob["top"], fb["top"]))
                if (ix * iy) / float(min(ob_area, max(1, fb["width"] * fb["height"]))) > 0.15:
                    overlaps_vision = True
                    break
            if overlaps_vision:
                continue
        # Drop tiny isolated OCR noise inside graphic/illustration icons or very short low-conf punctuation
        txt_clean = (ob.get("text") or "").strip()
        if not txt_clean or (len(txt_clean) == 1 and not txt_clean.isalnum()):
            continue
        if len(txt_clean) <= 2 and ob["conf"] < 0.65 and not txt_clean.isdigit():
            continue
        # Reject bloated 1-2 char curve/illustration artifacts (e.g. 'Z' 169x62 or '5' 88x23)
        if len(txt_clean) <= 2 and (ob["height"] > max(22, h * 0.09) or ob["width"] > max(80, ob["height"] * 2.8)):
            continue
        if ob["conf"] < 0.35:
            continue
        ocx = ob["left"] + ob["width"] * 0.5
        ocy = ob["top"] + ob["height"] * 0.5
        inside_graphic = any((gx0 <= ocx <= gx1 and gy0 <= ocy <= gy1) for (gx0, gy0, gx1, gy1) in graphic_boxes_norm)
        if inside_graphic:
            continue
        unmatched_ocr.append(ob)
    if unmatched_ocr:
        # Group unmatched OCR detections by baseline & gap cleanly
        unmatched_ocr.sort(key=lambda b: (b["top"], b["left"]))
        used = set()
        for i, anchor in enumerate(unmatched_ocr):
            if i in used:
                continue
            line_items = [anchor]
            used.add(i)
            acy = anchor["top"] + anchor["height"] * 0.5
            for j in range(i + 1, len(unmatched_ocr)):
                if j in used:
                    continue
                cand = unmatched_ocr[j]
                ang_a = float(anchor.get("angle") or 0.0)
                ang_c = float(cand.get("angle") or 0.0)
                if abs(ang_a - ang_c) > 15.0:
                    continue
                is_vert_a = anchor["height"] > anchor["width"] * 1.5 and abs(ang_a) >= 45.0
                is_vert_c = cand["height"] > cand["width"] * 1.5 and abs(ang_c) >= 45.0
                if is_vert_a != is_vert_c:
                    continue
                ccy = cand["top"] + cand["height"] * 0.5
                min_h = min(anchor["height"], cand["height"])
                if abs(ccy - acy) <= min_h * 0.40 and 0.74 <= (cand["height"] / max(1.0, anchor["height"])) <= 1.35:
                    line_items.append(cand)
                    used.add(j)
            line_items.sort(key=lambda b: b["left"])
            clusters = []
            cur = [line_items[0]]
            for prev_b, curr_b in zip(line_items, line_items[1:]):
                gap = curr_b["left"] - (prev_b["left"] + prev_b["width"])
                avg_h = (prev_b["height"] + curr_b["height"]) * 0.5
                if gap > max(8.0, avg_h * 0.85):
                    clusters.append(cur)
                    cur = [curr_b]
                else:
                    cur.append(curr_b)
            clusters.append(cur)

            for cl in clusters:
                txt = " ".join(c["text"] for c in cl).strip()
                if not txt:
                    continue
                bx = min(c["left"] for c in cl)
                by = min(c["top"] for c in cl)
                bx2 = max(c["left"] + c["width"] for c in cl)
                by2 = max(c["top"] + c["height"] for c in cl)
                bw, bh = max(2, bx2 - bx), max(2, by2 - by)
                has_ink, _ = _verify_ink_presence(img_bgr, bx, by, bw, bh)
                if not has_ink:
                    continue
                rot_angle = float(cl[0].get("angle") or cl[0].get("rotation") or 0.0) if len(cl) == 1 else 0.0
                if abs(rot_angle) < 1.5:
                    bx, by, bw, bh = _snap_box_to_ink(img_bgr, bx, by, bw, bh, pad=2)
                conf = float(np.mean([c["conf"] for c in cl]))
                col_hex = extract_robust_text_color(img_bgr, bx, by, bw, bh)
                color_runs = []
                if len(cl) >= 2:
                    cursor_pos = 0
                    distinct_colors = set()
                    for idx_c, seg in enumerate(cl):
                        seg_txt = str(seg.get("text", "")).strip()
                        if not seg_txt:
                            continue
                        seg_col = extract_robust_text_color(img_bgr, seg["left"], seg["top"], seg["width"], seg["height"])
                        distinct_colors.add(seg_col.lower())
                        start_pos = cursor_pos
                        end_pos = start_pos + len(seg_txt)
                        color_runs.append({"start": start_pos, "end": end_pos, "color": seg_col, "text": seg_txt})
                        cursor_pos = end_pos + 1
                    if len(distinct_colors) <= 1:
                        color_runs = []
                if img_bgr is not None:
                    try:
                        from reconstruction_engine.display_typography_engine import recover_word_spacing_from_crop
                        crop_ws = img_bgr[max(0, by):min(h, by + max(1, bh)), max(0, bx):min(w, bx + max(1, bw))]
                        txt = recover_word_spacing_from_crop(crop_ws, txt, angle_deg=rot_angle)
                    except Exception:
                        pass
                role = "product_title" if (bh >= h * 0.12 and bx > w * 0.25 and bx < w * 0.70) else "other"
                try:
                    fmeta = match_font_for_region(img_bgr, bx, by, bw, bh, txt, role=role, angle=rot_angle)
                except Exception:
                    fmeta = {"fontFamily": "Inter", "fontWeight": "400", "fontStyle": "normal", "charSpacing": 0, "fontMatchConfidence": 0.5}
                eff_h = float(cl[0].get("oriented_height") or bh) if (len(cl) == 1 and abs(rot_angle) >= 1.5) else float(bh)
                eff_w = float(cl[0].get("oriented_width") or bw) if (len(cl) == 1 and abs(rot_angle) >= 1.5) else float(bw)
                poly_single = cl[0].get("polygon") if len(cl) == 1 else None
                cx_s = float(bx) + float(bw) / 2.0
                cy_s = float(by) + float(bh) / 2.0
                if poly_single and len(poly_single) >= 4:
                    cx_s = float(sum(p[0] for p in poly_single)) / float(len(poly_single))
                    cy_s = float(sum(p[1] for p in poly_single)) / float(len(poly_single))
                final_blocks.append({
                    "text": txt,
                    "left": int(bx),
                    "top": int(by),
                    "centerX": round(cx_s, 2),
                    "centerY": round(cy_s, 2),
                    "width": int(round(eff_w)),
                    "height": int(round(eff_h)),
                    "angle": round(rot_angle, 2),
                    "polygon": poly_single,
                    "fontSize": max(6, int(round(eff_h * 0.72))),
                    "color": col_hex,
                    "colorRuns": color_runs,
                    "align": "left",
                    "role": role,
                    "conf": round(conf, 3),
                    "needs_review": conf < 0.65,
                    "source": "easyocr_tiled",
                    "lineHeight": 1.12,
                    **fmeta,
                })

    # Post-process: structure Nutrition Facts table cells and group multiline paragraphs cleanly
    final_blocks, nutrition_tables = _structure_paragraphs_and_nutrition_tables(final_blocks, w, h, img_bgr=img_bgr)
    from reconstruction_engine.display_typography_engine import is_protected_brand_or_tm
    for r_idx, blk in enumerate(final_blocks, start=1):
        blk["region_id"] = f"reg_{r_idx:03d}"
        if is_protected_brand_or_tm(
            blk.get("text", ""),
            float(blk.get("left", 0)),
            float(blk.get("top", 0)),
            float(blk.get("width", 40)),
            float(blk.get("height", 20)),
            final_blocks,
        ):
            blk["isProtectedBrandLogo"] = True
            blk["role"] = "brand_logo"

    # Convert detected semantic region hints from 0..1000 into pixels
    regions_px = {}
    if vision_data and isinstance(vision_data.get("regions"), dict):
        reg = vision_data["regions"]
        for key in ("nutrition_table", "illustration", "veg_symbol"):
            b = _normalize_box_2d(reg.get(key))
            if b:
                ymin, xmin, ymax, xmax = b
                regions_px[key] = [
                    max(0, int(round(xmin / 1000.0 * w))),
                    max(0, int(round(ymin / 1000.0 * h))),
                    max(4, min(w, int(round((xmax - xmin) / 1000.0 * w)))),
                    max(4, min(h, int(round((ymax - ymin) / 1000.0 * h)))),
                ]
        icons_px = []
        for raw_b in reg.get("benefit_icons") or []:
            b = _normalize_box_2d(raw_b)
            if b:
                ymin, xmin, ymax, xmax = b
                icons_px.append([
                    max(0, int(round(xmin / 1000.0 * w))),
                    max(0, int(round(ymin / 1000.0 * h))),
                    max(4, min(w, int(round((xmax - xmin) / 1000.0 * w)))),
                    max(4, min(h, int(round((ymax - ymin) / 1000.0 * h)))),
                ])
        if icons_px:
            regions_px["benefit_icons"] = icons_px

    label_bounds_px = None
    lb_norm = _normalize_box_2d(vision_data.get("label_bounds_norm")) if vision_data else None
    if lb_norm:
        ymin, xmin, ymax, xmax = lb_norm
        if (xmax - xmin) > 400 and (ymax - ymin) > 300:
            label_bounds_px = [
                max(0, int(round(xmin / 1000.0 * w))),
                max(0, int(round(ymin / 1000.0 * h))),
                min(w, int(round(xmax / 1000.0 * w))),
                min(h, int(round(ymax / 1000.0 * h))),
            ]

    if eff_mode != "fast":
        from .label_review import annotate
        try:
            reads = annotate(img_bgr, final_blocks, advanced=eff_mode == "ultra_precision")
            if reads:
                routed_ocr.setdefault("engines_used", []).append("tesseract_review")
            else:
                warnings.append("No second readings available. Verify important fields manually.")
        except Exception:
            warnings.append("Second reading unavailable. Original detection retained.")

    out = {
        "source_sha256": hashlib.sha256(image_bytes).hexdigest(),
        "image_width": w,
        "image_height": h,
        "text_blocks": final_blocks,
        "nutrition_tables": nutrition_tables,
        "regions": regions_px,
        "label_bounds": label_bounds_px,
        "vision_provider": vision_data.get("_provider") if vision_data else None,
        "ocr_engines_used": routed_ocr.get("engines_used", []),
        "ocr_mode": routed_ocr.get("ocr_mode", eff_mode),
        "ocr_mode_label": routed_ocr.get("mode_label", "Professional Detection"),
        "ocr_duration_ms": routed_ocr.get("duration_ms", 0.0),
        "ocr_quality": routed_ocr.get("quality", {}),
        "warnings": warnings,
    }
    if len(_OCR_CACHE) >= 32:
        _OCR_CACHE.pop(next(iter(_OCR_CACHE)))
    _OCR_CACHE[digest] = out
    return out


_NUTRI_HEADER_RE = re.compile(
    r"(nutrition\s*(facts|information)|supplement\s*facts|amount\s*per\s*serving|%\s*(daily\s*value|dv|rda))",
    re.IGNORECASE,
)
_NUTRI_VALUE_RE = re.compile(
    r"^(?:<\s*)?\d+(?:[.,]\d+)?\s*(?:k?cal|kj|mg|mcg|ug|g|ml|iu|%|\*|g\b)|^(?:nil|trace|-+)$",
    re.IGNORECASE,
)
_REGULATORY_FIELD_RE = re.compile(
    r"\b(?:batch\s*no|lot\s*no|mfg\.?\s*date|mfd\.?\s*date|exp\.?\s*date|expiry|best\s*before|m\.?r\.?p\.?|net\s*wt|net\s*weight|serving\s*size|fssai|lic\.?\s*no)\b",
    re.IGNORECASE,
)


def _hex_to_rgb(hx: str) -> tuple[int, int, int]:
    s = str(hx or "#202020").strip().lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    if len(s) != 6:
        return (32, 32, 32)
    try:
        return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
    except ValueError:
        return (32, 32, 32)


def _has_horizontal_divider_between(
    img_bgr: np.ndarray | None, x1: int, x2: int, y_top: int, y_bot: int
) -> bool:
    """Detects a horizontal table border/divider line between two vertically adjacent blocks."""
    if img_bgr is None or y_bot <= y_top + 1:
        return False
    h, w = img_bgr.shape[:2]
    ax1, ax2 = max(0, x1), min(w, max(x1 + 8, x2))
    ay1, ay2 = max(0, y_top), min(h, y_bot)
    if ax2 - ax1 < 12 or ay2 - ay1 < 2:
        return False
    strip = cv2.cvtColor(img_bgr[ay1:ay2, ax1:ax2], cv2.COLOR_BGR2GRAY)
    row_means = np.mean(strip, axis=1)
    row_stds = np.std(strip, axis=1)
    med_bg = float(np.median(row_means))
    for r_m, r_s in zip(row_means, row_stds):
        if abs(float(r_m) - med_bg) >= 18.0 and float(r_s) <= 22.0:
            return True
    return False


def _structure_paragraphs_and_nutrition_tables(
    blocks: list[dict], img_w: int, img_h: int, img_bgr: np.ndarray | None = None
) -> tuple[list[dict], list[dict]]:
    """
    1. Identifies Nutrition/Supplement Facts tables and tags individual cells
       with row/col indices & alignment so cells never merge or overflow neighbors.
    2. Groups vertically adjacent non-table lines with matching size, color, and
       left/center alignment into logical multiline paragraphs.
    """
    if not blocks:
        return blocks, []

    # Sort top-to-bottom, left-to-right
    ordered = sorted(blocks, key=lambda b: (float(b.get("top", 0)), float(b.get("left", 0))))

    # Step 1: Detect table rows (2+ horizontal blocks on same baseline with numeric/unit value on right)
    row_groups: list[list[dict]] = []
    used_for_row: set[int] = set()
    for i, b in enumerate(ordered):
        if i in used_for_row:
            continue
        cy_i = float(b.get("top", 0)) + float(b.get("height", 12)) * 0.5
        h_i = max(6.0, float(b.get("height", 12)))
        row = [b]
        used_for_row.add(i)
        is_b_header = bool(_NUTRI_HEADER_RE.search(str(b.get("text", ""))))
        max_col_gap = min(140.0, max(48.0, h_i * 4.8))
        if not is_b_header:
            for j in range(i + 1, len(ordered)):
                if j in used_for_row:
                    continue
                bj = ordered[j]
                if _NUTRI_HEADER_RE.search(str(bj.get("text", ""))):
                    continue
                cy_j = float(bj.get("top", 0)) + float(bj.get("height", 12)) * 0.5
                h_j = max(6.0, float(bj.get("height", 12)))
                row_left = min(float(x.get("left", 0)) for x in row)
                row_right = max(float(x.get("left", 0)) + float(x.get("width", 20)) for x in row)
                bj_left = float(bj.get("left", 0))
                bj_right = bj_left + float(bj.get("width", 20))
                h_gap = bj_left - row_right
                is_val_cand = bool(_NUTRI_VALUE_RE.match(str(bj.get("text", "")).strip()))
                eff_col_gap = min(180.0, max(96.0, h_i * 8.0)) if is_val_cand else min(90.0, max(36.0, h_i * 3.5))
                if abs(cy_j - cy_i) <= min(h_i, h_j) * 0.50 and 0.55 <= (h_j / h_i) <= 1.8 and -4.0 <= h_gap <= eff_col_gap:
                    row.append(bj)
                    used_for_row.add(j)
        row.sort(key=lambda x: float(x.get("left", 0)))
        row_groups.append(row)

    has_nutri_header = any(_NUTRI_HEADER_RE.search(str(b.get("text", ""))) for b in ordered)
    nutri_headers = [b for b in ordered if _NUTRI_HEADER_RE.search(str(b.get("text", "")))]
    nutri_min_y = min((float(b.get("top", 0)) for b in nutri_headers), default=float(img_h))
    nutri_max_x1 = min((float(b.get("left", 0)) for b in nutri_headers), default=0.0) - 30.0
    nutri_max_x2 = max((float(b.get("left", 0)) + float(b.get("width", 40)) for b in nutri_headers), default=float(img_w)) + 160.0

    nutrition_tables: list[dict] = []
    table_rows: list[dict] = []
    table_block_ids: set[int] = set()

    row_idx = 0
    for row in row_groups:
        is_header = len(row) == 1 and bool(_NUTRI_HEADER_RE.search(str(row[0].get("text", ""))))
        has_value_cell = len(row) >= 2 and any(_NUTRI_VALUE_RE.match(str(c.get("text", "")).strip()) for c in row[1:])
        in_nutri_col = (
            has_nutri_header
            and float(row[0].get("top", 0)) >= nutri_min_y
            and float(row[0].get("left", 0)) >= nutri_max_x1
            and float(row[0].get("left", 0)) <= nutri_max_x2
            and len(str(row[0].get("text", "")).strip()) <= 36
            and "." not in str(row[0].get("text", ""))
        )
        if is_header or has_value_cell or (has_nutri_header and len(row) >= 2 and row_idx > 0) or in_nutri_col:
            cells_meta = []
            for col_idx, c in enumerate(row):
                txt_c = str(c.get("text", "")).strip()
                is_val = col_idx > 0 and bool(_NUTRI_VALUE_RE.match(txt_c))
                c["isTableCell"] = True
                c["tableRole"] = "header" if is_header else ("value" if is_val else "label")
                c["tableRowIndex"] = row_idx
                c["tableColIndex"] = col_idx
                if is_val:
                    c["align"] = "right"
                table_block_ids.add(id(c))
                cells_meta.append({
                    "col": col_idx,
                    "role": c["tableRole"],
                    "text": txt_c,
                    "left": c.get("left"),
                    "top": c.get("top"),
                    "width": c.get("width"),
                    "height": c.get("height"),
                })
            table_rows.append({"row_index": row_idx, "cells": cells_meta})
            row_idx += 1

    if table_rows:
        nutrition_tables.append({
            "table_index": 0,
            "row_count": len(table_rows),
            "rows": table_rows,
        })

    # Step 2: Group non-table, non-rotated lines into multiline paragraphs
    para_candidates = [b for b in ordered if id(b) not in table_block_ids]
    merged_blocks: list[dict] = [b for b in ordered if id(b) in table_block_ids]
    used_p: set[int] = set()

    for i, first in enumerate(para_candidates):
        if i in used_p:
            continue
        used_p.add(i)
        if abs(float(first.get("angle", 0.0))) >= 1.5 or "\n" in str(first.get("text", "")):
            merged_blocks.append(first)
            continue

        group = [first]
        align_mode = "left"
        while True:
            prev = group[-1]
            ph = max(6.0, float(prev.get("height", 12)))
            p_bot = float(prev.get("top", 0)) + ph
            p_left = float(prev.get("left", 0))
            p_cx = p_left + float(prev.get("width", 20)) * 0.5
            p_rgb = _hex_to_rgb(prev.get("color", "#202020"))
            best_j = None

            for j in range(i + 1, len(para_candidates)):
                if j in used_p:
                    continue
                cand = para_candidates[j]
                if abs(float(cand.get("angle", 0.0))) >= 1.5 or "\n" in str(cand.get("text", "")):
                    continue
                ch = max(6.0, float(cand.get("height", 12)))
                if not (0.82 <= (ch / ph) <= 1.22):
                    continue
                # Do not merge large display/heading lines, regulatory/batch fields, or mixed-case vs ALL-CAPS lines
                prev_txt = str(prev.get("text", "")).strip()
                cand_txt = str(cand.get("text", "")).strip()
                if (
                    (ph >= 26 or ch >= 26)
                    or (prev_txt.isupper() != cand_txt.isupper() and len(prev_txt) >= 3 and len(cand_txt) >= 3)
                    or _REGULATORY_FIELD_RE.search(prev_txt)
                    or _REGULATORY_FIELD_RE.search(cand_txt)
                    or prev.get("role") == "batch_info"
                    or cand.get("role") == "batch_info"
                ):
                    continue
                gap_y = float(cand.get("top", 0)) - p_bot
                if gap_y < -ph * 0.2 or gap_y > max(5.0, ph * 0.65):
                    continue
                c_left = float(cand.get("left", 0))
                c_w = max(8.0, float(cand.get("width", 20)))
                p_w = max(8.0, float(prev.get("width", 20)))
                if (c_w / p_w) > 1.75 or (c_w / p_w) < 0.52:
                    continue
                c_cx = c_left + c_w * 0.5
                left_match = abs(c_left - p_left) <= max(10.0, ph * 0.85)
                center_match = abs(c_cx - p_cx) <= max(12.0, ph * 0.95)
                if not (left_match or center_match):
                    continue
                # Guard against oversized bounding box expansion swallowing adjacent elements
                u_x1 = min(p_left, c_left)
                u_x2 = max(p_left + p_w, c_left + c_w)
                u_y1 = float(prev.get("top", 0))
                u_y2 = float(cand.get("top", 0)) + ch
                union_area = max(1.0, (u_x2 - u_x1) * (u_y2 - u_y1))
                sum_area = max(1.0, (p_w * ph) + (c_w * ch))
                if union_area > sum_area * 1.45:
                    continue
                if _has_horizontal_divider_between(
                    img_bgr, int(u_x1), int(u_x2), int(float(prev.get("top", 0)) + ph), int(cand.get("top", 0))
                ):
                    continue
                c_rgb = _hex_to_rgb(cand.get("color", "#202020"))
                col_dist = sum((a - b) ** 2 for a, b in zip(p_rgb, c_rgb)) ** 0.5
                if col_dist > 40.0:
                    continue
                best_j = j
                align_mode = "center" if (center_match and not left_match) else "left"
                break

            if best_j is None:
                break
            used_p.add(best_j)
            group.append(para_candidates[best_j])

        if len(group) == 1:
            merged_blocks.append(first)
        else:
            bx = min(int(g["left"]) for g in group)
            by = min(int(g["top"]) for g in group)
            bx2 = max(int(g["left"]) + int(g["width"]) for g in group)
            by2 = max(int(g["top"]) + int(g["height"]) for g in group)
            bw, bh = max(4, bx2 - bx), max(4, by2 - by)
            avg_line_h = sum(float(g["height"]) for g in group) / len(group)
            avg_step = (float(group[-1]["top"]) - float(group[0]["top"])) / max(1, len(group) - 1)
            line_height_ratio = round(max(0.95, min(1.6, avg_step / max(6.0, avg_line_h))), 2)
            para = dict(group[0])
            para.update({
                "text": "\n".join(str(g.get("text", "")).strip() for g in group if str(g.get("text", "")).strip()),
                "left": bx,
                "top": by,
                "width": bw,
                "height": bh,
                "centerX": round(bx + bw * 0.5, 2),
                "centerY": round(by + bh * 0.5, 2),
                "fontSize": max(6, int(round(avg_line_h * 0.72))),
                "align": align_mode,
                "lineHeight": line_height_ratio,
                "isParagraph": True,
                "lineCount": len(group),
                "conf": round(min(float(g.get("conf", 0.85)) for g in group), 3),
                "needs_review": any(bool(g.get("needs_review")) for g in group),
                "polygon": None,
            })
            merged_blocks.append(para)

    merged_blocks.sort(key=lambda b: (float(b.get("top", 0)), float(b.get("left", 0))))
    return merged_blocks, nutrition_tables
