"""Deterministic compiler for scene-level and multi-shot visual plans.

The compiler is side-effect free: no file I/O, FFmpeg calls, provider requests,
or asset downloads. Output times are global video-timeline seconds.
"""
from __future__ import annotations
from typing import Any


class TimelineCompilationError(ValueError):
    """Raised when a visual plan cannot be compiled safely."""


SUPPORTED_SOURCE_TYPES = {
    "archival", "licensed_stock", "user_supplied", "ai_generated",
    "ai_generated_image", "ai_generated_video", "original_graphic",
    "map", "chart", "typography", "motion_graphic",
}


def compile_timeline(*, visual_plan: dict[str, Any],
                     voiceover_manifest: dict[str, Any],
                     approved_asset_ids: set[str] | None = None,
                     duration_tolerance_seconds: float = 0.08) -> dict[str, Any]:
    """Flatten ordered scene shots onto one deterministic global timeline.

    New scenes use shots[{shot_id, asset_id, duration_seconds}]. Legacy
    scenes with exactly one asset_ids entry remain supported.
    """
    if not isinstance(visual_plan, dict) or not isinstance(voiceover_manifest, dict):
        raise TimelineCompilationError("Visual plan and voiceover manifest must be objects.")
    if isinstance(duration_tolerance_seconds, bool) or duration_tolerance_seconds < 0:
        raise TimelineCompilationError("Duration tolerance must be non-negative.")
    storyboard = visual_plan.get("storyboard")
    manifest_assets = visual_plan.get("asset_manifest")
    voice_scenes = voiceover_manifest.get("scene_audio")
    if not isinstance(storyboard, list) or not storyboard:
        raise TimelineCompilationError("A non-empty storyboard is required.")
    if not isinstance(manifest_assets, list) or not manifest_assets:
        raise TimelineCompilationError("A non-empty asset manifest is required.")
    if not isinstance(voice_scenes, list) or not voice_scenes:
        raise TimelineCompilationError("A non-empty voiceover scene list is required.")

    assets: dict[str, dict[str, Any]] = {}
    for asset in manifest_assets:
        if not isinstance(asset, dict):
            raise TimelineCompilationError("Every asset manifest entry must be an object.")
        asset_id = asset.get("asset_id")
        if not isinstance(asset_id, str) or not asset_id.strip() or asset_id in assets:
            raise TimelineCompilationError("Asset IDs must be non-empty and unique.")
        assets[asset_id] = asset

    voices: dict[str, dict[str, Any]] = {}
    voice_order: list[str] = []
    for voice in voice_scenes:
        if not isinstance(voice, dict):
            raise TimelineCompilationError("Every voiceover scene entry must be an object.")
        scene_id = voice.get("scene_id")
        duration = voice.get("duration_seconds")
        if not isinstance(scene_id, str) or not scene_id.strip() or scene_id in voices:
            raise TimelineCompilationError("Voiceover scene IDs must be non-empty and unique.")
        if isinstance(duration, bool) or not isinstance(duration, (int, float)) or duration <= 0:
            raise TimelineCompilationError(f"Voiceover duration is invalid for scene {scene_id}.")
        voices[scene_id] = voice
        voice_order.append(scene_id)

    if len(storyboard) != len(voices):
        raise TimelineCompilationError("Storyboard and voiceover must contain the same number of scenes.")
    storyboard_order = [scene.get("scene_id") if isinstance(scene, dict) else None for scene in storyboard]
    if storyboard_order != voice_order:
        raise TimelineCompilationError("Storyboard scene order must exactly match voiceover scene order.")
    approved_asset_ids = approved_asset_ids or set()
    timeline: list[dict[str, Any]] = []
    cursor = 0.0
    seen_scenes: set[str] = set()
    seen_shots: set[str] = set()

    for scene_index, scene in enumerate(storyboard, start=1):
        if not isinstance(scene, dict):
            raise TimelineCompilationError("Every storyboard scene must be an object.")
        scene_id = scene.get("scene_id")
        if not isinstance(scene_id, str) or scene_id not in voices or scene_id in seen_scenes:
            raise TimelineCompilationError("Storyboard scene IDs must be unique and match voiceover scenes.")
        seen_scenes.add(scene_id)
        voice_duration = float(voices[scene_id]["duration_seconds"])
        narration = scene.get("narration")
        if not isinstance(narration, str) or not narration.strip():
            raise TimelineCompilationError(f"Scene {scene_id} must preserve non-empty approved narration.")

        raw_shots = scene.get("shots")
        if raw_shots is None:
            asset_ids = scene.get("asset_ids")
            if not isinstance(asset_ids, list) or len(asset_ids) != 1:
                raise TimelineCompilationError(
                    f"Legacy scene {scene_id} must reference exactly one asset; use shots for multi-shot scenes."
                )
            raw_shots = [{
                "shot_id": f"{scene_id}-shot-1",
                "asset_id": asset_ids[0],
                "duration_seconds": voice_duration,
                "visual_type": "legacy_scene_visual",
            }]
        if not isinstance(raw_shots, list) or not raw_shots:
            raise TimelineCompilationError(f"Scene {scene_id} must contain at least one shot.")

        prepared = []
        total = 0.0
        for shot_index, shot in enumerate(raw_shots, start=1):
            if not isinstance(shot, dict):
                raise TimelineCompilationError(f"Every shot in scene {scene_id} must be an object.")
            shot_id = shot.get("shot_id")
            asset_id = shot.get("asset_id")
            duration = shot.get("duration_seconds")
            if not isinstance(shot_id, str) or not shot_id.strip() or shot_id in seen_shots:
                raise TimelineCompilationError("Shot IDs must be non-empty and globally unique.")
            if not isinstance(asset_id, str) or asset_id not in assets:
                raise TimelineCompilationError(f"Shot {shot_id} references an unknown asset.")
            if isinstance(duration, bool) or not isinstance(duration, (int, float)) or duration <= 0:
                raise TimelineCompilationError(f"Shot {shot_id} needs a positive duration_seconds.")
            asset = assets[asset_id]
            source_type = asset.get("source_type")
            if source_type not in SUPPORTED_SOURCE_TYPES:
                raise TimelineCompilationError(f"Asset {asset_id} has unsupported source type {source_type!r}.")
            rights = asset.get("rights_status")
            if rights in {"restricted", "permission_required"}:
                raise TimelineCompilationError(f"Asset {asset_id} is not cleared for use.")
            if source_type in {"archival", "licensed_stock", "user_supplied"} and rights != "verified":
                raise TimelineCompilationError(f"External asset {asset_id} requires verified rights status.")
            if source_type in {"ai_generated", "ai_generated_image", "ai_generated_video"} and asset_id not in approved_asset_ids:
                raise TimelineCompilationError(f"AI-generated asset {asset_id} requires explicit human asset approval.")
            seen_shots.add(shot_id)
            duration = float(duration)
            total += duration
            prepared.append((shot, asset_id, source_type, duration))

        if abs(total - voice_duration) > duration_tolerance_seconds:
            raise TimelineCompilationError(
                f"Shot durations for scene {scene_id} total {total:.3f}s but voiceover is {voice_duration:.3f}s."
            )
        # Absorb harmless floating-point/rounding residue into the final shot so
        # scene boundaries remain contiguous on the global timeline.
        if prepared:
            shot, asset_id, source_type, duration = prepared[-1]
            prepared[-1] = (shot, asset_id, source_type, duration + (voice_duration - total))
        scene_cursor = cursor
        for shot_index, (shot, asset_id, source_type, duration) in enumerate(prepared, start=1):
            start = scene_cursor
            end = start + duration
            timeline.append({
                "scene_id": scene_id,
                "scene_index": scene_index,
                "shot_id": shot["shot_id"],
                "shot_index": shot_index,
                "asset_id": asset_id,
                "source_type": source_type,
                "visual_type": shot.get("visual_type", "cinematic_visual"),
                "start_seconds": round(start, 6),
                "end_seconds": round(end, 6),
                "duration_seconds": round(duration, 6),
                "visual_concept": shot.get("visual_concept", ""),
                "shot_composition": shot.get("shot_composition", ""),
                "camera_motion": shot.get("camera_motion", "none"),
                "transition_in": shot.get("transition_in", "hard_cut"),
            })
            scene_cursor = end
        cursor += voice_duration

    if seen_scenes != set(voices):
        raise TimelineCompilationError("Every voiceover scene must appear exactly once in the storyboard.")
    return {
        "timeline_version": 1,
        "timebase": "global_seconds",
        "duration_seconds": round(cursor, 6),
        "scene_count": len(storyboard),
        "shot_count": len(timeline),
        "shots": timeline,
    }
