"""Universal story evidence research for KICKTALE v10.2.0.

Search-result snippets are discovery leads only. A source is counted only after
its publisher page is fetched and readable article text is extracted.
"""
import ipaddress
import json
import os
import re
import socket
from datetime import datetime
from urllib.parse import quote, urljoin, urlparse
from urllib.request import Request, urlopen
from urllib.error import HTTPError

import feedparser
import requests
from bs4 import BeautifulSoup
from groq import RateLimitError




def _gemini_grounded_sources(candidate):
    """Ask Gemini to discover real web sources using Google Search grounding.

    Only URLs returned in Google's grounding metadata are accepted. URLs merely
    written in model prose are deliberately ignored.
    """
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
    if not api_key:
        return [], {
            "provider": "Gemini Google Search",
            "status": "not_configured",
            "model": model,
            "sources_returned": 0,
            "detail": "GEMINI_API_KEY is not configured.",
        }

    topic = _clean(candidate.get("topic") or candidate.get("trend_keyword"))
    headline = _clean(candidate.get("suggested_title"))
    summary = _clean(candidate.get("story_summary") or candidate.get("summary"))
    claims = candidate.get("supported_claims") or candidate.get("claims_to_verify") or []
    prompt = f"""
Research this exact KICKTALE story using Google Search.

Story topic: {topic}
Proposed headline: {headline}
Story summary: {summary}
Claims to investigate: {json.dumps(claims[:6], ensure_ascii=False)}

Find up to 8 useful original web pages about this exact event. Prioritize:
1. Original scientific papers, archaeological reports, museum or university pages.
2. Government, space-agency, research-institution or official project announcements.
3. Reputable independent news publishers reporting the same event.

Return the source title, publisher and exact article URL for each source, plus
which specific story details it may support. Do not invent URLs, article titles,
quotes, dates or facts. Do not treat search snippets as verified evidence.
If you cannot find reliable sources for this exact event, say so clearly.
"""

    endpoint = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{quote(model, safe='')}:generateContent"
    )
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "tools": [{"google_search": {}}],
        "generationConfig": {"maxOutputTokens": 1800},
    }
    request = Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        },
        method="POST",
    )

    try:
        with urlopen(request, timeout=45) as response:
            raw = response.read().decode("utf-8", errors="replace")
            data = json.loads(raw) if raw else {}
    except HTTPError as error:
        try:
            body = json.loads(error.read().decode("utf-8", errors="replace"))
            detail = body.get("error", {}).get("message") or str(error)
        except Exception:
            detail = str(error)
        return [], {
            "provider": "Gemini Google Search",
            "status": "request_failed",
            "model": model,
            "http_status": error.code,
            "sources_returned": 0,
            "detail": _clean(detail)[:400],
        }
    except Exception as error:
        return [], {
            "provider": "Gemini Google Search",
            "status": "request_failed",
            "model": model,
            "error_type": type(error).__name__,
            "sources_returned": 0,
            "detail": _clean(str(error))[:300],
        }

    response_candidates = data.get("candidates") or []
    first = response_candidates[0] if response_candidates else {}
    grounding = first.get("groundingMetadata") or first.get("grounding_metadata") or {}
    chunks = grounding.get("groundingChunks") or grounding.get("grounding_chunks") or []
    sources = []
    seen_urls = set()
    for chunk in chunks:
        if not isinstance(chunk, dict):
            continue
        web = chunk.get("web") or {}
        url = str(web.get("uri") or web.get("url") or "").strip()
        title = _clean(web.get("title") or "")
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            continue
        if url in seen_urls:
            continue
        seen_urls.add(url)
        domain = (parsed.hostname or "").lower().removeprefix("www.")
        sources.append({
            "title": title or domain,
            "url": url,
            "direct_url": url,
            "publisher": domain,
            "source": domain,
            "domain": domain,
            "source_domain": domain,
            "url_resolution_status": "already_direct",
            "source_origin": "gemini_google_search",
        })
        if len(sources) >= 8:
            break

    queries = grounding.get("webSearchQueries") or grounding.get("web_search_queries") or []
    status = "sources_found" if sources else "no_grounded_sources"
    return sources, {
        "provider": "Gemini Google Search",
        "status": status,
        "model": model,
        "sources_returned": len(sources),
        "search_queries": [_clean(query) for query in queries[:8]],
        "detail": (
            "URLs were taken from Google's grounding metadata, not copied from ungrounded model text."
            if sources else
            "Gemini returned no Google Search grounding source URLs. Check model support, API access and grounding quota."
        ),
    }


