"""
Python subprocess client for the optional Node.js / TypeScript Vector Worker.
Gracefully falls back to pure-Python SVG analysis when Node.js is unavailable.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from typing import Any, Dict


WORKER_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "services",
    "vector-worker",
)
WORKER_ENTRY = os.path.join(WORKER_DIR, "dist", "index.js")


def is_node_worker_available() -> Dict[str, Any]:
    node_bin = shutil.which("node")
    return {
        "node_installed": bool(node_bin),
        "node_path": node_bin,
        "worker_built": os.path.isfile(WORKER_ENTRY),
        "ready": bool(node_bin and os.path.isfile(WORKER_ENTRY)),
    }


def analyze_svg_with_worker(
    svg_text: str,
    job_id: str = "svg_job",
    width_mm: float = 160.0,
    height_mm: float = 65.0,
    timeout_s: float = 15.0,
) -> Dict[str, Any]:
    """
    Runs the Node.js TypeScript SVG worker via controlled subprocess (shell=False).
    Falls back to equivalent Python SVG structural analysis if Node.js is absent.
    """
    status = is_node_worker_available()
    if status["ready"]:
        payload = json.dumps({
            "jobId": job_id,
            "svgText": svg_text,
            "widthMm": width_mm,
            "heightMm": height_mm,
        })
        try:
            proc = subprocess.run(
                [status["node_path"], WORKER_ENTRY],
                input=payload,
                text=True,
                capture_output=True,
                timeout=timeout_s,
                shell=False,
            )
            if proc.returncode == 0 and proc.stdout:
                data = json.loads(proc.stdout)
                data["runtime"] = "node_ts_worker"
                return data
        except Exception as exc:
            # Fall through to Python analyzer with warning
            py_res = _python_svg_fallback(svg_text, job_id, width_mm, height_mm)
            py_res["warnings"].append(f"Node worker fallback engaged: {exc}")
            return py_res

    return _python_svg_fallback(svg_text, job_id, width_mm, height_mm)


def _python_svg_fallback(
    svg_text: str,
    job_id: str,
    width_mm: float,
    height_mm: float,
) -> Dict[str, Any]:
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", svg_text or "").lstrip("\ufeff \t\r\n")
    first_lt = cleaned.find("<")
    if first_lt > 0:
        cleaned = cleaned[first_lt:]

    def _cnt(tag: str) -> int:
        return len(re.findall(rf"<{tag}\b", cleaned, flags=re.IGNORECASE))

    path_c = _cnt("path")
    shape_c = sum(_cnt(t) for t in ("rect", "circle", "ellipse", "polygon", "polyline", "line"))
    text_c = _cnt("text") + _cnt("tspan")
    img_c = _cnt("image")
    grp_c = _cnt("g")
    grad_c = _cnt("linearGradient") + _cnt("radialGradient")
    clip_c = _cnt("clipPath") + _cnt("mask")
    has_unsup = bool(re.search(r"<(filter|feGaussianBlur|feDropShadow|meshGradient|pattern)\b", cleaned, re.I))
    layers = list(dict.fromkeys(re.findall(r"<g\b[^>]*\bid\s*=\s*[\"']([^\"']+)[\"']", cleaned, flags=re.I)))
    vb_m = re.search(r"viewBox\s*=\s*[\"']([^\"']+)[\"']", cleaned, flags=re.I)

    warnings = []
    if has_unsup:
        warnings.append("SVG contains complex filters/patterns/mesh gradients; hybrid protected rendering recommended.")

    return {
        "success": True,
        "runtime": "python_fallback",
        "jobId": job_id,
        "normalizedSvg": cleaned,
        "viewBox": vb_m.group(1).strip() if vb_m else f"0 0 {round(width_mm * 10)} {round(height_mm * 10)}",
        "widthMm": width_mm,
        "heightMm": height_mm,
        "stats": {
            "totalElements": path_c + shape_c + text_c + img_c,
            "pathCount": path_c,
            "shapeCount": shape_c,
            "textCount": text_c,
            "imageCount": img_c,
            "groupCount": grp_c,
            "gradientCount": grad_c,
            "clipPathCount": clip_c,
            "hasUnsupportedEffects": has_unsup,
        },
        "layerNames": layers,
        "warnings": warnings,
    }
