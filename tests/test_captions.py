import unittest

from production_orchestrator.captions import CaptionAlignmentError, build_phrase_cues, format_srt


def alignment_for(text):
    return {
        "characters": list(text),
        "character_start_times_seconds": [index * 0.1 for index in range(len(text))],
        "character_end_times_seconds": [(index + 1) * 0.1 for index in range(len(text))],
    }


class CaptionTests(unittest.TestCase):
    def test_groups_word_timestamps_into_mobile_phrases(self):
        text = "A short phrase for a vertical video."
        cues = build_phrase_cues(text, alignment_for(text), max_words=3)
        self.assertEqual([cue[2] for cue in cues], ["A short phrase", "for a vertical", "video."])
        self.assertAlmostEqual(cues[0][0], 0.0)
        self.assertAlmostEqual(cues[0][1], 1.4)
        self.assertGreaterEqual(cues[1][0], cues[0][1])

    def test_applies_scene_offset(self):
        text = "Next scene."
        cues = build_phrase_cues(text, alignment_for(text), offset=4.5)
        self.assertAlmostEqual(cues[0][0], 4.5)

    def test_rejects_alignment_for_different_text(self):
        with self.assertRaises(CaptionAlignmentError):
            build_phrase_cues("Actual words", alignment_for("Different words"))

    def test_rejects_non_monotonic_timing(self):
        data = alignment_for("Bad")
        data["character_start_times_seconds"] = [0.0, 0.3, 0.2]
        with self.assertRaises(CaptionAlignmentError):
            build_phrase_cues("Bad", data)

    def test_formats_srt_with_mobile_line_wrapping(self):
        srt = format_srt([(0.0, 1.2, "A readable caption line for a phone screen.")], max_line_chars=25)
        self.assertIn("00:00:00,000 --> 00:00:01,200", srt)
        self.assertIn("A readable caption", srt)
        self.assertIn("phone screen.", srt)


if __name__ == "__main__":
    unittest.main()
