"""Deterministic compiler for scene-level and multi-shot visual plans."""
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
    """Flatten scene shots onto a global timeline.

    Shots may use duration_seconds (strict sum validation) or duration_share
    (proportions scaled to the actual recorded scene voiceover). Legacy
    one-asset-per-scene storyboards remain supported.
    """
    if not isinstance(visual_plan, dict) or not isinstance(voiceover_manifest, dict):
        raise TimelineCompilationError("Visual plan and voiceover manifest must be objects.")
    if isinstance(duration_tolerance_seconds, bool) or not isinstance(duration_tolerance_seconds, (int, float)) or duration_tolerance_seconds < 0:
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

    assets = {}
    for asset in manifest_assets:
        if not isinstance(asset, dict):
            raise TimelineCompilationError("Every asset manifest entry must be an object.")
        aid = asset.get("asset_id")
        if not isinstance(aid, str) or not aid.strip() or aid in assets:
            raise TimelineCompilationError("Asset IDs must be non-empty and unique.")
        assets[aid] = asset

    voices, voice_order = {}, []
    for voice in voice_scenes:
        if not isinstance(voice, dict):
            raise TimelineCompilationError("Every voiceover scene entry must be an object.")
        sid, duration = voice.get("scene_id"), voice.get("duration_seconds")
        if not isinstance(sid, str) or not sid.strip() or sid in voices:
            raise TimelineCompilationError("Voiceover scene IDs must be non-empty and unique.")
        if isinstance(duration, bool) or not isinstance(duration, (int, float)) or duration <= 0:
            raise TimelineCompilationError(f"Voiceover duration is invalid for scene {sid}.")
        voices[sid] = voice
        voice_order.append(sid)

    order = [s.get("scene_id") if isinstance(s, dict) else None for s in storyboard]
    if len(storyboard) != len(voices) or order != voice_order:
        raise TimelineCompilationError("Storyboard scene order must exactly match voiceover scene order.")

    approved_asset_ids = approved_asset_ids or set()
    timeline, cursor, seen_scenes, seen_shots = [], 0.0, set(), set()
    for scene_index, scene in enumerate(storyboard, start=1):
        if not isinstance(scene, dict):
            raise TimelineCompilationError("Every storyboard scene must be an object.")
        sid = scene.get("scene_id")
        if not isinstance(sid, str) or sid not in voices or sid in seen_scenes:
            raise TimelineCompilationError("Storyboard scene IDs must be unique and match voiceover scenes.")
        seen_scenes.add(sid)
        voice_duration = float(voices[sid]["duration_seconds"])
        narration = scene.get("narration")
        if not isinstance(narration, str) or not narration.strip():
            raise TimelineCompilationError(f"Scene {sid} must preserve non-empty approved narration.")

        raw = scene.get("shots")
        if raw is None:
            ids = scene.get("asset_ids")
            if not isinstance(ids, list) or len(ids) != 1:
                raise TimelineCompilationError(f"Legacy scene {sid} must reference exactly one asset.")
            raw = [{"shot_id": f"{sid}-shot-1", "asset_id": ids[0],
                    "duration_seconds": voice_duration, "visual_type": "legacy_scene_visual"}]
        if not isinstance(raw, list) or not raw:
            raise TimelineCompilationError(f"Scene {sid} must contain at least one shot.")

        modes = set()
        prepared, total = [], 0.0
        for shot in raw:
            if not isinstance(shot, dict):
                raise TimelineCompilationError(f"Every shot in scene {sid} must be an object.")
            shot_id, aid = shot.get("shot_id"), shot.get("asset_id")
            if not isinstance(shot_id, str) or not shot_id.strip() or shot_id in seen_shots:
                raise TimelineCompilationError("Shot IDs must be non-empty and globally unique.")
            if not isinstance(aid, str) or aid not in assets:
                raise TimelineCompilationError(f"Shot {shot_id} references an unknown asset.")
            has_seconds, has_share = "duration_seconds" in shot, "duration_share" in shot
            if has_seconds == has_share:
                raise TimelineCompilationError(f"Shot {shot_id} must specify exactly one duration mode.")
            mode = "seconds" if has_seconds else "share"
            modes.add(mode)
            value = shot.get("duration_seconds") if has_seconds else shot.get("duration_share")
            if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
                raise TimelineCompilationError(f"Shot {shot_id} duration must be positive.")
            asset = assets[aid]
            source = asset.get("source_type")
            if source not in SUPPORTED_SOURCE_TYPES:
                raise TimelineCompilationError(f"Asset {aid} has unsupported source type {source!r}.")
            rights = asset.get("rights_status")
            if rights in {"restricted", "permission_required"}:
                raise TimelineCompilationError(f"Asset {aid} is not cleared for use.")
            if (source in {"archival", "licensed_stock", "user_supplied"}
                    and rights != "verified" and aid not in approved_asset_ids):
                raise TimelineCompilationError(
                    f"External asset {aid} requires verified rights status or an explicit "
                    "hash-bound human approval with rights review."
                )
            if source in {"ai_generated", "ai_generated_image", "ai_generated_video"} and aid not in approved_asset_ids:
                raise TimelineCompilationError(f"AI-generated asset {aid} requires explicit human asset approval.")
            seen_shots.add(shot_id)
            prepared.append((shot, aid, source, float(value)))
            total += float(value)

        if len(modes) != 1:
            raise TimelineCompilationError(f"Scene {sid} cannot mix duration_seconds and duration_share.")
        if modes == {"share"}:
            if abs(total - 1.0) > 0.001:
                raise TimelineCompilationError(f"Shot duration_share values for scene {sid} must sum to 1.0.")
            durations = [voice_duration * item[3] for item in prepared]
            # Keep the final boundary exact even when shares sum within tolerance.
            durations[-1] += voice_duration - sum(durations)
        else:
            if abs(total - voice_duration) > duration_tolerance_seconds:
                raise TimelineCompilationError(
                    f"Shot durations for scene {sid} total {total:.3f}s but voiceover is {voice_duration:.3f}s."
                )
            durations = [item[3] for item in prepared]
            durations[-1] += voice_duration - total

        scene_cursor = cursor
        for shot_index, ((shot, aid, source, _), duration) in enumerate(zip(prepared, durations), start=1):
            start, end = scene_cursor, scene_cursor + duration
            timeline.append({
                "scene_id": sid, "scene_index": scene_index, "shot_id": shot["shot_id"],
                "shot_index": shot_index, "asset_id": aid, "source_type": source,
                "visual_type": shot.get("visual_type", "cinematic_visual"),
                "start_seconds": round(start, 6), "end_seconds": round(end, 6),
                "duration_seconds": round(duration, 6),
                "visual_concept": shot.get("visual_concept", ""),
                "shot_composition": shot.get("shot_composition", ""),
                "camera_motion": shot.get("camera_motion"),
                "transition_in": shot.get("transition_in", "hard_cut"),
            })
            scene_cursor = end
        cursor += voice_duration

    if seen_scenes != set(voices):
        raise TimelineCompilationError("Every voiceover scene must appear exactly once in the storyboard.")
    return {"timeline_version": 1, "timebase": "global_seconds",
            "duration_seconds": round(cursor, 6), "scene_count": len(storyboard),
            "shot_count": len(timeline), "shots": timeline}
