
import os
import re
import time
import requests

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from typing import Optional, List


router = APIRouter()

PIXABAY_API_KEY = os.getenv("PIXABAY_API_KEY")

IMAGE_API = "https://pixabay.com/api/"
VIDEO_API = "https://pixabay.com/api/videos/"

CACHE = {}
CACHE_DURATION = 86400

SESSION = requests.Session()

# Terms that strongly indicate American football.
AMERICAN_FOOTBALL_TERMS = {
    "american-football",
    "quarterback",
    "touchdown",
    "pigskin",
    "linebacker",
    "nfl",
    "field-goal",
    "end-zone",
    "gridiron",
    "offensive-line",
    "defensive-line",
    "tackle-football"
}

SOCCER_TERMS = {
    "soccer",
    "football",
    "soccer-ball",
    "footballer",
    "football-pitch",
    "goalkeeper",
    "goalpost",
    "dribbling",
    "penalty",
    "striker",
    "midfielder",
    "football-stadium",
    "soccer-player"
}


class Scene(BaseModel):
    scene_number: int
    visual_concept: Optional[str] = None
    visual_description: Optional[str] = None
    narration: Optional[str] = None
    stock_search_terms: List[str] = Field(default_factory=list)


class StockAssetRequest(BaseModel):
    scenes: List[Scene]
    results_per_type: int = Field(default=3, ge=1, le=5)
    orientation: str = "vertical"


