import unittest

from agents.voiceover_agent import VoiceoverRequest, validate_voiceover
from agents.video_production_agent import VideoProductionRequest, plan_video_production
from agents.quality_control_agent import QualityControlRequest, run_deterministic_checks
from agents.visual_planner_agent import VisualPlannerRequest, validate_visual_plan
from agents.story_selector_agent import validate_selection, build_prompt


class MediaAgentTests(unittest.TestCase):
    def test_voiceover_validation_preserves_segments_and_does_not_claim_audio(self):
        request = VoiceoverRequest(
            headline="A hidden discovery",
            narration="Researchers have reported an unusual discovery beneath an ancient city. Further study is still needed.",
            format="SHORTS",
        )
        result = validate_voiceover({
            "segments": [
                {"text": "Researchers have reported an unusual discovery.", "pause_after_ms": 300},
                {"text": "Further study is still needed.", "delivery_direction": "Calm and clear"},
            ]
        }, request)
        self.assertEqual(len(result["segments"]), 2)
        self.assertFalse(result["audio_generated"])
        self.assertTrue(result["human_review_required"])

    def test_video_production_plan_builds_ordered_timeline_without_claiming_render(self):
        request = VideoProductionRequest(
            headline="A hidden discovery",
            script={"shorts": {"scenes": [
                {"scene_number": 1, "timestamp": "0-6 seconds", "narration": "Opening narration", "visual_description": "Ancient city illustration", "on_screen_caption": "Beneath the city"},
                {"scene_number": 2, "timestamp": "6-12 seconds", "narration": "Second narration", "visual_description": "Archaeological map"},
            ]}},
            format="SHORTS",
        )
        result = plan_video_production(request)
        self.assertEqual(len(result["timeline"]), 2)
        self.assertEqual(result["project"]["aspect_ratio"], "9:16")
        self.assertFalse(result["rendered_video"])
        self.assertTrue(result["human_approval_required"] if "human_approval_required" in result else result["project"]["human_approval_required"])

    def test_quality_control_reports_missing_visuals_as_warning_not_success(self):
        request = QualityControlRequest(
            headline="A hidden discovery",
            script={
                "evidence_status": "REPORTED",
                "shorts": {
                    "full_narration": " ".join(["A factual narration sentence about this discovery and what researchers have reported."] * 12),
                    "scenes": [{"scene_number": i, "visual_description": "A scene", "on_screen_caption": "A caption"} for i in range(1, 7)],
                },
            },
        )
        result = run_deterministic_checks(request)
        self.assertGreater(result["word_count"], 0)
        self.assertTrue(any("No visual plan" in warning for warning in result["warnings"]))
        self.assertTrue(any("Evidence is not fully confirmed" in warning for warning in result["warnings"]))

    def test_visual_plan_returns_one_entry_per_input_scene(self):
        request = VisualPlannerRequest(
            headline="A discovery in space",
            story_category="SCIENCE_AND_SPACE",
            scenes=[
                {"scene_number": 1, "timestamp": "0-5 seconds", "narration": "A new observation", "visual_description": "Telescope"},
                {"scene_number": 2, "timestamp": "5-10 seconds", "narration": "Scientists investigate", "visual_description": "Research lab"},
            ],
        )
        assets, warnings = validate_visual_plan({
            "assets": [{
                "scene_number": 1,
                "recommended_asset_type": "AI_GENERATED_IMAGE",
                "asset_status": "AI_GENERATION",
                "stock_search_terms": ["space telescope"],
            }]
        }, request)
        self.assertEqual(len(assets), 2)
        self.assertEqual(assets[1]["asset_status"], "NEEDS_ASSET")
        self.assertTrue(warnings)

    def test_story_selector_uses_accepted_weighted_scoring_and_universal_categories(self):
        prompt = build_prompt("Research summary with candidate stories.", "No separate verification report.", 3)
        self.assertIn("40%", prompt)
        self.assertIn("35%", prompt)
        self.assertIn("25%", prompt)
        self.assertIn("GHOST_AND_PARANORMAL", prompt)
        result = validate_selection({
            "selected_stories": [{
                "headline": "A new animal discovery",
                "story_summary": "A rare animal was documented.",
                "story_category": "NATURE_AND_ANIMALS",
                "storytelling_interest_score": 38,
                "audience_potential_score": 30,
                "research_availability_score": 15,
                "evidence_status": "REPORTED",
            }]
        }, 3)
        story = result["selected_stories"][0]
        self.assertEqual(story["total_score"], 83)
        self.assertTrue(story["fact_check_required"])


    def test_video_plan_accepts_scriptwriter_response_and_voiceover_plan(self):
        request = VideoProductionRequest(
            headline="A hidden discovery",
            script={"scripts": {"shorts": {"scenes": [
                {"scene_number": 1, "narration": "Opening narration", "visual_description": "Ancient city"},
            ]}}},
            voiceover_plan={"segments": [{"text": "Opening narration"}]},
        )
        result = plan_video_production(request)
        self.assertTrue(result["project"]["voiceover_plan_attached"])
        self.assertEqual(result["timeline"][0]["tracks"]["voiceover"]["delivery_plan"]["segments"][0]["text"], "Opening narration")

    def test_quality_control_can_review_long_form_inside_scriptwriter_response(self):
        long_narration = " ".join(["Researchers carefully examined the evidence and compared it with earlier findings."] * 110)
        request = QualityControlRequest(
            headline="A long historical investigation",
            format="LONG_FORM",
            script={"scripts": {"long_form": {
                "full_narration": long_narration,
                "chapters": [{"chapter_number": i, "visual_description": "Archive graphic"} for i in range(1, 11)],
            }}},
        )
        result = run_deterministic_checks(request)
        self.assertEqual(result["format"], "LONG_FORM")
        self.assertEqual(result["scene_count"], 10)


if __name__ == "__main__":
    unittest.main()
