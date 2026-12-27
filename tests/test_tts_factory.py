import os
import tempfile
import unittest
from unittest.mock import patch

from production_orchestrator.voiceover import VoiceoverError
from production_orchestrator.providers.elevenlabs_tts import ElevenLabsTTSProvider
from production_orchestrator.providers.tts_factory import create_tts_provider_from_env


class TTSFactoryTests(unittest.TestCase):
    def test_selects_elevenlabs_without_making_network_call(self):
        with patch.dict(os.environ, {"VOICE_PROVIDER": "elevenlabs"}, clear=True):
            provider = create_tts_provider_from_env()
        self.assertIsInstance(provider, ElevenLabsTTSProvider)

    def test_requires_explicit_provider(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(VoiceoverError, "VOICE_PROVIDER"):
                create_tts_provider_from_env()

    def test_rejects_unknown_provider(self):
        with patch.dict(os.environ, {"VOICE_PROVIDER": "unknown"}, clear=True):
            with self.assertRaises(VoiceoverError):
                create_tts_provider_from_env()


if __name__ == "__main__":
    unittest.main()
