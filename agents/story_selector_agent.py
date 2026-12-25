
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

Brand: KICKTALE
Tagline: Every Goal Has a Story.
Platform: YouTube Shorts
Video length: 45-60 seconds.

RESEARCH REPORT:
{request.research_report}

VERIFICATION REPORT:
{request.verification_report}

Select up to {request.number_of_stories} DISTINCT stories.

SCORING:
Audience interest: 25 points
Emotional storytelling: 25 points
Uniqueness: 15 points
Evidence reliability: 25 points
Shorts suitability: 10 points

STRICT RULES:

1. Do not select multiple versions of the same event.
2. Prefer different players, clubs, events or themes.
3. Use only facts supported by the supplied reports.
4. Never invent a player's club, statistics, age,
   transfer status, dates or achievements.
5. Do not silently correct unsupported facts.
6. Flag uncertain player-club information.
7. A transfer rumour must remain labelled as a rumour.
8. REPORTED does not mean CONFIRMED.
9. Do not invent quotations.
10. Weak evidence must reduce the evidence score.
11. Give stories with weak evidence higher editorial risk.
12. Return fewer stories if fewer suitable stories exist.
13. Do not create stories to fill the requested quantity.
14. Every selected story must include fact_check_required.
15. Include unsupported_details as a list.
16. Calculate total_score as the sum of the five scores.

Prefer:
- Underdog journeys.
- Emotional player stories.
- Football rivalries.
- Historic moments.
- Surprising football facts.
- Tactical secrets.
- Major football developments.

RETURN VALID JSON ONLY.

Structure:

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
      "selection_reason": "Reason"
    }}
  ],
  "winning_story": {{
    "headline": "Best story",
    "reason": "Reason"
  }},
  "rejected_story_warnings": [],
  "editorial_recommendation": "Recommendation"
}}

Return no more than {request.number_of_stories} stories.
"""


def validate_selection(result, requested_count):
    stories = result.get("selected_stories", [])

    if not isinstance(stories, list):
        raise HTTPException(
            status_code=502,
            detail="Invalid selected_stories format."
        )

    score_fields = [
        ("audience_interest_score", 25),
        ("emotional_score", 25),
        ("uniqueness_score", 15),
        ("evidence_score", 25),
        ("shorts_suitability_score", 10)
    ]

    validated = []

    for story in stories[:requested_count]:
        if not isinstance(story, dict):
            continue

        total = 0

        for field, maximum in score_fields:
            try:
                score = int(story.get(field, 0))
            except (TypeError, ValueError):
                score = 0

            score = max(0, min(score, maximum))
            story[field] = score
            total += score

        story["total_score"] = total

        allowed_statuses = {
            "CONFIRMED",
            "REPORTED",
            "RUMOUR",
            "OPINION",
            "UNVERIFIED"
        }

        status = str(
            story.get("evidence_status", "UNVERIFIED")
        ).upper()

        if status not in allowed_statuses:
            status = "UNVERIFIED"

        story["evidence_status"] = status

        if story.get("editorial_risk") not in {
            "Low", "Medium", "High"
        }:
            story["editorial_risk"] = "High"

        unsupported = story.get("unsupported_details", [])

        if not isinstance(unsupported, list):
            unsupported = []

        story["unsupported_details"] = unsupported

        needs_check = (
            status in {"RUMOUR", "UNVERIFIED"}
            or bool(unsupported)
            or story.get("editorial_risk") in {"Medium", "High"}
        )

        # Never allow the AI to suppress a required warning.
        story["fact_check_required"] = (
            needs_check
            or story.get("fact_check_required") is True
        )

        validated.append(story)

    validated.sort(
        key=lambda story: story["total_score"],
        reverse=True
    )

    for index, story in enumerate(validated):
        story["rank"] = index + 1

    result["selected_stories"] = validated

    if validated:
        winner = validated[0]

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


def select_stories(request):
    api_key = os.getenv("GROQ_API_KEY")

    if not api_key:
        raise HTTPException(
            status_code=500,
            detail="GROQ_API_KEY is not configured."
        )

    client = Groq(api_key=api_key)

    try:
        completion = client.chat.completions.create(
            model=GROQ_MODEL,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are a strict football editorial "
                        "selector. Return valid JSON only. "
                        "Never invent facts."
                    )
                },
                {
                    "role": "user",
                    "content": build_prompt(request)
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
