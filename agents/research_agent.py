
import os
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

APP_VERSION = "9.1.0"
BRAND = "KICKTALE"
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")

# Strict limits to control Groq token consumption.
AI_ARTICLES_PER_CATEGORY = 3
MAX_SUMMARY_LENGTH = 280
AI_MAX_TOKENS = 400

CATEGORIES = {
    "AI_AND_TECHNOLOGY": {
        "name": "AI and Technology",
        "queries": [
            "artificial intelligence breakthrough",
            "new technology invention robotics"
        ]
    },
    "HISTORY": {
        "name": "History",
        "queries": [
            "historical discovery ancient civilization",
            "archaeology historical mystery"
        ]
    },
    "GHOST_AND_PARANORMAL": {
        "name": "Ghost and Paranormal",
        "queries": [
            "haunted place paranormal investigation",
            "reported ghost encounter paranormal"
        ]
    },
    "SCIENCE_AND_SPACE": {
        "name": "Science and Space",
        "queries": [
            "space discovery NASA astronomy",
            "scientific discovery breakthrough"
        ]
    },
    "NATURE_AND_ANIMALS": {
        "name": "Nature and Animals",
        "queries": [
            "rare animal wildlife discovery",
            "unusual animal behavior nature"
        ]
    },
    "MYSTERIES": {
        "name": "Mysteries",
        "queries": [
            "unexplained mystery strange discovery",
            "mysterious event investigation"
        ]
    },
    "UNBELIEVABLE_REAL_STORIES": {
        "name": "Unbelievable Real Stories",
        "queries": [
            "extraordinary true story survival",
            "remarkable human story unusual event"
        ]
    }
}


class ResearchRequest(BaseModel):
    category: str | None = None
    niche: str | None = None
    limit: int = Field(default=6, ge=3, le=12)
    days_back: int = Field(default=7, ge=1, le=30)
    trend_geo: str = Field(default="", max_length=2)


def clean_text(value):
    value = html.unescape(value or "")
    value = re.sub(r"<[^>]+>", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def get_domain(url):
    try:
        return urlparse(url).netloc.lower().replace("www.", "")
    except Exception:
        return "unknown"


def parse_date(entry):
    parsed = (
        entry.get("published_parsed")
        or entry.get("updated_parsed")
    )

    if not parsed:
        return None

    try:
        return datetime.fromtimestamp(
            calendar.timegm(parsed),
            tz=timezone.utc
        )
    except Exception:
        return None


def is_duplicate(article, existing):
    title = article["title"].lower()

    for old in existing:
        similarity = SequenceMatcher(
            None,
            title,
            old["title"].lower()
        ).ratio()

        if similarity >= 0.86:
            return True

    return False


def collect_category_articles(category_key, limit, days_back):
    category = CATEGORIES[category_key]
    articles = []

    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=days_back)

    for query in category["queries"]:
        search_query = (
            f"{query} after:{cutoff.strftime('%Y-%m-%d')}"
        )

        feed_url = (
            "https://news.google.com/rss/search"
            f"?q={quote(search_query)}"
            "&hl=en-US&gl=US&ceid=US:en"
        )

        try:
            feed = feedparser.parse(feed_url)

            for entry in feed.entries:
                title = clean_text(entry.get("title", ""))
                url = entry.get("link", "")

                if not title or not url:
                    continue

                published = parse_date(entry)

                if not published:
                    continue

                if published < cutoff:
                    continue

                if published > now + timedelta(days=1):
                    continue

                article = {
                    "category": category_key,
                    "category_name": category["name"],
                    "title": title,
                    "url": url,
                    "published": published.isoformat(),
                    "summary": clean_text(
                        entry.get("summary", "")
                    )[:900],
                    "source": get_domain(url),
                    "_date": published
                }

                if not is_duplicate(article, articles):
                    articles.append(article)

        except Exception as error:
            print(
                f"RSS error for {category_key}: {error}"
            )

    articles.sort(
        key=lambda item: item["_date"],
        reverse=True
    )

    selected = articles[:limit]

    for article in selected:
        article.pop("_date", None)

    return selected


def collect_all_categories(limit, days_back):
    all_articles = []

    for category_key in CATEGORIES:
        try:
            results = collect_category_articles(
                category_key,
                limit,
                days_back
            )

            all_articles.extend(results)

            print(
                f"{category_key}: {len(results)} articles found"
            )

        except Exception as error:
            print(
                f"Category collection error "
                f"{category_key}: {error}"
            )

    unique_articles = []

    for article in all_articles:
        if not is_duplicate(article, unique_articles):
            unique_articles.append(article)

    unique_articles.sort(
        key=lambda item: item["published"],
        reverse=True
    )

    return unique_articles


