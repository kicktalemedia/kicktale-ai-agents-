
from fastapi import FastAPI

from agents.research_agent import router as research_router
from agents.verification_agent import router as verification_router
from agents.story_selector_agent import router as story_selector_router
from agents.scriptwriter_agent import router as scriptwriter_router
from agents.visual_planner_agent import router as visual_planner_router
from agents.stock_asset_agent import router as stock_asset_router


app = FastAPI(
    title="KICKTALE AI Agents",
    description="Universal AI research and storytelling automation system.",
    version="10.8.0"
)


# Register all six agents
app.include_router(research_router)
app.include_router(verification_router)
app.include_router(story_selector_router)
app.include_router(scriptwriter_router)
app.include_router(visual_planner_router)
app.include_router(stock_asset_router)


@app.get("/")
def home():
    return {
        "brand": "KICKTALE",
        "agent": "Universal Storytelling Multi-Agent System",
        "version": "10.8.0",
        "status": "online",
        "content_categories": [
            "AI_AND_TECHNOLOGY",
            "HISTORY",
            "GHOST_AND_PARANORMAL",
            "SCIENCE_AND_SPACE",
            "NATURE_AND_ANIMALS",
            "MYSTERIES",
            "UNBELIEVABLE_REAL_STORIES"
        ],
        "agents": {
            "research": "/research-trends",
            "verification": "/verify-story",
            "story_selector": "/select-stories",
            "scriptwriter": "/write-script",
            "visual_planner": "/plan-visuals",
            "stock_asset_finder": "/find-stock-assets"
        },
        "human_approval_required": True,
        "documentation": "/docs"
    }


@app.get("/health")
def health():
    return {
        "status": "healthy",
        "brand": "KICKTALE",
        "version": "10.8.0",
        "registered_agents": 6
    }
