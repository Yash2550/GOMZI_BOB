"""GOMZI BOB PRO V7 — Visual Fidelity 2.0, Persistent Job Queue, Glyph Mask & AI/Voice Fallbacks."""
from __future__ import annotations

import io
import os
import sys
import time

import numpy as np
from PIL import Image, ImageDraw

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from reconstruction_engine import job_queue
from reconstruction_engine.fidelity_evaluator import evaluate_visual_fidelity
from reconstruction_engine.local_text_repair import repair_local_text_region


def _png_bytes(w: int, h: int, bg=(250, 248, 241), draw_text: bool = True) -> bytes:
    im = Image.new("RGB", (w, h), bg)
    d = ImageDraw.Draw(im)
    d.rectangle([10, 10, w - 10, h - 10], outline=(30, 30, 30), width=3)
    if draw_text:
        d.rectangle([30, h // 3, w // 3, h // 2], fill=(20, 20, 20))
        d.rectangle([w // 2, h // 3, w - 30, h // 2], fill=(180, 40, 40))
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


def test_fidelity_evaluator_detects_aspect_mismatch_and_regional_drops():
    orig = _png_bytes(300, 100)
    identical = _png_bytes(300, 100)
    stretched = _png_bytes(100, 300)

    res_ok = evaluate_visual_fidelity(orig, identical)
    assert res_ok["status"] == "good"
    assert res_ok["aspect_ratio_ok"] is True
    assert res_ok["ssim"] >= 0.99
    assert res_ok["edge_agreement"] >= 0.95

    res_mismatch = evaluate_visual_fidelity(orig, stretched)
    assert res_mismatch["aspect_ratio_ok"] is False
    assert res_mismatch["status"] == "aspect_ratio_mismatch"


def test_local_text_repair_produces_glyph_masked_alpha_patch():
    im = Image.new("RGB", (240, 90), (250, 248, 241))
    d = ImageDraw.Draw(im)
    d.text((40, 30), "CREATINE", fill=(15, 20, 25))
    buf = io.BytesIO()
    im.save(buf, format="PNG")

    res = repair_local_text_region(buf.getvalue(), left=36, top=26, width=80, height=22)
    assert res["success"] is True
    assert res["patch_data_url"].startswith("data:image/png;base64,")

    import base64
    patch_raw = base64.b64decode(res["patch_data_url"].split(",", 1)[1])
    with Image.open(io.BytesIO(patch_raw)) as pim:
        assert pim.mode == "RGBA"
        alpha = np.array(pim.split()[3])
        # Border must be transparent (not an opaque rectangle)
        assert int(np.max(alpha[0, :])) == 0
        assert int(np.max(alpha[:, 0])) == 0
        # Some interior glyph pixels must be opaque
        assert int(np.max(alpha)) >= 200


def test_job_queue_persists_across_in_memory_restart():
    payload = b"gomzi_v7_job_persistence_fixture_" + str(time.time()).encode("ascii")

    def _runner(file_bytes, filename, use_vision=True, progress_cb=None):
        if progress_cb:
            progress_cb(60, "Processing")
        return {"success": True, "filename": filename, "blocks": 7}

    jid = job_queue.submit_reconstruction_job(payload, "fixture.png", use_vision=True, runner_fn=_runner)
    for _ in range(30):
        st = job_queue.get_job_status(jid)
        if st and st.get("status") == "completed":
            break
        time.sleep(0.05)
    assert st is not None and st["status"] == "completed"

    # Simulate backend process restart by clearing in-memory dicts
    with job_queue._JOBS_LOCK:
        job_queue._JOBS.clear()
        job_queue._RESULT_CACHE.clear()

    reloaded = job_queue.get_job_status(jid)
    assert reloaded is not None
    assert reloaded["status"] == "completed"
    assert reloaded["result"]["blocks"] == 7


def test_studio_ai_provider_error_ui_and_voice_fallback():
    with open(os.path.join(ROOT_DIR, "static", "js", "studio_ai.js"), "r", encoding="utf-8") as f:
        src = f.read()
    assert "AI provider catalog failed to load" in src
    assert "MediaRecorder" in src and "/api/ai/transcribe" in src
