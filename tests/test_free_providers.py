"""Offline tests for free-tier provider adapters and provider selection."""
import json
import os
import unittest
from unittest.mock import patch

from production_orchestrator.agent_runtime import AgentRuntimeError
from production_orchestrator.providers.factory import create_provider_from_env
from production_orchestrator.providers.gemini import GeminiProvider
from production_orchestrator.providers.groq import GroqProvider


class FakeResponse:
    def __init__(self, body):
        self.body = json.dumps(body).encode()
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def read(self): return self.body


class ProviderTests(unittest.TestCase):
    def test_gemini_parses_text(self):
        response = {"candidates": [{"content": {"parts": [{"text": '{"status":"ready"}'}]}}]}
        with patch("production_orchestrator.providers.gemini.urlopen", return_value=FakeResponse(response)):
            result = GeminiProvider(api_key="test").generate(system_prompt="sys", user_prompt="usr")
        self.assertEqual(result, '{"status":"ready"}')

    def test_groq_parses_text(self):
        response = {"choices": [{"message": {"content": '{"status":"ready"}'}}]}
        with patch("production_orchestrator.providers.groq.urlopen", return_value=FakeResponse(response)):
            result = GroqProvider(api_key="test").generate(system_prompt="sys", user_prompt="usr")
        self.assertEqual(result, '{"status":"ready"}')

    def test_missing_keys_fail_before_network(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(AgentRuntimeError):
                GeminiProvider().generate(system_prompt="sys", user_prompt="usr")
            with self.assertRaises(AgentRuntimeError):
                GroqProvider().generate(system_prompt="sys", user_prompt="usr")

    def test_factory_defaults_to_gemini_without_network(self):
        with patch.dict(os.environ, {"AI_PROVIDER": "gemini", "GEMINI_API_KEY": "test"}, clear=True):
            self.assertIsInstance(create_provider_from_env(), GeminiProvider)

    def test_factory_can_select_groq(self):
        with patch.dict(os.environ, {"AI_PROVIDER": "groq", "GROQ_API_KEY": "test"}, clear=True):
            self.assertIsInstance(create_provider_from_env(), GroqProvider)

    def test_unknown_provider_rejected(self):
        with patch.dict(os.environ, {"AI_PROVIDER": "unknown"}, clear=True):
            with self.assertRaises(ValueError):
                create_provider_from_env()


if __name__ == "__main__":
    unittest.main()
