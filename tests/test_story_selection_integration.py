import unittest
from unittest.mock import patch

from agents.research_agent import (
    build_story_selector_reports,
    match_selected_candidate,
    run_dedicated_story_selection,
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


    @patch("agents.research_agent.select_stories")
    def test_dedicated_selector_is_called_for_one_story(self, mocked_selector):
        mocked_selector.return_value = {
            "agent": "Universal Story Selector Agent",
            "version": "2.0.0",
            "status": "completed",
            "selection": {
                "selected_stories": [{
                    "candidate_reference": "candidate_2",
                    "headline": "A rewritten editorial headline",
                    "storytelling_interest_score": 35,
                    "audience_potential_score": 20,
                    "research_availability_score": 18,
                    "total_score": 73,
                }],
                "scoring_weights": {
                    "storytelling_interest": 0.40,
                    "audience_potential": 0.35,
                    "research_availability": 0.25,
                },
            },
        }
        selected, report = run_dedicated_story_selection(self.candidates)
        self.assertIs(selected, self.candidates[1])
        self.assertEqual(report["selected_candidate_reference"], "candidate_2")
        request = mocked_selector.call_args.args[0]
        self.assertEqual(request.number_of_stories, 1)

    @patch("agents.research_agent.select_stories")
    def test_selector_failure_does_not_fall_back_to_top_ranked_candidate(self, mocked_selector):
        mocked_selector.return_value = {
            "selection": {"selected_stories": []}
        }
        with self.assertRaises(ValueError):
            run_dedicated_story_selection(self.candidates)

    def test_missing_candidate_reference_is_rejected(self):
        build_story_selector_reports(self.candidates)
        self.assertIsNone(match_selected_candidate(self.candidates, {"headline": "Made up story"}))


if __name__ == "__main__":
    unittest.main()
