
from fastapi import FastAPI

from agents.research_agent import router as research_router
from agents.verification_agent import router as verification_router
from agents.story_selector_agent import router as story_selector_router


app = FastAPI(
    title="KICKTALE AI Agents",
    version="6.0.0"
)

app.include_router(research_router)
app.include_router(verification_router)
app.include_router(story_selector_router)


@app.get("/")
def home():
    return {
        "brand": "KICKTALE",
        "agent": "Football Multi-Agent System",
        "version": "6.0.0",
        "status": "online",
        "agents": {
            "research": "/research-trends",
            "verification": "/verify-story",
            "story_selector": "/select-stories"
        },
        "documentation": "/docs"
    }
