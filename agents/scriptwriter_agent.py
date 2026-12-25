
import os
import json
import re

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


class ScriptwriterRequest(BaseModel):
    headline: str = Field(min_length=5)
    story_summary: str = Field(min_length=20)
    story_angle: str = Field(min_length=5)
    hook_idea: str = Field(min_length=5)

    evidence_status: str = "UNVERIFIED"
    verification_report: str = Field(min_length=10)

    unsupported_details: list[str] = Field(default_factory=list)

    target_duration: int = Field(default=55, ge=45, le=60)


def build_prompt(request):

    return f"""
You are the KICKTALE Cinematic Football Scriptwriter Agent.

BRAND:
KICKTALE – Every Goal Has a Story.

YOUR TASK:
Write an engaging, cinematic football YouTube Shorts script.

SELECTED STORY:
Headline: {request.headline}

Summary:
{request.story_summary}

Story angle:
{request.story_angle}

Suggested hook:
{request.hook_idea}

Evidence status:
{request.evidence_status}

Verification report:
{request.verification_report[:7000]}

Unsupported details:
{json.dumps(request.unsupported_details)}

Target duration:
{request.target_duration} seconds.

SCRIPT REQUIREMENTS:

1. VIDEO FORMAT
- Vertical YouTube Shorts.
- Target duration: {request.target_duration} seconds.
- Approximately 110–135 spoken words.
- Natural English narration.
- Suitable for cinematic AI voiceover.

2. STORY STRUCTURE

HOOK (0–3 seconds):
Start with a powerful curiosity-driven opening.

CONTEXT:
Introduce the player, club or event.

DEVELOPMENT:
Explain the important events and build emotional interest.

TURNING POINT:
Present the most surprising or meaningful moment.

ENDING:
Finish with a memorable conclusion or question.

3. FACTUAL ACCURACY
- Use only facts supported by the supplied information.
- Never invent statistics, dates, quotes or events.
- Never present rumours as confirmed transfers.
- Never invent a player's identity.
- Never invent a dramatic backstory.
- If evidence is insufficient, clearly state this in warnings.
- Do not invent facts to reach the target duration.

4. VISUAL PLANNING

Create 6–8 scenes.

For every scene include:
- Approximate timestamp.
- Narration.
- Visual description.
- On-screen caption.
- Visual asset type.

Use only:
AI_GENERATED,
LICENSED_STOCK,
PUBLIC_DOMAIN,
ORIGINAL_GRAPHIC,
or FOOTAGE_REQUIRING_LICENSE.

Do not recommend unauthorized broadcast footage.

5. VOICEOVER
- Write narration in natural spoken English.
- Avoid difficult words and unnecessary statistics.
- Use short, powerful sentences.
- Do not include scene directions in narration.

6. FINAL REVIEW
Include:
- Estimated duration.
- Approximate spoken word count.
- Evidence status.
- Claims requiring human review.
- Editorial warnings.

Return ONLY valid JSON in this structure:

{{
  "headline": "",
  "video_format": "YouTube Shorts",
  "target_duration_seconds": {request.target_duration},
  "estimated_duration_seconds": 0,
  "word_count": 0,
  "evidence_status": "",
  "script": {{
    "hook": "",
    "context": "",
    "development": "",
    "turning_point": "",
    "ending": "",
    "full_narration": ""
  }},
  "scenes": [
    {{
      "scene_number": 1,
      "timestamp": "0-5 seconds",
      "narration": "",
      "visual_description": "",
      "on_screen_caption": "",
      "visual_asset_type": "AI_GENERATED"
    }}
  ],
  "claims_requiring_human_review": [],
  "editorial_warnings": [],
  "production_notes": [],
  "human_approval_required": true
}}

Do not include markdown fences or explanations outside JSON.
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


def validate_script(data, request):

    if not isinstance(data, dict):
        raise ValueError("AI response must be a JSON object.")

    data["headline"] = request.headline
    data["video_format"] = "YouTube Shorts"
    data["target_duration_seconds"] = request.target_duration

    allowed_statuses = [
        "CONFIRMED",
        "REPORTED",
        "RUMOUR",
        "OPINION",
        "UNVERIFIED"
    ]

    evidence_status = str(
        data.get("evidence_status", request.evidence_status)
    ).upper()

    if evidence_status not in allowed_statuses:
        evidence_status = "UNVERIFIED"

    data["evidence_status"] = evidence_status

    script = data.get("script", {})

    if not isinstance(script, dict):
        raise ValueError("Invalid script structure.")

    narration = str(script.get("full_narration", "")).strip()

    if not narration:
        raise ValueError("The AI did not generate narration.")

    word_count = len(narration.split())

    data["word_count"] = word_count

    data["estimated_duration_seconds"] = round(
        word_count / 2.3
    )

    scenes = data.get("scenes", [])

    if not isinstance(scenes, list):
        scenes = []

    allowed_visual_types = [
        "AI_GENERATED",
        "LICENSED_STOCK",
        "PUBLIC_DOMAIN",
        "ORIGINAL_GRAPHIC",
        "FOOTAGE_REQUIRING_LICENSE"
    ]

    for scene in scenes:

        if not isinstance(scene, dict):
            continue

        asset_type = str(
            scene.get("visual_asset_type", "AI_GENERATED")
        ).upper()

        if asset_type not in allowed_visual_types:
            asset_type = "AI_GENERATED"

        scene["visual_asset_type"] = asset_type

    data["scenes"] = scenes

    review_claims = data.get(
        "claims_requiring_human_review", []
    )

    if not isinstance(review_claims, list):
        review_claims = []

    # Uncertain stories must be reviewed before production.
    if evidence_status in ["REPORTED", "RUMOUR", "UNVERIFIED"]:
        review_claims.append(
            "Review the underlying story and supporting evidence before production."
        )

    review_claims.extend(request.unsupported_details)

    data["claims_requiring_human_review"] = list(
        dict.fromkeys(review_claims)
    )

    warnings = data.get("editorial_warnings", [])

    if not isinstance(warnings, list):
        warnings = []

    if word_count < 90 or word_count > 150:
        warnings.append(
            "Narration word count is outside the recommended range. Review pacing."
        )

    if len(scenes) < 6 or len(scenes) > 8:
        warnings.append(
            "Scene count should normally be between 6 and 8."
        )

    data["editorial_warnings"] = warnings

    data["human_approval_required"] = True

    return data


@router.post("/write-script")
def write_script(request: ScriptwriterRequest):

    api_key = os.getenv("GROQ_API_KEY")

    if not api_key:
        raise HTTPException(
            status_code=500,
            detail="GROQ_API_KEY is not configured."
        )

    client = Groq(api_key=api_key)

    prompt = build_prompt(request)

    try:

        response = client.chat.completions.create(
            model=GROQ_MODEL,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are a professional cinematic football "
                        "scriptwriter. Return valid JSON only."
                    )
                },
                {
                    "role": "user",
                    "content": prompt
                }
            ],
            temperature=0.5,
            max_tokens=3500,
            response_format={"type": "json_object"}
        )

        ai_text = response.choices[0].message.content

        ai_data = extract_json(ai_text)

        final_script = validate_script(
            ai_data,
            request
        )

        return {
            "brand": "KICKTALE",
            "agent": "Football Scriptwriter Agent",
            "version": APP_VERSION,
            "status": "completed",
            "script": final_script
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
            detail=f"Script generation failed: {str(error)}"
        )
