
import os
import json

from dotenv import load_dotenv
from groq import Groq, RateLimitError
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field


load_dotenv()

router = APIRouter()

APP_VERSION = "1.1.0"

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


def build_prompt(request):
    return f"""
You are the KICKTALE Football Story Selector Agent V1.1.

BRAND: KICKTALE
TAGLINE: Every Goal Has a Story.
PLATFORM: YouTube Shorts
VIDEO LENGTH: 45-60 seconds.

Your task is to select the strongest DISTINCT football
stories using the supplied research and verification reports.

RESEARCH REPORT:
{request.research_report}

VERIFICATION REPORT:
{request.verification_report}

SELECT UP TO {request.number_of_stories} STORIES.

SCORING SYSTEM:

Audience interest: 25 points
Emotional storytelling: 25 points
Uniqueness: 15 points
Evidence reliability: 25 points
Shorts suitability: 10 points

Maximum total: 100 points.

STRICT EDITORIAL RULES:

1. DISTINCT STORY SELECTION

Do not select multiple versions of the same event.

For example:
- A player linked with Manchester United.
- Another headline about the same transfer.
- A manager discussing that same transfer.

These may be one story, not three separate stories.

Prefer different players, clubs, events or story themes.

2. FACTUAL ACCURACY

- Use only information supported by the supplied reports.
- Never invent a player's current club, age, statistics,
  transfer status, dates or achievements.
- If player-club information is uncertain, flag it.
- Do not silently correct unsupported information using
  your own knowledge.
- Do not invent quotations.

3. RUMOUR CONTROL

- A transfer rumour must remain labelled as a rumour.
- REPORTED does not mean CONFIRMED.
- Never describe an unconfirmed transfer as completed.
- Assign higher editorial risk to weakly supported claims.

4. EVIDENCE

- Use the verification report to assess reliability.
- Weak or missing evidence must reduce the evidence score.
- A reputable publisher reporting a rumour does not make
  the rumour a confirmed fact.

5. KICKTALE STORYTELLING

Prefer:
- Underdog journeys.
- Emotional player stories.
- Football rivalries.
- Historic moments.
- Surprising football facts.
- Tactical secrets.
- Major developments with genuine audience interest.

6. SCORE ACCURACY

Use the exact scoring weights above.
The total must equal the sum of all five scores.
Do not exceed the maximum for any category.

7. FACT CHECK WARNINGS

Every selected story must include:
- fact_check_required: true or false
- unsupported_details: list
- editorial_risk: Low, Medium or High

If important facts remain uncertain, set
fact_check_required to true.

8. STORY QUANTITY

Return fewer stories if fewer distinct, suitable stories
are available. Never create extra stories to fill the list.

RETURN VALID JSON ONLY.

Use this structure:

{{
  "selected_stories": [
    {{
      "rank": 1,
      "headline": "Story headline",
      "story_summary": "Evidence-based summary",
      "story_angle": "Central storytelling angle",
      "hook_idea": "Opening line",
      "audience_interest_score": 0,
      "emotional_score": 0,
      "uniqueness_score": 0,
      "evidence_score": 0,
      "shorts_suitability_score": 0,
      "total_score": 0,
      "evidence_status": "REPORTED",
      "editorial_risk": "Medium",
      "fact_check_required": true,
      "unsupported_details": [],
      "selection_reason": "Reason for selection"
    }}
  ],
  "winning_story": {{
    "headline": "Best story headline",
    "reason": "Reason"
  }},
  "rejected_story_warnings": [],
  "editorial_recommendation": "Recommendation"
}}

Return no more than {request.number_of_stories} stories.
"""


def select_stories(request):
    api_key = os.getenv("GROQ_API_KEY")

    if not api_key:
        raise HTTPException(
            status_code=500,
            detail="GROQ_API_KEY is not configured."
        )

    client = Groq(api_key=api_key)

    prompt = build_prompt(request)

    try:
        completion = client.chat.completions.create(
            model=GROQ_MODEL,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are a strict football editorial "
                        "selector. Return valid JSON only. "
                        "Do not invent facts."
                    )
                },
                {
                    "role": "user",
                    "content": prompt
                }
            ],
            temperature=0.1,
            max_tokens=2500
        )

        response_text = (
            completion.choices[0].message.content
        )

        result = json.loads(response_text)

        return validate_selection(
            result,
            request.number_of_stories
        )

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


def validate_selection(result, requested_count):
    stories = result.get("selected_stories", [])

    if not isinstance(stories, list):
        raise HTTPException(
            status_code=502,
            detail="Invalid selected_stories format."
        )

    stories = stories[:requested_count]

    score_fields = [
        ("audience_interest_score", 25),
        ("emotional_score", 25),
        ("uniqueness_score", 15),
        ("evidence_score", 25),
        ("shorts_suitability_score", 10)
    ]

    for index, story in enumerate(stories):
        if not isinstance(story, dict):
            raise HTTPException(
                status_code=502,
                detail="Invalid story format."
            )

        total = 0

        for field, maximum in score_fields:
            try:
                score = int(story.get(field, 0))
            except (TypeError, ValueError):
                score = 0

            score = max(0, min(score, maximum))

            story[field] = score
            total += score

        # Calculate the score ourselves rather than
        # trusting the AI's total.
        story["total_score"] = total
        story["rank"] = index + 1

        if story.get("evidence_status") not in {
            "CONFIRMED",
            "REPORTED",
            "RUMOUR",
            "OPINION",
            "UNVERIFIED"
        }:
            story["evidence_status"] = "UNVERIFIED"

        if story.get("editorial_risk") not in {
            "Low",
            "Medium",
            "High"
        }:
            story["editorial_risk"] = "High"

        if not isinstance(
            story.get("unsupported_details"),
            list
        ):
            story["unsupported_details"] = []

        # Rumours and unverified claims always need
        # additional editorial review.
        if story["evidence_status"] in {
            "RUMOUR",
            "UNVERIFIED"
        }:
            story["fact_check_required"] = True

        if story["unsupported_details"]:
            story["fact_check_required"] = True

        if story.get("fact_check_required") is not True:
            story["fact_check_required"] = False

    # Reorder based on validated scores.
    stories.sort(
        key=lambda story: story["total_score"],
        reverse=True
    )

    for index, story in enumerate(stories):
        story["rank"] = index + 1

    result["selected_stories"] = stories

    # Do not retain an AI-generated winner that differs
    # from the highest-scoring selected story.
    if stories:
        winner = stories[0]

        result["winning_story"] = {
            "headline": winner.get("headline", ""),
            "reason": (
                "Highest validated editorial score "
                "among the selected stories."
            )
        }
    else:
        result["winning_story"] = None

    return result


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
