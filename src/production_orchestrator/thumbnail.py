"""Extracts a poster-frame thumbnail from the final rendered video."""
from __future__ import annotations

import subprocess
from pathlib import Path


class ThumbnailError(RuntimeError):
    """Raised when a thumbnail cannot be generated."""


class FFmpegThumbnailGenerator:
    """Creates a frame-based thumbnail; optional text overlay requires a local font."""

    def __init__(self, *, ffmpeg: str = "ffmpeg", timeout_seconds: int = 120):
        self.ffmpeg = ffmpeg
        self.timeout_seconds = timeout_seconds

    def generate(self, *, video_path: str | Path, output_path: str | Path,
                 timestamp_seconds: float, width: int, height: int,
                 text_overlay: str = "", font_path: str | Path | None = None) -> str:
        video = Path(video_path).expanduser().resolve()
        output = Path(output_path).expanduser().resolve()
        if not video.is_file():
            raise ThumbnailError("Rendered video is missing.")
        if timestamp_seconds < 0 or width < 2 or height < 2:
            raise ThumbnailError("Thumbnail timestamp or dimensions are invalid.")
        output.parent.mkdir(parents=True, exist_ok=True)
        filters = [f"scale={width}:{height}:force_original_aspect_ratio=increase",
                   f"crop={width}:{height}"]
        if text_overlay and font_path:
            font = Path(font_path).expanduser().resolve()
            if not font.is_file():
                raise ThumbnailError("Configured thumbnail font file is missing.")
            text_file = output.parent / "thumbnail_text.txt"
            text_file.write_text(text_overlay, encoding="utf-8")
            filters.append(
                "drawtext=fontfile='" + self._escape(str(font)) +
                "':textfile='" + self._escape(str(text_file)) +
                "':fontcolor=white:fontsize=h/15:box=1:boxcolor=black@0.55:boxborderw=24:"
                "x=(w-text_w)/2:y=h*0.76"
            )
        command = [self.ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
            "-ss", str(timestamp_seconds), "-i", str(video), "-frames:v", "1",
            "-vf", ",".join(filters), "-q:v", "2", str(output)]
        try:
            result = subprocess.run(command, capture_output=True, text=True,
                timeout=self.timeout_seconds, check=False)
        except (subprocess.TimeoutExpired, OSError) as exc:
            raise ThumbnailError("FFmpeg could not create the thumbnail.") from exc
        if result.returncode != 0 or not output.is_file() or output.stat().st_size == 0:
            raise ThumbnailError("Thumbnail extraction failed.")
        return str(output)

    @staticmethod
    def _escape(value: str) -> str:
        return value.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'").replace(",", "\\,")
