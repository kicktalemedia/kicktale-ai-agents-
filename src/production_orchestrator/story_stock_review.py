"""Story-wide stock review helpers shared by the local operator UI and tests."""
from __future__ import annotations
import json
from pathlib import Path
from typing import Any

class StoryStockReviewError(ValueError):
    """Raised when a story plan cannot be reviewed safely."""

def stock_shots(plan: dict[str, Any]) -> list[dict[str, Any]]:
    if not isinstance(plan, dict):
        raise StoryStockReviewError("The visual plan must be a JSON object.")
    scenes, assets = plan.get("storyboard"), plan.get("asset_manifest")
    if not isinstance(scenes, list) or not isinstance(assets, list):
        raise StoryStockReviewError("The visual plan needs storyboard and asset_manifest arrays.")
    by_id = {a.get("asset_id"): a for a in assets if isinstance(a, dict)}
    rows, seen = [], set()
    for scene in scenes:
        if not isinstance(scene, dict):
            continue
        for shot in scene.get("shots", []) if isinstance(scene.get("shots"), list) else []:
            if not isinstance(shot, dict):
                continue
            asset_id = shot.get("asset_id")
            asset = by_id.get(asset_id)
            if not isinstance(asset, dict) or asset.get("source_type") != "licensed_stock":
                continue
            if not isinstance(asset_id, str) or not asset_id.strip():
                raise StoryStockReviewError("Every stock shot must reference a valid asset ID.")
            if asset_id in seen:
                raise StoryStockReviewError(f"Stock asset {asset_id} is referenced by multiple shots; review it once and reuse it.")
            seen.add(asset_id)
            rows.append({
                "scene_id": scene.get("scene_id", ""), "narration": scene.get("narration", ""),
                "shot_id": shot.get("shot_id", ""), "asset_id": asset_id,
                "visual_concept": shot.get("visual_concept", ""),
                "shot_composition": shot.get("shot_composition", ""),
                "search_query": asset.get("search_query") or shot.get("search_query") or shot.get("visual_concept", ""),
            })
    return rows

def apply_stock_selection(plan: dict[str, Any], *, asset_id: str, result: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(result, dict) or not isinstance(result.get("path"), str):
        raise StoryStockReviewError("A downloaded selection with a local path is required.")
    path = Path(result["path"]).expanduser().resolve()
    if not path.is_file() or path.stat().st_size <= 0:
        raise StoryStockReviewError("The selected stock video is missing or empty.")
    matches = [a for a in plan.get("asset_manifest", []) if isinstance(a, dict) and a.get("asset_id") == asset_id]
    if len(matches) != 1:
        raise StoryStockReviewError(f"Expected exactly one planned asset named {asset_id}.")
    asset = matches[0]
    if asset.get("source_type") != "licensed_stock":
        raise StoryStockReviewError(f"Asset {asset_id} is not planned as licensed_stock.")
    asset.update({
        "source_type": "licensed_stock", "rights_status": "unknown",
        "creator": result.get("creator", ""), "attribution": result.get("attribution", ""),
        "source_url": result.get("source_url", ""), "license_url": result.get("license_url", ""),
        "rights_evidence": result.get("rights_evidence", "Human license and intended-use review required."),
        "local_path": str(path),
        "stock_selection": {
            "provider": result.get("provider", "pexels"), "provider_video_id": result.get("provider_video_id"),
            "query": result.get("query", ""), "duration_seconds": result.get("duration_seconds"),
            "width": result.get("width"), "height": result.get("height"),
            "sha256": _sha256(path), "selected_by_human": True,
        },
    })
    return plan

def save_story_review(plan: dict[str, Any], *, plan_path: str | Path, output_dir: str | Path) -> dict[str, str]:
    destination = Path(output_dir).expanduser().resolve()
    destination.mkdir(parents=True, exist_ok=True)
    plan_file = Path(plan_path).expanduser().resolve()
    plan_file.parent.mkdir(parents=True, exist_ok=True)
    plan_file.write_text(json.dumps(plan, indent=2, ensure_ascii=False), encoding="utf-8")
    asset_paths = {
        a["asset_id"]: a["local_path"] for a in plan.get("asset_manifest", [])
        if isinstance(a, dict) and isinstance(a.get("local_path"), str) and a.get("source_type") == "licensed_stock"
    }
    paths_file = destination / "stock_asset_paths.json"
    paths_file.write_text(json.dumps(asset_paths, indent=2, ensure_ascii=False), encoding="utf-8")
    stock_ids = {a["asset_id"] for a in plan.get("asset_manifest", [])
                 if isinstance(a, dict) and a.get("source_type") == "licensed_stock"}
    downloaded = set(asset_paths)
    status_file = destination / "stock_review_status.json"
    status_file.write_text(json.dumps({
        "status": "all_stock_shots_selected_awaiting_asset_intake_and_human_rights_approval"
        if stock_ids and stock_ids.issubset(downloaded) else "stock_review_in_progress",
        "stock_asset_count": len(stock_ids), "selected_asset_count": len(stock_ids & downloaded),
        "pending_asset_ids": sorted(stock_ids - downloaded), "rights_approved": False,
    }, indent=2), encoding="utf-8")
    return {"visual_plan": str(plan_file), "asset_paths": str(paths_file), "review_status": str(status_file)}

def _sha256(path: Path) -> str:
    import hashlib
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
