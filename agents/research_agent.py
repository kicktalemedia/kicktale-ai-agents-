from pathlib import Path

code = r'''import os
import re
import html
import json
import calendar
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from urllib.parse import quote, urlparse

import feedparser
from dotenv import load_dotenv
from groq import Groq, RateLimitError
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

load_dotenv()
router = APIRouter()

APP_VERSION = "9.5.0"
BRAND = "KICKTALE"
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")

# Keep the AI request small. RSS still researches all seven categories.
AI_ARTICLES_PER_CATEGORY = 2
MAX_SUMMARY_LENGTH = 160
AI_MAX_TOKENS = 1400

MIN_STORY_CANDIDATES = 3
MIN_WINNER_ARTICLES = 2
MIN_WINNER_SOURCES = 2

PROMOTION_TERMS = [
    "movie trailer", "film trailer", "official trailer",
    "netflix series", "netflix show", "tv series",
    "streaming series", "movie review", "film review",
    "box office", "cast interview", "celebrity interview",
    "theatre promotion", "theater promotion",
    "podcast episode", "new podcast", "book review",
    "books of the year", "year in review",
    "photos of the year", "best of the year",
    "christmas event", "holiday event", "tickets available",
    "buy tickets", "sponsored content", "press release",
    "giveaway", "contest winner"
]

CATEGORY_RULES = {
    "AI_AND_TECHNOLOGY": {
        "anchors": [
            "artificial intelligence", "ai model", "machine learning",
            "robot", "robotics", "computer", "software", "technology",
            "algorithm", "chip", "semiconductor", "quantum",
            "cybersecurity", "automation", "scientist", "researchers",
            "research", "invention", "device", "digital"
        ],
        "queries": [
            "artificial intelligence breakthrough research",
            "new technology invention robotics computing"
        ],
        "retry_queries": [
            "AI research technology latest discovery",
            "robotics computing technology scientific study"
        ]
    },
    "HISTORY": {
        "anchors": [
            "archaeology", "archaeologist", "archaeological", "ancient",
            "historical", "history", "civilization", "civilisation",
            "artifact", "artefact", "excavation", "ruins", "empire",
            "medieval", "roman", "egyptian", "viking", "tomb",
            "inscription", "century", "prehistoric", "manuscript"
        ],
        "queries": [
            "archaeological discovery ancient civilization",
            "historical discovery new evidence ancient site"
        ],
        "retry_queries": [
            "archaeologists discover ancient site",
            "new archaeological discovery history",
            "ancient civilization historical research"
        ]
    },
    "GHOST_AND_PARANORMAL": {
        "anchors": [
            "paranormal", "haunted", "haunting", "ghost", "apparition",
            "poltergeist", "supernatural", "paranormal investigation",
            "reported encounter", "ghost investigation",
            "unexplained activity"
        ],
        "queries": [
            "paranormal investigation reported haunting",
            "haunted place documented ghost encounter"
        ],
        "retry_queries": [
            "paranormal investigation reported haunting",
            "historical ghost story investigation"
        ]
    },
    "SCIENCE_AND_SPACE": {
        "anchors": [
            "nasa", "esa", "astronomy", "astronomer", "space", "planet",
            "star", "galaxy", "universe", "telescope", "scientific",
            "science", "researchers", "scientists", "study", "discovery",
            "physics", "biology", "chemistry", "fossil", "climate",
            "research paper", "scientific journal"
        ],
        "queries": [
            "new space discovery NASA astronomy research",
            "scientific discovery published research study"
        ],
        "retry_queries": [
            "new astronomy research discovery",
            "scientists publish scientific discovery"
        ]
    },
    "NATURE_AND_ANIMALS": {
        "anchors": [
            "wildlife", "animal", "animals", "species", "mammal", "bird",
            "reptile", "marine", "ocean", "forest", "ecosystem",
            "conservation", "endangered", "rare species", "habitat",
            "zoologist", "biologist", "nature", "migration",
            "behavior", "behaviour"
        ],
        "queries": [
            "rare animal wildlife discovery research",
            "unusual animal behavior scientific study"
        ],
        "retry_queries": [
            "wildlife research new animal discovery",
            "rare species animal scientific study"
        ]
    },
    "MYSTERIES": {
        "anchors": [
            "mystery", "mysterious", "unexplained", "unsolved", "unknown",
            "enigma", "investigation", "missing", "strange discovery",
            "unidentified", "puzzling", "evidence", "hidden", "secret",
            "mysterious object"
        ],
        "queries": [
            "unexplained mystery strange discovery evidence",
            "mysterious event investigation new evidence"
        ],
        "retry_queries": [
            "unsolved historical mystery new evidence",
            "mysterious discovery investigation evidence"
        ]
    },
    "UNBELIEVABLE_REAL_STORIES": {
        "anchors": [
            "survived", "survival", "rescued", "rescue", "extraordinary",
            "remarkable", "miracle", "real story", "true story",
            "unexpected", "unlikely", "against all odds", "incredible",
            "stranded", "missing person", "reunited", "record",
            "human story"
        ],
        "queries": [
            "extraordinary true story survival real event",
            "remarkable human story unusual real event"
        ],
        "retry_queries": [
            "extraordinary real life survival story",
            "remarkable true story unusual discovery"
        ]
    }
}

CATEGORIES = {
    key: {"name": key.replace("_", " ").title(), **value}
    for key, value in CATEGORY_RULES.items()
}


class ResearchRequest(BaseModel):
    category: str | None = None
    niche: str | None = None
    limit: int = Field(default=6, ge=3, le=12)
    days_back: int = Field(default=7, ge=1, le=30)
    trend_geo: str = Field(default="", max_length=2)


def clean_text(value):
    value = html.unescape(str(value or ""))
    value = re.sub(r"<[^>]+>", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def normalize_text(value):
    value = clean_text(value).lower()
    value = re.sub(r"[^a-z0-9\s]", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def get_domain(url):
    try:
        domain = urlparse(url).netloc.lower()
        domain = domain.split("@")[-1].split(":")[0]
        domain = domain.removeprefix("www.")
        if domain == "news.google.com" or domain.endswith("google.com"):
            return "unknown"
        return domain or "unknown"
    except Exception:
        return "unknown"


def get_publisher(entry, title):
    source = entry.get("source", {})
    publisher_name = ""
    publisher_url = ""
    if hasattr(source, "get"):
        publisher_name = clean_text(source.get("title", ""))
        publisher_url = clean_text(source.get("href", "") or source.get("link", ""))
    domain = get_domain(publisher_url)
    if publisher_name:
        return publisher_name, domain
    parts = title.rsplit(" - ", 1)
    if len(parts) == 2 and clean_text(parts[1]):
        return clean_text(parts[1]), "unknown"
    return "Publisher not identified", "unknown"


def parse_date(entry):
    parsed = entry.get("published_parsed") or entry.get("updated_parsed")
    if not parsed:
        return None
    try:
        return datetime.fromtimestamp(calendar.timegm(parsed), tz=timezone.utc)
    except Exception:
        return None


def is_promotional(article):
    text = normalize_text(article.get("title", "") + " " + article.get("summary", ""))
    return any(normalize_text(term) in text for term in PROMOTION_TERMS)


def category_relevance(article, category_key):
    anchors = CATEGORY_RULES[category_key]["anchors"]
    title = normalize_text(article.get("title", ""))
    text = normalize_text(title + " " + article.get("summary", ""))
    matches = [term for term in anchors if normalize_text(term) in text]
    title_matches = [term for term in anchors if normalize_text(term) in title]
    if not matches:
        return False
    if category_key in ("MYSTERIES", "UNBELIEVABLE_REAL_STORIES"):
        return len(matches) >= 2 or bool(title_matches)
    return True


def is_duplicate(article, existing):
    title = normalize_text(article.get("title", ""))
    for old in existing:
        old_title = normalize_text(old.get("title", ""))
        if title and old_title and SequenceMatcher(None, title, old_title).ratio() >= 0.86:
            return True
    return False


def fetch_rss_query(query, category_key, cutoff, now):
    search_query = f"{query} after:{cutoff.strftime('%Y-%m-%d')}"
    feed_url = (
        "https://news.google.com/rss/search"
        f"?q={quote(search_query)}&hl=en-US&gl=US&ceid=US:en"
    )
    articles = []
    try:
        feed = feedparser.parse(feed_url)
        if getattr(feed, "bozo", False):
            print(f"RSS warning {category_key}: {getattr(feed, 'bozo_exception', 'unknown')}")
        for entry in feed.entries:
            title = clean_text(entry.get("title", ""))
            url = clean_text(entry.get("link", ""))
            if not title or not url:
                continue
            published = parse_date(entry)
            if not published or published < cutoff or published > now + timedelta(days=1):
                continue
            publisher, publisher_domain = get_publisher(entry, title)
            article = {
                "category": category_key,
                "category_name": CATEGORIES[category_key]["name"],
                "title": title,
                "url": url,
                "published": published.isoformat(),
                "summary": clean_text(entry.get("summary", ""))[:900],
                "source": publisher,
                "source_domain": publisher_domain
            }
            if is_promotional(article) or not category_relevance(article, category_key):
                continue
            articles.append(article)
    except Exception as error:
        print(f"RSS query error {category_key}: {error}")
    return articles


def collect_category_articles(category_key, limit, days_back):
    category = CATEGORIES[category_key]
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=days_back)
    articles = []

    def add_results(queries):
        for query in queries:
            for article in fetch_rss_query(query, category_key, cutoff, now):
                if not is_duplicate(article, articles):
                    articles.append(article)

    add_results(category["queries"])
    if len(articles) < min(3, limit):
        print(f"Retrying RSS searches for {category_key}; found {len(articles)}.")
        add_results(category["retry_queries"])

    articles.sort(key=lambda item: item["published"], reverse=True)
    return articles[:limit]


def collect_all_categories(limit, days_back):
    all_articles = []
    for category_key in CATEGORIES:
        try:
            results = collect_category_articles(category_key, limit, days_back)
            all_articles.extend(results)
            print(f"{category_key}: {len(results)} relevant articles found")
        except Exception as error:
            print(f"Collection error {category_key}: {error}")
    print(f"Total relevant articles collected: {len(all_articles)}")
    return all_articles


def parse_json_response(content):
    if isinstance(content, dict):
        return content
    if not isinstance(content, str) or not content.strip():
        raise ValueError("AI returned an empty response.")
    content = content.strip()
    content = re.sub(r"^```(?:json)?\s*", "", content, flags=re.IGNORECASE)
    content = re.sub(r"\s*```$", "", content)
    try:
        parsed = json.loads(content)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass
    start = content.find("{")
    if start < 0:
        raise ValueError("No JSON object found.")
    depth, in_string, escaped = 0, False, False
    for index in range(start, len(content)):
        char = content[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
        else:
            if char == '"':
                in_string = True
            elif char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    parsed = json.loads(content[start:index + 1])
                    if isinstance(parsed, dict):
                        return parsed
    raise ValueError("AI response contained incomplete or invalid JSON.")


def build_global_prompt(articles):
    compact = []
    for category_key in CATEGORIES:
        category_articles = [a for a in articles if a["category"] == category_key]
        for number, article in enumerate(category_articles[:AI_ARTICLES_PER_CATEGORY], start=1):
            compact.append({
                "id": f"{category_key}:{number}",
                "category": category_key,
                "title": article["title"][:150],
                "publisher": article["source"][:70],
                "domain": article["source_domain"][:70],
                "date": article["published"][:10],
                "summary": article.get("summary", "")[:MAX_SUMMARY_LENGTH]
            })

    system_prompt = """
You are KICKTALE's cross-category story discovery analyst.
Compare the supplied recent articles from all categories and identify up to FOUR
specific storytelling opportunities. Return valid JSON only.

Rules:
- Use only supplied material. Never invent facts, dates, statistics or quotations.
- Each candidate must be one specific event/discovery and belong to its stated category.
- Use only article IDs supplied. Include every relevant article ID, not unrelated ones.
- Repeated coverage is not automatically independent confirmation.
- Prefer original reporting and identifiable publishers.
- Reject promotions, fictional entertainment, marketing, social posts and unrelated listicles.
- Distinguish new discoveries from anniversaries/retrospectives; an anniversary is not a new discovery.
- Paranormal claims must be described as reports, not proven supernatural facts.
- Reject rumours, vague topics and unsupported claims.
- Do not invent publisher names or source details.
- Return fewer candidates, or an empty array, if evidence is poor.
- Editorial score is not a prediction of virality.
- Keep every field concise.

Required JSON:
{
  "candidates": [
    {
      "topic": "Specific story topic",
      "suggested_title": "Video title",
      "story_summary": "What happened",
      "why_people_may_care": "Audience interest",
      "hook": "Opening hook",
      "unique_angle": "Storytelling angle",
      "trend_keyword": "Short search phrase",
      "source_article_ids": ["HISTORY:1", "HISTORY:2"],
      "supported_claims": ["Supported claim"],
      "claims_to_verify": ["Claim requiring checking"],
      "evidence_quality": "Strong, Moderate, or Weak",
      "editorial_potential_score": 75,
      "editorial_reason": "Short reason"
    }
  ]
}
Return at most FOUR candidates. JSON only.
"""
    user_prompt = "Recent article shortlist:\n" + json.dumps(compact, ensure_ascii=False)
    return system_prompt, user_prompt, compact


def request_ai_analysis(client, system_prompt, user_prompt):
    # Deliberately one request. No automatic retry: retries consumed the TPM budget.
    response = client.chat.completions.create(
        model=GROQ_MODEL,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt}
        ],
        temperature=0.1,
        max_tokens=AI_MAX_TOKENS,
        response_format={"type": "json_object"}
    )
    choice = response.choices[0]
    print(f"AI finish_reason={choice.finish_reason}")
    if choice.finish_reason == "length":
        raise ValueError("AI JSON response was truncated; reduce shortlist size or increase output allowance.")
    return parse_json_response(choice.message.content or "")


def analyze_all_categories(client, articles):
    system_prompt, user_prompt, compact = build_global_prompt(articles)
    if not compact:
        return []
    parsed = request_ai_analysis(client, system_prompt, user_prompt)
    raw_candidates = parsed.get("candidates", [])
    if not isinstance(raw_candidates, list):
        return []

    article_lookup = {}
    for category_key in CATEGORIES:
        category_articles = [a for a in articles if a["category"] == category_key]
        for number, article in enumerate(category_articles[:AI_ARTICLES_PER_CATEGORY], start=1):
            article_lookup[f"{category_key}:{number}"] = article

    accepted = []
    seen_topics = []
    for candidate in raw_candidates[:4]:
        if not isinstance(candidate, dict):
            continue
        topic = clean_text(candidate.get("topic", ""))
        if len(topic) < 12:
            continue
        if any(SequenceMatcher(None, topic.lower(), old.lower()).ratio() >= 0.85 for old in seen_topics):
            continue

        ids = candidate.get("source_article_ids", [])
        if not isinstance(ids, list):
            continue
        valid_ids = list(dict.fromkeys(
            item for item in ids if isinstance(item, str) and item in article_lookup
        ))
        related = [article_lookup[item] for item in valid_ids]
        if not related:
            continue

        # Candidate category is derived from its supporting articles, not trusted from AI.
        categories = {article["category"] for article in related}
        if len(categories) != 1:
            continue
        category_key = next(iter(categories))

        try:
            score = float(candidate.get("editorial_potential_score", 50))
        except (TypeError, ValueError):
            score = 50
        evidence = clean_text(candidate.get("evidence_quality", "Weak")).capitalize()
        if evidence not in ("Strong", "Moderate", "Weak"):
            evidence = "Weak"

        candidate["topic"] = topic
        candidate["category"] = category_key
        candidate["category_name"] = CATEGORIES[category_key]["name"]
        candidate["source_article_ids"] = valid_ids
        candidate["editorial_potential_score"] = max(0, min(100, score))
        candidate["evidence_quality"] = evidence
        candidate["_related_articles"] = related
        accepted.append(candidate)
        seen_topics.append(topic)
    return accepted


def remove_duplicate_candidates(candidates):
    unique = []
    for candidate in candidates:
        topic = normalize_text(candidate.get("topic", ""))
        urls = {a.get("url") for a in candidate.get("_related_articles", []) if a.get("url")}
        duplicate = False
        for old in unique:
            old_topic = normalize_text(old.get("topic", ""))
            old_urls = {a.get("url") for a in old.get("_related_articles", []) if a.get("url")}
            if SequenceMatcher(None, topic, old_topic).ratio() >= 0.82 or urls.intersection(old_urls):
                duplicate = True
                break
        if not duplicate:
            unique.append(candidate)
    return unique


def get_google_trends_data(candidates, geo=""):
    results = {}
    try:
        from pytrends.request import TrendReq
    except ImportError:
        return {"available": False, "status": "pytrends is not installed", "results": results}

    try:
        trends = TrendReq(hl="en-US", tz=0, timeout=(10, 25), retries=0, backoff_factor=0.2)
        for candidate in candidates:
            keyword = clean_text(candidate.get("trend_keyword") or candidate.get("topic", ""))[:70]
            if not keyword:
                continue
            try:
                trends.build_payload(kw_list=[keyword], timeframe="now 7-d", geo=geo)
                frame = trends.interest_over_time()
                if frame is None or frame.empty or keyword not in frame.columns or len(frame.index) < 2:
                    continue
                if "isPartial" in frame.columns:
                    frame = frame.drop(columns=["isPartial"])
                midpoint = max(1, len(frame.index) // 2)
                earlier, recent = frame.iloc[:midpoint], frame.iloc[midpoint:]
                if recent.empty:
                    recent = frame.tail(1)
                recent_mean = float(recent[keyword].mean())
                earlier_mean = float(earlier[keyword].mean())
                momentum = None if earlier_mean <= 0 else ((recent_mean - earlier_mean) / earlier_mean) * 100
                results[candidate["category"] + ":" + candidate["topic"]] = {
                    "available": True,
                    "keyword": keyword,
                    "recent_average_interest": round(recent_mean, 2),
                    "momentum_percent": round(momentum, 2) if momentum is not None else None,
                    "geo": geo or "Worldwide",
                    "timeframe": "now 7-d"
                }
            except Exception as error:
                print(f"Trend lookup failed for {keyword}: {error}")
        return {
            "available": bool(results),
            "status": "Google Trends data collected" if results else "No usable Google Trends data returned",
            "results": results
        }
    except Exception as error:
        print(f"Google Trends error: {error}")
        return {"available": False, "status": str(error)[:200], "results": results}


def calculate_candidate_metrics(candidate, trends, days_back):
    related = candidate.pop("_related_articles", [])
    domains = sorted({a["source_domain"] for a in related if a.get("source_domain") != "unknown"})
    publishers = sorted({a["source"] for a in related if a.get("source") != "Publisher not identified"})
    coverage = len(related)
    coverage_score = min(100, coverage * 25)
    diversity_score = min(100, len(domains) * 25)

    now = datetime.now(timezone.utc)
    ages = []
    for article in related:
        try:
            published = datetime.fromisoformat(article["published"].replace("Z", "+00:00"))
            ages.append(max(0, (now - published).total_seconds() / 3600))
        except Exception:
            pass
    average_age = sum(ages) / len(ages) if ages else None
    freshness = max(0, min(100, 100 - (average_age / (days_back * 24)) * 100)) if average_age is not None else 0
    editorial = float(candidate.get("editorial_potential_score", 50))

    trend_key = candidate["category"] + ":" + candidate["topic"]
    trend = trends.get("results", {}).get(trend_key)
    if trend and trend.get("available"):
        interest = float(trend.get("recent_average_interest", 0))
        momentum = trend.get("momentum_percent")
        momentum_score = 50 if momentum is None else max(0, min(100, 50 + float(momentum) * 0.5))
        score = interest * 0.30 + momentum_score * 0.20 + coverage_score * 0.20 + diversity_score * 0.10 + freshness * 0.10 + editorial * 0.10
        method = "google_trends_and_editorial_signals"
    else:
        score = coverage_score * 0.25 + diversity_score * 0.15 + freshness * 0.20 + editorial * 0.40
        method = "editorial_and_news_signals_only"

    candidate["metrics"] = {
        "news_coverage_count": coverage,
        "distinct_source_domains": len(domains),
        "source_domains": domains,
        "publisher_names": publishers,
        "average_article_age_hours": round(average_age, 1) if average_age is not None else None,
        "news_coverage_score": round(coverage_score, 2),
        "source_diversity_score": round(diversity_score, 2),
        "freshness_score": round(freshness, 2),
        "editorial_potential_score": round(editorial, 2),
        "google_trends": trend or {"available": False, "status": "No trend data for this candidate"},
        "scoring_method": method,
        "research_opportunity_score": round(max(0, min(100, score)), 2)
    }
    candidate["source_urls"] = [a["url"] for a in related]
    candidate["source_publishers"] = [
        {"publisher": a["source"], "domain": a["source_domain"], "url": a["url"]}
        for a in related
    ]
    candidate["verification_status"] = "NOT_INDEPENDENTLY_VERIFIED"
    return candidate


def rank_candidates(candidates, trends, days_back):
    ranked = [calculate_candidate_metrics(c, trends, days_back) for c in candidates]
    ranked.sort(key=lambda item: item["metrics"]["research_opportunity_score"], reverse=True)
    for rank, candidate in enumerate(ranked, start=1):
        candidate["rank"] = rank
    return ranked


def assess_winner(winner, candidate_count):
    metrics = winner["metrics"]
    source_count = metrics["distinct_source_domains"]
    coverage_count = metrics["news_coverage_count"]
    evidence = winner.get("evidence_quality", "Weak")
    reasons = []
    if candidate_count < MIN_STORY_CANDIDATES:
        reasons.append(f"Only {candidate_count} candidates found; at least {MIN_STORY_CANDIDATES} are required.")
    if coverage_count < MIN_WINNER_ARTICLES:
        reasons.append("Winner has insufficient supporting articles.")
    if source_count < MIN_WINNER_SOURCES:
        reasons.append("Winner does not have enough identifiable independent publisher domains.")
    if evidence == "Weak":
        reasons.append("AI assessed the available evidence as weak.")
    sufficient = not reasons
    confidence = "Low" if not sufficient else ("High" if source_count >= 3 and coverage_count >= 3 and evidence == "Strong" else "Moderate")
    return {"sufficient": sufficient, "confidence": confidence, "reasons": reasons}


@router.post("/research-trends")
def research_trends(request: ResearchRequest):
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        raise HTTPException(status_code=500, detail="GROQ_API_KEY is missing.")

    try:
        print(f"KICKTALE Research Agent v{APP_VERSION} started.")
        articles = collect_all_categories(request.limit, request.days_back)
        if not articles:
            raise HTTPException(status_code=404, detail="No relevant recent dated articles found across the seven categories.")

        client = Groq(api_key=api_key)
        candidates = analyze_all_categories(client, articles)
        candidates = remove_duplicate_candidates(candidates)
        print(f"Unique story candidates: {len(candidates)}")

        if not candidates:
            counts = {key: sum(1 for a in articles if a["category"] == key) for key in CATEGORIES}
            return {
                "brand": BRAND,
                "agent": "Universal Trend Discovery and Story Selection Agent",
                "version": APP_VERSION,
                "status": "RESEARCH_INSUFFICIENT",
                "research_period_days": request.days_back,
                "categories_researched": list(CATEGORIES.keys()),
                "category_article_counts": counts,
                "articles_found": len(articles),
                "story_candidates_found": 0,
                "selected_category": None,
                "selected_story": None,
                "ranked_candidates": [],
                "human_approval_required": True,
                "independent_verification_required": True,
                "recommendation": "No suitable candidate passed the relevance checks.",
                "source_material": articles
            }

        # Trends are optional. Failure here must not fail the research run.
        trends = get_google_trends_data(candidates, request.trend_geo.upper())
        ranked = rank_candidates(candidates, trends, request.days_back)
        winner = ranked[0]
        assessment = assess_winner(winner, len(ranked))
        counts = {key: sum(1 for a in articles if a["category"] == key) for key in CATEGORIES}

        if assessment["sufficient"]:
            status = "completed"
            selected_story = winner
            selected_category = winner["category"]
            recommendation = "A candidate passed minimum research-quality checks. Independent verification and human approval are still required."
        else:
            status = "RESEARCH_INSUFFICIENT"
            selected_story = None
            selected_category = None
            recommendation = "No candidate passed all minimum research-quality checks. Do not treat the highest-ranked candidate as verified."

        return {
            "brand": BRAND,
            "agent": "Universal Trend Discovery and Story Selection Agent",
            "version": APP_VERSION,
            "status": status,
            "research_period_days": request.days_back,
            "categories_researched": list(CATEGORIES.keys()),
            "category_article_counts": counts,
            "articles_found": len(articles),
            "ai_analysis_strategy": "One combined Groq request compares a compact shortlist from all seven categories; no per-category AI calls or automatic AI retries.",
            "groq_ai_requests": 1,
            "story_candidates_found": len(ranked),
            "minimum_candidates_required": MIN_STORY_CANDIDATES,
            "trend_research": {
                "provider": "Google Trends",
                "available": trends["available"],
                "status": trends["status"],
                "geography": request.trend_geo.upper() or "Worldwide",
                "note": "Google Trends is a relative search-interest signal, not YouTube views, social engagement or a virality guarantee."
            },
            "selected_category": selected_category,
            "selected_category_name": CATEGORIES[selected_category]["name"] if selected_category else None,
            "selected_story": selected_story,
            "research_quality_assessment": assessment,
            "selection_explanation": "Candidates are compared across the seven categories using available search interest, article coverage, identifiable publisher diversity, freshness and editorial potential. Research insufficiency is not treated as success. Independent fact verification is not performed by this agent.",
            "ranked_candidates": ranked,
            "human_approval_required": True,
            "independent_verification_required": True,
            "source_material": articles
        }

    except RateLimitError as error:
        print(f"Groq rate limit: {error}")
        raise HTTPException(
            status_code=429,
            detail="Groq rate limit reached. Wait for the limit window to reset before running again. The agent now makes one AI request per run."
        )
    except HTTPException:
        raise
    except Exception as error:
        print(f"Research Agent v{APP_VERSION} error: {error}")
        raise HTTPException(status_code=500, detail=f"Research failed: {str(error)[:250]}")
'''
path = Path("/mnt/data/research_agent_v9_5.py")
path.write_text(code, encoding="utf-8")
print(f"Created {path} ({len(code.splitlines())} lines)")
