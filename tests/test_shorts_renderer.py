import unittest
from unittest.mock import patch

from fastapi import HTTPException

from agents.shorts_renderer_agent import (
    ShortsRenderRequest,
    distribute_scene_durations,
    extract_shorts_script,
    flatten_assets,
    render_shorts,
    validate_pixabay_url,
    wrap_caption,
)


class ShortsRendererTests(unittest.TestCase):
    def valid_script(self):
        return {
            "shorts": {
                "full_narration": "This is a sufficiently long narration for a short video.",
                "scenes": [
                    {"scene_number": 1, "narration": "This is the opening scene.", "on_screen_caption": "The opening"},
                    {"scene_number": 2, "narration": "This is the final scene.", "on_screen_caption": "The reveal"},
                ],
            }
        }

    def test_extracts_shorts_from_wrapped_script(self):
        narration, scenes = extract_shorts_script({"scripts": self.valid_script()})
        self.assertIn("sufficiently long narration", narration)
        self.assertEqual(len(scenes), 2)

    def test_rejects_long_form_only_payload(self):
        with self.assertRaises(HTTPException) as context:
            extract_shorts_script({"long_form": {"full_narration": "A" * 50}})
        self.assertEqual(context.exception.status_code, 422)

    def test_flattens_stock_asset_search_response(self):
        items = flatten_assets([{
            "scene_number": 2,
            "assets": [{"asset_type": "STOCK_VIDEO", "asset_url": "https://cdn.pixabay.com/video.mp4"}],
        }])
        self.assertEqual(items[0]["scene_number"], 2)

    def test_rejects_non_pixabay_and_http_urls(self):
        for url in ("http://cdn.pixabay.com/video.mp4", "https://example.com/video.mp4", "https://127.0.0.1/file"):
            with self.subTest(url=url), self.assertRaises(HTTPException):
                validate_pixabay_url(url)

    def test_accepts_pixabay_https_asset(self):
        self.assertEqual(
            validate_pixabay_url("https://cdn.pixabay.com/video/test.mp4"),
            "https://cdn.pixabay.com/video/test.mp4",
        )

    def test_scene_durations_follow_narration_weights(self):
        durations = distribute_scene_durations([
            {"narration": "one two"},
            {"narration": "one two three four"},
        ], 30)
        self.assertAlmostEqual(durations[0], 10)
        self.assertAlmostEqual(durations[1], 20)

    def test_caption_wrapping_is_limited(self):
        lines = wrap_caption("one two three four five six seven eight nine ten eleven twelve", 10, 2)
        self.assertLessEqual(len(lines), 2)

    @patch("agents.shorts_renderer_agent.get_elevenlabs_api_key")
    def test_refuses_render_without_human_approval(self, get_key):
        request = ShortsRenderRequest(headline="A sample story", script=self.valid_script(), human_approved=False)
        with self.assertRaises(HTTPException) as context:
            render_shorts(request)
        self.assertEqual(context.exception.status_code, 409)
        get_key.assert_not_called()

    @patch("agents.shorts_renderer_agent.get_elevenlabs_api_key")
    def test_requires_asset_licence_confirmation(self, get_key):
        request = ShortsRenderRequest(
            headline="A sample story",
            script=self.valid_script(),
            stock_assets=[{"scene_number": 1, "asset_url": "https://cdn.pixabay.com/video/test.mp4"}],
            human_approved=True,
            assets_licence_confirmed=False,
        )
        with self.assertRaises(HTTPException) as context:
            render_shorts(request)
        self.assertEqual(context.exception.status_code, 409)
        get_key.assert_not_called()


if __name__ == "__main__":
    unittest.main()