def clean_query(text: str) -> str:
    text = re.sub(r"[^a-zA-Z0-9\s-]", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip().lower()


def get_tags(item: dict) -> set:
    tags = item.get("tags", "")
    return {
        clean_query(tag).replace(" ", "-")
        for tag in tags.split(",")
        if tag.strip()
    }


def is_american_football(item: dict) -> bool:
    tags = get_tags(item)

    if tags.intersection(AMERICAN_FOOTBALL_TERMS):
        return True

    return False


def relevance_score(item: dict, search_terms: List[str]) -> int:
    tags = get_tags(item)
    score = 0

    # Reward soccer-specific results.
    score += len(tags.intersection(SOCCER_TERMS)) * 5

    # Reward matching the actual scene search terms.
    searchable_tags = " ".join(tags)

    for term in search_terms:
        words = clean_query(term).split()

        for word in words:
            if len(word) > 2 and word in searchable_tags:
                score += 2

    # Reward popular Pixabay content slightly.
    score += min(item.get("likes", 0) // 100, 5)

    return score


def get_cached(key: str):
    entry = CACHE.get(key)

    if not entry:
        return None

    if time.time() - entry["time"] > CACHE_DURATION:
        CACHE.pop(key, None)
        return None

    return entry["data"]


def set_cached(key: str, data):
    CACHE[key] = {
        "time": time.time(),
        "data": data
    }


def pixabay_search(endpoint: str, query: str, orientation: str):
    if not PIXABAY_API_KEY:
        raise HTTPException(
            status_code=503,
            detail="PIXABAY_API_KEY is not configured."
        )

    cache_key = f"{endpoint}:{query}:{orientation}"

    cached = get_cached(cache_key)
    if cached is not None:
        return cached

    params = {
        "key": PIXABAY_API_KEY,
        "q": query,
        "safesearch": "true",
        "order": "popular",
        "per_page": 30
    }

    if endpoint == "image":
        params.update({
            "image_type": "photo",
            "category": "sports"
        })

        if orientation in ["vertical", "horizontal"]:
            params["orientation"] = orientation

    try:
        url = IMAGE_API if endpoint == "image" else VIDEO_API

        response = SESSION.get(
            url,
            params=params,
            timeout=20
        )

        response.raise_for_status()
        data = response.json()

        if "hits" not in data:
            raise HTTPException(
                status_code=502,
                detail="Unexpected response from Pixabay."
            )

        hits = data["hits"]
        set_cached(cache_key, hits)

        return hits

    except requests.RequestException:
        raise HTTPException(
            status_code=502,
            detail="Could not connect to Pixabay. Please try again."
        )


def build_image_asset(item: dict) -> dict:
    return {
        "asset_id": item.get("id"),
        "asset_type": "STOCK_IMAGE",
        "title": item.get("tags", ""),
        "creator": item.get("user", "Unknown"),
        "source": "Pixabay",
        "source_page": item.get("pageURL"),
        "preview_url": item.get("webformatURL"),
        "asset_url": item.get("largeImageURL")
        or item.get("webformatURL"),
        "download_status": "SEARCH_ONLY",
        "licence_review_required": True
    }


def build_video_asset(item: dict) -> dict:
    videos = item.get("videos", {})

    # Prefer medium-quality video, then small, then large.
    selected = (
        videos.get("medium")
        or videos.get("small")
        or videos.get("large")
        or {}
    )

    return {
        "asset_id": item.get("id"),
        "asset_type": "STOCK_VIDEO",
        "title": item.get("tags", ""),
        "creator": item.get("user", "Unknown"),
        "source": "Pixabay",
        "source_page": item.get("pageURL"),
        "preview_url": selected.get("thumbnail"),
        "asset_url": selected.get("url"),
        "duration_seconds": item.get("duration"),
        "download_status": "SEARCH_ONLY",
        "licence_review_required": True
    }


def search_scene_assets(
    scene: Scene,
    results_per_type: int,
    orientation: str,
    globally_used_ids: set
):
    search_terms = scene.stock_search_terms[:5]

    if not search_terms:
        fallback = (
            scene.visual_concept
            or scene.visual_description
            or scene.narration
            or "soccer stadium"
        )
        search_terms = [fallback]

    # Always add soccer to help avoid American football.
    queries = []

    for term in search_terms:
        query = clean_query(term)

        if "soccer" not in query:
            query = "soccer " + query

        queries.append(query)

    image_candidates = {}
    video_candidates = {}

    for query in queries:
        image_results = pixabay_search(
            "image",
            query,
            orientation
        )

        video_results = pixabay_search(
            "video",
            query,
            orientation
        )

        for item in image_results:
            if is_american_football(item):
                continue

            asset_id = item.get("id")

            if not asset_id or asset_id in globally_used_ids:
                continue

            score = relevance_score(item, search_terms)

            if score > 0:
                image_candidates[asset_id] = (
                    score,
                    item
                )

        for item in video_results:
            if is_american_football(item):
                continue

            asset_id = item.get("id")

            if not asset_id or asset_id in globally_used_ids:
                continue

            score = relevance_score(item, search_terms)

            if score > 0:
                video_candidates[asset_id] = (
                    score,
                    item
                )

    # Sort by relevance, highest first.
    ranked_images = sorted(
        image_candidates.values(),
        key=lambda x: x[0],
        reverse=True
    )

    ranked_videos = sorted(
        video_candidates.values(),
        key=lambda x: x[0],
        reverse=True
    )

    selected_assets = []

    for score, item in ranked_images[:results_per_type]:
        selected_assets.append(build_image_asset(item))
        globally_used_ids.add(item["id"])

    for score, item in ranked_videos[:results_per_type]:
        selected_assets.append(build_video_asset(item))
        globally_used_ids.add(item["id"])

    return {
        "scene_number": scene.scene_number,
        "visual_concept": scene.visual_concept,
        "search_terms": search_terms,
        "assets_found": len(selected_assets),
        "assets": selected_assets,
        "human_review_required": True
    }


@router.post("/find-stock-assets")
def find_stock_assets(request: StockAssetRequest):

    if not PIXABAY_API_KEY:
        raise HTTPException(
            status_code=503,
            detail="PIXABAY_API_KEY is not configured."
        )

    if not request.scenes:
        raise HTTPException(
            status_code=400,
            detail="At least one scene is required."
        )

    globally_used_ids = set()
    results = []

    for scene in request.scenes:
        scene_result = search_scene_assets(
            scene=scene,
            results_per_type=request.results_per_type,
            orientation=request.orientation,
            globally_used_ids=globally_used_ids
        )

        results.append(scene_result)

    total_assets = sum(
        scene["assets_found"]
        for scene in results
    )

    return {
        "brand": "KICKTALE",
        "agent": "Football Stock Asset Finder",
        "version": "2.0.0",
        "status": "completed",
        "total_scenes": len(results),
        "total_assets_found": total_assets,
        "licence_verified": False,
        "results": results,
        "human_review_required": True,
        "notice": (
            "Results are filtered and ranked for soccer relevance. "
            "American football terms are excluded, but visual review "
            "is still required. Assets have not been downloaded and "
            "licensing has not been independently verified."
        )
    }
