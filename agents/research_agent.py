import os
import re
import base64
import html
import json
import math
import time
import calendar
import socket
import threading
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from urllib.parse import quote, urlencode, urlparse
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError

import feedparser
from dotenv import load_dotenv
from groq import RateLimitError
from agents.production_utils import get_groq_client
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from agents.story_verification import verify_story_candidate
from agents.story_selector_agent import StorySelectorRequest, select_stories

load_dotenv()
router = APIRouter()

APP_VERSION = "11.14.0"
BRAND = "KICKTALE"
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")

AI_ARTICLES_PER_CATEGORY = 6
MAX_SUMMARY_LENGTH = 180
AI_MAX_TOKENS = 2400
AI_RETRY_MAX_TOKENS = 3600
MIN_STORY_CANDIDATES = 3
MIN_WINNER_ARTICLES = 2
MIN_WINNER_SOURCES = 2
STORYTELLING_WEIGHT = 0.40
AUDIENCE_WEIGHT = 0.35
RESEARCH_WEIGHT = 0.25
MAX_CANDIDATES_PER_CATEGORY = 2

REQUEST_DELAY_SECONDS = 1
MAX_RATE_LIMIT_RETRIES = 3
MAX_GROQ_RATE_LIMIT_WAIT_SECONDS = 120
GROQ_RATE_LIMIT_STATE = threading.local()
URL_RESOLVE_TIMEOUT = 5
YOUTUBE_RESEARCH_MAX_CANDIDATES = 6
YOUTUBE_LOOKBACK_DAYS = 30
MIN_RELEVANT_YOUTUBE_VIDEOS = 2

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
    "buy tickets", "sponsored content", "giveaway",
    "documentary trailer", "reality show",
    "year-end roundup", "year end roundup", "weekly roundup",
    "monthly roundup", "top stories of", "best stories of",
    "most read stories", "what to watch", "coming soon",
    "release date announced", "new season", "season premiere",
    "episode recap", "celebrity news", "red carpet",
    "animated film", "feature length animated film", "feature-length animated film",
    "zombie survival guide", "ghost hunting hotline", "ghost-hunting hotline",
    "film hotline", "movie hotline", "horror comedy", "official teaser",
    "teaser trailer", "first look", "film launch", "movie launch",
    "five years of discoveries", "5 years of discoveries", "five years of", "5 years of",
    "anniversary retrospective",
    "2026 in review", "retrospective"
]

