
import os
import json
import re
from itertools import combinations

from dotenv import load_dotenv
from groq import Groq, RateLimitError
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

load_dotenv()

router = APIRouter()

APP_VERSION = "1.2.0"

GROQ_MODEL = os.getenv(
    "GROQ_MODEL",
    "openai/gpt-oss-120b"
)


class StorySelectorRequest(BaseModel):
    research_report: str = Field(min_length=20)
    verification_report: str = Field(min_length=20)
    number_of_stories: int = Field(default=3, ge=1, le=5)


def build_prompt(research_report, verification_report, number_of_stories):
    return f"""
You are the KICKTALE Football Story Selector Agent.

Your task is to select the strongest football storytelling topics
for short-form videos.

BRAND:
KICKTALE – Every Goal Has a Story.

RESEARCH REPORT:
{research_report[:10000]}

FACT VERIFICATION REPORT:
{verification_report[:10000]}

NUMBER OF STORIES REQUESTED:
{number_of_stories}

IMPORTANT EDITORIAL RULES:

1. STORY DIVERSITY
- Prefer stories from different football topics.
- Do not select multiple stories about the same transfer rumour.
- Do not present different angles of one news event as separate stories.
- Prefer variety: player stories, historic moments, rivalries,
  tactical stories, major developments and transfer news.
- If there are not enough genuinely different stories, return fewer.
- Never invent a story just to fill the requested number.

2. FACTUAL ACCURACY
- Use only information supported by the supplied reports.
- Never invent player clubs, statistics, dates, quotations or events.
- Do not turn speculation into confirmed news.
- If a detail is not supported, put it in unsupported_details.
- Do not create an emotional backstory without evidence.

3. TRANSFER RUMOURS
- Clearly identify transfer links as rumours or reports.
- A reported transfer is not an agreed or completed transfer.
- Never imply that a player has signed for a club without evidence.

4. STORYTELLING
- Choose topics with strong audience interest.
- Prefer emotional, surprising, historical or dramatic stories
  when the evidence supports them.
- Hooks must be engaging but must not exaggerate the evidence.

5. SCORING
Give each story these scores:
- audience_interest_score: maximum 25
- emotional_score: maximum 25
- uniqueness_score: maximum 15
- evidence_score: maximum 25
- shorts_suitability_score: maximum 10

total_score must equal the sum of the five scores.

6. FACT-CHECKING
- REPORTED, RUMOUR and UNVERIFIED stories must have
  fact_check_required = true.
- Any story with unsupported details must have
  fact_check_required = true.
- CONFIRMED must only be used when the verification report
  explicitly supports that classification.
- Do not label a story Low risk merely because it is popular.

Return ONLY valid JSON using this structure:

{{
  "selected_stories": [
    {{
      "headline": "Story headline",
      "story_summary": "Short factual summary",
      "story_angle": "The storytelling approach",
      "hook_idea": "Opening hook for a Short",
      "story_category": "Player Story / Transfer / History / Rivalry / Tactics / Current News",
      "primary_subject": "Main player, club or event",
      "story_cluster": "Short description identifying the underlying event",
      "audience_interest_score": 0,
      "emotional_score": 0,
      "uniqueness_score": 0,
      "evidence_score": 0,
      "shorts_suitability_score": 0,
      "total_score": 0,
      "evidence_status": "CONFIRMED / REPORTED / RUMOUR / OPINION / UNVERIFIED",
      "editorial_risk": "Low / Medium / High",
      "fact_check_required": true,
      "unsupported_details": [],
      "selection_reason": "Why this story deserves selection"
    }}
  ],
  "rejected_story_warnings": [],
  "editorial_recommendation": "Overall recommendation"
}}

Do not include markdown fences or explanations outside the JSON.
"""


def extract_json(text):
    text = text.strip()

    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)

    start = text.find("{")
    end = text.rfind("}")

    if start == -1 or end == -1:
        raise ValueError("No valid JSON object found.")

    return json.loads(text[start:end + 1])


def word_set(text):
    return set(re.findall(r"[a-z0-9]+", str(text).lower()))


def similarity(text_a, text_b):
    words_a = word_set(text_a)
    words_b = word_set(text_b)

    if not words_a or not words_b:
        return 0

    return len(words_a & words_b) / len(words_a | words_b)


