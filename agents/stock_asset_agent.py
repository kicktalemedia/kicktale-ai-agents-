import os
import re
import time

import requests
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

router = APIRouter()
IMAGE_API = "https://pixabay.com/api/"
VIDEO_API = "https://pixabay.com/api/videos/"
CACHE = {}
CACHE_DURATION = 86400
SESSION = requests.Session()


class Scene(BaseModel):
    scene_number: int = Field(ge=1)
    visual_concept: str = ""
    visual_description: str = ""
    narration: str = ""
    stock_search_terms: list[str] = Field(default_factory=list, max_length=8)


class StockAssetRequest(BaseModel):
    scenes: list[Scene] = Field(min_length=1, max_length=24)
    results_per_type: int = Field(default=3, ge=1, le=5)
    orientation: str = Field(default="vertical", pattern="^(vertical|horizontal|all)$")


def clean_query(text):
    text = re.sub(r"[^a-zA-Z0-9\s-]", " ", str(text or ""))
    return re.sub(r"\s+", " ", text).strip().lower()


def get_tags(item):
    return {clean_query(tag).replace(" ", "-") for tag in str(item.get("tags", "")).split(",") if tag.strip()}


def relevance_score(item, search_terms):
    tags = get_tags(item)
    title_words = set(re.findall(r"[a-z0-9]+", clean_query(item.get("tags", ""))))
    score = 0
    for term in search_terms:
        words = [word for word in re.findall(r"[a-z0-9]+", clean_query(term)) if len(word) > 2]
        if not words:
            continue
        matched = sum(1 for word in words if word in title_words or any(word in tag for tag in tags))
        score += matched * 4
        if words and matched == len(words):
            score += 5
    score += min(int(item.get("likes", 0) or 0) // 100, 3)
    return score


def get_cached(key):
    entry = CACHE.get(key)
    if not entry:
        return None
    if time.time() - entry["time"] > CACHE_DURATION:
        CACHE.pop(key, None)
        return None
    return entry["data"]


def pixabay_search(kind, query, orientation):
    api_key = os.getenv("PIXABAY_API_KEY")
    if not api_key:
        raise HTTPException(status_code=503, detail="PIXABAY_API_KEY is not configured.")
    cache_key = f"{kind}:{query}:{orientation}"
    cached = get_cached(cache_key)
    if cached is not None:
        return cached
    params = {
        "key": api_key,
        "q": query,
        "safesearch": "true",
        "order": "popular",
        "per_page": 30,
    }
    if kind == "image":
        params["image_type"] = "photo"
        if orientation in {"vertical", "horizontal"}:
            params["orientation"] = orientation
        url = IMAGE_API
    else:
        url = VIDEO_API
    try:
        response = SESSION.get(url, params=params, timeout=15)
        response.raise_for_status()
        data = response.json()
        if not isinstance(data.get("hits"), list):
            raise HTTPException(status_code=502, detail="Unexpected response from Pixabay.")
        CACHE[cache_key] = {"time": time.time(), "data": data["hits"]}
        return data["hits"]
    except requests.RequestException as error:
        raise HTTPException(status_code=502, detail=f"Pixabay request failed: {type(error).__name__}")


def image_asset(item):
    return {
        "asset_id": item.get("id"),
        "asset_type": "STOCK_IMAGE",
        "title": item.get("tags", ""),
        "creator": item.get("user", "Unknown"),
        "source": "Pixabay",
        "source_page": item.get("pageURL"),
        "preview_url": item.get("webformatURL"),
        "asset_url": item.get("largeImageURL") or item.get("webformatURL"),
        "download_status": "SEARCH_ONLY",
        "licence_review_required": True,
    }


def video_asset(item):
    videos = item.get("videos", {})
    selected = videos.get("medium") or videos.get("small") or videos.get("large") or {}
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
        "licence_review_required": True,
    }


def search_scene_assets(scene, results_per_type, orientation, used_ids):
    terms = scene.stock_search_terms[:5]
    if not terms:
        terms = [scene.visual_concept or scene.visual_description or scene.narration[:120]]
    terms = [clean_query(term) for term in terms if clean_query(term)]
    image_candidates = {}
    video_candidates = {}
    for query in terms[:3]:
        for kind, target in (("image", image_candidates), ("video", video_candidates)):
            hits = pixabay_search(kind, query, orientation)
            for item in hits:
                asset_id = item.get("id")
                if not asset_id or asset_id in used_ids:
                    continue
                score = relevance_score(item, terms)
                if score > 0:
                    target[asset_id] = (score, item)
    chosen = []
    for score, item in sorted(image_candidates.values(), key=lambda pair: pair[0], reverse=True)[:results_per_type]:
        chosen.append(image_asset(item))
        used_ids.add(item["id"])
    for score, item in sorted(video_candidates.values(), key=lambda pair: pair[0], reverse=True)[:results_per_type]:
        chosen.append(video_asset(item))
        used_ids.add(item["id"])
    return {
        "scene_number": scene.scene_number,
        "visual_concept": scene.visual_concept or scene.visual_description,
        "search_terms": terms,
        "assets_found": len(chosen),
        "assets": chosen,
        "human_review_required": True,
    }


@router.post("/find-stock-assets")
def find_stock_assets(request: StockAssetRequest):
    if not os.getenv("PIXABAY_API_KEY"):
        raise HTTPException(status_code=503, detail="PIXABAY_API_KEY is not configured.")
    used_ids = set()
    results = []
    for scene in request.scenes:
        results.append(search_scene_assets(scene, request.results_per_type, request.orientation, used_ids))
    total = sum(item["assets_found"] for item in results)
    return {
        "brand": "KICKTALE",
        "agent": "Universal Stock Asset Finder",
        "version": "3.0.0",
        "status": "completed",
        "total_scenes": len(results),
        "total_assets_found": total,
        "licence_verified": False,
        "results": results,
        "human_review_required": True,
        "notice": "Assets are search results only. Review the original source page and current licence terms before downloading or publishing.",
    }
