import unittest

from agents.cinematic_screenplay_agent import (
    CinematicScreenplayRequest,
    validate_screenplay,
)


def make_request():
    return CinematicScreenplayRequest(
        headline="A mysterious discovery beneath an ancient city",
        story_summary="Researchers report a surprising archaeological discovery beneath an ancient city.",
        story_angle="What the discovery can responsibly tell us about the people who lived there.",
        evidence_status="REPORTED",
        verified_facts=["Researchers documented an underground chamber."],
    )


def make_payload():
    return {
        "story_format": "STANDALONE",
        "characters": [
            {"character_id": "CHAR_01", "name": "Aarav", "appearance": "Young adult man"},
            {"character_id": "CHAR_02", "name": "Meera", "appearance": "Young adult woman"},
        ],
        "scenes": [
            {
                "scene_number": i,
                "duration_seconds": 7,
                "visual_description": "The characters explore a dim underground chamber.",
                "character_actions": ["Aarav turns toward the sound."],
                "facial_expressions": ["Meera looks worried."],
                "camera_direction": "Slow handheld push-in.",
            }
            for i in range(1, 7)
        ],
        "audio_timeline": [
            {"scene_number": 1, "speaker_id": "NARRATOR", "text": "That night, everything changed."},
            {"scene_number": 2, "speaker_id": "CHAR_01", "text": "Meera, did you hear that?"},
            {"scene_number": 2, "speaker_id": "CHAR_02", "text": "Yes. We need to get out of here."},
        ],
    }


class CinematicScreenplayTests(unittest.TestCase):
    def test_validates_english_dialogue_and_speaker_ids(self):
        result = validate_screenplay(make_payload(), make_request())
        self.assertEqual(result["language"], "English")
        self.assertTrue(result["human_approval_required"])
        self.assertFalse(result["publishing_authorized"])
        self.assertEqual(result["production_status"], "SCREENPLAY_ONLY")
        self.assertEqual(result["audio_timeline"][1]["speaker_id"], "CHAR_01")


    def test_cast_size_is_determined_by_story_not_a_fixed_limit(self):
        data = make_payload()
        data["characters"] = [
            {
                "character_id": f"CHAR_{i:02d}",
                "name": f"Character {i}",
                "speaking": i <= 2,
            }
            for i in range(1, 21)
        ]
        result = validate_screenplay(data, make_request())
        self.assertEqual(len(result["characters"]), 20)
        self.assertFalse(result["characters"][2]["speaking"])

    def test_rejects_unknown_speaker(self):
        data = make_payload()
        data["audio_timeline"][1]["speaker_id"] = "CHAR_99"
        with self.assertRaises(ValueError):
            validate_screenplay(data, make_request())

    def test_requires_two_dialogue_lines_for_multiple_characters(self):
        data = make_payload()
        data["audio_timeline"] = [data["audio_timeline"][0]]
        with self.assertRaises(ValueError):
            validate_screenplay(data, make_request())

    def test_requires_six_to_eight_scenes(self):
        data = make_payload()
        data["scenes"] = data["scenes"][:4]
        with self.assertRaises(ValueError):
            validate_screenplay(data, make_request())

    def test_rejects_duplicate_character_ids(self):
        data = make_payload()
        data["characters"][1]["character_id"] = "CHAR_01"
        with self.assertRaises(ValueError):
            validate_screenplay(data, make_request())


if __name__ == "__main__":
    unittest.main()
