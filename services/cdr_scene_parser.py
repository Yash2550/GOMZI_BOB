"""
CorelDRAW (.cdr) -> editable scene converter (GOMZI BOB PRO).

Why this exists
---------------
The previous CDR import (cdr_import_engine.extract_cdr_package) only read
``previews/page1.png`` from the ZIP container. That is a flat screenshot, so every
CDR opened as one non-editable image. The real artwork lives in the ``content/``
streams, which libcdr decodes.

What it does
------------
1. Runs the libcdr command-line converter ``cdr2raw`` (from the ``libcdr-tools``
   package) in an isolated subprocess with a timeout and an output size cap.
2. Parses librevenge's text stream line by line into a neutral JSON scene:
     - page size in millimetres
     - layers in Corel stacking order
     - vector paths with fill, stroke and full segment data (M / L / C / Z)
     - live text boxes with runs (text, font family, size in pt, colour)
     - embedded raster images, decoded to PNG assets
3. Classifies each document as ``raster``, ``vector``, ``vector_text`` or ``mixed``
   so the editor knows which objects are editable as vectors or text and which need
   the OCR pipeline.

What it does NOT do
-------------------
- It does not write CorelDRAW (.cdr) files. libcdr is read-only.
- It does not reproduce CorelDRAW's own UI or effects (PowerClip, blends,
  extrusions, colour profiles). Unsupported constructs are reported as warnings.

Command line
------------
    python -m services.cdr_scene_parser <file_or_dir> <out_dir>
"""

from __future__ import annotations

import base64
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

INCH_TO_MM = 25.4
SCENE_SCHEMA = "gomzi.cdr_scene.v1"
DEFAULT_TIMEOUT_S = 240
DEFAULT_MAX_RAW_BYTES = 1024 * 1024 * 1024  # 1 GB guard on converter output

_DIMENSION_RE = re.compile(
    r'^\s*\d+(?:\.\d+)?\s*(?:centimeters?|cm|mm|in|inch(?:es)?|")\s*$',
    re.IGNORECASE,
)
_ATTR_KV_RE = re.compile(r"([A-Za-z][\w:.-]*):\s*([^,)]+)")
_IN_VALUE_RE = re.compile(r"(-?\d+(?:\.\d+)?)in")
_POINT_TUPLE_RE = re.compile(r"\(librevenge:path-action:\s*([A-Za-z])([^()]*)\)")
_BASE64_DATA_RE = re.compile(r"office:binary-data:\s*([A-Za-z0-9+/=]+)")
_MIME_RE = re.compile(r"librevenge:mime-type:\s*([\w./+-]+)")
_PT_RE = re.compile(r"(-?\d+(?:\.\d+)?)pt")


class CdrConversionError(RuntimeError):
    """Raised when the converter is missing, fails, or produces unusable output."""


@dataclass
class ConverterSettings:
    binary: str = field(default_factory=lambda: os.getenv("GOMZI_CDR2RAW_BIN", "cdr2raw"))
    timeout_s: int = field(default_factory=lambda: int(os.getenv("GOMZI_CDR_TIMEOUT_S", DEFAULT_TIMEOUT_S)))
    max_raw_bytes: int = field(default_factory=lambda: int(os.getenv("GOMZI_CDR_MAX_RAW_BYTES", DEFAULT_MAX_RAW_BYTES)))


def converter_available(settings: Optional[ConverterSettings] = None) -> bool:
    s = settings or ConverterSettings()
    return shutil.which(s.binary) is not None


