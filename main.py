
import os
import feedparser

from dotenv import load_dotenv
from openai import OpenAI
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

load_dotenv()

app = FastAPI(
    title="KICKTALE AI Football Researcher",
    description="Football news research and content opportunity discovery",
    version="1.0.0"
)

OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4.1-mini")

RSS_FEEDS = [
    "https://feeds.bbci.co.uk/sport/football/rss.xml",
    "https://www.espn.com/espn/rss/soccer/news",
    "https://www.skysports.com/rss/12040",
]


class ResearchRequest(BaseModel):
    niche: str = "European football"
    limit: int = 20


def collect_football_news(limit):
    """Collect football news from free RSS feeds."""

    articles = {}

    for feed_url in RSS_FEEDS:
        try:
            feed = feedparser.parse(feed_url)

            for entry in feed.entries:
                article_url = entry.get("link")

                if not article_url:
                    continue

                articles[article_url] = {
                    "title": entry.get("title", ""),
                    "url": article_url,
                    "published": entry.get("published", ""),
                    "summary": entry.get("summary", "")
                }

        except Exception:
            continue

    return list(articles.values())[:limit]


@app.get("/")
def home():
    return {
        "brand": "KICKTALE",
        "agent": "Football Trend Researcher",
        "status": "online"
    }


@app.post("/research-trends")
def research_trends(request: ResearchRequest):

    api_key = os.getenv("OPENAI_API_KEY")

    if not api_key:
        raise HTTPException(
            status_code=500,
            detail="OpenAI API key is missing."
        )

    if not 5 <= request.limit <= 50:
        raise HTTPException(
            status_code=400,
            detail="Choose an article limit between 5 and 50."
        )

    try:
        articles = collect_football_news(request.limit)

        if not articles:
            raise HTTPException(
                status_code=404,
                detail="No football news articles found."
            )

        client = OpenAI(api_key=api_key)

        instructions = """
You are KICKTALE's professional football content researcher.

Your audience is global English-speaking football fans.

Analyse the supplied football news articles.

Find the five strongest opportunities for YouTube Shorts.

For each recommendation provide:

1. Video title.
2. What happened.
3. Why football fans may care.
4. Emotional hook or curiosity gap.
5. Unique storytelling angle.
6. Facts that need further verification.
7. Original source URL.
8. Editorial opportunity score out of 100.

Prioritise:
- Underdog stories
- Player stories
- Football secrets
- Rivalries
- Historic moments
- Major current developments

Important:
- Never invent facts or statistics.
- Never present rumours as confirmed news.
- Do not claim access to social media trend analytics.
- Explain that your score is an editorial estimate.
- Prefer stories suitable for 45-60 second videos.
- Do not promise virality.

Rank the five best topics and select one
recommended topic for KICKTALE.
"""

        response = client.responses.create(
            model=OPENAI_MODEL,
            instructions=instructions,
            input=(
                f"Football niche: {request.niche}\n\n"
                f"News articles:\n{articles}"
            )
        )

        return {
            "brand": "KICKTALE",
            "agent": "Football Trend Researcher",
            "articles_found": len(articles),
            "recommendations": response.output_text,
            "source_material": articles
        }

    except HTTPException:
        raise

    except Exception:
        raise HTTPException(
            status_code=500,
            detail="Research failed. Please check API configuration and try again."
        )
