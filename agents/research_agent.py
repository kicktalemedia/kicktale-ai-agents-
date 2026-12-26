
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

APP_VERSION = "9.4.0"
BRAND = "KICKTALE"
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")

AI_ARTICLES_PER_CATEGORY = 6
MAX_SUMMARY_LENGTH = 220
AI_MAX_TOKENS = 900

MIN_STORY_CANDIDATES = 3
MIN_WINNER_ARTICLES = 2
MIN_WINNER_SOURCES = 2

MAX_CANDIDATES_PER_CATEGORY = 2

# Terms that usually indicate promotional or low-value content.
PROMOTION_TERMS = [
    "movie trailer", "film trailer", "official trailer",
    "netflix series", "netflix show", "tv series",
    "streaming series", "movie review", "film review",
    "box office", "cast interview", "celebrity interview",
    "theatre promotion", "theater promotion",
    "podcast episode", "new podcast", "book review",
    "books of the year", "year in review",
    "photos of the year", "best of the year",
    "christmas event", "holiday event",
    "tickets available", "buy tickets",
    "sponsored content", "press release",
    "giveaway", "contest winner"
]

CATEGORY_RULES = {
    "AI_AND_TECHNOLOGY": {
        "anchors": [
            "artificial intelligence", "ai model", "machine learning",
            "robot", "robotics", "computer", "software",
            "technology", "algorithm", "chip", "semiconductor",
            "quantum", "cybersecurity", "automation",
            "scientist", "researchers", "research",
            "invention", "device", "digital"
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
            "archaeology", "archaeologist", "archaeological",
            "ancient", "historical", "history", "civilization",
            "civilisation", "artifact", "artefact", "excavation",
            "ruins", "empire", "medieval", "roman", "egyptian",
            "viking", "tomb", "inscription", "century",
            "prehistoric", "manuscript"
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
            "paranormal", "haunted", "haunting", "ghost",
            "apparition", "poltergeist", "supernatural",
            "paranormal investigation", "reported encounter",
            "ghost investigation", "unexplained activity"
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
            "nasa", "esa", "astronomy", "astronomer",
            "space", "planet", "star", "galaxy", "universe",
            "telescope", "scientific", "science", "researchers",
            "scientists", "study", "discovery", "physics",
            "biology", "chemistry", "fossil", "climate",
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
            "wildlife", "animal", "animals", "species",
            "mammal", "bird", "reptile", "marine",
            "ocean", "forest", "ecosystem", "conservation",
            "endangered", "rare species", "habitat",
            "zoologist", "biologist", "nature",
            "migration", "behavior", "behaviour"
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
            "mystery", "mysterious", "unexplained",
            "unsolved", "unknown", "enigma",
            "investigation", "missing", "strange discovery",
            "unidentified", "puzzling", "evidence",
            "hidden", "secret", "mysterious object"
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
            "survived", "survival", "rescued", "rescue",
            "extraordinary", "remarkable", "miracle",
            "real story", "true story", "unexpected",
            "unlikely", "against all odds", "incredible",
            "stranded", "missing person", "reunited",
            "record", "human story"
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
    key: {
        "name": key.replace("_", " ").title(),
        **value
    }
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

        if domain.endswith("google.com") or domain == "news.google.com":
            return "unknown"

        return domain or "unknown"
    except Exception:
        return "unknown"


def get_publisher(entry, title):
    source = entry.get("source", {})

    if hasattr(source, "get"):
        publisher_name = clean_text(source.get("title", ""))
        publisher_url = clean_text(
            source.get("href", "") or source.get("link", "")
        )
    else:
        publisher_name = ""
        publisher_url = ""

    publisher_domain = get_domain(publisher_url)

    if publisher_name:
        return publisher_name, publisher_domain

    # Google News titles often end with " - Publisher".
    parts = title.rsplit(" - ", 1)

    if len(parts) == 2:
        publisher_name = clean_text(parts[1])

        if publisher_name:
            return publisher_name, "unknown"

    return "Publisher not identified", "unknown"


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


def is_promotional(article):
    text = normalize_text(
        article.get("title", "") + " " +
        article.get("summary", "")
    )

    return any(
        normalize_text(term) in text
        for term in PROMOTION_TERMS
    )


def category_relevance(article, category_key):
    rules = CATEGORY_RULES[category_key]

    text = normalize_text(
        article.get("title", "") + " " +
        article.get("summary", "")
    )

    matches = [
        term for term in rules["anchors"]
        if normalize_text(term) in text
    ]

    # A category match must be present in the title or summary.
    title = normalize_text(article.get("title", ""))

    title_matches = [
        term for term in rules["anchors"]
        if normalize_text(term) in title
    ]

    if not matches:
        return False

    # Require stronger relevance for vague mystery and true-story topics.
    if category_key in [
        "MYSTERIES",
        "UNBELIEVABLE_REAL_STORIES"
    ]:
        return len(matches) >= 2 or len(title_matches) >= 1

    return True


def is_duplicate(article, existing):
    title = normalize_text(article.get("title", ""))

    for old in existing:
        old_title = normalize_text(old.get("title", ""))

        if not title or not old_title:
            continue

        similarity = SequenceMatcher(
            None, title, old_title
        ).ratio()

        if similarity >= 0.86:
            return True

    return False


def fetch_rss_query(query, category_key, cutoff, now):
    search_query = (
        f"{query} after:{cutoff.strftime('%Y-%m-%d')}"
    )

    feed_url = (
        "https://news.google.com/rss/search"
        f"?q={quote(search_query)}"
        "&hl=en-US&gl=US&ceid=US:en"
    )

    articles = []

    try:
        feed = feedparser.parse(feed_url)

        if getattr(feed, "bozo", False):
            print(
                f"RSS warning for {category_key}: "
                f"{getattr(feed, 'bozo_exception', 'unknown')}"
            )

        for entry in feed.entries:
            title = clean_text(entry.get("title", ""))
            url = clean_text(entry.get("link", ""))

            if not title or not url:
                continue

            published = parse_date(entry)

            if not published or published < cutoff:
                continue

            if published > now + timedelta(days=1):
                continue

            publisher, publisher_domain = get_publisher(
                entry, title
            )

            article = {
                "category": category_key,
                "category_name": CATEGORIES[category_key]["name"],
                "title": title,
                "url": url,
                "published": published.isoformat(),
                "summary": clean_text(
                    entry.get("summary", "")
                )[:900],
                "source": publisher,
                "source_domain": publisher_domain
            }

            # Remove promotions and unrelated search results.
            if is_promotional(article):
                continue

            if not category_relevance(article, category_key):
                continue

            articles.append(article)

    except Exception as error:
        print(
            f"RSS query error for {category_key}: {error}"
        )

    return articles


def collect_category_articles(category_key, limit, days_back):
    category = CATEGORIES[category_key]

    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=days_back)

    articles = []

    def add_results(queries):
        for query in queries:
            results = fetch_rss_query(
                query,
                category_key,
                cutoff,
                now
            )

            for article in results:
                if not is_duplicate(article, articles):
                    articles.append(article)

    add_results(category["queries"])

    if len(articles) < min(3, limit):
        print(
            f"Retrying {category_key}: "
            f"only {len(articles)} relevant articles found."
        )

        add_results(category["retry_queries"])

    articles.sort(
        key=lambda item: item["published"],
        reverse=True
    )

    return articles[:limit]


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
                f"{category_key}: {len(results)} "
                f"relevant articles found"
            )

        except Exception as error:
            print(
                f"Category collection error "
                f"{category_key}: {error}"
            )

    print(
        f"Total relevant articles collected: {len(all_articles)}"
    )

    return all_articles


def parse_json_response(content):
    if isinstance(content, dict):
        return content

    if not isinstance(content, str) or not content.strip():
        raise ValueError("AI returned an empty response.")

    content = content.strip()

    content = re.sub(
        r"^```(?:json)?\s*",
        "",
        content,
        flags=re.IGNORECASE
    )

    content = re.sub(r"\s*```$", "", content)

    try:
        parsed = json.loads(content)

        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    start = content.find("{")

    if start == -1:
        raise ValueError("No JSON object found.")

    depth = 0
    in_string = False
    escaped = False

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
                    extracted = content[start:index + 1]
                    parsed = json.loads(extracted)

                    if isinstance(parsed, dict):
                        return parsed

    raise ValueError(
        "AI response contained incomplete or invalid JSON."
    )


def build_analysis_prompt(category, compact_material):
    system_prompt = """
You are KICKTALE's professional story discovery analyst.

Your job is to identify up to TWO specific, credible,
interesting storytelling opportunities.

STRICT EDITORIAL RULES:

1. Use only information in the supplied articles.
2. Never invent facts, dates, statistics or quotations.
3. Never claim independent verification.
4. Repeated coverage is not automatically independent confirmation.
5. Prefer original reporting and identifiable publishers.
6. Reject promotional content, entertainment marketing,
   movie promotions, fictional shows, product advertisements,
   social media posts and unrelated listicles.
7. Distinguish a genuinely new event from an old event
   receiving anniversary or retrospective coverage.
8. Historical anniversaries are not new discoveries.
9. Paranormal reports must be described as reports,
   not established supernatural facts.
10. Reject rumours, vague subjects and unsupported claims.
11. Every candidate must belong to the assigned category.
12. Each candidate must describe one specific event or discovery.
13. Do not create multiple candidates about the same event.
14. Use only the supplied article numbers.
15. Include ALL supplied article numbers that genuinely
    support the same story, not just one article.
16. Do not count articles about unrelated stories as evidence.
17. Editorial score is not a virality prediction.
18. Return an empty candidates array if no suitable story exists.
19. Do not invent publisher names or source details.

Return one valid JSON object only.

Required structure:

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
      "source_article_numbers": [1, 2],
      "supported_claims": ["Supported claim"],
      "claims_to_verify": ["Claim requiring checking"],
      "evidence_quality": "Strong, Moderate, or Weak",
      "editorial_potential_score": 75,
      "editorial_reason": "Reason for score"
    }
  ]
}

Return no more than TWO candidates.
Use concise values.
Return valid JSON only.
"""

    user_prompt = (
        f"Assigned category: {category}\n"
        f"Articles: {json.dumps(compact_material, ensure_ascii=False)}"
    )

    return system_prompt, user_prompt


def request_ai_analysis(client, system_prompt, user_prompt):
    for attempt in range(2):
        try:
            response = client.chat.completions.create(
                model=GROQ_MODEL,
                messages=[
                    {
                        "role": "system",
                        "content": system_prompt
                    },
                    {
                        "role": "user",
                        "content": user_prompt
                    }
                ],
                temperature=0.1,
                max_tokens=AI_MAX_TOKENS,
                response_format={"type": "json_object"}
            )

            choice = response.choices[0]
            content = choice.message.content or ""

            print(
                f"AI finish_reason={choice.finish_reason}, "
                f"attempt={attempt + 1}"
            )

            try:
                parsed = parse_json_response(content)

                if choice.finish_reason == "length":
                    raise ValueError(
                        "AI response was truncated."
                    )

                return parsed

            except (ValueError, json.JSONDecodeError) as error:
                print(f"AI JSON error: {error}")

                if attempt == 1:
                    raise

                user_prompt += (
                    "\nReturn compact valid JSON only. "
                    "Use shorter descriptions."
                )

        except RateLimitError:
            raise

        except Exception as error:
            if attempt == 1:
                raise

            print(
                f"AI attempt {attempt + 1} failed: {error}"
            )

    raise ValueError("AI analysis failed after retry.")


def analyze_one_category(client, category_key, articles):
    category = CATEGORIES[category_key]

    selected_articles = articles[:AI_ARTICLES_PER_CATEGORY]

    if not selected_articles:
        return []

    compact_material = []

    for index, article in enumerate(selected_articles, start=1):
        compact_material.append({
            "number": index,
            "title": article["title"][:180],
            "publisher": article["source"][:100],
            "publisher_domain": article["source_domain"][:100],
            "published": article["published"],
            "summary": article.get("summary", "")[:MAX_SUMMARY_LENGTH]
        })

    system_prompt, user_prompt = build_analysis_prompt(
        category["name"],
        compact_material
    )

    parsed = request_ai_analysis(
        client, system_prompt, user_prompt
    )

    raw_candidates = parsed.get("candidates", [])

    if not isinstance(raw_candidates, list):
        return []

    accepted = []
    seen_topics = []

    for candidate in raw_candidates[:MAX_CANDIDATES_PER_CATEGORY]:
        if not isinstance(candidate, dict):
            continue

        topic = clean_text(candidate.get("topic", ""))

        if len(topic) < 12:
            continue

        if any(
            SequenceMatcher(
                None, topic.lower(), old.lower()
            ).ratio() >= 0.85
            for old in seen_topics
        ):
            continue

        numbers = candidate.get("source_article_numbers", [])

        if not isinstance(numbers, list):
            continue

        valid_numbers = []

        for number in numbers:
            if (
                isinstance(number, int)
                and not isinstance(number, bool)
                and 1 <= number <= len(selected_articles)
            ):
                valid_numbers.append(number)

        valid_numbers = list(dict.fromkeys(valid_numbers))

        if not valid_numbers:
            continue

        candidate["topic"] = topic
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
            0, min(100, score)
        )

        evidence = clean_text(
            candidate.get("evidence_quality", "Weak")
        ).capitalize()

        if evidence not in ["Strong", "Moderate", "Weak"]:
            evidence = "Weak"

        candidate["evidence_quality"] = evidence

        candidate["_related_articles"] = [
            selected_articles[number - 1]
            for number in valid_numbers
        ]

        accepted.append(candidate)
        seen_topics.append(topic)

    return accepted


