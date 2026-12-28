import tempfile
import unittest
from pathlib import Path

from production_orchestrator.video_editing import FFmpegVideoEditor, VideoEditingError
from production_orchestrator.voiceover import script_fingerprint


def fixtures(tmp):
    root = Path(tmp)
    image = root / "scene.png"
    image.write_bytes(b"image")
    audio = root / "scene.wav"
    audio.write_bytes(b"audio")
    script = {"scenes": [{"scene_id": "s1", "narration": "Exact approved words."}]}
    visual = {
        "aspect_ratio": "9:16",
        "storyboard": [{"scene_id": "s1", "narration": "Exact approved words.",
            "start_seconds": 0, "end_seconds": 3, "asset_ids": ["a1"]}],
        "asset_manifest": [{"asset_id": "a1", "source_type": "ai_generated",
            "rights_status": "unknown", "scene_ids": ["s1"]}]
    }
    voice = {"script_sha256": script_fingerprint(script), "scene_audio": [
        {"scene_id": "s1", "audio_path": str(audio), "duration_seconds": 2.5}
    ]}
    return script, visual, voice, {"a1": image}


class VideoEditingTests(unittest.TestCase):

    def test_renders_real_mp4_with_speech_aligned_burned_in_captions(self):
        import shutil
        import subprocess
        import wave

        if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
            self.skipTest("FFmpeg and FFprobe are required for the render smoke test.")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = root / "scene.png"
            image_result = subprocess.run([
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", "color=c=navy:s=180x320",
                "-frames:v", "1", str(image)
            ], capture_output=True, text=True, check=False)
            self.assertEqual(image_result.returncode, 0, image_result.stderr)
            audio = root / "narration.wav"
            with wave.open(str(audio), "wb") as wav:
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(44100)
                wav.writeframes(bytes(44100 * 2 * 2))

            narration = "Test captions now."
            script = {"scenes": [{"scene_id": "s1", "narration": narration}]}
            visual = {
                "aspect_ratio": "9:16",
                "storyboard": [{"scene_id": "s1", "narration": narration,
                    "start_seconds": 0, "end_seconds": 2, "asset_ids": ["a1"]}],
                "asset_manifest": [{"asset_id": "a1", "source_type": "ai_generated",
                    "rights_status": "unknown", "scene_ids": ["s1"]}]
            }
            alignment = {
                "characters": list(narration),
                "character_start_times_seconds": [index * 0.05 for index in range(len(narration))],
                "character_end_times_seconds": [(index + 1) * 0.05 for index in range(len(narration))]
            }
            voice = {"script_sha256": script_fingerprint(script), "scene_audio": [
                {"scene_id": "s1", "audio_path": str(audio), "duration_seconds": 2,
                 "alignment": alignment}
            ]}
            result = FFmpegVideoEditor(timeout_seconds=120).render(
                approved_script=script, visual_plan=visual, voiceover_manifest=voice,
                asset_paths={"a1": image}, output_dir=root / "render",
                approved_asset_ids={"a1"}, width=180, height=320,
                transition="hard_cut", camera_motion="none", burn_captions=True
            )

            rendered = Path(result["video_path"])
            self.assertTrue(rendered.is_file())
            self.assertGreater(rendered.stat().st_size, 0)
            self.assertEqual(result["width"], 180)
            self.assertEqual(result["height"], 320)
            self.assertTrue(result["render_settings"]["burn_captions"])
            self.assertEqual(result["render_settings"]["caption_timing"], "character_aligned")
            srt = Path(result["captions_path"]).read_text(encoding="utf-8")
            self.assertIn("Test captions now.", srt)
            probe = subprocess.run([
                "ffprobe", "-v", "error", "-show_entries", "stream=codec_type",
                "-of", "csv=p=0", str(rendered)
            ], capture_output=True, text=True, check=False)
            self.assertEqual(probe.returncode, 0, probe.stderr)
            self.assertIn("video", probe.stdout)
            self.assertIn("audio", probe.stdout)

    def test_renders_mixed_multi_shot_video_with_continuous_narration(self):
        import shutil
        import subprocess
        import wave

        if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
            self.skipTest("FFmpeg and FFprobe are required for the multi-shot render test.")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = root / "still.png"
            image_result = subprocess.run([
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", "color=c=navy:s=180x320",
                "-frames:v", "1", str(image)
            ], capture_output=True, text=True, check=False)
            self.assertEqual(image_result.returncode, 0, image_result.stderr)

            clip = root / "short-clip.mp4"
            clip_result = subprocess.run([
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", "color=c=darkred:s=180x320:r=30",
                "-t", "0.5", "-pix_fmt", "yuv420p", str(clip)
            ], capture_output=True, text=True, check=False)
            self.assertEqual(clip_result.returncode, 0, clip_result.stderr)

            audio = root / "narration.wav"
            with wave.open(str(audio), "wb") as wav:
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(44100)
                wav.writeframes(bytes(44100 * 2 * 2))

            narration = "The camera changes while narration continues."
            script = {"scenes": [{"scene_id": "s1", "narration": narration}]}
            visual = {
                "aspect_ratio": "9:16",
                "storyboard": [{
                    "scene_id": "s1", "narration": narration,
                    "shots": [
                        {"shot_id": "s1-a", "asset_id": "a1", "duration_seconds": 1.0,
                         "visual_type": "still", "camera_motion": "slow_zoom"},
                        {"shot_id": "s1-b", "asset_id": "a2", "duration_seconds": 1.0,
                         "visual_type": "video", "camera_motion": "none"},
                    ],
                }],
                "asset_manifest": [
                    {"asset_id": "a1", "source_type": "ai_generated_image",
                     "rights_status": "unknown"},
                    {"asset_id": "a2", "source_type": "licensed_stock",
                     "rights_status": "verified"},
                ],
            }
            voice = {"script_sha256": script_fingerprint(script), "scene_audio": [
                {"scene_id": "s1", "audio_path": str(audio), "duration_seconds": 2.0}
            ]}
            result = FFmpegVideoEditor(timeout_seconds=120).render_multishot(
                approved_script=script, visual_plan=visual,
                voiceover_manifest=voice, asset_paths={"a1": image, "a2": clip},
                output_dir=root / "render", approved_asset_ids={"a1"},
                width=180, height=320, camera_motion="none",
            )
            rendered = Path(result["video_path"])
            self.assertTrue(rendered.is_file())
            self.assertGreater(rendered.stat().st_size, 0)
            self.assertEqual(result["shot_count"], 2)
            self.assertEqual(result["width"], 180)
            self.assertEqual(result["height"], 320)
            self.assertAlmostEqual(result["duration_seconds"], 2.0, delta=0.15)
            caption_text = " ".join(Path(result["captions_path"]).read_text(encoding="utf-8").split())
            self.assertIn(narration, caption_text)
            probe = subprocess.run([
                "ffprobe", "-v", "error", "-show_entries", "stream=codec_type",
                "-of", "csv=p=0", str(rendered)
            ], capture_output=True, text=True, check=False)
            self.assertEqual(probe.returncode, 0, probe.stderr)
            self.assertIn("video", probe.stdout)
            self.assertIn("audio", probe.stdout)

    def test_multishot_render_rejects_unapproved_ai_asset(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = root / "still.png"
            image.write_bytes(b"image")
            audio = root / "narration.wav"
            audio.write_bytes(b"audio")
            narration = "Approved words."
            script = {"scenes": [{"scene_id": "s1", "narration": narration}]}
            visual = {
                "storyboard": [{"scene_id": "s1", "narration": narration,
                    "shots": [{"shot_id": "shot-1", "asset_id": "a1",
                               "duration_seconds": 1.0}]}],
                "asset_manifest": [{"asset_id": "a1", "source_type": "ai_generated_image",
                    "rights_status": "unknown"}],
            }
            voice = {"script_sha256": script_fingerprint(script), "scene_audio": [
                {"scene_id": "s1", "audio_path": str(audio), "duration_seconds": 1.0}
            ]}
            with self.assertRaises(VideoEditingError):
                FFmpegVideoEditor().render_multishot(
                    approved_script=script, visual_plan=visual,
                    voiceover_manifest=voice, asset_paths={"a1": image},
                    output_dir=root / "render",
                )

    def test_requires_explicit_approval_for_ai_asset(self):
        with tempfile.TemporaryDirectory() as tmp:
            script, visual, voice, assets = fixtures(tmp)
            with self.assertRaises(VideoEditingError):
                FFmpegVideoEditor().render(approved_script=script, visual_plan=visual,
                    voiceover_manifest=voice, asset_paths=assets, output_dir=tmp)

    def test_rejects_changed_script_fingerprint(self):
        with tempfile.TemporaryDirectory() as tmp:
            script, visual, voice, assets = fixtures(tmp)
            script["scenes"][0]["narration"] = "Changed words."
            with self.assertRaises(VideoEditingError):
                FFmpegVideoEditor().render(approved_script=script, visual_plan=visual,
                    voiceover_manifest=voice, asset_paths=assets, output_dir=tmp,
                    approved_asset_ids={"a1"})

    def test_rejects_external_asset_without_verified_rights(self):
        with tempfile.TemporaryDirectory() as tmp:
            script, visual, voice, assets = fixtures(tmp)
            visual["asset_manifest"][0].update({"source_type": "licensed_stock", "rights_status": "unknown"})
            with self.assertRaises(VideoEditingError):
                FFmpegVideoEditor().render(approved_script=script, visual_plan=visual,
                    voiceover_manifest=voice, asset_paths=assets, output_dir=tmp,
                    approved_asset_ids={"a1"})

    def test_rejects_invalid_cinematic_transition(self):
        with tempfile.TemporaryDirectory() as tmp:
            script, visual, voice, assets = fixtures(tmp)
            with self.assertRaises(VideoEditingError):
                FFmpegVideoEditor().render(approved_script=script, visual_plan=visual,
                    voiceover_manifest=voice, asset_paths=assets, output_dir=tmp,
                    approved_asset_ids={"a1"}, transition="wipe")

    def test_rejects_cross_dissolve_longer_than_half_shortest_scene(self):
        with tempfile.TemporaryDirectory() as tmp:
            script, visual, voice, assets = fixtures(tmp)
            script["scenes"].append({"scene_id": "s2", "narration": "Second scene."})
            visual["storyboard"].append({"scene_id": "s2", "narration": "Second scene.",
                "start_seconds": 3, "end_seconds": 6, "asset_ids": ["a2"]})
            visual["asset_manifest"].append({"asset_id": "a2", "source_type": "ai_generated",
                "rights_status": "unknown", "scene_ids": ["s2"]})
            voice["script_sha256"] = script_fingerprint(script)
            voice["scene_audio"].append({"scene_id": "s2", "audio_path": str(Path(tmp) / "scene.wav"),
                "duration_seconds": 2.5})
            assets["a2"] = assets["a1"]
            with self.assertRaises(VideoEditingError):
                FFmpegVideoEditor().render(approved_script=script, visual_plan=visual,
                    voiceover_manifest=voice, asset_paths=assets, output_dir=tmp,
                    approved_asset_ids={"a1", "a2"}, transition="cross_dissolve",
                    transition_seconds=2.0)

    def test_rejects_missing_background_music(self):
        with tempfile.TemporaryDirectory() as tmp:
            script, visual, voice, assets = fixtures(tmp)
            with self.assertRaises(VideoEditingError):
                FFmpegVideoEditor().render(approved_script=script, visual_plan=visual,
                    voiceover_manifest=voice, asset_paths=assets, output_dir=tmp,
                    approved_asset_ids={"a1"}, background_music_path=Path(tmp) / "missing.wav")

    def test_builds_scene_level_captions(self):
        srt = FFmpegVideoEditor._srt([(0, 2.25, "Hello world.")])
        self.assertIn("00:00:00,000 --> 00:00:02,250", srt)
        self.assertIn("Hello world.", srt)

    def test_wraps_long_captions_for_mobile_readability(self):
        narration = "A long narration sentence that should wrap cleanly into readable subtitle lines on a vertical mobile screen."
        srt = FFmpegVideoEditor._srt([(0, 4.0, narration)])
        self.assertIn("A long narration sentence that should wrap", srt)
        self.assertIn("vertical mobile screen.", srt)

    def test_rejects_unknown_camera_motion(self):
        with tempfile.TemporaryDirectory() as tmp:
            script, visual, voice, assets = fixtures(tmp)
            with self.assertRaises(VideoEditingError):
                FFmpegVideoEditor().render(approved_script=script, visual_plan=visual,
                    voiceover_manifest=voice, asset_paths=assets, output_dir=tmp,
                    approved_asset_ids={"a1"}, camera_motion="shake")


if __name__ == "__main__":
    unittest.main()
