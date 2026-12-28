"""ElevenLabs text-to-speech adapter that writes scene-level WAV files."""
from __future__ import annotations

import base64
import json
import os
import wave
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from production_orchestrator.voiceover import VoiceoverError


class ElevenLabsTTSProvider:
    """Calls ElevenLabs only when synthesize() is explicitly invoked.

    The API's raw 44.1 kHz PCM response is wrapped in a standard WAV container
    so it satisfies the existing provider-neutral voiceover contract.
    """

    endpoint = "https://api.elevenlabs.io/v1/text-to-speech"
    output_format = "pcm_44100"
    sample_rate_hz = 44100

    def __init__(
        self,
        *,
        api_key: str | None = None,
        voice_id: str | None = None,
        model_id: str | None = None,
        timeout_seconds: float = 120,
    ):
        self.api_key = api_key if api_key is not None else os.getenv("ELEVENLABS_API_KEY")
        self.voice_id = voice_id if voice_id is not None else os.getenv("ELEVENLABS_VOICE_ID")
        self.model_id = model_id or os.getenv("ELEVENLABS_MODEL_ID", "eleven_multilingual_v2")
        self.timeout_seconds = timeout_seconds
        if self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive.")

    @classmethod
    def from_env(cls) -> "ElevenLabsTTSProvider":
        timeout = float(os.getenv("ELEVENLABS_TIMEOUT_SECONDS", "120"))
        return cls(timeout_seconds=timeout)

    def synthesize(
        self,
        text: str,
        output_path: str | Path,
        *,
        voice_profile: dict | None = None,
    ) -> None:
        if not isinstance(text, str) or not text.strip():
            raise VoiceoverError("ElevenLabs input text must be non-empty.")
        if not self.api_key:
            raise VoiceoverError("ELEVENLABS_API_KEY is not configured.")
        profile = voice_profile or {}
        if not isinstance(profile, dict):
            raise VoiceoverError("ElevenLabs voice_profile must be an object.")

        voice_id = profile.get("voice_id") or self.voice_id
        if not isinstance(voice_id, str) or not voice_id.strip():
            raise VoiceoverError("ELEVENLABS_VOICE_ID is not configured.")
        settings = self._voice_settings(profile)
        payload = {
            "text": text,
            "model_id": self.model_id,
            "voice_settings": settings,
        }
        url = f"{self.endpoint}/{quote(voice_id.strip(), safe='')}?output_format={self.output_format}"
        request = Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "content-type": "application/json",
                "accept": "application/octet-stream",
                "xi-api-key": self.api_key,
            },
            method="POST",
        )
        try:
            with urlopen(request, timeout=self.timeout_seconds) as response:
                pcm = response.read()
        except HTTPError as exc:
            raise VoiceoverError(f"ElevenLabs API returned HTTP {exc.code}.") from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise VoiceoverError(
                f"ElevenLabs API request failed: {type(exc).__name__}."
            ) from exc

        if not pcm or len(pcm) % 2:
            raise VoiceoverError("ElevenLabs returned empty or invalid PCM audio.")

        destination = Path(output_path).expanduser().resolve()
        destination.parent.mkdir(parents=True, exist_ok=True)
        try:
            with wave.open(str(destination), "wb") as audio:
                audio.setnchannels(1)
                audio.setsampwidth(2)
                audio.setframerate(self.sample_rate_hz)
                audio.writeframes(pcm)
        except (OSError, wave.Error) as exc:
            raise VoiceoverError("Could not write ElevenLabs audio as a WAV file.") from exc


    def synthesize_with_alignment(
        self,
        text: str,
        output_path: str | Path,
        *,
        voice_profile: dict | None = None,
    ) -> dict:
        """Generate narration once and return ElevenLabs character-level timing."""
        if not isinstance(text, str) or not text.strip():
            raise VoiceoverError("ElevenLabs input text must be non-empty.")
        if not self.api_key:
            raise VoiceoverError("ELEVENLABS_API_KEY is not configured.")
        profile = voice_profile or {}
        if not isinstance(profile, dict):
            raise VoiceoverError("ElevenLabs voice_profile must be an object.")
        voice_id = profile.get("voice_id") or self.voice_id
        if not isinstance(voice_id, str) or not voice_id.strip():
            raise VoiceoverError("ELEVENLABS_VOICE_ID is not configured.")
        payload = {"text": text, "model_id": self.model_id,
                   "voice_settings": self._voice_settings(profile)}
        url = f"{self.endpoint}/{quote(voice_id.strip(), safe='')}/with-timestamps?output_format={self.output_format}"
        request = Request(url, data=json.dumps(payload).encode("utf-8"),
            headers={"content-type": "application/json", "accept": "application/json",
                     "xi-api-key": self.api_key}, method="POST")
        try:
            with urlopen(request, timeout=self.timeout_seconds) as response:
                result = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            raise VoiceoverError(f"ElevenLabs API returned HTTP {exc.code}.") from exc
        except (URLError, TimeoutError, OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise VoiceoverError(f"ElevenLabs timestamp request failed: {type(exc).__name__}.") from exc
        try:
            pcm = base64.b64decode(result["audio_base64"], validate=True)
            alignment = result.get("alignment")
            if not isinstance(alignment, dict):
                raise ValueError("alignment missing")
            chars = alignment["characters"]
            starts = alignment["character_start_times_seconds"]
            ends = alignment["character_end_times_seconds"]
            if not (isinstance(chars, list) and len(chars) == len(starts) == len(ends) and "".join(chars) == text):
                raise ValueError("alignment does not match narration")
            if not pcm or len(pcm) % 2:
                raise ValueError("invalid PCM")
        except (KeyError, TypeError, ValueError) as exc:
            raise VoiceoverError("ElevenLabs returned invalid audio or character alignment.") from exc
        destination = Path(output_path).expanduser().resolve()
        destination.parent.mkdir(parents=True, exist_ok=True)
        try:
            with wave.open(str(destination), "wb") as audio:
                audio.setnchannels(1)
                audio.setsampwidth(2)
                audio.setframerate(self.sample_rate_hz)
                audio.writeframes(pcm)
        except (OSError, wave.Error) as exc:
            raise VoiceoverError("Could not write timestamped ElevenLabs audio as a WAV file.") from exc
        return alignment

    @staticmethod
    def _voice_settings(profile: dict) -> dict:
        defaults = {
            "stability": 0.5,
            "similarity_boost": 0.75,
            "style": 0.0,
            "use_speaker_boost": True,
        }
        settings = dict(defaults)
        for key in ("stability", "similarity_boost", "style"):
            if key in profile:
                value = profile[key]
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1:
                    raise VoiceoverError(f"ElevenLabs {key} must be a number between 0 and 1.")
                settings[key] = float(value)
        if "use_speaker_boost" in profile:
            if not isinstance(profile["use_speaker_boost"], bool):
                raise VoiceoverError("ElevenLabs use_speaker_boost must be a boolean.")
            settings["use_speaker_boost"] = profile["use_speaker_boost"]
        return settings