USER_AGENT = "Mozilla/5.0 (compatible; KICKTALEStoryResearch/10.2)"
MAX_REDIRECTS = 5
PAGE_TIMEOUT = 5
MAX_SEARCH_CANDIDATES = 8
MAX_EVIDENCE_SOURCES = 4
MAX_PAGE_TEXT = 5000

GENERIC_TOPIC_WORDS = {
    "the", "and", "for", "with", "from", "about", "after", "before", "new",
    "story", "report", "news", "discovery", "reveals", "found", "finds",
    "study", "research", "scientist", "scientists", "history", "historical",
    "mystery", "mysterious", "haunted", "ghost", "jail", "prison", "tour",
    "tours", "animal", "animals", "wildlife", "species", "planet", "space",
    "ancient", "roman", "egyptian", "survived", "survival", "unusual",
}


def _clean(value):
    value = re.sub(r"<[^>]+>", " ", str(value or ""))
    return re.sub(r"\s+", " ", value).strip()


def _domain(url):
    return (urlparse(url).hostname or "").lower().removeprefix("www.")


def _is_public_host(host):
    if not host or host.lower() == "localhost":
        return False
    try:
        return ipaddress.ip_address(host).is_global
    except ValueError:
        pass
    try:
        addresses = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
        return bool(addresses) and all(
            ipaddress.ip_address(item[4][0]).is_global for item in addresses
        )
    except (OSError, ValueError):
        return False


def _safe_fetch_detailed(url):
    """Fetch a public publisher page and return a precise, safe failure reason."""
    current = url
    for redirect_number in range(MAX_REDIRECTS + 1):
        parsed = urlparse(current)
        if parsed.scheme not in {"http", "https"}:
            return None, "unsupported_url_scheme"
        if not _is_public_host(parsed.hostname):
            return None, "host_dns_or_public_ip_check_failed"
        try:
            response = requests.get(
                current,
                headers={
                    "User-Agent": (
                        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) "
                        "Chrome/131.0.0.0 Safari/537.36"
                    ),
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                    "Accept-Language": "en-US,en;q=0.9",
                    "Cache-Control": "no-cache",
                },
                timeout=(5, 12),
                allow_redirects=False,
            )
        except requests.Timeout:
            return None, "request_timeout"
        except requests.SSLError:
            return None, "tls_error"
        except requests.ConnectionError:
            return None, "connection_error"
        except requests.RequestException:
            return None, "request_error"

        if response.status_code in {301, 302, 303, 307, 308}:
            location = response.headers.get("Location")
            if not location:
                return None, "redirect_missing_location"
            if redirect_number >= MAX_REDIRECTS:
                return None, "too_many_redirects"
            current = urljoin(current, location)
            continue
        if response.status_code in {401, 403, 407, 429}:
            return None, f"publisher_blocked_http_{response.status_code}"
        if response.status_code != 200:
            return None, f"http_{response.status_code}"

        content_type = response.headers.get("Content-Type", "").lower()
        sample = response.text[:500].lower()
        looks_html = "<html" in sample or "<!doctype html" in sample
        if "html" not in content_type and not looks_html:
            return None, "not_html_content"

        soup = BeautifulSoup(response.text, "html.parser")
        for node in soup(["script", "style", "nav", "footer", "header", "aside", "form", "noscript"]):
            node.decompose()

        title = _clean(soup.title.get_text(" ", strip=True)) if soup.title else ""
        article = soup.find("article") or soup.find("main")
        roots = [article] if article else []
        roots.extend(soup.find_all("p"))
        paragraphs = []
        seen = set()
        for root in roots:
            if root is None:
                continue
            for paragraph in ([root] if root.name == "p" else root.find_all("p")):
                text = _clean(paragraph.get_text(" ", strip=True))
                if len(text) >= 35 and text not in seen:
                    seen.add(text)
                    paragraphs.append(text)
        body = " ".join(paragraphs)
        if len(body) < 120:
            body = _clean(soup.get_text(" ", strip=True))
        if len(body) < 120:
            return None, "html_page_has_insufficient_readable_text"
        return {
            "url": current,
            "domain": _domain(current),
            "title": title,
            "text": body[:MAX_PAGE_TEXT],
        }, "inspected"
    return None, "too_many_redirects"