def parse_json_response(content):
    content = (content or "").strip()

    content = re.sub(
        r"^```(?:json)?",
        "",
        content
    )
    content = re.sub(r"```$", "", content).strip()

    try:
        return json.loads(content)
    except json.JSONDecodeError:
        start = content.find("{")
        end = content.rfind("}")

        if start >= 0 and end > start:
            return json.loads(content[start:end + 1])

        raise ValueError("AI did not return valid JSON.")


def analyze_one_category(client, category_key, articles):
    """
    Analyze one category at a time.
    Only three compact article summaries are sent to Groq.
    """

    category = CATEGORIES[category_key]

    selected_articles = articles[:AI_ARTICLES_PER_CATEGORY]

    if not selected_articles:
        return None

    compact_material = []

    for index, article in enumerate(selected_articles, start=1):
        compact_material.append({
            "number": index,
            "title": article["title"][:180],
            "source": article["source"][:100],
            "published": article["published"],
            "summary": (
                article.get("summary", "")[:MAX_SUMMARY_LENGTH]
            )
        })

    system_prompt = """
You are KICKTALE's professional story research analyst.

Analyze the supplied news articles and identify the strongest
specific storytelling opportunity in this category.

RULES:
1. Use only supplied information.
2. Never invent facts, dates, statistics or quotations.
3. Do not treat repeated coverage as independent confirmation.
4. Distinguish a recent event from an old event receiving new coverage.
5. Do not present rumours as established facts.
6. Paranormal stories must be described as claims or reports,
   never as proof of supernatural activity.
7. Prefer specific, interesting stories with a clear narrative.
8. If no suitable story exists, return an empty candidates list.
9. Article numbers must match the supplied articles.
10. Editorial potential is an estimate, not a prediction of virality.

Return JSON only, using this structure:
{
  "candidates": [
    {
      "topic": "Specific story topic",
      "suggested_title": "Interesting video title",
      "story_summary": "What happened",
      "why_people_may_care": "Why the audience may care",
      "hook": "Opening hook",
      "unique_angle": "Best storytelling angle",
      "trend_keyword": "Short search phrase",
      "source_article_numbers": [1, 2],
      "supported_claims": ["Supported claim"],
      "claims_to_verify": ["Claim requiring verification"],
      "evidence_quality": "Strong, Moderate, or Weak",
      "editorial_potential_score": 75,
      "editorial_reason": "Reason for the score"
    }
  ]
}

Return no more than one candidate.
"""

    user_prompt = (
        f"Category: {category['name']}\n"
        f"Research articles:\n"
        f"{json.dumps(compact_material, ensure_ascii=False)}"
    )

    response = client.chat.completions.create(
        model=GROQ_MODEL,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt}
        ],
        temperature=0.2,
        max_tokens=AI_MAX_TOKENS
    )

    parsed = parse_json_response(
        response.choices[0].message.content
    )

    candidates = parsed.get("candidates", [])

    if not candidates:
        return None

    candidate = candidates[0]

    valid_numbers = []

    for number in candidate.get("source_article_numbers", []):
        if (
            isinstance(number, int)
            and 1 <= number <= len(selected_articles)
        ):
            valid_numbers.append(number)

    if not valid_numbers:
        return None

    candidate["category"] = category_key
    candidate["category_name"] = category["name"]
    candidate["source_article_numbers"] = valid_numbers

    try:
        score = float(
            candidate.get("editorial_potential_score", 50)
        )
    except (TypeError, ValueError):
        score = 50

    candidate["editorial_potential_score"] = max(
        0,
        min(100, score)
    )

    candidate["_related_articles"] = [
        selected_articles[number - 1]
        for number in valid_numbers
    ]

    return candidate


def discover_story_candidates(client, articles):
    """
    Seven small AI requests instead of one oversized request.
    """

    candidates = []

    for category_key in CATEGORIES:
        category_articles = [
            article for article in articles
            if article["category"] == category_key
        ]

        if not category_articles:
            print(f"No articles to analyze: {category_key}")
            continue

        try:
            print(f"Analyzing category: {category_key}")

            candidate = analyze_one_category(
                client,
                category_key,
                category_articles
            )

            if candidate:
                candidates.append(candidate)
                print(f"Candidate found: {candidate.get('topic')}")
            else:
                print(f"No suitable candidate: {category_key}")

        except Exception as error:
            print(
                f"AI analysis failed for {category_key}: {error}"
            )

    return candidates


