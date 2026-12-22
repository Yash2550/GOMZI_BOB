"""
Persistent CPU-friendly Background Job Queue for Heavy Label Reconstruction.
Supports job IDs, owner isolation, strict cancellation guards, SHA-256 + pipeline-version
caching with bounded LRU eviction, and SQLite persistence across restarts.
"""

from collections import OrderedDict
import hashlib
import json
import os
import sqlite3
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="gomzi_recon")
_JOBS: dict[str, dict] = {}
_JOBS_LOCK = threading.Lock()
MAX_CACHE_ENTRIES = 64
_RESULT_CACHE: OrderedDict[str, dict] = OrderedDict()

PIPELINE_VERSION = "v10.0"
_DB_PATH = os.path.join("storage", "reconstruction_jobs.sqlite3")


def _init_jobs_db() -> None:
    os.makedirs(os.path.dirname(_DB_PATH), exist_ok=True)
    with sqlite3.connect(_DB_PATH) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS recon_jobs (
                job_id TEXT PRIMARY KEY,
                owner_id TEXT,
                filename TEXT,
                status TEXT,
                progress INTEGER,
                stage TEXT,
                cancelled INTEGER,
                result_json TEXT,
                error TEXT,
                started_at REAL,
                elapsed_ms INTEGER
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS recon_cache (
                cache_key TEXT PRIMARY KEY,
                result_json TEXT,
                updated_at REAL
            )
            """
        )
        # Safe migration for existing DBs missing owner_id
        cols = [r[1] for r in conn.execute("PRAGMA table_info(recon_jobs)").fetchall()]
        if "owner_id" not in cols:
            conn.execute("ALTER TABLE recon_jobs ADD COLUMN owner_id TEXT")
        conn.commit()


def _persist_job(job: dict) -> None:
    try:
        _init_jobs_db()
        res_str = json.dumps(job.get("result")) if job.get("result") is not None else None
        with sqlite3.connect(_DB_PATH) as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO recon_jobs
                (job_id, owner_id, filename, status, progress, stage, cancelled, result_json, error, started_at, elapsed_ms)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    job["job_id"],
                    str(job.get("owner_id") or ""),
                    job.get("filename", ""),
                    job.get("status", "queued"),
                    int(job.get("progress", 0)),
                    job.get("stage", ""),
                    1 if job.get("cancelled") else 0,
                    res_str,
                    job.get("error"),
                    float(job.get("started_at", time.time())),
                    int(job.get("elapsed_ms", 0)),
                ),
            )
            conn.commit()
    except Exception:
        pass


def _put_cache(cache_key: str, res: dict) -> None:
    with _JOBS_LOCK:
        _RESULT_CACHE[cache_key] = dict(res)
        _RESULT_CACHE.move_to_end(cache_key)
        while len(_RESULT_CACHE) > MAX_CACHE_ENTRIES:
            _RESULT_CACHE.popitem(last=False)
    try:
        _init_jobs_db()
        with sqlite3.connect(_DB_PATH) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO recon_cache (cache_key, result_json, updated_at) VALUES (?, ?, ?)",
                (cache_key, json.dumps(res), time.time()),
            )
            conn.execute(
                """
                DELETE FROM recon_cache WHERE cache_key NOT IN (
                    SELECT cache_key FROM recon_cache ORDER BY updated_at DESC LIMIT ?
                )
                """,
                (MAX_CACHE_ENTRIES,),
            )
            conn.commit()
    except Exception:
        pass


def _load_cache(cache_key: str) -> dict | None:
    with _JOBS_LOCK:
        if cache_key in _RESULT_CACHE:
            _RESULT_CACHE.move_to_end(cache_key)
            return dict(_RESULT_CACHE[cache_key])
    try:
        if not os.path.isfile(_DB_PATH):
            return None
        with sqlite3.connect(_DB_PATH) as conn:
            row = conn.execute("SELECT result_json FROM recon_cache WHERE cache_key = ?", (cache_key,)).fetchone()
            if row and row[0]:
                parsed = json.loads(row[0])
                with _JOBS_LOCK:
                    _RESULT_CACHE[cache_key] = parsed
                    while len(_RESULT_CACHE) > MAX_CACHE_ENTRIES:
                        _RESULT_CACHE.popitem(last=False)
                return dict(parsed)
    except Exception:
        pass
    return None


def _load_job_from_db(job_id: str) -> dict | None:
    try:
        if not os.path.isfile(_DB_PATH):
            return None
        with sqlite3.connect(_DB_PATH) as conn:
            row = conn.execute(
                "SELECT job_id, owner_id, filename, status, progress, stage, cancelled, result_json, error, started_at, elapsed_ms FROM recon_jobs WHERE job_id = ?",
                (job_id,),
            ).fetchone()
            if not row:
                return None
            return {
                "job_id": row[0],
                "owner_id": row[1],
                "filename": row[2],
                "status": row[3],
                "progress": row[4],
                "stage": row[5],
                "cancelled": bool(row[6]),
                "result": json.loads(row[7]) if row[7] else None,
                "error": row[8],
                "started_at": row[9],
                "elapsed_ms": row[10],
            }
    except Exception:
        return None


def submit_reconstruction_job(
    file_bytes: bytes,
    filename: str,
    use_vision: bool = True,
    runner_fn=None,
    ocr_mode: str = "professional",
    owner_id: str = "",
) -> str:
    """Submits a label reconstruction task to background queue and returns job_id."""
    job_id = f"recon_{int(time.time())}_{uuid.uuid4().hex[:8]}"
    cache_key = (
        f"{hashlib.sha256(file_bytes).hexdigest()}"
        f"_v{int(use_vision)}_m{ocr_mode}_pv{PIPELINE_VERSION}"
    )

    with _JOBS_LOCK:
        if len(_JOBS) > 40:
            old_ids = [k for k, v in _JOBS.items() if v.get("status") in ("completed", "failed", "cancelled")][:20]
            for oid in old_ids:
                _JOBS.pop(oid, None)

        job_rec = {
            "job_id": job_id,
            "owner_id": str(owner_id or ""),
            "filename": filename,
            "status": "queued",
            "progress": 5,
            "stage": "Queued for validation & layout analysis",
            "cancelled": False,
            "result": None,
            "error": None,
            "started_at": time.time(),
            "elapsed_ms": 0,
        }
        _JOBS[job_id] = job_rec
        _persist_job(job_rec)

    def _is_cancelled() -> bool:
        with _JOBS_LOCK:
            return bool(_JOBS.get(job_id, {}).get("cancelled"))

    def _mark_cancelled() -> None:
        with _JOBS_LOCK:
            if job_id in _JOBS:
                _JOBS[job_id].update({
                    "status": "cancelled",
                    "stage": "Cancelled",
                    "elapsed_ms": int((time.time() - t0) * 1000),
                })
                _persist_job(_JOBS[job_id])

    def _task():
        t0 = time.time()
        try:
            # 1. Check cancellation BEFORE cache lookup
            if _is_cancelled():
                _mark_cancelled()
                return

            cached = _load_cache(cache_key)
            if cached is not None:
                if _is_cancelled():
                    _mark_cancelled()
                    return
                cached["filename"] = filename
                with _JOBS_LOCK:
                    if _JOBS[job_id]["cancelled"]:
                        _JOBS[job_id]["status"] = "cancelled"
                        _JOBS[job_id]["stage"] = "Cancelled"
                        _persist_job(_JOBS[job_id])
                        return
                    _JOBS[job_id].update({
                        "status": "completed",
                        "progress": 100,
                        "stage": "Loaded cached reconstruction",
                        "result": cached,
                        "elapsed_ms": int((time.time() - t0) * 1000),
                    })
                    _persist_job(_JOBS[job_id])
                return

            # 2. Check cancellation BEFORE execution
            if _is_cancelled():
                _mark_cancelled()
                return

            def _progress_cb(pct: int, msg: str):
                with _JOBS_LOCK:
                    if _JOBS[job_id]["cancelled"]:
                        raise RuntimeError("Job cancelled by user")
                    _JOBS[job_id]["status"] = "processing"
                    _JOBS[job_id]["progress"] = int(pct)
                    _JOBS[job_id]["stage"] = msg
                    _persist_job(_JOBS[job_id])

            _progress_cb(15, "Validating file structure & preserving original...")
            res = runner_fn(file_bytes, filename, use_vision=use_vision, progress_cb=_progress_cb)
            elapsed = int((time.time() - t0) * 1000)

            # 3. Check cancellation BEFORE committing results
            if _is_cancelled():
                _mark_cancelled()
                return

            if isinstance(res, dict) and res.get("success") is False:
                with _JOBS_LOCK:
                    _JOBS[job_id].update({
                        "status": "failed",
                        "error": res.get("error") or "Reconstruction failed",
                        "stage": "Failed",
                        "result": res,
                        "elapsed_ms": elapsed,
                    })
                    _persist_job(_JOBS[job_id])
                return

            res_to_cache = dict(res) if isinstance(res, dict) else {"data": res}
            res_to_cache["elapsed_ms"] = elapsed
            _put_cache(cache_key, res_to_cache)

            res_for_job = dict(res_to_cache)
            res_for_job["filename"] = filename
            with _JOBS_LOCK:
                if _JOBS[job_id]["cancelled"]:
                    _JOBS[job_id]["status"] = "cancelled"
                    _JOBS[job_id]["stage"] = "Cancelled"
                else:
                    _JOBS[job_id].update({
                        "status": "completed",
                        "progress": 100,
                        "stage": "Reconstruction ready",
                        "result": res_for_job,
                        "elapsed_ms": elapsed,
                    })
                _persist_job(_JOBS[job_id])
        except Exception as exc:
            with _JOBS_LOCK:
                is_canc = bool(_JOBS[job_id]["cancelled"])
                _JOBS[job_id].update({
                    "status": "cancelled" if is_canc else "failed",
                    "error": None if is_canc else str(exc),
                    "stage": "Cancelled" if is_canc else "Stopped",
                    "elapsed_ms": int((time.time() - t0) * 1000),
                })
                _persist_job(_JOBS[job_id])

    _EXECUTOR.submit(_task)
    return job_id


def get_job_status(job_id: str) -> dict | None:
    with _JOBS_LOCK:
        job = _JOBS.get(job_id)
        if job:
            return dict(job)
    return _load_job_from_db(job_id)


def cancel_job(job_id: str) -> bool:
    with _JOBS_LOCK:
        job = _JOBS.get(job_id)
        if not job:
            return False
        job["cancelled"] = True
        if job["status"] in ("queued", "processing"):
            job["status"] = "cancelled"
            job["stage"] = "Cancelled"
        _persist_job(job)
        return True