def _safe_fetch(url):
    """Backward-compatible page-only wrapper used by existing callers and tests."""
    page, _ = _safe_fetch_detailed(url)
    return page

def _search_news(query, days_back=90):
    url = (
        "https://news.google.com/rss/search?q="
        + quote(query + f" when:{days_back}d")
        + "&hl=en-US&gl=US&ceid=US:en"
    )
    try:
        feed = feedparser.parse(url)
    except Exception:
        return []
    results = []
    for entry in getattr(feed, "entries", [])[:12]:
        title = _clean(entry.get("title"))
        link = _clean(entry.get("link"))
        source = entry.get("source", {})
        publisher = _clean(source.get("title", "")) if hasattr(source, "get") else ""
        if title and link:
            results.append({"title": title, "url": link, "publisher": publisher})
    return results


def _primary_source(domain):
    # This is a source-type hint, not proof that a claim is true.
    return (
        domain.endswith(".gov") or domain.endswith(".edu")
        or domain.endswith(".gov.uk") or domain.endswith(".gov.au")
        or domain.endswith(".gov.in") or domain.endswith(".int")
        or domain in {"nasa.gov", "esa.int", "noaa.gov", "who.int", "un.org"}
    )


def _candidate_topic_words(candidate):
    """Collect distinctive story identifiers from the full research candidate."""
    values = []
    for field in (
        "topic", "trend_keyword", "suggested_title", "headline",
        "story_summary", "summary", "supported_claims", "claims_to_verify",
    ):
        value = candidate.get(field)
        if isinstance(value, list):
            values.extend(_clean(item) for item in value)
        elif value:
            values.append(_clean(value))
    words = set(re.findall(r"[a-z0-9]{3,}", " ".join(values).lower()))
    return words - GENERIC_TOPIC_WORDS


def _topic_match(candidate, title):
    # Candidate topics are sometimes editorial headlines while publisher
    # headlines use a different wording. Match against all researched story
    # identifiers and the readable article body, not only candidate["topic"].
    words = _candidate_topic_words(candidate)
    title_words = set(re.findall(r"[a-z0-9]{3,}", _clean(title).lower()))
    shared = words.intersection(title_words)
    return bool(shared)


def _build_prompt(candidate, sources):
    claims = (candidate.get("supported_claims") or [])[:3]
    if not claims:
        claims = [_clean(candidate.get("story_summary") or candidate.get("topic"))]
    material = [{
        "publisher": s["domain"],
        "title": s["title"],
        "url": s["url"],
        "primary_source": s["primary_source"],
        "article_text": s["text"][:2400],
    } for s in sources]
    return f"""
You are KICKTALE's universal story evidence analyst.
Topic: {candidate.get("topic", "")}
Claims: {json.dumps(claims, ensure_ascii=False)}
Inspected publisher articles: {json.dumps(material, ensure_ascii=False)}

Use ONLY the supplied article text. Search-result snippets are not evidence.
Classify each claim as:
- CORROBORATED only when at least two distinct publisher domains support it,
  including at least one primary/institutional source.
- REPORTED when accessible secondary reporting supports it but the above test fails.
- UNVERIFIED when the supplied text does not adequately support it.
A .gov/.edu/.int domain is a source-type hint, not proof by itself.
Also extract 5–10 useful concrete evidence_facts from the inspected articles when
available. Prioritize exact numbers, quantities, names, methods, technical steps,
findings, comparisons, outcomes and limitations that make the story understandable.
For every evidence_fact, provide:
- a concise factual statement,
- verbatim_quote copied exactly from one supplied article's article_text,
- supporting_urls containing only the exact supplied URL(s) where the fact is stated,
- classification: CORROBORATED only when at least two distinct publisher domains
  support the fact and at least one is a primary/institutional source; otherwise REPORTED.
Do not create a fact if no exact supporting quote exists. Do not infer or combine
details that the article text does not state. Keep quotes short and exact.
Event date is not article publication date. Return a date only if the exact date
of the underlying event/discovery is explicitly stated in supplied article text.
Include a verbatim quote containing that date and the exact source URL.
Never infer a date from relative wording or publication timestamps.
Supporting URLs must exactly match supplied URLs.
Return JSON only:
{{
 "claim_results":[{{"claim":"...","classification":"CORROBORATED|REPORTED|UNVERIFIED",
 "supporting_urls":["..."],"explanation":"..."}}],
 "evidence_facts":[{{"fact":"specific factual detail","verbatim_quote":"exact quote copied from one article",
 "supporting_urls":["exact supplied URL"],"classification":"CORROBORATED|REPORTED"}}],
 "original_event_date":"YYYY-MM-DD or null",
 "event_date_quote":"verbatim quote or empty",
 "event_date_source_url":"exact URL or empty",
 "overall_notes":"..."
}}
"""