def discover_story_candidates(client, articles):
    candidates = []

    for category_key in CATEGORIES:
        category_articles = [
            article for article in articles
            if article["category"] == category_key
        ]

        if not category_articles:
            print(f"No relevant articles: {category_key}")
            continue

        try:
            print(f"Analyzing category: {category_key}")

            results = analyze_one_category(
                client, category_key, category_articles
            )

            candidates.extend(results)

            print(
                f"{category_key}: {len(results)} candidate(s)"
            )

        except RateLimitError:
            raise

        except Exception as error:
            print(
                f"AI analysis failed for {category_key}: {error}"
            )

    return candidates


def remove_duplicate_candidates(candidates):
    unique = []

    for candidate in candidates:
        topic = normalize_text(candidate.get("topic", ""))

        related_urls = {
            article.get("url")
            for article in candidate.get("_related_articles", [])
            if article.get("url")
        }

        duplicate = False

        for existing in unique:
            old_topic = normalize_text(
                existing.get("topic", "")
            )

            old_urls = {
                article.get("url")
                for article in existing.get("_related_articles", [])
                if article.get("url")
            }

            similarity = SequenceMatcher(
                None, topic, old_topic
            ).ratio()

            shared_urls = related_urls.intersection(old_urls)

            if similarity >= 0.82 or shared_urls:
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

                if keyword not in frame.columns or "news" not in frame.columns:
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

                keyword_earlier = float(earlier[keyword].mean())
                anchor_earlier = float(earlier["news"].mean())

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
                    earlier_ratio = keyword_earlier / anchor_earlier
                    recent_ratio = keyword_recent / anchor_recent

                    if earlier_ratio > 0:
                        momentum = (
                            (recent_ratio - earlier_ratio)
                            / earlier_ratio
                        ) * 100

                results[
                    candidate["category"] + ":" + candidate["topic"]
                ] = {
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


def calculate_candidate_metrics(candidate, trends, days_back):
    related_articles = candidate.pop(
        "_related_articles", []
    )

    domains = {
        article["source_domain"]
        for article in related_articles
        if article.get("source_domain")
        and article["source_domain"] != "unknown"
    }

    publishers = sorted({
        article["source"]
        for article in related_articles
        if article.get("source")
        and article["source"] != "Publisher not identified"
    })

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

    trend_key = (
        candidate["category"] + ":" + candidate["topic"]
    )

    trend = trends.get("results", {}).get(trend_key)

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
        "publisher_names": publishers,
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
        article["url"] for article in related_articles
    ]

    candidate["source_publishers"] = [
        {
            "publisher": article["source"],
            "domain": article["source_domain"],
            "url": article["url"]
        }
        for article in related_articles
    ]

    candidate["verification_status"] = (
        "NOT_INDEPENDENTLY_VERIFIED"
    )

    return candidate


