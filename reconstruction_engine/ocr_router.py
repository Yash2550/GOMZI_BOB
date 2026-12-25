"""
Modular Multi-Engine OCR, Adaptive OpenCV Preprocessing & Confidence-Based Router.

Supports:
  - RapidOCR (ONNX Runtime CPU PaddleOCR models — fast & lightweight)
  - EasyOCR (existing tiled + small-text reader)
  - PaddleOCR (optional, lazy-loaded only if installed)
  - Tesseract 5 (optional, auto-detects binary & eng/hin/guj langs)

Never loads all heavy models simultaneously; routes low-confidence regions
adaptively and fuses overlapping detections via IoU + text/numeric agreement.
"""
from __future__ import annotations

import difflib
import math
import os
import re
import shutil
import subprocess
import uuid
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image, ImageOps


_RAPID_READER = None
_PADDLE_READER = None


def _get_rapidocr_reader():
    global _RAPID_READER
    if _RAPID_READER is None:
        from rapidocr_onnxruntime import RapidOCR  # type: ignore
        _RAPID_READER = RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1)
    return _RAPID_READER


def _get_paddleocr_reader(lang: str = "en"):
    global _PADDLE_READER
    if _PADDLE_READER is None:
        from paddleocr import PaddleOCR  # type: ignore
        _PADDLE_READER = PaddleOCR(use_angle_cls=True, lang=lang, show_log=False)
    return _PADDLE_READER


def detect_available_ocr_engines() -> Dict[str, Any]:
    """Honest runtime probe of installed local OCR engines & Tesseract language packs."""
    def _has(mod: str) -> bool:
        try:
            __import__(mod)
            return True
        except Exception:
            return False

    tess_bin = shutil.which("tesseract") or (
        r"C:\Program Files\Tesseract-OCR\tesseract.exe"
        if os.path.exists(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
        else None
    )
    tess_langs: List[str] = []
    if tess_bin:
        try:
            out = subprocess.check_output([tess_bin, "--list-langs"], text=True, stderr=subprocess.STDOUT, timeout=3)
            tess_langs = [ln.strip() for ln in out.splitlines()[1:] if ln.strip()]
        except Exception:
            pass

    return {
        "rapidocr": _has("rapidocr_onnxruntime"),
        "easyocr": _has("easyocr"),
        "paddleocr": _has("paddleocr"),
        "tesseract": bool(tess_bin and _has("pytesseract")),
        "tesseract_langs": tess_langs,
    }


def apply_exif_orientation(image_bytes: bytes) -> np.ndarray:
    """Decodes image bytes while honoring EXIF orientation tags without altering source."""
    import io
    with Image.open(io.BytesIO(image_bytes)) as im:
        im = ImageOps.exif_transpose(im)
        rgb = im.convert("RGB")
        arr = np.array(rgb)
        return cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)


def preprocess_for_ocr(img_bgr: np.ndarray, mode: str = "standard") -> Tuple[np.ndarray, float, Dict[str, Any]]:
    """
    Adaptive OpenCV preprocessing:
      - Quality assessment (Laplacian sharpness, contrast)
      - Selective 2x upscaling for low-resolution images
      - Gentle CLAHE luminance enhancement for low-contrast regions
    Returns (processed_bgr, scale_factor_from_original, quality_metrics).
    """
    h, w = img_bgr.shape[:2]
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    contrast = float(np.std(gray))

    scale = 1.0
    max_dim = max(w, h)
    if max_dim < 900:
        scale = min(2.2, 1100.0 / max(1.0, float(max_dim)))
    elif mode == "high_accuracy" and max_dim < 1400:
        scale = min(1.8, 1600.0 / max(1.0, float(max_dim)))

    work = img_bgr
    if scale > 1.02:
        work = cv2.resize(
            img_bgr,
            (int(round(w * scale)), int(round(h * scale))),
            interpolation=cv2.INTER_CUBIC,
        )

    # Apply gentle CLAHE on L channel only when contrast is low
    if contrast < 42.0 or mode == "clahe":
        lab = cv2.cvtColor(work, cv2.COLOR_BGR2LAB)
        l_ch, a_ch, b_ch = cv2.split(lab)
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        l_ch = clahe.apply(l_ch)
        work = cv2.cvtColor(cv2.merge([l_ch, a_ch, b_ch]), cv2.COLOR_LAB2BGR)

    metrics = {
        "sharpness": round(sharpness, 2),
        "contrast": round(contrast, 2),
        "scale": round(scale, 3),
    }
    return work, scale, metrics


