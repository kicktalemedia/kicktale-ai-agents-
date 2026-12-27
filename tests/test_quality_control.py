import json
import tempfile
import unittest
from pathlib import Path

from production_orchestrator.quality_control import QualityControlAgent, QualityControlError, parse_srt
from production_orchestrator.voiceover import script_fingerprint


def sample(tmp):
    root = Path(tmp)
    video = root / "rendered.mp4"
    video.write_bytes(b"fake-video" * 100)
    captions = root / "captions.srt"
    captions.write_text("1\n00:00:00,000 --> 00:00:03,000\nApproved narration.\n", encoding="utf-8")
    script = {"scenes": [{"scene_id": "s1", "narration": "Approved narration."}]}
    visual = {"aspect_ratio": "9:16"}
    edit = {"video_path": str(video), "captions_path": str(captions),
        "script_sha256": script_fingerprint(script)}
    probe = lambda path: {"format": {"duration": "3.0"}, "streams": [
        {"codec_type": "video", "codec_name": "h264", "width": 1080, "height": 1920},
        {"codec_type": "audio", "codec_name": "aac"}]}
    return script, visual, edit, probe


class QualityControlTests(unittest.TestCase):
    def test_passes_technical_checks_and_requires_human_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            script, visual, edit, probe = sample(tmp)
            result = QualityControlAgent(probe=probe).inspect(
                approved_script=script, visual_plan=visual, video_edit=edit, output_dir=tmp)
            self.assertEqual(result["status"], "ready")
            self.assertTrue(result["human_review_required"])
            self.assertTrue(Path(result["report_path"]).is_file())

    def test_blocks_changed_script_fingerprint(self):
        with tempfile.TemporaryDirectory() as tmp:
            script, visual, edit, probe = sample(tmp)
            edit["script_sha256"] = "wrong"
            result = QualityControlAgent(probe=probe).inspect(
                approved_script=script, visual_plan=visual, video_edit=edit, output_dir=tmp)
            self.assertEqual(result["status"], "blocked")
            self.assertIn("script_fingerprint", result["failed_checks"])

    def test_blocks_missing_audio_stream(self):
        with tempfile.TemporaryDirectory() as tmp:
            script, visual, edit, probe = sample(tmp)
            probe = lambda path: {"format": {"duration": "3.0"}, "streams": [
                {"codec_type": "video", "codec_name": "h264", "width": 1080, "height": 1920}]}
            result = QualityControlAgent(probe=probe).inspect(
                approved_script=script, visual_plan=visual, video_edit=edit, output_dir=tmp)
            self.assertEqual(result["status"], "blocked")
            self.assertIn("audio_stream", result["failed_checks"])

    def test_rejects_malformed_srt(self):
        with self.assertRaises(QualityControlError):
            parse_srt("1\nnot-a-time --> 00:00:02,000\nText")

    def test_caption_text_must_match_script(self):
        with tempfile.TemporaryDirectory() as tmp:
            script, visual, edit, probe = sample(tmp)
            Path(edit["captions_path"]).write_text(
                "1\n00:00:00,000 --> 00:00:03,000\nWrong text.\n", encoding="utf-8")
            result = QualityControlAgent(probe=probe).inspect(
                approved_script=script, visual_plan=visual, video_edit=edit, output_dir=tmp)
            self.assertEqual(result["status"], "blocked")
            self.assertIn("caption_text", result["failed_checks"])


if __name__ == "__main__":
    unittest.main()
