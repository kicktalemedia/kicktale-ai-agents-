"""Technical quality-control checks for rendered story videos."""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path
from typing import Any

from production_orchestrator.voiceover import script_fingerprint


_TIME = re.compile(r"^(\d{2}):(\d{2}):(\d{2}),(\d{3})$")


class QualityControlError(RuntimeError):
    """Raised when QC inputs cannot be inspected."""


def _time_seconds(value: str) -> float:
    match = _TIME.fullmatch(value.strip())
    if not match:
        raise QualityControlError("Invalid SRT timestamp.")
    hours, minutes, seconds, millis = map(int, match.groups())
    if minutes > 59 or seconds > 59:
        raise QualityControlError("Invalid SRT timestamp range.")
    return hours * 3600 + minutes * 60 + seconds + millis / 1000


def parse_srt(text: str) -> list[dict[str, Any]]:
    blocks = re.split(r"\n\s*\n", text.strip()) if text.strip() else []
    cues = []
    for block in blocks:
        lines = block.splitlines()
        if len(lines) < 3 or not lines[0].strip().isdigit():
            raise QualityControlError("Malformed SRT cue.")
        times = lines[1].split("-->")
        if len(times) != 2:
            raise QualityControlError("Malformed SRT timing line.")
        start, end = _time_seconds(times[0]), _time_seconds(times[1])
        caption = "\n".join(lines[2:]).strip()
        if start < 0 or end <= start or not caption:
            raise QualityControlError("SRT cue must have positive duration and non-empty text.")
        cues.append({"index": int(lines[0]), "start": start, "end": end, "text": caption})
    return cues


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class QualityControlAgent:
    """Checks technical render integrity; does not replace human editorial review."""

    def __init__(self, *, ffprobe: str = "ffprobe", timeout_seconds: int = 60, probe=None):
        self.ffprobe = ffprobe
        self.timeout_seconds = timeout_seconds
        self._probe_override = probe

    def inspect(self, *, approved_script: dict[str, Any], visual_plan: dict[str, Any],
                video_edit: dict[str, Any], output_dir: str | Path) -> dict[str, Any]:
        checks = []
        video_path = Path(video_edit.get("video_path", "")).expanduser().resolve()
        captions_path = Path(video_edit.get("captions_path", "")).expanduser().resolve()
        if not video_path.is_file() or video_path.stat().st_size == 0:
            raise QualityControlError("Rendered video file is missing or empty.")
        if not captions_path.is_file() or captions_path.stat().st_size == 0:
            raise QualityControlError("Captions file is missing or empty.")
        checks.append(self._check("video_file_exists", True, "Rendered video file exists."))
        checks.append(self._check("captions_file_exists", True, "Caption file exists."))
        expected_hash = script_fingerprint(approved_script)
        checks.append(self._check("script_fingerprint", video_edit.get("script_sha256") == expected_hash,
            "Rendered video references the exact approved script fingerprint."))
        metadata = self._probe(video_path)
        streams = metadata.get("streams", [])
        video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
        audio_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
        duration = float(metadata.get("format", {}).get("duration", 0) or 0)
        checks.append(self._check("video_stream", video_stream is not None, "A video stream is present."))
        checks.append(self._check("audio_stream", audio_stream is not None, "A narration audio stream is present."))
        checks.append(self._check("positive_duration", duration > 0, "Video duration is positive."))
        if video_stream:
            width, height = int(video_stream.get("width", 0)), int(video_stream.get("height", 0))
            checks.append(self._check("even_dimensions", width >= 2 and height >= 2 and width % 2 == 0 and height % 2 == 0,
                "Video dimensions are valid for common encoders."))
            expected_ratio = visual_plan.get("aspect_ratio")
            ratios = {"9:16": 9 / 16, "16:9": 16 / 9, "1:1": 1.0, "4:5": 4 / 5}
            if expected_ratio in ratios and width and height:
                ratio_ok = abs(width / height - ratios[expected_ratio]) < 0.015
                checks.append(self._check("aspect_ratio", ratio_ok, f"Rendered aspect ratio matches {expected_ratio}."))
        cues = parse_srt(captions_path.read_text(encoding="utf-8-sig"))
        scenes = approved_script.get("scenes", [])
        checks.append(self._check("caption_scene_count", len(cues) == len(scenes),
            "Caption cue count matches the approved script scene count."))
        text_ok = len(cues) == len(scenes) and all(cues[i]["text"] == scenes[i].get("narration", "").strip()
            for i in range(min(len(cues), len(scenes))))
        checks.append(self._check("caption_text", text_ok, "Caption text matches approved narration exactly."))
        timeline_ok = all(cues[i]["index"] == i + 1 and (i == 0 or cues[i]["start"] >= cues[i-1]["end"])
            for i in range(len(cues)))
        checks.append(self._check("caption_timeline", timeline_ok, "Caption cue order and timing are valid."))
        captions_fit = bool(cues) and cues[-1]["end"] <= duration + 0.25
        checks.append(self._check("captions_within_video", captions_fit,
            "All captions fit within the rendered video duration."))
        warnings = [
            "Automated checks cannot judge storytelling, factual visual accuracy, pronunciation, pacing, emotional tone, or rights beyond supplied metadata.",
            "A human must watch the complete video and listen to the complete audio before release."
        ]
        failed = [c for c in checks if c["status"] == "fail"]
        report = {
            "status": "blocked" if failed else "ready",
            "decision": "fail" if failed else "technical_checks_passed_human_review_required",
            "video_path": str(video_path),
            "captions_path": str(captions_path),
            "video_sha256": _sha256(video_path),
            "captions_sha256": _sha256(captions_path),
            "duration_seconds": round(duration, 3),
            "width": video_stream.get("width") if video_stream else None,
            "height": video_stream.get("height") if video_stream else None,
            "checks": checks,
            "failed_checks": [c["check"] for c in failed],
            "human_review_required": True,
            "warnings": warnings,
        }
        destination = Path(output_dir).expanduser().resolve()
        destination.mkdir(parents=True, exist_ok=True)
        report_path = destination / "qc_report.json"
        report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        report["report_path"] = str(report_path)
        return report

    def _probe(self, path: Path) -> dict[str, Any]:
        if self._probe_override is not None:
            return self._probe_override(path)
        command = [self.ffprobe, "-v", "error", "-show_entries",
            "format=duration:stream=codec_type,codec_name,width,height", "-of", "json", str(path)]
        try:
            result = subprocess.run(command, capture_output=True, text=True,
                timeout=self.timeout_seconds, check=False)
        except (subprocess.TimeoutExpired, OSError) as exc:
            raise QualityControlError("FFprobe could not inspect the rendered video.") from exc
        if result.returncode != 0:
            raise QualityControlError("FFprobe reported that the rendered video is invalid.")
        try:
            return json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            raise QualityControlError("FFprobe returned invalid metadata.") from exc

    @staticmethod
    def _check(name: str, passed: bool, detail: str) -> dict[str, str]:
        return {"check": name, "status": "pass" if passed else "fail", "detail": detail}
