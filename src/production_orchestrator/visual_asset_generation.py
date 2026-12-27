"""Generate storyboard AI assets while preserving manual assets for operator intake."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from production_orchestrator.providers.gemini_image import ImageGenerationError


class VisualAssetGenerationError(RuntimeError):
    """Raised when a storyboard cannot be converted into a complete asset set."""


class VisualAssetGenerator:
    """Generate only assets explicitly marked ai_generated in a validated visual plan.

    Non-AI assets remain operator-supplied. This class does not approve rights,
    authenticate reviewers, or publish generated media.
    """

    def __init__(self, provider):
        if provider is None or not callable(getattr(provider, "generate", None)):
            raise ValueError("A configured image provider with generate() is required.")
        self.provider = provider

    def generate(self, *, visual_plan: dict[str, Any], output_dir: str | Path,
                 supplied_asset_paths: dict[str, str | Path] | None = None) -> dict:
        if not isinstance(visual_plan, dict):
            raise VisualAssetGenerationError("A visual plan object is required.")
        assets = visual_plan.get("asset_manifest")
        storyboard = visual_plan.get("storyboard")
        if not isinstance(assets, list) or not assets:
            raise VisualAssetGenerationError("The visual plan has no asset manifest.")
        if not isinstance(storyboard, list) or not storyboard:
            raise VisualAssetGenerationError("The visual plan has no storyboard.")
        supplied = supplied_asset_paths or {}
        if not isinstance(supplied, dict):
            raise VisualAssetGenerationError("supplied_asset_paths must be an object.")

        by_id = {}
        for asset in assets:
            if not isinstance(asset, dict):
                raise VisualAssetGenerationError("Every planned asset must be an object.")
            asset_id = asset.get("asset_id")
            if not isinstance(asset_id, str) or not asset_id.strip() or asset_id in by_id:
                raise VisualAssetGenerationError("Asset IDs must be unique and non-empty.")
            by_id[asset_id] = asset

        scene_usage = {}
        for shot in storyboard:
            if not isinstance(shot, dict):
                raise VisualAssetGenerationError("Every storyboard shot must be an object.")
            scene_id, ids = shot.get("scene_id"), shot.get("asset_ids")
            if not isinstance(scene_id, str) or not scene_id.strip() or not isinstance(ids, list):
                raise VisualAssetGenerationError("Every storyboard shot needs a scene ID and asset list.")
            if scene_id in scene_usage:
                raise VisualAssetGenerationError(f"Duplicate storyboard scene: {scene_id}.")
            if len(ids) != 1 or not isinstance(ids[0], str) or ids[0] not in by_id:
                raise VisualAssetGenerationError(
                    "Each scene must reference exactly one known asset for the current renderer."
                )
            scene_usage[scene_id] = ids[0]

        # Validate all operator-supplied files before spending on any generation.
        for asset_id, asset in by_id.items():
            if asset.get("source_type") == "ai_generated":
                prompt = asset.get("generation_prompt")
                if not isinstance(prompt, str) or not prompt.strip():
                    raise VisualAssetGenerationError(f"AI asset {asset_id} has no generation prompt.")
                if asset.get("rights_status") in {"verified", "restricted", "permission_required"}:
                    raise VisualAssetGenerationError(
                        f"AI asset {asset_id} must retain an unverified, reviewable rights status."
                    )
            else:
                raw_path = supplied.get(asset_id)
                if not isinstance(raw_path, (str, Path)) or not str(raw_path).strip():
                    raise VisualAssetGenerationError(
                        f"Non-AI asset {asset_id} must be supplied by the operator."
                    )
                path = Path(raw_path).expanduser().resolve()
                if not path.is_file() or path.stat().st_size <= 0:
                    raise VisualAssetGenerationError(f"Supplied asset file is missing or empty: {asset_id}.")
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

        asset_paths = {}
        records = {}
        for asset_id, asset in by_id.items():
            if asset.get("source_type") != "ai_generated":
                asset_paths[asset_id] = str(Path(supplied[asset_id]).expanduser().resolve())
                records[asset_id] = {"source_type": asset.get("source_type"), "path": asset_paths[asset_id],
                                     "generated": False}
                continue

            scenes = sorted(scene_id for scene_id, used_id in scene_usage.items() if used_id == asset_id)
            if not scenes:
                raise VisualAssetGenerationError(f"Planned asset {asset_id} is unused.")
            prompt = self._build_prompt(visual_plan, asset, scenes)
            prompt_hash = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
            old = previous.get(asset_id, {}) if isinstance(previous, dict) else {}
            old_path = Path(old.get("path", "")) if isinstance(old, dict) and old.get("path") else None
            if old_path and old.get("prompt_sha256") == prompt_hash and old_path.is_file():
                actual_hash = self._sha256(old_path)
                if actual_hash == old.get("sha256"):
                    asset_paths[asset_id] = str(old_path)
                    records[asset_id] = old
                    continue

            output_path = destination / f"{asset_id}.png"
            try:
                generated = self.provider.generate(
                    prompt=prompt, output_path=output_path,
                    aspect_ratio=visual_plan.get("aspect_ratio", "9:16"),
                )
            except ImageGenerationError as exc:
                raise VisualAssetGenerationError(f"Generation failed for {asset_id}: {exc}") from exc
            path = Path(generated.get("path", output_path)).resolve()
            if not path.is_file() or path.stat().st_size <= 0:
                raise VisualAssetGenerationError(f"Image provider did not create a file for {asset_id}.")
            digest = self._sha256(path)
            record = {
                "asset_id": asset_id, "source_type": "ai_generated", "path": str(path),
                "mime_type": generated.get("mime_type", "image/png"),
                "model": generated.get("model", "unknown"), "size_bytes": path.stat().st_size,
                "sha256": digest, "prompt_sha256": prompt_hash,
                "scene_ids": scenes, "rights_status": asset.get("rights_status", "unknown"),
                "human_rights_review_required": True, "generated": True,
            }
            records[asset_id] = record
            asset_paths[asset_id] = str(path)
            manifest_path.write_text(json.dumps({
                "status": "generated_awaiting_asset_intake_and_human_approval",
                "assets": records,
            }, indent=2, ensure_ascii=False), encoding="utf-8")

        manifest = {
            "status": "generated_awaiting_asset_intake_and_human_approval",
            "asset_count": len(records), "generated_count": sum(1 for x in records.values() if x.get("generated")),
            "asset_paths": asset_paths, "assets": records, "manifest_path": str(manifest_path),
        }
        manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
        return manifest

    @staticmethod
    def _build_prompt(visual_plan, asset, scene_ids):
        style = visual_plan.get("visual_style", "Cinematic visual storytelling")
        aspect = visual_plan.get("aspect_ratio", "9:16")
        prompt = asset["generation_prompt"].strip()
        return (
            f"Create one original visual asset for a cinematic story video. "
            f"Visual style: {style}. Aspect ratio: {aspect}. "
            f"Storyboard scene IDs: {', '.join(scene_ids)}. "
            f"Asset description and direction: {prompt} "
            "This is a narrator-led story video: the single narrator carries the story; this image is silent visual illustration of the narration, not a dialogue scene. Do not invent character dialogue, speech bubbles, lip-sync direction, a cast list, or character reference sheets. Depict people only when required by the narration and visual concept; do not force a person into every scene. Maintain continuity with the supplied visual direction. Do not add captions, "
            "watermarks, logos, fake news labels, or legible text unless the prompt explicitly "
            "requires a specific in-scene text element. If depicting a real historical or public "
            "figure, make clear this is an AI-generated visual reconstruction, not authentic archival footage."
        )

    @staticmethod
    def _sha256(path):
        digest = hashlib.sha256()
        with Path(path).open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()
