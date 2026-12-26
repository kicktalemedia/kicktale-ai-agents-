from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

router = APIRouter()
APP_VERSION = "1.0.0"


class VideoProductionRequest(BaseModel):
    headline: str = Field(min_length=3, max_length=300)
    script: dict
    visual_plan: list[dict] = Field(default_factory=list, max_length=30)
    stock_assets: list[dict] = Field(default_factory=list, max_length=200)
    voiceover_plan: dict | None = None
    format: str = Field(default="SHORTS", pattern="^(SHORTS|LONG_FORM)$")
    aspect_ratio: str | None = None
    frame_rate: int = Field(default=30, ge=24, le=60)
    resolution: str | None = None
    music_mood: str = Field(default="Subtle cinematic documentary", max_length=200)


def _script_sections(script, format_name):
    if isinstance(script.get("scripts"), dict):
        script = script["scripts"]
    key = "shorts" if format_name == "SHORTS" else "long_form"
    nested = script.get(key) if isinstance(script, dict) else None
    if isinstance(nested, dict):
        return nested.get("scenes" if key == "shorts" else "chapters", [])
    return script.get("scenes", script.get("chapters", [])) if isinstance(script, dict) else []


@router.post("/plan-video-production")
def plan_video_production(request: VideoProductionRequest):
    sections = _script_sections(request.script, request.format)
    if not isinstance(sections, list) or not sections:
        raise HTTPException(status_code=422, detail="The supplied script must contain scenes or chapters.")
    aspect = request.aspect_ratio or ("9:16" if request.format == "SHORTS" else "16:9")
    resolution = request.resolution or ("1080x1920" if aspect == "9:16" else "1920x1080")
    visual_by_scene = {
        str(item.get("scene_number", item.get("chapter_number", ""))): item
        for item in request.visual_plan if isinstance(item, dict)
    }
    assets_by_scene = {}
    for group in request.stock_assets:
        if not isinstance(group, dict):
            continue
        scene_id = str(group.get("scene_number", ""))
        assets_by_scene.setdefault(scene_id, []).extend(group.get("assets", []) if isinstance(group.get("assets"), list) else [])
    timeline = []
    warnings = []
    for index, section in enumerate(sections, 1):
        if not isinstance(section, dict):
            continue
        scene_no = str(section.get("scene_number", section.get("chapter_number", index)))
        visual = visual_by_scene.get(scene_no, {})
        assets = assets_by_scene.get(scene_no, [])
        narration = str(section.get("narration", "")).strip()
        timeline.append({
            "sequence": index,
            "source_scene": scene_no,
            "time_reference": str(section.get("timestamp", f"Sequence {index}")),
            "tracks": {
                "video": {
                    "visual_concept": visual.get("visual_concept") or section.get("visual_description", ""),
                    "asset_candidates": assets,
                    "fallback": "Use a clearly labelled AI-generated illustration or original graphic if no suitable licensed asset is available."
                },
                "voiceover": {"narration_reference": narration, "delivery_plan": request.voiceover_plan, "recording_status": "NOT_RECORDED"},
                "captions": {
                    "text": section.get("on_screen_caption", ""),
                    "style": "High-contrast, readable, safe-margin placement"
                },
                "music": {
                    "instruction": "Continue the approved background music bed; duck under narration.",
                    "mood": request.music_mood
                },
                "sound_effects": {
                    "instruction": "Use sparingly and only when they clarify the scene; never imply a sound is authentic evidence."
                }
            },
            "transition_out": "Clean cut or motivated dissolve; avoid decorative transitions."
        })
        if not assets:
            warnings.append(f"Scene {scene_no} has no stock asset candidates.")
    return {
        "brand": "KICKTALE",
        "agent": "Video Production Planning Agent",
        "version": APP_VERSION,
        "status": "completed",
        "project": {
            "title": request.headline,
            "format": request.format,
            "aspect_ratio": aspect,
            "resolution": resolution,
            "frame_rate": request.frame_rate,
            "timeline_order": "SCRIPT_ORDER",
            "voiceover_plan_attached": request.voiceover_plan is not None,
            "human_approval_required": True
        },
        "timeline": timeline,
        "production_checklist": [
            "Confirm the final approved script and evidence wording.",
            "Record or synthesize the approved voiceover using a separately configured audio service.",
            "Review stock asset licence terms before downloading or publishing.",
            "Label AI-generated historical or illustrative recreations clearly.",
            "Use licensed music and sound effects.",
            "Check captions, safe margins, audio levels, and final export.",
            "Obtain human approval before publishing."
        ],
        "production_warnings": list(dict.fromkeys(warnings)),
        "rendered_video": False,
        "notice": "This endpoint creates an editing plan and timeline manifest. It does not render or export a video file."
    }
