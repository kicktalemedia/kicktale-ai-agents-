import json

from agents import story_verification


class FakeResponse:
    def __init__(self, payload):
        self.payload = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def read(self):
        return self.payload


def test_gemini_source_discovery_uses_grounding_metadata(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-test-model")
    payload = {
        "candidates": [{
            "content": {"parts": [{"text": "I found two relevant sources."}]},
            "groundingMetadata": {
                "webSearchQueries": ["ancient burial discovery Egypt"],
                "groundingChunks": [
                    {"web": {
                        "uri": "https://museum.example.org/research/burial",
                        "title": "Museum excavation report"
                    }},
                    {"web": {
                        "uri": "https://news.example.com/egypt-discovery",
                        "title": "Independent news report"
                    }},
                ],
            },
        }]
    }
    captured = {}

    def fake_urlopen(request, timeout):
        captured["request"] = request
        captured["timeout"] = timeout
        return FakeResponse(payload)

    monkeypatch.setattr(story_verification, "urlopen", fake_urlopen)

    sources, diagnostics = story_verification._gemini_grounded_sources({
        "topic": "Ancient royal burial discovery in Egypt",
        "suggested_title": "The Lost Royal Burial",
        "story_summary": "Archaeologists uncover an ancient burial site.",
        "supported_claims": ["An archaeological discovery was announced."],
    })

    request_payload = json.loads(captured["request"].data.decode("utf-8"))
    assert request_payload["tools"] == [{"google_search": {}}]
    assert captured["timeout"] == 45
    assert len(sources) == 2
    assert sources[0]["url"] == "https://museum.example.org/research/burial"
    assert sources[0]["source_origin"] == "gemini_google_search"
    assert diagnostics["provider"] == "Gemini Google Search"
    assert diagnostics["status"] == "sources_found"
    assert diagnostics["search_queries"] == ["ancient burial discovery Egypt"]


def test_gemini_source_discovery_does_not_trust_un_grounded_model_urls(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    payload = {
        "candidates": [{
            "content": {
                "parts": [{
                    "text": "Read https://invented.example.com/article for details."
                }]
            }
        }]
    }
    monkeypatch.setattr(
        story_verification,
        "urlopen",
        lambda request, timeout: FakeResponse(payload),
    )

    sources, diagnostics = story_verification._gemini_grounded_sources({
        "topic": "A specific historical discovery"
    })

    assert sources == []
    assert diagnostics["status"] == "no_grounded_sources"
    assert diagnostics["sources_returned"] == 0


def test_gemini_source_discovery_reports_missing_key(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    sources, diagnostics = story_verification._gemini_grounded_sources({
        "topic": "A specific historical discovery"
    })

    assert sources == []
    assert diagnostics["status"] == "not_configured"
