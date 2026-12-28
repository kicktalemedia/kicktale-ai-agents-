"""Local, scene-level voiceover generation from an approved script."""
from __future__ import annotations

import hashlib
import json
import re
import wave
from pathlib import Path
from typing import Any, Protocol


class TTSProvider(Protocol):
    def synthesize(self, text: str, output_path: str | Path, *, voice_profile: dict[str, Any] | None = None) -> None:
        """Write a complete WAV file for the exact supplied text."""
        ...


class VoiceoverError(RuntimeError):
    """Raised when narration cannot be safely generated or validated."""


def script_fingerprint(script: dict[str, Any]) -> str:
    canonical = json.dumps(script, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class VoiceoverAgent:
    """Creates one WAV per approved script scene and a machine-readable manifest."""

    def __init__(self, provider: TTSProvider):
        self.provider = provider

    def generate(self, approved_script: dict[str, Any], *, output_dir: str | Path,
                 voice_profile: dict[str, Any] | None = None) -> dict[str, Any]:
        if not isinstance(approved_script, dict):
            raise VoiceoverError("A human-approved script object is required.")
        scenes = approved_script.get("scenes")
        if not isinstance(scenes, list) or not scenes:
            raise VoiceoverError("Approved script must contain at least one scene.")
        destination = Path(output_dir).expanduser().resolve()
        destination.mkdir(parents=True, exist_ok=True)
        fingerprint = script_fingerprint(approved_script)
        profile = voice_profile or {}
        generated = []
        seen = set()

        for index, scene in enumerate(scenes, start=1):
            if not isinstance(scene, dict):
                raise VoiceoverError(f"Script scene {index} must be an object.")
            scene_id = scene.get("scene_id")
            narration = scene.get("narration")
            if not isinstance(scene_id, str) or not scene_id.strip() or scene_id in seen:
                raise VoiceoverError("Every scene must have a unique, non-empty scene_id.")
            if not isinstance(narration, str) or not narration.strip():
                raise VoiceoverError(f"Scene {scene_id} has no narration.")
            seen.add(scene_id)
            safe_id = re.sub(r"[^A-Za-z0-9_-]+", "-", scene_id).strip("-_")
            if not safe_id:
                raise VoiceoverError(f"Scene {scene_id} cannot be converted to a safe filename.")
            output_path = destination / f"{index:03d}-{safe_id}.wav"
            alignment = None
            aligned_synthesize = getattr(self.provider, "synthesize_with_alignment", None)
            if callable(aligned_synthesize):
                alignment = aligned_synthesize(narration, output_path, voice_profile=profile)
            else:
                self.provider.synthesize(narration, output_path, voice_profile=profile)
            if not output_path.is_file():
                raise VoiceoverError(f"TTS provider did not create audio for scene {scene_id}.")
            try:
                with wave.open(str(output_path), "rb") as audio:
                    channels = audio.getnchannels()
                    sample_rate = audio.getframerate()
                    frames = audio.getnframes()
                    sample_width = audio.getsampwidth()
                    duration = frames / float(sample_rate) if sample_rate else 0
            except (wave.Error, EOFError) as exc:
                raise VoiceoverError(f"Invalid WAV output for scene {scene_id}.") from exc
            if channels < 1 or sample_rate < 1 or frames < 1 or sample_width < 1 or duration <= 0:
                raise VoiceoverError(f"Empty or invalid audio output for scene {scene_id}.")
            generated.append({
                "scene_id": scene_id,
                "narration": narration,
                "audio_path": str(output_path),
                "duration_seconds": round(duration, 3),
                "sample_rate_hz": sample_rate,
                "channels": channels,
                "sample_width_bytes": sample_width,
                "script_sha256": fingerprint,
                **({"alignment": alignment} if isinstance(alignment, dict) else {}),
            })

        manifest = {
            "status": "ready",
            "script_sha256": fingerprint,
            "script_title": approved_script.get("working_title", ""),
            "voice_profile": profile,
            "provider": type(self.provider).__name__,
            "scene_audio": generated,
            "total_duration_seconds": round(sum(item["duration_seconds"] for item in generated), 3),
            "limitations": [
                "Audio was structurally inspected; a human must listen for pronunciation, pacing, artifacts, and emotional suitability.",
                "The WAV files are scene-level masters; music, sound effects, captions, and final mixing belong to later stages."
            ],
        }
        manifest_path = destination / "voiceover_manifest.json"
        manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
        manifest["manifest_path"] = str(manifest_path)
        return manifest
