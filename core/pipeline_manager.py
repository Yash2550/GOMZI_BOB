"""
Central Python Pipeline Manager for GOMZI BOB PRO.
Coordinates registration, hardware/engine capability detection, execution,
and health reporting across all processing pipelines from a single Python backbone.
"""
from __future__ import annotations

import importlib.util
import os
import threading
import time
from typing import Any, Callable, Dict, Optional

import psutil


class PipelineManager:
    """Thread-safe central orchestrator for GOMZI BOB PRO processing pipelines."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._pipelines: Dict[str, Dict[str, Any]] = {}
        self._metrics: Dict[str, Dict[str, Any]] = {}

    def register(self, name: str, handler: Callable[..., Any], description: str = "") -> None:
        with self._lock:
            self._pipelines[name] = {
                "name": name,
                "handler": handler,
                "description": description,
                "registered_at": time.time(),
            }
            self._metrics.setdefault(name, {"runs": 0, "failures": 0, "last_ms": 0.0, "last_error": ""})

    def run(self, name: str, *args: Any, **kwargs: Any) -> Any:
        entry = self._pipelines.get(name)
        if not entry:
            raise KeyError(f"Pipeline '{name}' is not registered.")
        t0 = time.perf_counter()
        try:
            res = entry["handler"](*args, **kwargs)
            elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
            with self._lock:
                m = self._metrics[name]
                m["runs"] += 1
                m["last_ms"] = elapsed
                m["last_error"] = ""
            return res
        except Exception as exc:
            elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
            with self._lock:
                m = self._metrics[name]
                m["runs"] += 1
                m["failures"] += 1
                m["last_ms"] = elapsed
                m["last_error"] = str(exc)
            raise

    def probe_engines(self) -> Dict[str, Any]:
        from services.gomzi_cdr_engine import find_inkscape_binary
        from services.native_cdr_writer_research import get_native_cdr_writer_status

        ink = find_inkscape_binary()
        vm = psutil.virtual_memory()
        deps = {}
        for mod in ("PIL", "fitz", "lxml", "fontTools", "cv2", "vtracer", "reportlab"):
            deps[mod] = importlib.util.find_spec(mod) is not None

        return {
            "python_controller": "active",
            "inkscape_cli": {"available": bool(ink), "path": ink or ""},
            "dependencies": deps,
            "native_cdr_writer": get_native_cdr_writer_status(),
            "system": {
                "cpu_count": os.cpu_count() or 1,
                "ram_total_gb": round(vm.total / (1024 ** 3), 2),
                "ram_available_gb": round(vm.available / (1024 ** 3), 2),
            },
        }

    def status_report(self) -> Dict[str, Any]:
        with self._lock:
            pipes = {
                k: {
                    "description": v["description"],
                    **self._metrics.get(k, {}),
                }
                for k, v in self._pipelines.items()
            }
        return {
            "ok": True,
            "pipelines": pipes,
            "engines": self.probe_engines(),
        }


pipeline_manager = PipelineManager()


def register_default_pipelines() -> PipelineManager:
    """Registers core GOMZI BOB PRO Python-controlled pipelines idempotently."""
    from services.gomzi_cdr_engine import convert_cdr_with_inkscape
    from services.preview_repair_service import repair_missing_project_previews
    from services.production_export_service import generate_production_export

    pipeline_manager.register(
        "cdr_import",
        convert_cdr_with_inkscape,
        "Inkscape 1.4+ (libcdr) + lxml vector SVG/PDF/PNG CDR conversion",
    )
    pipeline_manager.register(
        "production_export",
        generate_production_export,
        "Ultra-HD PNG/JPG, Editable/Outlined SVG, Vector PDF & CorelDRAW ZIP export",
    )
    pipeline_manager.register(
        "preview_repair",
        repair_missing_project_previews,
        "SavedProject missing/broken thumbnail repair without altering artwork",
    )
    return pipeline_manager
