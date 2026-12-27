import base64
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from production_orchestrator.providers.gemini_image import GeminiImageProvider, ImageGenerationError


PNG = b"\x89PNG\r\n\x1a\n" + b"mock-png-data"


class FakeResponse:
    def __init__(self, body): self.body = body
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def read(self): return self.body


class GeminiImageProviderTests(unittest.TestCase):
    def provider(self, **kwargs):
        return GeminiImageProvider(api_key="test-key", **kwargs)

    def test_saves_png_from_interactions_response(self):
        body = json.dumps({"steps": [{"type": "model_output", "content": [
            {"type": "image", "mime_type": "image/png", "data": base64.b64encode(PNG).decode()}
        ]}]}).encode()
        with tempfile.TemporaryDirectory() as tmp, patch(
            "production_orchestrator.providers.gemini_image.urlopen",
            return_value=FakeResponse(body),
        ) as mocked:
            result = self.provider().generate(prompt="A cinematic mountain scene",
                output_path=Path(tmp) / "scene.png", aspect_ratio="9:16")
            self.assertEqual(Path(result["path"]).read_bytes(), PNG)
            request = mocked.call_args.args[0]
            self.assertEqual(request.get_header("X-goog-api-key"), "test-key")
            payload = json.loads(request.data)
            self.assertEqual(payload["model"], "gemini-3.1-flash-image")
            self.assertFalse(payload["store"])
            self.assertEqual(payload["response_format"]["aspect_ratio"], "9:16")

    def test_missing_key_fails_without_network(self):
        with patch("production_orchestrator.providers.gemini_image.urlopen") as mocked:
            with self.assertRaisesRegex(ImageGenerationError, "GEMINI_API_KEY"):
                GeminiImageProvider(api_key="").generate(prompt="test", output_path="/tmp/test.png")
            mocked.assert_not_called()

    def test_http_error_does_not_expose_response_body(self):
        error = HTTPError("https://example.invalid", 429, "quota", {}, io.BytesIO(b"secret"))
        with patch("production_orchestrator.providers.gemini_image.urlopen", side_effect=error):
            with self.assertRaisesRegex(ImageGenerationError, "HTTP 429"):
                self.provider().generate(prompt="test", output_path="/tmp/test.png")

    def test_rejects_missing_image_in_response(self):
        body = json.dumps({"steps": [{"type": "model_output", "content": [{"type": "text", "text": "no image"}]}]}).encode()
        with patch("production_orchestrator.providers.gemini_image.urlopen", return_value=FakeResponse(body)):
            with self.assertRaises(ImageGenerationError):
                self.provider().generate(prompt="test", output_path="/tmp/test.png")

    def test_rejects_bad_image_bytes(self):
        body = json.dumps({"steps": [{"type": "model_output", "content": [
            {"type": "image", "mime_type": "image/png", "data": base64.b64encode(b"not png").decode()}
        ]}]}).encode()
        with patch("production_orchestrator.providers.gemini_image.urlopen", return_value=FakeResponse(body)):
            with tempfile.TemporaryDirectory() as tmp, self.assertRaises(ImageGenerationError):
                self.provider().generate(prompt="test", output_path=Path(tmp) / "x.png")


if __name__ == "__main__":
    unittest.main()
