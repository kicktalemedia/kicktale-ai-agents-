
import os
import re
import html
import json
import calendar
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed
from difflib import SequenceMatcher
from urllib.parse import quote, urlparse

import feedparser
import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from groq import Groq, RateLimitError
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

load_dotenv()

router = APIRouter()

APP_VERSION = "9.0.0"
BRAND = "KICKTALE"
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")

REQUEST_TIMEOUT = 15
MAX_ARTICLE_LENGTH = 2200
MAX_WORKERS = 8
GOOGLE_NEWS_BASE = "https://news.google.com/rss/search"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (compatible; KICKTALEResearchBot/9.0; "
        "+https://github.com/kicktalemedia)"
    )
}

# All seven categories are researched automatically.
CATEGORIES = {
    "AI_AND_TECHNOLOGY": {
        "name": "AI and Technology",
        "queries": [
            '"artificial intelligence" OR AI breakthrough',
            "new technology invention robotics"
        ]
    },
    "HISTORY": {
        "name": "History",
        "queries": [
            "historical discovery ancient civilization",
            "archaeology historical mystery discovery"
        ]
    },
    "GHOST_AND_PARANORMAL": {
        "name": "Ghost and Paranormal",
        "queries": [
            "haunted place paranormal investigation",
            "ghost encounter paranormal mystery"
        ]
    },
    "SCIENCE_AND_SPACE": {
        "name": "Science and Space",
        "queries": [
            "space discovery NASA astronomy",
            "scientific discovery experiment breakthrough"
        ]
    },
    "NATURE_AND_ANIMALS": {
        "name": "Nature and Animals",
        "queries": [
            "rare animal wildlife discovery",
            "unusual animal behavior nature discovery"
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
            "remarkable human story unusual real event"
        ]
    }
}


class ResearchRequest(BaseModel):
    # Kept for compatibility with earlier API requests.
    # The agent always researches all seven categories.
    category: str | None = None
    niche: str | None = None

    # Maximum articles collected per category.
    limit: int = Field(default=6, ge=3, le=12)

    days_back: int = Field(default=7, ge=1, le=30)

    # Empty means worldwide Google Trends.
    # Examples: US, GB, NP, IN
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


def resolve_url(url):
    """Try to follow Google News redirects to the publisher URL."""
    try:
        response = requests.get(
            url,
            headers=HEADERS,
            timeout=8,
            allow_redirects=True,
            stream=True
        )
        final_url = response.url
        response.close()

        if final_url and "news.google.com" not in final_url:
            return final_url

    except Exception:
        pass

    return url


def is_duplicate(article, existing):
    title = article["title"].lower()

    for old in existing:
        old_title = old["title"].lower()

        similarity = SequenceMatcher(
            None,
            title,
            old_title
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
            f"({query}) after:"
            f"{cutoff.strftime('%Y-%m-%d')}"
        )

        url = (
            f"{GOOGLE_NEWS_BASE}"
            f"?q={quote(search_query)}"
            f"&hl=en-US&gl=US&ceid=US:en"
        )

        try:
            feed = feedparser.parse(url)

            for entry in feed.entries:
                title = clean_text(entry.get("title", ""))
                article_url = entry.get("link", "")

                if not title or not article_url:
                    continue

                published = parse_date(entry)

                if not published:
                    continue

                if published < cutoff or published > now + timedelta(days=1):
                    continue

                publisher_url = resolve_url(article_url)

                article = {
                    "category": category_key,
                    "category_name": category["name"],
                    "title": title,
                    "url": publisher_url,
                    "google_news_url": article_url,
                    "published": published.isoformat(),
                    "summary": clean_text(
                        entry.get("summary", "")
                    )[:900],
                    "source": get_domain(publisher_url),
                    "_published_datetime": published
                }

                if not is_duplicate(article, articles):
                    articles.append(article)

        except Exception as error:
            print(
                f"RSS error for {category_key}: {error}"
            )

    articles.sort(
        key=lambda item: item["_published_datetime"],
        reverse=True
    )

    selected = articles[:limit]

    for article in selected:
        article.pop("_published_datetime", None)

    return selected


