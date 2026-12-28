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
    def payload(self):
        return {"videos": [
            {"id": 100, "url": "https://www.pexels.com/video/forest/", "image": "https://images.pexels.com/forest.jpg",
             "duration": 8, "tags": [{"title": "forest"}], "user": {"name": "Wrong creator"},
             "video_files": [{"link": "https://videos.pexels.com/video-files/wrong.mp4",
                              "width": 1080, "height": 1920, "quality": "hd", "file_type": "video/mp4"}]},
            {"id": 123, "url": "https://www.pexels.com/video/mountain-village/", "image": "https://images.pexels.com/mountain.jpg",
             "duration": 12, "tags": [{"title": "mountain"}, {"title": "village"}],
             "user": {"name": "Creator", "url": "https://www.pexels.com/@creator/"},
             "video_files": [{"link": "https://videos.pexels.com/video-files/example.mp4",
                              "width": 1080, "height": 1920, "quality": "hd", "file_type": "video/mp4"}]}
        ]}

    def test_search_candidates_returns_ranked_previews_without_downloading(self):
        with patch("production_orchestrator.providers.pexels_stock.urlopen",
                   return_value=FakeResponse(json.dumps(self.payload()).encode())) as mocked:
            candidates = PexelsStockVideoProvider(api_key="test-key").search_candidates(
                query="mountain village aerial", target_duration_seconds=11)
        self.assertEqual(candidates[0]["provider_video_id"], 123)
        self.assertEqual(candidates[0]["creator"], "Creator")
        self.assertEqual(candidates[0]["duration_seconds"], 12)
        self.assertEqual(candidates[0]["selection"]["candidates_considered"], 2)
        self.assertEqual(candidates[0]["preview_url"], candidates[0]["download_url"])
        self.assertEqual(mocked.call_count, 1)

    def test_downloads_only_explicitly_selected_candidate(self):
        provider = PexelsStockVideoProvider(api_key="test-key")
        with patch("production_orchestrator.providers.pexels_stock.urlopen",
                   side_effect=[FakeResponse(bytes([0, 0, 0, 24]) + b"ftypmp42fake")]) as mocked:
            with tempfile.TemporaryDirectory() as tmp:
                result = provider.download_candidate(
                    candidate={"candidate_id":"123","provider_video_id":123,
                        "download_url":"https://videos.pexels.com/video-files/example.mp4",
                        "source_url":"https://www.pexels.com/video/mountain-village/",
                        "creator":"Creator","duration_seconds":12,"width":1080,"height":1920,
                        "selection":{"query_token_matches":2}},
                    query="mountain village", output_path=Path(tmp)/"chosen.mp4")
                self.assertTrue(Path(result["path"]).is_file())
                self.assertEqual(result["provider_video_id"],123)
                self.assertEqual(result["rights_status"],"unknown")
                self.assertEqual(result["selection"]["query_token_matches"],2)
                self.assertEqual(mocked.call_count,1)

    def test_search_and_download_remains_compatible(self):
        search = FakeResponse(json.dumps(self.payload()).encode())
        video = FakeResponse(bytes([0, 0, 0, 24]) + b"ftypmp42fake")
        with patch("production_orchestrator.providers.pexels_stock.urlopen",
                   side_effect=[search, video]):
            with tempfile.TemporaryDirectory() as tmp:
                result=PexelsStockVideoProvider(api_key="test-key").search_and_download(
                    query="mountain village",output_path=Path(tmp)/"clip.mp4")
                self.assertTrue(Path(result["path"]).is_file())
                self.assertEqual(result["provider_video_id"],123)

    def test_prefers_correct_orientation_then_quality_and_resolution(self):
        videos = [{"id": 1, "video_files": [
            {"link": "https://videos.pexels.com/a.mp4", "width": 1920, "height": 1080,
             "quality": "hd", "file_type": "video/mp4"},
            {"link": "https://videos.pexels.com/b.mp4", "width": 720, "height": 1280,
             "quality": "sd", "file_type": "video/mp4"},
            {"link": "https://videos.pexels.com/c.mp4", "width": 1080, "height": 1920,
             "quality": "hd", "file_type": "video/mp4"}]}]
        _, chosen, selection = PexelsStockVideoProvider._choose_video(videos, "9:16", query="forest")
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
        _, chosen, _ = PexelsStockVideoProvider._choose_video(videos, "9:16", query="mountain village")
        self.assertEqual(chosen["link"], "https://videos.pexels.com/portrait.mp4")

    def test_requires_api_key_before_network_call(self):
        with patch("production_orchestrator.providers.pexels_stock.urlopen") as mocked:
            with self.assertRaises(StockMediaError):
                PexelsStockVideoProvider(api_key="").search_candidates(query="forest")
            mocked.assert_not_called()

    def test_rejects_untrusted_video_download_host(self):
        provider = PexelsStockVideoProvider(api_key="test-key")
        with self.assertRaises(StockMediaError):
            provider.download_candidate(candidate={"download_url":"https://example.com/video.mp4"},
                                       query="forest",output_path="forest.mp4")


if __name__ == "__main__":
    unittest.main()
