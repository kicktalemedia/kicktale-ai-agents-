"""Optional Tavily search adapter for collecting research source leads.

No network request occurs on import or construction. A request is made only
when search() is explicitly called and TAVILY_API_KEY is configured.
"""
from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from urllib.parse import urlsplit

from production_orchestrator.agent_runtime import AgentRuntimeError


class TavilySearchProvider:
    """Search the web and return source records for downstream human/AI review."""

    name = "tavily"
    endpoint = "https://api.tavily.com/search"

    def __init__(self, *, api_key: str | None = None, timeout_seconds: float = 30, max_content_chars: int = 12000):
        self.api_key = api_key or os.getenv("TAVILY_API_KEY")
        self.timeout_seconds = timeout_seconds
        self.max_content_chars = max_content_chars
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive.")
        if type(max_content_chars) is not int or not 500 <= max_content_chars <= 50000:
            raise ValueError("max_content_chars must be between 500 and 50000.")

    def search(self, query: str, *, max_results: int = 5) -> list[dict]:
        if not self.api_key:
            raise AgentRuntimeError("Tavily API key is not configured. Set TAVILY_API_KEY to enable web research.")
        if not isinstance(query, str) or not query.strip() or len(query) > 1000:
            raise AgentRuntimeError("Search query must be a non-empty string of at most 1000 characters.")
        if type(max_results) is not int or not 1 <= max_results <= 10:
            raise AgentRuntimeError("max_results must be an integer from 1 to 10.")
        payload = {
            "api_key": self.api_key,
            "query": query.strip(),
            "topic": "general",
            "search_depth": "basic",
            "max_results": max_results,
            "include_raw_content": True,
            "include_answer": False,
        }
        request = Request(
            self.endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={"content-type": "application/json", "accept": "application/json"},
            method="POST",
        )
        try:
            with urlopen(request, timeout=self.timeout_seconds) as response:
                body = response.read(2_000_001)
        except HTTPError as exc:
            raise AgentRuntimeError(f"Tavily search returned HTTP {exc.code}.") from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise AgentRuntimeError(f"Tavily search request failed: {type(exc).__name__}.") from exc
        if len(body) > 2_000_000:
            raise AgentRuntimeError("Tavily response exceeded the 2 MB safety limit.")
        try:
            data = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise AgentRuntimeError("Tavily returned invalid JSON.") from exc
        results = data.get("results") if isinstance(data, dict) else None
        if not isinstance(results, list):
            raise AgentRuntimeError("Tavily response did not contain a results array.")

        accessed_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        sources: list[dict] = []
        for item in results[:max_results]:
            if not isinstance(item, dict):
                continue
            url = item.get("url")
            title = item.get("title")
            if not isinstance(url, str) or urlsplit(url).scheme not in {"http", "https"} or not urlsplit(url).netloc:
                continue
            if not isinstance(title, str) or not title.strip():
                title = url
            raw_content = item.get("raw_content")
            excerpt = item.get("content")
            content = raw_content if isinstance(raw_content, str) and raw_content.strip() else excerpt
            if not isinstance(content, str):
                content = ""
            has_full_text = content is raw_content and bool(content.strip())
            content = content[: self.max_content_chars]
            source_id = "web-" + hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]
            limitations = [
                "Retrieved by web search; search ranking is not a credibility or truth score.",
                "Publisher ownership and source independence have not been independently assessed; do not count this as independent corroboration yet.",
            ]
            if not has_full_text:
                limitations.append("Only a search-result excerpt was returned; obtain and review the original page before relying on detailed claims.")
            else:
                limitations.append("Provider-returned page text may be incomplete; verify important quotations and claims against the original page.")
            source = {
                "source_id": source_id,
                "title": title.strip()[:500],
                "url": url,
                "source_type": "other",
                "accessed_at": accessed_at,
                "independence_group": "unassessed",
                "limitations": limitations,
                "content": content,
                "retrieval_provider": self.name,
                "search_query": query.strip(),
            }
            published = item.get("published_date")
            if isinstance(published, str):
                try:
                    parsed = datetime.fromisoformat(published.replace("Z", "+00:00"))
                    source["published_at"] = parsed.isoformat().replace("+00:00", "Z")
                except ValueError:
                    pass
            score = item.get("score")
            if isinstance(score, (int, float)) and not isinstance(score, bool):
                source["retrieval_relevance_score"] = score
            sources.append(source)
        return sources
