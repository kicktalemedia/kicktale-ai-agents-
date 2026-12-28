import io
import json
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from production_orchestrator.voiceover import VoiceoverError
from production_orchestrator.providers.elevenlabs_tts import ElevenLabsTTSProvider


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self.payload


class ElevenLabsTTSProviderTests(unittest.TestCase):
    def provider(self, **kwargs):
        return ElevenLabsTTSProvider(
            api_key="test-api-key",
            voice_id="test-voice-id",
            **kwargs,
        )

    def test_converts_pcm_response_to_valid_wav(self):
        pcm = b"\x01\x00" * 4410
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "scene.wav"
            with patch(
                "production_orchestrator.providers.elevenlabs_tts.urlopen",
                return_value=FakeResponse(pcm),
            ) as mocked:
                self.provider().synthesize("Narration line.", output)
            with wave.open(str(output), "rb") as audio:
                self.assertEqual(audio.getnchannels(), 1)
                self.assertEqual(audio.getsampwidth(), 2)
                self.assertEqual(audio.getframerate(), 44100)
                self.assertEqual(audio.getnframes(), 4410)
            request = mocked.call_args.args[0]
            self.assertIn("test-voice-id", request.full_url)
            self.assertIn("output_format=pcm_44100", request.full_url)
            self.assertEqual(request.get_header("Xi-api-key"), "test-api-key")
            payload = json.loads(request.data)
            self.assertEqual(payload["text"], "Narration line.")
            self.assertEqual(payload["model_id"], "eleven_multilingual_v2")

    def test_passes_voice_profile_settings_and_voice_id_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch(
                "production_orchestrator.providers.elevenlabs_tts.urlopen",
                return_value=FakeResponse(b"\x00\x00" * 10),
            ) as mocked:
                self.provider().synthesize(
                    "Test", Path(tmp) / "scene.wav",
                    voice_profile={
                        "voice_id": "alternate-voice",
                        "stability": 0.35,
                        "similarity_boost": 0.8,
                        "style": 0.2,
                        "use_speaker_boost": False,
                    },
                )
            request = mocked.call_args.args[0]
            self.assertIn("alternate-voice", request.full_url)
            settings = json.loads(request.data)["voice_settings"]
            self.assertEqual(settings["stability"], 0.35)
            self.assertEqual(settings["similarity_boost"], 0.8)
            self.assertEqual(settings["style"], 0.2)
            self.assertFalse(settings["use_speaker_boost"])

    def test_missing_api_key_fails_without_network_call(self):
        provider = ElevenLabsTTSProvider(api_key="", voice_id="voice")
        with patch("production_orchestrator.providers.elevenlabs_tts.urlopen") as mocked:
            with tempfile.TemporaryDirectory() as tmp:
                with self.assertRaisesRegex(VoiceoverError, "ELEVENLABS_API_KEY"):
                    provider.synthesize("Test", Path(tmp) / "scene.wav")
            mocked.assert_not_called()

    def test_missing_voice_id_fails_without_network_call(self):
        provider = ElevenLabsTTSProvider(api_key="key", voice_id="")
        with patch("production_orchestrator.providers.elevenlabs_tts.urlopen") as mocked:
            with tempfile.TemporaryDirectory() as tmp:
                with self.assertRaisesRegex(VoiceoverError, "ELEVENLABS_VOICE_ID"):
                    provider.synthesize("Test", Path(tmp) / "scene.wav")
            mocked.assert_not_called()

    def test_http_error_is_sanitized(self):
        error = HTTPError(
            "https://api.elevenlabs.io", 429, "rate limit", {},
            io.BytesIO(b"private provider response"),
        )
        with patch(
            "production_orchestrator.providers.elevenlabs_tts.urlopen",
            side_effect=error,
        ):
            with tempfile.TemporaryDirectory() as tmp:
                with self.assertRaisesRegex(VoiceoverError, "HTTP 429"):
                    self.provider().synthesize("Test", Path(tmp) / "scene.wav")

    def test_rejects_empty_or_odd_length_pcm(self):
        for pcm in (b"", b"\x00"):
            with self.subTest(pcm=pcm), patch(
                "production_orchestrator.providers.elevenlabs_tts.urlopen",
                return_value=FakeResponse(pcm),
            ):
                with tempfile.TemporaryDirectory() as tmp:
                    with self.assertRaises(VoiceoverError):
                        self.provider().synthesize("Test", Path(tmp) / "scene.wav")


    def test_timestamped_synthesis_writes_wav_and_returns_alignment(self):
        import base64
        text = "Hello world."
        alignment = {
            "characters": list(text),
            "character_start_times_seconds": [i * 0.1 for i in range(len(text))],
            "character_end_times_seconds": [(i + 1) * 0.1 for i in range(len(text))],
        }
        payload = {"audio_base64": base64.b64encode(b"\\x00\\x00" * 4410).decode("ascii"),
                   "alignment": alignment}
        with tempfile.TemporaryDirectory() as tmp:
            with patch(
                "production_orchestrator.providers.elevenlabs_tts.urlopen",
                return_value=FakeResponse(json.dumps(payload).encode("utf-8")),
            ) as mocked:
                result = self.provider().synthesize_with_alignment(text, Path(tmp) / "aligned.wav")
            self.assertEqual(result, alignment)
            with wave.open(str(Path(tmp) / "aligned.wav"), "rb") as audio:
                self.assertEqual(audio.getframerate(), 44100)
                self.assertEqual(audio.getnframes(), 4410)
            self.assertIn("/with-timestamps?output_format=pcm_44100", mocked.call_args.args[0].full_url)

    def test_timestamped_synthesis_rejects_misaligned_text(self):
        import base64
        payload = {"audio_base64": base64.b64encode(b"\\x00\\x00" * 10).decode("ascii"),
                   "alignment": {"characters": ["N", "o"], "character_start_times_seconds": [0, 0.1],
                                 "character_end_times_seconds": [0.1, 0.2]}}
        with patch(
            "production_orchestrator.providers.elevenlabs_tts.urlopen",
            return_value=FakeResponse(json.dumps(payload).encode("utf-8")),
        ):
            with tempfile.TemporaryDirectory() as tmp, self.assertRaises(VoiceoverError):
                self.provider().synthesize_with_alignment("Yes", Path(tmp) / "bad.wav")

    def test_rejects_invalid_voice_settings(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(VoiceoverError):
                self.provider().synthesize(
                    "Test", Path(tmp) / "scene.wav",
                    voice_profile={"stability": 1.5},
                )


if __name__ == "__main__":
    unittest.main()
