
import os
import re
import html
import json
import calendar
from pathlib import Path
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import quote_plus

import feedparser
import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from groq import Groq, RateLimitError
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

load_dotenv()

router = APIRouter()

APP_VERSION = "5.0.0"
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")

REQUEST_TIMEOUT = 12
MAX_ARTICLE_LENGTH = 2500

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; KICKTALEResearchBot/5.0)"
}

CONFIG_PATH = (
    Path(__file__).resolve().parent.parent
    / "config"
    / "content_categories.json"
)

# Category-specific research queries.
# Each request searches Google News RSS for its selected category.

CATEGORY_QUERIES = {
    "AI_AND_TECHNOLOGY": (
        '"artificial intelligence" OR AI OR robotics OR technology'
    ),
    "HISTORY": (
        'history OR archaeology OR ancient civilization OR historical discovery'
    ),
    "GHOST_AND_PARANORMAL": (
        'ghost OR paranormal OR haunted OR supernatural OR folklore'
    ),
    "SCIENCE_AND_SPACE": (
        'science discovery OR astronomy OR space OR physics OR NASA'
    ),
    "NATURE_AND_ANIMALS": (
        'wildlife OR animals OR nature OR new species OR animal discovery'
    ),
    "MYSTERIES": (
        'historical mystery OR unexplained mystery OR mysterious discovery'
    ),
    "UNBELIEVABLE_REAL_STORIES": (
        'extraordinary real story OR survival story OR unusual true story'
    )
}


# --------------------------------------------------
# CATEGORY CONFIGURATION
# --------------------------------------------------

def load_categories():

    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as file:
            config = json.load(file)

        categories = config.get("content_categories", {})

        if not categories:
            raise ValueError("No content categories found.")

        return categories

    except Exception as error:
        raise RuntimeError(
            f"Could not load KICKTALE category configuration: {error}"
        )


# --------------------------------------------------
# REQUEST MODEL
# --------------------------------------------------

class ResearchRequest(BaseModel):

    category: str = "MYSTERIES"

    niche: str = Field(
        default="",
        max_length=200
    )

    limit: int = Field(
        default=10,
        ge=5,
        le=15
    )

    days_back: int = Field(
        default=7,
        ge=1,
        le=30
    )


# --------------------------------------------------
# GENERAL HELPERS
# --------------------------------------------------

def clean_text(value):

    value = html.unescape(value or "")
    value = re.sub(r"<[^>]+>", " ", value)

    return re.sub(r"\s+", " ", value).strip()


def build_google_news_url(query):

    encoded_query = quote_plus(query)

    return (
        "https://news.google.com/rss/search"
        f"?q={encoded_query}"
        "&hl=en-US&gl=US&ceid=US:en"
    )


# --------------------------------------------------
# UNIVERSAL STORY COLLECTION
# --------------------------------------------------

def collect_stories(category, niche, limit, days_back):

    articles = {}

    base_query = CATEGORY_QUERIES[category]

    if niche:
        search_query = f"({base_query}) {niche}"
    else:
        search_query = base_query

    feed_url = build_google_news_url(search_query)

    cutoff = (
        datetime.now(timezone.utc)
        - timedelta(days=days_back)
    )

    now = datetime.now(timezone.utc)

    try:

        response = requests.get(
            feed_url,
            headers=HEADERS,
            timeout=REQUEST_TIMEOUT
        )

        response.raise_for_status()

        feed = feedparser.parse(response.content)

        for entry in feed.entries:

            url = entry.get("link")

            if not url or url in articles:
                continue

            parsed_date = (
                entry.get("published_parsed")
                or entry.get("updated_parsed")
            )

            if not parsed_date:
                continue

            published_date = datetime.fromtimestamp(
                calendar.timegm(parsed_date),
                tz=timezone.utc
            )

            if published_date < cutoff:
                continue

            if published_date > now + timedelta(days=1):
                continue

            source_info = entry.get("source", {})

            source_name = (
                source_info.get("title")
                if hasattr(source_info, "get")
                else None
            )

            articles[url] = {
                "title": clean_text(entry.get("title", "")),
                "url": url,
                "published": published_date.isoformat(),
                "summary": clean_text(
                    entry.get("summary", "")
                )[:1000],
                "source": source_name or "Google News RSS",
                "_date": published_date
            }

    except Exception as error:

        print(f"Research feed error: {error}")

        raise HTTPException(
            status_code=502,
            detail="Could not retrieve research feed. Please try again later."
        )

    sorted_articles = sorted(
        articles.values(),
        key=lambda item: item["_date"],
        reverse=True
    )

    selected = sorted_articles[:limit]

    for article in selected:
        article.pop("_date", None)

    return selected


# --------------------------------------------------
# ARTICLE EXTRACTION
# --------------------------------------------------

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
            "header", "aside", "form"
        ]):
            element.decompose()

        paragraphs = soup.find_all("p")

        content = " ".join(
            clean_text(paragraph.get_text(" "))
            for paragraph in paragraphs
        )

        content = re.sub(
            r"\s+", " ", content
        ).strip()

        if len(content) >= 150:

            article["full_text"] = content[:MAX_ARTICLE_LENGTH]

            article["extraction_status"] = (
                "article text extracted"
            )

        else:

            article["full_text"] = article["summary"]

            article["extraction_status"] = (
                "summary only - limited evidence"
            )

    except Exception as error:

        print(
            f"Article extraction error: "
            f"{article['url']} - {error}"
        )

        article["full_text"] = article["summary"]

        article["extraction_status"] = (
            "summary only - limited evidence"
        )

    return article


