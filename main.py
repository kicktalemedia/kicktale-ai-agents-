
from fastapi import FastAPI

from agents.research_agent import router as research_router
from agents.verification_agent import router as verification_router

app = FastAPI(
    title="KICKTALE AI Agents",
    description="Modular AI-powered football research and verification system",
    version="5.0.0"
)

app.include_router(research_router)
app.include_router(verification_router)


@app.get("/")
def home():
    return {
        "brand": "KICKTALE",
        "agent": "Football Multi-Agent System",
        "version": "5.0.0",
        "status": "online",
        "agents": {
            "research": "/research-trends",
            "verification": "/verify-story"
        },
        "documentation": "/docs"
    }
