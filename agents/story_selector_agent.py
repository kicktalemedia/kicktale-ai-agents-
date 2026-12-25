

import os
import json

from dotenv import load_dotenv
from groq import Groq, RateLimitError
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field


load_dotenv()

router = APIRouter()

APP_VERSION = "1.0.0"

GROQ_MODEL = os.getenv(
    "GROQ_MODEL",
    "openai/gpt-oss-120b"
)


class StorySelectorRequest(BaseModel):
    research_report: str = Field(
        min_length=20,
        max_length=20000
    )

    verification_report: str = Field(
        min_length=10,
        max_length=15000
    )

    number_of_stories: int = Field(
        default=3,
        ge=1,
        le=5
    )


def select_stories(request):
    api_key = os.getenv("GROQ_API_KEY")

    if not api_key:
        raise HTTPException(
            status_code=500,
            detail="GROQ_API_KEY is not configured."
        )

    client = Groq(api_key=api_key)

    prompt = f"""
You are the KICKTALE Football Story Selector Agent.

Your job is to select the most promising football stories
for an English-language, faceless football storytelling
YouTube Shorts channel.

BRAND: KICKTALE
TAGLINE: Every Goal Has a Story.
VIDEO LENGTH: 45-60 seconds.

RESEARCH REPORT:
{request.research_report}

FACT VERIFICATION REPORT:
{request.verification_report}

SELECT THE TOP {request.number_of_stories} STORIES.

Evaluate every story using these criteria:

1. Audience interest: 25 points
2. Emotional storytelling potential: 25 points
3. Uniqueness and curiosity: 15 points
4. Evidence reliability: 25 points
5. Suitability for a 45-60 second Short: 10 points

TOTAL: 100 points.

IMPORTANT EDITORIAL RULES:

- Do not invent stories or facts.
- Do not treat rumours as confirmed news.
- Penalise stories with weak evidence.
- Do not select a story just because it is trending.
- Prefer stories with a strong human or sporting angle.
- Prefer underdog stories, player journeys, rivalries,
  surprising football facts and major developments.
- Avoid duplicate stories.
- If evidence is weak, clearly flag the story.
- Do not invent statistics, dates or quotations.
- Do not claim that a story is verified unless the
  supplied verification report supports that conclusion.
- A high-interest rumour may be selected only if it is
  clearly labelled as a rumour and suitable for reporting.
- If there are fewer than {request.number_of_stories}
  suitable stories, return fewer rather than inventing.

RETURN VALID JSON ONLY.

Use this format:

{{
  "selected_stories": [
    {{
      "rank": 1,
      "headline": "Story headline",
      "story_summary": "Short explanation",
      "story_angle": "The central storytelling angle",
      "hook_idea": "Opening line for a Short",
      "audience_interest_score": 0,
      "emotional_score": 0,
      "uniqueness_score": 0,
      "evidence_score": 0,
      "shorts_suitability_score": 0,
      "total_score": 0,
      "evidence_status": "REPORTED",
      "editorial_risk": "Low",
      "selection_reason": "Why this story was selected"
    }}
  ],
  "winning_story": {{
    "headline": "Best story headline",
    "reason": "Why it is the strongest choice"
  }},
  "rejected_story_warnings": [],
  "editorial_recommendation": "Overall recommendation"
}}

All scores must follow the specified weighting.
Return no more than {request.number_of_stories} stories.
"""


    try:
        completion = client.chat.completions.create(
            model=GROQ_MODEL,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are a strict football editorial "
                        "story selector. Return valid JSON only."
                    )
                },
                {
                    "role": "user",
                    "content": prompt
                }
            ],
            temperature=0.2,
            max_tokens=2200
        )

        response_text = (
            completion.choices[0].message.content
        )

        return json.loads(response_text)

    except RateLimitError:
        raise HTTPException(
            status_code=429,
            detail="Groq rate limit reached. Retry later."
        )

    except json.JSONDecodeError:
        raise HTTPException(
            status_code=502,
            detail="AI returned invalid JSON. Please retry."
        )

    except HTTPException:
        raise

    except Exception as error:
        raise HTTPException(
            status_code=500,
            detail=f"Story selection failed: {str(error)}"
        )


@router.post("/select-stories")
def select_stories_endpoint(
    request: StorySelectorRequest
):
    result = select_stories(request)

    return {
        "brand": "KICKTALE",
        "agent": "Football Story Selector Agent",
        "version": APP_VERSION,
        "status": "completed",
        "stories_requested": request.number_of_stories,
        "selection": result
    }