def get_google_trends_data(candidates, geo=""):
    results = {}

    try:
        from pytrends.request import TrendReq
    except ImportError:
        return {
            "available": False,
            "status": "pytrends is not installed",
            "results": results
        }

    try:
        pytrends = TrendReq(
            hl="en-US",
            tz=0,
            timeout=(10, 25),
            retries=1,
            backoff_factor=0.2
        )

        for candidate in candidates:
            keyword = clean_text(
                candidate.get("trend_keyword", "")
            )[:80]

            if not keyword:
                keyword = clean_text(
                    candidate.get("topic", "")
                )[:80]

            if not keyword or keyword.lower() == "news":
                continue

            try:
                pytrends.build_payload(
                    kw_list=[keyword, "news"],
                    timeframe="now 7-d",
                    geo=geo
                )

                frame = pytrends.interest_over_time()

                if frame is None or frame.empty:
                    continue

                if "isPartial" in frame.columns:
                    frame = frame.drop(columns=["isPartial"])

                if keyword not in frame.columns:
                    continue

                if "news" not in frame.columns:
                    continue

                if len(frame.index) < 2:
                    continue

                midpoint = max(1, len(frame.index) // 2)
                earlier = frame.iloc[:midpoint]
                recent = frame.iloc[midpoint:]

                if recent.empty:
                    recent = frame.tail(1)

                keyword_recent = float(recent[keyword].mean())
                anchor_recent = float(recent["news"].mean())

                keyword_earlier = (
                    float(earlier[keyword].mean())
                    if not earlier.empty else 0.0
                )

                anchor_earlier = (
                    float(earlier["news"].mean())
                    if not earlier.empty else 0.0
                )

                if anchor_recent <= 0:
                    continue

                relative_interest = min(
                    100,
                    max(
                        0,
                        (keyword_recent / anchor_recent) * 100
                    )
                )

                momentum = None

                if anchor_earlier > 0:
                    earlier_ratio = (
                        keyword_earlier / anchor_earlier
                    )
                    recent_ratio = (
                        keyword_recent / anchor_recent
                    )

                    if earlier_ratio > 0:
                        momentum = (
                            (recent_ratio - earlier_ratio)
                            / earlier_ratio
                        ) * 100

                results[candidate["category"]] = {
                    "available": True,
                    "keyword": keyword,
                    "relative_interest_index": round(
                        relative_interest, 2
                    ),
                    "momentum_percent": (
                        round(momentum, 2)
                        if momentum is not None else None
                    ),
                    "comparison_anchor": "news",
                    "geo": geo or "Worldwide",
                    "timeframe": "now 7-d"
                }

            except Exception as error:
                print(
                    f"Trend lookup failed for {keyword}: {error}"
                )

        return {
            "available": bool(results),
            "status": (
                "Google Trends data collected"
                if results
                else "No usable Google Trends data returned"
            ),
            "results": results
        }

    except Exception as error:
        print(f"Google Trends error: {error}")

        return {
            "available": False,
            "status": str(error)[:250],
            "results": results
        }


def calculate_candidate_metrics(
    candidate,
    trends,
    days_back
):
    related_articles = candidate.pop(
        "_related_articles",
        []
    )

    domains = {
        article["source"]
        for article in related_articles
        if article.get("source")
        and article["source"] != "unknown"
    }

    coverage_count = len(related_articles)
    source_count = len(domains)

    coverage_score = min(100, coverage_count * 25)
    diversity_score = min(100, source_count * 25)

    now = datetime.now(timezone.utc)
    ages = []

    for article in related_articles:
        try:
            published = datetime.fromisoformat(
                article["published"].replace("Z", "+00:00")
            )

            age_hours = max(
                0,
                (now - published).total_seconds() / 3600
            )

            ages.append(age_hours)

        except Exception:
            pass

    if ages:
        average_age = sum(ages) / len(ages)

        freshness_score = max(
            0,
            min(
                100,
                100 - (
                    average_age / (days_back * 24)
                ) * 100
            )
        )
    else:
        average_age = None
        freshness_score = 0

    editorial_score = float(
        candidate.get("editorial_potential_score", 50)
    )

    trend = trends.get("results", {}).get(
        candidate["category"]
    )

    if trend and trend.get("available"):
        interest_score = float(
            trend["relative_interest_index"]
        )

        momentum = trend.get("momentum_percent")

        momentum_score = (
            50 if momentum is None
            else max(0, min(100, 50 + float(momentum) * 0.5))
        )

        score = (
            interest_score * 0.30
            + momentum_score * 0.20
            + coverage_score * 0.20
            + diversity_score * 0.10
            + freshness_score * 0.10
            + editorial_score * 0.10
        )

        scoring_method = "trend_data_available"

    else:
        score = (
            coverage_score * 0.25
            + diversity_score * 0.15
            + freshness_score * 0.20
            + editorial_score * 0.40
        )

        scoring_method = "editorial_and_news_signals_only"

    candidate["metrics"] = {
        "news_coverage_count": coverage_count,
        "distinct_source_domains": source_count,
        "source_domains": sorted(domains),
        "average_article_age_hours": (
            round(average_age, 1)
            if average_age is not None else None
        ),
        "news_coverage_score": round(coverage_score, 2),
        "source_diversity_score": round(diversity_score, 2),
        "freshness_score": round(freshness_score, 2),
        "editorial_potential_score": round(editorial_score, 2),
        "google_trends": trend or {
            "available": False,
            "status": "No trend data for this candidate"
        },
        "scoring_method": scoring_method,
        "research_opportunity_score": round(
            max(0, min(100, score)), 2
        )
    }

    candidate["source_urls"] = [
        article["url"]
        for article in related_articles
    ]

    return candidate


def rank_candidates(candidates, trends, days_back):
    ranked = []

    for candidate in candidates:
        ranked.append(
            calculate_candidate_metrics(
                candidate,
                trends,
                days_back
            )
        )

    ranked.sort(
        key=lambda item: item["metrics"][
            "research_opportunity_score"
        ],
        reverse=True
    )

    for index, candidate in enumerate(ranked, start=1):
        candidate["rank"] = index

    return ranked


@router.post("/research-trends")
def research_trends(request: ResearchRequest):
    api_key = os.getenv("GROQ_API_KEY")

    if not api_key:
        raise HTTPException(
            status_code=500,
            detail="GROQ_API_KEY is missing."
        )

    try:
        print(f"KICKTALE Research Agent v{APP_VERSION} started.")

        # STEP 1: Collect articles across all seven categories.
        articles = collect_all_categories(
            request.limit,
            request.days_back
        )

        if not articles:
            raise HTTPException(
                status_code=404,
                detail=(
                    "No recent dated articles found "
                    "across the seven categories."
                )
            )

        print(
            f"Total unique articles collected: {len(articles)}"
        )

        # STEP 2: Analyze categories using compact batches.
        client = Groq(api_key=api_key)

        candidates = discover_story_candidates(
            client,
            articles
        )

        if not candidates:
            raise HTTPException(
                status_code=422,
                detail=(
                    "Articles were found, but no suitable "
                    "story candidates were identified."
                )
            )

        # STEP 3: Collect optional Google Trends signals.
        trends = get_google_trends_data(
            candidates,
            request.trend_geo.upper()
        )

        # STEP 4: Score and rank candidates.
        ranked_candidates = rank_candidates(
            candidates,
            trends,
            request.days_back
        )

        if not ranked_candidates:
            raise HTTPException(
                status_code=422,
                detail="No story could be ranked."
            )

        winner = ranked_candidates[0]

        source_count = winner["metrics"]["distinct_source_domains"]
        coverage_count = winner["metrics"]["news_coverage_count"]
        evidence = winner.get("evidence_quality", "Weak")

        if (
            source_count >= 3
            and coverage_count >= 3
            and evidence == "Strong"
        ):
            confidence = "High"
        elif source_count >= 2 and evidence != "Weak":
            confidence = "Moderate"
        else:
            confidence = "Low"

        winner["recommendation_confidence"] = confidence

        category_counts = {
            category: sum(
                1 for article in articles
                if article["category"] == category
            )
            for category in CATEGORIES
        }

        print(f"Selected story: {winner.get('topic')}")
        print(f"Selected category: {winner.get('category')}")

        return {
            "brand": BRAND,
            "agent": (
                "Universal Trend Discovery "
                "and Story Selection Agent"
            ),
            "version": APP_VERSION,
            "status": "completed",
            "research_period_days": request.days_back,
            "categories_researched": list(CATEGORIES.keys()),
            "category_article_counts": category_counts,
            "articles_found": len(articles),
            "ai_analysis_strategy": (
                "One compact AI request per category; "
                "maximum three article summaries per request."
            ),
            "story_candidates_found": len(ranked_candidates),
            "trend_research": {
                "provider": "Google Trends",
                "available": trends["available"],
                "status": trends["status"],
                "geography": (
                    request.trend_geo.upper() or "Worldwide"
                ),
                "note": (
                    "Google Trends measures relative search interest. "
                    "It does not measure YouTube views, social "
                    "engagement or guaranteed virality."
                )
            },
            "selected_category": winner["category"],
            "selected_category_name": CATEGORIES[
                winner["category"]
            ]["name"],
            "selected_story": winner,
            "selection_explanation": (
                "Candidates were compared using available search "
                "interest, news coverage, source diversity, freshness "
                "and editorial potential. Missing trend data "
                "was not fabricated."
            ),
            "ranked_candidates": ranked_candidates,
            "human_approval_required": True,
            "source_material": articles
        }

    except RateLimitError as error:
        print(f"Groq rate limit: {error}")

        raise HTTPException(
            status_code=429,
            detail=(
                "Groq rate limit reached. Please wait and try again."
            )
        )

    except HTTPException:
        raise

    except Exception as error:
        print(f"Research Agent v{APP_VERSION} error: {error}")

        raise HTTPException(
            status_code=500,
            detail=(
                "Research failed. Check Render logs "
                "for the detailed error."
            )
        )
