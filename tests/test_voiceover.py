import json
import tempfile
import unittest
import wave
from pathlib import Path

from production_orchestrator.voiceover import VoiceoverAgent, VoiceoverError, script_fingerprint


class FakeTTS:
    def synthesize(self, text, output_path, *, voice_profile=None):
        with wave.open(str(output_path), "wb") as audio:
            audio.setnchannels(1)
            audio.setsampwidth(2)
            audio.setframerate(16000)
            audio.writeframes(b"\x00\x00" * max(160, len(text) * 160))


def script():
    return {"working_title": "Test", "scenes": [
        {"scene_id": "scene-1", "narration": "The first line."},
        {"scene_id": "scene-2", "narration": "The second line."},
    ]}


class VoiceoverTests(unittest.TestCase):
    def test_generates_scene_audio_and_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = VoiceoverAgent(FakeTTS()).generate(script(), output_dir=tmp)
            self.assertEqual(len(result["scene_audio"]), 2)
            self.assertTrue(Path(result["scene_audio"][0]["audio_path"]).is_file())
            self.assertTrue(Path(result["manifest_path"]).is_file())
            saved = json.loads(Path(result["manifest_path"]).read_text(encoding="utf-8"))
            self.assertEqual(saved["script_sha256"], script_fingerprint(script()))
            self.assertGreater(result["total_duration_seconds"], 0)


    def test_preserves_optional_provider_alignment(self):
        class AlignedFake(FakeTTS):
            def synthesize_with_alignment(self, text, output_path, *, voice_profile=None):
                self.synthesize(text, output_path, voice_profile=voice_profile)
                return {"characters": list(text),
                        "character_start_times_seconds": [i * 0.01 for i in range(len(text))],
                        "character_end_times_seconds": [(i + 1) * 0.01 for i in range(len(text))]}
        with tempfile.TemporaryDirectory() as tmp:
            result = VoiceoverAgent(AlignedFake()).generate(script(), output_dir=tmp)
            self.assertEqual(result["scene_audio"][0]["alignment"]["characters"], list("The first line."))

    def test_rejects_duplicate_scene_ids(self):
        data = script()
        data["scenes"][1]["scene_id"] = "scene-1"
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(VoiceoverError):
            VoiceoverAgent(FakeTTS()).generate(data, output_dir=tmp)

    def test_rejects_empty_narration(self):
        data = script()
        data["scenes"][0]["narration"] = " "
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(VoiceoverError):
            VoiceoverAgent(FakeTTS()).generate(data, output_dir=tmp)

    def test_rejects_invalid_audio(self):
        class Broken:
            def synthesize(self, text, output_path, *, voice_profile=None):
                Path(output_path).write_text("not audio", encoding="utf-8")
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(VoiceoverError):
            VoiceoverAgent(Broken()).generate(script(), output_dir=tmp)


if __name__ == "__main__":
    unittest.main()
