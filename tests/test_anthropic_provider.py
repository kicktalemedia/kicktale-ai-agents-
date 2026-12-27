import io
import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from production_orchestrator.agent_runtime import AgentRuntimeError
from production_orchestrator.providers.anthropic import AnthropicProvider


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return json.dumps(self.payload).encode("utf-8")


class AnthropicProviderTests(unittest.TestCase):
    def test_missing_key_fails_without_network_call(self):
        provider = AnthropicProvider(api_key="")
        with patch("production_orchestrator.providers.anthropic.urlopen") as mocked:
            with self.assertRaises(AgentRuntimeError):
                provider.generate(system_prompt="system", user_prompt="user")
            mocked.assert_not_called()

    def test_extracts_text_from_messages_response(self):
        provider = AnthropicProvider(api_key="test-key", model="claude-haiku-5-5")
        response = FakeResponse({"content": [
            {"type": "thinking", "thinking": "hidden"},
            {"type": "text", "text": json.dumps({"status": "ready"})}
        ]})
        with patch("production_orchestrator.providers.anthropic.urlopen", return_value=response) as mocked:
            result = provider.generate(system_prompt="system", user_prompt="user")
        self.assertEqual(result, json.dumps({"status": "ready"}))
        request = mocked.call_args.args[0]
        self.assertEqual(request.get_header("X-api-key"), "test-key")
        self.assertEqual(json.loads(request.data)["model"], "claude-haiku-5-5")

    def test_http_error_is_sanitized(self):
        provider = AnthropicProvider(api_key="test-key")
        error = HTTPError("https://example.invalid", 429, "rate limit", {}, io.BytesIO(b"private"))
        with patch("production_orchestrator.providers.anthropic.urlopen", side_effect=error):
            with self.assertRaisesRegex(AgentRuntimeError, "HTTP 429"):
                provider.generate(system_prompt="system", user_prompt="user")

    def test_empty_response_fails(self):
        provider = AnthropicProvider(api_key="test-key")
        with patch("production_orchestrator.providers.anthropic.urlopen", return_value=FakeResponse({"content": []})):
            with self.assertRaises(AgentRuntimeError):
                provider.generate(system_prompt="system", user_prompt="user")

    def test_empty_prompts_fail(self):
        provider = AnthropicProvider(api_key="test-key")
        with self.assertRaises(AgentRuntimeError):
            provider.generate(system_prompt="", user_prompt="user")


if __name__ == "__main__":
    unittest.main()
