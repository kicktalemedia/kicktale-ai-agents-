

import os
import json
import re

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from groq import Groq


router = APIRouter()

APP_VERSION = "1.0.0"
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")


class VisualPlannerRequest(BaseModel):
    headline: str
    scenes: list[dict] = Field(min_length=1, max_length=12)
    target_platform: str = "YouTube Shorts"
    visual_style: str = "Cinematic, realistic football storytelling"


def extract_json(text: str):
    text = text.strip()

    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, re.DOTALL)

        if match:
            return json.loads(match.group(0))

        raise ValueError("The AI did not return valid JSON.")


def create_visual_plan(headline, scenes, target_platform, visual_style):
    api_key = os.getenv("GROQ_API_KEY")

    if not api_key:
        raise HTTPException(
            status_code=500,
            detail="GROQ_API_KEY is not configured."
        )

    client = Groq(api_key=api_key)

    prompt = f"""
You are the KICKTALE Visual Planner Agent.

Create a practical visual production plan for a football storytelling video.

VIDEO HEADLINE:
{headline}

PLATFORM:
{target_platform}

VISUAL STYLE:
{visual_style}

SCRIPT SCENES:
{json.dumps(scenes, ensure_ascii=False)}

IMPORTANT RULES:

1. Create one visual asset plan for every supplied scene.
2. Follow the scene narration and visual description.
3. Do not invent historical photographs, footage, or events.
4. Never recommend unlicensed television broadcast footage.
5. Do not claim that any asset is copyright-free, public domain,
   or licensed unless explicit evidence was supplied.
6. AI-generated recreations must not be presented as genuine archival footage.
7. For real players, clubs, stadiums, and historical events, distinguish
   between authentic licensed assets and clearly labelled AI recreations.
8. Prefer original graphics, maps, timelines, statistics cards,
   and AI-generated illustrative visuals when appropriate.
9. Give useful search phrases for stock footage and image libraries.
10. Make image-generation prompts specific, cinematic, and vertical-video friendly.
11. Avoid visible trademarks, watermarks, and misleading jersey details
    in generated images.
12. Keep the plan practical for a small content production team.

For each scene, return:
- scene_number
- timestamp
- narration
- visual_concept
- recommended_asset_type
- asset_status
- stock_search_terms
- ai_image_prompt
- graphic_instructions
- licensing_notes

Allowed recommended_asset_type values:
AI_GENERATED_IMAGE, STOCK_VIDEO, STOCK_IMAGE,
ORIGINAL_GRAPHIC, MAP_GRAPHIC, TEXT_ANIMATION.

Allowed asset_status values:
AI_GENERATION, NEEDS_ASSET, LICENSE_CHECK_REQUIRED,
PUBLIC_DOMAIN_REVIEW_REQUIRED, ORIGINAL_GRAPHIC.

Do not use LICENSE_VERIFIED. This agent cannot verify licences.

Return valid JSON only, using this structure:

{{
  "headline": "...",
  "visual_style": "...",
  "platform": "...",
  "assets": [
    {{
      "scene_number": 1,
      "timestamp": "...",
      "narration": "...",
      "visual_concept": "...",
      "recommended_asset_type": "AI_GENERATED_IMAGE",
      "asset_status": "AI_GENERATION",
      "stock_search_terms": [],
      "ai_image_prompt": "...",
      "graphic_instructions": "...",
      "licensing_notes": "..."
    }}
  ],
  "production_warnings": [],
  "human_review_required": true
}}
"""

    try:
        response = client.chat.completions.create(
            model=GROQ_MODEL,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are a careful visual production planner. "
                        "Return valid JSON only. Never invent licensing claims."
                    )
                },
                {"role": "user", "content": prompt}
            ],
            temperature=0.2,
            max_tokens=3500,
            response_format={"type": "json_object"}
        )

        result = extract_json(response.choices[0].message.content)

    except HTTPException:
        raise
    except Exception as error:
        raise HTTPException(
            status_code=502,
            detail=f"Visual planning failed: {str(error)}"
        )

    assets = result.get("assets", [])

    allowed_types = {
        "AI_GENERATED_IMAGE",
        "STOCK_VIDEO",
        "STOCK_IMAGE",
        "ORIGINAL_GRAPHIC",
        "MAP_GRAPHIC",
        "TEXT_ANIMATION"
    }

    allowed_statuses = {
        "AI_GENERATION",
        "NEEDS_ASSET",
        "LICENSE_CHECK_REQUIRED",
        "PUBLIC_DOMAIN_REVIEW_REQUIRED",
        "ORIGINAL_GRAPHIC"
    }

    for asset in assets:
        if asset.get("recommended_asset_type") not in allowed_types:
            asset["recommended_asset_type"] = "STOCK_IMAGE"

        if asset.get("asset_status") not in allowed_statuses:
            asset["asset_status"] = "LICENSE_CHECK_REQUIRED"

        # Never accept an AI claim that licensing has been verified.
        asset["licence_verified"] = False

    return {
        "brand": "KICKTALE",
        "agent": "Football Visual Planner Agent",
        "version": APP_VERSION,
        "status": "completed",
        "headline": headline,
        "scenes_received": len(scenes),
        "assets_planned": len(assets),
        "visual_plan": assets,
        "production_warnings": result.get("production_warnings", []),
        "human_review_required": True
    }


@router.post("/plan-visuals")
def plan_visuals(request: VisualPlannerRequest):
    return create_visual_plan(
        headline=request.headline,
        scenes=request.scenes,
        target_platform=request.target_platform,
        visual_style=request.visual_style
    )
