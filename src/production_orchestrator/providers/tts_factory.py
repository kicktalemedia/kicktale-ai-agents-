"""Environment-selected text-to-speech provider factory."""
from __future__ import annotations

import os

from production_orchestrator.voiceover import VoiceoverError
from production_orchestrator.providers.elevenlabs_tts import ElevenLabsTTSProvider
from production_orchestrator.providers.piper_tts import PiperTTSProvider


def create_tts_provider_from_env():
    """Create the explicitly selected TTS provider; never silently fall back."""
    name = os.getenv("VOICE_PROVIDER", "").strip().lower()
    if name == "elevenlabs":
        return ElevenLabsTTSProvider.from_env()
    if name == "piper":
        return PiperTTSProvider.from_env()
    if not name:
        raise VoiceoverError(
            "VOICE_PROVIDER is not configured. Choose elevenlabs or piper."
        )
    raise VoiceoverError("Unsupported VOICE_PROVIDER. Choose elevenlabs or piper.")