def validate_selection(data, requested_count):
    if not isinstance(data, dict):
        raise ValueError("AI response must be a JSON object.")

    stories = data.get("selected_stories", [])

    if not isinstance(stories, list):
        stories = []

    validated = []
    warnings = data.get("rejected_story_warnings", [])

    if not isinstance(warnings, list):
        warnings = []

    for story in stories:
        if not isinstance(story, dict):
            continue

        headline = str(story.get("headline", "")).strip()

        if not headline:
            continue

        score_fields = [
            ("audience_interest_score", 25),
            ("emotional_score", 25),
            ("uniqueness_score", 15),
            ("evidence_score", 25),
            ("shorts_suitability_score", 10)
        ]

        scores = {}

        for field, maximum in score_fields:
            try:
                value = int(story.get(field, 0))
            except (TypeError, ValueError):
                value = 0

            scores[field] = max(0, min(value, maximum))

        story.update(scores)

        story["total_score"] = sum(scores.values())

        allowed_statuses = [
            "CONFIRMED",
            "REPORTED",
            "RUMOUR",
            "OPINION",
            "UNVERIFIED"
        ]

        evidence_status = str(
            story.get("evidence_status", "UNVERIFIED")
        ).upper()

        if evidence_status not in allowed_statuses:
            evidence_status = "UNVERIFIED"

        story["evidence_status"] = evidence_status

        allowed_risks = ["Low", "Medium", "High"]

        editorial_risk = str(
            story.get("editorial_risk", "High")
        ).capitalize()

        if editorial_risk not in allowed_risks:
            editorial_risk = "High"

        story["editorial_risk"] = editorial_risk

        unsupported = story.get("unsupported_details", [])

        if not isinstance(unsupported, list):
            unsupported = []

        story["unsupported_details"] = unsupported

        # Reported stories and uncertain claims always need checking.
        fact_check_required = (
            evidence_status in [
                "REPORTED",
                "RUMOUR",
                "UNVERIFIED"
            ]
            or bool(unsupported)
            or editorial_risk in ["Medium", "High"]
        )

        story["fact_check_required"] = fact_check_required

        story["story_category"] = str(
            story.get("story_category", "Current News")
        )

        story["primary_subject"] = str(
            story.get("primary_subject", "Not specified")
        )

        story["story_cluster"] = str(
            story.get("story_cluster", headline)
        )

        validated.append(story)

    # Sort by score before checking for duplicate story angles.
    validated.sort(
        key=lambda item: item["total_score"],
        reverse=True
    )

    distinct_stories = []

    for story in validated:
        duplicate = False

        for existing in distinct_stories:
            comparison_a = (
                story["headline"] + " " +
                story["story_summary"] + " " +
                story["story_cluster"]
            )

            comparison_b = (
                existing["headline"] + " " +
                existing["story_summary"] + " " +
                existing["story_cluster"]
            )

            if similarity(comparison_a, comparison_b) >= 0.35:
                duplicate = True
                warnings.append(
                    f"Excluded possible duplicate story: {story['headline']}"
                )
                break

            # Same underlying event or story cluster.
            if (
                story["story_cluster"].lower().strip()
                == existing["story_cluster"].lower().strip()
            ):
                duplicate = True
                warnings.append(
                    f"Excluded repeated story angle: {story['headline']}"
                )
                break

        if not duplicate:
            distinct_stories.append(story)

        if len(distinct_stories) >= requested_count:
            break

    # Assign final ranks.
    for index, story in enumerate(distinct_stories, start=1):
        story["rank"] = index

    winning_story = None

    if distinct_stories:
        winning_story = {
            "headline": distinct_stories[0]["headline"],
            "reason": "Highest validated score among the distinct selected stories."
        }

    return {
        "selected_stories": distinct_stories,
        "winning_story": winning_story,
        "rejected_story_warnings": warnings,
        "editorial_recommendation": str(
            data.get("editorial_recommendation", "")
        )
    }


@router.post("/select-stories")
def select_stories(request: StorySelectorRequest):

    api_key = os.getenv("GROQ_API_KEY")

    if not api_key:
        raise HTTPException(
            status_code=500,
            detail="GROQ_API_KEY is not configured."
        )

    client = Groq(api_key=api_key)

    prompt = build_prompt(
        request.research_report,
        request.verification_report,
        request.number_of_stories
    )

    try:
        response = client.chat.completions.create(
            model=GROQ_MODEL,
            messages=[
                {
                    "role": "system",
                    "content": "You are a strict football editorial story selector. Return valid JSON only."
                },
                {
                    "role": "user",
                    "content": prompt
                }
            ],
            temperature=0.2,
            max_tokens=3000,
            response_format={"type": "json_object"}
        )

        ai_text = response.choices[0].message.content
        ai_data = extract_json(ai_text)

        selection = validate_selection(
            ai_data,
            request.number_of_stories
        )

        return {
            "brand": "KICKTALE",
            "agent": "Football Story Selector Agent",
            "version": APP_VERSION,
            "status": "completed",
            "stories_requested": request.number_of_stories,
            "stories_selected": len(selection["selected_stories"]),
            "selection": selection
        }

    except RateLimitError:
        raise HTTPException(
            status_code=429,
            detail="Groq rate limit reached. Please try again later."
        )

    except HTTPException:
        raise

    except Exception as error:
        raise HTTPException(
            status_code=500,
            detail=f"Story selection failed: {str(error)}"
        )
