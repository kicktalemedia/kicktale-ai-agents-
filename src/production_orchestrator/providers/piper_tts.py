"""Offline Piper command-line text-to-speech adapter."""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

from production_orchestrator.voiceover import VoiceoverError


class PiperTTSProvider:
    """Runs a locally installed Piper executable; no cloud API or API key is used."""

    def __init__(self, *, model_path: str | Path, executable: str = "piper", timeout_seconds: int = 180):
        self.model_path = Path(model_path).expanduser().resolve()
        self.executable = shutil.which(executable) if not Path(executable).is_absolute() else executable
        self.timeout_seconds = timeout_seconds
        if not self.executable:
            raise VoiceoverError("Piper executable was not found. Install Piper or set PIPER_EXECUTABLE.")
        if not self.model_path.is_file():
            raise VoiceoverError("Piper model file was not found. Set PIPER_MODEL_PATH to a downloaded .onnx voice model.")
        if timeout_seconds < 1:
            raise ValueError("timeout_seconds must be positive.")

    @classmethod
    def from_env(cls):
        model = os.getenv("PIPER_MODEL_PATH", "").strip()
        if not model:
            raise VoiceoverError("PIPER_MODEL_PATH is not configured.")
        return cls(
            model_path=model,
            executable=os.getenv("PIPER_EXECUTABLE", "piper"),
            timeout_seconds=int(os.getenv("PIPER_TIMEOUT_SECONDS", "180")),
        )

    def synthesize(self, text: str, output_path: str | Path, *, voice_profile: dict[str, Any] | None = None) -> None:
        if not isinstance(text, str) or not text.strip():
            raise VoiceoverError("Piper input text must be non-empty.")
        profile = voice_profile or {}
        length_scale = profile.get("length_scale", 1.0)
        if isinstance(length_scale, bool) or not isinstance(length_scale, (int, float)) or not 0.5 <= length_scale <= 2.0:
            raise VoiceoverError("Piper length_scale must be a number between 0.5 and 2.0.")
        destination = Path(output_path).expanduser().resolve()
        destination.parent.mkdir(parents=True, exist_ok=True)
        command = [
            str(self.executable), "--model", str(self.model_path),
            "--output_file", str(destination), "--length_scale", str(length_scale),
        ]
        try:
            completed = subprocess.run(
                command, input=text, text=True, capture_output=True,
                timeout=self.timeout_seconds, check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise VoiceoverError("Piper timed out while generating narration.") from exc
        except OSError as exc:
            raise VoiceoverError("Piper could not be started.") from exc
        if completed.returncode != 0:
            raise VoiceoverError("Piper failed to generate narration; check the local voice model and installation.")
