import json
from unittest.mock import patch

from agents import story_verification


class FakeTavilyResponse:
    def __init__(self, payload, status_code=200):
        self.payload = payload
        self.status_code = status_code
        self.text = json.dumps(payload)

    def json(self):
        return self.payload


def test_gemini_query_planner_uses_candidate_fallback_without_key(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    queries, diagnostics = story_verification._gemini_research_queries({
        "suggested_title": "Ancient moon god stele found in burial",
        "topic": "Mesopotamian moon god stele",
    })
    assert queries == [
        "Ancient moon god stele found in burial",
        "Mesopotamian moon god stele",
    ]
    assert diagnostics["status"] == "not_configured"


def test_tavily_search_returns_original_urls_and_parsed_content(monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "test-tavily-key")
    captured = {}
    payload = {
        "results": [{
            "title": "University excavation report",
            "url": "https://university.example.edu/report",
            "content": "Short result snippet.",
            "raw_content": "A" * 400,
            "score": 0.91,
            "published_date": "2026-12-20",
        }],
        "usage": {"credits": 1},
    }

    def fake_post(url, headers, json, timeout):
        captured.update({"url": url, "headers": headers, "json": json, "timeout": timeout})
        return FakeTavilyResponse(payload)

    monkeypatch.setattr(story_verification.requests, "post", fake_post)
    results, diagnostics = story_verification._search_tavily("ancient moon god stele", 8)

    assert captured["url"] == "https://api.tavily.com/search"
    assert captured["headers"]["Authorization"] == "Bearer test-tavily-key"
    assert captured["json"]["include_raw_content"] == "markdown"
    assert captured["json"]["search_depth"] == "basic"
    assert results[0]["url"] == "https://university.example.edu/report"
    assert len(results[0]["tavily_content"]) == 400
    assert results[0]["source_origin"] == "tavily_search"
    assert diagnostics["credits_used"] == 1


def test_tavily_extracted_article_content_is_used_when_publisher_blocks_fetch(monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "test-tavily-key")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    url = "https://university.example.edu/moon-stele"
    article_text = (
        "Researchers identified the object as a votive stele dedicated to the "
        "Mesopotamian moon god. The limestone monument was found inside an "
        "ancient burial context. The research team documented its carved "
        "inscription and compared the iconography with other regional finds. "
        "The discovery provides evidence about religious practices in the "
        "ancient settlement and the use of votive monuments."
    )
    tavily_result = {
        "title": "Mesopotamian moon god stele found in ancient burial",
        "url": url,
        "publisher": "university.example.edu",
        "source": "university.example.edu",
        "tavily_content": article_text,
        "source_origin": "tavily_search",
    }
    report = {
        "claim_results": [{
            "claim": "A votive stele was found in an ancient burial.",
            "classification": "REPORTED",
            "supporting_urls": [url],
            "explanation": "The collected article text supports the claim.",
        }],
        "evidence_facts": [
            {
                "fact": "The object was a votive stele dedicated to the Mesopotamian moon god.",
                "verbatim_quote": "Researchers identified the object as a votive stele dedicated to the Mesopotamian moon god.",
                "supporting_urls": [url],
                "classification": "REPORTED",
            },
            {
                "fact": "The monument was found inside an ancient burial context.",
                "verbatim_quote": "The limestone monument was found inside an ancient burial context.",
                "supporting_urls": [url],
                "classification": "REPORTED",
            },
            {
                "fact": "Researchers documented the carved inscription.",
                "verbatim_quote": "The research team documented its carved inscription and compared the iconography with other regional finds.",
                "supporting_urls": [url],
                "classification": "REPORTED",
            },
        ],
        "overall_notes": "Three exact quotations were found in Tavily-extracted source content.",
    }

    monkeypatch.setattr(story_verification, "_search_tavily", lambda query, max_results=8: ([tavily_result], {
        "provider": "Tavily", "status": "results_found", "results_found": 1, "credits_used": 1,
    }))
    monkeypatch.setattr(story_verification, "_safe_fetch_detailed", lambda url: (None, "publisher_blocked_http_403"))
    monkeypatch.setattr(story_verification, "_is_public_host", lambda host: True)

    result = story_verification.verify_story_candidate(
        {
            "topic": "Mesopotamian moon god stele",
            "suggested_title": "Ancient moon god stele found in burial",
            "supported_claims": ["A votive stele was found in an ancient burial."],
        },
        object(),
        lambda value: (value, "unknown", False),
        ai_requester=lambda client, system, prompt: report,
    )

    assert result["script_ready"] is True
    assert result["evidence_facts_count"] == 3
    assert result["sources"][0]["content_origin"] == "tavily_extracted_content"
    attempts = result["source_collection_diagnostics"]["source_attempts"]
    assert attempts[0]["status"] == "inspected_tavily_content"
    assert attempts[0]["source_origin"] == "tavily_search"


def test_gemini_query_planner_calls_native_api_without_nameerror(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    captured = {}

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return json.dumps({
                "candidates": [{
                    "content": {"parts": [{
                        "text": '{"queries":["NASA citizen science Matteo Paz discovery","Matteo Paz NASA award official"]}'
                    }]}
                }]
            }).encode("utf-8")

    def fake_urlopen(request, timeout):
        captured["request"] = request
        captured["timeout"] = timeout
        return FakeResponse()

    monkeypatch.setattr(story_verification, "urlopen", fake_urlopen)
    queries, diagnostics = story_verification._gemini_research_queries({
        "suggested_title": "Teen wins award using AI to find space discoveries",
        "topic": "NASA space discoveries",
        "story_summary": "A teenager used AI to identify potential discoveries in NASA data.",
    })

    assert len(queries) == 2
    assert diagnostics["status"] == "ok"
    assert captured["timeout"] == 25
    assert captured["request"].full_url.endswith(":generateContent")