def _compute_polygon_geometry(
    polygon: Optional[List[List[int]]],
    fallback_w: int,
    fallback_h: int,
) -> Tuple[float, int, int]:
    """Recover oriented (angle_deg, oriented_width, oriented_height) from a 4-point OCR polygon."""
    if not polygon or len(polygon) < 4:
        return 0.0, max(2, int(fallback_w)), max(2, int(fallback_h))
    try:
        p0, p1, p2, p3 = [
            (float(pt[0]), float(pt[1])) for pt in polygon[:4]
        ]
        dx = p1[0] - p0[0]
        dy = p1[1] - p0[1]
        top_len = math.hypot(dx, dy)
        bot_len = math.hypot(p2[0] - p3[0], p2[1] - p3[1])
        left_len = math.hypot(p3[0] - p0[0], p3[1] - p0[1])
        right_len = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
        ow = max(2, int(round((top_len + bot_len) * 0.5)))
        oh = max(2, int(round((left_len + right_len) * 0.5)))
        angle_deg = math.degrees(math.atan2(dy, dx)) if top_len > 1e-3 else 0.0
        if abs(angle_deg) < 0.75:
            angle_deg = 0.0
        return round(angle_deg, 2), ow, oh
    except Exception:
        return 0.0, max(2, int(fallback_w)), max(2, int(fallback_h))


def normalize_ocr_item(
    text: str,
    left: int,
    top: int,
    width: int,
    height: int,
    engine: str,
    rec_conf: float,
    det_conf: float = 0.9,
    polygon: Optional[List[List[int]]] = None,
    rotation: float = 0.0,
    language: str = "en",
    semantic_role: str = "other",
) -> Dict[str, Any]:
    """Produces the normalized multi-engine OCR result schema."""
    rc = max(0.0, min(1.0, float(rec_conf)))
    dc = max(0.0, min(1.0, float(det_conf)))
    poly = polygon or [
        [int(left), int(top)],
        [int(left + width), int(top)],
        [int(left + width), int(top + height)],
        [int(left), int(top + height)],
    ]
    poly_angle, oriented_w, oriented_h = _compute_polygon_geometry(poly, width, height)
    final_angle = round(float(rotation), 2) if abs(float(rotation)) >= 0.75 else poly_angle
    return {
        "region_id": uuid.uuid4().hex[:10],
        "text": (text or "").strip(),
        "left": int(left),
        "top": int(top),
        "width": max(2, int(width)),
        "height": max(2, int(height)),
        "oriented_width": int(oriented_w),
        "oriented_height": int(oriented_h),
        "polygon": poly,
        "rotation": final_angle,
        "angle": final_angle,
        "reading_order": 0,
        "engine": engine,
        "rec_conf": round(rc, 3),
        "det_conf": round(dc, 3),
        "conf": round(rc, 3),
        "language": language,
        "semantic_role": semantic_role,
        "review_required": rc < 0.65,
        "alternatives": [],
    }


