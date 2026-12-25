
import os
import re
import html
import calendar
from datetime import datetime, timedelta, timezone

import feedparser
from dotenv import load_dotenv
from groq import Groq
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

load_dotenv()

app = FastAPI(
    title="KICKTALE AI Football Researcher",
    description="Football news research and content opportunity discovery",
    version="2.0.0"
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
    limit: int = Field(default=30, ge=5, le=50)
    days_back: int = Field(default=7, ge=1, le=30)


def clean_text(value):
    """Remove HTML and clean RSS text."""
    value = html.unescape(value or "")
    value = re.sub(r"<[^>]+>", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def collect_football_news(limit, days_back):
    """Collect recent football articles and remove duplicates."""

    articles = {}
    cutoff = datetime.now(timezone.utc) - timedelta(days=days_back)

    for feed_url in RSS_FEEDS:
        try:
            feed = feedparser.parse(feed_url)

            for entry in feed.entries:
                article_url = entry.get("link")

                if not article_url:
                    continue

                published = entry.get("published", "")
                published_date = None

                parsed_date = (
                    entry.get("published_parsed")
                    or entry.get("updated_parsed")
                )

                if parsed_date:
                    published_date = datetime.fromtimestamp(
                        calendar.timegm(parsed_date),
                        tz=timezone.utc
                    )

                # Skip articles with unknown dates or old dates.
                if published_date is None:
                    continue

                if published_date < cutoff:
                    continue

                if published_date > datetime.now(timezone.utc) + timedelta(days=1):
                    continue

                articles[article_url] = {
                    "title": clean_text(entry.get("title", "")),
                    "url": article_url,
                    "published": published,
                    "summary": clean_text(
                        entry.get("summary", "")
                    ),
                    "source": feed.feed.get("title", feed_url)
                }

        except Exception:
            continue

    sorted_articles = sorted(
        articles.values(),
        key=lambda item: item["published"],
        reverse=True
    )

    return sorted_articles[:limit]


@app.get("/")
def home():
    return {
        "brand": "KICKTALE",
        "agent": "Football Trend Researcher",
        "version": "2.0.0",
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
            detail=(
                "No recent dated football articles found. "
                "Try a longer date range or check the RSS feeds."
            )
        )

    instructions = """
You are the professional football research agent for KICKTALE.

BRAND:
KICKTALE - Every Goal Has a Story.

AUDIENCE:
Global English-speaking football fans.

MISSION:
Find the five strongest football storytelling opportunities
for 45-60 second YouTube Shorts.

CONTENT PILLARS:
- Underdog stories
- Player journeys
- Football secrets
- Rivalries
- Historic moments
- Tactical stories
- Major football developments

RESEARCH RULES:

1. Use only the supplied article information.
2. Never invent statistics, events, quotes or details.
3. Do not present transfer rumours as confirmed facts.
4. Clearly label rumours, reports and confirmed announcements.
5. Prefer recent, relevant and distinctive stories.
6. Avoid ordinary match previews, quizzes and low-value stories
   unless they contain a compelling storytelling angle.
7. Do not assume that an article is independently verified.
8. If multiple supplied articles support the same story,
   mention that. Otherwise state that further verification is needed.
9. Never claim access to YouTube, TikTok or Instagram analytics.
10. Editorial scores are estimates, not predictions of views.
11. Preserve the original source URLs.
12. Do not recommend footage that requires unauthorised
    use of copyrighted football broadcasts.

FOR EACH OF THE FIVE TOPICS PROVIDE:

- Rank
- Suggested video title
- What happened
- Why fans may care
- Opening hook
- Unique storytelling angle
- Evidence available in the supplied articles
- Facts requiring further verification
- Source URLs
- Editorial opportunity score out of 100

SCORING:
Consider freshness, emotional appeal, global relevance,
originality and suitability for a 45-60 second video.

FINAL OUTPUT:

1. Briefly report how many articles were analysed.
2. Rank the five best topics.
3. Explain the ranking briefly.
4. Select ONE recommended KICKTALE topic.
5. Explain why it is the strongest editorial choice.
6. List the verification work required before scripting.

Be accurate, critical and honest.
If there are fewer than five genuinely strong topics,
say so instead of inventing recommendations.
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
                        f"Football niche: {request.niche}\n"
                        f"Date range: Last {request.days_back} days\n"
                        f"Current UTC date: "
                        f"{datetime.now(timezone.utc).isoformat()}\n\n"
                        f"Recent football articles:\n{articles}"
                    )
                }
            ],
            temperature=0.3
        )

        recommendations = response.choices[0].message.content

        return {
            "brand": "KICKTALE",
            "agent": "Football Trend Researcher",
            "version": "2.0.0",
            "articles_found": len(articles),
            "date_range_days": request.days_back,
            "recommendations": recommendations,
            "source_material": articles
        }

    except Exception as error:
        print(f"Research error: {error}")

        raise HTTPException(
            status_code=500,
            detail="Research failed. Check the Render logs."
        )