def collect_all_categories(limit, days_back):
    all_articles = []

    for category_key in CATEGORIES:
        try:
            category_articles = collect_category_articles(
                category_key,
                limit,
                days_back
            )

            all_articles.extend(category_articles)

            print(
                f"{category_key}: "
                f"{len(category_articles)} articles collected"
            )

        except Exception as error:
            print(
                f"Category collection failed "
                f"for {category_key}: {error}"
            )

    # Remove duplicates across different category searches.
    unique_articles = []

    for article in all_articles:
        if not is_duplicate(article, unique_articles):
            unique_articles.append(article)

    unique_articles.sort(
        key=lambda item: item["published"],
        reverse=True
    )

    return unique_articles


def extract_article(article):
    try:
        response = requests.get(
            article["url"],
            headers=HEADERS,
            timeout=REQUEST_TIMEOUT
        )

        response.raise_for_status()

        soup = BeautifulSoup(
            response.text,
            "html.parser"
        )

        for element in soup([
            "script", "style", "nav", "footer",
            "header", "aside", "form", "noscript"
        ]):
            element.decompose()

        selectors = [
            "article",
            '[itemprop="articleBody"]',
            ".article-body",
            ".article-content",
            ".story-body",
            ".post-content",
            ".entry-content",
            "main"
        ]

        content = ""

        for selector in selectors:
            element = soup.select_one(selector)

            if element:
                paragraphs = element.find_all("p")
                candidate = " ".join(
                    clean_text(p.get_text(" "))
                    for p in paragraphs
                )

                if len(candidate) > len(content):
                    content = candidate

        if len(content) < 150:
            paragraphs = soup.find_all("p")
            content = " ".join(
                clean_text(p.get_text(" "))
                for p in paragraphs
            )

        content = re.sub(r"\s+", " ", content).strip()

        if len(content) >= 150:
            article["full_text"] = content[:MAX_ARTICLE_LENGTH]
            article["extraction_status"] = "article text extracted"
        else:
            article["full_text"] = article["summary"]
            article["extraction_status"] = (
                "summary only - limited evidence"
            )

    except Exception as error:
        print(
            f"Extraction failed for {article['url']}: {error}"
        )

        article["full_text"] = article["summary"]
        article["extraction_status"] = (
            "summary only - limited evidence"
        )

    return article


def extract_articles(articles):
    results = []

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = [
            executor.submit(extract_article, article)
            for article in articles
        ]

        for future in as_completed(futures):
            try:
                results.append(future.result())
            except Exception as error:
                print(f"Extraction task error: {error}")

    results.sort(
        key=lambda item: item["published"],
        reverse=True
    )

    return results


def parse_json_response(content):
    """Parse JSON even if the model adds Markdown fences."""
    content = (content or "").strip()
    content = re.sub(r"^```(?:json)?", "", content)
    content = re.sub(r"```$", "", content).strip()

    try:
        return json.loads(content)
    except json.JSONDecodeError:
        start = content.find("{")
        end = content.rfind("}")

        if start >= 0 and end > start:
            return json.loads(content[start:end + 1])

        raise ValueError("The AI response did not contain valid JSON.")


def build_article_material(articles):
    material = []

    for index, article in enumerate(articles, start=1):
        material.append({
            "article_number": index,
            "category": article["category"],
            "category_name": article["category_name"],
            "title": article["title"],
            "source": article["source"],
            "published": article["published"],
            "content": article.get(
                "full_text",
                article["summary"]
            )[:1500],
            "extraction_status": article["extraction_status"],
            "url": article["url"]
        })

    return material


