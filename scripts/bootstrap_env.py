"""
GOMZI BOB PRO — Environment Bootstrap & Dependency Diagnostic Script.

Usage:
    python scripts/bootstrap_env.py
"""
from __future__ import annotations

import importlib
import json
import os
import platform
import shutil
import sys

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def check_environment() -> dict:
    deps = {}
    for mod in (
        "flask",
        "flask_sqlalchemy",
        "flask_wtf",
        "PIL",
        "cv2",
        "numpy",
        "lxml",
        "fitz",
        "reportlab",
        "fontTools",
        "psd_tools",
        "rapidocr_onnxruntime",
        "easyocr",
        "playwright",
        "pytest",
    ):
        try:
            m = importlib.import_module(mod)
            deps[mod] = getattr(m, "__version__", "installed")
        except Exception as exc:
            deps[mod] = f"MISSING ({exc.__class__.__name__})"

    inkscape_paths = [
        r"C:\Program Files\Inkscape\bin\inkscape.com",
        r"C:\Program Files\Inkscape\bin\inkscape.exe",
        shutil.which("inkscape") or "",
    ]
    inkscape_bin = next((p for p in inkscape_paths if p and os.path.isfile(p)), None)

    writable_dirs = {}
    for d in ("storage", "storage/templates", "results", "instance", "exports"):
        p = os.path.join(ROOT_DIR, d)
        os.makedirs(p, exist_ok=True)
        writable_dirs[d] = os.access(p, os.W_OK)

    return {
        "python": platform.python_version(),
        "executable": sys.executable,
        "os": platform.platform(),
        "inkscape": inkscape_bin or "not_found",
        "dependencies": deps,
        "writable_dirs": writable_dirs,
    }


if __name__ == "__main__":
    print(json.dumps(check_environment(), indent=2))
