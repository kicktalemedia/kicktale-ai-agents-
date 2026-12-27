import os
import unittest
from unittest.mock import patch

from production_orchestrator.agent_runtime import AgentRuntimeError
from production_orchestrator.providers.factory import create_provider_from_env, create_runtime_from_env
from production_orchestrator.providers.anthropic import AnthropicProvider


class ProviderFactoryTests(unittest.TestCase):
    def test_defaults_to_anthropic_without_network(self):
        with patch.dict(os.environ, {}, clear=True):
            provider = create_provider_from_env()
        self.assertIsInstance(provider, AnthropicProvider)
        self.assertEqual(provider.model, "claude-haiku-5-5")

    def test_reads_provider_configuration(self):
        with patch.dict(os.environ, {
            "AI_PROVIDER": "anthropic", "ANTHROPIC_API_KEY": "test-key",
            "ANTHROPIC_MODEL": "custom-model", "ANTHROPIC_MAX_TOKENS": "1234"
        }, clear=True):
            provider = create_provider_from_env()
        self.assertEqual(provider.api_key, "test-key")
        self.assertEqual(provider.model, "custom-model")
        self.assertEqual(provider.max_tokens, 1234)

    def test_rejects_unknown_provider(self):
        with patch.dict(os.environ, {"AI_PROVIDER": "unknown"}, clear=True):
            with self.assertRaisesRegex(AgentRuntimeError, "Unsupported AI_PROVIDER"):
                create_provider_from_env()

    def test_runtime_factory_does_not_call_provider(self):
        class Stub:
            def generate(self, **kwargs): raise AssertionError("not called")
        with patch.dict(os.environ, {}, clear=True):
            runtime = create_runtime_from_env(provider=Stub())
        self.assertIsNotNone(runtime)


if __name__ == "__main__":
    unittest.main()
