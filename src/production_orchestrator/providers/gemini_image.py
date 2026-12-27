"""Gemini image-generation adapter using the stateless Interactions REST API."""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class ImageGenerationError(RuntimeError):
    """Raised when an image provider cannot produce a valid image."""


class GeminiImageProvider:
    """Generate one PNG/JPEG image per prompt; no calls occur during construction."""

    endpoint = "https://generativelanguage.googleapis.com/v1beta/interactions"

    def __init__(self, *, api_key: str | None = None, model: str | None = None,
                 image_size: str | None = None, timeout_seconds: float = 180):
        self.api_key = api_key or os.getenv("GEMINI_API_KEY")
        self.model = model or os.getenv("GEMINI_IMAGE_MODEL", "gemini-3.1-flash-image")
        self.image_size = image_size or os.getenv("GEMINI_IMAGE_SIZE", "1K")
        self.timeout_seconds = timeout_seconds
        if self.image_size not in {"1K", "2K", "4K"}:
            raise ValueError("GEMINI_IMAGE_SIZE must be 1K, 2K, or 4K.")
        if self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive.")

    @classmethod
    def from_env(cls) -> "GeminiImageProvider":
        return cls(timeout_seconds=float(os.getenv("GEMINI_IMAGE_TIMEOUT_SECONDS", "180")))

    def generate(self, *, prompt: str, output_path: str | Path,
                 aspect_ratio: str = "9:16") -> dict:
        if not self.api_key:
            raise ImageGenerationError("Gemini API key is not configured. Set GEMINI_API_KEY.")
        if not isinstance(prompt, str) or not prompt.strip():
            raise ImageGenerationError("Image generation prompt must be non-empty.")
        allowed_ratios = {"1:1", "2:3", "3:2", "3:4", "4:3", "4:5", "5:4", "9:16", "16:9", "21:9"}
        if aspect_ratio not in allowed_ratios:
            raise ImageGenerationError("Unsupported image aspect ratio.")
        payload = {
            "model": self.model,
            "input": [{"type": "text", "text": prompt}],
            "response_format": {
                "type": "image", "aspect_ratio": aspect_ratio,
                "image_size": self.image_size, "mime_type": "image/png",
            },
            "store": False,
        }
        request = Request(
            self.endpoint, data=json.dumps(payload).encode("utf-8"),
            headers={"content-type": "application/json", "x-goog-api-key": self.api_key},
            method="POST",
        )
        try:
            with urlopen(request, timeout=self.timeout_seconds) as response:
                body = response.read().decode("utf-8")
        except HTTPError as exc:
            raise ImageGenerationError(f"Gemini image API returned HTTP {exc.code}.") from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise ImageGenerationError(f"Gemini image API request failed: {type(exc).__name__}.") from exc
        try:
            data = json.loads(body)
            image_part = next(
                part for step in data.get("steps", []) if step.get("type") == "model_output"
                for part in step.get("content", []) if part.get("type") == "image"
            )
            raw = base64.b64decode(image_part["data"], validate=True)
            mime_type = image_part.get("mime_type", "image/png")
        except (json.JSONDecodeError, KeyError, StopIteration, TypeError, ValueError) as exc:
            raise ImageGenerationError("Gemini response did not contain a valid generated image.") from exc
        if mime_type not in {"image/png", "image/jpeg"}:
            raise ImageGenerationError("Gemini returned an unsupported image format.")
        if mime_type == "image/png" and not raw.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ImageGenerationError("Gemini returned invalid PNG data.")
        if mime_type == "image/jpeg" and not raw.startswith(b"\xff\xd8\xff"):
            raise ImageGenerationError("Gemini returned invalid JPEG data.")
        destination = Path(output_path).expanduser().resolve()
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(raw)
        return {"path": str(destination), "mime_type": mime_type, "model": self.model,
                "size_bytes": len(raw)}