def discover_story_candidates(client, articles, days_back):
    """Ask the model to identify one strong candidate per category."""

    material = build_article_material(articles)

    instructions = """
You are KICKTALE's Universal Story Discovery Analyst.

Your task is to identify the strongest DISTINCT story opportunity
inside each of the seven supplied categories.

The seven categories are:
AI_AND_TECHNOLOGY
HISTORY
GHOST_AND_PARANORMAL
SCIENCE_AND_SPACE
NATURE_AND_ANIMALS
MYSTERIES
UNBELIEVABLE_REAL_STORIES

RULES:
1. Use only the supplied article material.
2. Never invent events, facts, dates, statistics or quotes.
3. Do not treat repeated articles as independent confirmation.
4. Do not confuse an old event receiving new coverage with a new event.
5. Do not present rumours as established facts.
6. A paranormal report must be described as a report or claim,
   not proof of ghosts or supernatural activity.
7. Prefer a specific story over a broad subject.
8. A category may have no suitable candidate if evidence is weak.
9. Every source article number must exist in the supplied material.
10. Editorial potential is an estimate, not a prediction of virality.

Return JSON only, using this structure:

{
  "candidates": [
    {
      "category": "HISTORY",
      "topic": "Specific story topic",
      "suggested_title": "Interesting video title",
      "story_summary": "What happened, based only on sources",
      "why_people_may_care": "Audience curiosity or relevance",
      "hook": "Opening hook for a short video",
      "unique_angle": "The strongest storytelling angle",
      "trend_keyword": "Two to five words suitable for Google Trends",
      "source_article_numbers": [1, 2],
      "supported_claims": ["Claim supported by supplied sources"],
      "claims_to_verify": ["Important claim requiring more checking"],
      "evidence_quality": "Strong, Moderate, or Weak",
      "editorial_potential_score": 75,
      "editorial_reason": "Why this could make a good video"
    }
  ]
}

Return no more than one candidate per category.
Do not invent a candidate for a category without suitable articles.
"""

    response = client.chat.completions.create(
        model=GROQ_MODEL,
        messages=[
            {
                "role": "system",
                "content": instructions
            },
            {
                "role": "user",
                "content": (
                    f"Research window: last {days_back} days.\n"
                    f"Articles:\n{json.dumps(material, ensure_ascii=False)}"
                )
            }
        ],
        temperature=0.2,
        max_tokens=3500
    )

    parsed = parse_json_response(
        response.choices[0].message.content
    )

    candidates = parsed.get("candidates", [])

    valid_candidates = []

    for candidate in candidates:
        category = candidate.get("category")

        if category not in CATEGORIES:
            continue

        numbers = candidate.get(
            "source_article_numbers",
            []
        )

        valid_numbers = []

        for number in numbers:
            if isinstance(number, int) and 1 <= number <= len(articles):
                if articles[number - 1]["category"] == category:
                    valid_numbers.append(number)

        if not valid_numbers:
            continue

        candidate["source_article_numbers"] = valid_numbers

        try:
            candidate["editorial_potential_score"] = max(
                0,
                min(
                    100,
                    float(candidate.get(
                        "editorial_potential_score",
                        50
                    ))
                )
            )
        except (TypeError, ValueError):
            candidate["editorial_potential_score"] = 50

        valid_candidates.append(candidate)

    # If the model omits a category, create a clearly labelled
    # fallback candidate from its newest available article.
    existing_categories = {
        item["category"] for item in valid_candidates
    }

    for category_key in CATEGORIES:
        if category_key in existing_categories:
            continue

        category_articles = [
            (i, article)
            for i, article in enumerate(articles, start=1)
            if article["category"] == category_key
        ]

        if not category_articles:
            continue

        article_number, article = category_articles[0]

        valid_candidates.append({
            "category": category_key,
            "topic": article["title"],
            "suggested_title": article["title"],
            "story_summary": article["summary"],
            "why_people_may_care": (
                "Requires further editorial assessment."
            ),
            "hook": "What is the story behind this report?",
            "unique_angle": (
                "Investigate the original report and its context."
            ),
            "trend_keyword": article["title"][:80],
            "source_article_numbers": [article_number],
            "supported_claims": [],
            "claims_to_verify": [
                "Review the original source before scripting."
            ],
            "evidence_quality": "Weak",
            "editorial_potential_score": 35,
            "editorial_reason": (
                "Fallback candidate. AI analysis was unavailable "
                "for this category."
            ),
            "fallback_candidate": True
        })

    return valid_candidates


