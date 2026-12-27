"""Environment-based provider construction; no API calls happen here."""
from __future__ import annotations

import os
from pathlib import Path

from production_orchestrator.agent_runtime import AgentRuntime, AgentRuntimeError, SkillRegistry
from production_orchestrator.providers.anthropic import AnthropicProvider


def create_provider_from_env():
    provider_name = os.getenv("AI_PROVIDER", "anthropic").strip().lower()
    if provider_name != "anthropic":
        raise AgentRuntimeError(
            f"Unsupported AI_PROVIDER '{provider_name}'. Currently supported: anthropic."
        )
    return AnthropicProvider(
        api_key=os.getenv("ANTHROPIC_API_KEY"),
        model=os.getenv("ANTHROPIC_MODEL") or None,
        max_tokens=int(os.getenv("ANTHROPIC_MAX_TOKENS", "4096")),
        timeout_seconds=float(os.getenv("AI_PROVIDER_TIMEOUT_SECONDS", "60")),
    )


def create_runtime_from_env(*, skills_root: str | Path = "skills", provider=None) -> AgentRuntime:
    """Build an executable runtime. Network use starts only when an agent runs."""
    return AgentRuntime(
        skills=SkillRegistry(skills_root),
        provider=provider if provider is not None else create_provider_from_env(),
    )
