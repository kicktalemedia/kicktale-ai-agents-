
import os
import feedparser

from dotenv import load_dotenv
from groq import Groq
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

load_dotenv()

app = FastAPI(
    title="KICKTALE AI Football Researcher",
    description="Football news research and content opportunity discovery",
    version="1.0.0"
)

GROQ_MODEL = os.getenv(
    "GROQ_MODEL",
    "openai/gpt-oss-120b"
)

RSS_FEEDS = [
    "https://feeds.bbci.co.uk/sport/football/rss.xml",
    "https://www.espn.com/espn/rss/soccer/news",
    "https://www.skysports.com/rss/12040"
]


class ResearchRequest(BaseModel):
    niche: str = "European football"
    limit: int = 20


def collect_football_news(limit):
    """Collect football news from RSS feeds."""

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

    api_key = os.getenv("GROQ_API_KEY")

    if not api_key:
        raise HTTPException(
            status_code=500,
            detail="Groq API key is missing."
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

        client = Groq(api_key=api_key)

        instructions = """
You are KICKTALE's professional football content researcher.

BRAND:
KICKTALE - Every Goal Has a Story.

AUDIENCE:
Global English-speaking football fans.

YOUR TASK:
Analyse the supplied football news articles and identify
the five strongest YouTube Shorts opportunities.

For each recommendation provide:

1. Compelling video title.
2. What happened.
3. Why football fans may care.
4. Emotional hook or curiosity gap.
5. Unique storytelling angle.
6. Facts requiring further verification.
7. Original source URL.
8. Editorial opportunity score out of 100.

CONTENT PILLARS:
- Underdog stories
- Player stories
- Football secrets
- Rivalries
- Historic moments
- Tactical stories
- Major current football developments

IMPORTANT RULES:
- Never invent facts or statistics.
- Never present rumours as confirmed news.
- Do not claim access to social media trend analytics.
- Scores are editorial estimates, not measured popularity.
- Prefer stories suitable for 45-60 second videos.
- Explain the evidence behind recommendations.
- Do not promise virality.

Rank the five strongest topics.
Finish by selecting ONE recommended topic for KICKTALE.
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
                        f"Football niche: {request.niche}\n\n"
                        f"News articles:\n{articles}"
                    )
                }
            ],
            temperature=0.5
        )

        recommendations = response.choices[0].message.content

        return {
            "brand": "KICKTALE",
            "agent": "Football Trend Researcher",
            "articles_found": len(articles),
            "recommendations": recommendations,
            "source_material": articles
        }

    except HTTPException:
        raise

    except Exception:
        raise HTTPException(
            status_code=500,
            detail="Research failed. Check API configuration and try again."
        )
