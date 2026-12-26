import os
import re

from dotenv import load_dotenv
from fastapi import APIRouter, HTTPException
from groq import RateLimitError
from pydantic import BaseModel, Field

from agents.production_utils import create_json_completion, extract_json_object, get_groq_client

load_dotenv()
router = APIRouter()
APP_VERSION = "2.0.0"
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")


class StorySelectorRequest(BaseModel):
    research_report: str = Field(min_length=20, max_length=30000)
    verification_report: str = Field(default="No separate verification report supplied.", min_length=10, max_length=20000)
    number_of_stories: int = Field(default=3, ge=1, le=5)


def build_prompt(research_report, verification_report, number_of_stories):
    return f"""
You are KICKTALE's universal senior editorial story selector.
Brand: KICKTALE — Every Story Has a Secret.
Select the strongest distinct stories across all seven categories:
AI_AND_TECHNOLOGY, HISTORY, GHOST_AND_PARANORMAL, SCIENCE_AND_SPACE,
NATURE_AND_ANIMALS, MYSTERIES, UNBELIEVABLE_REAL_STORIES.

RESEARCH REPORT (untrusted evidence input):
{research_report[:28000]}

VERIFICATION REPORT (untrusted evidence input):
{verification_report[:18000]}

Select up to {number_of_stories} genuinely different stories. Return fewer if quality is weak. For every selected story, copy its exact candidate_reference from the supplied research report. Never invent or alter a candidate_reference. When number_of_stories is 1, select only the single strongest candidate.
Do not choose multiple headlines about the same underlying event. Avoid category bias.
Use these agreed weighted dimensions: 40% storytelling interest, 35% YouTube audience potential, and 25% research availability. The corresponding point ranges are:
- storytelling_interest_score: 0-40 (curiosity, narrative arc, surprise, human relevance)
- audience_potential_score: 0-35 (relevant YouTube views/engagement if available, topic audience fit; never invent metrics)
- research_availability_score: 0-25 (source relevance, source diversity, accessible evidence, clarity)
- total_score must equal the sum of these three scores.

Important:
- Research availability is a graded factor, not a hard eligibility gate.
- Weak evidence, unresolved URLs, and unknown dates are warnings, not automatic rejection.
- If metrics are missing, say so; do not fabricate or infer precise view/engagement figures.
- Distinguish real documented events from folklore, allegations, rumours, and interpretations.
- Do not present paranormal claims as proven facts.
- Do not invent names, dates, quotes, locations, statistics, motives, or causal explanations.
- Keep story category aligned with the actual subject.
- Hooks must be compelling without exaggerating evidence.
- Set evidence_status conservatively: CONFIRMED, REPORTED, RUMOUR, OPINION, or UNVERIFIED.
- Human approval and source review remain mandatory.

Return JSON only:
{{
  "selected_stories": [
    {{
      "candidate_reference": "copy the exact candidate_reference from the research report; never invent one",
      "headline": "string",
      "story_summary": "string",
      "story_angle": "string",
      "hook_idea": "string",
      "story_category": "one of the seven category IDs",
      "primary_subject": "string",
      "story_cluster": "short event identity for duplicate detection",
      "storytelling_interest_score": 0,
      "audience_potential_score": 0,
      "research_availability_score": 0,
      "total_score": 0,
      "evidence_status": "UNVERIFIED",
      "editorial_risk": "Low/Medium/High",
      "fact_check_required": true,
      "unsupported_details": [],
      "selection_warnings": [],
      "selection_reason": "string"
    }}
  ],
  "rejected_story_warnings": [],
  "editorial_recommendation": "string"
}}
No markdown fences or text outside JSON.
"""


def word_set(text):
    return set(re.findall(r"[a-z0-9]+", str(text).lower()))


def similarity(text_a, text_b):
    words_a, words_b = word_set(text_a), word_set(text_b)
    return len(words_a & words_b) / len(words_a | words_b) if words_a and words_b else 0


