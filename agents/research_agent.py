
import os
import re
import html
import calendar
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed

import feedparser
import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from groq import Groq, RateLimitError
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

load_dotenv()

router = APIRouter()

APP_VERSION = "4.0.0"

GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")

RSS_FEEDS = [
    "https://feeds.bbci.co.uk/sport/football/rss.xml",
    "https://www.espn.com/espn/rss/soccer/news",
    "https://www.skysports.com/rss/12040"
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; KICKTALEBot/4.0)"
}

REQUEST_TIMEOUT = 12
MAX_ARTICLE_LENGTH = 1500


# --------------------------------------------------
# REQUEST MODEL
# --------------------------------------------------

class ResearchRequest(BaseModel):
    niche: str = "European football"
    limit: int = Field(default=10, ge=5, le=15)
    days_back: int = Field(default=7, ge=1, le=30)


# --------------------------------------------------
# GENERAL HELPERS
# --------------------------------------------------

def clean_text(value):
    value = html.unescape(value or "")
    value = re.sub(r"<[^>]+>", " ", value)
    return re.sub(r"\s+", " ", value).strip()


# --------------------------------------------------
# FOOTBALL NEWS COLLECTION
# --------------------------------------------------

def collect_football_news(limit, days_back):

    articles = {}

    cutoff = (
        datetime.now(timezone.utc)
        - timedelta(days=days_back)
    )

    for feed_url in RSS_FEEDS:

        try:
            feed = feedparser.parse(feed_url)

            for entry in feed.entries:

                url = entry.get("link")

                if not url:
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

                now = datetime.now(timezone.utc)

                if published_date < cutoff:
                    continue

                if published_date > now + timedelta(days=1):
                    continue

                articles[url] = {
                    "title": clean_text(
                        entry.get("title", "")
                    ),
                    "url": url,
                    "published": published_date.isoformat(),
                    "summary": clean_text(
                        entry.get("summary", "")
                    )[:700],
                    "source": feed.feed.get(
                        "title", feed_url
                    ),
                    "_date": published_date
                }

        except Exception as error:
            print(f"RSS feed error: {error}")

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
            article["extraction_status"] = "article text extracted"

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
# FOOTBALL RESEARCH ENDPOINT
# --------------------------------------------------

@router.post("/research-trends")
def research_trends(request: ResearchRequest):

    api_key = os.getenv("GROQ_API_KEY")

    if not api_key:
        raise HTTPException(
            status_code=500,
            detail="Groq API key is missing."
        )

    articles = collect_football_news(
        request.limit,
        request.days_back
    )

    if not articles:
        raise HTTPException(
            status_code=404,
            detail="No recent dated football articles found."
        )

    extracted_articles = extract_articles(articles)

    research_material = []

    for index, article in enumerate(
        extracted_articles, start=1
    ):

        research_material.append({
            "article_number": index,
            "title": article["title"],
            "source": article["source"],
            "published": article["published"],
            "summary": article["full_text"][:1200],
            "extraction_status": article["extraction_status"],
            "url": article["url"]
        })

    instructions = """
You are the KICKTALE Football Research and Evidence
Assessment Agent.

BRAND:
KICKTALE - Every Goal Has a Story.

MISSION:
Discover strong football storytelling opportunities
for 45-60 second YouTube Shorts.

RULES:
1. Use only supplied article information.
2. Never invent facts, statistics, dates or quotes.
3. Distinguish announcements, reported claims,
   rumours and opinions.
4. Do not claim independent verification.
5. Do not treat repeated reporting as independent
   confirmation.
6. Clearly identify limited evidence.
7. Preserve source URLs.
8. Do not claim access to social media analytics.
9. Editorial scores are estimates, not predictions
   of virality.
10. Do not recommend unauthorized copyrighted footage.

FOR EACH TOPIC INCLUDE:
- Rank
- Suggested video title
- Main story
- Why fans may care
- Opening hook
- Unique storytelling angle
- Supported claims
- Unverified claims
- Evidence quality: Strong, Moderate or Weak
- Source URLs
- Editorial opportunity score out of 100

FINAL REPORT:
1. Number of articles analysed.
2. Up to five strongest opportunities.
3. Rank the opportunities.
4. Select one recommended topic.
5. Explain why it is suitable.
6. Provide a fact-checking checklist before scripting.

Do not force five recommendations.
Keep the report concise and transparent.
"""

    try:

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
                        f"Niche: {request.niche}\n"
                        f"Date range: Last {request.days_back} days\n"
                        f"Current UTC date: "
                        f"{datetime.now(timezone.utc).isoformat()}\n\n"
                        f"Football articles:\n{research_material}"
                    )
                }
            ],
            temperature=0.2,
            max_tokens=1800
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
            "agent": "Football Researcher with Evidence Assessment",
            "version": APP_VERSION,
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

        print(f"Research error: {error}")

        raise HTTPException(
            status_code=500,
            detail="Research failed. Check Render logs."
        )