def get_google_trends_data(candidates, geo=""):
    """
    Optional Google Trends signal.

    Uses 'news' as a common comparison anchor so that candidates
    queried in separate batches have a shared reference.

    Google Trends is relative search interest, not video views.
    """

    results = {}

    if not candidates:
        return {
            "available": False,
            "status": "No candidates to compare",
            "results": results
        }

    try:
        from pytrends.request import TrendReq

    except ImportError:
        return {
            "available": False,
            "status": "pytrends package is not installed",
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

        # Four candidates plus one shared anchor per batch.
        for start in range(0, len(candidates), 4):
            batch = candidates[start:start + 4]

            keywords = []

            for candidate in batch:
                keyword = clean_text(
                    candidate.get("trend_keyword", "")
                )[:80]

                if not keyword:
                    keyword = candidate.get("topic", "")[:80]

                keywords.append(keyword)

            keywords = list(dict.fromkeys(keywords))

            if not keywords:
                continue

            query_terms = keywords + ["news"]

            pytrends.build_payload(
                kw_list=query_terms,
                timeframe="now 7-d",
                geo=geo
            )

            frame = pytrends.interest_over_time()

            if frame is None or frame.empty:
                continue

            if "isPartial" in frame.columns:
                frame = frame.drop(columns=["isPartial"])

            if "news" not in frame.columns:
                continue

            if len(frame.index) < 2:
                continue

            split_point = max(1, len(frame.index) // 2)

            earlier = frame.iloc[:split_point]
            recent = frame.iloc[split_point:]

            if recent.empty:
                recent = frame.tail(1)

            anchor_recent = float(
                recent["news"].mean()
            )

            anchor_earlier = float(
                earlier["news"].mean()
            ) if not earlier.empty else 0.0

            for candidate, keyword in zip(batch, keywords):
                if keyword not in frame.columns:
                    continue

                candidate_recent = float(
                    recent[keyword].mean()
                )

                candidate_earlier = float(
                    earlier[keyword].mean()
                ) if not earlier.empty else 0.0

                if anchor_recent <= 0:
                    continue

                relative_interest = min(
                    100.0,
                    max(
                        0.0,
                        (candidate_recent / anchor_recent) * 100
                    )
                )

                earlier_ratio = (
                    candidate_earlier / anchor_earlier
                    if anchor_earlier > 0
                    else 0.0
                )

                recent_ratio = (
                    candidate_recent / anchor_recent
                    if anchor_recent > 0
                    else 0.0
                )

                if earlier_ratio > 0:
                    momentum = (
                        (recent_ratio - earlier_ratio)
                        / earlier_ratio
                    ) * 100
                else:
                    momentum = None

                results[candidate["category"]] = {
                    "available": True,
                    "keyword": keyword,
                    "relative_interest_index": round(
                        relative_interest,
                        2
                    ),
                    "momentum_percent": (
                        round(momentum, 2)
                        if momentum is not None
                        else None
                    ),
                    "comparison_anchor": "news",
                    "geo": geo or "Worldwide",
                    "timeframe": "now 7-d"
                }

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
            "status": (
                "Google Trends temporarily unavailable: "
                f"{str(error)[:250]}"
            ),
            "results": results
        }


def calculate_candidate_metrics(candidate, articles, trends, days_back):
    numbers = candidate.get("source_article_numbers", [])

    related_articles = [
        articles[number - 1]
        for number in numbers
        if isinstance(number, int)
        and 1 <= number <= len(articles)
    ]

    domains = {
        article["source"]
        for article in related_articles
        if article.get("source")
        and article["source"] != "unknown"
    }

    coverage_count = len(related_articles)
    source_count = len(domains)

    coverage_score = min(100, coverage_count * 20)
    diversity_score = min(100, source_count * 25)

    now = datetime.now(timezone.utc)
    ages = []

    for article in related_articles:
        try:
            published = datetime.fromisoformat(
                article["published"].replace("Z", "+00:00")
            )

            ages.append(
                max(0.0, (now - published).total_seconds() / 3600)
            )
        except Exception:
            pass

    if ages:
        average_age_hours = sum(ages) / len(ages)
        freshness_score = max(
            0,
            min(
                100,
                100 - (
                    average_age_hours / (days_back * 24)
                ) * 100
            )
        )
    else:
        average_age_hours = None
        freshness_score = 0

    editorial_score = float(
        candidate.get("editorial_potential_score", 50)
    )

    trend = trends.get("results", {}).get(
        candidate["category"]
    )

    if trend and trend.get("available"):
        interest_score = float(
            trend.get("relative_interest_index", 0)
        )

        momentum_percent = trend.get("momentum_percent")

        if momentum_percent is None:
            momentum_score = 50
        else:
            momentum_score = max(
                0,
                min(100, 50 + float(momentum_percent) * 0.5)
            )

        # Trend data is available: use all six signals.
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
        # No trend data: do not invent a trend score.
        # Redistribute weights across the available signals.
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
            round(average_age_hours, 1)
            if average_age_hours is not None
            else None
        ),
        "news_coverage_score": round(coverage_score, 2),
        "source_diversity_score": round(diversity_score, 2),
        "freshness_score": round(freshness_score, 2),
        "editorial_potential_score": round(editorial_score, 2),
        "google_trends": trend or {
            "available": False,
            "status": "No trend result for this candidate"
        },
        "scoring_method": scoring_method,
        "research_opportunity_score": round(
            max(0, min(100, score)),
            2
        )
    }

    candidate["source_urls"] = [
        article["url"]
        for article in related_articles
    ]

    return candidate