def extract_articles(articles):

    results = []

    with ThreadPoolExecutor(max_workers=5) as executor:

        futures = [
            executor.submit(extract_article, article)
            for article in articles
        ]

        for future in as_completed(futures):

            try:
                results.append(future.result())

            except Exception as error:
                print(f"Extraction task failed: {error}")

    results.sort(
        key=lambda item: item["published"],
        reverse=True
    )

    return results


# --------------------------------------------------
# UNIVERSAL RESEARCH ENDPOINT
# --------------------------------------------------

@router.post("/research-trends")
def research_trends(request: ResearchRequest):

    api_key = os.getenv("GROQ_API_KEY")

    if not api_key:

        raise HTTPException(
            status_code=500,
            detail="Groq API key is missing."
        )

    try:

        categories = load_categories()

    except Exception as error:

        print(f"Configuration error: {error}")

        raise HTTPException(
            status_code=500,
            detail="KICKTALE category configuration could not be loaded."
        )

    category = request.category.strip().upper()

    if category not in categories:

        raise HTTPException(
            status_code=400,
            detail={
                "message": "Unsupported content category.",
                "available_categories": list(categories.keys())
            }
        )

    category_name = categories[category].get(
        "name",
        category
    )

    niche = request.niche.strip()

    try:

        articles = collect_stories(
            category=category,
            niche=niche,
            limit=request.limit,
            days_back=request.days_back
        )

        if not articles:

            raise HTTPException(
                status_code=404,
                detail=(
                    f"No recent dated articles found "
                    f"for {category_name}."
                )
            )

        extracted_articles = extract_articles(articles)

        research_material = []

        for index, article in enumerate(
            extracted_articles,
            start=1
        ):

            research_material.append({
                "article_number": index,
                "title": article["title"],
                "source": article["source"],
                "published": article["published"],
                "summary": article["full_text"][:1800],
                "extraction_status": article["extraction_status"],
                "url": article["url"]
            })

        instructions = """
You are the KICKTALE Universal Story Research Agent.

BRAND:
KICKTALE - Every Story Has a Secret.

MISSION:
Discover fascinating, engaging and well-supported
storytelling opportunities for YouTube Shorts and
long-form videos.

You will receive a selected content category and
articles collected from Google News RSS.

RESEARCH RULES:

1. Use only the supplied article information.
2. Never invent facts, dates, statistics, quotes or events.
3. Preserve the original source URLs.
4. Distinguish established facts from reported claims.
5. Do not treat repeated reporting as independent confirmation.
6. Identify weak or incomplete evidence.
7. Do not claim independent verification.
8. Do not claim access to private analytics.
9. Editorial scores are estimates, not predictions of virality.
10. Do not recommend unauthorized copyrighted footage.
11. Do not present fictional or supernatural claims as proven facts.
12. Clearly distinguish historical records, scientific evidence,
    witness reports, folklore, legends and speculation.
13. For AI and technology, avoid unsupported claims about AI
    capabilities or future predictions.
14. For science and space, distinguish scientific findings
    from hypotheses and speculation.
15. Do not force a recommendation if evidence is insufficient.

FOR EACH STORY INCLUDE:

- Rank
- Suggested video title
- Main story
- Why viewers may find it interesting
- Opening hook
- Unique storytelling angle
- Supported claims
- Unverified claims
- Evidence classification
- Evidence quality: Strong, Moderate or Weak
- Source URLs
- Editorial opportunity score out of 100

EVIDENCE CLASSIFICATIONS:

FACT: Supported by reliable evidence.
REPORTED: Described by a source or witness but not independently established.
LEGEND: Folklore, traditional belief or supernatural legend.
UNVERIFIED: Insufficient evidence to establish the claim.

FINAL REPORT:

1. Number of articles analysed.
2. Strongest storytelling opportunities.
3. Rank the opportunities.
4. Recommend one topic if evidence supports it.
5. Explain why the topic is suitable.
6. Provide a fact-checking checklist before scripting.

Keep the report concise, useful and transparent.
"""

        client = Groq(api_key=api_key)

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
                        f"Category: {category}\n"
                        f"Category name: {category_name}\n"
                        f"Specific niche: {niche or 'General'}\n"
                        f"Date range: Last {request.days_back} days\n"
                        f"Current UTC date: "
                        f"{datetime.now(timezone.utc).isoformat()}\n\n"
                        f"Research articles:\n"
                        f"{json.dumps(research_material, ensure_ascii=False)}"
                    )
                }
            ],
            temperature=0.2,
            max_tokens=2200
        )

        recommendations = (
            response.choices[0].message.content
        )

        full_text_count = sum(
            1 for article in extracted_articles
            if article["extraction_status"]
            == "article text extracted"
        )

        return {
            "brand": "KICKTALE",
            "agent": "Universal Story Researcher",
            "version": APP_VERSION,
            "category": category,
            "category_name": category_name,
            "niche": niche or category_name,
            "articles_found": len(extracted_articles),
            "full_text_extracted": full_text_count,
            "summary_only": (
                len(extracted_articles) - full_text_count
            ),
            "date_range_days": request.days_back,
            "recommendations": recommendations,
            "source_material": extracted_articles
        }

    except RateLimitError as error:

        print(f"Groq rate limit error: {error}")

        raise HTTPException(
            status_code=429,
            detail="Groq token limit reached. Please wait before trying again."
        )

    except HTTPException:
        raise

    except Exception as error:

        print(f"Universal research error: {error}")

        raise HTTPException(
            status_code=500,
            detail="Research failed. Check Render logs."
        )
