import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
import io

from production_orchestrator.agent_runtime import AgentRuntimeError
from production_orchestrator.research_sources.tavily import TavilySearchProvider


class FakeResponse:
    def __init__(self, payload): self.payload = payload
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def read(self, size=-1): return json.dumps(self.payload).encode("utf-8")


class TavilySearchTests(unittest.TestCase):
    def test_missing_key_fails_without_network(self):
        provider = TavilySearchProvider(api_key="")
        with patch("production_orchestrator.research_sources.tavily.urlopen") as mocked:
            with self.assertRaisesRegex(AgentRuntimeError, "not configured"):
                provider.search("test")
            mocked.assert_not_called()

    def test_maps_search_results_to_cautious_source_records(self):
        provider = TavilySearchProvider(api_key="test-key")
        payload = {"results": [{
            "url": "https://example.com/report", "title": "A report",
            "content": "Short excerpt", "raw_content": "Full retrieved text",
            "published_date": "2026-01-02", "score": 0.91
        }]}
        with patch("production_orchestrator.research_sources.tavily.urlopen", return_value=FakeResponse(payload)) as mocked:
            sources = provider.search("example question", max_results=3)
        self.assertEqual(len(sources), 1)
        self.assertEqual(sources[0]["source_type"], "other")
        self.assertEqual(sources[0]["independence_group"], "unassessed")
        self.assertIn("Full retrieved text", sources[0]["content"])
        self.assertIn("published_at", sources[0])
        request = mocked.call_args.args[0]
        self.assertEqual(json.loads(request.data)["api_key"], "test-key")

    def test_excerpt_is_marked_as_incomplete(self):
        provider = TavilySearchProvider(api_key="test-key")
        with patch("production_orchestrator.research_sources.tavily.urlopen", return_value=FakeResponse({
            "results": [{"url": "https://example.com", "title": "Example", "content": "snippet"}]
        })):
            source = provider.search("query")[0]
        self.assertTrue(any("Only a search-result excerpt" in item for item in source["limitations"]))

    def test_http_error_is_sanitized(self):
        provider = TavilySearchProvider(api_key="test-key")
        error = HTTPError("https://api.tavily.com", 429, "limited", {}, io.BytesIO(b"secret"))
        with patch("production_orchestrator.research_sources.tavily.urlopen", side_effect=error):
            with self.assertRaisesRegex(AgentRuntimeError, "HTTP 429"):
                provider.search("query")

    def test_rejects_invalid_result_url(self):
        provider = TavilySearchProvider(api_key="test-key")
        with patch("production_orchestrator.research_sources.tavily.urlopen", return_value=FakeResponse({
            "results": [{"url": "javascript:alert(1)", "title": "bad", "content": "bad"}]
        })):
            self.assertEqual(provider.search("query"), [])


if __name__ == "__main__":
    unittest.main()