def _run_rapidocr(img_bgr: np.ndarray, scale: float = 1.0) -> List[Dict[str, Any]]:
    reader = _get_rapidocr_reader()
    result, _ = reader(img_bgr)
    items: List[Dict[str, Any]] = []
    if not result:
        return items
    inv = 1.0 / max(1e-6, scale)
    for row in result:
        if not row or len(row) < 3:
            continue
        pts, txt, conf = row[0], str(row[1] or "").strip(), float(row[2] or 0.0)
        if not txt or conf < 0.45:
            continue
        if len(txt) == 1 and not txt.isalnum():
            continue
        xs = [float(p[0]) * inv for p in pts]
        ys = [float(p[1]) * inv for p in pts]
        x1, y1 = int(round(min(xs))), int(round(min(ys)))
        x2, y2 = int(round(max(xs))), int(round(max(ys)))
        if (x2 - x1) < 3 or (y2 - y1) < 3:
            continue
        items.append(
            normalize_ocr_item(
                text=txt,
                left=x1,
                top=y1,
                width=x2 - x1,
                height=y2 - y1,
                engine="rapidocr",
                rec_conf=conf,
                polygon=[[int(round(p[0] * inv)), int(round(p[1] * inv))] for p in pts],
            )
        )
    return items


def _run_paddleocr(img_bgr: np.ndarray, scale: float = 1.0) -> List[Dict[str, Any]]:
    reader = _get_paddleocr_reader()
    res = reader.ocr(img_bgr, cls=True)
    items: List[Dict[str, Any]] = []
    if not res or not res[0]:
        return items
    inv = 1.0 / max(1e-6, scale)
    for line in res[0]:
        pts, (txt, conf) = line[0], line[1]
        txt = str(txt or "").strip()
        if not txt or float(conf) < 0.25:
            continue
        xs = [float(p[0]) * inv for p in pts]
        ys = [float(p[1]) * inv for p in pts]
        x1, y1 = int(round(min(xs))), int(round(min(ys)))
        x2, y2 = int(round(max(xs))), int(round(max(ys)))
        items.append(
            normalize_ocr_item(
                text=txt,
                left=x1,
                top=y1,
                width=x2 - x1,
                height=y2 - y1,
                engine="paddleocr",
                rec_conf=float(conf),
                polygon=[[int(round(p[0] * inv)), int(round(p[1] * inv))] for p in pts],
            )
        )
    return items


def _run_tesseract(img_bgr: np.ndarray, scale: float = 1.0, lang: str = "eng") -> List[Dict[str, Any]]:
    import pytesseract  # type: ignore
    rgb = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)
    data = pytesseract.image_to_data(rgb, lang=lang, output_type=pytesseract.Output.DICT)
    items: List[Dict[str, Any]] = []
    inv = 1.0 / max(1e-6, scale)
    n = len(data.get("text", []))
    for i in range(n):
        txt = str(data["text"][i] or "").strip()
        conf_raw = float(data["conf"][i]) if str(data["conf"][i]).lstrip("-").isdigit() else -1.0
        if not txt or conf_raw < 25:
            continue
        x = int(round(data["left"][i] * inv))
        y = int(round(data["top"][i] * inv))
        w = int(round(data["width"][i] * inv))
        h = int(round(data["height"][i] * inv))
        items.append(
            normalize_ocr_item(
                text=txt,
                left=x,
                top=y,
                width=w,
                height=h,
                engine="tesseract",
                rec_conf=conf_raw / 100.0,
                language=lang,
            )
        )
    return items


def _box_iou(a: Dict[str, Any], b: Dict[str, Any]) -> float:
    ax1, ay1 = a["left"], a["top"]
    ax2, ay2 = ax1 + a["width"], ay1 + a["height"]
    bx1, by1 = b["left"], b["top"]
    bx2, by2 = bx1 + b["width"], by1 + b["height"]
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    if ix2 <= ix1 or iy2 <= iy1:
        return 0.0
    inter = float((ix2 - ix1) * (iy2 - iy1))
    union = float(a["width"] * a["height"] + b["width"] * b["height"] - inter)
    return inter / max(1.0, union)


def _box_overlap_metrics(a: Dict[str, Any], b: Dict[str, Any]) -> Tuple[float, float]:
    """Returns (IoU, intersection / min_area) between two axis-aligned boxes."""
    ax1, ay1 = a["left"], a["top"]
    ax2, ay2 = ax1 + a["width"], ay1 + a["height"]
    bx1, by1 = b["left"], b["top"]
    bx2, by2 = bx1 + b["width"], by1 + b["height"]
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    if ix2 <= ix1 or iy2 <= iy1:
        return 0.0, 0.0
    inter = float((ix2 - ix1) * (iy2 - iy1))
    area_a = float(max(1, a["width"] * a["height"]))
    area_b = float(max(1, b["width"] * b["height"]))
    union = area_a + area_b - inter
    return inter / max(1.0, union), inter / min(area_a, area_b)


