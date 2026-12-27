"""Groq OpenAI-compatible chat completions adapter (stdlib only)."""
from __future__ import annotations

import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from production_orchestrator.agent_runtime import AgentRuntimeError


class GroqProvider:
    """Optional provider for models available on Groq's free developer tier."""

    endpoint = "https://api.groq.com/openai/v1/chat/completions"

    def __init__(self, *, api_key: str | None = None, model: str | None = None,
                 max_tokens: int | None = None, timeout_seconds: float = 60):
        self.api_key = api_key or os.getenv("GROQ_API_KEY")
        self.model = model or os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
        self.max_tokens = max_tokens or int(os.getenv("GROQ_MAX_OUTPUT_TOKENS", "4096"))
        self.timeout_seconds = timeout_seconds
        if not self.model or self.max_tokens < 1 or self.timeout_seconds <= 0:
            raise ValueError("Model, token limit and timeout must be valid.")

    def generate(self, *, system_prompt: str, user_prompt: str) -> str:
        if not self.api_key:
            raise AgentRuntimeError("Groq API key is not configured. Set GROQ_API_KEY.")
        if not system_prompt.strip() or not user_prompt.strip():
            raise AgentRuntimeError("System and user prompts must be non-empty.")
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "max_tokens": self.max_tokens,
            "temperature": 0.6,
            "response_format": {"type": "json_object"},
        }
        request = Request(
            self.endpoint, data=json.dumps(payload).encode("utf-8"),
            headers={"content-type": "application/json", "authorization": f"Bearer {self.api_key}"},
            method="POST",
        )
        try:
            with urlopen(request, timeout=self.timeout_seconds) as response:
                body = response.read().decode("utf-8")
        except HTTPError as exc:
            raise AgentRuntimeError(f"Groq API returned HTTP {exc.code}.") from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise AgentRuntimeError(f"Groq API request failed: {type(exc).__name__}.") from exc
        try:
            data = json.loads(body)
            result = data["choices"][0]["message"]["content"]
        except (json.JSONDecodeError, KeyError, IndexError, TypeError) as exc:
            raise AgentRuntimeError("Groq API response did not contain usable text.") from exc
        if not isinstance(result, str) or not result.strip():
            raise AgentRuntimeError("Groq API returned empty text.")
        return result.strip()
