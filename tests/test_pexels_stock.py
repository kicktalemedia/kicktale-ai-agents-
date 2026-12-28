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
    def test_searches_and_downloads_portrait_video_with_provenance(self):
        search_data = {
            "videos": [{
                "id": 123, "url": "https://www.pexels.com/video/example/",
                "user": {"name": "Creator", "url": "https://www.pexels.com/@creator/"},
                "video_files": [
                    {"link": "https://videos.pexels.com/video-files/example.mp4",
                     "width": 1080, "height": 1920, "quality": "hd", "file_type": "video/mp4"}
                ]
            }]
        }
        responses = [FakeResponse(json.dumps(search_data).encode()), FakeResponse(bytes([0, 0, 0, 24]) + b"ftypmp42fake")]
        with patch("production_orchestrator.providers.pexels_stock.urlopen", side_effect=responses) as mocked:
            with tempfile.TemporaryDirectory() as tmp:
                result = PexelsStockVideoProvider(api_key="test-key").search_and_download(
                    query="mountain village aerial", output_path=Path(tmp) / "shot.mp4")
                self.assertTrue(Path(result["path"]).is_file())
                self.assertEqual(result["creator"], "Creator")
                self.assertEqual(result["rights_status"], "unknown")
                self.assertEqual(result["license_url"], "https://www.pexels.com/license/")
                self.assertEqual(mocked.call_count, 2)
                self.assertIn("orientation=portrait", mocked.call_args_list[0].args[0].full_url)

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
