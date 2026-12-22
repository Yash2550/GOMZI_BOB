"""
Tests for Non-Blocking Background OCR Job Lifecycle, Tenant Isolation,
Cancellation, and 30-Operation Consecutive Stability + RAM Bounds.
"""
import io
import os
import sys
import time

import psutil
import pytest
from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def _make_img_bytes(label: str) -> bytes:
    im = Image.new("RGB", (540, 180), (246, 246, 246))
    ImageDraw.Draw(im).text((40, 65), label, fill=(20, 20, 20))
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


def test_ocr_job_submit_poll_cancel_and_ownership():
    from app import app

    prev_csrf = app.config.get("WTF_CSRF_ENABLED", True)
    app.config["WTF_CSRF_ENABLED"] = False
    try:
        c_cust = app.test_client()
        c_admin = app.test_client()
        assert c_cust.post("/api/auth/login", json={"identifier": "customer@gomzi.local", "password": "customer123"}).status_code == 200
        assert c_admin.post("/api/auth/login", json={"identifier": "admin@123", "password": "admin123"}).status_code == 200

        # 1. Submit job as customer -> immediate 202
        r_sub = c_cust.post(
            "/api/canva/ocr-jobs",
            data={"file": (io.BytesIO(_make_img_bytes("BIOTIN 15MG")), "t1.png"), "use_vision": "false"},
            content_type="multipart/form-data",
        )
        assert r_sub.status_code == 202
        jid = r_sub.get_json()["job_id"]

        # 2. Poll until completed
        final = None
        for _ in range(90):
            r_poll = c_cust.get(f"/api/canva/ocr-jobs/{jid}")
            assert r_poll.status_code == 200
            data = r_poll.get_json()
            if data["status"] == "completed":
                final = data
                break
            time.sleep(0.5)
        assert final is not None and final["result"]["success"] is True

        # 3. Cancel job submitted by admin -> customer cannot cancel/view admin's job (403)
        r_sub2 = c_admin.post(
            "/api/canva/ocr-jobs",
            data={"file": (io.BytesIO(_make_img_bytes("CREATINE 250G")), "t2.png"), "use_vision": "false"},
            content_type="multipart/form-data",
        )
        assert r_sub2.status_code == 202
        jid2 = r_sub2.get_json()["job_id"]
        assert c_cust.get(f"/api/canva/ocr-jobs/{jid2}").status_code == 403
        assert c_cust.post(f"/api/canva/ocr-jobs/{jid2}/cancel").status_code == 403
        assert c_admin.post(f"/api/canva/ocr-jobs/{jid2}/cancel").status_code == 200
    finally:
        app.config["WTF_CSRF_ENABLED"] = prev_csrf


def test_30_consecutive_ocr_operations_memory_and_stability():
    from app import app

    proc = psutil.Process(os.getpid())
    prev_csrf = app.config.get("WTF_CSRF_ENABLED", True)
    app.config["WTF_CSRF_ENABLED"] = False
    try:
        with app.test_client() as client:
            assert client.post("/api/auth/login", json={"identifier": "admin@123", "password": "admin123"}).status_code == 200
            rss_start_mb = proc.memory_info().rss / (1024 * 1024)

            for i in range(30):
                # Health check remains responsive throughout
                assert client.get("/health").status_code == 200
                r_sub = client.post(
                    "/api/canva/ocr-jobs",
                    data={"file": (io.BytesIO(_make_img_bytes(f"WHEY PROTEIN {i}")), f"op_{i}.png"), "use_vision": "false"},
                    content_type="multipart/form-data",
                )
                assert r_sub.status_code == 202
                jid = r_sub.get_json()["job_id"]
                done = False
                for _ in range(180):
                    p = client.get(f"/api/canva/ocr-jobs/{jid}").get_json()
                    if p["status"] == "completed":
                        done = True
                        break
                    time.sleep(0.25)
                assert done, f"OCR job {i} did not complete in time"

            rss_end_mb = proc.memory_info().rss / (1024 * 1024)
            # Ensure bounded memory growth across 30 consecutive operations
            assert (rss_end_mb - rss_start_mb) < 512.0, f"Excessive RSS growth: {rss_start_mb:.1f} -> {rss_end_mb:.1f} MB"
    finally:
        app.config["WTF_CSRF_ENABLED"] = prev_csrf
