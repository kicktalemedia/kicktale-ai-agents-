from fastapi import FastAPI

from agents.research_agent import router as research_router
from agents.verification_agent import router as verification_router
from agents.story_selector_agent import router as story_selector_router
from agents.scriptwriter_agent import router as scriptwriter_router
from agents.visual_planner_agent import router as visual_planner_router
from agents.stock_asset_agent import router as stock_asset_router
from agents.voiceover_agent import router as voiceover_router
from agents.video_production_agent import router as video_production_router
from agents.quality_control_agent import router as quality_control_router
from agents.shorts_renderer_agent import router as shorts_renderer_router

APP_VERSION = "11.0.0"

app = FastAPI(
    title="KICKTALE AI Agents",
    description="Universal, research-first storytelling and automated YouTube Shorts production system.",
    version=APP_VERSION,
)

app.include_router(research_router)
app.include_router(verification_router)
app.include_router(story_selector_router)
app.include_router(scriptwriter_router)
app.include_router(visual_planner_router)
app.include_router(stock_asset_router)
app.include_router(voiceover_router)
app.include_router(video_production_router)
app.include_router(quality_control_router)
app.include_router(shorts_renderer_router)


@app.get("/")
def home():
    return {
        "brand": "KICKTALE",
        "agent": "Universal Storytelling and YouTube Shorts Production System",
        "version": APP_VERSION,
        "status": "online",
        "content_categories": [
            "AI_AND_TECHNOLOGY", "HISTORY", "GHOST_AND_PARANORMAL",
            "SCIENCE_AND_SPACE", "NATURE_AND_ANIMALS", "MYSTERIES",
            "UNBELIEVABLE_REAL_STORIES",
        ],
        "agents": {
            "research": "/research-trends",
            "verification": "/verify-story",
            "story_selector": "/select-stories",
            "scriptwriter": "/write-script",
            "visual_planner": "/plan-visuals",
            "stock_asset_finder": "/find-stock-assets",
            "voiceover_preparation": "/prepare-voiceover",
            "elevenlabs_voices": "/elevenlabs/voices",
            "voiceover_audio": "/generate-voiceover",
            "approved_voiceover_workflow": "/generate-approved-voiceovers",
            "video_production_planner": "/plan-video-production",
            "shorts_renderer": "/render-approved-short",
            "quality_control": "/quality-check",
        },
        "human_approval_required": True,
        "publishing_authorized": False,
        "documentation": "/docs",
    }


@app.get("/health")
def health():
    return {
        "status": "healthy",
        "brand": "KICKTALE",
        "version": APP_VERSION,
        "registered_agents": 10,
        "video_renderer": "FFmpeg",
        "video_format": "YouTube Shorts only (9:16, 1080x1920)",
    }
