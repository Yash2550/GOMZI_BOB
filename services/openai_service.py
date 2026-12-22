"""Centralized OpenAI Python SDK Service for GOMZI BOB PRO (V11.0)."""
from __future__ import annotations

import base64
import io
import mimetypes
import os
from typing import Any, Dict, List, Optional

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv(override=True)

_ALLOWED_IMAGE_MIMES = {"image/png", "image/jpeg", "image/webp", "image/gif"}


def aspect_ratio_to_openai_size(aspect_ratio: str) -> str:
    """Map packaging aspect ratio strings to OpenAI GPT Image supported sizes."""
    ar = (aspect_ratio or "1:1").strip()
    if ar in ("9:16", "2:3", "3:4", "7:11"):
        return "1024x1536"
    if ar in ("16:9", "3:1", "4:1", "4:3"):
        return "1536x1024"
    return "1024x1024"


def compute_print_resolution(width_mm: float, height_mm: float, dpi: int = 300) -> Dict[str, Any]:
    """Calculate exact physical print pixel dimensions, aspect ratio, and megapixels."""
    w_mm = max(1.0, float(width_mm))
    h_mm = max(1.0, float(height_mm))
    eff_dpi = max(72, int(dpi))
    w_px = int(round((w_mm / 25.4) * eff_dpi))
    h_px = int(round((h_mm / 25.4) * eff_dpi))
    mp = round((w_px * h_px) / 1_000_000.0, 2)
    return {
        "width_mm": round(w_mm, 2),
        "height_mm": round(h_mm, 2),
        "dpi": eff_dpi,
        "width_px": w_px,
        "height_px": h_px,
        "aspect_ratio": round(w_mm / h_mm, 2),
        "total_megapixels": mp,
    }


class OpenAIService:
    """Thread-safe wrapper around the official OpenAI Python SDK."""

    def __init__(self, api_key: Optional[str] = None) -> None:
        load_dotenv(override=True)
        resolved_key = (api_key or os.getenv("OPENAI_API_KEY") or "").strip().strip("'\"")
        if not resolved_key:
            raise RuntimeError("OPENAI_API_KEY is not configured in environment.")
        base_url = (os.getenv("OPENAI_BASE_URL") or "https://api.openai.com/v1").strip()
        timeout = float(os.getenv("OPENAI_TIMEOUT") or 180)
        max_retries = int(os.getenv("OPENAI_MAX_RETRIES") or 2)

        self.client = OpenAI(
            api_key=resolved_key,
            base_url=base_url,
            timeout=timeout,
            max_retries=max_retries,
        )
        self.text_model = (os.getenv("OPENAI_TEXT_MODEL") or "gpt-6.2-sol").strip()
        self.reasoning_model = (os.getenv("OPENAI_REASONING_MODEL") or "gpt-6.3-astra").strip()
        self.image_model = (os.getenv("OPENAI_IMAGE_MODEL") or "gpt-image-2.6-sunburst").strip()
        self.fast_image_model = (os.getenv("OPENAI_FAST_IMAGE_MODEL") or "gpt-image-2.6-flare").strip()

    def list_available_models(self) -> List[str]:
        """Return model IDs accessible to the configured OpenAI project key."""
        resp = self.client.models.list()
        return [m.id for m in getattr(resp, "data", []) if getattr(m, "id", None)]

    def generate_text(self, prompt: str, model: Optional[str] = None) -> str:
        """Generate text using OpenAI Responses API."""
        target_model = (model or self.text_model).strip()
        response = self.client.responses.create(
            model=target_model,
            input=prompt,
        )
        return getattr(response, "output_text", "") or ""

    def generate_image(
        self,
        prompt: str,
        model: Optional[str] = None,
        size: str = "1536x1024",
        quality: str = "high",
    ) -> bytes:
        """Generate a packaging image and return raw PNG bytes."""
        target_model = (model or self.image_model).strip()
        response = self.client.images.generate(
            model=target_model,
            prompt=prompt,
            size=size,
            quality=quality,
            n=1,
        )
        item = response.data[0]
        b64 = getattr(item, "b64_json", None)
        if not b64:
            raise RuntimeError("OpenAI image response did not include b64_json data.")
        return base64.b64decode(b64)

    def edit_image(
        self,
        image_bytes: bytes,
        prompt: str,
        mask_bytes: Optional[bytes] = None,
        model: Optional[str] = None,
        size: str = "1536x1024",
        quality: str = "high",
    ) -> bytes:
        """Edit an existing packaging image (with optional alpha mask) via OpenAI Images Edit API."""
        target_model = (model or self.image_model).strip()
        img_bio = io.BytesIO(image_bytes)
        img_bio.name = "label.png"
        kwargs: Dict[str, Any] = {
            "model": target_model,
            "image": img_bio,
            "prompt": prompt,
            "size": size,
            "quality": quality,
        }
        if mask_bytes:
            mask_bio = io.BytesIO(mask_bytes)
            mask_bio.name = "mask.png"
            kwargs["mask"] = mask_bio
        response = self.client.images.edit(**kwargs)
        item = response.data[0]
        b64 = getattr(item, "b64_json", None)
        if not b64:
            raise RuntimeError("OpenAI image edit response did not include b64_json data.")
        return base64.b64decode(b64)

    def analyze_image(
        self,
        image_path: str,
        prompt: str,
        model: Optional[str] = None,
    ) -> str:
        """Analyze a packaging image using OpenAI Responses API with MIME validation."""
        if not image_path or not os.path.isfile(image_path):
            raise FileNotFoundError(f"Image not found: {image_path}")
        mime, _ = mimetypes.guess_type(image_path)
        mime = (mime or "image/png").lower()
        if mime not in _ALLOWED_IMAGE_MIMES:
            raise ValueError(f"Unsupported image MIME type: {mime}")

        with open(image_path, "rb") as f:
            encoded = base64.b64encode(f.read()).decode("ascii")

        target_model = (model or self.text_model).strip()
        response = self.client.responses.create(
            model=target_model,
            input=[
                {
                    "role": "user",
                    "content": [
                        {"type": "input_text", "text": prompt},
                        {"type": "input_image", "image_url": f"data:{mime};base64,{encoded}"},
                    ],
                }
            ],
        )
        return getattr(response, "output_text", "") or ""

    def transcribe_audio(
        self,
        audio_bytes: bytes,
        filename: str = "voice.webm",
        language: Optional[str] = None,
    ) -> str:
        """Transcribe Gujarati, Hindi, or English voice audio."""
        bio = io.BytesIO(audio_bytes)
        bio.name = filename or "voice.webm"
        kwargs: Dict[str, Any] = {
            "model": "whisper-1",
            "file": bio,
        }
        if language:
            kwargs["language"] = language.split("-")[0].lower()
        resp = self.client.audio.transcriptions.create(**kwargs)
        return getattr(resp, "text", "") or ""

    def test_connection(self) -> Dict[str, Any]:
        """Verify API key connectivity via models.list() without incurring generation cost."""
        models = self.list_available_models()
        return {
            "ok": True,
            "model_count": len(models),
            "configured_text_model": self.text_model,
            "configured_image_model": self.image_model,
        }
