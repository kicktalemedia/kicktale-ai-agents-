"""Anthropic Messages API adapter using only the Python standard library.

No request is made at import or construction time. A call is made only when
AgentRuntime invokes generate(), and only when an API key is configured.
"""
from __future__ import annotations

import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from production_orchestrator.agent_runtime import AgentRuntimeError


class AnthropicProvider:
    """Implements AgentProvider for Anthropic's Messages API."""

    endpoint = "https://api.anthropic.com/v1/messages"
    api_version = "2023-06-01"

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str | None = None,
        max_tokens: int = 4096,
        timeout_seconds: float = 60,
    ):
        self.api_key = api_key or os.getenv("ANTHROPIC_API_KEY")
        self.model = model or os.getenv("ANTHROPIC_MODEL", "claude-haiku-5-5")
        self.max_tokens = max_tokens
        self.timeout_seconds = timeout_seconds
        if not isinstance(self.max_tokens, int) or self.max_tokens < 1:
            raise ValueError("max_tokens must be a positive integer.")
        if self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive.")

    def generate(self, *, system_prompt: str, user_prompt: str) -> str:
        if not self.api_key:
            raise AgentRuntimeError(
                "Anthropic API key is not configured. Set ANTHROPIC_API_KEY to enable this provider."
            )
        if not system_prompt.strip() or not user_prompt.strip():
            raise AgentRuntimeError("System and user prompts must be non-empty.")

        payload = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_prompt}],
        }
        request = Request(
            self.endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "content-type": "application/json",
                "x-api-key": self.api_key,
                "anthropic-version": self.api_version,
            },
            method="POST",
        )
        try:
            with urlopen(request, timeout=self.timeout_seconds) as response:
                body = response.read().decode("utf-8")
        except HTTPError as exc:
            # Do not expose response bodies; they can contain provider details.
            raise AgentRuntimeError(f"Anthropic API returned HTTP {exc.code}.") from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise AgentRuntimeError(
                f"Anthropic API request failed: {type(exc).__name__}."
            ) from exc

        try:
            data = json.loads(body)
        except json.JSONDecodeError as exc:
            raise AgentRuntimeError("Anthropic API returned invalid JSON.") from exc

        content = data.get("content") if isinstance(data, dict) else None
        if not isinstance(content, list):
            raise AgentRuntimeError("Anthropic API response did not contain a content array.")
        text_parts = [
            item.get("text", "")
            for item in content
            if isinstance(item, dict) and item.get("type") == "text"
        ]
        result = "\n".join(part for part in text_parts if isinstance(part, str)).strip()
        if not result:
            raise AgentRuntimeError("Anthropic API response contained no text output.")
        return result