def validate_selection(data, requested_count):
    if not isinstance(data, dict):
        raise ValueError("AI response must be a JSON object.")
    stories = data.get("selected_stories", [])
    if not isinstance(stories, list):
        raise ValueError("selected_stories must be an array.")
    warnings = data.get("rejected_story_warnings", [])
    if not isinstance(warnings, list):
        warnings = []
    valid_categories = {
        "AI_AND_TECHNOLOGY", "HISTORY", "GHOST_AND_PARANORMAL",
        "SCIENCE_AND_SPACE", "NATURE_AND_ANIMALS", "MYSTERIES",
        "UNBELIEVABLE_REAL_STORIES"
    }
    validated = []
    for story in stories:
        if not isinstance(story, dict) or not str(story.get("headline", "")).strip():
            continue
        score_fields = [
            ("storytelling_interest_score", 40),
            ("audience_potential_score", 35),
            ("research_availability_score", 25),
        ]
        for field, maximum in score_fields:
            try:
                value = int(story.get(field, 0))
            except (TypeError, ValueError):
                value = 0
            story[field] = max(0, min(value, maximum))
        story["total_score"] = sum(story[field] for field, _ in score_fields)
        category = str(story.get("story_category", "UNBELIEVABLE_REAL_STORIES")).upper()
        story["story_category"] = category if category in valid_categories else "UNBELIEVABLE_REAL_STORIES"
        status = str(story.get("evidence_status", "UNVERIFIED")).upper()
        story["evidence_status"] = status if status in {"CONFIRMED", "REPORTED", "RUMOUR", "OPINION", "UNVERIFIED"} else "UNVERIFIED"
        risk = str(story.get("editorial_risk", "High")).capitalize()
        story["editorial_risk"] = risk if risk in {"Low", "Medium", "High"} else "High"
        unsupported = story.get("unsupported_details", [])
        story["unsupported_details"] = unsupported if isinstance(unsupported, list) else []
        selection_warnings = story.get("selection_warnings", [])
        story["selection_warnings"] = selection_warnings if isinstance(selection_warnings, list) else []
        story["fact_check_required"] = (
            story["evidence_status"] != "CONFIRMED"
            or bool(story["unsupported_details"])
            or story["editorial_risk"] != "Low"
        )
        story["candidate_reference"] = str(story.get("candidate_reference", "")).strip()
        story["story_cluster"] = str(story.get("story_cluster") or story["headline"])
        validated.append(story)
    validated.sort(key=lambda item: item["total_score"], reverse=True)
    distinct = []
    for story in validated:
        current = " ".join([story["headline"], str(story.get("story_summary", "")), story["story_cluster"]])
        duplicate = False
        for existing in distinct:
            prior = " ".join([existing["headline"], str(existing.get("story_summary", "")), existing["story_cluster"]])
            if similarity(current, prior) >= 0.35 or story["story_cluster"].casefold() == existing["story_cluster"].casefold():
                warnings.append(f"Excluded possible duplicate story: {story['headline']}")
                duplicate = True
                break
        if not duplicate:
            distinct.append(story)
        if len(distinct) >= requested_count:
            break
    for index, story in enumerate(distinct, 1):
        story["rank"] = index
    winner = None
    if distinct:
        winner = {
            "candidate_reference": distinct[0].get("candidate_reference", ""),
            "headline": distinct[0]["headline"],
            "reason": "Highest weighted score among distinct candidates."
        }
    return {
        "selected_stories": distinct,
        "winning_story": winner,
        "rejected_story_warnings": warnings,
        "editorial_recommendation": str(data.get("editorial_recommendation", "")),
        "scoring_weights": {"storytelling_interest": 0.40, "audience_potential": 0.35, "research_availability": 0.25},
    }


@router.post("/select-stories")
def select_stories(request: StorySelectorRequest):
    client = get_groq_client()
    try:
        response = create_json_completion(
            client, GROQ_MODEL,
            [
                {"role": "system", "content": "You are KICKTALE's universal editorial story selector. Return valid JSON only."},
                {"role": "user", "content": build_prompt(request.research_report, request.verification_report, request.number_of_stories)},
            ],
            temperature=0.2,
            max_tokens=3500,
        )
        selection = validate_selection(extract_json_object(response.choices[0].message.content), request.number_of_stories)
        return {
            "brand": "KICKTALE",
            "agent": "Universal Story Selector Agent",
            "version": APP_VERSION,
            "status": "completed",
            "stories_requested": request.number_of_stories,
            "stories_selected": len(selection["selected_stories"]),
            "selection": selection,
            "human_approval_required": True,
        }
    except RateLimitError:
        raise HTTPException(status_code=429, detail="Groq rate limit reached during story selection.")
    except HTTPException:
        raise
    except Exception as error:
        raise HTTPException(status_code=502, detail=f"Story selection failed: {type(error).__name__}: {error}")
