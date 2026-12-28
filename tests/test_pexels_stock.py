import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from production_orchestrator.providers.pexels_stock import PexelsStockVideoProvider, StockMediaError


class FakeResponse:
    def __init__(self, data): self.data=data
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def read(self, amount=-1): return self.data if amount < 0 else self.data[:amount]


class PexelsStockProviderTests(unittest.TestCase):
    def test_searches_and_downloads_ranked_portrait_video_with_provenance(self):
        search_data = {"videos": [
            {"id": 100, "url": "https://www.pexels.com/video/forest/","duration": 8,
             "tags": [{"title": "forest"}], "user": {"name": "Wrong creator"},
             "video_files": [{"link": "https://videos.pexels.com/video-files/wrong.mp4",
                              "width": 1080, "height": 1920, "quality": "hd", "file_type": "video/mp4"}]},
            {"id": 123, "url": "https://www.pexels.com/video/mountain-village/","duration": 12,
             "tags": [{"title": "mountain"}, {"title": "village"}],
             "user": {"name": "Creator", "url": "https://www.pexels.com/@creator/"},
             "video_files": [{"link": "https://videos.pexels.com/video-files/example.mp4",
                              "width": 1080, "height": 1920, "quality": "hd", "file_type": "video/mp4"}]}
        ]}
        responses = [FakeResponse(json.dumps(search_data).encode()),
                     FakeResponse(bytes([0, 0, 0, 24]) + b"ftypmp42fake")]
        with patch("production_orchestrator.providers.pexels_stock.urlopen", side_effect=responses) as mocked:
            with tempfile.TemporaryDirectory() as tmp:
                result = PexelsStockVideoProvider(api_key="test-key").search_and_download(
                    query="mountain village aerial", output_path=Path(tmp) / "shot.mp4",
                    target_duration_seconds=11)
                self.assertTrue(Path(result["path"]).is_file())
                self.assertEqual(result["creator"], "Creator")
                self.assertEqual(result["provider_video_id"], 123)
                self.assertEqual(result["rights_status"], "unknown")
                self.assertEqual(result["license_url"], "https://www.pexels.com/license/")
                self.assertEqual(result["selection"]["query_token_matches"], 2)
                self.assertEqual(result["selection"]["candidates_considered"], 2)
                self.assertEqual(result["duration_seconds"], 12)
                self.assertEqual(mocked.call_count, 2)
                self.assertIn("orientation=portrait", mocked.call_args_list[0].args[0].full_url)

    def test_prefers_correct_orientation_then_quality_and_resolution(self):
        videos = [{"id": 1, "video_files": [
            {"link": "https://videos.pexels.com/a.mp4", "width": 1920, "height": 1080,
             "quality": "hd", "file_type": "video/mp4"},
            {"link": "https://videos.pexels.com/b.mp4", "width": 720, "height": 1280,
             "quality": "sd", "file_type": "video/mp4"},
            {"link": "https://videos.pexels.com/c.mp4", "width": 1080, "height": 1920,
             "quality": "hd", "file_type": "video/mp4"}]}]
        _, chosen, selection = PexelsStockVideoProvider._choose_video(
            videos, "9:16", query="forest")
        self.assertEqual(chosen["link"], "https://videos.pexels.com/c.mp4")
        self.assertEqual(selection["resolution"], "1080x1920")

    def test_orientation_fit_takes_priority_over_keyword_overlap(self):
        videos = [
            {"id": 1, "url": "https://www.pexels.com/video/mountain-village/",
             "tags": [{"title": "mountain"}, {"title": "village"}],
             "video_files": [{"link": "https://videos.pexels.com/landscape.mp4",
                              "width": 1920, "height": 1080, "quality": "hd", "file_type": "video/mp4"}]},
            {"id": 2, "url": "https://www.pexels.com/video/forest/",
             "tags": [{"title": "forest"}],
             "video_files": [{"link": "https://videos.pexels.com/portrait.mp4",
                              "width": 1080, "height": 1920, "quality": "hd", "file_type": "video/mp4"}]},
        ]
        _, chosen, _ = PexelsStockVideoProvider._choose_video(
            videos, "9:16", query="mountain village")
        self.assertEqual(chosen["link"], "https://videos.pexels.com/portrait.mp4")

    def test_requires_api_key_before_network_call(self):
        with patch("production_orchestrator.providers.pexels_stock.urlopen") as mocked:
            with self.assertRaises(StockMediaError):
                PexelsStockVideoProvider(api_key="").search_and_download(
                    query="forest", output_path="forest.mp4")
            mocked.assert_not_called()

    def test_rejects_untrusted_video_download_host(self):
        search_data = {"videos": [{"id": 1, "video_files": [
            {"link": "https://example.com/video.mp4", "width": 1080, "height": 1920,
             "quality": "hd", "file_type": "video/mp4"}]}]}
        with patch("production_orchestrator.providers.pexels_stock.urlopen",
                   return_value=FakeResponse(json.dumps(search_data).encode())):
            with self.assertRaises(StockMediaError):
                PexelsStockVideoProvider(api_key="test-key").search_and_download(
                    query="forest", output_path="forest.mp4")


if __name__ == "__main__":
    unittest.main()
