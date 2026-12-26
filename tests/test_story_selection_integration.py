import unittest

from agents.research_agent import (
    build_story_selector_reports,
    match_selected_candidate,
)


class StorySelectorIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.candidates = [
            {
                "topic": "Rare all-white panda survives to adulthood",
                "suggested_title": "The rare all-white panda",
                "category": "NATURE_AND_ANIMALS",
                "editorial_potential_score": 88,
                "metrics": {
                    "story_selection_score": 76.2,
                    "audience_potential_score": 50,
                    "research_availability_score": 70,
                    "youtube_demand": {"available": False, "status": "No relevant sample"},
                },
                "source_publishers": [{"publisher": "The Guardian", "url": "https://example.com"}],
                "independent_verification": {"status": "reported"},
            },
            {
                "topic": "Ancient bronze jars mystery",
                "suggested_title": "The mystery of the ancient jars",
                "category": "HISTORY",
                "editorial_potential_score": 82,
                "metrics": {"story_selection_score": 71.0},
            },
        ]

    def test_selector_report_includes_all_candidates_and_stable_references(self):
        research_report, verification_report = build_story_selector_reports(self.candidates)
        self.assertIn('"candidate_1"', research_report)
        self.assertIn('"candidate_2"', research_report)
        self.assertIn('"candidate_1"', verification_report)
        self.assertEqual(self.candidates[0]["candidate_reference"], "candidate_1")
        self.assertEqual(self.candidates[1]["candidate_reference"], "candidate_2")

    def test_selected_reference_maps_to_original_research_candidate(self):
        build_story_selector_reports(self.candidates)
        selected = {"candidate_reference": "candidate_2", "headline": "A rewritten editorial headline"}
        self.assertIs(match_selected_candidate(self.candidates, selected), self.candidates[1])

    def test_unknown_candidate_reference_is_rejected(self):
        build_story_selector_reports(self.candidates)
        self.assertIsNone(match_selected_candidate(
            self.candidates, {"candidate_reference": "candidate_999"}
        ))

    def test_missing_candidate_reference_is_rejected(self):
        build_story_selector_reports(self.candidates)
        self.assertIsNone(match_selected_candidate(self.candidates, {"headline": "Made up story"}))


if __name__ == "__main__":
    unittest.main()