def verify_story_candidate(candidate, groq_client, resolver, ai_requester=None, rate_limit_exception_types=()):
    """Gather source-grounded evidence and explain every source collection outcome."""
    topic = _clean(candidate.get("topic") or candidate.get("trend_keyword"))
    claims = (candidate.get("supported_claims") or [])[:1]
    queries = [topic] + [_clean(claim) for claim in claims if _clean(claim)]
    inspected = []
    original_candidate_sources = candidate.get("_related_articles", []) or []
    gemini_sources, gemini_diagnostics = _gemini_grounded_sources(candidate)
    candidate_sources = gemini_sources + original_candidate_sources
    candidate["_related_articles"] = candidate_sources
    attempts = 0
    source_attempts = []
    search_diagnostics = [{
        "provider": "Gemini Google Search",
        "query": topic,
        "lookback_days": None,
        "results_found": len(gemini_sources),
        "status": gemini_diagnostics.get("status"),
        "detail": gemini_diagnostics.get("detail"),
    }]
    rejection_counts = {}

    def record(status, url="", publisher="", title="", domain="", stage="candidate_source", detail="", source_origin="research_feed"):
        if status not in {"inspected"}:
            rejection_counts[status] = rejection_counts.get(status, 0) + 1
        source_attempts.append({
            "stage": stage,
            "status": status,
            "publisher": _clean(publisher),
            "title": _clean(title),
            "url": url,
            "domain": domain,
            "detail": detail,
            "source_origin": source_origin,
        })

    def diagnostics():
        return {
            "candidate_source_count": len(candidate_sources),
            "candidate_sources_attempted": sum(1 for item in source_attempts if item["stage"] == "candidate_source"),
            "search_queries": search_diagnostics,
            "gemini_source_discovery": gemini_diagnostics,
            "search_results_found": sum(item["results_found"] for item in search_diagnostics),
            "supplemental_sources_attempted": sum(1 for item in source_attempts if item["stage"] == "supplemental_search"),
            "sources_inspected": len(inspected),
            "rejection_counts": rejection_counts,
            "source_attempts": source_attempts[:30],
            "diagnostic_note": (
                "Search results are discovery leads only. A source is inspected only after its publisher page "
                "is fetched, readable, relevant to the candidate, and not a duplicate publisher domain."
            ),
        }

    # Inspect the original articles attached to the selected research candidate first.
    for item in candidate_sources:
        if len(inspected) >= MAX_EVIDENCE_SOURCES or attempts >= MAX_EVIDENCE_SOURCES:
            break
        if not isinstance(item, dict):
            record("invalid_candidate_source")
            continue
        original_url = _clean(item.get("direct_url") or item.get("url"))
        publisher = item.get("source") or item.get("publisher") or ""
        source_origin = item.get("source_origin", "research_feed")
        if not original_url:
            record("missing_url", publisher=publisher, source_origin=source_origin)
            continue
        attempts += 1
        direct_url = original_url
        original_host = (urlparse(original_url).hostname or "").lower()
        if original_host == "news.google.com" or original_host.endswith(".news.google.com"):
            resolved_url, _, resolved = resolver(original_url)
            if not resolved or not resolved_url or "news.google.com" in resolved_url:
                record("redirect_unresolved", url=original_url, publisher=publisher, source_origin=source_origin)
                continue
            direct_url = resolved_url
        page, fetch_status = _safe_fetch_detailed(direct_url)
        if not page:
            record("fetch_failed_or_unreadable", url=direct_url, publisher=publisher, detail=fetch_status, source_origin=source_origin)
            continue
        if not _topic_match(candidate, page["title"] + " " + page["text"][:1800]):
            record("topic_mismatch", url=page["url"], publisher=publisher, title=page["title"], domain=page["domain"], source_origin=source_origin)
            continue
        if page["domain"] in {source["domain"] for source in inspected}:
            record("duplicate_publisher_domain", url=page["url"], publisher=publisher, title=page["title"], domain=page["domain"], source_origin=source_origin)
            continue
        inspected.append({
            **page,
            "publisher": _clean(publisher or page["domain"]),
            "primary_source": _primary_source(page["domain"]),
        })
        record("inspected", url=page["url"], publisher=publisher or page["domain"], title=page["title"], domain=page["domain"], source_origin=source_origin)

    # Search a one-year window for additional reporting, including older discoveries.
    found = {}
    for query in queries[:2]:
        results = _search_news(query, days_back=365)
        search_diagnostics.append({"query": query, "lookback_days": 365, "results_found": len(results)})
        for item in results:
            found.setdefault(item["url"], item)

    for item in found.values():
        if attempts >= MAX_SEARCH_CANDIDATES + MAX_EVIDENCE_SOURCES or len(inspected) >= MAX_EVIDENCE_SOURCES:
            break
        if not _topic_match(candidate, item["title"]):
            record("search_title_topic_mismatch", url=item["url"], publisher=item.get("publisher"), title=item["title"], stage="supplemental_search")
            continue
        attempts += 1
        direct_url, _, resolved = resolver(item["url"])
        if not resolved or not direct_url or "news.google.com" in direct_url:
            record("redirect_unresolved", url=item["url"], publisher=item.get("publisher"), title=item["title"], stage="supplemental_search")
            continue
        page, fetch_status = _safe_fetch_detailed(direct_url)
        if not page:
            record("fetch_failed_or_unreadable", url=direct_url, publisher=item.get("publisher"), title=item["title"], stage="supplemental_search", detail=fetch_status)
            continue
        if not _topic_match(candidate, page["title"] + " " + page["text"][:1800]):
            record("article_topic_mismatch", url=page["url"], publisher=item.get("publisher"), title=page["title"], domain=page["domain"], stage="supplemental_search")
            continue
        if page["domain"] in {source["domain"] for source in inspected}:
            record("duplicate_publisher_domain", url=page["url"], publisher=item.get("publisher"), title=page["title"], domain=page["domain"], stage="supplemental_search")
            continue
        inspected.append({
            **page,
            "publisher": item["publisher"],
            "primary_source": _primary_source(page["domain"]),
        })
        record("inspected", url=page["url"], publisher=item.get("publisher"), title=page["title"], domain=page["domain"], stage="supplemental_search")

    source_diagnostics = diagnostics()
    if not inspected:
        return {
            "status": "insufficient_evidence",
            "evidence_quality": "weak",
            "evidence_facts_count": 0,
            "corroborated_evidence_facts_count": 0,
            "script_ready": False,
            "sources_inspected": 0,
            "distinct_publishers": 0,
            "primary_sources": [],
            "sources": [],
            "claim_results": [],
            "evidence_facts": [],
            "original_event_date": None,
            "event_date_quote": "",
            "event_date_source_url": "",
            "event_date_status": "not_established",
            "source_collection_diagnostics": source_diagnostics,
            "note": "No publisher article passed collection checks. Review source_collection_diagnostics to see whether links were missing, redirects failed, pages were unreadable, or relevance matching rejected them.",
        }

    try:
        system_prompt = "You are a cautious source-grounded fact checker. Return JSON only."
        user_prompt = _build_prompt(candidate, inspected)
        if ai_requester is not None:
            report = ai_requester(groq_client, system_prompt, user_prompt)
        else:
            completion = groq_client.chat.completions.create(
                model=os.getenv("GROQ_MODEL", "openai/gpt-oss-120b"),
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.1,
                max_tokens=1800,
                response_format={"type": "json_object"},
            )
            report = json.loads(completion.choices[0].message.content or "{}")
    except (RateLimitError,) + tuple(rate_limit_exception_types):
        raise
    except Exception as error:
        return {
            "status": "verification_unavailable",
            "evidence_quality": "weak",
            "evidence_facts_count": 0,
            "corroborated_evidence_facts_count": 0,
            "script_ready": False,
            "sources_inspected": len(inspected),
            "distinct_publishers": len({s["domain"] for s in inspected}),
            "primary_sources": [s["domain"] for s in inspected if s["primary_source"]],
            "sources": [{k: s[k] for k in ("title", "url", "domain", "primary_source")} for s in inspected],
            "claim_results": [],
            "evidence_facts": [],
            "original_event_date": None,
            "event_date_quote": "",
            "event_date_source_url": "",
            "event_date_status": "not_established",
            "source_collection_diagnostics": source_diagnostics,
            "note": f"Article text was inspected, but claim analysis failed ({type(error).__name__}).",
        }

    allowed_urls = {source["url"] for source in inspected}
    primary_domains = {source["domain"] for source in inspected if source["primary_source"]}
    verified_claims = []
    for result in report.get("claim_results", []):
        urls = [url for url in result.get("supporting_urls", []) if url in allowed_urls]
        domains = {_domain(url) for url in urls}
        classification = str(result.get("classification", "UNVERIFIED")).upper()
        if classification == "CORROBORATED" and not (len(domains) >= 2 and domains.intersection(primary_domains)):
            classification = "REPORTED" if domains else "UNVERIFIED"
        if classification == "REPORTED" and not domains:
            classification = "UNVERIFIED"
        if classification not in {"CORROBORATED", "REPORTED", "UNVERIFIED"}:
            classification = "UNVERIFIED"
        verified_claims.append({
            "claim": _clean(result.get("claim")),
            "classification": classification,
            "supporting_urls": urls,
            "explanation": _clean(result.get("explanation")),
        })

    evidence_facts = []
    for item in report.get("evidence_facts", []):
        if not isinstance(item, dict):
            continue
        quote = _clean(item.get("verbatim_quote"))
        urls = [url for url in item.get("supporting_urls", []) if url in allowed_urls]
        matching_sources = [
            source for source in inspected
            if source["url"] in urls and quote and quote in source["text"]
        ]
        if not quote or len(quote.split()) < 4 or not matching_sources:
            continue
        domains = {source["domain"] for source in matching_sources}
        has_primary = any(source["primary_source"] for source in matching_sources)
        classification = str(item.get("classification", "REPORTED")).upper()
        if classification == "CORROBORATED" and not (len(domains) >= 2 and has_primary):
            classification = "REPORTED"
        if classification not in {"CORROBORATED", "REPORTED"}:
            classification = "REPORTED"
        evidence_facts.append({
            "fact": _clean(item.get("fact")),
            "verbatim_quote": quote,
            "supporting_urls": [source["url"] for source in matching_sources],
            "classification": classification,
        })

    event_date = report.get("original_event_date")
    quote = _clean(report.get("event_date_quote"))
    date_url = report.get("event_date_source_url")
    valid_date = False
    if isinstance(event_date, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", event_date) and date_url in allowed_urls and quote:
        source = next((s for s in inspected if s["url"] == date_url), None)
        if source and quote in source["text"] and event_date in quote:
            try:
                datetime.strptime(event_date, "%Y-%m-%d")
                valid_date = True
            except ValueError:
                pass
    if not valid_date:
        event_date = None

    classifications = [item["classification"] for item in verified_claims]
    corroborated_facts = [item for item in evidence_facts if item["classification"] == "CORROBORATED"]
    if len(evidence_facts) >= 3 and classifications and all(x == "CORROBORATED" for x in classifications):
        status = "corroborated"
    elif len(evidence_facts) >= 3:
        status = "reported"
    else:
        status = "insufficient_evidence"
    evidence_quality = (
        "strong" if len(evidence_facts) >= 3 and corroborated_facts
        else "partial" if evidence_facts
        else "weak"
    )
    return {
        "status": status,
        "evidence_quality": evidence_quality,
        "evidence_facts_count": len(evidence_facts),
        "corroborated_evidence_facts_count": len(corroborated_facts),
        "script_ready": len(evidence_facts) >= 3,
        "sources_inspected": len(inspected),
        "distinct_publishers": len({s["domain"] for s in inspected}),
        "primary_sources": sorted(primary_domains),
        "sources": [{k: s[k] for k in ("title", "url", "domain", "primary_source")} for s in inspected],
        "claim_results": verified_claims,
        "evidence_facts": evidence_facts[:10],
        "original_event_date": event_date,
        "event_date_quote": quote if valid_date else "",
        "event_date_source_url": date_url if valid_date else "",
        "event_date_status": "explicitly_supported" if valid_date else "not_established",
        "source_collection_diagnostics": source_diagnostics,
        "note": _clean(report.get("overall_notes")),
    }

