"""
Bounded Background OCR Job Service for GOMZI BOB PRO.

Prevents long-running HTTP connections, browser `Failed to fetch` socket timeouts,
and simultaneous multi-worker RAM spikes by queueing OCR jobs onto a single
controlled worker with ownership checks, cancellation, and bounded result retention.
"""
from __future__ import annotations

import hashlib
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, Optional

_MAX_RETAINED_JOBS = 64
_LOCK = threading.Lock()
_JOBS: Dict[str, Dict[str, Any]] = {}
_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="gomzi-ocr-worker")


def _prune_old_jobs_locked() -> None:
    if len(_JOBS) <= _MAX_RETAINED_JOBS:
        return
    # Evict oldest finished jobs first
    ordered = sorted(_JOBS.items(), key=lambda kv: kv[1].get("created_at", 0.0))
    for jid, job in ordered:
        if len(_JOBS) <= _MAX_RETAINED_JOBS:
            break
        if job.get("status") in ("completed", "failed", "cancelled"):
            _JOBS.pop(jid, None)


def submit_ocr_job(
    file_bytes: bytes,
    filename: str,
    owner_user_id: int,
    use_vision: bool = False,
    ocr_mode: str = "professional",
) -> Dict[str, Any]:
    job_id = uuid.uuid4().hex[:16]
    sha = hashlib.sha256(file_bytes).hexdigest()
    now = time.time()

    with _LOCK:
        _prune_old_jobs_locked()
        _JOBS[job_id] = {
            "job_id": job_id,
            "owner_user_id": int(owner_user_id),
            "filename": filename,
            "original_sha256": sha,
            "status": "queued",
            "progress": 10,
            "stage": "Queued for Python OCR worker...",
            "created_at": now,
            "updated_at": now,
            "cancelled": False,
            "error": None,
            "error_code": None,
            "result": None,
        }

    def _run_job() -> None:
        with _LOCK:
            job = _JOBS.get(job_id)
            if not job or job.get("cancelled"):
                if job:
                    job["status"] = "cancelled"
                    job["updated_at"] = time.time()
                return
            job["status"] = "processing"
            job["progress"] = 35
            job["stage"] = f"Running OCR & typography analysis on {filename}..."
            job["updated_at"] = time.time()

        try:
            from reconstruction_engine.hybrid_ocr_layout import analyze_label_text_and_structure

            res = analyze_label_text_and_structure(file_bytes, use_vision=use_vision, ocr_mode=ocr_mode)
            with _LOCK:
                job = _JOBS.get(job_id)
                if not job:
                    return
                if job.get("cancelled"):
                    job["status"] = "cancelled"
                    job["stage"] = "Cancelled by user"
                    job["updated_at"] = time.time()
                    return
                job["status"] = "completed"
                job["progress"] = 100
                job["stage"] = "Completed"
                job["updated_at"] = time.time()
                job["result"] = {
                    "success": True,
                    "filename": filename,
                    "original_sha256": sha,
                    "image_width": res.get("image_width"),
                    "image_height": res.get("image_height"),
                    "regions": res.get("text_blocks", []),
                    "ocr_engines_used": res.get("ocr_engines_used", []),
                    "warnings": res.get("warnings", []),
                }
        except MemoryError:
            with _LOCK:
                job = _JOBS.get(job_id)
                if job:
                    job["status"] = "failed"
                    job["error_code"] = "insufficient_memory"
                    job["error"] = "Insufficient memory during OCR processing."
                    job["updated_at"] = time.time()
        except Exception as exc:
            with _LOCK:
                job = _JOBS.get(job_id)
                if job:
                    job["status"] = "failed"
                    job["error_code"] = "ocr_worker_error"
                    job["error"] = str(exc)
                    job["updated_at"] = time.time()

    _EXECUTOR.submit(_run_job)
    return {
        "success": True,
        "job_id": job_id,
        "status": "queued",
        "original_sha256": sha,
    }


def get_ocr_job(job_id: str, requester_user_id: int, is_admin: bool = False) -> Optional[Dict[str, Any]]:
    with _LOCK:
        job = _JOBS.get(job_id)
        if not job:
            return None
        if not is_admin and int(job["owner_user_id"]) != int(requester_user_id):
            return {"forbidden": True}
        return {
            "success": True,
            "job_id": job["job_id"],
            "status": job["status"],
            "progress": job["progress"],
            "stage": job["stage"],
            "error": job["error"],
            "error_code": job["error_code"],
            "result": job["result"],
        }


def cancel_ocr_job(job_id: str, requester_user_id: int, is_admin: bool = False) -> Optional[Dict[str, Any]]:
    with _LOCK:
        job = _JOBS.get(job_id)
        if not job:
            return None
        if not is_admin and int(job["owner_user_id"]) != int(requester_user_id):
            return {"forbidden": True}
        job["cancelled"] = True
        if job["status"] in ("queued", "processing"):
            job["status"] = "cancelled"
            job["stage"] = "Cancelled"
            job["updated_at"] = time.time()
        return {"success": True, "job_id": job_id, "status": job["status"]}