def rank_candidates(candidates, trends, days_back):
    ranked = []

    for candidate in candidates:
        ranked.append(
            calculate_candidate_metrics(
                candidate, trends, days_back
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


def assess_winner(winner, candidate_count):
    metrics = winner["metrics"]

    source_count = metrics["distinct_source_domains"]
    coverage_count = metrics["news_coverage_count"]
    evidence = winner.get("evidence_quality", "Weak")

    reasons = []

    if candidate_count < MIN_STORY_CANDIDATES:
        reasons.append(
            f"Only {candidate_count} candidates found; "
            f"at least {MIN_STORY_CANDIDATES} are required."
        )

    if coverage_count < MIN_WINNER_ARTICLES:
        reasons.append(
            "Winner has insufficient supporting articles."
        )

    if source_count < MIN_WINNER_SOURCES:
        reasons.append(
            "Winner does not have enough identifiable "
            "independent publisher domains."
        )

    if evidence == "Weak":
        reasons.append(
            "AI assessed the available evidence as weak."
        )

    sufficient = len(reasons) == 0

    if not sufficient:
        confidence = "Low"
    elif source_count >= 3 and coverage_count >= 3 and evidence == "Strong":
        confidence = "High"
    else:
        confidence = "Moderate"

    return {
        "sufficient": sufficient,
        "confidence": confidence,
        "reasons": reasons
    }


@router.post("/research-trends")
def research_trends(request: ResearchRequest):
    api_key = os.getenv("GROQ_API_KEY")

    if not api_key:
        raise HTTPException(
            status_code=500,
            detail="GROQ_API_KEY is missing."
        )

    try:
        print(
            f"KICKTALE Research Agent v{APP_VERSION} started."
        )

        articles = collect_all_categories(
            request.limit,
            request.days_back
        )

        if not articles:
            raise HTTPException(
                status_code=404,
                detail=(
                    "No relevant recent dated articles found "
                    "across the seven categories."
                )
            )

        client = Groq(api_key=api_key)

        candidates = discover_story_candidates(
            client, articles
        )

        # Remove duplicate candidate stories across categories.
        candidates = remove_duplicate_candidates(candidates)

        print(
            f"Unique story candidates: {len(candidates)}"
        )

        if not candidates:
            return {
                "brand": BRAND,
                "agent": (
                    "Universal Trend Discovery "
                    "and Story Selection Agent"
                ),
                "version": APP_VERSION,
                "status": "RESEARCH_INSUFFICIENT",
                "research_period_days": request.days_back,
                "categories_researched": list(CATEGORIES.keys()),
                "articles_found": len(articles),
                "story_candidates_found": 0,
                "selected_category": None,
                "selected_story": None,
                "ranked_candidates": [],
                "human_approval_required": True,
                "independent_verification_required": True,
                "recommendation": (
                    "No suitable story candidate passed "
                    "the relevance checks."
                ),
                "source_material": articles
            }

        trends = get_google_trends_data(
            candidates,
            request.trend_geo.upper()
        )

        ranked_candidates = rank_candidates(
            candidates,
            trends,
            request.days_back
        )

        winner = ranked_candidates[0]

        assessment = assess_winner(
            winner,
            len(ranked_candidates)
        )

        category_counts = {
            category: sum(
                1 for article in articles
                if article["category"] == category
            )
            for category in CATEGORIES
        }

        print(f"Top story: {winner.get('topic')}")
        print(f"Top category: {winner.get('category')}")
        print(
            f"Research sufficient: {assessment['sufficient']}"
        )

        if assessment["sufficient"]:
            status = "completed"
            selected_story = winner
            selected_category = winner["category"]

            recommendation = (
                "A research candidate passed the minimum "
                "research-quality checks. It still requires "
                "independent verification and human approval."
            )
        else:
            status = "RESEARCH_INSUFFICIENT"
            selected_story = None
            selected_category = None

            recommendation = (
                "No story passed all minimum research-quality "
                "checks. Review the ranked candidates or run "
                "research again."
            )

        return {
            "brand": BRAND,
            "agent": (
                "Universal Trend Discovery "
                "and Story Selection Agent"
            ),
            "version": APP_VERSION,
            "status": status,
            "research_period_days": request.days_back,
            "categories_researched": list(CATEGORIES.keys()),
            "category_article_counts": category_counts,
            "articles_found": len(articles),
            "ai_analysis_strategy": (
                "Strict category relevance filtering, "
                "promotional-content exclusion, compact AI "
                "analysis, duplicate candidate removal and "
                "minimum research-quality checks."
            ),
            "story_candidates_found": len(ranked_candidates),
            "minimum_candidates_required": MIN_STORY_CANDIDATES,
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
                    "engagement or guaranteed virality. Trend scores "
                    "are comparative signals, not proof of demand."
                )
            },
            "selected_category": selected_category,
            "selected_category_name": (
                CATEGORIES[selected_category]["name"]
                if selected_category else None
            ),
            "selected_story": selected_story,
            "research_quality_assessment": assessment,
            "selection_explanation": (
                "Candidates were compared using available search "
                "interest, article coverage, identifiable publisher "
                "diversity, freshness and editorial potential. "
                "Promotional and irrelevant articles are filtered "
                "before AI analysis. Insufficient research is not "
                "treated as a successful recommendation. "
                "Independent fact verification is not performed "
                "by this agent."
            ),
            "ranked_candidates": ranked_candidates,
            "human_approval_required": True,
            "independent_verification_required": True,
            "source_material": articles
        }

    except RateLimitError as error:
        print(f"Groq rate limit: {error}")

        raise HTTPException(
            status_code=429,
            detail=(
                "Groq rate limit reached. Wait before trying again."
            )
        )

    except HTTPException:
        raise

    except Exception as error:
        print(
            f"Research Agent v{APP_VERSION} error: {error}"
        )

        raise HTTPException(
            status_code=500,
            detail=(
                "Research failed. Check Render logs "
                "for the detailed error."
            )
        )
