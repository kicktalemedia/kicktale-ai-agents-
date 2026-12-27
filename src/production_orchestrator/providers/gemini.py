"""Google Gemini generateContent adapter (stdlib only; no import-time network calls)."""
from __future__ import annotations

import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from production_orchestrator.agent_runtime import AgentRuntimeError


class GeminiProvider:
    """AgentProvider implementation for the Google Gemini REST API."""

    endpoint = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

    def __init__(self, *, api_key: str | None = None, model: str | None = None,
                 max_tokens: int | None = None, timeout_seconds: float = 60):
        self.api_key = api_key or os.getenv("GEMINI_API_KEY")
        self.model = model or os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
        self.max_tokens = max_tokens or int(os.getenv("GEMINI_MAX_OUTPUT_TOKENS", "4096"))
        self.timeout_seconds = timeout_seconds
        if not self.model or "/" in self.model:
            raise ValueError("A valid Gemini model name is required.")
        if self.max_tokens < 1 or self.timeout_seconds <= 0:
            raise ValueError("Token limit and timeout must be positive.")

    def generate(self, *, system_prompt: str, user_prompt: str) -> str:
        if not self.api_key:
            raise AgentRuntimeError("Gemini API key is not configured. Set GEMINI_API_KEY.")
        if not system_prompt.strip() or not user_prompt.strip():
            raise AgentRuntimeError("System and user prompts must be non-empty.")
        payload = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "maxOutputTokens": self.max_tokens,
                "temperature": 0.6,
            },
        }
        request = Request(
            self.endpoint.format(model=self.model),
            data=json.dumps(payload).encode("utf-8"),
            headers={"content-type": "application/json", "x-goog-api-key": self.api_key},
            method="POST",
        )
        try:
            with urlopen(request, timeout=self.timeout_seconds) as response:
                body = response.read().decode("utf-8")
        except HTTPError as exc:
            raise AgentRuntimeError(f"Gemini API returned HTTP {exc.code}.") from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise AgentRuntimeError(f"Gemini API request failed: {type(exc).__name__}.") from exc
        try:
            data = json.loads(body)
            parts = data["candidates"][0]["content"]["parts"]
            result = "\n".join(p.get("text", "") for p in parts if isinstance(p, dict))
        except (json.JSONDecodeError, KeyError, IndexError, TypeError) as exc:
            raise AgentRuntimeError("Gemini API response did not contain usable text.") from exc
        result = result.strip()
        if not result:
            raise AgentRuntimeError("Gemini API returned empty text (possibly blocked or token-limited).")
        return result
