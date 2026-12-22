"""GOMZI BOB PRO V10 — Job Lifecycle, Cache Isolation, Security & Bootstrap Tests."""
from __future__ import annotations

import os
import sys
import time

import pytest

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from reconstruction_engine import job_queue
from scripts.bootstrap_env import check_environment


def test_v10_cancelled_job_never_transitions_to_completed_even_on_cache_hit():
    payload = b"gomzi_v10_cancel_cache_test_" + str(time.time()).encode("ascii")

    def _runner(file_bytes, filename, use_vision=True, progress_cb=None):
        time.sleep(0.15)
        return {"success": True, "filename": filename, "blocks": 3}

    # Prime cache with first job
    j1 = job_queue.submit_reconstruction_job(payload, "alpha.cdr", runner_fn=_runner)
    for _ in range(40):
        st1 = job_queue.get_job_status(j1)
        if st1 and st1["status"] == "completed":
            break
        time.sleep(0.05)
    assert st1["status"] == "completed"
    assert st1["result"]["filename"] == "alpha.cdr"

    # Submit second job with same bytes (beta.cdr) and cancel immediately
    j2 = job_queue.submit_reconstruction_job(payload, "beta.cdr", runner_fn=_runner)
    assert job_queue.cancel_job(j2) is True
    time.sleep(0.25)
    st2 = job_queue.get_job_status(j2)
    assert st2["status"] == "cancelled"
    assert st2["result"] is None


def test_v10_cancelled_running_job_stays_cancelled():
    payload = b"gomzi_v10_cancel_running_" + str(time.time()).encode("ascii")

    def _slow_runner(file_bytes, filename, use_vision=True, progress_cb=None):
        time.sleep(0.25)
        return {"success": True, "filename": filename, "blocks": 5}

    jid = job_queue.submit_reconstruction_job(payload, "gamma.cdr", runner_fn=_slow_runner)
    time.sleep(0.05)
    assert job_queue.cancel_job(jid) is True
    time.sleep(0.35)
    st = job_queue.get_job_status(jid)
    assert st["status"] == "cancelled"


def test_v10_bounded_cache_eviction():
    for i in range(job_queue.MAX_CACHE_ENTRIES + 6):
        job_queue._put_cache(f"v10_evict_key_{i}", {"idx": i})
    with job_queue._JOBS_LOCK:
        assert len(job_queue._RESULT_CACHE) <= job_queue.MAX_CACHE_ENTRIES


def test_v10_production_secret_requires_env(monkeypatch):
    from app import _resolve_persistent_secret_key

    monkeypatch.delenv("SECRET_KEY", raising=False)
    with pytest.raises(RuntimeError):
        _resolve_persistent_secret_key(prod=True)


def test_v10_bootstrap_env_check():
    info = check_environment()
    assert info["python"]
    assert all(info["writable_dirs"].values())
