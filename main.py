
from fastapi import FastAPI

from agents.research_agent import router as research_router
from agents.verification_agent import router as verification_router
from agents.story_selector_agent import router as story_selector_router
from agents.scriptwriter_agent import router as scriptwriter_router
from agents.visual_planner_agent import router as visual_planner_router


app = FastAPI(
    title="KICKTALE AI Agents",
    description="Multi-agent AI football research and storytelling system.",
    version="8.0.0"
)

app.include_router(research_router)
app.include_router(verification_router)
app.include_router(story_selector_router)
app.include_router(scriptwriter_router)
app.include_router(visual_planner_router)


@app.get("/")
def home():
    return {
        "brand": "KICKTALE",
        "agent": "Football Multi-Agent System",
        "version": "8.0.0",
        "status": "online",
        "agents": {
            "research": "/research-trends",
            "verification": "/verify-story",
            "story_selector": "/select-stories",
            "scriptwriter": "/write-script",
            "visual_planner": "/plan-visuals"
        },
        "documentation": "/docs"
    }


@app.get("/health")
def health():
    return {
        "status": "healthy",
        "brand": "KICKTALE",
        "registered_agents": 5
    }