def build_final_recommendation(candidates, articles, trends, days_back):
    ranked = []

    for candidate in candidates:
        ranked.append(
            calculate_candidate_metrics(
                candidate,
                articles,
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

    if not ranked:
        return None, []

    winner = ranked[0]

    # Confidence describes the amount of supporting research,
    # not the probability that a video will become viral.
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

    return winner, ranked


@router.post("/research-trends")
def research_trends(request: ResearchRequest):
    api_key = os.getenv("GROQ_API_KEY")

    if not api_key:
        raise HTTPException(
            status_code=500,
            detail="Groq API key is missing."
        )

    try:
        print("KICKTALE Research Agent v9.0 starting.")

        # 1. Research every category.
        articles = collect_all_categories(
            request.limit,
            request.days_back
        )

        if not articles:
            raise HTTPException(
                status_code=404,
                detail=(
                    "No recent dated articles were found "
                    "across the seven categories."
                )
            )

        print(
            f"Total unique articles collected: {len(articles)}"
        )

        # 2. Extract article content.
        extracted_articles = extract_articles(articles)

        full_text_count = sum(
            1
            for article in extracted_articles
            if article["extraction_status"]
            == "article text extracted"
        )

        # 3. Ask AI to identify story opportunities.
        client = Groq(api_key=api_key)

        candidates = discover_story_candidates(
            client,
            extracted_articles,
            request.days_back
        )

        if not candidates:
            raise HTTPException(
                status_code=422,
                detail=(
                    "Articles were collected, but no usable "
                    "story candidates could be identified."
                )
            )

        # 4. Collect optional Google Trends evidence.
        trends = get_google_trends_data(
            candidates,
            request.trend_geo.upper()
        )

        # 5. Calculate scores and select one winner.
        winner, ranked_candidates = build_final_recommendation(
            candidates,
            extracted_articles,
            trends,
            request.days_back
        )

        if not winner:
            raise HTTPException(
                status_code=422,
                detail="No final story recommendation could be selected."
            )

        category_counts = {
            key: sum(
                1 for article in extracted_articles
                if article["category"] == key
            )
            for key in CATEGORIES
        }

        return {
            "brand": BRAND,
            "agent": "Universal Trend Discovery and Story Selection Agent",
            "version": APP_VERSION,
            "status": "completed",

            "research_period_days": request.days_back,
            "categories_researched": list(CATEGORIES.keys()),
            "category_article_counts": category_counts,

            "articles_found": len(extracted_articles),
            "full_text_extracted": full_text_count,
            "summary_only": (
                len(extracted_articles) - full_text_count
            ),

            "story_candidates_found": len(ranked_candidates),

            "trend_research": {
                "provider": "Google Trends",
                "available": trends["available"],
                "status": trends["status"],
                "note": (
                    "Google Trends represents relative search interest. "
                    "It does not measure YouTube views, social engagement "
                    "or guaranteed virality."
                ),
                "geography": request.trend_geo.upper() or "Worldwide"
            },

            "selected_category": winner["category"],
            "selected_category_name": CATEGORIES[
                winner["category"]
            ]["name"],

            "selected_story": winner,

            "selection_explanation": (
                "The winner was selected using the available "
                "trend, news coverage, source diversity, freshness "
                "and editorial potential signals. Missing trend "
                "data was not fabricated."
            ),

            "ranked_candidates": ranked_candidates,

            "human_approval_required": True,

            "source_material": extracted_articles
        }

    except RateLimitError as error:
        print(f"Groq rate limit error: {error}")

        raise HTTPException(
            status_code=429,
            detail=(
                "Groq rate limit reached. "
                "Wait before trying again."
            )
        )

    except HTTPException:
        raise

    except Exception as error:
        print(f"Research Agent error: {error}")

        raise HTTPException(
            status_code=500,
            detail=(
                "Research failed. Check the Render logs "
                "for the detailed error."
            )
        )