def fuse_ocr_results(primary: List[Dict[str, Any]], secondary: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Fuses detections from multiple OCR engines using IoU/containment overlap,
    text similarity, and numeric preservation priority without duplicating overlapping boxes.
    """
    fused = [dict(p) for p in primary]
    num_re = re.compile(r"\d+(?:\.\d+)?\s*(?:mg|mcg|g|kg|ml|kcal|%|iu)?", re.I)

    for cand in secondary:
        matched_idx = -1
        best_score = 0.0
        for idx, cur in enumerate(fused):
            iou, contain = _box_overlap_metrics(cur, cand)
            if iou >= 0.35 or contain >= 0.55:
                score = max(iou, contain)
                if score > best_score:
                    best_score = score
                    matched_idx = idx

        if matched_idx >= 0:
            cur = fused[matched_idx]
            sim = difflib.SequenceMatcher(None, cur["text"].lower(), cand["text"].lower()).ratio()
            cur.setdefault("alternatives", []).append({"engine": cand["engine"], "text": cand["text"], "conf": cand["conf"]})
            cur_has_num = bool(num_re.search(cur["text"]))
            cand_has_num = bool(num_re.search(cand["text"]))
            # Prefer tighter geometry if current box is bloated (>1.7x height of candidate) and candidate is confident
            cur_area = max(1, cur["width"] * cur["height"])
            cand_area = max(1, cand["width"] * cand["height"])
            bloated_cur = (cur["height"] > cand["height"] * 1.7 or cur_area > cand_area * 1.9) and cand["conf"] >= 0.55
            if bloated_cur or cand["conf"] > cur["conf"] + 0.08 or (cand_has_num and not cur_has_num and cand["conf"] >= 0.55):
                cur["text"] = cand["text"]
                cur["conf"] = cand["conf"]
                cur["rec_conf"] = cand["rec_conf"]
                cur["engine"] = f"{cur['engine']}+{cand['engine']}"
                if bloated_cur:
                    for k in ("left", "top", "width", "height", "oriented_width", "oriented_height", "polygon", "rotation", "angle"):
                        if k in cand:
                            cur[k] = cand[k]
            if sim < 0.65 and cand["conf"] > 0.50:
                cur["review_required"] = True
        else:
            fused.append(dict(cand))

    fused.sort(key=lambda r: (round(r["top"] / 12.0), r["left"]))
    for idx, item in enumerate(fused):
        item["reading_order"] = idx + 1
    return fused


_OCR_MODE_ALIASES = {
    "fast": "fast",
    "cpu": "professional",
    "standard": "professional",
    "professional": "professional",
    "high_accuracy": "ultra_precision",
    "ultra": "ultra_precision",
    "ultra_precision": "ultra_precision",
}
_OCR_MODE_LABELS = {
    "fast": "Fast Detection",
    "professional": "Professional Detection",
    "ultra_precision": "Ultra Precision Detection",
}


def normalize_ocr_mode(mode: Optional[str]) -> str:
    return _OCR_MODE_ALIASES.get(str(mode or "professional").strip().lower(), "professional")


def route_and_fuse_ocr(
    img_bgr: np.ndarray,
    mode: str = "professional",
    easyocr_runner=None,
) -> Dict[str, Any]:
    """
    Confidence-based 3-mode multi-engine OCR router:
      - 'fast': Lightweight single-pass RapidOCR (ONNX Runtime) for quick editing & low-RAM laptops.
      - 'professional' (default): High-res RapidOCR + geometry-aware preprocessing + targeted
        secondary EasyOCR (CRAFT) refinement on sparse/low-confidence regions.
      - 'ultra_precision': RapidOCR + CLAHE/high-res preprocessing + full EasyOCR (CRAFT)
        multi-tile pass + IoU/numeric consensus fusion (+ Tesseract if installed).
    """
    import time
    t0 = time.perf_counter()
    ocr_mode = normalize_ocr_mode(mode)
    caps = detect_available_ocr_engines()
    engines_used: List[str] = []
    pre_mode = "high_accuracy" if ocr_mode in ("professional", "ultra_precision") else "standard"
    work_bgr, scale, q_metrics = preprocess_for_ocr(img_bgr, mode=pre_mode)

    primary_items: List[Dict[str, Any]] = []
    engine_errors: List[str] = []
    if caps["rapidocr"]:
        try:
            primary_items = _run_rapidocr(work_bgr, scale=scale)
            engines_used.append("rapidocr_onnx")
        except Exception as exc:
            engine_errors.append(f"rapidocr: {exc}")
            primary_items = []
    if not primary_items and caps["paddleocr"]:
        try:
            primary_items = _run_paddleocr(work_bgr, scale=scale)
            engines_used.append("paddleocr")
        except Exception as exc:
            engine_errors.append(f"paddleocr: {exc}")
            primary_items = []

    if not primary_items and easyocr_runner is not None:
        try:
            raw_easy = easyocr_runner(img_bgr, fast_mode=(ocr_mode == "fast"))
            primary_items = [
                normalize_ocr_item(
                    text=r["text"],
                    left=r["left"],
                    top=r["top"],
                    width=r["width"],
                    height=r["height"],
                    engine="easyocr_craft_tiled",
                    rec_conf=r.get("conf", 0.7),
                    polygon=r.get("polygon"),
                    rotation=r.get("rotation", 0.0),
                )
                for r in raw_easy
            ]
            engines_used.append("easyocr_craft_tiled")
        except Exception as exc:
            engine_errors.append(f"easyocr: {exc}")
            primary_items = []

    low_conf_count = sum(1 for x in primary_items if x["conf"] < 0.72)
    need_secondary = False
    if ocr_mode == "ultra_precision":
        need_secondary = True
    elif ocr_mode == "professional":
        need_secondary = (
            len(primary_items) < 4
            or (len(primary_items) > 0 and (low_conf_count / len(primary_items)) > 0.30)
        )
    elif ocr_mode == "fast":
        need_secondary = len(primary_items) < 2

    fused_items = primary_items
    if need_secondary and "easyocr_craft_tiled" not in engines_used and easyocr_runner is not None:
        try:
            raw_easy = easyocr_runner(img_bgr, fast_mode=(ocr_mode == "fast"))
            sec_items = [
                normalize_ocr_item(
                    text=r["text"],
                    left=r["left"],
                    top=r["top"],
                    width=r["width"],
                    height=r["height"],
                    engine="easyocr_craft_tiled",
                    rec_conf=r.get("conf", 0.7),
                    polygon=r.get("polygon"),
                    rotation=r.get("rotation", 0.0),
                )
                for r in raw_easy
            ]
            engines_used.append("easyocr_craft_tiled")
            fused_items = fuse_ocr_results(primary_items, sec_items)
        except Exception:
            pass

    if ocr_mode == "ultra_precision" and caps["tesseract"]:
        try:
            tess_items = _run_tesseract(work_bgr, scale=scale)
            engines_used.append("tesseract")
            fused_items = fuse_ocr_results(fused_items, tess_items)
        except Exception:
            pass

    duration_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    status = "failed" if (not fused_items and engine_errors) else ("no_text_detected" if not fused_items else "ok")
    return {
        "status": status,
        "errors": engine_errors,
        "items": fused_items,
        "engines_used": engines_used,
        "available_engines": caps,
        "quality": q_metrics,
        "mode": ocr_mode,
        "ocr_mode": ocr_mode,
        "mode_label": _OCR_MODE_LABELS.get(ocr_mode, "Professional Detection"),
        "duration_ms": duration_ms,
    }