def run_cdr2raw(cdr_path: str, out_path: str, settings: Optional[ConverterSettings] = None) -> None:
    """Convert a CDR file to librevenge raw text, writing to out_path."""
    s = settings or ConverterSettings()
    if not converter_available(s):
        raise CdrConversionError(
            "cdr2raw is not installed. Install the 'libcdr-tools' package or set GOMZI_CDR2RAW_BIN."
        )
    with open(out_path, "wb") as out_fh:
        try:
            proc = subprocess.run(
                [s.binary, cdr_path],
                stdout=out_fh,
                stderr=subprocess.PIPE,
                timeout=s.timeout_s,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise CdrConversionError(f"cdr2raw timed out after {s.timeout_s}s") from exc
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace")[:400]
        raise CdrConversionError(f"cdr2raw failed (exit {proc.returncode}): {err}")
    size = os.path.getsize(out_path)
    if size == 0:
        raise CdrConversionError("cdr2raw produced no output (unsupported or corrupt CDR)")
    if size > s.max_raw_bytes:
        raise CdrConversionError(f"converter output {size} bytes exceeds the {s.max_raw_bytes} byte limit")


def _in_to_mm(value: float) -> float:
    return round(value * INCH_TO_MM, 4)


def _parse_inches_attrs(attr_text: str) -> Dict[str, float]:
    """Extract 'svg:x: 1.2345in' style values into a dict of inches."""
    out: Dict[str, float] = {}
    for key, raw in _ATTR_KV_RE.findall(attr_text):
        m = _IN_VALUE_RE.fullmatch(raw.strip())
        if m:
            out[key.strip()] = float(m.group(1))
    return out


def _parse_kv_list(attr_text: str) -> Dict[str, str]:
    """
    Parse librevenge 'key: value, key: value' lists.
    Keys themselves contain single colons (e.g. 'draw:fill'), so the separator is
    the first colon followed by a space, not the first colon.
    """
    out: Dict[str, str] = {}
    for part in attr_text.split(","):
        if ": " not in part:
            continue
        key, _, value = part.partition(": ")
        out[key.strip()] = value.strip()
    return out


def _parse_style_attrs(attr_text: str) -> Dict[str, str]:
    """Parse 'draw:fill: solid, draw:fill-color: #ffffff, ...' into a plain dict."""
    return _parse_kv_list(attr_text)


def _parse_points(path_attr_text: str) -> List[List[Any]]:
    """
    Convert librevenge path tuples into segments:
      M/L -> [action, x, y]
      C   -> [action, x1, y1, x2, y2, x, y]
      Z   -> [action]
    Coordinates stay in inches here; the caller converts to millimetres.
    """
    segments: List[List[Any]] = []
    for action, body in _POINT_TUPLE_RE.findall(path_attr_text):
        values = _parse_inches_attrs(body)
        if action == "M" or action == "L":
            segments.append([action, values.get("x", 0.0), values.get("y", 0.0)])
        elif action == "C":
            segments.append([
                "C",
                values.get("x1", 0.0), values.get("y1", 0.0),
                values.get("x2", 0.0), values.get("y2", 0.0),
                values.get("x", 0.0), values.get("y", 0.0),
            ])
        elif action == "Z":
            segments.append(["Z"])
        else:
            # Unknown action: keep it visible in the output instead of dropping geometry silently.
            segments.append([action, *[v for v in values.values()]])
    return segments


def _segments_to_mm(segments: List[List[Any]]) -> List[List[Any]]:
    out: List[List[Any]] = []
    for seg in segments:
        if seg[0] == "Z":
            out.append(["Z"])
        else:
            out.append([seg[0]] + [_in_to_mm(v) if isinstance(v, (int, float)) else v for v in seg[1:]])
    return out


def _bbox_of(segments_mm: List[List[Any]]) -> Optional[List[float]]:
    xs: List[float] = []
    ys: List[float] = []
    for seg in segments_mm:
        if seg[0] == "Z":
            continue
        nums = seg[1:]
        xs.extend(nums[0::2])
        ys.extend(nums[1::2])
    if not xs or not ys:
        return None
    return [round(min(xs), 4), round(min(ys), 4), round(max(xs), 4), round(max(ys), 4)]


def _fill_from_style(style: Dict[str, str]) -> Optional[Dict[str, Any]]:
    if style.get("draw:fill", "none") == "solid" and "draw:fill-color" in style:
        return {"mode": "solid", "color": style["draw:fill-color"].lower()}
    return None


def _stroke_from_style(style: Dict[str, str]) -> Optional[Dict[str, Any]]:
    if style.get("draw:stroke", "none") == "solid" and "svg:stroke-color" in style:
        width_in = _IN_VALUE_RE.fullmatch(style.get("svg:stroke-width", "0in").strip())
        return {
            "color": style["svg:stroke-color"].lower(),
            "width_mm": _in_to_mm(float(width_in.group(1))) if width_in else 0.0,
            "cap": style.get("svg:stroke-linecap", "butt"),
            "join": style.get("svg:stroke-linejoin", "miter"),
        }
    return None


class _LayerBuffer:
    def __init__(self, index: int) -> None:
        self.name = f"Layer {index + 1}"
        self.objects: List[Dict[str, Any]] = []


class _PageBuilder:
    def __init__(self, index: int, width_in: float, height_in: float) -> None:
        self.index = index
        self.width_mm = _in_to_mm(width_in)
        self.height_mm = _in_to_mm(height_in)
        self.layers: List[_LayerBuffer] = []

    def current_layer(self) -> _LayerBuffer:
        if not self.layers:
            self.layers.append(_LayerBuffer(len(self.layers)))
        return self.layers[-1]


def parse_librevenge_raw(
    lines: "Any",
    assets_dir: Optional[str] = None,
    source_name: str = "document.cdr",
) -> Dict[str, Any]:
    """
    Parse an iterable of librevenge raw lines (or a file object) into a scene dict.
    Images are written to assets_dir as PNG when provided; otherwise only metadata is kept.
    """
    pages: List[_PageBuilder] = []
    warnings: List[str] = []
    style: Dict[str, str] = {}
    pending_text: Optional[Dict[str, Any]] = None
    current_span_attrs: Dict[str, str] = {}
    paragraph_open = False
    asset_counter = 0
    stats = {"paths": 0, "text_objects": 0, "text_runs": 0, "images": 0, "unknown_tokens": 0}

    def _page() -> _PageBuilder:
        if not pages:
            pages.append(_PageBuilder(0, 8.27, 11.69))  # A4 default when none declared
            warnings.append("No startPage found; assumed A4 page.")
        return pages[-1]

    for raw_line in lines:
        line = raw_line.rstrip("\n")
        stripped = line.strip()
        if not stripped:
            continue

        if stripped.startswith("startPage("):
            attrs = _parse_inches_attrs(stripped)
            pages.append(_PageBuilder(len(pages), attrs.get("svg:width", 8.27), attrs.get("svg:height", 11.69)))
            continue

        if stripped.startswith("startLayer"):
            pg = _page()
            pg.layers.append(_LayerBuffer(len(pg.layers)))
            continue

        if stripped.startswith("endLayer"):
            continue

        if stripped.startswith("setStyle("):
            style = _parse_style_attrs(stripped[len("setStyle("):-1])
            continue

        if stripped.startswith("drawPath"):
            segments_in = _parse_points(stripped)
            if len(segments_in) < 2:
                continue
            segments = _segments_to_mm(segments_in)
            obj: Dict[str, Any] = {
                "type": "path",
                "fill": _fill_from_style(style),
                "stroke": _stroke_from_style(style),
                "fill_rule": "evenodd" if style.get("svg:fill-rule") == "evenodd" else "nonzero",
                "segments": segments,
                "bbox_mm": _bbox_of(segments),
            }
            _page().current_layer().objects.append(obj)
            stats["paths"] += 1
            continue

        if stripped.startswith("startTextObject"):
            attrs = _parse_inches_attrs(stripped)
            pending_text = {
                "type": "text",
                "box_mm": [
                    _in_to_mm(attrs.get("svg:x", 0.0)),
                    _in_to_mm(attrs.get("svg:y", 0.0)),
                    _in_to_mm(attrs.get("svg:width", 0.0)),
                    _in_to_mm(attrs.get("svg:height", 0.0)),
                ],
                "runs": [],
            }
            stats["text_objects"] += 1
            continue

        if stripped.startswith("openParagraph"):
            paragraph_open = True
            if pending_text is not None and pending_text["runs"]:
                pending_text["runs"].append({"text": "\n", "font": None, "size_pt": None, "color": None})
            continue

        if stripped.startswith("openSpan("):
            body = stripped[len("openSpan("):]
            if body.endswith(")"):
                body = body[:-1]
            current_span_attrs = _parse_kv_list(body)
            continue

        if stripped.startswith(("insertSpace", "insertTab", "insertLineBreak")):
            if pending_text is not None:
                token_text = {"insertSpace": " ", "insertTab": "\t", "insertLineBreak": "\n"}
                kind = next(k for k in token_text if stripped.startswith(k))
                pending_text["runs"].append({
                    "text": token_text[kind],
                    "font": current_span_attrs.get("style:font-name"),
                    "size_pt": None,
                    "color": None,
                })
            continue

        if stripped.startswith("insertText"):
            # Content sits between the first '(' and the final ')'; it may contain parentheses.
            start = stripped.find("(")
            end = stripped.rfind(")")
            text_value = stripped[start + 1:end] if start != -1 and end > start else ""
            if pending_text is not None:
                size_match = _PT_RE.search(current_span_attrs.get("fo:font-size", ""))
                pending_text["runs"].append({
                    "text": text_value,
                    "font": current_span_attrs.get("style:font-name"),
                    "size_pt": float(size_match.group(1)) if size_match else None,
                    "color": (current_span_attrs.get("fo:color") or "").lower() or None,
                })
                stats["text_runs"] += 1
            continue

        if stripped.startswith("endTextObject"):
            if pending_text is not None:
                full_text = "".join(r["text"] for r in pending_text["runs"]).strip("\n")
                pending_text["text"] = full_text
                pending_text["dimension"] = bool(full_text) and bool(_DIMENSION_RE.match(full_text))
                _page().current_layer().objects.append(pending_text)
            pending_text = None
            paragraph_open = False
            continue

        if stripped.startswith("drawGraphicObject"):
            mime_m = _MIME_RE.search(stripped)
            data_m = _BASE64_DATA_RE.search(stripped)
            attrs = _parse_inches_attrs(stripped)
            mime = mime_m.group(1) if mime_m else "application/octet-stream"
            box_mm = [
                _in_to_mm(attrs.get("svg:x", 0.0)),
                _in_to_mm(attrs.get("svg:y", 0.0)),
                _in_to_mm(attrs.get("svg:width", 0.0)),
                _in_to_mm(attrs.get("svg:height", 0.0)),
            ]
            image_obj: Dict[str, Any] = {
                "type": "image",
                "mime": mime,
                "box_mm": box_mm,
                "asset": None,
                "pixel_size": None,
            }
            if data_m and assets_dir:
                try:
                    blob = base64.b64decode(data_m.group(1))
                    from PIL import Image  # local import keeps module import cheap

                    with Image.open(io.BytesIO(blob)) as im:
                        im.load()
                        image_obj["pixel_size"] = [im.width, im.height]
                        asset_name = f"asset_{asset_counter:04d}.png"
                        asset_counter += 1
                        im.convert("RGBA").save(os.path.join(assets_dir, asset_name), "PNG")
                        image_obj["asset"] = asset_name
                except Exception as exc:  # decode failures are reported, never silently dropped
                    warnings.append(f"Image {asset_counter} could not be decoded: {exc}")
            elif data_m is None:
                warnings.append("drawGraphicObject without embedded binary data was skipped.")
            _page().current_layer().objects.append(image_obj)
            stats["images"] += 1
            continue

        if stripped.startswith(("endPage", "endDocument", "startDocument", "closeSpan", "closeParagraph", "endLayer")):
            continue

        stats["unknown_tokens"] += 1
        if stats["unknown_tokens"] <= 20:
            warnings.append(f"Unhandled librevenge token skipped: {stripped[:80]}")

    if not pages:
        pages.append(_PageBuilder(0, 8.27, 11.69))
        warnings.append("Document had no pages; assumed A4.")

    if paragraph_open and pending_text is not None:
        warnings.append("Unterminated text object at end of stream.")

    page_dicts = []
    for pg in pages:
        layer_dicts = []
        for li, layer in enumerate(pg.layers or [_LayerBuffer(0)]):
            layer_dicts.append({"name": layer.name if layer.name else f"Layer {li + 1}", "objects": layer.objects})
        page_dicts.append({
            "index": pg.index,
            "width_mm": round(pg.width_mm, 4),
            "height_mm": round(pg.height_mm, 4),
            "layers": layer_dicts,
        })

    scene = {
        "schema": SCENE_SCHEMA,
        "source_name": source_name,
        "pages": page_dicts,
        "stats": stats,
        "warnings": warnings,
    }
    scene["classification"] = classify_scene(scene)
    scene["editability"] = summarise_editability(scene)
    return scene


def _iter_objects(scene: Dict[str, Any]):
    for page in scene["pages"]:
        for layer in page["layers"]:
            for obj in layer["objects"]:
                yield obj


def classify_scene(scene: Dict[str, Any]) -> str:
    """
    raster       image objects only (plus at most two background paths): OCR pipeline required
    vector_text  live text with vector geometry
    text         live text without vector geometry
    vector       vector geometry without text or images
    mixed        raster images combined with vector or text content
    empty        nothing recognised
    """
    counts = {"path": 0, "text": 0, "image": 0}
    for obj in _iter_objects(scene):
        counts[obj["type"]] = counts.get(obj["type"], 0) + 1
    live_text = sum(1 for obj in _iter_objects(scene) if obj["type"] == "text" and not obj.get("dimension"))

    if counts["image"] == 0 and counts["path"] == 0 and live_text == 0:
        return "empty"
    if counts["image"] > 0 and live_text == 0 and counts["path"] <= 2:
        return "raster"
    if counts["image"] > 0:
        return "mixed"
    if live_text > 0 and counts["path"] > 0:
        return "vector_text"
    if live_text > 0:
        return "text"
    return "vector"


def summarise_editability(scene: Dict[str, Any]) -> Dict[str, Any]:
    fonts: Dict[str, int] = {}
    live_text = 0
    dimension_text = 0
    vector_objects = 0
    raster_objects = 0
    raster_assets_missing = 0
    for obj in _iter_objects(scene):
        if obj["type"] == "text":
            if obj.get("dimension"):
                dimension_text += 1
            else:
                live_text += 1
            for run in obj.get("runs", []):
                if run.get("font"):
                    fonts[run["font"]] = fonts.get(run["font"], 0) + 1
        elif obj["type"] == "path":
            vector_objects += 1
        elif obj["type"] == "image":
            raster_objects += 1
            if obj.get("asset") is None:
                raster_assets_missing += 1
    return {
        "live_text_objects": live_text,
        "dimension_annotations_skipped": dimension_text,
        "vector_paths": vector_objects,
        "raster_images": raster_objects,
        "raster_assets_missing": raster_assets_missing,
        "fonts_required": sorted(fonts.keys()),
    }


def convert_cdr_file(
    cdr_path: str,
    out_dir: str,
    settings: Optional[ConverterSettings] = None,
) -> Dict[str, Any]:
    """
    Convert one CDR file to a scene JSON plus PNG assets inside out_dir.
    Returns the scene dict (also written to out_dir/scene.json).
    """
    if not os.path.isfile(cdr_path):
        raise CdrConversionError(f"File not found: {cdr_path}")
    os.makedirs(out_dir, exist_ok=True)
    assets_dir = os.path.join(out_dir, "assets")
    os.makedirs(assets_dir, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="cdr_raw_") as tmp:
        raw_path = os.path.join(tmp, "stream.raw")
        run_cdr2raw(cdr_path, raw_path, settings)
        with open(raw_path, "r", encoding="utf-8", errors="replace") as fh:
            scene = parse_librevenge_raw(fh, assets_dir=assets_dir, source_name=os.path.basename(cdr_path))

    with open(os.path.join(out_dir, "scene.json"), "w", encoding="utf-8") as jf:
        json.dump(scene, jf, ensure_ascii=False, indent=1)
    return scene


def _main(argv: List[str]) -> int:
    if len(argv) != 3:
        print("usage: python -m services.cdr_scene_parser <file_or_dir> <out_dir>")
        return 2
    src, out_root = argv[1], argv[2]
    files: List[str]
    if os.path.isdir(src):
        files = sorted(os.path.join(src, n) for n in os.listdir(src) if n.lower().endswith(".cdr"))
    else:
        files = [src]
    summary = []
    for path in files:
        name = os.path.splitext(os.path.basename(path))[0]
        try:
            scene = convert_cdr_file(path, os.path.join(out_root, name))
            summary.append((os.path.basename(path), "OK", scene["classification"], scene["editability"]))
        except CdrConversionError as exc:
            summary.append((os.path.basename(path), "FAILED", str(exc)[:120], None))
    for name, status, detail, ed in summary:
        print(f"{status:7} {name:55} {detail}")
        if ed:
            print(f"        text={ed['live_text_objects']} dims={ed['dimension_annotations_skipped']} "
                  f"paths={ed['vector_paths']} images={ed['raster_images']} fonts={ed['fonts_required']}")
    return 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv))
