import asyncio
import os
import unittest
from unittest.mock import Mock, patch

from fastapi import HTTPException
from fastapi.responses import StreamingResponse

from agents.voiceover_agent import (
    AudioGenerationRequest,
    generate_voiceover_audio,
    list_elevenlabs_voices,
)


class ElevenLabsVoiceoverTests(unittest.TestCase):
    @patch.dict(os.environ, {"ELEVENLABS_API_KEY": "test-key"})
    @patch("agents.voiceover_agent.requests.get")
    def test_lists_account_voices_without_exposing_api_key(self, get):
        response = Mock()
        response.status_code = 200
        response.json.return_value = {
            "voices": [
                {"voice_id": "voice-123", "name": "Narrator", "category": " premade"}
            ]
        }
        get.return_value = response

        result = list_elevenlabs_voices()

        self.assertEqual(result["count"], 1)
        self.assertEqual(result["voices"][0]["voice_id"], "voice-123")
        self.assertNotIn("test-key", str(result))
        self.assertEqual(get.call_args.kwargs["headers"]["xi-api-key"], "test-key")
        self.assertEqual(get.call_args.args[0], "https://api.elevenlabs.io/v2/voices")
        self.assertEqual(get.call_args.kwargs["params"]["page_size"], 100)

    @patch.dict(os.environ, {"ELEVENLABS_API_KEY": "test-key"})
    @patch("agents.voiceover_agent.requests.post")
    def test_generates_audio_and_returns_downloadable_stream(self, post):
        response = Mock()
        response.status_code = 200
        response.content = b"fake-mp3-audio"
        post.return_value = response
        request = AudioGenerationRequest(
            narration="A sufficiently long narration for a voiceover.",
            voice_id="voice-123",
        )

        result = generate_voiceover_audio(request)

        self.assertIsInstance(result, StreamingResponse)
        self.assertEqual(result.media_type, "audio/mpeg")
        self.assertIn("kicktale-voiceover.mp3", result.headers["content-disposition"])
        sent = post.call_args.kwargs["json"]
        self.assertEqual(sent["text"], request.narration)
        self.assertEqual(sent["model_id"], "eleven_multilingual_v2")
        self.assertEqual(post.call_args.kwargs["headers"]["xi-api-key"], "test-key")

    @patch.dict(os.environ, {}, clear=True)
    def test_missing_api_key_returns_service_unavailable(self):
        with self.assertRaises(HTTPException) as context:
            list_elevenlabs_voices()
        self.assertEqual(context.exception.status_code, 503)

    @patch.dict(os.environ, {"ELEVENLABS_API_KEY": "test-key"})
    @patch("agents.voiceover_agent.requests.post")
    def test_provider_rate_limit_is_reported_as_429(self, post):
        response = Mock()
        response.status_code = 429
        response.content = b""
        post.return_value = response
        request = AudioGenerationRequest(
            narration="A sufficiently long narration for a voiceover.",
            voice_id="voice-123",
        )

        with self.assertRaises(HTTPException) as context:
            generate_voiceover_audio(request)
        self.assertEqual(context.exception.status_code, 429)

    @patch.dict(os.environ, {"ELEVENLABS_API_KEY": "test-key"})
    def test_rejects_unsupported_audio_format(self):
        request = AudioGenerationRequest(
            narration="A sufficiently long narration for a voiceover.",
            voice_id="voice-123",
            output_format="wav",
        )
        with self.assertRaises(HTTPException) as context:
            generate_voiceover_audio(request)
        self.assertEqual(context.exception.status_code, 422)


if __name__ == "__main__":
    unittest.main()
