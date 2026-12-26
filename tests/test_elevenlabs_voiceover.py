import asyncio
import json
import os
import unittest
import zipfile
from io import BytesIO
from unittest.mock import Mock, patch

from fastapi import HTTPException
from fastapi.responses import StreamingResponse

from agents.voiceover_agent import (
    AudioGenerationRequest,
    ApprovedVoiceoverWorkflowRequest,
    generate_approved_voiceovers,
    generate_voiceover_audio,
    list_elevenlabs_voices,
)


class ElevenLabsVoiceoverTests(unittest.TestCase):
    @patch.dict(os.environ, {"ELEVENLABS_API_KEY": "test-key"})
    @patch("agents.voiceover_agent.requests.get")
    def test_lists_account_voices_without_exposing_api_key(self, get):
        response = Mock()
        response.status_code = 200
        response.json.return_value = {"voices": [{"voice_id": "voice-123", "name": "Narrator", "category": "premade"}]}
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
        request = AudioGenerationRequest(narration="A sufficiently long narration for a voiceover.", voice_id="voice-123")
        result = generate_voiceover_audio(request)
        self.assertIsInstance(result, StreamingResponse)
        self.assertEqual(result.media_type, "audio/mpeg")
        self.assertIn("kicktale-voiceover.mp3", result.headers["content-disposition"])
        self.assertEqual(post.call_args.kwargs["json"]["text"], request.narration)
        self.assertEqual(post.call_args.kwargs["json"]["model_id"], "eleven_multilingual_v2")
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
        request = AudioGenerationRequest(narration="A sufficiently long narration for a voiceover.", voice_id="voice-123")
        with self.assertRaises(HTTPException) as context:
            generate_voiceover_audio(request)
        self.assertEqual(context.exception.status_code, 429)

    def test_rejects_unsupported_audio_format(self):
        request = AudioGenerationRequest(narration="A sufficiently long narration for a voiceover.", voice_id="voice-123", output_format="wav")
        with self.assertRaises(HTTPException) as context:
            generate_voiceover_audio(request)
        self.assertEqual(context.exception.status_code, 422)

    def sample_scripts(self):
        return {
            "headline": "A test story",
            "shorts": {"full_narration": "This is a sufficiently long approved short narration for a test."},
            "long_form": {"full_narration": "This is a sufficiently long approved long form narration for a test."},
            "human_approval_required": True,
        }

    def test_workflow_refuses_to_generate_without_human_approval(self):
        request = ApprovedVoiceoverWorkflowRequest(scripts=self.sample_scripts(), human_approved=False)
        with self.assertRaises(HTTPException) as context:
            generate_approved_voiceovers(request)
        self.assertEqual(context.exception.status_code, 409)

    @patch.dict(os.environ, {"ELEVENLABS_API_KEY": "test-key"})
    @patch("agents.voiceover_agent.requests.post")
    def test_workflow_generates_both_audio_files_in_one_zip(self, post):
        response = Mock()
        response.status_code = 200
        response.content = b"fake-mp3-audio"
        post.return_value = response
        request = ApprovedVoiceoverWorkflowRequest(scripts=self.sample_scripts(), human_approved=True)
        result = generate_approved_voiceovers(request)
        self.assertIsInstance(result, StreamingResponse)
        self.assertEqual(post.call_count, 2)
        async def read_body():
            chunks = []
            async for chunk in result.body_iterator:
                chunks.append(chunk)
            return b"".join(chunks)
        archive_bytes = asyncio.run(read_body())
        with zipfile.ZipFile(BytesIO(archive_bytes)) as bundle:
            self.assertEqual(set(bundle.namelist()), {"shorts.mp3", "long_form.mp3", "manifest.json"})
            manifest = json.loads(bundle.read("manifest.json"))
            self.assertTrue(manifest["human_approved"])
            self.assertFalse(manifest["publishing_authorized"])
            self.assertEqual(bundle.read("shorts.mp3"), b"fake-mp3-audio")

    def test_workflow_accepts_wrapped_write_script_response(self):
        wrapped = {"scripts": self.sample_scripts()}
        request = ApprovedVoiceoverWorkflowRequest(scripts=wrapped, human_approved=False)
        from agents.voiceover_agent import extract_approved_script_narrations
        narrations = extract_approved_script_narrations(request.scripts)
        self.assertIn("shorts.mp3", narrations)
        self.assertIn("long_form.mp3", narrations)


if __name__ == "__main__":
    unittest.main()
