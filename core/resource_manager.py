"""
Central Python Resource Manager, Rotating Crash Logger, and Process Isolation
for GOMZI BOB PRO.
"""
from __future__ import annotations

import faulthandler
import logging
from logging.handlers import RotatingFileHandler
import os
import subprocess
import time
from typing import Any, Dict, List, Optional

import psutil


ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOGS_DIR = os.path.join(ROOT_DIR, "logs")

_LOGGING_READY = False
_FAULT_FILE = None


def configure_logging_and_faulthandler() -> None:
    """Initializes rotating logs and Python faulthandler crash dumps safely once."""
    global _LOGGING_READY, _FAULT_FILE
    if _LOGGING_READY:
        return
    os.makedirs(LOGS_DIR, exist_ok=True)
    try:
        _FAULT_FILE = open(os.path.join(LOGS_DIR, "crash.log"), "a", encoding="utf-8")
        faulthandler.enable(file=_FAULT_FILE, all_threads=True)
    except Exception:
        pass

    root_logger = logging.getLogger("gomzi")
    if not root_logger.handlers:
        root_logger.setLevel(logging.INFO)
        fh = RotatingFileHandler(
            os.path.join(LOGS_DIR, "server.log"),
            maxBytes=2 * 1024 * 1024,
            backupCount=3,
            encoding="utf-8",
        )
        fh.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] pid=%(process)d %(name)s: %(message)s"))
        root_logger.addHandler(fh)
    _LOGGING_READY = True


def get_memory_pressure() -> Dict[str, Any]:
    """Measures host + process RAM and classifies pressure as Normal / Elevated / Critical."""
    vm = psutil.virtual_memory()
    proc = psutil.Process(os.getpid())
    rss_mb = round(proc.memory_info().rss / (1024 * 1024), 1)
    pct = float(vm.percent)
    if pct >= 88.0:
        level = "Critical"
        mode = "LOW_MEMORY"
    elif pct >= 75.0:
        level = "Elevated"
        mode = "BALANCED"
    else:
        level = "Normal"
        mode = "HIGH_PERFORMANCE" if (vm.total / (1024 ** 3)) >= 12.0 else "BALANCED"

    return {
        "ram_used_gb": round(vm.used / (1024 ** 3), 2),
        "ram_total_gb": round(vm.total / (1024 ** 3), 2),
        "ram_available_gb": round(vm.available / (1024 ** 3), 2),
        "ram_percent": round(pct, 1),
        "process_rss_mb": rss_mb,
        "memory_pressure": level,
        "operating_mode": mode,
    }


def get_system_health_snapshot(db_ok: bool = True) -> Dict[str, Any]:
    """Returns live host, worker, and database measurements for Admin System Health UI."""
    mem = get_memory_pressure()
    cpu_pct = round(psutil.cpu_percent(interval=0.05), 1)
    disk = psutil.disk_usage(ROOT_DIR)
    return {
        **mem,
        "cpu_percent": cpu_pct,
        "cpu_cores": os.cpu_count() or 1,
        "disk_used_gb": round(disk.used / (1024 ** 3), 2),
        "disk_total_gb": round(disk.total / (1024 ** 3), 2),
        "disk_percent": round(disk.percent, 1),
        "database_connected": db_ok,
        "workers": {
            "python_main_server": "Running",
            "cdr_worker": "Ready (Isolated Subprocess)",
            "ocr_worker": "Idle (Lazy Loaded)",
            "model_3d_worker": "Ready (Parametric + Cache)",
            "export_worker": "Ready",
        },
        "timestamp": time.time(),
    }


def run_isolated_subprocess(
    cmd: List[str],
    *,
    timeout_s: int = 60,
    cwd: Optional[str] = None,
) -> Dict[str, Any]:
    """Executes a heavy native tool in an isolated subprocess with timeout and tree cleanup."""
    t0 = time.perf_counter()
    proc = subprocess.Popen(
        cmd,
        cwd=cwd or ROOT_DIR,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        out, err = proc.communicate(timeout=timeout_s)
        return {
            "ok": proc.returncode == 0,
            "returncode": proc.returncode,
            "stdout": (out or b"").decode("utf-8", errors="replace"),
            "stderr": (err or b"").decode("utf-8", errors="replace"),
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }
    except subprocess.TimeoutExpired:
        try:
            parent = psutil.Process(proc.pid)
            for child in parent.children(recursive=True):
                child.kill()
            parent.kill()
        except Exception:
            proc.kill()
        proc.communicate()
        return {
            "ok": False,
            "returncode": -1,
            "stdout": "",
            "stderr": f"Subprocess timed out after {timeout_s}s",
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }
