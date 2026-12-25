

import os
import time
import requests

from typing import List, Optional
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field


router = APIRouter()

PIXABAY_API_KEY = os.getenv("PIXABAY_API_KEY")

IMAGE_API = "https://pixabay.com/api/"
VIDEO_API = "https://pixabay.com/api/videos/"

CACHE_DURATION = 86400
cache = {}


# -----------------------------
# REQUEST MODELS
# -----------------------------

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


# -----------------------------
# CACHE
# -----------------------------

def get_cached(key):
    item = cache.get(key)

    if item and time.time() - item["time"] < CACHE_DURATION:
        return item["data"]

    return None


def save_cache(key, data):
    cache[key] = {
        "time": time.time(),
        "data": data
    }


# -----------------------------
# SEARCH HELPER
# -----------------------------

def pixabay_search(url, params, cache_key):

    cached = get_cached(cache_key)

    if cached is not None:
        return cached

    try:
        response = requests.get(
            url,
            params=params,
            timeout=20
        )

        response.raise_for_status()
        data = response.json()

        save_cache(cache_key, data)

        return data

    except requests.RequestException as error:
        raise HTTPException(
            status_code=502,
            detail=f"Pixabay API request failed: {str(error)}"
        )


# -----------------------------
# IMAGE SEARCH
# -----------------------------

def search_images(query, limit, orientation):

    params = {
        "key": PIXABAY_API_KEY,
        "q": query,
        "image_type": "photo",
        "orientation": orientation,
        "safesearch": "true",
        "order": "popular",
        "per_page": limit
    }

    cache_key = f"image:{query}:{limit}:{orientation}"

    data = pixabay_search(
        IMAGE_API,
        params,
        cache_key
    )

    results = []

    for item in data.get("hits", []):

        results.append({
            "asset_id": item.get("id"),
            "asset_type": "STOCK_IMAGE",
            "title": item.get("tags"),
            "creator": item.get("user"),
            "source": "Pixabay",
            "source_page": item.get("pageURL"),
            "preview_url": item.get("previewURL"),
            "asset_url": item.get("largeImageURL"),
            "download_status": "SEARCH_ONLY",
            "licence_review_required": True
        })

    return results


# -----------------------------
# VIDEO SEARCH
# -----------------------------

def search_videos(query, limit):

    params = {
        "key": PIXABAY_API_KEY,
        "q": query,
        "safesearch": "true",
        "order": "popular",
        "per_page": limit
    }

    cache_key = f"video:{query}:{limit}"

    data = pixabay_search(
        VIDEO_API,
        params,
        cache_key
    )

    results = []

    for item in data.get("hits", []):

        video_files = item.get("videos", {})

        selected = (
            video_files.get("medium")
            or video_files.get("small")
            or video_files.get("large")
            or {}
        )

        results.append({
            "asset_id": item.get("id"),
            "asset_type": "STOCK_VIDEO",
            "title": item.get("tags"),
            "creator": item.get("user"),
            "source": "Pixabay",
            "source_page": item.get("pageURL"),
            "preview_url": selected.get("thumbnail"),
            "asset_url": selected.get("url"),
            "duration_seconds": item.get("duration"),
            "download_status": "SEARCH_ONLY",
            "licence_review_required": True
        })

    return results


# -----------------------------
# MAIN AGENT ENDPOINT
# -----------------------------

@router.post("/find-stock-assets")
def find_stock_assets(request: StockAssetRequest):

    if not PIXABAY_API_KEY:
        raise HTTPException(
            status_code=500,
            detail="PIXABAY_API_KEY is not configured."
        )

    output = []

    for scene in request.scenes:

        search_terms = scene.stock_search_terms

        if not search_terms:
            fallback = (
                scene.visual_concept
                or scene.visual_description
                or scene.narration
                or ""
            )

            search_terms = [fallback]

        assets = []

        for query in search_terms[:2]:

            if not query.strip():
                continue

            images = search_images(
                query,
                request.results_per_type,
                request.orientation
            )

            videos = search_videos(
                query,
                request.results_per_type
            )

            assets.extend(images)
            assets.extend(videos)

        output.append({
            "scene_number": scene.scene_number,
            "visual_concept": scene.visual_concept,
            "search_terms": search_terms,
            "assets_found": len(assets),
            "assets": assets,
            "human_review_required": True
        })

    return {
        "brand": "KICKTALE",
        "agent": "Football Stock Asset Finder",
        "version": "1.0.0",
        "status": "completed",
        "total_scenes": len(output),
        "total_assets_found": sum(
            scene["assets_found"] for scene in output
        ),
        "licence_verified": False,
        "results": output,
        "notice": (
            "Search results only. Review licensing and usage "
            "conditions before downloading or publishing."
        )
    }
