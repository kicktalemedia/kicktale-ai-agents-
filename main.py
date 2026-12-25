
import os
import requests

from dotenv import load_dotenv
from openai import OpenAI
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

load_dotenv()

app = FastAPI(
    title="KICKTALE AI Football Researcher",
    description="Football trend discovery and content opportunity research",
    version="1.0.0"
)

openai_client = OpenAI(
    api_key=os.getenv("OPENAI_API_KEY")
)

TAVILY_API_KEY = os.getenv("TAVILY_API_KEY")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4.1-mini")


class ResearchRequest(BaseModel):
    niche: str = "European football"
    days: int = 7


def search_football_news(query, days):
    """Find recent football stories using Tavily."""

    url = "https://api.tavily.com/search"

    payload = {
        "query": query,
        "topic": "news",
        "search_depth": "basic",
        "max_results": 8,
        "time_range": "week" if days <= 7 else "month",
        "include_answer": False
    }

    headers = {
        "Authorization": f"Bearer {TAVILY_API_KEY}",
        "Content-Type": "application/json"
    }

    response = requests.post(
        url,
        json=payload,
        headers=headers,
        timeout=30
    )

    response.raise_for_status()
    return response.json().get("results", [])


@app.get("/")
def home():
    return {
        "brand": "KICKTALE",
        "agent": "Football Trend Researcher",
        "status": "online"
    }


@app.post("/research-trends")
def research_trends(request: ResearchRequest):

    if not os.getenv("OPENAI_API_KEY"):
        raise HTTPException(500, "OpenAI API key is missing.")

    if not TAVILY_API_KEY:
        raise HTTPException(500, "Tavily API key is missing.")

    if request.days not in [1, 7, 30]:
        raise HTTPException(
            400,
            "Choose a research period of 1, 7 or 30 days."
        )

    try:
        queries = [
            f"Latest {request.niche} football news and major developments",
            f"Trending {request.niche} player stories and controversies",
            f"Surprising football stories, records and tactical developments"
        ]

        all_results = []

        for query in queries:
            results = search_football_news(query, request.days)
            all_results.extend(results)

        # Remove duplicate articles
        unique_results = {}
        for item in all_results:
            url = item.get("url")
            if url:
                unique_results[url] = item

        research_data = []

        for item in unique_results.values():
            research_data.append({
                "title": item.get("title"),
                "url": item.get("url"),
                "content": item.get("content"),
                "published_date": item.get("published_date")
            })

        if not research_data:
            raise HTTPException(
                404,
                "No recent football stories were found."
            )

        instructions = """
You are the senior football content researcher and
YouTube Shorts strategist for KICKTALE.

BRAND:
KICKTALE - Every Goal Has a Story.

TARGET AUDIENCE:
Global English-speaking football fans.

CONTENT PILLARS:
1. Underdog stories
2. Player stories
3. Football secrets and surprising facts
4. Rivalries and historic moments
5. Tactical stories and football mysteries
6. Major current football developments

YOUR TASK:

Analyse the supplied recent search results and identify
the five strongest YouTube Shorts opportunities.

For every topic:

1. Give it a compelling video title.
2. Explain what happened and why people may care.
3. Identify the emotional hook or curiosity gap.
4. Explain why this topic is timely.
5. Suggest a unique storytelling angle.
6. Identify the facts that still need verification.
7. Include the original source URLs.
8. Score it out of 100.

SCORING:
- Current trend relevance: 25 points
- Audience interest: 20 points
- Emotional storytelling potential: 20 points
- Curiosity and shareability: 20 points
- Competition and originality opportunity: 15 points

IMPORTANT RULES:

- Do not invent football news or statistics.
- Do not treat rumours as confirmed facts.
- Distinguish verified news from speculation.
- Do not claim actual social media trend data unless supplied.
- Avoid generic topics with no unique angle.
- Prefer stories that can be explained in 45-60 seconds.
- Explain the evidence behind every recommendation.
- If evidence is weak, say so.
- Do not promise that any topic will go viral.

Rank the five topics from strongest to weakest.
Finish by selecting ONE recommended topic for KICKTALE.
"""

        response = openai_client.responses.create(
            model=OPENAI_MODEL,
            instructions=instructions,
            input=(
                f"Research period: last {request.days} days.\n"
                f"Football niche: {request.niche}\n\n"
                f"Recent search evidence:\n{research_data}"
            )
        )

        return {
            "brand": "KICKTALE",
            "agent": "Football Trend Researcher",
            "research_period_days": request.days,
            "sources_found": len(research_data),
            "ranked_recommendations": response.output_text,
            "source_material": research_data
        }

    except HTTPException:
        raise

    except Exception as error:
        raise HTTPException(
            status_code=500,
            detail=str(error)
        )
