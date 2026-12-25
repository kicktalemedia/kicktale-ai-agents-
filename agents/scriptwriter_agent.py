
import os
import json
import re
from difflib import SequenceMatcher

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


class ScriptwriterRequest(BaseModel):
    headline: str = Field(min_length=5)
    story_summary: str = Field(min_length=20)
    story_angle: str = Field(min_length=5)
    hook_idea: str = Field(min_length=5)

    evidence_status: str = "UNVERIFIED"

    verification_report: str = Field(min_length=10)

    unsupported_details: list[str] = Field(
        default_factory=list
    )

    target_duration: int = Field(
        default=55,
        ge=45,
        le=60
    )


def build_prompt(request):

    return f"""
You are the KICKTALE Cinematic Football Scriptwriter Agent.

BRAND:
KICKTALE – Every Goal Has a Story.

YOUR TASK:
Create an engaging, accurate and cinematic football
YouTube Shorts script.

SELECTED STORY:
{request.headline}

STORY SUMMARY:
{request.story_summary}

STORY ANGLE:
{request.story_angle}

SUGGESTED HOOK:
{request.hook_idea}

EVIDENCE STATUS:
{request.evidence_status}

VERIFICATION REPORT:
{request.verification_report[:8000]}

UNSUPPORTED DETAILS:
{json.dumps(request.unsupported_details)}

TARGET DURATION:
{request.target_duration} seconds.

==================================================
1. STRICT FACTUAL ACCURACY
==================================================

The verification report is your factual reference.

- Use only claims supported by the supplied evidence.
- Never invent dates, scores, statistics, transfer fees,
  quotations, player identities or match events.
- Do not assume that a suggested story angle is factual.
- Do not present rumours as confirmed transfers.
- Do not invent a player's personal struggles or emotions.
- Do not invent a dramatic turning point.
- If a claim is not supported, omit it or flag it.
- If evidence is insufficient, explain this in warnings.
- Do not use general knowledge to override the supplied
  verification report.

IMPORTANT:
A story marked CONFIRMED does not mean every possible
detail about that story is confirmed.

==================================================
2. STORY STRUCTURE
==================================================

Create a 45–60 second script.

HOOK:
A strong curiosity-driven opening.

CONTEXT:
Introduce the player, club or event.

DEVELOPMENT:
Explain the important events.

TURNING POINT:
Describe the verified defining moment.

ENDING:
Deliver a memorable conclusion or question.

Use natural spoken English.

Aim for approximately 105–135 spoken words.
Do not invent facts to reach the word target.

==================================================
3. SCENE PLANNING
==================================================

Create 6–8 scenes.

Each scene must contain:
- Scene number
- Timestamp
- Narration
- Visual description
- On-screen caption
- Visual asset type

IMPORTANT:
- Scene narration must be a segment of the full narration.
- Do not repeat the same narration in multiple scenes.
- Keep scenes in chronological order where appropriate.
- Do not show an event that did not happen.
- Do not portray AI-generated imagery as authentic
  historical match footage.
- Do not suggest unlicensed broadcast footage as
  ready-to-use material.

Allowed visual asset types:

AI_GENERATED
LICENSED_STOCK
PUBLIC_DOMAIN
ORIGINAL_GRAPHIC
FOOTAGE_REQUIRING_LICENSE

==================================================
4. COPYRIGHT AND VISUAL SAFETY
==================================================

Never recommend unauthorized use of:
- Television broadcasts
- Match highlights
- Copyrighted photographs
- Club promotional footage

If a specific historical match moment is important,
recommend an original graphic or licensed footage.

AI-generated historical recreations must not be
presented as genuine archival footage.

==================================================
5. HUMAN FACT CHECKING
==================================================

Include important claims requiring human review.

Always flag specific:
- Dates
- Transfer fees
- Match scores
- Goal statistics
- Records
- Historical milestones
- Direct quotations
- Player career details

Flag these for final source checking, even when
the supplied verification report supports them.

If the story is REPORTED, RUMOUR or UNVERIFIED,
clearly flag the entire story for human review.

==================================================
6. OUTPUT FORMAT
==================================================

Return ONLY valid JSON.

Use this structure:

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
      "timestamp": "0-6 seconds",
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


def normalize_text(text):

    text = str(text).lower()

    text = re.sub(r"[^a-z0-9\s]", "", text)

    return " ".join(text.split())


def similar_text(text_a, text_b):

    a = normalize_text(text_a)
    b = normalize_text(text_b)

    if not a or not b:
        return False

    return SequenceMatcher(None, a, b).ratio() >= 0.90


def find_review_items(narration):

    review_items = []

    # Dates, years, numerical statistics and amounts.
    patterns = [
        r"\b\d{1,2}(?:st|nd|rd|th)?\s+"
        r"(?:January|February|March|April|May|June|"
        r"July|August|September|October|November|December)"
        r"\s+\d{4}\b",

        r"\b(?:January|February|March|April|May|June|"
        r"July|August|September|October|November|December)"
        r"\s+\d{1,2}(?:st|nd|rd|th)?,?\s+\d{4}\b",

        r"\b(?:19|20)\d{2}\b",

        r"\b\d+(?:\.\d+)?\s*"
        r"(?:million|billion|thousand|goals?|matches?|"
        r"games?|years?|consecutive|percent|%)\b",

        r"£\s?\d+(?:\.\d+)?\s*(?:million|m|thousand|k)?",

        r"€\s?\d+(?:\.\d+)?\s*(?:million|m|thousand|k)?",

        r"\$\s?\d+(?:\.\d+)?\s*(?:million|m|thousand|k)?"
    ]

    for pattern in patterns:

        matches = re.findall(
            pattern,
            narration,
            flags=re.IGNORECASE
        )

        review_items.extend(matches)

    return list(dict.fromkeys(review_items))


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
        data.get(
            "evidence_status",
            request.evidence_status
        )
    ).upper()

    if evidence_status not in allowed_statuses:
        evidence_status = "UNVERIFIED"

    data["evidence_status"] = evidence_status

    script = data.get("script", {})

    if not isinstance(script, dict):
        raise ValueError("Invalid script structure.")

    narration = str(
        script.get("full_narration", "")
    ).strip()

    if not narration:
        raise ValueError("No narration was generated.")

    word_count = len(narration.split())

    data["word_count"] = word_count

    data["estimated_duration_seconds"] = round(
        word_count / 2.3
    )

    data["script"] = script

    # Validate scenes.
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

    valid_scenes = []
    warnings = data.get("editorial_warnings", [])

    if not isinstance(warnings, list):
        warnings = []

    previous_narrations = []

    for scene in scenes:

        if not isinstance(scene, dict):
            continue

        scene_narration = str(
            scene.get("narration", "")
        ).strip()

        if not scene_narration:
            warnings.append(
                "A scene has missing narration."
            )
            continue

        # Detect repeated narration.
        duplicate = any(
            similar_text(scene_narration, previous)
            for previous in previous_narrations
        )

        if duplicate:
            warnings.append(
                f"Possible repeated narration in scene "
                f"{scene.get('scene_number', '?')}."
            )

        previous_narrations.append(scene_narration)

        asset_type = str(
            scene.get(
                "visual_asset_type",
                "AI_GENERATED"
            )
        ).upper()

        if asset_type not in allowed_visual_types:
            asset_type = "AI_GENERATED"

        scene["visual_asset_type"] = asset_type

        valid_scenes.append(scene)

    data["scenes"] = valid_scenes

    if len(valid_scenes) < 6 or len(valid_scenes) > 8:
        warnings.append(
            "The script should normally contain 6–8 scenes."
        )

    # Review important numerical and historical details.
    review_claims = data.get(
        "claims_requiring_human_review",
        []
    )

    if not isinstance(review_claims, list):
        review_claims = []

    review_claims.extend(
        find_review_items(narration)
    )

    review_claims.extend(
        request.unsupported_details
    )

    if evidence_status in [
        "REPORTED",
        "RUMOUR",
        "UNVERIFIED"
    ]:
        review_claims.append(
            "Review the entire story against reliable sources "
            "before production."
        )

    data["claims_requiring_human_review"] = list(
        dict.fromkeys(review_claims)
    )

    production_notes = data.get(
        "production_notes",
        []
    )

    if not isinstance(production_notes, list):
        production_notes = []

    for scene in valid_scenes:

        if scene["visual_asset_type"] == "FOOTAGE_REQUIRING_LICENSE":

            production_notes.append(
                "Obtain appropriate licensing before using "
                "broadcast or copyrighted footage."
            )

    data["production_notes"] = list(
        dict.fromkeys(production_notes)
    )

    if word_count < 90 or word_count > 150:
        warnings.append(
            "Narration word count is outside the recommended "
            "90–150 word range. Review pacing."
        )

    data["editorial_warnings"] = list(
        dict.fromkeys(warnings)
    )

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
                        "You are a strict professional football "
                        "scriptwriter. Accuracy is more important "
                        "than drama. Return valid JSON only."
                    )
                },
                {
                    "role": "user",
                    "content": prompt
                }
            ],
            temperature=0.2,
            max_tokens=3500,
            response_format={
                "type": "json_object"
            }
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
