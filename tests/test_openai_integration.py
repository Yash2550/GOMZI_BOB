"""Tests for OpenAI SDK Service, .env/.gitignore security, and Provider Catalog."""
from __future__ import annotations

import base64
import os
import sys
from types import SimpleNamespace

import pytest
from PIL import Image

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

import ai_provider_service
from services.openai_service import (
    OpenAIService,
    aspect_ratio_to_openai_size,
    compute_print_resolution,
)


def test_gitignore_and_env_example_and_no_hardcoded_key():
    with open(os.path.join(ROOT_DIR, ".gitignore"), "r", encoding="utf-8") as f:
        gi = f.read()
    for entry in (".env", ".env.local", ".env.production", ".env.*", "secrets/", "credentials/"):
        assert entry in gi

    with open(os.path.join(ROOT_DIR, ".env.example"), "r", encoding="utf-8") as f:
        ex = f.read()
    assert "OPENAI_API_KEY=your_openai_api_key_here" in ex
    assert "sk-proj-" not in ex

    for rel in ("services/openai_service.py", "ai_provider_service.py", "ai_generator_routes.py", ".env.example"):
        with open(os.path.join(ROOT_DIR, rel), "r", encoding="utf-8") as f:
            txt = f.read()
        assert "sk-proj-" not in txt, f"Hardcoded OpenAI key found in {rel}!"


def test_provider_status_masks_openai_key_and_exposes_v11_models(monkeypatch):
    # Catalog and masking are local behavior; never depend on a real credential or .env.
    monkeypatch.setattr(ai_provider_service, "load_dotenv", lambda **kwargs: None)
    fake_key = "not-a-real-key-catalog-fixture-0000"
    monkeypatch.setenv("OPENAI_API_KEY", fake_key)
    providers = ai_provider_service.get_provider_status()
    oa = next((p for p in providers if p["id"] == "openai"), None)
    assert oa is not None
    assert oa["is_configured"] is True
    masked = oa.get("masked_key") or ""
    assert masked != "" and ("•" in masked or "..." in masked)
    assert len(masked) < 24 and fake_key not in masked  # never exposes full key
    model_ids = {m["id"] for m in oa["models"]}
    assert {"gpt-image-2.6-sunburst", "gpt-image-2.6-flare", "gpt-6.2-sol", "gpt-6.3-astra"}.issubset(model_ids)


def test_openai_service_sdk_methods_and_mime_guard(tmp_path):
    svc = OpenAIService(api_key="sk-test-mock-key-0000")

    # Mock client calls without incurring paid API usage
    png_b64 = base64.b64encode(b"\x89PNG\r\n\x1a\nfake").decode("ascii")
    svc.client = SimpleNamespace(
        models=SimpleNamespace(list=lambda: SimpleNamespace(data=[SimpleNamespace(id="gpt-6.2-sol"), SimpleNamespace(id="gpt-image-2.6-sunburst")])),
        responses=SimpleNamespace(create=lambda **kw: SimpleNamespace(output_text="OK")),
        images=SimpleNamespace(
            generate=lambda **kw: SimpleNamespace(data=[SimpleNamespace(b64_json=png_b64)]),
            edit=lambda **kw: SimpleNamespace(data=[SimpleNamespace(b64_json=png_b64)]),
        ),
        audio=SimpleNamespace(transcriptions=SimpleNamespace(create=lambda **kw: SimpleNamespace(text="ગોમઝી પ્રોટીન"))),
    )

    assert svc.generate_text("Reply only with OK") == "OK"
    assert svc.generate_image("Whey label").startswith(b"\x89PNG")
    assert svc.edit_image(b"\x89PNGfake", "Change background to matte black").startswith(b"\x89PNG")
    assert svc.transcribe_audio(b"RIFF...", filename="voice.webm", language="gu-IN") == "ગોમઝી પ્રોટીન"
    conn = svc.test_connection()
    assert conn["ok"] is True and conn["model_count"] == 2

    assert aspect_ratio_to_openai_size("3:1") == "1536x1024"
    assert aspect_ratio_to_openai_size("2:3") == "1024x1536"
    assert aspect_ratio_to_openai_size("1:1") == "1024x1024"

    calc_300 = compute_print_resolution(315, 110, 300)
    assert calc_300["width_px"] == 3720 and calc_300["height_px"] == 1299
    calc_600 = compute_print_resolution(315, 110, 600)
    assert calc_600["width_px"] == 7441 and calc_600["height_px"] == 2598

    img_p = tmp_path / "label.png"
    Image.new("RGB", (16, 16), (255, 255, 255)).save(img_p)
    assert svc.analyze_image(str(img_p), "Check label") == "OK"

    bad_p = tmp_path / "bad.txt"
    bad_p.write_text("not an image", encoding="utf-8")
    with pytest.raises(ValueError):
        svc.analyze_image(str(bad_p), "Check")
