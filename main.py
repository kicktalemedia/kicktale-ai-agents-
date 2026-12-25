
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
from groq import Groq
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

load_dotenv()

app = FastAPI(
    title="KICKTALE AI Football Researcher",
    description="Football research, article extraction and evidence assessment",
    version="3.0.0"
)

GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")

RSS_FEEDS = [
    "https://feeds.bbci.co.uk/sport/football/rss.xml",
    "https://www.espn.com/espn/rss/soccer/news",
    "https://www.skysports.com/rss/12040"
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; KICKTALEResearcher/3.0)"
}


class ResearchRequest(BaseModel):
    niche: str = "European football"
    limit: int = Field(default=30, ge=5, le=50)
    days_back: int = Field(default=7, ge=1, le=30)


def clean_text(value):
    value = html.unescape(value or "")
    value = re.sub(r"<[^>]+>", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def collect_football_news(limit, days_back):
    articles = {}
    cutoff = datetime.now(timezone.utc) - timedelta(days=days_back)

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

                if published_date < cutoff or published_date > now + timedelta(days=1):
                    continue

                articles[url] = {
                    "title": clean_text(entry.get("title", "")),
                    "url": url,
                    "published": published_date.isoformat(),
                    "summary": clean_text(entry.get("summary", "")),
                    "source": feed.feed.get("title", feed_url),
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


def extract_article(article):
    """Attempt to extract readable text from an original article."""

    try:
        response = requests.get(
            article["url"],
            headers=HEADERS,
            timeout=12
        )
        response.raise_for_status()

        soup = BeautifulSoup(response.text, "html.parser")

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

        content = re.sub(r"\s+", " ", content).strip()

        if len(content) >= 200:
            article["full_text"] = content[:6000]
            article["extraction_status"] = "article text extracted"
        else:
            article["full_text"] = article["summary"]
            article["extraction_status"] = "summary only - limited evidence"

    except Exception as error:
        print(f"Article extraction failed: {article['url']} - {error}")
        article["full_text"] = article["summary"]
        article["extraction_status"] = "extraction failed - summary only"

    return article


def extract_articles(articles):
    """Extract articles concurrently to reduce waiting time."""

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


@app.get("/")
def home():
    return {
        "brand": "KICKTALE",
        "agent": "Football Researcher with Evidence Assessment",
        "version": "3.0.0",
        "status": "online"
    }


@app.post("/research-trends")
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

    instructions = """
You are the KICKTALE Football Research and Evidence Assessment Agent.

BRAND:
KICKTALE - Every Goal Has a Story.

MISSION:
Find the strongest football storytelling opportunities
for 45-60 second YouTube Shorts.

IMPORTANT EVIDENCE RULES:

1. Use only the supplied article information.
2. Never invent facts, statistics, dates, quotes or events.
3. Do not treat an article headline as sufficient proof.
4. Give greater weight to extracted article text than to RSS summaries.
5. Clearly identify articles where only a summary was available.
6. Do not claim that a fact has been independently verified.
7. Multiple articles repeating the same claim do not automatically
   count as independent confirmation.
8. Distinguish confirmed announcements, reported claims,
   rumours, opinions and unverified information.
9. If evidence is insufficient, explicitly say so.
10. Never invent missing details to complete a story.
11. Do not claim access to social media analytics or actual view data.
12. Editorial scores are estimates, not predictions of virality.
13. Preserve source URLs.
14. Do not recommend unauthorised copyrighted broadcast footage.

FOR EACH RECOMMENDED TOPIC INCLUDE:

- Rank
- Suggested video title
- Main event or story
- Why football fans may care
- Opening hook
- Unique storytelling angle
- Claims supported by supplied evidence
- Claims that remain unverified
- Evidence quality: Strong, Moderate or Weak
- Source URLs
- Editorial opportunity score out of 100

EVIDENCE QUALITY:

STRONG:
Important claims are supported by detailed source text
and reliable reporting.

MODERATE:
Some important claims are supported, but further checking
is required.

WEAK:
Only headlines, short summaries or insufficient evidence
are available.

FINAL REPORT:

1. Number of articles collected.
2. Number of articles with full text extracted.
3. Number of articles available as summaries only.
4. Up to five strongest storytelling opportunities.
5. Rank and explain the opportunities.
6. Select one recommended KICKTALE topic.
7. Explain why it is suitable.
8. Provide a fact-checking checklist before scripting.

Do not force five recommendations.
If evidence is insufficient, recommend fewer topics.

Be critical, accurate and transparent about limitations.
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
                        f"Collected football articles:\n"
                        f"{extracted_articles}"
                    )
                }
            ],
            temperature=0.2
        )

        recommendations = response.choices[0].message.content

        full_text_count = sum(
            1 for article in extracted_articles
            if article["extraction_status"] == "article text extracted"
        )

        return {
            "brand": "KICKTALE",
            "agent": "Football Researcher with Evidence Assessment",
            "version": "3.0.0",
            "articles_found": len(extracted_articles),
            "full_text_extracted": full_text_count,
            "summary_only": len(extracted_articles) - full_text_count,
            "date_range_days": request.days_back,
            "recommendations": recommendations,
            "source_material": extracted_articles
        }

    except Exception as error:
        print(f"Research error: {error}")
        raise HTTPException(
            status_code=500,
            detail="Research failed. Check Render logs."
        )
