import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from production_orchestrator.thumbnail import FFmpegThumbnailGenerator, ThumbnailError


class ThumbnailTests(unittest.TestCase):
    def test_requires_video(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ThumbnailError):
                FFmpegThumbnailGenerator().generate(video_path=Path(tmp) / "missing.mp4",
                    output_path=Path(tmp) / "thumb.jpg", timestamp_seconds=1, width=1280, height=720)

    def test_filter_path_escaping(self):
        value = FFmpegThumbnailGenerator._escape("C:\\font files\\a.ttf")
        self.assertIn("\\:", value)
        self.assertIn("\\\\", value)


if __name__ == "__main__":
    unittest.main()
