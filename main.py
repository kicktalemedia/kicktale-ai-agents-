import hmac
import os

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from agents.production_utils import test_gemini_connection, test_gemini_native_connection, test_gemini_model_access, test_google_network_connection, test_gemini_generation_smoke, test_gemini_stream_generation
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

APP_VERSION = "11.16.0"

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


@app.middleware("http")
async def protect_dashboard_api(request: Request, call_next):
    # CORS preflight must complete before checking the dashboard key.
    if request.method == "OPTIONS":
        return await call_next(request)

    public_paths = {"/", "/health", "/docs", "/openapi.json", "/redoc"}
    if request.url.path not in public_paths:
        required_key = os.getenv("DASHBOARD_ACCESS_KEY", "").strip()
        if required_key:
            supplied_key = request.headers.get("X-KICKTALE-DASHBOARD-KEY", "")
            if not supplied_key or not hmac.compare_digest(supplied_key, required_key):
                return JSONResponse(
                    status_code=401,
                    content={"detail": "Dashboard access key is missing or invalid."},
                )
    return await call_next(request)


# Keep CORS outermost so browser clients also receive CORS headers on auth errors.
# Render Static Site origins are configured in DASHBOARD_ORIGINS (comma-separated).
# Wildcard is retained for backwards-compatible API deployments when unset.
allowed_origins = [
    origin.strip().rstrip("/")
    for origin in os.getenv("DASHBOARD_ORIGINS", "*").split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "X-KICKTALE-DASHBOARD-KEY"],
)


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
            "ai_provider_test": "/ai-provider-test",
            "ai_provider_native_test": "/ai-provider-native-test",
            "google_network_test": "/google-network-test",
            "gemini_model_access_test": "/gemini-model-access-test",
            "gemini_generation_smoke_test": "/gemini-generation-smoke-test",
            "gemini_stream_generation_test": "/gemini-stream-generation-test",
            "gemini_hydrogen_generation_test": "/gemini-hydrogen-generation-test",
            "gemini_flash_lite_generation_test": "/gemini-flash-lite-generation-test",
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
            "cinematic_screenplay": "/write-cinematic-screenplay",
            "quality_control": "/quality-check",
        },
        "human_approval_required": True,
        "publishing_authorized": False,
        "documentation": "/docs",
    }


@app.post("/ai-provider-test")
def ai_provider_test():
    """Test Gemini directly; this endpoint deliberately does not use Groq fallback."""
    return test_gemini_connection()


@app.post("/ai-provider-native-test")
def ai_provider_native_test():
    """Test Gemini using Google's native REST API, without Groq fallback."""
    return test_gemini_native_connection()


@app.post("/google-network-test")
def google_network_test():
    """Check DNS, TCP, TLS, and HTTPS reachability to Google APIs without using an API key."""
    return test_google_network_connection()


@app.get("/health")
def health():
    return {
        "status": "healthy",
        "brand": "KICKTALE",
        "version": APP_VERSION,
        "registered_agents": 11,
        "video_renderer": "FFmpeg",
        "video_format": "YouTube Shorts only (9:16, 1080x1920)",
    }


@app.post("/gemini-model-access-test")
def gemini_model_access_test():
    """Read-only check for Gemini API key and configured model access."""
    return test_gemini_model_access()


@app.post("/gemini-generation-smoke-test")
def gemini_generation_smoke_test():
    """Send a tiny native Gemini generation request for diagnostics."""
    return test_gemini_generation_smoke()


@app.post("/gemini-stream-generation-test")
def gemini_stream_generation_test():
    """Probe native streaming generation and expose Google HTTP errors."""
    return test_gemini_stream_generation()


@app.post("/gemini-hydrogen-generation-test")
def gemini_hydrogen_generation_test():
    """Test a tiny native generation request using Gemini 4 Hydrogen specifically."""
    return test_gemini_generation_smoke(model_override="gemini-4-hydrogen")


@app.post("/gemini-flash-lite-generation-test")
def gemini_flash_lite_generation_test():
    """Test a tiny native generation request using Gemini 3.5 Flash-Lite."""
    return test_gemini_generation_smoke(model_override="gemini-3.5-flash-lite")
