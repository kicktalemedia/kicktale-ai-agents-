"""Environment-based provider factory. Construction never makes network calls."""
from __future__ import annotations

import os

from production_orchestrator.agent_runtime import AgentRuntime, SkillRegistry
from production_orchestrator.providers.anthropic import AnthropicProvider
from production_orchestrator.providers.gemini import GeminiProvider
from production_orchestrator.providers.groq import GroqProvider


def create_provider_from_env():
    """Create the explicitly selected provider; never silently switch or spend."""
    name = os.getenv("AI_PROVIDER", "gemini").strip().lower()
    timeout = float(os.getenv("AI_PROVIDER_TIMEOUT_SECONDS", "60"))
    if name == "gemini":
        return GeminiProvider(timeout_seconds=timeout)
    if name == "groq":
        return GroqProvider(timeout_seconds=timeout)
    if name == "anthropic":
        return AnthropicProvider(timeout_seconds=timeout)
    raise ValueError("Unsupported AI_PROVIDER. Choose gemini, groq, or anthropic.")


def create_runtime_from_env(*, skills_root: str = "skills") -> AgentRuntime:
    """Build a runtime using the selected provider; API calls occur only on run()."""
    return AgentRuntime(skills=SkillRegistry(skills_root), provider=create_provider_from_env())