CATEGORY_RULES = {
    "AI_AND_TECHNOLOGY": {
        "anchors": ["artificial intelligence", " ai ", "machine learning",
            "robot", "robotics", "computer", "software", "technology",
            "algorithm", "chip", "semiconductor", "quantum", "cybersecurity",
            "automation", "invention", "device", "digital",
            "computing", "supercomputing", "data center", "data centre"],
        "queries": ["artificial intelligence breakthrough research",
            "new technology invention robotics computing"],
        "retry_queries": ["AI research technology latest discovery",
            "robotics computing technology scientific study"]
    },
    "HISTORY": {
        "anchors": ["archaeology", "archaeologist", "archaeological",
            "ancient", "historical", "history", "civilization",
            "civilisation", "artifact", "artefact", "excavation", "ruins",
            "empire", "medieval", "roman", "egyptian", "viking", "tomb",
            "inscription", "prehistoric", "manuscript", "archaeological site",
            "excavated", "excavation site"],
        "queries": ["archaeological discovery ancient civilization",
            "historical discovery new evidence ancient site",
            "archaeologists excavation newly discovered tomb inscription 2026",
            "ancient artifact temple burial site excavation discovery"],
        "retry_queries": ["archaeologists discover ancient site",
            "new archaeological discovery history",
            "museum university archaeology excavation announcement"]
    },
    "GHOST_AND_PARANORMAL": {
        "anchors": ["paranormal", "haunted", "haunting", "ghost",
            "apparition", "poltergeist", "supernatural",
            "reported encounter", "ghost investigation",
            "unexplained activity", "reported haunting", "ghost hunters",
            "paranormal investigation"],
        "queries": ["paranormal investigation reported haunting",
            "haunted place documented ghost encounter"],
        "retry_queries": ["paranormal investigation reported haunting",
            "historical ghost story investigation"]
    },
    "SCIENCE_AND_SPACE": {
        "anchors": ["nasa", "esa", "astronomy", "astronomer", "space",
            "planet", "star", "galaxy", "universe", "telescope",
            "scientific", "science", "researcher", "scientist", "study",
            "discovery", "physics", "biology", "chemistry", "fossil",
            "climate", "research paper", "scientific journal",
            "peer reviewed", "peer-reviewed", "observatory", "space agency"],
        "queries": ["new space discovery NASA astronomy research",
            "scientific discovery published research study"],
        "retry_queries": ["new astronomy research discovery",
            "scientists publish scientific discovery"]
    },
    "NATURE_AND_ANIMALS": {
        "anchors": ["wildlife", "animal", "animals", "species", "mammal",
            "bird", "reptile", "marine", "ocean", "forest", "ecosystem",
            "conservation", "endangered", "rare species", "habitat",
            "zoologist", "biologist", "nature", "migration", "behavior",
            "behaviour", "bandicoot", "panda", "whale", "dolphin",
            "wild population", "new species", "species discovery"],
        "queries": ["rare animal wildlife discovery research",
            "unusual animal behavior scientific study",
            "endangered species conservation new research population study",
            "rare wildlife sighting documented research 2026"],
        "retry_queries": ["wildlife research new animal discovery",
            "rare species animal scientific study",
            "newly documented animal behavior conservation study"]
    },
    "MYSTERIES": {
        "anchors": ["mystery", "mysterious", "unexplained", "unsolved",
            "unknown", "enigma", "investigation", "missing",
            "strange discovery", "unidentified", "puzzling", "evidence",
            "hidden", "secret", "mysterious object"],
        "queries": ["unexplained mystery strange discovery evidence",
            "mysterious event investigation new evidence"],
        "retry_queries": ["unsolved historical mystery new evidence",
            "mysterious discovery investigation evidence"]
    },
    "UNBELIEVABLE_REAL_STORIES": {
        "anchors": ["survived", "survival", "rescued", "rescue",
            "extraordinary", "remarkable", "miracle", "real story",
            "true story", "unexpected", "unlikely", "against all odds",
            "incredible", "stranded", "missing person", "reunited",
            "record", "human story", "rescued alive", "survived against",
            "survival story"],
        "queries": ["extraordinary true story survival real event",
            "remarkable human story unusual real event",
            "remarkable rescue survival story verified local news 2026",
            "unexpected human survival reunion rescue real incident"],
        "retry_queries": ["extraordinary real life survival story",
            "remarkable true story unusual discovery",
            "official documented rescue survival profile recent"]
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


def clean_text(value):
    value = html.unescape(str(value or ""))
    value = re.sub(r"<[^>]+>", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def normalize_text(value):
    value = clean_text(value).lower()
    value = re.sub(r"[^a-z0-9\s]", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def get_hostname(url):
    """Return the normalized hostname before publisher-domain filtering."""
    try:
        return (urlparse(url).hostname or "").lower().removeprefix("www.")
    except (TypeError, ValueError):
        return ""


def is_google_host(host):
    """Reject Google-owned redirect, image, and static-content hosts as publishers."""
    host = (host or "").lower().rstrip(".")
    google_roots = (
        "google.com", "googleusercontent.com", "gstatic.com", "googleapis.com",
        "googlevideo.com", "googlesyndication.com", "googleadservices.com",
        "googleusercontent.cn", "google.co"
    )
    return any(host == root or host.endswith("." + root) for root in google_roots) or bool(
        re.fullmatch(r"google\.[a-z.]+", host)
    )


def is_google_news_url(url):
    """Identify Google News redirect URLs directly from their hostname."""
    return get_hostname(url) == "news.google.com"


def get_domain(url):
    try:
        host = get_hostname(url)
        if not host or is_google_host(host):
            return "unknown"
        return host
    except Exception:
        return "unknown"


def parse_date(entry):
    parsed = entry.get("published_parsed") or entry.get("updated_parsed")
    if not parsed:
        return None
    try:
        return datetime.fromtimestamp(calendar.timegm(parsed), tz=timezone.utc)
    except Exception:
        return None


def get_publisher(entry, title):
    source = entry.get("source", {})
    name = clean_text(source.get("title", "")) if hasattr(source, "get") else ""
    source_url = clean_text(
        (source.get("href", "") or source.get("link", ""))
        if hasattr(source, "get") else ""
    )
    domain = get_domain(source_url)
    if name:
        return name, domain
    parts = title.rsplit(" - ", 1)
    if len(parts) == 2:
        return clean_text(parts[1]), "unknown"
    return "Publisher not identified", "unknown"


def _is_article_destination(candidate):
    """Accept plausible public article URLs, never Google infrastructure or media files."""
    try:
        parsed = urlparse(candidate)
        host = (parsed.hostname or "").lower()
        path = parsed.path.lower()
        if parsed.scheme not in {"http", "https"} or not host or is_google_host(host):
            return False
        if path.endswith((
            ".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg", ".ico",
            ".avif", ".woff", ".woff2", ".css", ".js", ".mp4", ".mp3"
        )):
            return False
        return True
    except (TypeError, ValueError):
        return False


def _publisher_urls_from_google_page(page_url, page_html):
    """Extract only plausible publisher article destinations from a Google wrapper."""
    candidates = []

    # Prefer canonical and Open Graph URL metadata. Do not treat og:image or
    # arbitrary image metadata as the publisher article destination.
    candidates.extend(html.unescape(value) for value in re.findall(
        r"""<link[^>]+rel=["']canonical["'][^>]+href=["']([^"']+)["']""",
        page_html, flags=re.IGNORECASE
    ))
    candidates.extend(html.unescape(value) for value in re.findall(
        r"""<meta[^>]+(?:property|name)=["'](?:og:url|twitter:url)["'][^>]+content=["']([^"']+)["']""",
        page_html, flags=re.IGNORECASE
    ))

    # Publisher URLs embedded in anchors or serialized page state.
    candidates.extend(html.unescape(value) for value in re.findall(
        r"""(?:href|url|canonicalUrl|originalUrl)["'\s:=]+(https?://[^"'\s<>]+)""",
        page_html, flags=re.IGNORECASE
    ))

    # Some Google News article IDs contain URL-safe base64 data. Decoded URLs
    # remain untrusted candidates and pass the same host/path validation.
    token = urlparse(page_url).path.rsplit("/", 1)[-1]
    token = re.sub(r"[^A-Za-z0-9_-]", "", token)
    for length in range(len(token), max(0, len(token) - 8), -1):
        try:
            fragment = token[:length]
            padded = fragment + ("=" * (-len(fragment) % 4))
            decoded = base64.urlsafe_b64decode(padded).decode("utf-8", errors="ignore")
        except Exception:
            continue
        candidates.extend(re.findall(r"""https?://[^\s\x00-\x1f"'<>]+""", decoded))

    for candidate in candidates:
        candidate = candidate.rstrip(".,);]")
        if _is_article_destination(candidate):
            return candidate, get_domain(candidate)
    return None, "unknown"


def resolve_article_url(url):
    """Resolve Google News links without mistaking Google CDN assets for publisher pages."""
    if not url or not is_google_news_url(url):
        return url, get_domain(url), False

    try:
        request = Request(
            url,
            headers={"User-Agent": "Mozilla/5.0 (compatible; KICKTALEStoryResearch/10.4)"}
        )
        with urlopen(request, timeout=URL_RESOLVE_TIMEOUT) as response:
            final_url = response.geturl()
            headers = getattr(response, "headers", {})
            content_type = headers.get("Content-Type", "") if hasattr(headers, "get") else ""
            media_type = content_type.split(";", 1)[0].strip().lower()

            # A redirect to an image/CDN or other non-HTML asset is not a
            # resolved publisher article, even if its hostname is external.
            if _is_article_destination(final_url) and media_type not in {
                "image/jpeg", "image/png", "image/webp", "image/gif",
                "image/svg+xml", "application/octet-stream", "video/mp4",
                "audio/mpeg"
            }:
                if media_type in {"text/html", "application/xhtml+xml"} or not media_type:
                    return final_url, get_domain(final_url), True

            reader = getattr(response, "read", None)
            page_html = reader(1_000_000).decode("utf-8", errors="ignore") if (
                callable(reader) and media_type in {"text/html", "application/xhtml+xml"}
            ) else ""

        if page_html:
            publisher_url, publisher_domain = _publisher_urls_from_google_page(
                final_url or url, page_html
            )
            if publisher_url:
                return publisher_url, publisher_domain, True

    except (URLError, HTTPError, TimeoutError, socket.timeout, ValueError) as error:
        print(f"Publisher URL resolution failed: {str(error)[:160]}")
    except Exception as error:
        print(f"Publisher URL resolution error: {str(error)[:160]}")

    return url, "unknown", False


CATEGORY_EXCLUSION_TERMS = {
    "MYSTERIES": [
        "celebrity", "singer", "actor", "actress", "pop star", "reality star",
        "boyfriend", "girlfriend", "dating", "relationship", "special man",
        "romance", "celebrity gossip"
    ],
    "NATURE_AND_ANIMALS": [
        "applications open", "funding opportunity", "grant applications",
        "apply now", "conservation fund for threatened wildlife"
    ]
}

EVERGREEN_LISTICLE_TERMS = [
    "best haunted hotels", "top haunted hotels", "haunted hotels in",
    "best of", "top 10", "top ten", "ultimate guide", "complete guide",
    "things to know", "places to visit"
]


def is_category_excluded(article, category_key):
    """Reject known category false positives and evergreen listicles."""
    text = normalize_text(article.get("title", "") + " " + article.get("summary", ""))
    if any(normalize_text(term) in text for term in CATEGORY_EXCLUSION_TERMS.get(category_key, [])):
        return True
    if category_key == "GHOST_AND_PARANORMAL":
        title = normalize_text(article.get("title", ""))
        if any(normalize_text(term) in title for term in EVERGREEN_LISTICLE_TERMS):
            return True
        if re.search(r"^\d+\s", title) and any(
            word in title for word in ("haunted", "ghost", "paranormal")
        ):
            return True
    return False


def is_promotional(article):
    """Reject entertainment marketing and retrospective packaging, not genuine reporting."""
    text = normalize_text(article.get("title", "") + " " + article.get("summary", ""))
    if any(normalize_text(term) in text for term in PROMOTION_TERMS):
        return True
    fiction_markers = ("film", "movie", "animated", "horror comedy", "zombie", "tv series")
    campaign_markers = ("hotline", "launches", "announces", "feature length", "teaser")
    return (
        any(normalize_text(term) in text for term in fiction_markers)
        and any(normalize_text(term) in text for term in campaign_markers)
    )


# Strong, category-specific signals. Generic words such as "study",
# "discovery", "scientist", "history" and "technology" are deliberately excluded.
CATEGORY_STRONG_SIGNALS = {
    "AI_AND_TECHNOLOGY": [
        "artificial intelligence", "machine learning", "robot", "robotics",
        "semiconductor", "quantum", "cybersecurity", "supercomputing",
        "data center", "data centre", "neural network", "large language model",
        "computer vision", "algorithm", "chip"
    ],
    "HISTORY": [
        "archaeology", "archaeologist", "archaeological", "ancient", "roman",
        "egyptian", "viking", "tomb", "inscription", "excavation",
        "prehistoric", "medieval", "manuscript", "civilization", "civilisation"
    ],
    "GHOST_AND_PARANORMAL": [
        "paranormal", "haunted", "haunting", "ghost", "apparition",
        "poltergeist", "supernatural", "ghost hunter", "ghost hunters"
    ],
    "SCIENCE_AND_SPACE": [
        "nasa", "esa", "astronomy", "astronomer", "planet", "star", "galaxy",
        "universe", "telescope", "physics", "biology", "chemistry", "fossil",
        "climate", "observatory", "space agency", "space telescope",
        "peer reviewed", "scientific journal"
    ],
    "NATURE_AND_ANIMALS": [
        "wildlife", "animal", "animals", "species", "mammal", "bird",
        "reptile", "whale", "dolphin", "panda", "bandicoot", "tiger",
        "sawfish", "flying fox", "endangered", "conservation", "habitat",
        "ecosystem", "migration"
    ],
    "MYSTERIES": [
        "mystery", "mysterious", "unexplained", "unsolved", "unidentified",
        "enigma", "missing person", "cold case", "unknown fate",
        "strange disappearance", "hidden identity"
    ],
    "UNBELIEVABLE_REAL_STORIES": [
        "survived", "survival", "rescued", "rescue", "against all odds",
        "miracle", "stranded", "reunited", "missing person",
        "second chance", "life saving", "survival story"
    ]
}


def _signal_matches(text, signals):
    """Return distinct meaningful signals found as complete words/phrases."""
    normalized = normalize_text(text)
    matches = set()
    for signal in signals:
        phrase = normalize_text(signal)
        if phrase and re.search(r"\b" + re.escape(phrase) + r"\b", normalized):
            matches.add(phrase)
    return matches


def category_relevance(article, category_key):
    """Require one strong title signal or two strong summary signals."""
    signals = CATEGORY_STRONG_SIGNALS[category_key]
    title_matches = _signal_matches(article.get("title", ""), signals)
    if title_matches:
        return True
    summary_matches = _signal_matches(article.get("summary", ""), signals)
    return len(summary_matches) >= 2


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
                "direct_url": None,
                "url_resolution_status": "not_attempted",
                "published": published.isoformat(),
                "summary": clean_text(entry.get("summary", ""))[:900],
                "source": publisher,
                "source_domain": publisher_domain,
                "related_categories": [category_key]
            }

            if (is_promotional(article) or is_category_excluded(article, category_key)
                    or not category_relevance(article, category_key)):
                continue
            articles.append(article)

    except Exception as error:
        print(f"RSS error for {category_key}: {error}")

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
        print(f"Retrying RSS searches for {category_key}")
        add_results(category["retry_queries"])

    articles.sort(key=lambda item: item["published"], reverse=True)
    return articles[:limit]


def collect_all_categories(limit, days_back):
    all_articles = []
    for category_key in CATEGORIES:
        try:
            results = collect_category_articles(category_key, limit, days_back)
            all_articles.extend(results)
            print(f"{category_key}: {len(results)} relevant articles")
        except Exception as error:
            print(f"Collection error {category_key}: {error}")
    print(f"Total articles collected: {len(all_articles)}")
    return all_articles


def remove_cross_category_duplicate_articles(articles):
    """Deduplicate repeated coverage while retaining every category fit."""
    unique = []
    for article in articles:
        title = normalize_text(article.get("title", ""))
        duplicate_of = None
        for old in unique:
            old_title = normalize_text(old.get("title", ""))
            same_url = article.get("url") == old.get("url")
            similar_title = (
                title and old_title
                and SequenceMatcher(None, title, old_title).ratio() >= 0.90
            )
            if same_url or similar_title:
                duplicate_of = old
                break
        if duplicate_of is None:
            article["related_categories"] = list(dict.fromkeys(
                article.get("related_categories", [article.get("category")])
            ))
            unique.append(article)
        else:
            categories = duplicate_of.setdefault(
                "related_categories", [duplicate_of.get("category")]
            )
            for category in article.get("related_categories", [article.get("category")]):
                if category and category not in categories:
                    categories.append(category)
    return unique


def parse_json_response(content):
    if isinstance(content, dict):
        return content
    if not isinstance(content, str) or not content.strip():
        raise ValueError("AI returned an empty response.")
    content = content.strip()
    content = re.sub(r"^```(?:json)?\s*", "", content, flags=re.IGNORECASE)
    content = re.sub(r"\s*```$", "", content)
    parsed = json.loads(content)
    if not isinstance(parsed, dict):
        raise ValueError("AI response is not a JSON object.")
    return parsed


def build_prompts(category, articles):
    system_prompt = """
You are KICKTALE's careful story discovery analyst.
Find up to TWO specific, credible storytelling opportunities from the supplied items.

Strict rules:
- Use only supplied article information. Do not browse or invent facts.
- A recent article date does NOT prove the underlying event is recent.
- Identify the event date only if explicitly stated in the supplied title/summary.
- If the original event/discovery date is not explicit, set original_event_date to null.
- Distinguish a new discovery from a newly published article about an old discovery.
- Reject movie/TV/documentary promotions, fictional-film campaigns, entertainment announcements,
  ads, generic roundups, anniversary retrospectives, and unrelated stories.
- Treat repeated coverage of one event or promotional campaign as one story, not multiple candidates.
- Do not mistake repeated press-release coverage for independent evidence.
- Paranormal reports are claims, not proof of paranormal activity.
- Do not claim independent verification.
- Prefer primary research, official institutions, and identifiable publishers.
- One candidate must describe one specific event. Do not split one event into candidates.
- Use only supplied article numbers and include only articles supporting the same event.
- An editorial score is not a virality prediction.
- Return an empty candidates array if no story qualifies.

Return one valid JSON object only:
{
 "candidates": [{
  "topic": "Specific story topic",
  "suggested_title": "Video title",
  "story_summary": "What happened, without unsupported details",
  "why_people_may_care": "Audience interest",
  "hook": "Opening hook",
  "unique_angle": "Storytelling angle",
  "trend_keyword": "Short search phrase",
  "source_article_numbers": [1, 2],
  "original_event_date": null,
  "event_date_basis": "explicit_in_supplied_text or unknown",
  "supported_claims": ["Supported claim"],
  "claims_to_verify": ["Claim requiring checking"],
  "evidence_quality": "Strong, Moderate, or Weak",
  "editorial_potential_score": 75,
  "editorial_reason": "Reason for score"
 }]
}
Return no more than TWO candidates. Keep fields concise. JSON only.
"""
    user_prompt = (
        f"Assigned category: {category}\n"
        f"Articles: {json.dumps(articles, ensure_ascii=False)}"
    )
    return system_prompt, user_prompt



class GroqRateLimitStop(Exception):
    """A rate limit that should be reported instead of retried blindly."""

    def __init__(self, message, metadata=None):
        super().__init__(message)
        self.metadata = metadata or {}


def _header_value(headers, name):
    if not headers:
        return None
    try:
        value = headers.get(name)
        if value is None:
            value = headers.get(name.lower())
        return str(value).strip() if value is not None else None
    except Exception:
        return None


def parse_groq_duration(value):
    """Parse Groq reset values such as '7.66s', '2m59.56s', or '1h2m3s'."""
    if value is None:
        return None
    raw = str(value).strip().lower()
    try:
        return max(0.0, float(raw))
    except (TypeError, ValueError):
        pass
    matches = re.findall(r"([0-9]+(?:\.[0-9]+)?)(h|m|s)", raw)
    if not matches:
        return None
    total = 0.0
    for amount, unit in matches:
        multiplier = {"h": 3600, "m": 60, "s": 1}[unit]
        total += float(amount) * multiplier
    return total


def extract_groq_rate_limit_headers(error):
    """Extract documented rate-limit headers from a Groq SDK exception."""
    response = getattr(error, "response", None)
    headers = getattr(response, "headers", None) or getattr(error, "headers", None)
    names = (
        "retry-after",
        "x-ratelimit-limit-requests",
        "x-ratelimit-limit-tokens",
        "x-ratelimit-remaining-requests",
        "x-ratelimit-remaining-tokens",
        "x-ratelimit-reset-requests",
        "x-ratelimit-reset-tokens",
    )
    result = {name: _header_value(headers, name) for name in names}
    return {key: value for key, value in result.items() if value is not None}


def groq_rate_limit_wait_seconds(metadata, fallback_seconds):
    """Choose the provider's retry delay, preferring Retry-After then token reset."""
    retry_after = parse_groq_duration(metadata.get("retry-after"))
    if retry_after is not None:
        return max(1.0, retry_after)
    try:
        tokens_remaining = int(metadata.get("x-ratelimit-remaining-tokens", "-1"))
    except (TypeError, ValueError):
        tokens_remaining = -1
    if tokens_remaining == 0:
        token_reset = parse_groq_duration(metadata.get("x-ratelimit-reset-tokens"))
        if token_reset is not None:
            return max(1.0, token_reset)
    return float(fallback_seconds)


def groq_token_budget_wait_seconds(metadata, prompt_characters, max_output_tokens):
    """Estimate whether the last reported TPM allowance can cover the next call."""
    try:
        remaining = int(metadata.get("x-ratelimit-remaining-tokens", "-1"))
    except (TypeError, ValueError):
        remaining = -1
    if remaining < 0:
        return None
    estimated_prompt_tokens = math.ceil(max(0, prompt_characters) / 4)
    estimated_completion_reserve = max(0, max_output_tokens)
    estimated_request_tokens = estimated_prompt_tokens + estimated_completion_reserve
    if remaining >= estimated_request_tokens:
        return 0.0
    return parse_groq_duration(metadata.get("x-ratelimit-reset-tokens"))


def _log_groq_rate_limit_headers(headers):
    """Log quota telemetry only; never log request payloads or credentials."""
    if not headers:
        return
    GROQ_RATE_LIMIT_STATE.headers = dict(headers)
    safe = {
        key: headers[key] for key in (
            "x-ratelimit-remaining-requests",
            "x-ratelimit-limit-requests",
            "x-ratelimit-reset-requests",
            "x-ratelimit-remaining-tokens",
            "x-ratelimit-limit-tokens",
            "x-ratelimit-reset-tokens",
        ) if key in headers
    }
    if safe:
        print(f"Groq rate-limit telemetry: {json.dumps(safe, sort_keys=True)}")


def request_ai_analysis(client, system_prompt, user_prompt):
    """Request valid JSON, recovering from truncation and Groq JSON-mode validation errors."""
    rate_limit_retries = 0
    token_budget = AI_MAX_TOKENS
    retry_token_budget = False
    json_mode = True
    json_mode_fallback_used = False

    while True:
        try:
            request_args = {
                "model": GROQ_MODEL,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                "temperature": 0.1,
                "max_tokens": token_budget
            }
            if json_mode:
                request_args["response_format"] = {"type": "json_object"}

            if rate_limit_retries == 0 and not retry_token_budget and json_mode:
                time.sleep(REQUEST_DELAY_SECONDS)

            # Use the last successful response's TPM headers to avoid knowingly
            # sending a request larger than the remaining minute allowance.
            last_headers = getattr(GROQ_RATE_LIMIT_STATE, "headers", {})
            token_wait = groq_token_budget_wait_seconds(
                last_headers,
                len(system_prompt) + len(user_prompt),
                token_budget
            )
            if token_wait and token_wait > 0:
                if token_wait > MAX_GROQ_RATE_LIMIT_WAIT_SECONDS:
                    raise GroqRateLimitStop(
                        "The remaining Groq token allowance is too low and its reset is beyond the safe request wait. Retry after the token reset.",
                        last_headers
                    )
                print(f"Groq token budget low. Waiting {token_wait:.1f}s for TPM reset.")
                time.sleep(token_wait + 0.5)

            completion_api = client.chat.completions
            raw_api = getattr(completion_api, "with_raw_response", None)
            # unittest.mock dynamically fabricates attributes; preserve the
            # normal client path for existing mocks and lightweight test doubles.
            is_mock_raw_api = type(raw_api).__module__.startswith("unittest.mock") if raw_api is not None else False
            if raw_api is not None and not is_mock_raw_api and hasattr(raw_api, "create"):
                raw_response = raw_api.create(**request_args)
                response_headers = getattr(raw_response, "headers", None)
                if response_headers:
                    telemetry = {
                        name: _header_value(response_headers, name)
                        for name in (
                            "x-ratelimit-limit-requests",
                            "x-ratelimit-limit-tokens",
                            "x-ratelimit-remaining-requests",
                            "x-ratelimit-remaining-tokens",
                            "x-ratelimit-reset-requests",
                            "x-ratelimit-reset-tokens",
                        )
                    }
                    _log_groq_rate_limit_headers({
                        key: value for key, value in telemetry.items() if value is not None
                    })
                response = raw_response.parse()
            else:
                response = completion_api.create(**request_args)
            choice = response.choices[0]
            content = choice.message.content or ""
            print(f"Groq finish_reason={choice.finish_reason}")

            if choice.finish_reason == "length":
                if not retry_token_budget:
                    retry_token_budget = True
                    token_budget = AI_RETRY_MAX_TOKENS
                    print(
                        "Groq response was truncated. Retrying once with "
                        f"{AI_RETRY_MAX_TOKENS} output tokens."
                    )
                    continue
                raise ValueError("Groq response remained truncated after the larger-token retry.")

            try:
                return parse_json_response(content)
            except (ValueError, json.JSONDecodeError):
                if json_mode and not json_mode_fallback_used:
                    json_mode = False
                    json_mode_fallback_used = True
                    token_budget = AI_RETRY_MAX_TOKENS
                    print("Groq JSON-mode output was invalid. Retrying without response_format.")
                    continue
                raise

        except RateLimitError as error:
            metadata = extract_groq_rate_limit_headers(error)
            if metadata:
                GROQ_RATE_LIMIT_STATE.headers = dict(metadata)
            try:
                requests_remaining = int(metadata.get("x-ratelimit-remaining-requests", "-1"))
            except (TypeError, ValueError):
                requests_remaining = -1

            if requests_remaining == 0:
                raise GroqRateLimitStop(
                    "Groq daily request limit is exhausted. Wait for the request quota reset before running research again.",
                    metadata
                ) from error

            if rate_limit_retries >= MAX_RATE_LIMIT_RETRIES:
                raise GroqRateLimitStop(
                    "Groq continued returning rate limits after the configured retries. Check the quota details and retry after the reset.",
                    metadata
                ) from error

            fallback_wait = 20 * (2 ** rate_limit_retries)
            wait_seconds = groq_rate_limit_wait_seconds(metadata, fallback_wait)
            if wait_seconds > MAX_GROQ_RATE_LIMIT_WAIT_SECONDS:
                raise GroqRateLimitStop(
                    "Groq requested a long rate-limit wait. KICKTALE stopped instead of keeping the research request open; retry after the reported reset.",
                    metadata
                ) from error

            rate_limit_retries += 1
            print(
                f"Groq rate limit. Waiting {wait_seconds:.1f}s before retry "
                f"{rate_limit_retries}/{MAX_RATE_LIMIT_RETRIES}. "
                f"Quota headers: {json.dumps(metadata, sort_keys=True)}"
            )
            time.sleep(wait_seconds)

        except Exception as error:
            error_text = str(error).lower()
            if (
                "json_validate_failed" in error_text
                and json_mode
                and not json_mode_fallback_used
            ):
                json_mode = False
                json_mode_fallback_used = True
                token_budget = AI_RETRY_MAX_TOKENS
                print("Groq rejected JSON mode. Retrying once without response_format.")
                continue
            raise

def candidate_matches_article(candidate, article):
    """Check that a cited article actually concerns the candidate event."""
    candidate_text = " ".join([
        clean_text(candidate.get("topic", "")),
        clean_text(candidate.get("suggested_title", "")),
        clean_text(candidate.get("trend_keyword", ""))
    ])
    article_text = clean_text(article.get("title", "")) + " " + clean_text(article.get("summary", ""))
    candidate_tokens = _relevance_tokens(candidate_text)
    article_tokens = _relevance_tokens(article_text)
    shared = candidate_tokens.intersection(article_tokens)
    overlap = len(shared) / max(1, min(len(candidate_tokens), len(article_tokens)))
    phrase_similarity = SequenceMatcher(
        None, normalize_text(candidate_text), normalize_text(article_text)
    ).ratio()
    return (len(shared) >= 2 and overlap >= 0.18) or phrase_similarity >= 0.42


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
            "publisher": article["source"][:80],
            "publisher_domain": article["source_domain"][:80],
            "published": article["published"],
            "summary": article.get("summary", "")[:MAX_SUMMARY_LENGTH]
        })

    system_prompt, user_prompt = build_prompts(category["name"], compact_material)
    parsed = request_ai_analysis(client, system_prompt, user_prompt)
    raw_candidates = parsed.get("candidates", [])
    if not isinstance(raw_candidates, list):
        return []

    accepted, seen_topics = [], []
    for candidate in raw_candidates[:MAX_CANDIDATES_PER_CATEGORY]:
        if not isinstance(candidate, dict):
            continue
        topic = clean_text(candidate.get("topic", ""))
        if len(topic) < 12:
            continue
        if any(SequenceMatcher(None, topic.lower(), old.lower()).ratio() >= 0.85 for old in seen_topics):
            continue

        numbers = candidate.get("source_article_numbers", [])
        if not isinstance(numbers, list):
            continue
        valid_numbers = list(dict.fromkeys(
            number for number in numbers
            if isinstance(number, int) and not isinstance(number, bool)
            and 1 <= number <= len(selected_articles)
        ))
        if not valid_numbers:
            continue

        # The model may cite articles from the same category that describe
        # different events. Keep only articles with meaningful event overlap.
        candidate["topic"] = topic
        matched_numbers = [
            number for number in valid_numbers
            if candidate_matches_article(candidate, selected_articles[number - 1])
        ]
        if not matched_numbers:
            print(f"Rejected candidate with no event-matching source articles: {topic[:100]}")
            continue
        valid_numbers = matched_numbers

        candidate["topic"] = topic
        candidate["category"] = category_key
        candidate["category_name"] = category["name"]
        candidate["source_article_numbers"] = valid_numbers
        candidate["also_relevant_categories"] = sorted({
            related_category
            for number in valid_numbers
            for related_category in selected_articles[number - 1].get("related_categories", [])
            if related_category and related_category != category_key
        })

        try:
            score = float(candidate.get("editorial_potential_score", 50))
        except (TypeError, ValueError):
            score = 50
        candidate["editorial_potential_score"] = max(0, min(100, score))

        evidence = clean_text(candidate.get("evidence_quality", "Weak")).capitalize()
        candidate["evidence_quality"] = evidence if evidence in ("Strong", "Moderate", "Weak") else "Weak"

        event_date = candidate.get("original_event_date")
        if event_date:
            try:
                parsed_event_date = datetime.fromisoformat(
                    str(event_date).replace("Z", "+00:00")
                )
                # Do not trust an AI-generated date unless its exact ISO date
                # is present in the supplied article title/summary text.
                supplied_text = " ".join(
                    normalize_text(
                        selected_articles[number - 1].get("title", "") + " " +
                        selected_articles[number - 1].get("summary", "")
                    )
                    for number in valid_numbers
                )
                # normalize_text removes punctuation, so compare against raw supplied
                # text instead. Accept only the exact ISO date, never an inferred date.
                raw_supplied_text = " ".join(
                    clean_text(
                        selected_articles[number - 1].get("title", "") + " " +
                        selected_articles[number - 1].get("summary", "")
                    )
                    for number in valid_numbers
                )
                exact_iso_date = parsed_event_date.date().isoformat()
                iso_date_present = exact_iso_date in raw_supplied_text
                if not iso_date_present:
                    event_date = None
            except (ValueError, TypeError):
                event_date = None
        candidate["original_event_date"] = event_date
        candidate["event_date_basis"] = (
            "exact_iso_date_found_in_supplied_text" if event_date else "unknown"
        )

        candidate["_related_articles"] = [
            selected_articles[number - 1] for number in valid_numbers
        ]
        accepted.append(candidate)
        seen_topics.append(topic)
    return accepted


def discover_story_candidates(client, articles):
    candidates = []
    for category_key in CATEGORIES:
        category_articles = [a for a in articles if a["category"] == category_key]
        if not category_articles:
            print(f"No relevant articles: {category_key}")
            continue
        try:
            print(f"Analyzing: {category_key}")
            results = analyze_one_category(client, category_key, category_articles)
            candidates.extend(results)
            print(f"{category_key}: {len(results)} candidate(s)")
        except (RateLimitError, GroqRateLimitStop):
            raise
        except Exception as error:
            print(f"Analysis failed for {category_key}: {error}")
    return candidates


YOUTUBE_STOP_WORDS = {
    "the", "a", "an", "in", "on", "of", "to", "and", "for", "with",
    "from", "how", "why", "new", "discovery", "mystery", "story",
    "study", "research", "scientist", "scientists", "reveals", "report",
    "reports", "found", "finds", "announces", "could", "may", "says",
    "according", "first", "latest", "after", "during", "about", "this",
    "that", "their", "they", "into", "over", "under", "what", "when",
    "where", "who", "was", "were", "are", "has", "have", "had", "its",
    "years", "year", "days", "day", "video", "videos", "news", "official"
}

YOUTUBE_NOISE_TERMS = {
    "minecraft", "gameplay", "gaming", "maizen", "cartoon", "animation",
    "animated", "toy", "toys", "prank", "compilation"
}


def _relevance_tokens(text):
    normalized = normalize_text(text)
    return {
        word for word in normalized.split()
        if len(word) > 2 and word not in YOUTUBE_STOP_WORDS
    }


YOUTUBE_GENERIC_TOPIC_TOKENS = {
    "jail", "prison", "haunted", "ghost", "history", "historical",
    "tour", "tours", "investigation", "investigator", "hunters",
    "discovery", "found", "new", "story", "mystery", "mysterious",
    "animal", "animals", "wildlife", "species", "scientist", "scientists",
    "research", "study", "planet", "space", "ancient", "roman", "egyptian"
}


def youtube_video_relevance(candidate, video_title):
    """Return a 0-100 title relevance score, or 0 for unrelated search noise."""
    candidate_text = " ".join([
        clean_text(candidate.get("topic", "")),
        clean_text(candidate.get("trend_keyword", ""))
    ])
    candidate_tokens = _relevance_tokens(candidate_text)
    if len(candidate_tokens) < 2:
        candidate_tokens = _relevance_tokens(
            candidate_text + " " + candidate.get("suggested_title", "")
        )
    video_tokens = _relevance_tokens(video_title)
    if not candidate_tokens or not video_tokens:
        return 0

    shared = candidate_tokens.intersection(video_tokens)
    overlap = len(shared) / max(1, min(len(candidate_tokens), len(video_tokens)))
    distinctive_shared = shared - YOUTUBE_GENERIC_TOPIC_TOKENS
    if len(shared) < 2 or overlap < 0.25 or not distinctive_shared:
        return 0

    # Require at least one story-specific term as well as generic category
    # overlap. This rejects, for example, Alcatraz videos for an Ebensburg jail.
    noise = YOUTUBE_NOISE_TERMS.intersection(video_tokens)
    if noise:
        return 0
    return round(min(100, overlap * 100), 1)


def robust_youtube_demand_score(views_per_day):
    """Use the median of relevant videos; require at least two matches."""
    values = sorted(
        float(value) for value in views_per_day
        if value is not None and float(value) >= 0
    )
    if len(values) < MIN_RELEVANT_YOUTUBE_VIDEOS:
        return 0.0, None
    middle = len(values) // 2
    median_value = (
        values[middle] if len(values) % 2
        else (values[middle - 1] + values[middle]) / 2
    )
    score = min(100, max(0, (math.log10(median_value + 1) / 5) * 100))
    return round(score, 2), round(median_value, 1)


def _candidate_tokens(candidate):
    text = normalize_text(candidate.get("topic", "") + " " + candidate.get("suggested_title", ""))
    return {word for word in text.split() if len(word) > 2 and word not in YOUTUBE_STOP_WORDS}


def _candidate_trigrams(candidate):
    text = normalize_text(candidate.get("topic", "") + " " + candidate.get("suggested_title", ""))
    stop = {
        "the", "a", "an", "in", "on", "of", "to", "and", "for", "with",
        "from", "how", "why", "new", "discovery", "mystery", "story",
        "study", "research", "scientist", "scientists", "reveals", "report",
        "reports", "found", "finds", "announces", "could", "may", "says",
        "according", "first", "latest", "after", "during", "about"
    }
    words = [word for word in text.split() if word not in stop]
    return {tuple(words[index:index + 3]) for index in range(max(0, len(words) - 2))}


def _same_story_candidate(left, right):
    left_tokens = _candidate_tokens(left)
    right_tokens = _candidate_tokens(right)
    if not left_tokens or not right_tokens:
        return False

    # Compare only meaningful topic terms; generic news phrasing must not
    # make unrelated stories look similar.
    lt = " ".join(word for word in normalize_text(
        left.get("topic", "") + " " + left.get("suggested_title", "")
    ).split() if word in left_tokens)
    rt = " ".join(word for word in normalize_text(
        right.get("topic", "") + " " + right.get("suggested_title", "")
    ).split() if word in right_tokens)
    if lt and rt and SequenceMatcher(None, lt, rt).ratio() >= 0.72:
        return True

    # Require a shared three-word phrase after generic terms are removed.
    if _candidate_trigrams(left).intersection(_candidate_trigrams(right)):
        return True

    shared = left_tokens.intersection(right_tokens)
    smaller = min(len(left_tokens), len(right_tokens))
    return smaller >= 3 and len(shared) >= 3 and len(shared) / smaller >= 0.50


def remove_duplicate_candidates(candidates):
    """Merge same-event candidates across categories and retain their source evidence."""
    unique = []
    for candidate in candidates:
        matched = None
        urls = {x.get("url") for x in candidate.get("_related_articles", []) if x.get("url")}
        for old in unique:
            old_urls = {x.get("url") for x in old.get("_related_articles", []) if x.get("url")}
            if _same_story_candidate(candidate, old) or urls.intersection(old_urls):
                matched = old
                break
        if matched is None:
            candidate["also_relevant_categories"] = list(dict.fromkeys(candidate.get("also_relevant_categories", [])))
            unique.append(candidate)
            continue
        merged = matched.setdefault("_related_articles", [])
        known = {x.get("url") for x in merged}
        for article in candidate.get("_related_articles", []):
            if article.get("url") not in known:
                merged.append(article)
                known.add(article.get("url"))
        categories = set(matched.get("also_relevant_categories", []))
        for category in [candidate.get("category")] + candidate.get("also_relevant_categories", []):
            if category and category != matched.get("category"):
                categories.add(category)
        matched["also_relevant_categories"] = sorted(categories)
        for field in ("supported_claims", "claims_to_verify"):
            values = matched.setdefault(field, [])
            for value in candidate.get(field, []):
                if value not in values:
                    values.append(value)
    return unique


def resolve_candidate_sources(candidates):
    """Resolve source links only for candidate evidence, limiting network overhead."""
    cache = {}
    for candidate in candidates:
        for article in candidate.get("_related_articles", []):
            original_url = article.get("url", "")
            if original_url in cache:
                direct_url, domain, resolved = cache[original_url]
            else:
                direct_url, domain, resolved = resolve_article_url(original_url)
                cache[original_url] = (direct_url, domain, resolved)

            article["direct_url"] = direct_url if resolved else None
            if resolved:
                article["url_resolution_status"] = "resolved"
            elif is_google_news_url(original_url):
                article["url_resolution_status"] = "unresolved_google_news_redirect"
            else:
                article["url_resolution_status"] = "already_direct"
            if resolved and domain != "unknown":
                article["source_domain"] = domain


def verify_candidate_sources(candidates, groq_client):
    """Inspect independent publisher pages for the strongest candidates."""
    selected = sorted(
        candidates,
        key=lambda item: float(item.get("editorial_potential_score", 0) or 0),
        reverse=True
    )[:YOUTUBE_RESEARCH_MAX_CANDIDATES]
    selected_ids = {id(item) for item in selected}
    for candidate in candidates:
        if id(candidate) not in selected_ids:
            candidate["independent_verification"] = {
                "status": "not_attempted_quota_limit",
                "sources_inspected": 0,
                "distinct_publishers": 0,
                "primary_sources": [],
                "sources": [],
                "claim_results": [],
                "evidence_facts": [],
                "source_collection_diagnostics": {
                    "candidate_source_count": len(candidate.get("_related_articles", []) or []),
                    "candidate_sources_attempted": 0,
                    "search_queries": [],
                    "search_results_found": 0,
                    "supplemental_sources_attempted": 0,
                    "sources_inspected": 0,
                    "rejection_counts": {},
                    "source_attempts": [],
                    "diagnostic_note": "Independent verification was not attempted because this candidate was outside the six-story verification sample."
                },
                "original_event_date": None,
                "event_date_status": "not_established",
                "note": "Candidate was outside the six-story verification sample."
            }
            continue
        try:
            result = verify_story_candidate(
                candidate,
                groq_client,
                resolve_article_url,
                ai_requester=request_ai_analysis,
                rate_limit_exception_types=(GroqRateLimitStop,)
            )
            candidate["independent_verification"] = result
            verified_date = result.get("original_event_date")
            if verified_date:
                candidate["original_event_date"] = verified_date
                candidate["event_date_basis"] = "independently_inspected_article_quote"
                candidate["event_date_evidence"] = {
                    "quote": result.get("event_date_quote"),
                    "source_url": result.get("event_date_source_url")
                }
        except (RateLimitError, GroqRateLimitStop):
            raise
        except Exception as error:
            print(f"Independent verification failed for {candidate.get('topic', '')[:80]}: {type(error).__name__}")
            candidate["independent_verification"] = {
                "status": "verification_unavailable",
                "sources_inspected": 0,
                "distinct_publishers": 0,
                "primary_sources": [],
                "sources": [],
                "claim_results": [],
                "evidence_facts": [],
                "source_collection_diagnostics": {
                    "candidate_source_count": len(candidate.get("_related_articles", []) or []),
                    "candidate_sources_attempted": 0,
                    "search_queries": [],
                    "search_results_found": 0,
                    "supplemental_sources_attempted": 0,
                    "sources_inspected": 0,
                    "rejection_counts": {"verification_exception": 1},
                    "source_attempts": [],
                    "diagnostic_note": f"Verification stopped unexpectedly ({type(error).__name__})."
                },
                "original_event_date": None,
                "event_date_status": "not_established",
                "note": "Independent verification could not be completed."
            }


def _youtube_api_get(endpoint, params, api_key):
    """Call a YouTube Data API v3 endpoint without exposing the API key in logs."""
    query = dict(params)
    query["key"] = api_key
    url = f"https://www.googleapis.com/youtube/v3/{endpoint}?{urlencode(query)}"
    request = Request(url, headers={"User-Agent": "KICKTALEResearch/10.1"})
    with urlopen(request, timeout=12) as response:
        return json.loads(response.read().decode("utf-8"))


def get_youtube_demand_data(candidates):
    """Measure recent YouTube video coverage and views; never treat it as search volume."""
    api_key = os.getenv("YOUTUBE_API_KEY", "").strip()
    results = {}
    diagnostics = {
        "attempted_topics": 0,
        "successful_topics": 0,
        "empty_results": 0,
        "failed_topics": 0,
        "relevant_videos_kept": 0,
        "irrelevant_videos_excluded": 0,
        "topics_below_minimum_relevance": 0,
        "sample_limit": YOUTUBE_RESEARCH_MAX_CANDIDATES,
        "lookback_days": YOUTUBE_LOOKBACK_DAYS,
        "errors": []
    }
    if not api_key:
        return {
            "available": False,
            "status": "api_key_not_configured",
            "provider": "YouTube Data API v3",
            "diagnostics": diagnostics,
            "results": results,
            "note": "Set YOUTUBE_API_KEY in the hosting environment to enable YouTube demand research."
        }

    cutoff = (datetime.now(timezone.utc) - timedelta(days=YOUTUBE_LOOKBACK_DAYS))
    published_after = cutoff.isoformat(timespec="seconds").replace("+00:00", "Z")
    # Keep API quota predictable: only research the strongest editorial candidates per run.
    selected = sorted(
        candidates,
        key=lambda item: float(item.get("editorial_potential_score", 0) or 0),
        reverse=True
    )[:YOUTUBE_RESEARCH_MAX_CANDIDATES]

    for candidate in selected:
        keyword = clean_text(candidate.get("trend_keyword") or candidate.get("topic", ""))[:90]
        if not keyword:
            continue
        diagnostics["attempted_topics"] += 1
        key = candidate["category"] + ":" + candidate["topic"]
        try:
            search_data = _youtube_api_get("search", {
                "part": "snippet",
                "q": keyword,
                "type": "video",
                "order": "viewCount",
                "publishedAfter": published_after,
                "maxResults": 10,
                "safeSearch": "moderate"
            }, api_key)
            video_ids = [
                item.get("id", {}).get("videoId")
                for item in search_data.get("items", [])
                if item.get("id", {}).get("videoId")
            ]
            if not video_ids:
                diagnostics["empty_results"] += 1
                results[key] = {
                    "available": True,
                    "keyword": keyword,
                    "sampled_video_count": 0,
                    "videos": [],
                    "demand_score": 0,
                    "status": "no_recent_matching_videos",
                    "lookback_days": YOUTUBE_LOOKBACK_DAYS
                }
                diagnostics["successful_topics"] += 1
                continue

            video_data = _youtube_api_get("videos", {
                "part": "snippet,statistics",
                "id": ",".join(video_ids),
                "maxResults": 10
            }, api_key)
            videos = []
            views_per_day = []
            for item in video_data.get("items", []):
                snippet = item.get("snippet", {})
                stats = item.get("statistics", {})
                try:
                    views = int(stats.get("viewCount", 0))
                except (TypeError, ValueError):
                    views = 0
                try:
                    likes = int(stats["likeCount"]) if "likeCount" in stats else None
                except (TypeError, ValueError):
                    likes = None
                try:
                    comments = int(stats["commentCount"]) if "commentCount" in stats else None
                except (TypeError, ValueError):
                    comments = None
                engagement_rate = (
                    ((likes or 0) + (comments or 0)) / views * 100
                    if views > 0 and (likes is not None or comments is not None)
                    else None
                )
                published_text = snippet.get("publishedAt")
                age_days = None
                daily_proxy = None
                if published_text:
                    try:
                        published = datetime.fromisoformat(published_text.replace("Z", "+00:00"))
                        age_days = max(1 / 24, (datetime.now(timezone.utc) - published).total_seconds() / 86400)
                        daily_proxy = views / age_days
                        views_per_day.append(daily_proxy)
                    except (TypeError, ValueError):
                        pass
                videos.append({
                    "video_id": item.get("id"),
                    "title": clean_text(snippet.get("title", "")),
                    "channel_title": clean_text(snippet.get("channelTitle", "")),
                    "published_at": published_text,
                    "view_count": views,
                    "like_count": likes,
                    "comment_count": comments,
                    "engagement_rate_pct": round(engagement_rate, 3) if engagement_rate is not None else None,
                    "age_days": round(age_days, 2) if age_days is not None else None,
                    "views_per_day_proxy": round(daily_proxy, 1) if daily_proxy is not None else None,
                    "url": f"https://www.youtube.com/watch?v={item.get('id')}"
                })

            raw_video_count = len(videos)
            relevant_videos = []
            for video in videos:
                relevance = youtube_video_relevance(candidate, video["title"])
                if relevance > 0:
                    video["relevance_score"] = relevance
                    relevant_videos.append(video)
            relevant_videos.sort(key=lambda item: item["view_count"], reverse=True)
            relevant_daily = [
                video["views_per_day_proxy"] for video in relevant_videos
                if video.get("views_per_day_proxy") is not None
            ]
            demand_score, median_daily = robust_youtube_demand_score(relevant_daily)
            avg_daily = (
                sum(relevant_daily) / len(relevant_daily) if relevant_daily else 0
            )
            diagnostics["relevant_videos_kept"] += len(relevant_videos)
            diagnostics["irrelevant_videos_excluded"] += raw_video_count - len(relevant_videos)
            if len(relevant_videos) < MIN_RELEVANT_YOUTUBE_VIDEOS:
                diagnostics["topics_below_minimum_relevance"] += 1
            engagement_rates = [
                video["engagement_rate_pct"] for video in relevant_videos
                if video.get("engagement_rate_pct") is not None
            ]
            median_engagement_rate = None
            if engagement_rates:
                ordered_engagement = sorted(engagement_rates)
                middle_engagement = len(ordered_engagement) // 2
                median_engagement_rate = (
                    ordered_engagement[middle_engagement]
                    if len(ordered_engagement) % 2
                    else (ordered_engagement[middle_engagement - 1] + ordered_engagement[middle_engagement]) / 2
                )
            results[key] = {
                "available": True,
                "keyword": keyword,
                "raw_sampled_video_count": raw_video_count,
                "sampled_video_count": len(relevant_videos),
                "relevant_video_count": len(relevant_videos),
                "excluded_irrelevant_video_count": raw_video_count - len(relevant_videos),
                "average_views_per_day_proxy": round(avg_daily, 1),
                "median_views_per_day_proxy": median_daily,
                "median_engagement_rate_pct": round(median_engagement_rate, 3) if median_engagement_rate is not None else None,
                "top_video_views": max((video["view_count"] for video in relevant_videos), default=0),
                "demand_score": demand_score,
                "videos": relevant_videos[:5],
                "status": (
                    "measured_relevant_video_performance"
                    if len(relevant_videos) >= MIN_RELEVANT_YOUTUBE_VIDEOS
                    else "insufficient_relevant_videos"
                ),
                "lookback_days": YOUTUBE_LOOKBACK_DAYS,
                "measurement_note": (
                    "Views divided by video age is a rough lifetime daily-average proxy, "
                    "not real-time view velocity, YouTube search volume, or a prediction."
                )
            }
            diagnostics["successful_topics"] += 1
        except Exception as error:
            diagnostics["failed_topics"] += 1
            if len(diagnostics["errors"]) < 3:
                diagnostics["errors"].append("YouTube API request failed; check API key, quota and API enablement.")
            print(f"YouTube research failed for {keyword}: {type(error).__name__}")

    has_video_samples = any(
        value.get("available") and value.get("sampled_video_count", 0) > 0
        for value in results.values()
    )
    if has_video_samples:
        status = "available" if not diagnostics["failed_topics"] else "partial_data"
    elif diagnostics["failed_topics"]:
        status = "provider_request_failed"
    elif diagnostics["empty_results"]:
        status = "no_recent_matching_videos"
    else:
        status = "no_usable_data"
    return {
        "available": has_video_samples,
        "status": status,
        "provider": "YouTube Data API v3",
        "diagnostics": diagnostics,
        "results": results,
        "note": (
            "This measures recent public video performance for sampled search results. "
            "It does not expose YouTube keyword search volume or guarantee future views."
        )
    }


def calculate_candidate_metrics(candidate, youtube_data):
    related_articles = candidate.pop("_related_articles", [])
    domains = {
        a.get("source_domain") for a in related_articles
        if a.get("source_domain") and a["source_domain"] != "unknown"
    }
    publishers = sorted({
        a.get("source", "") for a in related_articles
        if a.get("source") and a["source"] != "Publisher not identified"
    })

    coverage_count = len(related_articles)
    source_count = len(domains)
    primary_domains = sorted({
        domain for domain in domains
        if domain.endswith(".gov") or domain.endswith(".edu")
        or domain in {"nasa.gov", "esa.int", "noaa.gov", "nature.com", "science.org"}
    })
    corroboration = "multiple_publisher_domains" if source_count >= 2 else "single_source_only"
    # Preserve the model's cautious evidence assessment. Domain count is a
    # coverage signal, not a factual-quality or independence verdict.
    evidence = clean_text(candidate.get("evidence_quality", "Weak")).capitalize()
    candidate["evidence_quality"] = (
        evidence if evidence in ("Strong", "Moderate", "Weak") else "Weak"
    )
    candidate["source_corroboration_status"] = corroboration
    candidate["source_corroboration_note"] = (
        "Distinct publisher domains are a coverage signal, not proof of independent reporting "
        "or factual verification."
    )
    candidate["primary_or_institutional_domains"] = primary_domains
    coverage_score = min(100, coverage_count * 25)
    diversity_score = min(100, source_count * 25)

    # This is publication freshness only. It is NOT original-event freshness.
    now = datetime.now(timezone.utc)
    article_ages = []
    for article in related_articles:
        try:
            published = datetime.fromisoformat(article["published"].replace("Z", "+00:00"))
            article_ages.append(max(0, (now - published).total_seconds() / 3600))
        except Exception:
            pass
    avg_age = sum(article_ages) / len(article_ages) if article_ages else None
    publication_freshness = (
        max(0, min(100, 100 - (avg_age / (7 * 24)) * 100))
        if avg_age is not None else 0
    )

    # Never infer that a story event is recent merely because its article is recent.
    original_event_date = candidate.get("original_event_date")
    event_age_days = None
    event_freshness = "unknown"
    if original_event_date:
        try:
            event_dt = datetime.fromisoformat(str(original_event_date).replace("Z", "+00:00"))
            if event_dt.tzinfo is None:
                event_dt = event_dt.replace(tzinfo=timezone.utc)
            event_age_days = max(0, (now - event_dt.astimezone(timezone.utc)).total_seconds() / 86400)
            event_freshness = "recent" if event_age_days <= 30 else "older"
        except ValueError:
            original_event_date = None

    editorial_score = float(candidate.get("editorial_potential_score", 50))
    youtube_key = candidate["category"] + ":" + candidate["topic"]
    youtube = youtube_data.get("results", {}).get(youtube_key)
    youtube_score = (
        float(youtube.get("demand_score", 0))
        if youtube and youtube.get("available") else None
    )

    # Research depth is reported as an eligibility/context measure, not a
    # popularity score. Editorial potential alone determines story ranking.
    research_depth_score = round(
        min(100, (min(coverage_count, 4) / 4) * 50
            + (min(source_count, 3) / 3) * 50),
        2
    )
    verification_status = candidate.get("independent_verification", {}).get("status", "not_attempted")
    evidence_confidence_score = (
        100.0 if verification_status == "corroborated"
        else 65.0 if verification_status == "reported"
        else 40.0 if verification_status == "insufficient_evidence"
        else 45.0
    )
    # Research availability is a graded factor, not a hard selection gate.
    research_availability_score = round(
        research_depth_score * 0.75 + evidence_confidence_score * 0.25, 2
    )
    engagement_rate = (
        youtube.get("median_engagement_rate_pct")
        if youtube and youtube.get("available") else None
    )
    engagement_score = (
        min(100.0, max(0.0, float(engagement_rate) * 10))
        if engagement_rate is not None else None
    )
    if youtube and youtube.get("available") and youtube.get("sampled_video_count", 0) > 0:
        demand_component = float(youtube.get("demand_score", 0) or 0)
        audience_potential_score = (
            demand_component * 0.75 + engagement_score * 0.25
            if engagement_score is not None else demand_component
        )
        audience_score_basis = "youtube_views_and_available_engagement"
    else:
        # Missing public YouTube data is neutral, not a zero-interest verdict.
        audience_potential_score = 50.0
        audience_score_basis = "neutral_fallback_no_usable_youtube_sample"
    score = (
        editorial_score * STORYTELLING_WEIGHT
        + audience_potential_score * AUDIENCE_WEIGHT
        + research_availability_score * RESEARCH_WEIGHT
    )
    scoring_method = "weighted_storytelling_audience_research_v1"

    candidate["metrics"] = {
        "news_coverage_count": coverage_count,
        "distinct_source_domains": source_count,
        "source_domains": sorted(domains),
        "primary_or_institutional_domains": primary_domains,
        "source_corroboration_status": corroboration,
        "publisher_names": publishers,
        "average_article_age_hours": round(avg_age, 1) if avg_age is not None else None,
        "publication_freshness_score": round(publication_freshness, 2),
        "original_event_date": original_event_date,
        "original_event_age_days": round(event_age_days, 1) if event_age_days is not None else None,
        "original_event_freshness": event_freshness,
        "original_event_freshness_note": (
            "Based only on an event date explicitly present in supplied RSS text. "
            "Unknown means the event date requires independent research."
        ),
        "news_coverage_score": round(coverage_score, 2),
        "source_diversity_score": round(diversity_score, 2),
        "editorial_potential_score": round(editorial_score, 2),
        "research_depth_score": research_depth_score,
        "research_eligible": True,
        "research_eligibility_reasons": [],
        "research_availability_score": research_availability_score,
        "audience_potential_score": round(audience_potential_score, 2),
        "audience_score_basis": audience_score_basis,
        "youtube_median_engagement_rate_pct": engagement_rate,
        "youtube_demand": youtube or {"available": False, "status": "No YouTube sample for this candidate"},
        "youtube_demand_score": round(youtube_score, 2) if youtube_score is not None else None,
        "audience_demand_score": round(youtube_score, 2) if youtube_score is not None else None,
        "story_potential_score": round(editorial_score, 2),
        "evidence_confidence_score": evidence_confidence_score,
        "independent_verification_status": verification_status,
        "selection_weights": {
            "storytelling_interest": STORYTELLING_WEIGHT,
            "youtube_audience_potential": AUDIENCE_WEIGHT,
            "research_availability": RESEARCH_WEIGHT
        },
        "scoring_method": scoring_method,
        "story_selection_score": round(max(0, min(100, score)), 2),
        "research_opportunity_score": round(max(0, min(100, score)), 2)
    }

    # Use a publisher article URL only if redirect resolution succeeded.
    candidate["source_urls"] = [
        a.get("direct_url") or a.get("url", "") for a in related_articles
    ]
    candidate["source_publishers"] = [
        {
            "publisher": a["source"],
            "domain": a["source_domain"],
            "url": a.get("direct_url") or a.get("url", ""),
            "url_resolution_status": a.get("url_resolution_status", "unknown"),
            "source_origin": a.get("source_origin", "research_feed")
        }
        for a in related_articles
    ]
    candidate["verification_status"] = "NOT_INDEPENDENTLY_VERIFIED"
    candidate["event_date_research_status"] = (
        "date_explicit_in_rss_text_only" if original_event_date
        else "requires_independent_research"
    )
    candidate["publisher_link_quality"] = (
        "all_direct_publisher_links" if related_articles and all(
            a.get("url_resolution_status") == "resolved"
            or (
                a.get("url_resolution_status") == "already_direct"
                and not is_google_news_url(a.get("url", ""))
            )
            for a in related_articles
        ) else "one_or_more_google_news_redirects_unresolved"
    )
    return candidate


def rank_candidates(candidates, youtube_data):
    ranked = [calculate_candidate_metrics(candidate, youtube_data) for candidate in candidates]
    # Rank every candidate by combined storytelling, audience and research potential.
    # Research/verification gaps are warnings, not automatic disqualifiers.
    ranked.sort(
        key=lambda item: item["metrics"]["story_selection_score"],
        reverse=True
    )
    for index, candidate in enumerate(ranked, start=1):
        candidate["rank"] = index
    return ranked


def assess_winner(winner, candidate_count):
    """Summarize research confidence without blocking selection of the best candidate."""
    metrics = winner["metrics"]
    coverage_count = metrics["news_coverage_count"]
    source_count = metrics["distinct_source_domains"]
    evidence = winner.get("evidence_quality", "Weak")
    advisories = []

    if coverage_count < MIN_WINNER_ARTICLES:
        advisories.append(
            f"Only {coverage_count} relevant article(s) were found; seek more sources before production."
        )
    if source_count < MIN_WINNER_SOURCES:
        advisories.append(
            f"Only {source_count} identifiable publisher domain(s) were found; seek independent coverage."
        )
    if evidence == "Weak":
        advisories.append("Available research evidence was assessed as weak; manually verify key claims.")
    if metrics.get("original_event_freshness") == "unknown":
        advisories.append("Original event date is unknown and should be checked during human review.")
    elif metrics.get("original_event_freshness") == "older":
        advisories.append("The underlying event is older than 30 days; assess its evergreen storytelling value.")

    verification = winner.get("independent_verification", {})
    if verification.get("status") != "corroborated":
        advisories.append(
            "Automated independent verification did not reach corroborated status; manually inspect source links and claims."
        )
    if verification.get("event_date_status") != "explicitly_supported":
        advisories.append("The original event date was not independently established.")
    if winner.get("publisher_link_quality") != "all_direct_publisher_links":
        advisories.append("One or more original publisher links remain unresolved; manually open the source links.")
    youtube = metrics.get("youtube_demand", {})
    if not youtube.get("available") or youtube.get("sampled_video_count", 0) < MIN_RELEVANT_YOUTUBE_VIDEOS:
        advisories.append("YouTube audience data is unavailable or limited; the audience score uses a neutral fallback.")

    verification_status = verification.get("status", "not_attempted")
    confidence = (
        "High" if verification_status == "corroborated" and evidence == "Strong"
        else "Moderate" if verification_status in {"corroborated", "reported"} or evidence == "Moderate"
        else "Low"
    )
    return {
        "sufficient": True,
        "confidence": confidence,
        "reasons": [],
        "advisories": advisories,
        "selection_basis": (
            "The highest combined score is selected using 40% storytelling interest, "
            "35% YouTube audience potential, and 25% research availability. "
            "Fact-checking gaps and unknown event dates are shown as review advisories, "
            "not automatic selection blockers."
        )
    }


def build_story_selector_reports(ranked_candidates):
    """Build compact, traceable inputs for the dedicated editorial selector."""
    research_items = []
    verification_items = []
    metric_fields = (
        "story_selection_score", "story_potential_score",
        "audience_potential_score", "audience_score_basis",
        "research_availability_score", "news_coverage_count",
        "distinct_source_domains", "source_domains",
        "independent_verification_status", "original_event_date",
        "original_event_freshness", "youtube_median_engagement_rate_pct",
        "youtube_demand_score"
    )
    youtube_fields = (
        "available", "status", "sampled_video_count",
        "relevant_video_count", "median_views_per_day_proxy",
        "median_engagement_rate_pct", "demand_score"
    )
    for index, candidate in enumerate(ranked_candidates, start=1):
        reference = f"candidate_{index}"
        candidate["candidate_reference"] = reference
        metrics = candidate.get("metrics", {})
        youtube = metrics.get("youtube_demand", {})
        research_items.append({
            "candidate_reference": reference,
            "headline": candidate.get("suggested_title") or candidate.get("topic"),
            "topic": candidate.get("topic"),
            "category": candidate.get("category"),
            "summary": candidate.get("summary") or candidate.get("story_summary"),
            "editorial_potential_score": candidate.get("editorial_potential_score"),
            "evidence_quality": candidate.get("evidence_quality"),
            "metrics": {key: metrics.get(key) for key in metric_fields if key in metrics},
            "youtube_metrics": {key: youtube.get(key) for key in youtube_fields if key in youtube},
            "sources": [
                {
                    "publisher": source.get("publisher"),
                    "domain": source.get("domain"),
                    "url_resolution_status": source.get("url_resolution_status"),
                }
                for source in candidate.get("source_publishers", [])[:4]
            ],
        })
        verification_items.append({
            "candidate_reference": reference,
            "headline": candidate.get("suggested_title") or candidate.get("topic"),
            "verification": candidate.get("independent_verification", {}),
            "verification_status": candidate.get("verification_status"),
            "event_date_research_status": candidate.get("event_date_research_status"),
            "publisher_link_quality": candidate.get("publisher_link_quality"),
            "source_corroboration_status": candidate.get("source_corroboration_status"),
            "evidence_quality": candidate.get("evidence_quality"),
        })
    research_report = json.dumps({
        "selection_instruction": "Choose exactly one candidate_reference from this list; do not invent a candidate.",
        "candidates": research_items,
    }, ensure_ascii=False, default=str)
    verification_report = json.dumps({
        "verification_note": "Automated verification is an evidence-assessment aid, not proof. Preserve warnings and uncertainty.",
        "candidate_verification": verification_items,
    }, ensure_ascii=False, default=str)
    return research_report[:30000], verification_report[:20000]


def match_selected_candidate(ranked_candidates, selected_editorial_story):
    """Only accept a selector result that points to an actual researched candidate."""
    if not isinstance(selected_editorial_story, dict):
        return None
    reference = str(selected_editorial_story.get("candidate_reference", "")).strip()
    if not reference:
        return None
    return next(
        (candidate for candidate in ranked_candidates
         if candidate.get("candidate_reference") == reference),
        None
    )


def run_dedicated_story_selection(ranked_candidates):
    """Call the dedicated Story Selector Agent and bind its decision to source data."""
    research_report, verification_report = build_story_selector_reports(ranked_candidates)
    response = select_stories(StorySelectorRequest(
        research_report=research_report,
        verification_report=verification_report,
        number_of_stories=1,
    ))
    selection = response.get("selection", {})
    selected_stories = selection.get("selected_stories", [])
    if not selected_stories:
        raise ValueError("Story Selector Agent returned no selected story.")
    editorial_story = selected_stories[0]
    candidate = match_selected_candidate(ranked_candidates, editorial_story)
    if candidate is None:
        raise ValueError(
            "Story Selector Agent did not return a valid candidate_reference; no story was selected."
        )
    return candidate, {
        "agent": response.get("agent", "Universal Story Selector Agent"),
        "version": response.get("version"),
        "status": response.get("status"),
        "stories_requested": 1,
        "stories_selected": 1,
        "selected_candidate_reference": candidate["candidate_reference"],
        "selected_editorial_story": editorial_story,
        "selection": selection,
        "human_approval_required": True,
    }


@router.post("/research-trends")
def research_trends(request: ResearchRequest):
    if not os.getenv("GEMINI_API_KEY") and not os.getenv("GROQ_API_KEY"):
        raise HTTPException(status_code=503, detail="No AI provider is configured. Set GEMINI_API_KEY or GROQ_API_KEY.")

    try:
        # Reset thread-local quota telemetry so a previous request cannot
        # influence pacing for this research run.
        GROQ_RATE_LIMIT_STATE.headers = {}
        print(f"KICKTALE Research Agent v{APP_VERSION} started.")
        articles = collect_all_categories(request.limit, request.days_back)
        articles = remove_cross_category_duplicate_articles(articles)

        if not articles:
            raise HTTPException(
                status_code=404,
                detail="No relevant recent dated articles found across the seven categories."
            )

        client = get_groq_client()
        candidates = discover_story_candidates(client, articles)
        candidates = remove_duplicate_candidates(candidates)
        print(f"Unique candidates: {len(candidates)}")

        category_counts = {
            category: sum(1 for article in articles if article["category"] == category)
            for category in CATEGORIES
        }

        if not candidates:
            return {
                "brand": BRAND,
                "agent": "YouTube-First Story Discovery and Selection Agent",
                "version": APP_VERSION,
                "status": "RESEARCH_INSUFFICIENT",
                "research_period_days": request.days_back,
                "categories_researched": list(CATEGORIES.keys()),
                "category_article_counts": category_counts,
                "articles_found": len(articles),
                "story_candidates_found": 0,
                "selected_category": None,
                "selected_story": None,
                "ranked_candidates": [],
                "human_approval_required": True,
                "independent_verification_required": True,
                "recommendation": "No suitable story candidate passed the relevance checks.",
                "source_material": articles
            }

        resolve_candidate_sources(candidates)
        verify_candidate_sources(candidates, client)
        youtube_data = get_youtube_demand_data(candidates)
        ranked_candidates = rank_candidates(candidates, youtube_data)
        selected_story = None
        selected_category = None
        story_selection_agent = None
        selection_error = None
        try:
            selected_story, story_selection_agent = run_dedicated_story_selection(ranked_candidates)
            selected_category = selected_story["category"]
            assessment = assess_winner(selected_story, len(ranked_candidates))
            status = "completed"
            recommendation = (
                "The dedicated Story Selector Agent selected one story using the agreed 40/35/25 "
                "editorial framework. Review its evidence warnings and approve the story before production."
            )
        except HTTPException as error:
            selection_error = str(error.detail)
            assessment = None
            status = "STORY_SELECTION_FAILED"
            recommendation = (
                "Research completed, but the dedicated Story Selector Agent could not make a valid "
                "selection. No story has been recommended; review the ranked candidates or retry selection."
            )
        except Exception as error:
            selection_error = f"{type(error).__name__}: {error}"
            assessment = None
            status = "STORY_SELECTION_FAILED"
            recommendation = (
                "Research completed, but the dedicated Story Selector Agent could not make a valid "
                "selection. No story has been recommended; review the ranked candidates or retry selection."
            )

        print(f"Research status: {status}")
        return {
            "brand": BRAND,
            "agent": "Universal Trend Discovery and Story Selection Agent",
            "version": APP_VERSION,
            "status": status,
            "research_period_days": request.days_back,
            "categories_researched": list(CATEGORIES.keys()),
            "category_article_counts": category_counts,
            "articles_found": len(articles),
            "ai_analysis_strategy": (
                "Universal story discovery across seven categories, candidate-to-source matching, "
                "cross-category duplicate clustering, AI storytelling evaluation, YouTube views and "
                "available engagement research, and research availability assessment. The AI selects "
                "one highest-scoring story using 40% storytelling interest, 35% audience potential, "
                "and 25% research availability. Verification gaps are surfaced for human review."
            ),
            "story_candidates_found": len(ranked_candidates),
            "minimum_candidates_required": MIN_STORY_CANDIDATES,
            "trend_research": {
                "provider": "YouTube Data API v3",
                "available": youtube_data["available"],
                "status": youtube_data["status"],
                "lookback_days": YOUTUBE_LOOKBACK_DAYS,
                "note": youtube_data["note"],
                "diagnostics": youtube_data["diagnostics"]
            },
            "selected_category": selected_category,
            "selected_category_name": CATEGORIES[selected_category]["name"] if selected_category else None,
            "selected_story": selected_story,
            "story_selection_agent": story_selection_agent,
            "story_selection_error": selection_error,
            "recommendation": recommendation,
            "research_quality_assessment": assessment,
            "selection_explanation": (
                "The dedicated Story Selector Agent makes the final editorial choice from the researched "
                "and ranked candidates using 40% storytelling interest, 35% YouTube audience potential, "
                "and 25% research availability. Missing metrics and verification gaps remain visible "
                "warnings; the selector must reference an actual candidate from this research run."
            ),
            "ranked_candidates": ranked_candidates,
            "human_approval_required": True,
            "independent_verification_required": True,
            "source_material": articles
        }

    except GroqRateLimitStop as error:
        print(f"Groq rate limit stop: {error}; headers={json.dumps(error.metadata, sort_keys=True)}")
        raise HTTPException(
            status_code=429,
            detail={
                "message": str(error),
                "provider": "Groq",
                "rate_limit_headers": error.metadata,
                "retry_guidance": "Check the Groq limits page and retry after the indicated reset."
            }
        )
    except RateLimitError as error:
        metadata = extract_groq_rate_limit_headers(error)
        print(f"Groq rate limit: {error}; headers={json.dumps(metadata, sort_keys=True)}")
        raise HTTPException(
            status_code=429,
            detail={
                "message": "Groq rate limit reached. Check the returned quota headers before retrying.",
                "provider": "Groq",
                "rate_limit_headers": metadata,
                "retry_guidance": "Wait for the token or request quota reset shown in the headers."
            }
        )
    except HTTPException:
        raise
    except Exception as error:
        print(f"Research Agent v{APP_VERSION} error: {error}")
        raise HTTPException(
            status_code=500,
            detail="Research failed. Check Render logs for the detailed error."
        )
