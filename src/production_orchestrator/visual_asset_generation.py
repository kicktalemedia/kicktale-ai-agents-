"""Generate planned AI images and retain operator-supplied media references."""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
from typing import Any
from production_orchestrator.providers.gemini_image import ImageGenerationError
from production_orchestrator.providers.pexels_stock import StockMediaError


class VisualAssetGenerationError(RuntimeError):
    """Raised when a storyboard cannot be converted into a complete asset set."""


class VisualAssetGenerator:
    """Generate only explicitly requested AI images; other media stays operator-supplied."""
    def __init__(self, provider=None, *, stock_provider=None):
        if provider is None and stock_provider is None:
            raise ValueError("Configure at least one explicit visual provider.")
        if provider is not None and not callable(getattr(provider, "generate", None)):
            raise ValueError("The image provider must expose generate().")
        if stock_provider is not None and not callable(getattr(stock_provider, "search_and_download", None)):
            raise ValueError("The stock provider must expose search_and_download().")
        self.provider = provider
        self.stock_provider = stock_provider

    def generate(self, *, visual_plan: dict[str, Any], output_dir: str | Path,
                 supplied_asset_paths: dict[str, str | Path] | None = None) -> dict:
        if not isinstance(visual_plan, dict):
            raise VisualAssetGenerationError("A visual plan object is required.")
        assets, storyboard = visual_plan.get("asset_manifest"), visual_plan.get("storyboard")
        if not isinstance(assets, list) or not assets or not isinstance(storyboard, list) or not storyboard:
            raise VisualAssetGenerationError("The visual plan needs a storyboard and asset manifest.")
        supplied = supplied_asset_paths or {}
        if not isinstance(supplied, dict):
            raise VisualAssetGenerationError("supplied_asset_paths must be an object.")

        by_id = {}
        for asset in assets:
            if not isinstance(asset, dict):
                raise VisualAssetGenerationError("Every planned asset must be an object.")
            aid = asset.get("asset_id")
            if not isinstance(aid, str) or not aid.strip() or aid in by_id:
                raise VisualAssetGenerationError("Asset IDs must be unique and non-empty.")
            by_id[aid] = asset

        scene_usage = {}
        for scene in storyboard:
            if not isinstance(scene, dict):
                raise VisualAssetGenerationError("Every storyboard scene must be an object.")
            scene_id = scene.get("scene_id")
            if not isinstance(scene_id, str) or not scene_id.strip() or scene_id in scene_usage:
                raise VisualAssetGenerationError("Storyboard scene IDs must be unique and non-empty.")
            used = set()
            shot_list = scene.get("shots")
            if shot_list is not None:
                if not isinstance(shot_list, list) or not shot_list:
                    raise VisualAssetGenerationError(f"Scene {scene_id} must contain at least one shot.")
                for shot in shot_list:
                    if not isinstance(shot, dict):
                        raise VisualAssetGenerationError("Every storyboard shot must be an object.")
                    aid = shot.get("asset_id")
                    if not isinstance(aid, str) or aid not in by_id:
                        raise VisualAssetGenerationError(f"Scene {scene_id} references an unknown asset.")
                    used.add(aid)
            else:
                ids = scene.get("asset_ids")
                if not isinstance(ids, list) or not ids:
                    raise VisualAssetGenerationError("Legacy scenes need at least one asset ID.")
                if any(not isinstance(aid, str) or aid not in by_id for aid in ids):
                    raise VisualAssetGenerationError(f"Scene {scene_id} references an unknown asset.")
                used.update(ids)
            for aid in used:
                scene_usage.setdefault(aid, set()).add(scene_id)

        # Validate every supplied file and all generation prompts before any provider call.
        for aid, asset in by_id.items():
            source = asset.get("source_type")
            if source in {"ai_generated", "ai_generated_image"}:
                if self.provider is None:
                    raise VisualAssetGenerationError(f"No image-generation provider is configured for {aid}.")
                prompt = asset.get("generation_prompt")
                if not isinstance(prompt, str) or not prompt.strip():
                    raise VisualAssetGenerationError(f"AI image asset {aid} has no generation prompt.")
                if asset.get("rights_status") in {"verified", "restricted", "permission_required"}:
                    raise VisualAssetGenerationError(f"AI asset {aid} must retain a reviewable rights status.")
            elif source == "ai_generated_video":
                raise VisualAssetGenerationError("AI video generation is not implemented; supply video media manually using an operator-supported source type.")
            elif source == "licensed_stock" and self.stock_provider is not None and aid not in supplied:
                query = asset.get("search_query")
                if not isinstance(query, str) or not query.strip():
                    raise VisualAssetGenerationError(f"Stock asset {aid} needs a specific search_query.")
            else:
                raw = supplied.get(aid)
                if not isinstance(raw, (str, Path)) or not str(raw).strip():
                    raise VisualAssetGenerationError(f"Non-AI asset {aid} must be supplied or have an enabled matching provider.")
                path = Path(raw).expanduser().resolve()
                if not path.is_file() or path.stat().st_size <= 0:
                    raise VisualAssetGenerationError(f"Supplied asset file is missing or empty: {aid}.")
        if set(supplied) - set(by_id):
            raise VisualAssetGenerationError("supplied_asset_paths contains unknown asset IDs.")

        destination = Path(output_dir).expanduser().resolve()
        destination.mkdir(parents=True, exist_ok=True)
        manifest_path = destination / "visual_generation_manifest.json"
        previous = {}
        if manifest_path.is_file():
            try:
                previous = json.loads(manifest_path.read_text(encoding="utf-8")).get("assets", {})
            except (json.JSONDecodeError, OSError):
                previous = {}

        paths, records = {}, {}
        for aid, asset in by_id.items():
            source = asset.get("source_type")
            if source not in {"ai_generated", "ai_generated_image"}:
                if source == "licensed_stock" and aid not in supplied and self.stock_provider is not None:
                    query = asset["search_query"].strip()
                    target_duration = asset.get("target_duration_seconds")
                    selection_criteria = json.dumps({
                        "query": query,
                        "aspect_ratio": visual_plan.get("aspect_ratio", "9:16"),
                        "target_duration_seconds": target_duration,
                    }, sort_keys=True)
                    criteria_hash = hashlib.sha256(selection_criteria.encode("utf-8")).hexdigest()
                    old = previous.get(aid, {}) if isinstance(previous, dict) else {}
                    old_path = Path(old.get("path", "")) if isinstance(old, dict) and old.get("path") else None
                    if old_path and old.get("selection_criteria_sha256") == criteria_hash and old_path.is_file():
                        if self._sha256(old_path) == old.get("sha256"):
                            paths[aid], records[aid] = str(old_path), old
                            continue
                    try:
                        downloaded = self.stock_provider.search_and_download(
                            query=query, output_path=destination / f"{aid}.mp4",
                            aspect_ratio=visual_plan.get("aspect_ratio", "9:16"),
                            target_duration_seconds=target_duration)
                    except StockMediaError as exc:
                        raise VisualAssetGenerationError(f"Stock sourcing failed for {aid}: {exc}") from exc
                    path = Path(downloaded.get("path", "")).expanduser().resolve()
                    if not path.is_file() or path.stat().st_size <= 0:
                        raise VisualAssetGenerationError(f"Stock provider did not create a file for {aid}.")
                    asset.update({
                        "source_url": downloaded.get("source_url", ""),
                        "creator": downloaded.get("creator", ""),
                        "attribution": downloaded.get("attribution", ""),
                        "rights_status": "unknown",
                        "rights_evidence": downloaded.get("rights_evidence", ""),
                        "license_url": downloaded.get("license_url", ""),
                    })
                    record = {
                        "asset_id": aid, "source_type": source, "path": str(path),
                        "provider": downloaded.get("provider", "unknown"),
                        "source_url": downloaded.get("source_url", ""),
                        "creator": downloaded.get("creator", ""),
                        "creator_url": downloaded.get("creator_url", ""),
                        "attribution": downloaded.get("attribution", ""),
                        "license_url": downloaded.get("license_url", ""),
                        "rights_status": "unknown",
                        "rights_evidence": downloaded.get("rights_evidence", ""),
                        "human_rights_review_required": True,
                        "query": query, "selection_criteria_sha256": criteria_hash,
                        "selection": downloaded.get("selection", {}),
                        "duration_seconds": downloaded.get("duration_seconds"),
                        "sha256": self._sha256(path), "size_bytes": path.stat().st_size,
                        "scene_ids": sorted(scene_usage.get(aid, set())),
                        "generated": False, "downloaded": True,
                    }
                    paths[aid], records[aid] = str(path), record
                    continue
                paths[aid] = str(Path(supplied[aid]).expanduser().resolve())
                records[aid] = {"source_type": source, "path": paths[aid], "generated": False,
                                "scene_ids": sorted(scene_usage.get(aid, set()))}
                continue
            scenes = sorted(scene_usage.get(aid, set()))
            if not scenes:
                raise VisualAssetGenerationError(f"Planned asset {aid} is unused.")
            prompt = self._build_prompt(visual_plan, asset, scenes)
            prompt_hash = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
            old = previous.get(aid, {}) if isinstance(previous, dict) else {}
            old_path = Path(old.get("path", "")) if isinstance(old, dict) and old.get("path") else None
            if old_path and old.get("prompt_sha256") == prompt_hash and old_path.is_file():
                if self._sha256(old_path) == old.get("sha256"):
                    paths[aid], records[aid] = str(old_path), old
                    continue
            output_path = destination / f"{aid}.png"
            try:
                generated = self.provider.generate(prompt=prompt, output_path=output_path,
                                                   aspect_ratio=visual_plan.get("aspect_ratio", "9:16"))
            except ImageGenerationError as exc:
                raise VisualAssetGenerationError(f"Generation failed for {aid}: {exc}") from exc
            path = Path(generated.get("path", output_path)).resolve()
            if not path.is_file() or path.stat().st_size <= 0:
                raise VisualAssetGenerationError(f"Image provider did not create a file for {aid}.")
            record = {
                "asset_id": aid, "source_type": source, "path": str(path),
                "mime_type": generated.get("mime_type", "image/png"),
                "model": generated.get("model", "unknown"), "size_bytes": path.stat().st_size,
                "sha256": self._sha256(path), "prompt_sha256": prompt_hash,
                "scene_ids": scenes, "rights_status": asset.get("rights_status", "unknown"),
                "human_rights_review_required": True, "generated": True,
            }
            paths[aid], records[aid] = str(path), record
            manifest_path.write_text(json.dumps({"status": "generated_awaiting_asset_intake_and_human_approval",
                                                 "assets": records}, indent=2, ensure_ascii=False), encoding="utf-8")

        result = {"status": "generated_awaiting_asset_intake_and_human_approval",
                  "asset_count": len(records),
                  "generated_count": sum(1 for item in records.values() if item.get("generated")),
                  "downloaded_count": sum(1 for item in records.values() if item.get("downloaded")),
                  "asset_paths": paths, "assets": records, "manifest_path": str(manifest_path)}
        manifest_path.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
        return result

    @staticmethod
    def _build_prompt(visual_plan, asset, scene_ids):
        prompt = asset["generation_prompt"].strip()
        return (
            f"Create one original visual asset for a cinematic story video. "
            f"Visual style: {visual_plan.get('visual_style', 'Cinematic visual storytelling')}. "
            f"Aspect ratio: {visual_plan.get('aspect_ratio', '9:16')}. "
            f"Storyboard scene IDs: {', '.join(scene_ids)}. Asset direction: {prompt} "
            "The single consistent narrator carries the story; this image silently illustrates narration. "
            "Do not invent dialogue, speech bubbles, lip-sync, cast lists, or character sheets. "
            "Show people only when required by the story. Maintain visual continuity. "
            "Do not add captions, watermarks, logos, or legible text unless explicitly requested. "
            "Any depiction of a real historical or public figure must clearly be an AI-generated "
            "reconstruction, never presented as authentic archival media."
        )

    @staticmethod
    def _sha256(path):
        digest = hashlib.sha256()
        with Path(path).open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()
