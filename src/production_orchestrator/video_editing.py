"""Local FFmpeg renderer for scene-level story videos."""
from __future__ import annotations

import json
import subprocess
import tempfile
import textwrap
from pathlib import Path
from typing import Any

from production_orchestrator.voiceover import script_fingerprint
from production_orchestrator.captions import build_phrase_cues, format_srt


class VideoEditingError(RuntimeError):
    """Raised when the render inputs or FFmpeg output are invalid."""


class FFmpegVideoEditor:
    """Assembles approved visuals and per-scene narration into an MP4 master."""

    IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
    VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".webm", ".m4v"}

    def __init__(self, *, ffmpeg: str = "ffmpeg", ffprobe: str = "ffprobe", timeout_seconds: int = 900):
        self.ffmpeg = ffmpeg
        self.ffprobe = ffprobe
        self.timeout_seconds = timeout_seconds
        if timeout_seconds < 1:
            raise ValueError("timeout_seconds must be positive.")

    def render(self, *, approved_script: dict[str, Any], visual_plan: dict[str, Any],
               voiceover_manifest: dict[str, Any], asset_paths: dict[str, str | Path],
               output_dir: str | Path, approved_asset_ids: set[str] | None = None,
               width: int | None = None, height: int | None = None,
               transition: str = "fade", transition_seconds: float = 0.25,
               background_music_path: str | Path | None = None, music_volume: float = 0.16,
               sound_effects: list[dict[str, Any]] | None = None,
               camera_motion: str = "slow_zoom", burn_captions: bool = False,
               caption_font_size: int = 22, caption_margin_vertical: int = 150) -> dict[str, Any]:
        if script_fingerprint(approved_script) != voiceover_manifest.get("script_sha256"):
            raise VideoEditingError("Voiceover was not generated from this exact approved script.")
        if camera_motion not in {"none", "slow_zoom"}:
            raise VideoEditingError("camera_motion must be none or slow_zoom.")
        if transition not in {"hard_cut", "fade", "cross_dissolve"}:
            raise VideoEditingError("transition must be hard_cut or fade.")
        if transition_seconds < 0 or transition_seconds > 2:
            raise VideoEditingError("transition_seconds must be between 0 and 2.")
        if not isinstance(burn_captions, bool):
            raise VideoEditingError("burn_captions must be a boolean.")
        if isinstance(caption_font_size, bool) or not isinstance(caption_font_size, int) or not 16 <= caption_font_size <= 48:
            raise VideoEditingError("caption_font_size must be an integer from 16 to 48.")
        if isinstance(caption_margin_vertical, bool) or not isinstance(caption_margin_vertical, int) or not 40 <= caption_margin_vertical <= 500:
            raise VideoEditingError("caption_margin_vertical must be an integer from 40 to 500.")
        if not 0 <= music_volume <= 1:
            raise VideoEditingError("music_volume must be between 0 and 1.")
        scenes = approved_script.get("scenes")
        storyboard = visual_plan.get("storyboard")
        manifest_assets = visual_plan.get("asset_manifest")
        voice_scenes = voiceover_manifest.get("scene_audio")
        if not all(isinstance(x, list) and x for x in (scenes, storyboard, manifest_assets, voice_scenes)):
            raise VideoEditingError("Approved script, storyboard, asset manifest, and voiceover audio are required.")
        if len(scenes) != len(storyboard) or len(scenes) != len(voice_scenes):
            raise VideoEditingError("Script, storyboard, and voiceover must contain the same number of scenes.")
        if not isinstance(asset_paths, dict):
            raise VideoEditingError("asset_paths must map visual asset IDs to local files.")
        approved_asset_ids = approved_asset_ids or set()
        asset_by_id = {a.get("asset_id"): a for a in manifest_assets if isinstance(a, dict)}
        voice_by_scene = {a.get("scene_id"): a for a in voice_scenes if isinstance(a, dict)}
        if len(voice_by_scene) != len(voice_scenes):
            raise VideoEditingError("Voiceover scene IDs must be unique.")
        for index, scene in enumerate(scenes):
            shot = storyboard[index]
            if shot.get("scene_id") != scene.get("scene_id") or shot.get("narration") != scene.get("narration"):
                raise VideoEditingError("Storyboard must preserve approved scene order and narration exactly.")
            if scene.get("scene_id") not in voice_by_scene:
                raise VideoEditingError(f"Voiceover missing for scene {scene.get('scene_id')}.")
        resolved = []
        for index, shot in enumerate(storyboard):
            ids = shot.get("asset_ids")
            if not isinstance(ids, list) or len(ids) != 1:
                raise VideoEditingError("Each scene must currently reference exactly one resolved visual asset.")
            asset_id = ids[0]
            asset = asset_by_id.get(asset_id)
            if not asset:
                raise VideoEditingError(f"Visual asset {asset_id} is missing from the asset manifest.")
            rights = asset.get("rights_status")
            source_type = asset.get("source_type")
            if rights in {"restricted", "permission_required"}:
                raise VideoEditingError(f"Asset {asset_id} is not cleared for use.")
            if source_type in {"archival", "licensed_stock", "user_supplied"} and rights != "verified":
                raise VideoEditingError(f"External asset {asset_id} requires verified rights evidence.")
            if source_type == "ai_generated" and asset_id not in approved_asset_ids:
                raise VideoEditingError(f"AI-generated asset {asset_id} requires explicit human asset approval.")
            if source_type not in {"archival", "licensed_stock", "user_supplied", "ai_generated", "original_graphic", "map", "chart", "typography"}:
                raise VideoEditingError(f"Unsupported asset source type: {source_type}.")
            local_path = Path(asset_paths.get(asset_id, "")).expanduser().resolve()
            if not local_path.is_file():
                raise VideoEditingError(f"Local file is missing for asset {asset_id}.")
            ext = local_path.suffix.lower()
            if ext not in self.IMAGE_EXTENSIONS | self.VIDEO_EXTENSIONS:
                raise VideoEditingError(f"Unsupported visual file extension for asset {asset_id}.")
            voice = voice_by_scene[shot["scene_id"]]
            audio_path = Path(voice.get("audio_path", "")).expanduser().resolve()
            if not audio_path.is_file():
                raise VideoEditingError(f"Voiceover WAV is missing for scene {shot['scene_id']}.")
            planned = float(shot.get("end_seconds", 0)) - float(shot.get("start_seconds", 0))
            audio_duration = float(voice.get("duration_seconds", 0))
            if planned <= 0 or audio_duration <= 0:
                raise VideoEditingError(f"Invalid scene or audio duration for {shot['scene_id']}.")
            resolved.append((shot, local_path, audio_path, max(planned, audio_duration), ext))
        if transition == "cross_dissolve" and len(resolved) > 1:
            shortest = min(item[3] for item in resolved)
            if transition_seconds <= 0 or transition_seconds > shortest / 2:
                raise VideoEditingError("Cross-dissolve duration must be positive and no more than half the shortest scene.")

        aspect = visual_plan.get("aspect_ratio", "9:16")
        if width is None or height is None:
            dimensions = {"9:16": (1080, 1920), "16:9": (1920, 1080), "1:1": (1080, 1080), "4:5": (1080, 1350)}
            width, height = dimensions.get(aspect, (1080, 1920))
        if width < 2 or height < 2 or width % 2 or height % 2:
            raise VideoEditingError("Output width and height must be positive even numbers.")

        music_path = Path(background_music_path).expanduser().resolve() if background_music_path else None
        if music_path is not None and not music_path.is_file():
            raise VideoEditingError("Background music file does not exist.")
        resolved_effects = []
        for effect in (sound_effects or []):
            if not isinstance(effect, dict):
                raise VideoEditingError("Each sound effect must be an object.")
            path = Path(effect.get("path", "")).expanduser().resolve()
            at = float(effect.get("at_seconds", -1))
            volume = float(effect.get("volume", 0.7))
            if not path.is_file() or at < 0 or volume < 0 or volume > 2:
                raise VideoEditingError("Sound effects need a file, non-negative start time and volume from 0 to 2.")
            resolved_effects.append((path, at, volume))
        destination = Path(output_dir).expanduser().resolve()
        destination.mkdir(parents=True, exist_ok=True)
        output_video = destination / "rendered_video.mp4"
        captions_path = destination / "captions.srt"
        timeline = []
        cursor = 0.0
        all_aligned = True
        for shot, _, _, duration, _ in resolved:
            voice = voice_by_scene[shot["scene_id"]]
            alignment = voice.get("alignment")
            if isinstance(alignment, dict):
                try:
                    timeline.extend(build_phrase_cues(shot.get("narration", ""), alignment, offset=cursor))
                except ValueError as exc:
                    raise VideoEditingError(f"Invalid speech alignment for scene {shot['scene_id']}: {exc}") from exc
            else:
                all_aligned = False
                timeline.append((cursor, cursor + duration, shot.get("narration", "")))
            cursor += duration
        captions_path.write_text(format_srt(timeline), encoding="utf-8")

        with tempfile.TemporaryDirectory(prefix="video-edit-", dir=str(destination)) as work:
            work_dir = Path(work)
            segment_paths = []
            for index, (shot, visual, audio, duration, ext) in enumerate(resolved, start=1):
                segment = work_dir / f"segment-{index:04d}.mp4"
                if ext in self.IMAGE_EXTENSIONS:
                    visual_input = ["-loop", "1", "-framerate", "30", "-i", str(visual)]
                else:
                    visual_input = ["-stream_loop", "-1", "-i", str(visual)]
                if ext in self.IMAGE_EXTENSIONS and camera_motion == "slow_zoom":
                    # A restrained 4% center zoom avoids abrupt movement and works with still images.
                    zoom_width = round(width * 1.06 / 2) * 2
                    zoom_height = round(height * 1.06 / 2) * 2
                    video_filter = (f"scale={zoom_width}:{zoom_height}:"
                        f"force_original_aspect_ratio=increase,crop={zoom_width}:{zoom_height},"
                        f"setsar=1,zoompan=z='min(1+0.00035*on,1.04)':"
                        f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
                        f"d=1:s={width}x{height}:fps=30")
                else:
                    video_filter = f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},setsar=1,fps=30"
                if transition == "fade" and transition_seconds > 0:
                    fade = min(transition_seconds, duration / 3)
                    video_filter += f",fade=t=in:st=0:d={fade:.3f},fade=t=out:st={max(0, duration-fade):.3f}:d={fade:.3f}"
                video_filter += ",format=yuv420p"
                command = [self.ffmpeg, "-hide_banner", "-loglevel", "error", "-y"]
                command.extend(visual_input)
                command.extend(["-i", str(audio), "-t", f"{duration:.3f}", "-vf", video_filter,
                    "-af", "apad", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                    "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
                    "-movflags", "+faststart", str(segment)])
                self._run(command, "FFmpeg failed to render a scene.")
                if not segment.is_file() or segment.stat().st_size == 0:
                    raise VideoEditingError(f"FFmpeg did not create scene segment {index}.")
                segment_paths.append(segment)
            if transition == "cross_dissolve" and len(segment_paths) > 1:
                dissolve_command = [self.ffmpeg, "-hide_banner", "-loglevel", "error", "-y"]
                for segment_path in segment_paths:
                    dissolve_command.extend(["-i", str(segment_path)])
                filter_parts = []
                for index in range(len(segment_paths)):
                    filter_parts.append(f"[{index}:v]settb=AVTB,setpts=PTS-STARTPTS[v{index}]")
                previous = "[v0]"
                elapsed = resolved[0][3]
                for index in range(1, len(segment_paths)):
                    offset = elapsed - transition_seconds
                    output_label = f"[vx{index}]"
                    filter_parts.append(
                        f"{previous}[v{index}]xfade=transition=fade:duration={transition_seconds:.3f}:"
                        f"offset={offset:.3f}{output_label}")
                    previous = output_label
                    elapsed += resolved[index][3] - transition_seconds
                audio_inputs = "".join(f"[{index}:a]" for index in range(len(segment_paths)))
                filter_parts.append(f"{audio_inputs}concat=n={len(segment_paths)}:v=0:a=1[aout]")
                dissolve_command.extend(["-filter_complex", ";".join(filter_parts),
                    "-map", previous, "-map", "[aout]", "-c:v", "libx264",
                    "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
                    "-movflags", "+faststart", str(output_video)])
                self._run(dissolve_command, "FFmpeg failed to render cross-dissolve transitions.")
            else:
                concat_file = work_dir / "concat.txt"
                concat_file.write_text("\n".join("file '" + str(p).replace("'", "'\\''") + "'" for p in segment_paths) + "\n", encoding="utf-8")
                self._run([self.ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
                    "-f", "concat", "-safe", "0", "-i", str(concat_file), "-c", "copy",
                    "-movflags", "+faststart", str(output_video)], "FFmpeg failed to assemble the final video.")

            if music_path is not None or resolved_effects:
                mixed_video = work_dir / "mixed-video.mp4"
                mix_command = [self.ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(output_video)]
                if music_path is not None:
                    mix_command.extend(["-stream_loop", "-1", "-i", str(music_path)])
                for path, _, _ in resolved_effects:
                    mix_command.extend(["-i", str(path)])
                filters = ["[0:a]volume=1[narration]"]
                labels = ["[narration]"]
                input_index = 1
                if music_path is not None:
                    fade_duration = min(2.0, cursor)
                    fade_start = max(0.0, cursor - fade_duration)
                    filters.append(f"[{input_index}:a]volume={music_volume:.3f},afade=t=out:st={fade_start:.3f}:d={fade_duration:.3f}[music]")
                    labels.append("[music]")
                    input_index += 1
                for effect_index, (_, at, volume) in enumerate(resolved_effects):
                    delay = round(at * 1000)
                    label = "sfx" + str(effect_index)
                    filters.append(f"[{input_index}:a]volume={volume:.3f},adelay={delay}|{delay}[{label}]")
                    labels.append("[" + label + "]")
                    input_index += 1
                filters.append("".join(labels) + f"amix=inputs={len(labels)}:duration=first:dropout_transition=2[aout]")
                mix_command.extend(["-filter_complex", ";".join(filters), "-map", "0:v:0", "-map", "[aout]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(mixed_video)])
                self._run(mix_command, "FFmpeg failed to mix music and sound effects.")
                if not mixed_video.is_file() or mixed_video.stat().st_size == 0:
                    raise VideoEditingError("FFmpeg did not create the audio-mixed video.")
                mixed_video.replace(output_video)

            if burn_captions:
                burned_video = work_dir / "captions-burned.mp4"
                subtitle_path = str(captions_path.resolve()).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
                subtitle_filter = (
                    f"subtitles='{subtitle_path}':force_style='FontName=Arial,FontSize={caption_font_size},"
                    f"Bold=1,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,"
                    f"BorderStyle=1,Outline=3,Shadow=1,Alignment=2,MarginV={caption_margin_vertical}'"
                )
                self._run([self.ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
                    "-i", str(output_video), "-vf", subtitle_filter, "-c:v", "libx264",
                    "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                    "-c:a", "copy", "-movflags", "+faststart", str(burned_video)],
                    "FFmpeg could not burn captions. Use an FFmpeg build with the subtitles/libass filter.")
                if not burned_video.is_file() or burned_video.stat().st_size == 0:
                    raise VideoEditingError("FFmpeg did not create the captioned MP4.")
                burned_video.replace(output_video)

        if not output_video.is_file() or output_video.stat().st_size == 0:
            raise VideoEditingError("Final MP4 was not created.")
        probe = self._probe(output_video)
        return {
            "status": "ready",
            "video_path": str(output_video),
            "captions_path": str(captions_path),
            "duration_seconds": probe["duration_seconds"],
            "width": probe["width"],
            "height": probe["height"],
            "codec": probe["codec"],
            "script_sha256": voiceover_manifest["script_sha256"],
            "scene_count": len(scenes),
            "audio_tracks": {"narration": True, "background_music": music_path is not None, "sound_effect_count": len(resolved_effects)},
            "render_settings": {"transition": transition, "transition_seconds": transition_seconds if transition in {"fade", "cross_dissolve"} else 0, "camera_motion": camera_motion, "burn_captions": burn_captions, "caption_timing": "character_aligned" if all_aligned else "scene_level_or_mixed"},
            "limitations": [
                "Cross-dissolves overlap visuals while keeping scene narration audio concatenated in order.",
                "One visual asset per scene is still required.",
                "Character-level timing is available from providers that return alignment; other providers retain scene-level timing.",
                "The SRT sidecar is always exported; burned-in captions are optional and require FFmpeg with libass.",
                "A human must review the full video for visual accuracy, pacing, audio quality, and rights before release."
            ],
        }


    def render_multishot(self, *, approved_script: dict[str, Any], visual_plan: dict[str, Any],
                         voiceover_manifest: dict[str, Any], asset_paths: dict[str, str | Path],
                         output_dir: str | Path, approved_asset_ids: set[str] | None = None,
                         width: int | None = None, height: int | None = None,
                         camera_motion: str = "slow_zoom") -> dict[str, Any]:
        """Render multiple image/video shots per scene with one continuous narration track.

        Video sources are trimmed to the planned shot duration. If a source clip is
        shorter than its shot, its final frame is held; it is never silently looped.
        Shot transitions are hard cuts in this first renderer iteration.
        """
        from production_orchestrator.timeline_compiler import (
            TimelineCompilationError, compile_timeline,
        )

        if script_fingerprint(approved_script) != voiceover_manifest.get("script_sha256"):
            raise VideoEditingError("Voiceover was not generated from this exact approved script.")
        if camera_motion not in {"none", "slow_zoom"}:
            raise VideoEditingError("camera_motion must be none or slow_zoom.")
        scenes = approved_script.get("scenes")
        storyboard = visual_plan.get("storyboard")
        if not isinstance(scenes, list) or not scenes or not isinstance(storyboard, list):
            raise VideoEditingError("Approved script and multi-shot storyboard are required.")
        if len(scenes) != len(storyboard):
            raise VideoEditingError("Script and storyboard must contain the same number of scenes.")
        for index, scene in enumerate(scenes):
            item = storyboard[index]
            if (not isinstance(item, dict) or item.get("scene_id") != scene.get("scene_id")
                    or item.get("narration") != scene.get("narration")):
                raise VideoEditingError("Storyboard must preserve approved scene order and narration exactly.")
        if not isinstance(asset_paths, dict):
            raise VideoEditingError("asset_paths must map visual asset IDs to local files.")

        try:
            compiled = compile_timeline(
                visual_plan=visual_plan,
                voiceover_manifest=voiceover_manifest,
                approved_asset_ids=approved_asset_ids or set(),
            )
        except TimelineCompilationError as exc:
            raise VideoEditingError(str(exc)) from exc

        asset_by_id = {asset["asset_id"]: asset for asset in visual_plan["asset_manifest"]}
        voice_by_scene = {item["scene_id"]: item for item in voiceover_manifest["scene_audio"]}
        resolved_shots = []
        for shot in compiled["shots"]:
            asset_id = shot["asset_id"]
            asset = asset_by_id[asset_id]
            source_type = asset["source_type"]
            if source_type in {"ai_generated", "ai_generated_image", "ai_generated_video"}:
                if asset_id not in (approved_asset_ids or set()):
                    raise VideoEditingError(f"AI-generated asset {asset_id} requires explicit human asset approval.")
            local_path = Path(asset_paths.get(asset_id, "")).expanduser().resolve()
            if not local_path.is_file():
                raise VideoEditingError(f"Local file is missing for asset {asset_id}.")
            extension = local_path.suffix.lower()
            if extension not in self.IMAGE_EXTENSIONS | self.VIDEO_EXTENSIONS:
                raise VideoEditingError(f"Unsupported visual file extension for asset {asset_id}.")
            if shot.get("transition_in", "hard_cut") != "hard_cut":
                raise VideoEditingError("Multi-shot renderer currently supports hard_cut shot transitions only.")
            resolved_shots.append((shot, local_path, extension))

        scene_audio = []
        for scene in scenes:
            voice = voice_by_scene.get(scene["scene_id"])
            if not voice:
                raise VideoEditingError(f"Voiceover missing for scene {scene['scene_id']}.")
            audio_path = Path(voice.get("audio_path", "")).expanduser().resolve()
            if not audio_path.is_file():
                raise VideoEditingError(f"Voiceover WAV is missing for scene {scene['scene_id']}.")
            duration = float(voice.get("duration_seconds", 0))
            if duration <= 0:
                raise VideoEditingError(f"Invalid voiceover duration for scene {scene['scene_id']}.")
            scene_audio.append((scene, voice, audio_path, duration))

        aspect = visual_plan.get("aspect_ratio", "9:16")
        if width is None or height is None:
            dimensions = {"9:16": (1080, 1920), "16:9": (1920, 1080),
                          "1:1": (1080, 1080), "4:5": (1080, 1350)}
            width, height = dimensions.get(aspect, (1080, 1920))
        if (isinstance(width, bool) or isinstance(height, bool) or not isinstance(width, int)
                or not isinstance(height, int) or width < 2 or height < 2
                or width % 2 or height % 2):
            raise VideoEditingError("Output width and height must be positive even integers.")

        destination = Path(output_dir).expanduser().resolve()
        destination.mkdir(parents=True, exist_ok=True)
        output_video = destination / "rendered_video.mp4"
        captions_path = destination / "captions.srt"
        caption_timeline = []
        cursor = 0.0
        all_aligned = True
        for scene, voice, _, duration in scene_audio:
            alignment = voice.get("alignment")
            if isinstance(alignment, dict):
                try:
                    caption_timeline.extend(
                        build_phrase_cues(scene["narration"], alignment, offset=cursor)
                    )
                except ValueError as exc:
                    raise VideoEditingError(
                        f"Invalid speech alignment for scene {scene['scene_id']}: {exc}"
                    ) from exc
            else:
                all_aligned = False
                caption_timeline.append((cursor, cursor + duration, scene["narration"]))
            cursor += duration
        captions_path.write_text(format_srt(caption_timeline), encoding="utf-8")

        with tempfile.TemporaryDirectory(prefix="video-multishot-", dir=str(destination)) as work:
            work_dir = Path(work)
            segment_paths = []
            for index, (shot, visual, extension) in enumerate(resolved_shots, start=1):
                duration = float(shot["duration_seconds"])
                shot_motion = shot.get("camera_motion")
                if shot_motion is None:
                    shot_motion = camera_motion if extension in self.IMAGE_EXTENSIONS else "none"
                if shot_motion not in {"none", "slow_zoom"}:
                    raise VideoEditingError("Unsupported camera motion for shot " + str(shot.get("shot_id")) + ".")
                if extension in self.VIDEO_EXTENSIONS and shot_motion != "none":
                    raise VideoEditingError("Source video shots must use camera_motion=none; motion is already in the source clip.")
                segment = work_dir / f"shot-{index:04d}.mp4"
                if extension in self.IMAGE_EXTENSIONS:
                    input_args = ["-loop", "1", "-framerate", "30", "-i", str(visual)]
                else:
                    input_args = ["-i", str(visual)]
                if extension in self.IMAGE_EXTENSIONS and shot_motion == "slow_zoom":
                    zoom_width = round(width * 1.06 / 2) * 2
                    zoom_height = round(height * 1.06 / 2) * 2
                    video_filter = (
                        f"scale={zoom_width}:{zoom_height}:force_original_aspect_ratio=increase,"
                        f"crop={zoom_width}:{zoom_height},setsar=1,"
                        f"zoompan=z='min(1+0.00035*on,1.04)':"
                        f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
                        f"d=1:s={width}x{height}:fps=30"
                    )
                else:
                    video_filter = (
                        f"scale={width}:{height}:force_original_aspect_ratio=increase,"
                        f"crop={width}:{height},setsar=1,fps=30"
                    )
                # trim removes excess source duration; tpad freezes the final frame
                # only when a source clip is shorter than its planned shot.
                video_filter += (
                    f",tpad=stop_mode=clone:stop_duration={duration:.6f},"
                    f"trim=duration={duration:.6f},setpts=PTS-STARTPTS,format=yuv420p"
                )
                command = [self.ffmpeg, "-hide_banner", "-loglevel", "error", "-y"]
                command.extend(input_args)
                command.extend(["-t", f"{duration:.6f}", "-vf", video_filter,
                                "-an", "-r", "30", "-c:v", "libx264",
                                "-preset", "veryfast", "-crf", "20",
                                "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                                str(segment)])
                self._run(command, "FFmpeg failed to render a storyboard shot.")
                if not segment.is_file() or segment.stat().st_size == 0:
                    raise VideoEditingError(f"FFmpeg did not create shot segment {index}.")
                segment_paths.append(segment)

            concat_file = work_dir / "video-concat.txt"
            concat_file.write_text(
                "\n".join("file '" + str(path).replace("'", "'\\''") + "'"
                          for path in segment_paths) + "\n",
                encoding="utf-8",
            )
            silent_video = work_dir / "visual-track.mp4"
            self._run([
                self.ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
                "-f", "concat", "-safe", "0", "-i", str(concat_file),
                "-c", "copy", "-movflags", "+faststart", str(silent_video),
            ], "FFmpeg failed to assemble the multi-shot visual track.")

            audio_command = [self.ffmpeg, "-hide_banner", "-loglevel", "error", "-y"]
            for _, _, audio_path, _ in scene_audio:
                audio_command.extend(["-i", str(audio_path)])
            audio_filters = []
            audio_labels = []
            for index, (_, _, _, duration) in enumerate(scene_audio):
                label = f"narration{index}"
                audio_filters.append(
                    f"[{index}:a]aresample=48000,"
                    f"aformat=sample_fmts=fltp:channel_layouts=stereo,"
                    f"apad,atrim=duration={duration:.6f},asetpts=PTS-STARTPTS[{label}]"
                )
                audio_labels.append(f"[{label}]")
            audio_filters.append(
                "".join(audio_labels)
                + f"concat=n={len(audio_labels)}:v=0:a=1[narration]"
            )
            narration_track = work_dir / "continuous-narration.m4a"
            audio_command.extend([
                "-filter_complex", ";".join(audio_filters),
                "-map", "[narration]", "-c:a", "aac", "-b:a", "192k",
                "-ar", "48000", "-ac", "2", str(narration_track),
            ])
            self._run(audio_command, "FFmpeg failed to join continuous scene narration.")

            self._run([
                self.ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
                "-i", str(silent_video), "-i", str(narration_track),
                "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy",
                "-c:a", "aac", "-b:a", "192k", "-shortest",
                "-movflags", "+faststart", str(output_video),
            ], "FFmpeg failed to mux the multi-shot video and narration.")

        if not output_video.is_file() or output_video.stat().st_size == 0:
            raise VideoEditingError("Final multi-shot MP4 was not created.")
        probe = self._probe(output_video)
        return {
            "status": "ready",
            "video_path": str(output_video),
            "captions_path": str(captions_path),
            "duration_seconds": probe["duration_seconds"],
            "width": probe["width"],
            "height": probe["height"],
            "codec": probe["codec"],
            "script_sha256": voiceover_manifest["script_sha256"],
            "scene_count": len(scenes),
            "shot_count": len(resolved_shots),
            "audio_tracks": {"narration": True, "background_music": False,
                             "sound_effect_count": 0},
            "render_settings": {
                "mode": "multi_shot", "shot_transition": "hard_cut",
                "camera_motion": camera_motion, "caption_timing":
                "character_aligned" if all_aligned else "scene_level_or_mixed",
            },
            "limitations": [
                "Video clips are trimmed to shot duration; short clips hold their final frame and are not looped.",
                "Shot transitions are hard cuts in this iteration.",
                "Captions are exported as an SRT sidecar; burned-in captions are not yet supported by this method.",
                "Background music and sound effects are not yet mixed by this method.",
                "A human must review visual accuracy, pacing, audio quality, and rights before release.",
            ],
        }

    def _run(self, command: list[str], message: str) -> None:
        try:
            result = subprocess.run(command, capture_output=True, text=True,
                timeout=self.timeout_seconds, check=False)
        except subprocess.TimeoutExpired as exc:
            raise VideoEditingError("FFmpeg operation timed out.") from exc
        except OSError as exc:
            raise VideoEditingError("FFmpeg could not be started. Install FFmpeg and ensure it is on PATH.") from exc
        if result.returncode != 0:
            raise VideoEditingError(message)

    def _probe(self, path: Path) -> dict[str, Any]:
        command = [self.ffprobe, "-v", "error", "-show_entries",
            "format=duration:stream=codec_name,width,height", "-of", "json", str(path)]
        try:
            result = subprocess.run(command, capture_output=True, text=True,
                timeout=min(self.timeout_seconds, 60), check=False)
        except (subprocess.TimeoutExpired, OSError) as exc:
            raise VideoEditingError("FFprobe could not inspect the rendered MP4.") from exc
        if result.returncode != 0:
            raise VideoEditingError("FFprobe could not validate the rendered MP4.")
        try:
            data = json.loads(result.stdout)
            video = next(s for s in data["streams"] if s.get("width") and s.get("height"))
            duration = float(data["format"]["duration"])
        except (ValueError, KeyError, StopIteration, TypeError) as exc:
            raise VideoEditingError("FFprobe returned incomplete video metadata.") from exc
        if duration <= 0:
            raise VideoEditingError("Rendered video has no positive duration.")
        return {"duration_seconds": round(duration, 3), "width": video["width"],
            "height": video["height"], "codec": video.get("codec_name", "unknown")}

    @staticmethod
    def _srt(timeline: list[tuple[float, float, str]]) -> str:
        def stamp(value: float) -> str:
            millis = round(value * 1000)
            hours, millis = divmod(millis, 3_600_000)
            minutes, millis = divmod(millis, 60_000)
            seconds, millis = divmod(millis, 1000)
            return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"
        blocks = []
        for index, (start, end, text) in enumerate(timeline, start=1):
            wrapped = textwrap.fill(" ".join(str(text).split()), width=42, break_long_words=False, break_on_hyphens=False)
            blocks.append(f"{index}\n{stamp(start)} --> {stamp(end)}\n{wrapped}\n")
        return "\n".join(blocks) + ("\n" if blocks else "")
