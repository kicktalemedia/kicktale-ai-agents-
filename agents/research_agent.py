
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
MAX_WORKERS = 6

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 Chrome/120 Safari/537.36"
    )
}

# KICKTALE's seven universal storytelling categories.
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
    # These fields are retained for compatibility.
    # The agent researches all seven categories regardless.
    category: str | None = None
    niche: str | None = None

    limit: int = Field(default=6, ge=3, le=12)
    days_back: int = Field(default=7, ge=1, le=30)

    # Examples: US, GB, NP, IN.
    # Empty means worldwide.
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
        old_title = old["title"].lower()

        similarity = SequenceMatcher(
            None,
            title,
            old_title
        ).ratio()

        if similarity >= 0.86:
            return True

    return False


def resolve_url(url):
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
                article_url = entry.get("link", "")

                if not title or not article_url:
                    continue

                published = parse_date(entry)

                # Do not invent dates for undated articles.
                if not published:
                    continue

                if published < cutoff:
                    continue

                if published > now + timedelta(days=1):
                    continue

                publisher_url = resolve_url(article_url)

                article = {
                    "category": category_key,
                    "category_name": category["name"],
                    "title": title,
                    "url": publisher_url,
                    "published": published.isoformat(),
                    "summary": clean_text(
                        entry.get("summary", "")
                    )[:900],
                    "source": get_domain(publisher_url),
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
            article["extraction_status"] = "full_text_extracted"
        else:
            article["full_text"] = article["summary"]
            article["extraction_status"] = "summary_only"

    except Exception as error:
        print(
            f"Article extraction failed: {article['url']} "
            f"| {error}"
        )

        article["full_text"] = article["summary"]
        article["extraction_status"] = "summary_only"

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

        raise ValueError(
            "AI did not return valid JSON."
        )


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
    material = build_article_material(articles)

    instructions = """
You are KICKTALE's Universal Story Research Analyst.

Identify the strongest DISTINCT story opportunity in each
of the seven supplied categories.

Categories:
AI_AND_TECHNOLOGY
HISTORY
GHOST_AND_PARANORMAL
SCIENCE_AND_SPACE
NATURE_AND_ANIMALS
MYSTERIES
UNBELIEVABLE_REAL_STORIES

RULES:

1. Use only the supplied article material.
2. Never invent events, facts, statistics or quotes.
3. Do not treat repeated articles as independent confirmation.
4. Distinguish a new event from an old event receiving new coverage.
5. Never present rumours as established facts.
6. Paranormal reports must be described as claims or reports,
   not proof of supernatural activity.
7. Prefer specific stories over broad subjects.
8. A category may have no suitable candidate.
9. Source article numbers must exist in the supplied material.
10. Editorial potential is an estimate, not a prediction of virality.

Return JSON only:

{
  "candidates": [
    {
      "category": "HISTORY",
      "topic": "Specific story topic",
      "suggested_title": "Interesting video title",
      "story_summary": "What happened",
      "why_people_may_care": "Audience curiosity",
      "hook": "Opening hook",
      "unique_angle": "Best storytelling angle",
      "trend_keyword": "Short Google Trends search phrase",
      "source_article_numbers": [1, 2],
      "supported_claims": ["Supported claim"],
      "claims_to_verify": ["Claim requiring further checking"],
      "evidence_quality": "Strong, Moderate, or Weak",
      "editorial_potential_score": 75,
      "editorial_reason": "Reason for the score"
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
                    f"Research period: {days_back} days.\n"
                    f"Articles:\n"
                    f"{json.dumps(material, ensure_ascii=False)}"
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
    existing_categories = set()

    for candidate in candidates:
        category = candidate.get("category")

        if category not in CATEGORIES:
            continue

        if category in existing_categories:
            continue

        numbers = candidate.get(
            "source_article_numbers",
            []
        )

        valid_numbers = []

        for number in numbers:
            if (
                isinstance(number, int)
                and 1 <= number <= len(articles)
                and articles[number - 1]["category"] == category
            ):
                valid_numbers.append(number)

        if not valid_numbers:
            continue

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

        valid_candidates.append(candidate)
        existing_categories.add(category)

    return valid_candidates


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

        # Query each candidate separately against a shared anchor.
        # This avoids comparing unrelated Google Trends batches.
        for candidate in candidates:
            keyword = clean_text(
                candidate.get("trend_keyword", "")
            )[:80]

            if not keyword:
                keyword = clean_text(
                    candidate.get("topic", "")
                )[:80]

            if not keyword:
                continue

            if keyword.lower() == "news":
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
                    frame = frame.drop(
                        columns=["isPartial"]
                    )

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

                keyword_recent = float(
                    recent[keyword].mean()
                )

                anchor_recent = float(
                    recent["news"].mean()
                )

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
    articles,
    trends,
    days_back
):
    numbers = candidate["source_article_numbers"]

    related_articles = [
        articles[number - 1]
        for number in numbers
        if 1 <= number <= len(articles)
    ]

    domains = {
        article["source"]
        for article in related_articles
        if article.get("source")
        and article["source"] != "unknown"
    }

    coverage_count = len(related_articles)
    source_count = len(domains)

    coverage_score = min(
        100,
        coverage_count * 20
    )

    diversity_score = min(
        100,
        source_count * 25
    )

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

        if momentum is None:
            momentum_score = 50
        else:
            momentum_score = max(
                0,
                min(100, 50 + float(momentum) * 0.5)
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
        # No trend data: do not fabricate a trend score.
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


def rank_candidates(candidates, articles, trends, days_back):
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
        print("KICKTALE Research Agent v9.0 started.")

        # STEP 1: Search all seven categories.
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

        # STEP 2: Extract available article content.
        extracted_articles = extract_articles(articles)

        full_text_count = sum(
            1 for article in extracted_articles
            if article["extraction_status"] == "full_text_extracted"
        )

        # STEP 3: Identify story opportunities.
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
                    "Articles were found, but no suitable "
                    "story candidates were identified."
                )
            )

        # STEP 4: Collect Google Trends signals.
        trends = get_google_trends_data(
            candidates,
            request.trend_geo.upper()
        )

        # STEP 5: Rank candidates.
        ranked_candidates = rank_candidates(
            candidates,
            extracted_articles,
            trends,
            request.days_back
        )

        if not ranked_candidates:
            raise HTTPException(
                status_code=422,
                detail="No story could be ranked."
            )

        winner = ranked_candidates[0]

        # STEP 6: Estimate evidence confidence.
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
                1 for article in extracted_articles
                if article["category"] == category
            )
            for category in CATEGORIES
        }

        print(
            f"Selected story: {winner.get('topic')}"
        )

        print(
            f"Selected category: {winner.get('category')}"
        )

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
                "The winner was ranked using available search-interest, "
                "news coverage, source diversity, freshness and "
                "editorial potential signals. Missing trend data "
                "was not fabricated."
            ),

            "ranked_candidates": ranked_candidates,

            "human_approval_required": True,

            "source_material": extracted_articles
        }

    except RateLimitError as error:
        print(f"Groq rate limit: {error}")

        raise HTTPException(
            status_code=429,
            detail="Groq rate limit reached. Please try again later."
        )

    except HTTPException:
        raise

    except Exception as error:
        print(f"Research Agent error: {error}")

        raise HTTPException(
            status_code=500,
            detail=(
                "Research failed. Check Render logs "
                "for the detailed error."
            )
        )
